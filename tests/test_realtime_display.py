"""The display audit uses recorded frame serials and the actual winning commands."""
import pytest

from scripts.realtime_display import agreement, display_report, fence_bounds


def frame(**extra):
    row = dict(serial=32, poseRevision=7, requiredGeometry=5, contentRevision=5,
               frameStartedAt=110, at=112, fenceAt=140, wallRevision=4,
               gpuTimingSupported=True, trigger='install')
    return {**row, **extra}


def episode(*completed):
    ticks = [dict(revision=i, leftRemoved=0, rightRemoved=int(i == 4)) for i in range(1, 10)]
    frames = [dict(revision=i, wallRevision=w) for i, w in [(1, 1), (4, 4), (5, 4), (8, 8), (9, 8)]]
    return dict(episodeId='A', native=[dict(ticks=ticks, frames=frames)], commands=[dict(seq=1, kind='move')],
                completed=list(completed))


def test_coherent_hold_and_between_unit_pose():
    pair = frame(poseRevision=5, geometryStale=True)
    a = agreement([episode(pair, frame())])
    assert a['paired'] == 2 and a['independent'] == 1
    assert a['declared'] == 2 and a['poseAheadOfField'] == 1
    assert a['mismatched'] == a['unknown'] == 0
    assert agreement([episode(frame(requiredGeometry=None))])['unknown'] == 1


def test_mismatch_cannot_hide_behind_stale_flag_or_identical_wall():
    a = agreement([episode(frame(poseRevision=8, wallRevision=4, requiredGeometry=8, geometryStale=False),
                           frame(wallRevision=8), frame(poseRevision=5, wallRevision=4, contentRevision=4))])
    assert (a['olderWall'], a['newerWall'], a['olderGeometry']) == (1, 1, 2)
    assert a['mismatched'] == a['completed'] == 3
    assert a['examples']['olderWall']['expectedWall'] == 8


def test_missing_wall_after_first_edit_or_missing_ticks_are_unknown():
    before = frame(poseRevision=1, requiredGeometry=1, wallRevision=None)
    after = frame(poseRevision=5, wallRevision=None)
    results = agreement([episode(before, after)], intact_start=True)
    assert results['beforeFirstCut'] == 1 and results['unknown'] == 1
    assert agreement([episode(before)])['unknown'] == 1
    incomplete = episode(before)
    incomplete['native'][0]['ticks'].pop(0)
    assert agreement([incomplete], intact_start=True)['unknown'] == 1
    assert agreement([episode(frame(), before)], intact_start=True)['unknown'] == 1


def timing(**extra):
    return dict(dict(serial=32, fenceSubmittedAt=120, completionAt=140,
                     checks=dict(firstAt=124, count=4, lastTimeoutAt=138)), **extra)


def test_fence_brackets_never_subtract_the_observer_from_the_clock():
    bounds = fence_bounds(frame(), timing())
    assert bounds == dict(beforeFlush=8, flushToPoll=20, firstCheck=4, unsignalled=18, pollUpper=2)
    first_hit = timing(checks=dict(firstAt=140, count=1, lastTimeoutAt=None))
    assert fence_bounds(frame(), first_hit)['pollUpper'] == 20
    assert fence_bounds(frame(), {}) == {}


@pytest.mark.parametrize('other', [timing(serial=33), timing(completionAt=141), timing(fenceSubmittedAt=111),
                                   timing(checks=dict(firstAt=123, count=3, lastTimeoutAt=None)),
                                   timing(checks=dict(firstAt=123, count=1, lastTimeoutAt=135))])
def test_misjoined_and_backwards_stamps_are_unmeasured(other):
    assert fence_bounds(frame(), other) == {}


def test_only_matched_field_and_timer_can_explain_a_response():
    stages = [dict(stage=s, episodeId='A', revision=r, at=t, ms=ms, serial=32)
              for s, r, t, ms in [('viewer-install', 4, 82, 5), ('viewer-install', 5, 90, 12),
                                  ('native-content-ready', 5, 103, 0), ('depth-ray', 7, 113, 4)]]
    trace = dict(latency=dict(stages=stages, episodes=[episode(frame())],
                              frameTiming=[timing(), dict(serial=32, gpuMs=9)]))
    detail = dict(episode='A', seq=1, effectTick=4, frameSerial=32, ms=dict(readyToFrame=30))
    effect = dict(detail, linked=True, kind='physical', effect='removal', fenceAt=140, ms=140)
    summary = dict(firstDelivery=dict(rows=[detail]), responseLinks=[effect, dict(effect, linked=False)])
    d = display_report(summary, trace, dict(ends=[]))
    times = d['slow']['physical']['times']
    assert times['applyToInstall']['mean'] == 10
    assert times['installBeforeDraw']['mean'] == 12
    assert times['preparedToDraw']['mean'] == 8
    assert times['contentToFrame']['mean'] == 7
    assert times['depthBeforeFlush']['mean'] == 4
    assert d['depthReadouts'] == dict(unlabelled=1)
    assert times['gpuElapsed']['mean'] == 9
    assert d['slow']['physical']['n'] == 1
    stages[-1].update(at=127, family='submitted')
    deferred = display_report(summary, trace, dict(ends=[]))
    assert deferred['depthReadouts'] == dict(submitted=1)
    assert deferred['slow']['physical']['times']['depthBeforeFlush']['mean'] == 0
    stages[-1]['revision'] = 8
    detail['effectTick'] += 1
    trace['latency']['frameTiming'].pop()
    after = display_report(summary, trace, dict(ends=[]))
    assert after['depthReadouts'] == dict(unmatched=1)
    times = after['slow']['physical']['times']
    assert {'depth', 'gpuElapsed', 'applyToInstall'}.isdisjoint(times)


def test_previous_fence_and_worker_wait_are_nested_not_new_clock_stages():
    earlier = frame(serial=31, poseRevision=4, contentRevision=4, at=83, fenceAt=109, frameStartedAt=80)
    stages = [dict(stage=s, episodeId='A', revision=5, at=t, ms=ms, serial=31, gpuBusy=True, workerMs=5)
              for s, t, ms in [('native-pose-ready', 84, 8), ('viewer-install', 92, 12),
                               ('native-content-ready', 104, 0)]]
    trace = dict(latency=dict(stages=stages, episodes=[episode(earlier, frame())]))
    detail = dict(episode='A', seq=1, effectTick=4, frameSerial=32, ms=dict(readyToFrame=30))
    effect = dict(detail, linked=True, kind='physical', effect='removal', fenceAt=140, ms=140)
    summary = dict(firstDelivery=dict(rows=[detail]), responseLinks=[effect])
    d = display_report(summary, trace, dict(ends=[]))
    stats = d['slow']['physical']['times']
    assert stats['poseReady']['mean'] == 8
    assert stats['poseWork']['mean'] == 5
    assert stats['priorFenceWhenReady']['mean'] == 5
    assert stats['priorFenceToDraw']['mean'] == 1
    assert stats['preparedToDraw']['mean'] == 6
    assert sum(stats[k]['mean'] for k in ('applyToInstall', 'installBeforeDraw', 'preparedToDraw')) == 30


def test_winning_motion_and_removal_keep_their_own_publications_even_on_one_frame():
    from scripts.realtime_display import delivery_times

    event = dict(inputAt=5, frameStartedAt=110, submittedAt=112, fenceAt=140)
    link = dict(event, effectAt=30, effect='move')
    stamps = dict(event, drawnPose=dict(publishedEpochMs=1050, mainReceivedEpochMs=1049, rendererAt=65),
                  field=dict(publishedEpochMs=1070, mainReceivedEpochMs=1071, rendererAt=86),
                  poseAdmittedAt=105, fieldAppliedAt=88)
    hand = delivery_times(link, stamps, 1000)
    field = delivery_times(dict(link, effect='removal'), stamps, 1000)
    assert hand == dict(effectToDrawnPublication=20, pipe=-1, relay=16, pageToReady=40, readyToStart=5)
    assert field == dict(effectToDrawnPublication=40, pipe=1, relay=15, pageToReady=2, readyToStart=22)
    assert sum(hand.values()) == sum(field.values()) == 110-30
    assert delivery_times(link, dict(stamps, fenceAt=141), 1000) == {}
    assert delivery_times(link, stamps, None) == {}
    assert delivery_times(link, dict(stamps, poseAdmittedAt=None), 1000) == {}


def test_pose_lane_cannot_hide_an_unsent_pose_behind_the_next_complete_unit():
    from scripts.realtime_display import pose_delivery

    def received(*quanta):
        return dict(loops=['ignored', 'a'], poses=[[0, 0, 1], *[[q*25, 1, q] for q in quanta]])

    assert pose_delivery(received(1, 2, 3), 'a', 3)['complete']
    skipped = pose_delivery(received(1, 3), 'a', 3)
    assert (skipped['missing'], skipped['first']) == (1, (1, 3))
    assert pose_delivery(received(2), 'a', 3)['missing'] == 2
    assert not pose_delivery(received(1, 2, 2, 3), 'a', 3)['complete']
    assert not pose_delivery(received(1, 3, 2), 'a', 3)['complete']
    assert pose_delivery(received(1, 2), 'unknown', 2) is None
    with pytest.raises(ValueError, match='revision'):
        pose_delivery(received(1, 3), 'a', 2)
