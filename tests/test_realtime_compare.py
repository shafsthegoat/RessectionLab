"""The comparison of two viewer paths on the same engine work (scripts/realtime_compare.py)."""
import numpy as np
import pytest

from scripts import realtime_clock, realtime_compare as compare


def frames(*rows):
    return [dict(zip(('poseRevision', 'contentRevision', 'fenceAt'), r)) for r in rows]


def test_a_response_ends_at_the_first_finished_picture_that_shows_its_tick_or_a_later_one():
    drawn = frames((3, 1, 130.), (2, 1, 90.), (5, 4, 210.), (5, None, 250.), (6, 6, float('nan')))
    assert compare.first_answers([(2, 50.), (3, 75.), (4, 100.), (6, 150.)], drawn, 'poseRevision') == [
        (2, 50., 90.), (3, 75., 130.), (4, 100., 210.), (6, 150., None)]
    assert compare.first_answers([(2, 50.)], drawn, 'contentRevision') == [(2, 50., 210.)]


def test_a_response_that_spans_a_change_of_path_is_left_out():
    replay = dict(switches=[[0., 0, False], [1000., 40, True], [2000., 80, False]])
    assert compare.arms(dict(ms=50.), replay, 900.) is False
    assert compare.arms(dict(ms=150.), replay, 900.) is None
    assert compare.arms(dict(ms=50.), replay, 1500.) is True
    assert compare.arms(dict(ms=50.), replay, 2500.) is False


def test_runs_of_opposite_phase_give_every_tick_once_to_each_path():
    def run(phase):
        switches = [[1000. * k, 40 * k, bool((k + phase) % 2)] for k in range(20)]
        rows = [dict(revision=r, start=25. * r + 1, ms=20. + 50 * ((r // 40 + phase) % 2)) for r in range(800)]
        return dict(replay=dict(switches=switches, switchTicks=40), rows=dict(ordinary=rows, physical=rows))
    sides = compare.gather([], [], [run(0), run(1)], 40)['ordinary']
    assert [sum(map(len, s.values())) for s in sides] == [320, 320]     # 16 of 40: none beside a change, none only for the slower path
    found = compare.compare(sides, draws=200)['statistics']
    assert all(s['difference'] == pytest.approx(50.) and s['resolved'] for s in found.values())


def test_the_interval_covers_no_difference_and_finds_a_real_one():
    rng = np.random.default_rng(4)
    covered = 0
    for trial in range(40):
        usual = rng.gamma(4., 12., size=(60, 10)) + rng.normal(0, 8, (60, 1))     # a stretch has its own level
        sides = [{k: list(usual[k] + rng.normal(0, 3, 10)) for k in range(60)} for _ in range(2)]
        covered += not compare.compare(sides, draws=200, seed=trial)['statistics']['mean']['resolved']
    assert covered >= 34
    sides[1] = {k: [v + 5 for v in row] for k, row in sides[1].items()}
    assert compare.compare(sides, draws=400)['statistics']['mean']['resolved']
    assert 'not resolved' in compare.table(dict(ordinary=compare.compare([sides[0], sides[0]], draws=100)))


def test_runs_that_did_other_work_are_refused():
    runs = [dict(run=n, replay=dict(digest=d)) for n, d in (('a', 'x'), ('b', 'x'), ('c', 'y'))]
    assert compare.same_work(runs[:2]) == 'x'
    with pytest.raises(ValueError, match="'c': 'y'"):
        compare.same_work(runs)
    with pytest.raises(ValueError, match='same work'):
        compare.same_work([dict(run='a', replay={})])


def test_the_clock_state_is_read_from_the_time_a_frame_takes():
    at = np.arange(0., 20000., 25.)
    slow = (at > 8000) & (at < 12000)
    state = realtime_clock.read_states(np.stack([at, np.where(slow, 21., 8.)], 1))
    assert [state(t) for t in (4000., 10000., 15000.)] == ['fast', 'slow', 'fast']
    assert state(30000.) == 'unknown'
    assert realtime_clock.read_states(np.zeros((3, 2)))(0.) == 'unknown'
