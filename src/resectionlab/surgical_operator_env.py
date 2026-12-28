"""Operator-observation episodes with a sampled hidden truth (``observation_mode='operator'``).

The privileged ``SurgicalRLEnv`` observation reads exact labels at depth,
exact removal and residual ledgers, and its ``info`` carries the whole
evaluation. This wrapper gives a controller only what a surgeon could see or
measure:

* commanded tool state, budgets, attempt counters and the last outcome
  status (a refusal is felt);
* the preoperative ESTIMATE (lesion, tract and material) sampled around the
  REPORTED tip, i.e. the true tip plus a hidden registration offset;
* the visible cavity (removed cells with an open line of sight to the
  exterior along the declared viewing axis) and visible fluid and debris;
* navigation readings (reported-tip distance to the estimated tract, inside
  the estimated lesion) and the last stimulation result, labelled a
  model-estimate sensor computed from the hidden truth.

Each episode samples a declared, seeded perturbation of the estimate: lesion
and tract shifts in whole cells along one axis and a rigid registration
offset. The engine runs on that truth; the estimate never changes. The
sampled truth and every privileged value are available only from
``evaluation()``. The scalar reward is computed from the truth: it is a
training signal, never a policy input. Masks are functions of the
observation alone. Tissue appearance at the cavity wall is not modelled.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import copy
import json
import math

import numpy as np

try:
    import gymnasium as gym
    from gymnasium import spaces
except ImportError as exc:
    raise ImportError('Install the RL extra: pip install -e ".[rl]"') from exc
from scipy.spatial import cKDTree

from .core import semantic_digest
from .surgical_action_contract import ACTION_SCHEMA_ID
from .surgical_rl_env import (INSTRUMENTS, PARAMETER_HIGH, PARAMETER_LOW, PARAMETERS, RLConfig, SurgicalRLEnv)
from .surgical_scene import MATERIALS, SurgicalScene

SCHEMA = 'resectionlab.surgical-rl.operator.v1'
TRUTH_SCHEMA = 'resectionlab.hidden-truth-distribution.v1'
OBSERVATION_MODE = 'operator'
STATUSES = ('accepted', 'partial', 'rejected')
STIMULATION = ('none', 'model_estimate_response', 'model_estimate_no_response', 'unknown')
# Fields whose readout legitimately depends on hidden truth. Navigation and the estimate sampled at
# the reported tip read the registration offset; the others read tissue response and the field.
ANATOMY_SENSOR_FIELDS = ('stimulation', 'visible_cavity', 'field', 'last_outcome')
SENSOR_FIELDS = ANATOMY_SENSOR_FIELDS + ('navigation', 'estimate_local')


def _pmf(value, name):
    if (not isinstance(value, tuple) or not value or
            any(type(c) is not int or type(p) not in (int, float) or p < 0 for c, p in value) or
            not math.isclose(sum(p for _, p in value), 1., abs_tol=1e-9)):
        raise ValueError(name + ' must be a tuple of (integer cells, probability) summing to 1')


@dataclass(frozen=True)
class TruthDistribution:
    """Declared hidden-truth perturbation of the estimate; every value is an assumed research choice."""
    lesion_labels: tuple
    background_label: int
    axis: int = 2
    lesion_shift: tuple = ((-1, .25), (0, .5), (1, .25))
    tract_shift: tuple = ((-1, .25), (0, .5), (1, .25))
    registration_sd_mm: float = 1.5
    registration_max_mm: float = 3.
    provenance: str = ('assumed-research: whole-cell lesion and tract-estimate errors and a rigid '
                       'registration offset; not a measured error model')

    def __post_init__(self):
        _pmf(self.lesion_shift, 'lesion_shift'); _pmf(self.tract_shift, 'tract_shift')
        if (not self.lesion_labels or any(type(v) is not int for v in self.lesion_labels) or
                type(self.background_label) is not int or self.axis not in (0, 1, 2) or
                not 0 <= self.registration_sd_mm <= self.registration_max_mm):
            raise ValueError('Invalid hidden-truth distribution')

    def as_dict(self):
        return {'schema': TRUTH_SCHEMA, **json.loads(json.dumps(asdict(self)))}

    def sample(self, seed):
        rng = np.random.default_rng([int(seed), 0x7A11])
        def draw(pmf):
            values = [c for c, _ in pmf]
            return int(values[rng.choice(len(values), p=[p for _, p in pmf])])
        lesion, tract = draw(self.lesion_shift), draw(self.tract_shift)
        offset = np.clip(rng.normal(0., self.registration_sd_mm, 3), -self.registration_max_mm, self.registration_max_mm)
        return {'lesionShiftCells': lesion, 'tractShiftCells': tract,
                'registrationOffsetMm': [float(v) for v in offset], 'seed': int(seed)}


@dataclass(frozen=True)
class OperatorConfig:
    local_spacing_mm: float = 3.
    view_axis: int = 2
    view_sign: int = -1          # The exterior lies toward decreasing index along view_axis.
    navigation_search_mm: float = 20.
    stimulation_family: str = 'motor'

    def __post_init__(self):
        if self.view_axis not in (0, 1, 2) or self.view_sign not in (-1, 1) or not .1 <= self.local_spacing_mm <= 10:
            raise ValueError('Invalid operator configuration')


def _shift(mask, cells, axis):
    out = np.roll(mask, cells, axis=axis)
    if cells:
        index = [slice(None)] * 3
        index[axis] = slice(0, cells) if cells > 0 else slice(cells, None)
        out[tuple(index)] = False
    return out


def _tract_layout(scene):
    from .surgical_functional_mapping import declare
    tracts = [t['regionId'] for t in declare(scene)['tracts']] if 'functionalMappingV1' in scene.properties else []
    masks = (scene.properties.get('hostTractMembershipV1') or {}).get('regions', {})
    return tracts, masks


def perturb(estimate, distribution, sample):
    """The truth scene: lesion and tract owners and memberships moved; air stays air."""
    from .surgical_vessel_bleeding import _runs, cells_from_runs
    labels = estimate.labels.copy()
    axis = distribution.axis
    tissue = labels != 0
    lesion = np.isin(labels, distribution.lesion_labels)
    tract_ids, masks = _tract_layout(estimate)
    tract = np.isin(labels, tract_ids)
    labels[lesion | tract] = distribution.background_label
    moved_tract = _shift(tract, sample['tractShiftCells'], axis) & tissue
    labels[moved_tract] = np.roll(estimate.labels, sample['tractShiftCells'], axis=axis)[moved_tract]
    moved_lesion = _shift(lesion, sample['lesionShiftCells'], axis) & tissue
    labels[moved_lesion] = np.roll(estimate.labels, sample['lesionShiftCells'], axis=axis)[moved_lesion]
    properties = copy.deepcopy(estimate.properties)
    if masks:
        regions = {}
        for name, runs in masks.items():
            mask = np.zeros(labels.size, bool); mask[cells_from_runs(runs)] = True
            moved = _shift(mask.reshape(labels.shape), sample['tractShiftCells'], axis) & tissue
            regions[name] = _runs(np.flatnonzero(moved))
        properties['hostTractMembershipV1'] = {**properties['hostTractMembershipV1'], 'regions': regions}
    return SurgicalScene(labels, estimate.affine, estimate.regions, estimate.source, properties)


class OperatorSurgicalEnv(gym.Env):
    """Gymnasium wrapper: operator observation, public info and a separate privileged evaluation."""
    metadata = {'render_modes': []}
    observation_mode = OBSERVATION_MODE

    def __init__(self, estimate, *, truth, config=None, reward_config=None, operator=None, protection_factory=None):
        self.estimate = estimate
        self.truth = truth
        self.config = config or RLConfig(require_critical_coverage=False)
        self.reward_config = reward_config
        self.operator = operator or OperatorConfig()
        self.protection_factory = protection_factory
        self._templates = {}
        offsets = np.arange(-4, 5) * self.operator.local_spacing_mm
        self._offsets = np.stack(np.meshgrid(offsets, offsets, offsets, indexing='ij'), axis=-1).reshape(-1, 3)
        lesion = np.isin(estimate.labels, truth.lesion_labels).ravel()
        self._estimate_lesion = lesion
        tract_ids, masks = _tract_layout(estimate)
        tract = np.isin(estimate.labels, tract_ids).ravel()
        if masks:
            from .surgical_vessel_bleeding import cells_from_runs
            for runs in masks.values():
                tract[cells_from_runs(runs)] = True
        self._estimate_tract = tract
        cells = np.flatnonzero(tract)
        self._tract_tree = cKDTree(estimate.points(cells)) if len(cells) else None
        self._materials = np.zeros(65536, np.float32)
        for region in estimate.regions:
            self._materials[region['id']] = (MATERIALS.index(region['material']) + 1) / len(MATERIALS)
        self.environment_id = semantic_digest({
            'schema': SCHEMA, 'estimate': estimate.identity, 'truth': truth.as_dict(),
            'operator': asdict(self.operator), 'config': asdict(self.config),
            'reward': None if reward_config is None else {'type': type(reward_config).__name__, **asdict(reward_config)},
            'actionSchema': ACTION_SCHEMA_ID})
        box = lambda *shape, low=0., high=1.: spaces.Box(low, high, shape, np.float32)
        self.observation_space = spaces.Dict({
            'slots': spaces.Box(-1e6, 1e6, (2, 12), np.float32),
            'tool_parameters': spaces.Box(np.tile(PARAMETER_LOW, (2, 1)), np.tile(PARAMETER_HIGH, (2, 1)), dtype=np.float64),
            'budgets': spaces.Box(0, 1, (3,), np.float64),
            'counters': spaces.Box(0, np.inf, (3,), np.float64),
            'estimate_local': box(2, 3, 9, 9, 9),
            'visible_cavity': box(2, 9, 9, 9),
            'navigation': box(2, 2),
            'stimulation': box(len(STIMULATION) + 1),
            'field': spaces.Box(0, np.inf, (2,), np.float64),
            'last_outcome': box(len(STATUSES))})
        self.inner = None
        self.action_space = None

    # -- episodes ---------------------------------------------------------
    def _template(self, sample):
        key = (sample['lesionShiftCells'], sample['tractShiftCells'])
        template = self._templates.get(key)
        if template is None:
            scene = perturb(self.estimate, self.truth, sample)
            protection = self.protection_factory(scene) if self.protection_factory else None
            template = SurgicalRLEnv(scene, protection=protection, config=self.config,
                                     reward_config=self.reward_config)
            template.reset(seed=0)
            self._templates[key] = template
        return template

    def reset(self, *, seed=None, options=None):
        if options:
            raise ValueError('Reset options unsupported')
        if seed is None:
            raise ValueError('OPERATOR_RESET_REQUIRES_SEED: the hidden truth is drawn from the declared seed')
        super().reset(seed=seed)
        self.sample = self.truth.sample(seed)
        self.inner = self._template(self.sample).fork()
        self.action_space = self.inner.action_space
        self._last_status = None
        return self._observe(), self._info()

    def step(self, action):
        return self._wrap(self.inner.step(action))

    def step_action(self, action, *, check=None):
        return self._wrap(self.inner.step_action(action, check=check))

    def _wrap(self, result):
        self._last_status = result[4]['outcome']['status']
        self._last_reason = result[4]['outcome'].get('reasonCode')
        return self._observe(), result[1], result[2], result[3], self._info()

    def fork(self):
        other = copy.copy(self)
        other.inner = self.inner.fork()
        other.action_space = other.inner.action_space
        other._np_random = copy.deepcopy(self._np_random)
        return other

    def snapshot(self):
        return {'schema': SCHEMA, 'environmentId': self.environment_id, 'seed': self.sample['seed'],
                'inner': self.inner.snapshot(), 'lastStatus': self._last_status,
                'lastReason': getattr(self, '_last_reason', None)}

    def restore(self, record):
        if record.get('schema') != SCHEMA or record.get('environmentId') != self.environment_id:
            raise ValueError('Operator snapshot environment identity mismatch')
        self.reset(seed=record['seed'])
        self.inner.restore(record['inner'])
        self._last_status, self._last_reason = record['lastStatus'], record['lastReason']
        return self._observe(), self._info()

    # -- operator channel ---------------------------------------------------
    def _reported(self, position):
        return np.asarray(position, float) + np.asarray(self.sample['registrationOffsetMm'])

    def _index(self, points):
        scene = self.estimate
        ijk = np.rint(points @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]).astype(int)
        inside = np.all((ijk >= 0) & (ijk < scene.shape), axis=1)
        flat = np.full(len(points), -1, np.int64)
        flat[inside] = np.ravel_multi_index(ijk[inside].T, scene.shape)
        return flat

    def _visible(self, removed, liquid=None):
        """Removed cells with an open line of sight to the exterior along the viewing axis.

        ``liquid`` (fluid law revision 4): {cell: mm^3}. Sight stops where the liquid crossed along the line
        reaches one voxel volume, the assessed opacity of ``_visible_field`` (assumed-research).
        """
        shape = self.estimate.shape
        open_ = (self.estimate.labels == 0).ravel().copy()
        open_[list(removed)] = True
        open_ = open_.reshape(shape)
        axis, sign = self.operator.view_axis, self.operator.view_sign
        ordered = np.flip(open_, axis=axis) if sign > 0 else open_
        sight = np.logical_and.accumulate(ordered, axis=axis)
        if liquid:
            volume = np.zeros(self.estimate.labels.size)
            cells = np.fromiter(liquid, np.int64, len(liquid))
            volume[cells] = np.fromiter(liquid.values(), float, len(liquid))
            volume = volume.reshape(shape)
            volume = np.flip(volume, axis=axis) if sign > 0 else volume
            sight &= np.cumsum(volume, axis=axis) < self.estimate.voxel_mm3
        sight = np.flip(sight, axis=axis) if sign > 0 else sight
        visible = np.zeros(self.estimate.labels.size, bool)
        visible[list(removed)] = True
        return visible & sight.ravel()

    def _observe(self):
        engine = self.inner.engine
        state = engine.state
        slots = np.zeros((2, 12), np.float32); tool_parameters = np.tile(PARAMETER_LOW, (2, 1))
        estimate_local = np.zeros((2, 3, 9, 9, 9), np.float32); cavity = np.zeros((2, 9, 9, 9), np.float32)
        navigation = np.zeros((2, 2), np.float32)
        labels = self.estimate.labels.ravel()
        from .surgical_fluid_hydrostatic import container_law
        liquid = {int(cell): amount for cell, amount in state['fluid'].items() if amount > 0.} if container_law(state) else None
        visible = self._visible(set(map(int, state['removed'])), liquid)
        for hand, key in enumerate(('left', 'right')):
            slot = state['slots'][key]
            settings = engine.parameters(slot)
            tool_parameters[hand] = [settings.get(name, PARAMETER_LOW[i]) for i, name in enumerate(PARAMETERS)]
            slots[hand] = [*slot['position'], *slot['quaternion'], INSTRUMENTS.index(slot['instrument']),
                           int(slot['active']), int(slot['inserted']), int(key in state['holds']), len(slot['grip'])]
            reported = self._reported(slot['position'])
            flat = self._index(reported + self._offsets)
            known = flat >= 0
            channels = estimate_local[hand].reshape(3, -1)
            channels[0, known] = self._materials[labels[flat[known]]]
            channels[1, known] = self._estimate_lesion[flat[known]]
            channels[2, known] = self._estimate_tract[flat[known]]
            # The cavity is seen relative to the real instrument (microscope), not through navigation.
            seen = self._index(np.asarray(slot['position'], float) + self._offsets)
            cavity[hand].reshape(-1)[seen >= 0] = visible[seen[seen >= 0]]
            limit = self.operator.navigation_search_mm
            distance = (limit if self._tract_tree is None else
                        min(limit, float(self._tract_tree.query(reported, distance_upper_bound=limit)[0])))
            point = self._index(reported[None])[0]
            navigation[hand] = [distance / limit, float(point >= 0 and self._estimate_lesion[point])]
        stimulation = np.zeros(len(STIMULATION) + 1, np.float32); stimulation[0] = 1.
        readings = [o for o in state['observations'] if o.get('category') == 'mapping' or o.get('kind') == 'mapping']
        if readings:
            row = readings[-1]
            family = (row.get('families') or {}).get(self.operator.stimulation_family, {})
            result = family.get('result', 'unknown')
            stimulation[:] = 0.
            stimulation[STIMULATION.index(result if result in STIMULATION else 'unknown')] = 1.
            stimulation[-1] = float((row.get('parameters') or {}).get('amplitudeMa', 0.)) / 20.
        cleanup = self.inner._cleanup_state()
        outcome = np.zeros(len(STATUSES), np.float32)
        if self._last_status is not None:
            outcome[STATUSES.index(self._last_status)] = 1.
        return {'slots': slots, 'tool_parameters': tool_parameters,
                'budgets': np.maximum(0., np.array([1. - len(self.inner.attempts) / self.config.max_steps,
                    1. - state['elapsedSeconds'] / self.config.max_seconds,
                    1. - self.inner.invalid_actions / self.config.max_invalid_actions], np.float64)),
                'counters': np.array([state['elapsedSeconds'], len(self.inner.attempts), self.inner.invalid_actions], np.float64),
                'estimate_local': estimate_local, 'visible_cavity': cavity, 'navigation': navigation,
                'stimulation': stimulation,
                'field': np.array([cleanup['fluid_present_mm3'], cleanup['debris_present_mm3']], np.float64),
                'last_outcome': outcome}

    def _info(self):
        return {'schema': SCHEMA, 'environmentId': self.environment_id, 'observation_mode': OBSERVATION_MODE,
                'outcome': None if self._last_status is None else {'status': self._last_status,
                                                                   'reasonCode': self._last_reason},
                'attempts': len(self.inner.attempts), 'invalid_actions': self.inner.invalid_actions,
                'policy_input_contract': 'observation only; evaluation() is privileged and never a policy input'}

    @staticmethod
    def action_masks_from_observation(observation):
        """Per-hand operation legality from the observed tool state only (exchange needs a withdrawn tool)."""
        from .surgical_rl_env import OPERATIONS
        masks = np.ones((2, len(OPERATIONS)), bool)
        for hand in range(2):
            active, inserted, hold, grip = observation['slots'][hand][8:12]
            busy = bool(active or inserted or hold or grip)
            masks[hand, OPERATIONS.index('exchange')] = not busy
            masks[hand, OPERATIONS.index('release')] = bool(grip or hold)
        return masks

    # -- privileged channel -------------------------------------------------
    def evaluation(self):
        """Privileged audit data: the sampled truth, exact ledgers and the full inner info. Never a policy input."""
        from .surgical_functional_mapping import membership_harm
        inner = self.inner
        result = {'schema': SCHEMA + '/evaluation', 'truthDistribution': self.truth.as_dict(),
                  'truthSample': copy.deepcopy(self.sample), 'truthSceneId': inner.scene.identity,
                  'estimateSceneId': self.estimate.identity, 'privilegedInfo': inner._info(),
                  'metrics': dict(inner.measurements), 'terminationReason': inner.termination_reason,
                  'totalReward': inner.total_reward}
        if 'functionalMappingV1' in inner.scene.properties:
            result['membershipHarm'] = membership_harm(inner.engine)
        return result


def counterfactual_leakage(env_a, env_b, actions, *, seed_a, seed_b, allowed=SENSOR_FIELDS, mask=None):
    """Run one action prefix in two episodes that share the estimate but differ in hidden truth.

    Returns ``{'divergedAt', 'fields', 'leaks', 'steps'}``. Before the first
    divergence observations, public info and masks must be identical; a first
    divergence is legitimate only when every differing field is a declared
    sensor (``allowed``) or a terminal flag. ``leaks`` lists anything else.
    ``mask(observation)`` defaults to the environment's observation-only mask.
    Reusable for any controller environment exposing reset/step_action/evaluation.
    """
    mask = mask or getattr(type(env_a), 'action_masks_from_observation', None)
    obs_a, info_a = env_a.reset(seed=seed_a); obs_b, info_b = env_b.reset(seed=seed_b)
    truth_a, truth_b = env_a.evaluation()['truthSample'], env_b.evaluation()['truthSample']
    if {k: v for k, v in truth_a.items() if k != 'seed'} == {k: v for k, v in truth_b.items() if k != 'seed'}:
        raise ValueError('Counterfactual pair needs different hidden truths')

    def differences(oa, ob, ia, ib):
        fields = [k for k in oa if not np.array_equal(np.asarray(oa[k]), np.asarray(ob[k]))]
        if json.dumps(ia, sort_keys=True, default=str) != json.dumps(ib, sort_keys=True, default=str):
            fields.append('info')
        if mask is not None and not np.array_equal(mask(oa), mask(ob)):
            fields.append('mask')
        return fields

    report = {'divergedAt': None, 'fields': [], 'leaks': [], 'steps': 0}
    fields = differences(obs_a, obs_b, info_a, info_b)
    if fields:  # A sensor may read the hidden truth at reset (navigation shows the registration).
        report.update(divergedAt=0, fields=fields, leaks=[f for f in fields if f not in allowed])
        return report
    for index, action in enumerate(actions, 1):
        obs_a, _, term_a, trunc_a, info_a = env_a.step_action(copy.deepcopy(action))
        obs_b, _, term_b, trunc_b, info_b = env_b.step_action(copy.deepcopy(action))
        report['steps'] = index
        fields = differences(obs_a, obs_b, info_a, info_b)
        if (term_a, trunc_a) != (term_b, trunc_b):
            fields.append('done')
        if fields:
            sensor = set(allowed) | {'done'}
            # A sensor reading may change the reported outcome code alongside it.
            leaks = [f for f in fields if f not in sensor and not (f == 'info' and 'last_outcome' in fields)]
            report.update(divergedAt=index, fields=fields, leaks=leaks)
            return report
        if term_a or trunc_a:
            break
    return report
