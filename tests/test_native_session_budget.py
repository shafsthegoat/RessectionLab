import json

import pytest

from scripts import native_session_budget as budget


def fixture(root):
    rows = [{'revision': i + 1, 'endWall': i / 40, 'tickMs': 20} for i in range(1000)]
    for row in rows[400:600]:
        row['tickMs'] = 100
    inputs = [{'inputAt': 300, 'firstVisibleClassification': 'applied', 'firstVisibleMs': 80,
               'fieldOrCardMs': 2, 'responseMs': 3} for _ in range(20)]
    samples = [
        {'renderer': 200, 'gpu': 200, 'main': 200, 'sidecar': 200, 'utility': 40},
        {'renderer': 100, 'gpu': 250, 'main': 180, 'sidecar': 300, 'utility': 35},
        {'renderer': 900, 'gpu': 50, 'main': 50},
    ]
    live = {
        'windowShown': False, 'sandboxSession': {
            'record': False, 'completed': True, 'startedAt': 0, 'end': {'at': 25_000},
            'excluded': [[10_000, 15_000]],
            'backlog': {'windows': 2, 'growing': False},
            'gates': [{'id': 'programme', 'status': 'PASS'}],
            'ends': [{'episodeId': 'a', 'summary': {'engine': 'native', 'rateHz': 40, 'ticks': len(rows)}}],
            'trace': {'fences': len(rows), 'inputs': len(inputs)},
            'total': {'staleFrames': 0, 'staleOf': 800, 'inputs': {'firstVisible': {'matched': 20}}},
            'firstVisibleAccounting': {'n': 20, 'lost': 0, 'unexplained': 0},
            'memory': {'spanS': 150, **{key: {'slopeMiBPerMin': 3} for key in budget.PROCESSES}},
            'memorySamples': samples,
        },
    }
    trace = {
        'fences': [25 * i for i in range(len(rows))], 'inputs': inputs,
        'latency': {'clock': {'valid': True, 'offset': 123, 'maxErrorMs': .2},
                    'episodes': [{'episodeId': 'a', 'native': [{'epochMs': 123, 'ticks': rows}],
                                  'tail': {'epochMs': 123, 'ticks': rows[-10:]}}]},
    }
    return live, trace


def summarize(root, live, trace):
    (root / 'live.json').write_text(json.dumps(live))
    if trace is not None:
        (root / 'session-trace.json').write_text(json.dumps(trace))
    return budget.summarize(root)


def test_rollup_uses_active_events_and_a4_receipts(tmp_path):
    live, trace = fixture(tmp_path)
    result = summarize(tmp_path, live, trace)
    assert result['status'] == budget.NOT_MEASURED  # too short, no linked tool or physical clock
    assert result['wallSeconds'] == 25
    assert result['activeSeconds'] == 20
    assert result['activeTickCount'] == result['activeCompletedFrames'] == 800
    assert result['tickP95Ms'] == 20
    assert result['tickHz'] == result['completedFps'] == 40
    assert result['worstActive10sTickHz'] == result['worstActive10sCompletedFps'] == 40
    assert result['a4'] == {'complete': True, 'matched': 20, 'inputs': 20, 'p95Ms': 80,
                            'lost': 0, 'unexplained': 0}
    assert result['memory']['summedSampledRssPeakMiB'] == 865
    assert result['memory']['completeRssSamples'] == 2


def test_growth_over_resets_is_the_last_total_less_the_warm_one(tmp_path):
    live, trace = fixture(tmp_path)
    session = live['sandboxSession']

    def row(at, page):
        return {'at': at, 'processes': {'renderer/1': page, 'gpu/2': 200, 'main/3': 100, 'sidecar/4': 800}}

    session['footprints'] = [row(0, 100) | {'sumMiB': 1200}]
    session['resetCycles'] = [{'warmUp': i == 0, 'baselineDrawn': True, 'resetToVisibleMs': 900, 'afterReset': {'baselineDigest': 'same'},
                               'restSamples': [row(i, 100 + 9 * i)] * 6} for i in range(11)]
    session['resetStillRising'] = True  # a diagnostic, no gate
    session['resetGrowthMiB'] = {'all': {'endLessStart': 999}}
    assert summarize(tmp_path, live, trace)['gates']['resetGrowth'] == budget.PASS
    session['resetCycles'][-1]['restSamples'] = [row(10, 201)] * 6
    assert summarize(tmp_path, live, trace)['gates']['resetGrowth'] == budget.FAIL
    session['resetCycles'].pop()
    assert summarize(tmp_path, live, trace)['gates']['resetGrowth'] == budget.NOT_MEASURED


def test_sustained_overspeed_backlog_and_total_rss(tmp_path):
    live, trace = fixture(tmp_path)
    session = live['sandboxSession']
    session['memorySamples'][0]['utility'] = 7500
    session['backlog']['growing'] = True
    for row in trace['latency']['episodes'][0]['native'][0]['ticks']:
        row['endWall'] = (row['revision'] - 1) / 41
    session['end']['at'] = 24_000
    result = summarize(tmp_path, live, trace)
    assert result['tickHz'] > 40.4 and result['worstActive10sTickHz'] >= 39.6
    for name in ('tickRate', 'backlog', 'sampledAppRss'):
        assert result['diagnostics'][name] == budget.FAIL


def test_sweep_checks_half_open_edges_and_empty_windows():
    assert budget.worst_window_rate(range(0, 30_001, 25), [(0, 30_000)]) == 40
    assert budget.worst_window_rate([0, 10_000], [(0, 10_000)]) == .1
    assert budget.worst_window_rate([0, 10_000.01], [(0, 10_000.01)]) == 0
    assert budget.worst_window_rate([0, 10_000.01], [(0, 10_000)]) == .1
    assert budget.worst_window_rate([], [(0, 10_000)]) == 0
    assert budget.worst_window_rate([0, 10_000], [(0, 9000), (10_000, 19_000)]) is None
    assert budget.active_spans(0, 25, [[12, 15], [8, 13], [-9, 1], [23, 50]]) == [(1, 8), (15, 23)]


@pytest.mark.parametrize('missing', ['clock', 'interiorRevision', 'tailRevision', 'episode', 'trace', 'conflict'])
def test_unproven_tick_coverage_cannot_pass(tmp_path, missing):
    live, trace = fixture(tmp_path)
    episode = trace['latency']['episodes'][0]
    if missing == 'clock':
        del trace['latency']['clock']
    elif missing == 'interiorRevision':
        del episode['native'][0]['ticks'][50]
    elif missing == 'tailRevision':
        episode['tail']['ticks'].pop()
        episode['native'][0]['ticks'].pop()
    elif missing == 'episode':
        trace['latency']['episodes'].clear()
    elif missing == 'conflict':
        episode['tail']['ticks'][0] = {**episode['tail']['ticks'][0], 'tickMs': 23}
    result = summarize(tmp_path, live, None if missing == 'trace' else trace)
    assert result['status'] == budget.NOT_MEASURED
    assert result['gates']['tickRate'] == result['gates']['tickP95'] == budget.NOT_MEASURED
    assert result['tickP95Ms'] is None
    assert result['worstActive10sTickHz'] is None


def test_a4_and_presentation_failures_are_explicit(tmp_path):
    live, trace = fixture(tmp_path)
    for row in trace['inputs']:
        row['firstVisibleMs'] = 100
    session = live['sandboxSession']
    session['firstVisibleAccounting']['unexplained'] = 1
    session['total']['staleFrames'] = 1
    session['record'] = True
    result = summarize(tmp_path, live, trace)
    assert result['status'] == budget.FAIL
    assert result['a4']['p95Ms'] == 100
    for gate in ('a4Latency', 'a4Accounting', 'staleGeometry', 'hiddenRecordingOff'):
        assert result['diagnostics'][gate] == budget.FAIL
    assert result['gates']['tickRate'] == budget.NOT_MEASURED


def test_missing_a4_evidence_never_falls_back_to_cards(tmp_path):
    live, trace = fixture(tmp_path)
    for row in trace['inputs']:
        del row['firstVisibleClassification']
    result = summarize(tmp_path, live, trace)
    assert result['a4']['p95Ms'] is None
    assert result['diagnostics']['a4Latency'] == budget.NOT_MEASURED
    assert result['status'] == budget.NOT_MEASURED


def test_stage_classes_come_from_the_command_not_the_latency():
    ms = {key: 1.0 for key in ('intent', 'dispatch', 'ipc', 'mailbox', 'tick', 'effect', 'publication', 'priorCredit',
                               'pipe', 'relay', 'decode', 'readyToFrame', 'submit', 'fence', 'effectToFence', 'total')}
    cut = {'kind': 'cut', 'episode': 'e', 'seq': 1, 'ms': {**ms, 'worker': 5.0, 'install': 4.0, 'total': 900.0}}
    approach = {'kind': 'cut', 'episode': 'e', 'seq': 2, 'ms': {**ms, 'effect': 800.0, 'total': 50.0}}
    entering = {'kind': 'place', 'episode': 'e', 'seq': 3, 'offScreenFrames': 12, 'ms': ms}
    drill = {'kind': 'move', 'episode': 'e', 'seq': 4, 'ms': ms}
    commands = {('e', 1): {'kind': 'steer', 'first': {'removedSubSamples': 3, 'acceptedHand': {'instrument': 'cusa'}}},
                ('e', 2): {'kind': 'move', 'first': {'removedSubSamples': 0, 'acceptedHand': {'instrument': 'cusa'}}},
                ('e', 3): {'kind': 'place', 'first': {'acceptedHand': {'instrument': 'cusa'}}},
                ('e', 4): {'kind': 'move', 'first': {'acceptedHand': {'instrument': 'cranial_drill'}}}}
    table = budget.stage_table([cut, approach, entering, drill], commands)
    assert set(table) == {'cut, already in contact', 'cut, approaching', 'tool motion, entering the view', 'bone', 'all'}
    assert table['cut, already in contact']['stages']['total (A4)']['p95'] == 900.0
    assert table['cut, already in contact']['stages']['queue: input to tick start']['p50'] == 4.0
    assert table['all']['n'] == 4 and table['all']['stages']['worker']['p99'] == 5.0
    assert table['bone']['stages']['worker']['p50'] is None


def test_physical_effect_clock_includes_input_queue_and_approach():
    in_contact = {'effect': 'removal', 'ms': {'effect': 0.0, 'effectToFence': 40.0, 'total': 90.0}}
    approach = {'effect': 'removal', 'ms': {'effect': 700.0, 'effectToFence': 60.0, 'total': 800.0}}
    free = {'effect': 'move', 'ms': {'effect': 0.0, 'effectToFence': 30.0, 'total': 50.0}}
    assert budget.physical_effect_ms(in_contact, 'cut, already in contact') == 90.0
    assert budget.physical_effect_ms(approach, 'cut, approaching') == 800.0
    assert budget.physical_effect_ms(free, 'tool motion, in view') is None
    assert budget.physical_effect_ms(free, 'tool motion, in contact') == 50.0
    heat = {'effect': 'heat', 'ms': {'effect': 0.0, 'effectToFence': 35.0, 'total': 70.0}}
    assert budget.physical_effect_ms(heat, 'tool motion, in view') == 70.0


def test_clocks_are_reported_by_activity_beside_what_they_leave_out_and_every_outcome():
    ms = {'intent': 1.0, 'dispatch': 0.0, 'ipc': 1.0, 'mailbox': 8.0, 'tick': 20.0}
    contact = {'kind': 'cut', 'episode': 'e', 'seq': 1, 'effect': 'removal', 'ms': {**ms, 'effect': 0.0, 'effectToFence': 40.0, 'total': 70.0}}
    approach = {'kind': 'cut', 'episode': 'e', 'seq': 2, 'effect': 'removal', 'ms': {**ms, 'effect': 700.0, 'effectToFence': 60.0, 'total': 790.0}}
    moved = {'kind': 'move', 'episode': 'e', 'seq': 2, 'effect': 'move', 'ms': {**ms, 'effect': 0.0, 'total': 110.0}}
    commands = {('e', 1): {'kind': 'steer', 'first': {'removedSubSamples': 3}}, ('e', 2): {'kind': 'steer', 'first': {}}}
    inputs = [{'episode': 'e', 'seq': 1, 'kind': 'steer', 'responseClassification': 'applied'},
              {'episode': 'e', 'seq': 2, 'kind': 'steer', 'responseClassification': 'applied'},
              {'episode': 'e', 'seq': 3, 'kind': 'move', 'responseClassification': 'unexplained', 'responseEvidence': 'no frame'}]
    report = budget.clock_report([contact, moved], [contact, approach], commands, inputs)
    assert {k: (v['n'], v['p95'], v['over100']) for k, v in report['clock1ToolResponse'].items()} == {
        'all': (1, 110.0, 1), 'tool motion, in view': (1, 110.0, 1)}
    assert {k: v['p95'] for k, v in report['clock2PhysicalEffect'].items()} == {
        'all': 790.0, 'cut, already in contact': 70.0, 'cut, approaching': 790.0}
    assert (report['clock2FirstContact']['p95'], report['clock2InContact']['p95']) == (790.0, 70.0)
    assert report['approachTravel']['p95'] == 700.0
    assert report['acknowledgement'] == {'n': 2, 'p50': 30.0, 'p95': 30.0, 'p99': 30.0, 'over100': 0}
    assert [(row['outcome'], row['n']) for row in report['outcomes']] == [('applied', 2), ('unexplained', 1)]
    text = budget.clock_text('run', report)
    assert 'approach travel' in text and '1 move unexplained: no frame (seq 3, e)' in text


def test_a_dwell_after_a_feed_is_charged_to_the_physical_clock_only_and_stays_in_the_account():
    dwell = {'kind': 'apply', 'episode': 'e', 'seq': 1, 'effect': 'removal', 'ms': {'effect': 0.0, 'effectToFence': 40.0, 'total': 150.0}}
    commands = {('e', 1): {'kind': 'apply', 'first': {'removedSubSamples': 3, 'acceptedHand': {'instrument': 'cusa'}}}}
    report = budget.clock_report([dwell], [dwell], commands, [])
    assert report['clock1ToolResponse'] == {}
    assert report['clock2PhysicalEffect']['dwell after a feed']['p95'] == 150.0
    assert 'dwell after a feed: n 1, no tool response to draw, charged to clock 2' in budget.clock_text('run', report)


def test_stale_frames_are_classified_by_the_wall_at_the_drawn_pose():
    trace = {'latency': {'episodes': [{
        'native': [{'frames': [{'revision': 10, 'wallRevision': 8}, {'revision': 11, 'wallRevision': 11},
                               {'revision': 12, 'control': True}]}],
        'completed': [{'geometryStale': True, 'poseRevision': 10, 'wallRevision': 8},
                      {'geometryStale': True, 'poseRevision': 11, 'wallRevision': 9},
                      {'geometryStale': True, 'poseRevision': 12, 'wallRevision': 9},
                      {'geometryStale': False, 'poseRevision': 11, 'wallRevision': 11}]}]}}
    assert budget.stale_classes(trace) == {'coherentOlderPair': 1, 'drawnWallOlderThanPose': 1, 'noWallEvidence': 1}


def test_content_staleness_uses_admitted_revision_before_start_and_never_fence_or_decode():
    def stamp(episode, at, revision):
        return dict(episodeId=episode, at=at, revision=revision, stage='native-content-ready')

    def frame(start, pose, field, wall, **extra):
        return dict(frameStartedAt=start, poseRevision=pose, contentRevision=field, wallRevision=wall,
                    fenceAt=start + 50, **extra)

    stages = [stamp('a', 20, 2), stamp('a', 10, 1), stamp('reset', 9, 90),
              dict(episodeId='a', at=15, revision=3, stage='decode')]
    draws = [frame(9, 0, 0, 0), frame(18, 1, 1, 4, geometryStale=True),
             frame(20, 1, 1, 4), frame(21, 1, 1, 4), frame(22, 2, 1, 5),
             frame(23, 2, 2, 4), frame(24, 2, 2, 5, contentLiquidPending=True),
             frame(25, 2, 2, None), frame(26, 2, 2, 6), frame(27, 2, 2, 5)]
    episode = dict(episodeId='a', completed=draws,
                   native=[dict(frames=[dict(revision=1, wallRevision=4)])],
                   tail=dict(frames=[dict(revision=2, wallRevision=5)]))
    trace = dict(latency=dict(episodes=[episode], stages=stages))
    result = budget.content_staleness(trace)
    assert [result[k] for k in ('completed', 'eligible', 'beforeFirst', 'ties')] == [10, 9, 1, 1]
    assert [result[k] for k in ('current', 'stale', 'unknown', 'wallAheadOfPose')] == [3, 4, 2, 1]
    assert [result[k] for k in ('olderPose', 'olderField', 'olderWall', 'liquidPending')] == [1, 2, 2, 1]
    assert result['examples']['olderPose']['target'] == 2
    assert budget.stale_classes(trace)['coherentOlderPair'] == 1
    assert budget.content_staleness(dict(latency=dict(episodes=[episode])))['unknown'] == 10


def test_unmatched_clocks_keep_distinct_reasons_and_first_and_last_power_evidence():
    inputs = [dict(episode='e', seq=1, kind='apply', firstVisibleClassification='applied',
                   responseClassification='unexplained', responseEvidence='no directed stroke or field effect')]
    for seq in (2, 3):
        inputs.append(dict(episode='e', seq=seq, kind='steer', firstVisibleClassification='unexplained',
                           firstVisibleEvidence='tip off screen', responseClassification='applied'))
    result = budget.unmatched_inputs(inputs, {('e', 1): dict(first=dict(electricalJ=.125),
                                                            last=dict(noEffectReason='NO_ELECTRODE_HEAT_DELIVERED'))})
    assert len(result['a4']) == 1 and result['a4'][0]['n'] == 2 and result['a4'][0]['seq'] == 2
    assert len(result['response']) == 1 and result['response'][0]['n'] == 1
    assert result['response'][0]['first'] == {'electricalJ': .125}
    assert result['response'][0]['last'] == {'noEffectReason': 'NO_ELECTRODE_HEAT_DELIVERED'}


def test_sliding_overspeed_between_buckets_has_reproducible_worst_window():
    times = list(range(125, 20000, 25)) + [9500] * 5
    result = budget.sliding_rates(times, [(0, 20000)])
    assert result['min'] == 40 and result['max'] == 40.5
    assert sum(result['maxAt'] <= at < result['maxAt'] + 10000 for at in times) == 405
    assert budget.sliding_rates([], [(0, 9999)]) is None


def test_chunked_receipt_requires_every_part(tmp_path):
    live, trace = fixture(tmp_path)
    (tmp_path / 'trace-0.json').write_text(json.dumps(trace['fences']))
    trace['fences'] = {'tracePages': [0, 1], 'count': 1000}
    assert summarize(tmp_path, live, trace)['worstActive10sCompletedFps'] == 40
    (tmp_path / 'trace-0.json').write_text('[]')
    with pytest.raises(ValueError, match='Incomplete session trace'):
        budget.read_trace(tmp_path)


def test_recording_overhead_is_a_separate_paired_comparison(tmp_path):
    a, b = tmp_path / 'off', tmp_path / 'on'
    a.mkdir()
    b.mkdir()
    live, trace = fixture(tmp_path)
    summarize(a, live, trace)
    live['sandboxSession']['record'] = True
    live['sandboxSession']['recording'] = {'frames': 200, 'seconds': 20, 'failures': 0}
    for tick in trace['latency']['episodes'][0]['native'][0]['ticks']:
        tick['tickMs'] += 2
    summarize(b, live, trace)
    assert budget.recording_overhead(a, b)['onMinusOff']['tickMs'] == 2
    live['sandboxSession']['recording']['failures'] = 1
    (b / 'live.json').write_text(json.dumps(live))
    assert budget.recording_overhead(a, b) == budget.NOT_MEASURED
    live['sandboxSession']['recording']['failures'] = 0
    live['sandboxSession']['programme'] = {'requestedSteps': ['b']}
    (b / 'live.json').write_text(json.dumps(live))
    assert budget.recording_overhead(a, b) == budget.NOT_MEASURED
    del live['sandboxSession']['programme']
    live['sandboxSession']['seed'] = 3
    (b / 'live.json').write_text(json.dumps(live))
    assert budget.recording_overhead(a, b) == budget.NOT_MEASURED
