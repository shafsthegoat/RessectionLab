import json
import pytest

from scripts.realtime_occupancy import (Timeline, frame_checks, linked_responses, messages, scheduler,
                                       stats, trace_events)


def test_disjoint_duty_reentrant_poll_and_worker_wait():
    # Draw in a successful poll. An unrelated task overlaps the second
    # callback. The worker's thirteen ms round trip is not a page task.
    t = Timeline([(0, 5, 'other'), (0, 2, 'apply'), (2, 5, 'prepare'), (15, 23, 'other'),
                  (15, 19, 'install'), (18, 22, 'fence'), (19, 21, 'draw'), (21, 22, 'depth')])
    assert t.times(0, 25) == dict(apply=2, prepare=3, idle=12, install=3, fence=1, draw=2, depth=1, other=1)
    assert t.busy(0) == 13
    assert t.task(5) == 'idle'
    assert t.task(-.1) == 'idle'
    assert list(t.parts(17, 21)) == [(17, 18, 'install'), (18, 19, 'fence'), (19, 21, 'draw')]
    assert t.task(23) == 'idle'
    with pytest.raises(ValueError, match='Invalid'):
        Timeline([(10, 3, 'draw')])


def test_use_actual_scheduler_thread_and_clock_marks(tmp_path):
    marker = dict(pid=7, start=dict(name='a', at=5), end=dict(name='b', at=55))
    (tmp_path/'page-clock.json').write_text(json.dumps(marker))
    events = [dict(pid=7, tid=9, name='thread_name', args=dict(name='CrRendererMain')),
              dict(pid=7, tid=9, name='a', ts=105000), dict(pid=7, tid=9, name='b', ts=155000),
              *[dict(pid=p, tid=t, name='RunTask', ph='X', ts=117000, dur=1350) for p, t in ((7, 9), (4, 9), (7, 12))]]
    path = tmp_path/'page-trace.json'
    path.write_text(json.dumps(dict(traceEvents=events)))
    assert list(trace_events(path)) == events
    spans, info = scheduler(tmp_path)
    assert info['tasks'] == 1
    assert len(spans) == 1 and spans[0][0] == 17 and spans[0][1] == pytest.approx(18.35)
    events.pop(2)
    path.write_text(json.dumps(dict(traceEvents=events)))
    with pytest.raises(ValueError, match='clock anchors'):
        scheduler(tmp_path)
    path.write_text('{"traceEvents": [')
    with pytest.raises(ValueError, match='Incomplete'):
        list(trace_events(path))


def test_trace_exact_response_publication_including_missing_and_uncertain_samples():
    t = Timeline([(7, 11, 'depth'), (12, 14, 'install'), (15, 16, 'draw'), (16, 23, 'depth')])
    key = dict(episodeId='episode', revision=5)
    period = dict(inputAt=1, frameStartedAt=15, submittedAt=16, fenceAt=24)
    latency = dict(relay=[dict(**key, kind=k, at=1010, queueMs=.5, sendMs=.1) for k in ('unit', 'pose')],
                   stages=[dict(**key, stage='page-handler', family='unit', at=12, ms=3)],
                   frameTiming=[dict(fenceSubmittedAt=16, checks=dict(firstAt=23, count=2), completionAt=24, serial=17)],
                   episodes=[dict(episodeId='episode', commands=[dict(seq=7, kind='exchange')], firstVisible=[],
                                  drawnTool=[dict(seq=7, effect='pose', revision=3, frameSerial=17,
                                                  timing=dict(poseRevision=5, stamps=dict(**period,
                                                              drawnPose=dict(mainReceivedEpochMs=1009.5))))])])
    units, missing = messages(latency, {'episode': dict(offset=1000, maxErrorMs=.2)}, t)
    assert missing == dict(pageOnly={}, mainOnly={'pose': 1})
    msg = units['episode', 'unit', 5]
    assert msg['post'] == 10 and msg['handler'] == 12 and msg['relay'] == {'idle': 1, 'depth': 1}
    assert msg['atPost'] == 'depth' and msg['uncertain'] is False
    assert stats([msg])['busyShare'] == pytest.approx(11/25)
    row = dict(episode='episode', kind='tool', seq=7, linked=True, ms=101, effectTick=3, frameSerial=17,
               effect='pose', tickStartAt=2, **period)
    groups, unknown = linked_responses(dict(responseLinks=[row, dict(row, linked=False), dict(row, ms=97, fenceAt=29)]),
                                      latency, units, frame_checks(latency, t), t)
    assert unknown == {'exchange or placement fast': 1}
    assert groups['exchange or placement slow']['fence']['meanUntilFirstCheckMs'] == {'depth': 7}
    assert groups['exchange or placement slow']['links'][0]['revision'] == 5
