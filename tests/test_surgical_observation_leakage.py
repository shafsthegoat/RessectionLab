"""The stricter counterfactual leakage check, against scripted environment pairs (no engine).

The pinned ``surgical_operator_env.counterfactual_leakage`` is only called here, never changed; these
cases show the two limits documented in docs/rl-observation-gap.md and that the strict check catches them.
"""
import numpy as np

from resectionlab.surgical_observation_leakage import CONTACT_CLASS, refusal_class, strict_counterfactual_leakage
from resectionlab.surgical_operator_env import SENSOR_FIELDS, counterfactual_leakage


class Scripted:
    """An environment whose observations and outcomes follow a script indexed by step (0 is the reset)."""

    def __init__(self, script):
        self.script, self.index = script, 0

    def _frame(self):
        row = self.script[self.index]
        status, code = row.get('outcome', (None, None))
        obs = {'navigation': np.array([row.get('navigation', 0.)]), 'slots': np.array([row.get('slots', 0.)]),
               'last_outcome': np.array([['accepted', 'partial', 'rejected'].index(status) if status else -1])}
        info = {'schema': 'scripted', 'outcome': None if status is None else {'status': status, 'reasonCode': code}}
        return obs, info

    def reset(self, seed):
        self.index, self.seed = 0, seed
        return self._frame()

    def step_action(self, action):
        self.index += 1
        obs, info = self._frame()
        return obs, 0., self.index == len(self.script) - 1, False, info

    def evaluation(self):
        return {'truthSample': {'seed': self.seed, 'registrationOffsetMm': float(self.seed)}}

    @staticmethod
    def action_masks_from_observation(observation):
        return np.asarray(observation['slots']) > 0


def pair(script_a, script_b, actions=3):
    return Scripted(script_a), Scripted(script_b), [{'step': n} for n in range(actions)]


def test_a_leak_after_a_registration_difference_at_reset_is_caught():
    # Registration differs at reset (navigation is a declared sensor); at step 2 a non-sensor channel differs.
    a, b, actions = pair([{'navigation': 1.}, {}, {'slots': 1.}, {}], [{'navigation': 2.}, {}, {'slots': 0.}, {}])
    pinned = counterfactual_leakage(*pair(a.script, b.script)[:2], actions, seed_a=1, seed_b=2)
    assert pinned['divergedAt'] == 0 and pinned['leaks'] == [] and pinned['steps'] == 0  # Nothing after reset.
    strict = strict_counterfactual_leakage(a, b, actions, seed_a=1, seed_b=2, allowed=SENSOR_FIELDS)
    assert strict['sensorDivergences'][0] == [0, ['navigation']]
    assert [2, ['slots', 'mask']] in strict['leaks'] and strict['steps'] == 3


def test_a_reason_code_naming_the_true_material_is_a_leak():
    # Both stop (partial); one code names a protected structure, the other ordinary tissue.
    a, b, actions = pair([{}, {'outcome': ('partial', 'PROTECTED_STRUCTURE')}, {}, {}],
                         [{}, {'outcome': ('partial', 'RETAINED_TISSUE_COLLISION')}, {}, {}])
    strict = strict_counterfactual_leakage(a, b, actions, seed_a=1, seed_b=2, allowed=SENSOR_FIELDS)
    assert strict['leaks'] == [[1, ['info.outcome.reasonCode']]]
    # One stopped, the other did not: the status is a declared tissue-response sensor; the code is then its class.
    a, b, actions = pair([{}, {'outcome': ('partial', 'PROTECTED_STRUCTURE')}, {}, {}],
                         [{}, {'outcome': ('accepted', None)}, {}, {}])
    strict = strict_counterfactual_leakage(a, b, actions, seed_a=1, seed_b=2, allowed=SENSOR_FIELDS)
    assert strict['leaks'] == [] and strict['sensorDivergences'] == [[1, ['last_outcome']]]


def test_refusal_classes_collapse_what_the_operator_cannot_tell_apart():
    assert refusal_class('PROTECTED_STRUCTURE') == refusal_class('RETAINED_TISSUE_COLLISION') == CONTACT_CLASS
    assert refusal_class('OPERATIVE_PLACED_OBJECT_COLLISION:retaining-stay') == CONTACT_CLASS
    assert refusal_class('TISSUE_ASPIRATION_IN_PROGRESS') == CONTACT_CLASS
    assert refusal_class('INVALID_ACTION') == 'INVALID_ACTION' and refusal_class(None) is None
