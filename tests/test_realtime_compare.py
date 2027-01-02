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


def test_a_step_of_the_system_clock_between_the_engine_and_the_page_is_taken_out():
    episode = dict(native=[dict(epochMs=5000., ticks=[dict(revision=r, endWall=.025 * r) for r in range(400)])])
    for step in (0., 50.):
        stages = [dict(stage='native-pose-ready', revision=r, at=4000. + step + 25 * r + (1 if r % 3 else 9)) for r in range(400)]
        assert compare.clock_step(episode, stages, 1000.) == pytest.approx(step)
    with pytest.raises(ValueError, match='too few poses'):
        compare.clock_step(episode, stages[:50], 1000.)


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
    sides = compare.gather([], [], [run(0), run(1)])['ordinary']
    assert [len(s[0]) for s in sides] == [320, 320]     # 16 of 40: none beside a change, none only for the slower path
    found = compare.compare(sides, 40, draws=200)['statistics']
    assert all(s['difference'] == pytest.approx(50.) and s['resolved'] for s in found.values())


def simulated(rng, usual, level=0.):
    return {10 * k + i: usual[k, i] + level + rng.normal(0, 3) for k in range(60) for i in range(10)}


def test_the_interval_covers_no_difference_and_finds_a_real_one():
    rng = np.random.default_rng(4)
    covered = dict(mean=0, slow=0)
    for trial in range(40):
        usual = rng.gamma(4., 12., size=(60, 10)) + rng.normal(0, 8, (60, 1))     # a stretch has its own level
        sides = [[simulated(rng, usual)] for _ in range(2)]
        found = compare.compare(sides, 10, draws=200, seed=trial)['statistics']
        for k in covered:
            covered[k] += not found[k]['resolved']
    assert min(covered.values()) >= 34
    sides[1] = [simulated(rng, usual, 5.)]
    found = compare.compare(sides, 10, draws=400)
    assert found['statistics']['mean']['resolved'] and found['statistics']['slow']['resolved']
    assert 'not resolved' in compare.table(dict(ordinary=compare.compare([sides[0], sides[0]], 10, draws=100)))


def test_runs_of_one_path_that_differ_as_a_whole_are_not_taken_for_a_difference_of_paths():
    rng = np.random.default_rng(7)
    usual = rng.gamma(4., 12., size=(60, 10))
    wrong = {1: 0, 4: 0}
    for trial in range(30):
        for runs in wrong:
            sides = [[simulated(rng, usual, level) for level in rng.normal(0, 3, runs)] for _ in range(2)]
            wrong[runs] += compare.compare(sides, 10, draws=200, seed=trial)['statistics']['mean']['resolved']
    assert wrong[1] > 20 and wrong[4] <= 8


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
    mostly = at > 4000          # slow for four fifths of the run: the quick frames still say what fast is
    state = realtime_clock.read_states(np.stack([at, np.where(mostly, 12.5, 6.5)], 1))
    assert [state(t) for t in (2000., 15000.)] == ['fast', 'slow']
    assert realtime_clock.read_states(np.zeros((3, 2)))(0.) == 'unknown'
