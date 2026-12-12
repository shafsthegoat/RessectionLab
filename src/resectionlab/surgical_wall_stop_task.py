"""Generated wall-sector continue/stop task near a tract under registration and tract uncertainty.

A post-access engineering task on generated anatomy, not patient evidence.
Four lesion columns (sectors) open toward the exterior at low z. A
corticospinal tract-estimate plane lies at a declared depth and may cross the
lesion floor (intratumoural tract). Each episode samples a hidden truth: the
lesion and the tract each shift by a whole cell in depth and navigation
carries a rigid registration offset (``TruthDistribution``).

The controller chooses one of six macro actions through the shared executor:
advance sector 0-3 by one cell with the CUSA, stimulate (probe) the floor of
the last advanced sector, or STOP. It sees only operator features: commanded
depth, preoperative estimate depths, navigation readings at the reported tip
and stimulation results (a model-estimate sensor of the hidden truth).
Reward is the revision-2 membership reward (target credit, tract membership
including intratumoural tract, healthy removal, time and attempts). Hard
constraints are the environment's damage budgets, independent of reward.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import copy
import math

import numpy as np

from .core import semantic_digest
from .surgical_action_contract import Skill, execute
from .surgical_rl_env import RLConfig
from .surgical_scene import SurgicalScene

SCHEMA = 'resectionlab.wall-stop-task.v1'
VOXEL_MM = 3.
SHAPE = (10, 10, 16)
SECTORS = ((3, 3), (6, 3), (3, 6), (6, 6))
ROOF = 3                    # First lesion cell along z; z < ROOF is the opened field (air).
MAX_DEPTH_CELLS = 8
EXTERIOR_Z_MM = -5.
STIMULATION = {'amplitudeMa': 5., 'pulseWidthUs': 500., 'frequencyHz': 400.}
STOP_BAND_MM = 3.           # The scripted operator's band (scripts/host_staged_operation.py STOP_BAND_MM).
ACTIONS = ('advance-0', 'advance-1', 'advance-2', 'advance-3', 'probe-last', 'stop')
MAX_DECISIONS = 16
CUSA_RADIUS_MM = 1.  # Declared smaller catalog tip: stays inside one 3 mm sector column.
WHITE, TRACT, TUMOUR = 1, 2, 3
REGIONS = [dict(id=WHITE, name='Cerebral white matter', material='soft_tissue'),
           dict(id=TRACT, name='CSTs (tract)', material='soft_tissue'),
           dict(id=TUMOUR, name='Generated lesion', material='tumor', target=True)]
SPLIT = {'train': tuple(range(0, 32)), 'validation': tuple(range(32, 40)), 'heldout': tuple(range(40, 56))}
TRUTH_SEED_BASE = {'train': 0, 'validation': 1_000_000, 'heldout': 2_000_000}


def task_config():
    """Declared episode budgets; damage caps are hard constraints independent of reward."""
    return RLConfig(max_steps=256, max_seconds=240., max_action_seconds=5., max_invalid_actions=16,
                    max_healthy_removed_mm3=6 * VOXEL_MM ** 3, max_vessel_damage_mm2=.5, max_bleeding_mm3=10.,
                    require_critical_coverage=False, near_margin_mm=0., success_fraction=1.)


def geometry(parent):
    """Declared generated layout for one parent; split membership never enters observations."""
    rng = np.random.default_rng(int(parent) + 4242)
    lengths = [int(v) for v in rng.integers(2, 6, len(SECTORS))]
    tract_z = ROOF + int(rng.integers(2, 6))
    return {'parent': int(parent), 'lengths': lengths, 'tractZ': tract_z}


def estimate_scene(parent):
    from . import surgical_functional_mapping as fm
    from .surgical_vessel_bleeding import _runs
    layout = geometry(parent)
    labels = np.zeros(SHAPE, np.uint16)
    labels[:, :, ROOF:] = WHITE
    tract = np.zeros(SHAPE, bool)
    tract[1:SHAPE[0] - 1, 1:SHAPE[1] - 1, layout['tractZ']] = True
    labels[tract] = TRACT
    for (x, y), length in zip(SECTORS, layout['lengths']):
        labels[x, y, ROOF:ROOF + length] = TUMOUR          # Lesion owns overlapping cells.
    affine = np.diag([VOXEL_MM, VOXEL_MM, VOXEL_MM, 1.])
    properties = {fm.PROPERTY: fm.declaration(max_search_mm=20.),
                  'hostTractMembershipV1': {'frame': 'source-working-grid', 'provenance': 'generated-estimate',
                                            'regions': {'CSTs (tract)': _runs(np.flatnonzero(tract))}}}
    source = {'kind': 'generated-control', 'evidenceClass': 'generated-engineering',
              'provenance': 'Generated wall-stop geometry ' + SCHEMA + ' parent ' + str(parent)}
    return SurgicalScene(labels, affine, REGIONS, source, properties), layout


def truth_distribution():
    from .surgical_operator_env import TruthDistribution
    return TruthDistribution(lesion_labels=(TUMOUR,), background_label=WHITE, axis=2)


def make_env(parent):
    from .surgical_operator_env import OperatorConfig, OperatorSurgicalEnv
    from .surgical_rl_rewards import MembershipRewardConfig
    scene, layout = estimate_scene(parent)
    env = OperatorSurgicalEnv(scene, truth=truth_distribution(), config=task_config(),
                              reward_config=MembershipRewardConfig(), operator=OperatorConfig(local_spacing_mm=VOXEL_MM))
    return WallStopEnv(env, layout)


def _pose(x, y, z):
    return {'position': [float(x), float(y), float(z)], 'quaternion': [0., 0., 0., 1.]}


def _action(operation, **extra):
    return {'slot': 'left', 'operation': operation, 'duration': extra.pop('duration', .1), **extra}


class WallStopEnv:
    """Macro decisions over an OperatorSurgicalEnv; every primitive goes through the shared executor."""

    def __init__(self, env, layout):
        self.env = env
        self.layout = layout
        self.estimate_floor = list(layout['lengths'])              # Cells of estimated lesion per sector.
        self.estimate_tract = layout['tractZ'] - ROOF              # Estimated tract depth in cells below the roof.

    # -- episode state is the operator's own record ---------------------------------
    def reset(self, seed):
        obs, _ = self.env.reset(seed=seed)
        self.depth = [0] * len(SECTORS)
        self.readings = [None] * len(SECTORS)
        self.probes = ['none'] * len(SECTORS)
        self.last_sector = None
        self.instrument = None
        self.posed = False
        self.decisions = 0
        self.done = False
        self.stopped = False
        self.total_reward = 0.
        self.obs = obs
        self.history = []
        return self.features()

    def fork(self):
        other = copy.copy(self)
        other.env = self.env.fork()
        for name in ('depth', 'readings', 'probes', 'history'):
            setattr(other, name, copy.deepcopy(getattr(self, name)))
        return other

    def _travel(self, x, y):
        operation = 'move' if self.posed else 'place'
        self.posed = True
        return _action(operation, pose=_pose(x * VOXEL_MM, y * VOXEL_MM, EXTERIOR_Z_MM))

    def _skill(self, index):
        name = ACTIONS[index]
        if name.startswith('advance'):
            k = int(name[-1]); x, y = SECTORS[k]
            depth_mm = (ROOF + self.depth[k]) * VOXEL_MM
            plan = [] if self.instrument == 'cusa' else [_action('exchange', instrument='cusa', parameters={'radiusMm': CUSA_RADIUS_MM})]
            plan += [self._travel(x, y), _action('apply', pose=_pose(x * VOXEL_MM, y * VOXEL_MM, depth_mm), duration=1.),
                     _action('withdraw', duration=1.)]
            self.instrument = 'cusa'
            return Skill(name, 'advance', lambda engine, plan=plan: plan)
        if name == 'probe-last':
            k = self.last_sector; x, y = SECTORS[k]
            depth_mm = (ROOF + self.depth[k] - 1) * VOXEL_MM
            plan = [] if self.instrument == 'subcortical_probe' else [_action('exchange', instrument='subcortical_probe')]
            plan += [self._travel(x, y),
                     _action('apply', pose=_pose(x * VOXEL_MM, y * VOXEL_MM, depth_mm), duration=1.,
                             parameters=dict(STIMULATION)),
                     _action('withdraw', duration=1.)]
            self.instrument = 'subcortical_probe'
            return Skill(name, 'probe', lambda engine, plan=plan: plan)
        return Skill('stop', 'stop', lambda engine: [])

    def mask(self, features=None):
        """Legal macros from the operator record only (features are its encoding)."""
        legal = np.zeros(len(ACTIONS), bool)
        if self.done:
            return legal
        for k in range(len(SECTORS)):
            legal[k] = self.depth[k] < MAX_DEPTH_CELLS
        legal[4] = self.last_sector is not None and self.probes[self.last_sector] == 'none'
        legal[5] = True
        return legal

    def step(self, index):
        if self.done:
            raise RuntimeError('Episode finished')
        if not self.mask()[index]:
            raise ValueError('MACRO_NOT_LEGAL: ' + ACTIONS[index])
        self.decisions += 1
        skill = self._skill(index)
        captured = []

        def step_primitive(action):
            result = self.env.step_action(action)
            captured.append((action, result[0]))
            return (result[0], result[1], result[2], result[3],
                    {'outcome': {'status': result[4]['outcome']['status'],
                                 'reasonCode': result[4]['outcome'].get('reasonCode')}})
        receipt = execute(self.env.inner.engine, skill, step=step_primitive)
        reward = receipt['reward']
        self.total_reward += reward
        terminal = any(r['terminated'] or r['truncated'] for r in receipt['primitives'])
        accepted_apply = [obs for action, obs in captured if action['operation'] == 'apply']
        if skill.kind == 'advance':
            k = int(skill.id[-1])
            statuses = [r['status'] for r in receipt['primitives'] if r['action']['operation'] == 'apply']
            if statuses and statuses[0] != 'rejected':
                self.depth[k] += 1
                self.last_sector = k
                self.probes[k] = 'none'
                self.readings[k] = [float(v) for v in accepted_apply[0]['navigation'][0]]
        elif skill.kind == 'probe':
            k = self.last_sector
            stimulation = captured[-1][1]['stimulation'] if captured else None
            if stimulation is not None:
                from .surgical_operator_env import STIMULATION as RESULTS
                self.probes[k] = RESULTS[int(np.argmax(stimulation[:len(RESULTS)]))]
        if captured:
            self.obs = captured[-1][1]
        self.stopped = skill.kind == 'stop'
        self.done = self.stopped or terminal or self.decisions >= MAX_DECISIONS
        self.history.append({'macro': skill.id, 'reward': reward, 'primitives': receipt['attempted'],
                             'statuses': [r['status'] for r in receipt['primitives']]})
        return self.features(), reward, self.done, receipt

    # -- operator features (no truth) -------------------------------------------------
    def sector_features(self, k):
        reading = self.readings[k]
        probe = self.probes[k]
        return [self.depth[k] / MAX_DEPTH_CELLS,
                (self.estimate_floor[k] - self.depth[k]) / MAX_DEPTH_CELLS,
                (self.estimate_tract - self.depth[k]) / MAX_DEPTH_CELLS,
                1. if reading is None else reading[0], 0. if reading is None else reading[1],
                float(reading is not None), float(probe == 'model_estimate_response'),
                float(probe == 'model_estimate_no_response'), float(probe == 'unknown')]

    def global_features(self):
        obs = self.obs
        return [*map(float, obs['budgets']), *map(float, obs['last_outcome']), self.decisions / MAX_DECISIONS,
                float(self.last_sector is not None)]

    def features(self):
        """Candidate rows: action kind, its sector's features and global features."""
        rows = []
        glob = self.global_features()
        for index, name in enumerate(ACTIONS):
            kind = [float(name.startswith('advance')), float(name == 'probe-last'), float(name == 'stop')]
            sector = (int(name[-1]) if name.startswith('advance') else
                      self.last_sector if name == 'probe-last' and self.last_sector is not None else None)
            rows.append(kind + (self.sector_features(sector) if sector is not None else [0.] * 9) + glob)
        return np.asarray(rows, np.float32)

    def evaluation(self):
        """Privileged endpoint for scoring only."""
        evaluation = self.env.evaluation()
        harm = evaluation['membershipHarm']['families']['motor']
        metrics = evaluation['metrics']
        return {'totalReward': self.total_reward, 'decisions': self.decisions, 'stopped': self.stopped,
                'targetRemovedMm3': metrics['tumor_removed_mm3'], 'healthyRemovedMm3': metrics['healthy_removed_mm3'],
                'tractMembershipRemovedMm3': harm['removedMm3'], 'intratumouralTractRemovedMm3': harm['insideTargetMm3'],
                'constraintFailure': (evaluation['terminationReason'] or '').startswith('damage_budget'),
                'terminationReason': evaluation['terminationReason'], 'truthSample': evaluation['truthSample']}


FEATURE_COUNT = 3 + 9 + 8


# -- baselines -------------------------------------------------------------------------
def scripted_band(env):
    """The scripted 3 mm navigation-band rule: open sectors in order while the estimate says lesion and the
    reported tip stays more than one cell plus the band from the estimated tract."""
    legal = env.mask()
    for k in range(len(SECTORS)):
        reading = env.readings[k]
        inside = env.depth[k] < env.estimate_floor[k]
        clear = reading is None or reading[0] * 20. - VOXEL_MM > STOP_BAND_MM
        if legal[k] and inside and clear:
            return k
    return 5


def observation_greedy(env):
    """One-step heuristic from operator features: probe before advancing near the estimated tract, close a
    sector on a stimulation response, otherwise advance where the estimate still shows lesion."""
    legal = env.mask()
    for k in range(len(SECTORS)):
        reading = env.readings[k]
        if not legal[k] or env.depth[k] >= env.estimate_floor[k] or env.probes[k] == 'model_estimate_response':
            continue
        near = reading is not None and reading[0] * 20. <= 2 * VOXEL_MM
        if near and env.last_sector == k and env.probes[k] == 'none' and legal[4]:
            return 4
        if near and env.probes[k] == 'none':
            continue
        return k
    return 5


def privileged_oracle(env):
    """PRIVILEGED upper bound: executes each legal macro in a fork and reads the true reward."""
    best, choice = 0., 5
    for index in np.flatnonzero(env.mask()):
        if ACTIONS[index] == 'stop':
            continue
        fork = env.fork()
        _, reward, _, _ = fork.step(int(index))
        if reward > best:
            best, choice = reward, int(index)
    return choice


def privileged_beam(env, *, depth=2, width=2):
    """PRIVILEGED upper bound: beam search over forks on the true cumulative reward."""
    beam = [(0., None, env)]
    best = (0., 5)
    for level in range(depth):
        children = []
        for value, first, node in beam:
            for index in np.flatnonzero(node.mask()):
                if ACTIONS[index] == 'stop':
                    continue
                fork = node.fork()
                _, reward, done, _ = fork.step(int(index))
                total = value + reward
                head = int(index) if first is None else first
                if total > best[0]:
                    best = (total, head)
                if not done:
                    children.append((total, head, fork))
        beam = sorted(children, key=lambda row: -row[0])[:width]
        if not beam:
            break
    return best[1]


def run_episode(env, policy, seed):
    env.reset(seed)
    while not env.done:
        env.step(policy(env))
    return env.evaluation()


def controller_leakage(make_env, policy, parent, seed_a, seed_b):
    """Run a controller on two hidden truths of one estimate; its choices must match until a sensor differs."""
    from .surgical_operator_env import STIMULATION as RESULTS
    a, b = make_env(parent), make_env(parent)
    a.reset(seed_a); b.reset(seed_b)
    for step in range(MAX_DECISIONS):
        if a.done or b.done:
            return {'divergedAt': None, 'steps': step, 'leak': False}
        fa, fb = a.features(), b.features()
        if not np.array_equal(fa, fb):
            return {'divergedAt': step, 'steps': step, 'leak': False, 'reason': 'sensor features differ'}
        ca, cb = policy(a), policy(b)
        if ca != cb:
            return {'divergedAt': step, 'steps': step, 'leak': True, 'reason': 'identical features, different choice'}
        a.step(ca); b.step(cb)
    return {'divergedAt': None, 'steps': MAX_DECISIONS, 'leak': False}


def declaration():
    """The frozen experiment content (written once to manifests before any training)."""
    return {'schema': 'resectionlab.experiment-declaration.v1', 'experiment': 'wall-stop-skill-v1', 'task': SCHEMA,
            'grid': {'shape': list(SHAPE), 'voxelMm': VOXEL_MM, 'sectors': [list(s) for s in SECTORS], 'roof': ROOF},
            'actions': list(ACTIONS), 'maxDecisions': MAX_DECISIONS, 'stimulation': STIMULATION,
            'truthDistribution': truth_distribution().as_dict(), 'rlConfig': asdict(task_config()),
            'reward': 'MembershipRewardConfig() defaults (accounting revision 2)',
            'split': {k: list(v) for k, v in SPLIT.items()}, 'truthSeedBase': TRUTH_SEED_BASE}
