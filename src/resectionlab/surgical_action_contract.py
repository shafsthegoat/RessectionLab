"""One physical action contract for human, scripted, search, LLM and learned controllers.

Every controller issues the same primitive action dictionary that
``SurgicalEngine._validate`` accepts (``ACTION_SCHEMA``, read from the engine
and pinned by a drift test). ``admit`` adds the declared per-controller limits
that the RL wrapper historically applied itself (catalog radius, duration,
exterior placement, remaining time), with the same order and messages, so an
existing RL configuration behaves identically. A skill is a pure expander from
the current state to primitive actions; ``execute`` charges every primitive and
keeps every accepted prefix. Nothing here changes engine physics or guards.
"""
from __future__ import annotations

from dataclasses import dataclass
import copy
import math

import numpy as np

from .core import semantic_digest

# SurgicalEngine._validate consumes the same field declaration advertised to controllers.
ACTION_FIELDS = ('slot', 'operation', 'instrument', 'pose', 'path', 'parameters', 'duration', 'position',
                 'mechanicsRevision', 'clockRevision', 'maneuverPhase', 'assessment', 'bedSiteRasMm',
                 'surveyDuralOpening', 'fieldOpticsRevision', 'fieldDressingRevision', 'fieldObservationIndex',
                 'vesselLumenBreachRevision', 'fieldRadiusMm', 'closureReadiness', 'sheetAreaMm2',
                 'removalField', 'steppingRevision', 'worldClockHz', 'fluidLawRevision', 'fluidBoundaryRevision', 'tissueMechanics',
                 'cusaPassiveContactRevision', 'embeddedVessels', 'membranes', 'vesselWallLossRevision',
                 'exposureGateRevision', 'startEdits')
ACTION_FIELD_SET = frozenset(ACTION_FIELDS)
INSTRUMENT_OPERATIONS = ('place', 'move', 'activate', 'deactivate', 'apply', 'hold', 'grasp', 'release',
                         'exchange', 'withdraw', 'extract', 'inspect', 'configure', 'position', 'bladeManeuver')
ASSESSMENT_OPERATIONS = ('assessResection', 'assessClosure')
PARAMETER_LIMITS = {'radiusMm': (.1, 12.), 'depthMm': (.1, 20.), 'flowMm3PerSecond': (0., 1000.),
                    'power': (0., 10.), 'jawOpeningMm': (0., 12.), 'amplitudeMa': (0., 20.),
                    'frequencyHz': (0., 500.), 'pulseWidthUs': (0., 1000.)}
ACTION_SCHEMA = {
    'id': 'resectionlab.surgical-action.v1',
    'source': 'SurgicalEngine._validate',
    'slots': ['left', 'right'],
    'fields': list(ACTION_FIELDS),
    'operations': list(INSTRUMENT_OPERATIONS + ASSESSMENT_OPERATIONS),
    'baseParameterLimits': {k: list(v) for k, v in PARAMETER_LIMITS.items()},
    'pose': {'keys': ['position', 'quaternion'], 'maximumPathPoses': 512},
    'durationSeconds': [0., 30.],
    'note': 'Scene profiles add parameters (tissuePhysicsV2, reference instruments); the engine stays authoritative.',
}
ACTION_SCHEMA_ID = semantic_digest(ACTION_SCHEMA)


@dataclass(frozen=True)
class AdmissionProfile:
    """Declared controller limits applied before the engine; ``None`` disables a check.

    ``rl_profile`` reproduces SurgicalRLEnv exactly. The bridge and scripts
    can adopt ``BRIDGE_PROFILE`` (engine checks only) without behaviour change.
    """
    max_action_seconds: float | None = None
    max_episode_seconds: float | None = None
    catalog_radius_caps: tuple | None = None
    exterior_placement_required: bool = False
    forbid_configure: bool = False

    def as_dict(self):
        return {'maxActionSeconds': self.max_action_seconds, 'maxEpisodeSeconds': self.max_episode_seconds,
                'catalogRadiusCaps': None if self.catalog_radius_caps is None else dict(self.catalog_radius_caps),
                'exteriorPlacementRequired': self.exterior_placement_required,
                'forbidConfigure': self.forbid_configure}


BRIDGE_PROFILE = AdmissionProfile()


def rl_profile(config, radius_caps, *, procedure=False, graph=False):
    return AdmissionProfile(max_action_seconds=config.max_action_seconds, max_episode_seconds=config.max_seconds,
                            catalog_radius_caps=tuple(sorted(radius_caps.items())),
                            exterior_placement_required=not procedure, forbid_configure=graph)


def check_radius(engine, action, radius_caps):
    """Catalog tip radius, fixed while the instrument is inserted, active, gripping or holding."""
    slot = engine.state['slots'][action['slot']]
    exchange = action['operation'] == 'exchange'
    instrument = action.get('instrument', slot['instrument']) if exchange else slot['instrument']
    if instrument not in radius_caps:
        raise ValueError('UNKNOWN_INSTRUMENT')
    current = engine.parameters(slot)['radiusMm']
    radius = action.get('parameters', {}).get('radiusMm', radius_caps[instrument] if exchange else current)
    if radius > radius_caps[instrument]:
        raise ValueError('INSTRUMENT_RADIUS_EXCEEDS_CATALOG: select a declared compatible tip while withdrawn')
    if radius != current and (slot['inserted'] or slot['active'] or slot['grip'] or action['slot'] in engine.state['holds']):
        raise ValueError('WITHDRAW_BEFORE_RADIUS_CHANGE: an inserted or active instrument cannot resize')


def admit(engine, action, profile=None):
    """Validate one primitive for this controller profile; returns ``(duration, points)`` or raises ValueError.

    Order and messages match the historical SurgicalRLEnv checks. The engine
    re-validates and owns every physical refusal. Omitting ``profile`` selects
    ``BRIDGE_PROFILE``; the default is not a profile object so that the loaded
    implementation can be fingerprinted (see ``surgical_proof_cache``).
    """
    if profile is None: profile = BRIDGE_PROFILE
    if not isinstance(action, dict) or not isinstance(action.get('parameters', {}), dict):
        raise ValueError('INVALID_ACTION: action and parameters must be objects')
    if profile.forbid_configure and action.get('operation') == 'configure':
        raise ValueError('GENERATED_GRAPH_MECHANICS_FIXED_AT_RESET')
    duration, points = engine._validate(action)
    if profile.catalog_radius_caps is not None:
        check_radius(engine, action, dict(profile.catalog_radius_caps))
    if profile.max_action_seconds is not None and duration > profile.max_action_seconds:
        raise ValueError('Action exceeds RL duration limit')
    if profile.exterior_placement_required and action['operation'] == 'place' and len(points) == 1:
        scene = engine.scene
        p = np.asarray(points[0]['position']); ijk = scene.inverse[:3, :3] @ p + scene.inverse[:3, 3]
        radius = action.get('parameters', {}).get('radiusMm', engine.parameters(engine.state['slots'][action['slot']])['radiusMm'])
        pad = radius * np.linalg.norm(scene.inverse[:3, :3], axis=1)
        if np.all((ijk >= -.5 - pad) & (ijk <= np.array(scene.shape) - .5 + pad)):
            raise ValueError('EXTERIOR_PLACEMENT_REQUIRED: use checked movement to enter anatomy')
    if profile.max_episode_seconds is not None:
        remaining = profile.max_episode_seconds - engine.state['elapsedSeconds']
        if duration > remaining + 1e-9:
            raise ValueError('EPISODE_TIME_REMAINING: action duration exceeds remaining simulated time')
    return duration, points


# Fixed-space codec: a vector encoding of the same primitive dictionary.
def encode(action, *, operations, instruments, parameters, parameter_low, current_slot, stop_reason=None):
    slot = ('left', 'right').index(action['slot'])
    operation = operations.index(action['operation'])
    if action['operation'] == 'stop' and set(action) - {'slot', 'operation', 'reason'}:
        raise ValueError('PROCEDURE_STOP_CANNOT_MOVE_OR_CHANGE_TOOLS')
    if action['operation'] == 'stop' and action.get('reason', stop_reason) != stop_reason:
        raise ValueError('Fixed-space STOP uses its declared reason; use stop(reason) for a narrative reason')
    points = action.get('path', [action['pose']] if 'pose' in action else [])
    if len(points) > 1:
        raise ValueError('Fixed-space actions contain one endpoint; use step_action for checked paths')
    pose = points[0] if points else current_slot
    values = parameter_low.copy(); mask = np.zeros(len(parameters), np.int8)
    for k, v in action.get('parameters', {}).items():
        i = parameters.index(k); values[i] = v; mask[i] = 1
    return dict(slot=slot, operation=operation, instrument=instruments.index(action.get('instrument', current_slot['instrument'])),
                pose=np.array([*pose['position'], *pose['quaternion']], np.float64), use_pose=int(bool(points)),
                parameters=values, parameter_mask=mask,
                duration=np.array([.01 if action['operation'] == 'stop' else action.get('duration', 1.)], np.float64))


def decode(vector, *, operations, instruments, parameters, stop_reason=None):
    op = operations[int(vector['operation'])]
    if op == 'stop':
        return {'slot': ('left', 'right')[int(vector['slot'])], 'operation': 'stop', 'reason': stop_reason}
    result = {'slot': ('left', 'right')[int(vector['slot'])], 'operation': op, 'duration': float(vector['duration'][0]),
              'parameters': {k: float(v) for k, v, used in zip(parameters, vector['parameters'], vector['parameter_mask']) if used}}
    if op == 'exchange':
        result['instrument'] = instruments[int(vector['instrument'])]
    if vector['use_pose']:
        q = np.asarray(vector['pose'][3:], float); norm = np.linalg.norm(q)
        if norm < 1e-12:
            raise ValueError('Quaternion cannot be zero')
        result['pose'] = {'position': np.asarray(vector['pose'][:3], float).tolist(), 'quaternion': (q / norm).tolist()}
    return result


@dataclass(frozen=True)
class Skill:
    """A named macro: ``expand(engine)`` returns primitive actions and must not change the engine."""
    id: str
    kind: str
    expand: object

    def primitives(self, engine):
        before = engine.state_id
        actions = [copy.deepcopy(a) for a in self.expand(engine)]
        if engine.state_id != before:
            raise ValueError('SKILL_EXPANDER_CHANGED_STATE: ' + self.id)
        return actions


def execute(engine, skill, *, step=None, charge=None, stop_on=('rejected',)):
    """Run one skill through the shared primitive contract.

    ``step(action)`` defaults to ``engine.step`` (a wrapper such as
    ``SurgicalRLEnv.step_action`` may be passed so its budgets and ledgers
    charge each primitive). ``charge()`` is called before every primitive and
    may raise to stop. Every attempted primitive is returned; accepted prefixes
    stay committed when a later primitive is refused.
    """
    step = step or engine.step
    receipts = []
    for action in skill.primitives(engine):
        if charge is not None:
            charge()
        outcome = step(copy.deepcopy(action))
        if isinstance(outcome, tuple):  # A Gymnasium wrapper returns (obs, reward, terminated, truncated, info).
            info = outcome[4]
            receipts.append({'action': action, 'status': info['outcome']['status'],
                             'reasonCode': info['outcome'].get('reasonCode'), 'reward': float(outcome[1]),
                             'terminated': bool(outcome[2]), 'truncated': bool(outcome[3])})
            if outcome[2] or outcome[3]:
                break
        else:
            receipts.append({'action': action, 'status': outcome['status'], 'reasonCode': outcome.get('reasonCode'),
                             'reward': None, 'terminated': False, 'truncated': False})
        if receipts[-1]['status'] in stop_on:
            break
    return {'skillId': skill.id, 'kind': skill.kind, 'primitives': receipts,
            'attempted': len(receipts), 'accepted': sum(r['status'] != 'rejected' for r in receipts),
            'reward': math.fsum(r['reward'] or 0. for r in receipts)}
