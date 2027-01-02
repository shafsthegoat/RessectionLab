"""Immutable Sandbox choices for one native episode.

The launch environment is sampled once. The scene, command translator and
publisher share the resulting values. A replay consumes the saved values
directly, even if a named preset has changed since the recording.
"""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import json
import os
import re
from types import MappingProxyType

SELECTOR = 'RESECTIONLAB_SIMULATION_PROFILE'
NATIVE = 'RESECTIONLAB_NATIVE_'
POSE_LANE = 'RESECTIONLAB_SANDBOX_POSE_LANE'
FLUID = 'RESECTIONLAB_FLUID_REVISIONS'
SCHEMA = 'resectionlab.simulation-profile.v1'

# The first value is the research default. None means the scene supplies
# the declaration, or (blade stroke) the optional law is absent.
_CHOICES = {
    **{NATIVE + key: ('1', '2') for key in (
        'APERTURE', 'BLADE_HOLD', 'BONE_SURFACE', 'BRING_PATH', 'BURR_FACE', 'CUP_RELEASE',
        'EDGE_BALANCE', 'EPIDURAL_PLANE', 'FOOTPLATE', 'FREE_SOFT', 'HAND_HOLD', 'HAND_ROLL',
        'INDENTATION', 'JAW_MOTION', 'POINTER', 'ROTARY_CONTACT', 'ROTARY_PUNCTURE', 'ROTARY_UNLOAD',
        'ROUTER_SHOE', 'SHEET', 'SHOE_LEAD', 'STEERING')},
    **{NATIVE + key: ('1', '2', '3') for key in (
        'BLADE', 'BODY_SOFT', 'CLOSING_EDGE', 'CUP_SEAT', 'GRIP', 'PEEL', 'SCALP_LAW', 'SCRAPE', 'UNIT_WINDOW')},
    NATIVE + 'BLADE_STROKE': (None, '2', '3', '4', '5'),
    NATIVE + 'BONE_PUNCH': ('0', '1'),
    NATIVE + 'BRAIN_LAW': ('linear-corotational', 'ogden-1', 'ogden-elastic-1'),
    NATIVE + 'CONTACT': ('1', '4'),
    NATIVE + 'COUPLING': (None, '1', '2', '3'),
    NATIVE + 'FAILURE': ('7', '1', '2', '3', '4', '5', '6', '8', '9', '10'),
    NATIVE + 'INPUT_ADMISSION': ('2', '3', '4', '5', '6'),
    NATIVE + 'MOVED_BODIES': ('3', '1', '2'),
    NATIVE + 'PROJECTION': ('4', '1', '2', '3', '5'),
    NATIVE + 'REMOVAL_CREDIT': ('0', '1'),
    NATIVE + 'ROTARY': ('2', '3'),
    NATIVE + 'SEPARATION': ('1', '2', '3', '4'),
    NATIVE + 'SOFT_SOLVER': ('1', '2', '3', '4', '5', '6'),
    NATIVE + 'STAY': ('0', '1', '2', '3', '4'),
    NATIVE + 'STEER_RELEASE': ('1', '2', '3', '4'),
    NATIVE + 'SUPPORT': ('2', '1', '3', '4', '5', '6'),
    NATIVE + 'STRANDS': ('0', '1'),
    NATIVE + 'FIELD': ('0', '1'),
    NATIVE + 'EDGE_SPLIT': ('1', '2'),
    NATIVE + 'TURN_RELEASE': ('1', '2'),
    NATIVE + 'START_EDITS': ('[]',),
    POSE_LANE: ('0', '1'),
    FLUID: (None,),
}
RESEARCH = MappingProxyType({key: options[0] for key, options in _CHOICES.items()})
# Choices added after recordings already held the complete list. A recording
# without one had its first value. At that value it stays out of the saved list,
# so an unchanged world keeps its identity.
_LATER = (NATIVE + 'EDGE_SPLIT', NATIVE + 'FIELD', NATIVE + 'STRANDS', NATIVE + 'TURN_RELEASE')
REHEARSE = MappingProxyType({
    **RESEARCH,
    NATIVE + 'INPUT_ADMISSION': '6',
    NATIVE + 'STEERING': '2',
    NATIVE + 'EDGE_BALANCE': '2',
})
PROFILES = MappingProxyType({'research': RESEARCH, 'rehearse': REHEARSE})


def _validate(values):
    if values.keys() != RESEARCH.keys():
        raise ValueError('Incomplete or unknown simulation profile settings')
    for key, value in values.items():
        if value in _CHOICES[key]:
            continue
        if key == NATIVE + 'START_EDITS' and isinstance(value, str):
            try:
                edits = json.loads(value)
            except ValueError:
                edits = None
            if isinstance(edits, list) and all(isinstance(e, dict) for e in edits):
                continue
            raise ValueError('MATERIAL_EDIT_INVALID: expected a JSON list of solids and scripted setups')
        if key == FLUID and isinstance(value, str):
            parts = value.split(',')
            if (all(re.fullmatch(r'(solve|steady)=[01]', s) for s in parts)
                    and len({s.split('=')[0] for s in parts}) == len(parts)):
                continue
        allowed = ', '.join(x for x in _CHOICES[key] if x is not None)
        raise ValueError(f'{key} must be one of {allowed}' if allowed else f'Invalid {key}')
    if values[NATIVE + 'EPIDURAL_PLANE'] == '2' and values[NATIVE + 'PEEL'] not in ('2', '3'):
        raise ValueError('RESECTIONLAB_NATIVE_EPIDURAL_PLANE=2 needs PEEL=2 or 3')
    if values[NATIVE + 'SHOE_LEAD'] == '2' and values[NATIVE + 'ROUTER_SHOE'] != '2':
        raise ValueError('RESECTIONLAB_NATIVE_SHOE_LEAD=2 needs ROUTER_SHOE=2')


@dataclass(frozen=True)
class SimulationProfile:
    name: str
    values: Mapping[str, str | None]
    overrides: Mapping[str, str | None]

    def __post_init__(self):
        if not isinstance(self.name, str) or self.name not in PROFILES:
            raise ValueError('Expected simulation profile research or rehearse')
        if not isinstance(self.values, Mapping) or not isinstance(self.overrides, Mapping):
            raise ValueError('Expected simulation profile values and overrides')
        object.__setattr__(self, 'values', {**{key: RESEARCH[key] for key in _LATER}, **self.values})
        _validate(self.values)
        if any(k not in self.values or self.values[k] != v for k, v in self.overrides.items()):
            raise ValueError('Simulation profile override does not match its value')
        object.__setattr__(self, 'values', MappingProxyType(dict(self.values)))
        object.__setattr__(self, 'overrides', MappingProxyType(dict(self.overrides)))

    def native(self, key):
        return self.values[NATIVE + key]

    def scene_input(self):
        """Only effective choices affect identity. An equal explicit override is still reported."""
        return dict(name=self.name, values={k: v for k, v in self.values.items() if k not in _LATER or v != RESEARCH[k]})

    def declaration(self):
        return dict(schema=SCHEMA, **self.scene_input(), overrides=dict(self.overrides))

    def start_key(self, identity, state_id, rate, record, vessel_ties):
        """Preserve the historical 39 fields, including absent declarations and integer revisions."""
        n = self.native
        return (identity, state_id, rate, n('START_EDITS'), bool(record),
                n('EPIDURAL_PLANE'), n('PEEL'), n('CLOSING_EDGE'), n('EDGE_BALANCE'), n('BONE_SURFACE'),
                n('BLADE'), n('SCALP_LAW'), n('BLADE_HOLD'), n('BLADE_STROKE'), n('BRING_PATH'),
                n('BRAIN_LAW'), int(n('BODY_SOFT')), int(n('GRIP')), int(n('SEPARATION')),
                n('SHEET'), n('FREE_SOFT'), n('APERTURE'), n('STAY'), n('CUP_SEAT'), n('CUP_RELEASE'),
                n('ROTARY'), n('ROTARY_UNLOAD'), n('ROTARY_CONTACT'), n('ROTARY_PUNCTURE'),
                n('BURR_FACE'), n('BONE_PUNCH'), n('ROUTER_SHOE'), n('FOOTPLATE'), n('SHOE_LEAD'),
                n('SUPPORT'), json.dumps(vessel_ties, sort_keys=True) if vessel_ties else None,
                n('PROJECTION'), self.overrides.get(NATIVE + 'FAILURE', ''), n('MOVED_BODIES'))

    @contextmanager
    def activate(self):
        """Scope the existing scene builders to one episode, without mutating another thread."""
        token = _ACTIVE.set(self)
        try:
            yield
        finally:
            _ACTIVE.reset(token)


_ACTIVE: ContextVar[SimulationProfile | None] = ContextVar('simulation_profile', default=None)


def setting(key, default=None):
    """Standalone research helpers keep their direct environment controls."""
    profile = _ACTIVE.get()
    return os.environ.get(key, default) if profile is None else profile.values[key]


def resolve(name=None, *, environ=None):
    env = os.environ if environ is None else environ
    if name is None:
        name = env.get(SELECTOR, 'research')
    if not isinstance(name, str) or name not in PROFILES:
        raise ValueError('Expected simulation profile research or rehearse')
    overrides = {key: env[key] for key in RESEARCH if key in env}
    values = {**PROFILES[name], **overrides}
    # Scalp revisions 2 and 3 already declare failure 8 in the scene.
    if NATIVE + 'FAILURE' not in overrides and values[NATIVE + 'SCALP_LAW'] in ('2', '3'):
        values[NATIVE + 'FAILURE'] = '8'
    return SimulationProfile(name, values, overrides)


def recorded(declaration):
    """Validate saved values independently of the launching environment and current presets."""
    if not isinstance(declaration, dict) or declaration.get('schema') != SCHEMA:
        raise ValueError('Invalid recorded simulation profile')
    return SimulationProfile(declaration.get('name'), declaration.get('values'), declaration.get('overrides'))


def replay_inputs(inputs, metadata):
    """Bind old worlds to their archived laws. A new recording must supply both copies of its settings."""
    if 'simulationProfile' not in metadata:
        if len(inputs) > 8 or 'profiledSceneDigest' in metadata:
            raise ValueError('Recording is missing its simulation profile')
        # An empty map suppresses all live law switches during construction,
        # before the legacy world restores its own archive.
        return (*inputs, *(None for _ in range(8-len(inputs))), dict(name='legacy', values={}))
    profile = recorded(metadata['simulationProfile'])
    if len(inputs) != 9 or inputs[8] != profile.scene_input() or not metadata.get('profiledSceneDigest'):
        raise ValueError('Recorded scene and simulation profile disagree')
    return inputs


def replay_scene(native, inputs, metadata):
    """Verify both the historical physical checksum and the effective choices of a new recording."""
    scene = native.Scene(*replay_inputs(inputs, metadata))
    if scene.digest != metadata['sceneDigest']:
        raise ValueError('Recorded scene digest differs')
    if 'simulationProfile' in metadata and scene.profile_digest != metadata['profiledSceneDigest']:
        raise ValueError('Recorded simulation profile digest differs')
    return scene
