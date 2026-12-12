"""Stricter counterfactual leakage check for observation-only controller environments.

``surgical_operator_env.counterfactual_leakage`` is pinned by SHA-256 in
``manifests/experiments/wall-stop-skill-v1.json`` and is not changed. It has two
limits (``docs/rl-observation-gap.md``):

* it stops at the first divergence, so with a registration offset (navigation
  differs at reset) it returns at reset and checks no later step;
* it accepts any ``info`` difference that comes with a different
  ``last_outcome``, and compares the raw ``info.outcome.reasonCode``, which can
  name the true material behind a stop (``PROTECTED_STRUCTURE`` against
  ``RETAINED_TISSUE_COLLISION``).

``strict_counterfactual_leakage`` runs the same pair of episodes but keeps going
past legitimate sensor differences, comparing every non-sensor channel
(observation fields outside ``allowed``, the action mask, ``info`` other than
its outcome) at every step, and judges the outcome by an operator-observable
class (``refusal_class``) instead of the raw code. It stops only when the
episodes end or their termination flags differ.

The default class map is a declared observation model (assumed-research): an
operator feels an instrument stop against something, not which labelled
material it was, so every contact, collision, protected-structure, vessel and
aspiration stop is one class; any other code (request validation, budgets,
access state the operator sees) is its own class.
"""
from __future__ import annotations

import copy
import json

import numpy as np

CONTACT_CLASS = 'stopped-against-tissue-or-object'
# Substrings of a reason code that name what the instrument met (assumed-research observation model).
CONTACT_MARKERS = ('COLLISION', 'CONTACT', 'PROTECTED', 'TISSUE', 'VESSEL', 'TRACT', 'ASPIRATION', 'SPARED',
                   'INJUR', 'MEMBRANE', 'LUMEN')


def refusal_class(code):
    """Operator-observable class of an outcome reason code (``None`` stays ``None``)."""
    if code is None:
        return None
    head = str(code).split(':', 1)[0]
    return CONTACT_CLASS if any(marker in head for marker in CONTACT_MARKERS) else head


def _outcome(info):
    outcome = (info or {}).get('outcome') or {}
    return outcome.get('status'), outcome.get('reasonCode')


def _without_outcome(info):
    return json.dumps({k: v for k, v in (info or {}).items() if k != 'outcome'}, sort_keys=True, default=str)


def compare(obs_a, obs_b, info_a, info_b, *, allowed, mask=None, classify=refusal_class):
    """(sensor fields that differ, leak names) for one step of a counterfactual pair."""
    sensors, leaks = [], []
    for name in obs_a:
        if not np.array_equal(np.asarray(obs_a[name]), np.asarray(obs_b[name])):
            (sensors if name in allowed else leaks).append(name)
    if mask is not None and not np.array_equal(mask(obs_a), mask(obs_b)):
        leaks.append('mask')
    if _without_outcome(info_a) != _without_outcome(info_b):
        leaks.append('info')
    (status_a, code_a), (status_b, code_b) = _outcome(info_a), _outcome(info_b)
    class_a, class_b = classify(code_a), classify(code_b)
    if class_a != class_b and status_a == status_b:
        leaks.append('info.outcome.class')
    elif code_a != code_b and class_a == class_b:
        leaks.append('info.outcome.reasonCode')  # The raw code says more than the operator can observe.
    elif status_a != status_b and 'last_outcome' not in allowed:
        leaks.append('info.outcome.status')
    return sensors, leaks


def strict_counterfactual_leakage(env_a, env_b, actions, *, seed_a, seed_b, allowed, mask=None,
                                  classify=refusal_class):
    """Every-step leakage report: ``{'steps', 'sensorDivergences', 'leaks', 'endedAt', 'doneDiffers'}``.

    ``sensorDivergences`` and ``leaks`` are lists of ``[step, [fields]]`` (step 0 is the reset).
    """
    mask = mask or getattr(type(env_a), 'action_masks_from_observation', None)
    obs_a, info_a = env_a.reset(seed=seed_a)
    obs_b, info_b = env_b.reset(seed=seed_b)
    report = {'steps': 0, 'sensorDivergences': [], 'leaks': [], 'endedAt': None, 'doneDiffers': False}

    def judge(index):
        sensors, leaks = compare(obs_a, obs_b, info_a, info_b, allowed=allowed, mask=mask, classify=classify)
        if sensors:
            report['sensorDivergences'].append([index, sensors])
        if leaks:
            report['leaks'].append([index, leaks])
    judge(0)
    for index, action in enumerate(actions, 1):
        obs_a, _, term_a, trunc_a, info_a = env_a.step_action(copy.deepcopy(action))
        obs_b, _, term_b, trunc_b, info_b = env_b.step_action(copy.deepcopy(action))
        report['steps'] = index
        judge(index)
        if (term_a, trunc_a) != (term_b, trunc_b):
            report.update(doneDiffers=True, endedAt=index)  # A terminal flag may depend on the truth.
            break
        if term_a or trunc_a:
            report['endedAt'] = index
            break
    return report
