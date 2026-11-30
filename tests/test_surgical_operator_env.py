"""Operator observation, hidden-truth episodes and the reusable counterfactual leakage check."""
import json

import numpy as np
import pytest

pytest.importorskip('gymnasium')
from resectionlab import surgical_functional_mapping as fm
from resectionlab.surgical_operator_env import (ANATOMY_SENSOR_FIELDS, OperatorConfig, OperatorSurgicalEnv,
                                                TruthDistribution, counterfactual_leakage, perturb)
from resectionlab.surgical_rl_env import RLConfig
from resectionlab.surgical_rl_rewards import MembershipRewardConfig
from resectionlab.surgical_scene import SurgicalScene
from resectionlab.surgical_vessel_bleeding import _runs

SHAPE = (8, 8, 12)
PRIVILEGED = ('metrics', 'goal', 'local', 'cleanup', 'source_labels', 'source_removed', 'source_memberships',
              'procedure_costs')


def estimate():
    labels = np.zeros(SHAPE, np.uint16)
    labels[:, :, 3:] = 1
    tract = np.zeros(SHAPE, bool); tract[1:7, 1:7, 7] = True
    labels[tract] = 2
    labels[3, 3, 3:8] = 3                       # The lesion column crosses the tract plane.
    regions = [dict(id=1, name='Cerebral white matter', material='soft_tissue'),
               dict(id=2, name='CSTs (tract)', material='soft_tissue'),
               dict(id=3, name='Generated lesion', material='tumor', target=True)]
    properties = {fm.PROPERTY: fm.declaration(),
                  'hostTractMembershipV1': {'frame': 'source-working-grid', 'regions': {
                      'CSTs (tract)': _runs(np.flatnonzero(tract))}}}
    return SurgicalScene(labels, np.diag([3., 3., 3., 1.]), regions,
                         {'kind': 'generated-control', 'provenance': 'operator test geometry'}, properties)


def distribution(**kwargs):
    return TruthDistribution(lesion_labels=(3,), background_label=1, **kwargs)


def make(**kwargs):
    return OperatorSurgicalEnv(estimate(), truth=distribution(**kwargs), config=RLConfig(require_critical_coverage=False, max_healthy_removed_mm3=1000.),
                               reward_config=MembershipRewardConfig(), operator=OperatorConfig())


def pose(z, x=9.):
    return {'position': [x, 9., z], 'quaternion': [0., 0., 0., 1.]}


def act(operation, **extra):
    return {'slot': 'left', 'operation': operation, 'duration': extra.pop('duration', .1), **extra}


PREFIX = [act('exchange', instrument='cusa', parameters={'radiusMm': 1.}), act('place', pose=pose(-5.)),
          act('apply', pose=pose(15.), duration=1.), act('withdraw', duration=1.),
          act('exchange', instrument='subcortical_probe'), act('move', pose=pose(-5.)),
          act('apply', pose=pose(15.), duration=1., parameters={'amplitudeMa': 5., 'pulseWidthUs': 500., 'frequencyHz': 400.}),
          act('withdraw', duration=1.)]


def seeds_with_different_truth(env):
    rows = {}
    for seed in range(200):
        sample = env.truth.sample(seed)
        rows.setdefault((sample['lesionShiftCells'], sample['tractShiftCells']), seed)
    return rows


def test_operator_observation_and_info_hold_no_privileged_values():
    env = make()
    obs, info = env.reset(seed=4)
    assert env.observation_space.contains(obs)
    assert not set(PRIVILEGED) & set(obs) and not set(PRIVILEGED) & set(info)
    assert set(info) == {'schema', 'environmentId', 'observation_mode', 'outcome', 'attempts', 'invalid_actions',
                         'policy_input_contract'}
    text = json.dumps(info)
    assert 'registration' not in text and 'tumor' not in text and 'Shift' not in text
    evaluation = env.evaluation()
    assert evaluation['truthSample'] == env.truth.sample(4) and 'membershipHarm' in evaluation
    assert evaluation['truthSceneId'] != env.estimate.identity or evaluation['truthSample']['lesionShiftCells'] == 0
    with pytest.raises(ValueError, match='OPERATOR_RESET_REQUIRES_SEED'):
        env.reset()


def test_truth_is_a_declared_seeded_perturbation_of_the_estimate():
    scene = estimate()
    sample = {'lesionShiftCells': 1, 'tractShiftCells': -1, 'registrationOffsetMm': [0., 0., 0.], 'seed': 0}
    truth = perturb(scene, distribution(), sample)
    assert np.array_equal(truth.labels == 0, scene.labels == 0)            # Air stays air.
    assert np.array_equal(np.argwhere(truth.labels == 3), np.argwhere(scene.labels == 3) + [0, 0, 1])
    assert (truth.labels[:, :, 6] == 2).sum() == 35 and not (truth.labels[:, :, 7] == 2).any()
    plane = np.zeros(SHAPE, bool); plane[1:7, 1:7, 6] = True               # Membership keeps the overlap.
    assert truth.properties['hostTractMembershipV1']['regions']['CSTs (tract)'] == _runs(np.flatnonzero(plane))
    env = make()
    assert env.truth.sample(9) == env.truth.sample(9) and len(seeds_with_different_truth(env)) == 9
    with pytest.raises(ValueError, match='probability'):
        distribution(lesion_shift=((0, .5),))


FIXED_REGISTRATION = dict(registration_sd_mm=0., registration_max_mm=0.)


def test_counterfactual_pair_leaks_nothing_before_a_sensor_reading():
    # Same registration, different lesion and tract: only tissue sensors may differ, and only after reading.
    seeds = seeds_with_different_truth(make(**FIXED_REGISTRATION))
    report = counterfactual_leakage(make(**FIXED_REGISTRATION), make(**FIXED_REGISTRATION), PREFIX,
                                    seed_a=seeds[(0, 0)], seed_b=seeds[(1, 1)], allowed=ANATOMY_SENSOR_FIELDS)
    assert report['leaks'] == [], report
    assert report['divergedAt'] is None or report['divergedAt'] > 0
    # A tract one cell shallower answers the probe: the first difference is that reading.
    report = counterfactual_leakage(make(**FIXED_REGISTRATION), make(**FIXED_REGISTRATION), PREFIX,
                                    seed_a=seeds[(0, 0)], seed_b=seeds[(0, -1)], allowed=ANATOMY_SENSOR_FIELDS)
    assert report['divergedAt'] == 7 and report['leaks'] == [] and 'stimulation' in report['fields'], report
    # With registration error the navigation display is the first (legitimate) sensor to differ.
    seeds = seeds_with_different_truth(make())
    report = counterfactual_leakage(make(), make(), PREFIX, seed_a=seeds[(0, 0)], seed_b=seeds[(1, 1)])
    assert report['leaks'] == [] and set(report['fields']) <= {'navigation', 'estimate_local'}, report


def test_the_helper_catches_a_leaky_observation():
    class Leaky(OperatorSurgicalEnv):
        def _observe(self):
            return {**super()._observe(), 'residual': np.array([self.inner.measurements['tumor_removed_mm3']])}
    seeds = seeds_with_different_truth(make(**FIXED_REGISTRATION))
    leaky = lambda: Leaky(estimate(), truth=distribution(**FIXED_REGISTRATION),
                          config=RLConfig(require_critical_coverage=False, max_healthy_removed_mm3=1000.),
                          reward_config=MembershipRewardConfig())
    report = counterfactual_leakage(leaky(), leaky(), PREFIX, seed_a=seeds[(0, 0)], seed_b=seeds[(1, 0)])
    assert 'residual' in report['leaks'], report


def test_masks_use_the_observation_only_and_forks_snapshots_are_independent():
    env = make(); obs, _ = env.reset(seed=4)
    masks = OperatorSurgicalEnv.action_masks_from_observation(obs)
    assert masks.shape == (2, 12) and masks.all(axis=None) == False  # noqa: E712 - release needs a grip.
    for action in PREFIX[:3]:
        obs = env.step_action(action)[0]
    assert not OperatorSurgicalEnv.action_masks_from_observation(obs)[0][8]   # Inserted: no exchange.
    fork = env.fork()
    record = json.loads(json.dumps(env.snapshot(), allow_nan=False))
    fork.step_action(PREFIX[3])
    assert len(env.inner.attempts) == 3 and len(fork.inner.attempts) == 4
    again = make(); restored, _ = again.restore(record)
    current = env._observe()
    for key in current:
        np.testing.assert_array_equal(restored[key], current[key])
    assert again.evaluation()['metrics'] == env.evaluation()['metrics']
