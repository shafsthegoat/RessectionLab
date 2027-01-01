"""Pen session scores on small made-up ticks. Every wrong reading here once looked plausible."""
import json

import numpy as np
import pytest

from scripts import pen_session as pen
from scripts.realtime_strokes import opening


def tick(i, load=0., took=0, behind=0):
    return dict(revision=i + 1, endWall=(i + 1) / 40 + .01, tickMs=5., behindTicks=behind, admissionBlocked=0.,
                rightReactionN=load, rightRemoved=took, leftReactionN=0., leftRemoved=0)


def contact(held):
    """Down at tick 20, draw until 100, rise from 100, and ``held`` more ticks of load once the pen is clear."""
    clear = 110
    ticks = [tick(i, 1. if 20 <= i < clear + held else 0., 3 if 22 <= i < 106 else 0) for i in range(300)]
    heights = [(i, 30. if i < 18 else 10. - min(i - 18, 6) if i < 100 else 4. + 2 * (i - 100)) for i in range(200)]
    return ticks, heights


def test_a_lift_counts_as_failed_only_when_load_outlasts_the_clear_pen():
    for held, failed in [(0, False), (30, False), (60, True)]:
        ticks, heights = contact(held)
        row, = pen.lifts(heights, ticks, 'right', 40.)
        assert row['failed'] is failed
    # An operator still pressing at the end of the session has not failed to lift.
    ticks = [tick(i, float(i > 20)) for i in range(60)]
    assert pen.lifts([(i, 5.) for i in range(60)], ticks, 'right', 40.) == []


def test_the_way_out_is_not_a_cut_and_a_short_skip_does_not_split_one():
    ticks, heights = contact(0)
    ticks[60]['rightReactionN'] = ticks[60]['rightRemoved'] = 0
    (first, last), = pen.cuts(ticks, ['scalpel'] * 300, heights, 'right')
    assert first == 22 and 100 <= last <= 103
    assert pen.cuts(ticks, ['cusa'] * 300, heights, 'right') == []


def test_rows_that_the_engine_refused_are_still_placed_in_time():
    ticks = [tick(i) for i in range(200)]
    rows = [dict(slot='right', seq=n, kind='sample', epochMs=5e12 + 1000 + 25 * n, position=[0, 0, float(n)]) for n in range(1, 100)]
    log = [[40 + n, n, dict(command='setGoal', goal=dict(slot='right', parameters=dict(poseSampleSeq=float(n))))]
           for n in range(1, 30)]                           # everything from 30 on was refused
    placed = pen.joined(rows, log, ticks)
    assert len(placed) == 99 and all(abs(at - (40 + z)) <= 1 for _, at, z in placed)
    assert pen.joined(rows, [], ticks) == []


@pytest.mark.parametrize('state,change,reason', [
    ('Following', {}, None), ('Still', {}, 'motion'), ('Cutting', {}, 'nothing removed'), ('Cutting', dict(took=1), None),
    ('Following', dict(took=1), 'removal'), ('Delayed', {}, 'on time'), ('Delayed', dict(behind=4), None),
    ('Following', dict(behind=4), 'not shown'), ('Withdrawn', {}, 'inserted'), ('Tracking lost', dict(took=1), None),
    ('Held by tissue', {}, 'no contact'), ('Held by tissue', dict(load=1.), None)])
def test_the_card_is_compared_with_the_engine_tick_it_was_drawn_beside(state, change, reason):
    ticks = [tick(0), tick(1, **change)]
    poses = [dict(right=dict(position=[0, 0, z], inserted=True, contact=False)) for z in (0, 0, 1)]
    removed = dict(right=np.array([t['rightRemoved'] > 0 for t in ticks]))
    found = pen.words([dict(frames=[['e', 2, None, 50., None, dict(right=state)], ['other', 2, None, 60., None, dict(right='Still')]])],
                      'e', ticks, poses, removed)
    assert found['frames'] == 1
    assert found['disagreed'] == (reason is not None) and (reason is None or reason in next(iter(found['byReason'])))


def test_connection_is_judged_over_the_whole_length_of_a_line():
    shape, affine = (80, 8, 8), np.diag([.5, .5, .5, 1.])
    full = 2**64 - 1
    cells = {int(np.ravel_multi_index((i, 4, 4), shape)): full for i in range(80)}

    def cut(keep):
        left = {c: full if keep(n) else 0 for n, c in enumerate(cells)}
        old, new = ({1: 64 * sum(v == 0 for v in grid.values())} for grid in (cells, left))
        return opening((cells, old), (left, new), shape, affine, [0., 2., 2.], [1., 0., 0.], length=30.)
    assert cut(lambda n: False)['connected']
    assert not cut(lambda n: n == 45)['connected']          # a bridge beyond the first 10 mm


def test_launch_declares_the_blade_and_needs_the_real_drive(tmp_path, monkeypatch):
    found = dict(store=tmp_path, package=tmp_path / 'a.ressectionlab', model=tmp_path / 'm', calibration=tmp_path / 'c')
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'left-over')
    tracker, desktop, env = pen.commands(found, tmp_path / 'run', tmp_path / 'local', 1, tmp_path / 's')
    assert env['RESECTIONLAB_NATIVE_EDGE_BALANCE'] == '1' and 'RESECTIONLAB_REFERENCE_PATHS' not in env
    assert '--record-at-start' in tracker and str(tmp_path / 'run/frames') in tracker
    assert desktop[desktop.index('--profile') + 1] == 'rehearse' and '--automation-hidden' not in desktop
    with pytest.raises(SystemExit, match='not connected'):
        pen.room(pen.Path('/Volumes/no-such-drive/store'), 1)
    settings = tmp_path / 'pen.json'
    settings.write_text(json.dumps({k: str(v) for k, v in found.items()}))
    with pytest.raises(SystemExit, match='Missing package'):
        pen.settings(settings)
