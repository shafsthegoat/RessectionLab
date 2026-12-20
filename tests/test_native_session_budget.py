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
    assert result['status'] == budget.PASS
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
        assert result['gates'][name] == budget.FAIL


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
        assert result['gates'][gate] == budget.FAIL
    assert result['gates']['tickRate'] == budget.NOT_MEASURED


def test_missing_a4_evidence_never_falls_back_to_cards(tmp_path):
    live, trace = fixture(tmp_path)
    for row in trace['inputs']:
        del row['firstVisibleClassification']
    result = summarize(tmp_path, live, trace)
    assert result['a4']['p95Ms'] is None
    assert result['gates']['a4Latency'] == budget.NOT_MEASURED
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


def test_physical_effect_clock_starts_at_the_input_in_contact_and_at_the_effect_after_approach():
    in_contact = {'effect': 'removal', 'ms': {'effect': 0.0, 'effectToFence': 40.0, 'total': 90.0}}
    approach = {'effect': 'removal', 'ms': {'effect': 700.0, 'effectToFence': 60.0, 'total': 800.0}}
    free = {'effect': 'move', 'ms': {'effect': 0.0, 'effectToFence': 30.0, 'total': 50.0}}
    assert budget.physical_effect_ms(in_contact, 'cut, already in contact') == 90.0
    assert budget.physical_effect_ms(approach, 'cut, approaching') == 60.0
    assert budget.physical_effect_ms(free, 'tool motion, in view') is None
    assert budget.physical_effect_ms(free, 'tool motion, in contact') == 50.0


def test_stale_frames_are_classified_by_the_wall_at_the_drawn_pose():
    trace = {'latency': {'episodes': [{
        'native': [{'frames': [{'revision': 10, 'wallRevision': 8}, {'revision': 11, 'wallRevision': 11},
                               {'revision': 12, 'control': True}]}],
        'completed': [{'geometryStale': True, 'poseRevision': 10, 'wallRevision': 8},
                      {'geometryStale': True, 'poseRevision': 11, 'wallRevision': 9},
                      {'geometryStale': True, 'poseRevision': 12, 'wallRevision': 9},
                      {'geometryStale': False, 'poseRevision': 11, 'wallRevision': 11}]}]}}
    assert budget.stale_classes(trace) == {'coherentOlderPair': 1, 'drawnWallOlderThanPose': 1, 'noWallEvidence': 1}
