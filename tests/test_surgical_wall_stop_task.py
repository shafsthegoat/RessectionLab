"""Wall-sector continue/stop task: operator-only controllers, privileged baselines and leakage checks."""
import numpy as np
import pytest

pytest.importorskip('gymnasium')
from resectionlab import surgical_wall_stop_task as task


def pair_seeds():
    distribution = task.truth_distribution()
    found = {}
    for seed in range(task.TRUTH_SEED_BASE['heldout'], task.TRUTH_SEED_BASE['heldout'] + 400):
        sample = distribution.sample(seed)
        found.setdefault(sample['lesionShiftCells'], seed)
    return found


def test_geometry_is_declared_and_estimate_has_an_intratumoural_tract_option():
    assert task.geometry(7) == task.geometry(7)
    scene, layout = task.estimate_scene(7)
    assert scene.shape == task.SHAPE and set(np.unique(scene.labels)) <= {0, 1, 2, 3}
    assert (scene.labels[:, :, :task.ROOF] == 0).all()
    overlaps = [layout['tractZ'] < task.ROOF + n for n in layout['lengths']]
    assert any(task.geometry(p)['tractZ'] < task.ROOF + max(task.geometry(p)['lengths']) for p in range(10))
    assert isinstance(overlaps[0], bool)
    assert set(task.SPLIT['train']).isdisjoint(task.SPLIT['heldout'])


def test_episode_runs_through_the_shared_executor_and_scores_privately():
    env = task.make_env(3)
    features = env.reset(11)
    assert features.shape == (len(task.ACTIONS), task.FEATURE_COUNT)
    assert list(env.mask()) == [True, True, True, True, False, True]
    _, reward, done, receipt = env.step(0)
    assert receipt['attempted'] == 4 and not done and np.isfinite(reward)
    assert env.mask()[4]                                   # The last advanced sector can now be probed.
    env.step(4)
    assert env.probes[0] in ('model_estimate_response', 'model_estimate_no_response', 'unknown')
    env.step(5)
    result = env.evaluation()
    assert env.done and result['stopped'] and result['targetRemovedMm3'] >= 0
    assert set(result) >= {'tractMembershipRemovedMm3', 'intratumouralTractRemovedMm3', 'truthSample'}
    fork = env.fork()
    assert fork.env.inner.engine is not env.env.inner.engine


@pytest.mark.parametrize('policy', [task.scripted_band, task.observation_greedy])
def test_operator_baselines_do_not_read_hidden_truth(policy):
    seeds = pair_seeds()
    report = task.controller_leakage(task.make_env, policy, 41, seeds[-1], seeds[1])
    assert not report['leak'], report


def test_a_controller_that_reads_the_truth_is_flagged():
    seeds = pair_seeds()

    def cheat(env):
        return 0 if env.env.evaluation()['truthSample']['lesionShiftCells'] < 0 else 5
    assert task.controller_leakage(task.make_env, cheat, 41, seeds[-1], seeds[1])['leak']


def test_privileged_baselines_use_forks_without_touching_the_episode():
    env = task.make_env(3)
    env.reset(11)
    before = (env.env.inner.engine.state_id, list(env.depth), env.decisions)
    assert task.privileged_oracle(env) in range(len(task.ACTIONS))
    assert task.privileged_beam(env, depth=2, width=2) in range(len(task.ACTIONS))
    assert (env.env.inner.engine.state_id, list(env.depth), env.decisions) == before
