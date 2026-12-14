"""Thin helpers around the optional resident native physics world (``resectionlab._physics_cpp``).

The world, its tick thread and every law it runs are C++ (``src/resectionlab/physics/``); this module only finds the
extension, checks it against its build receipt and converts a Python engine's scene and hands into its inputs. There
is no Python fallback of the world: when the extension is absent or does not match its receipt, ``available()`` is
False and callers keep using the Python engine (``SurgicalEngine``). Build it with
``python -m resectionlab.build_physics_native``.
"""
from __future__ import annotations

import hashlib
from importlib import import_module
from importlib.util import find_spec
import json
import os
from pathlib import Path
import threading

import numpy as np

MODULE = 'resectionlab._physics_cpp'
STALE_SOURCES = 'RESECTIONLAB_PHYSICS_STALE_SOURCES'   # '1': accept a build older than the sources (development)
_lock = threading.Lock()
_state = {}


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _load():
    """(module, reason): the extension when its receipt matches the binary, the sources and the recipe."""
    specification = find_spec(MODULE)
    if specification is None or specification.origin is None:
        return None, 'not built'
    binary = Path(specification.origin).resolve()
    from . import build_physics_native as recipe
    try:
        build = json.loads(binary.with_name(recipe.RECEIPT).read_text())
    except (OSError, ValueError):
        return None, 'no build receipt'
    if (build.get('schema') != recipe.SCHEMA or build.get('module') != MODULE or build.get('binaryName') != binary.name
            or build.get('binarySha256') != _digest(binary) or build.get('flags') != list(recipe.FLAGS)
            or build.get('recipeSha256') != _digest(recipe.__file__)
            or build.get('physicsObjectsPythonSymbols') != 0):
        return None, 'binary does not match its build receipt'
    if build.get('sources') != recipe.source_digests(binary.parent) and os.environ.get(STALE_SOURCES) != '1':
        # Development only: several implementers edit physics/ in one checkout, so the sources can be ahead of the
        # last build while another process still wants the built world. Never set in the app or in a gate run.
        return None, 'sources changed since the build'
    try:
        return import_module(MODULE), None
    except ImportError as error:
        return None, f'import failed: {error}'


def module():
    """The qualified extension module, or None."""
    if 'module' not in _state:
        with _lock:
            if 'module' not in _state:
                _state['module'], _state['reason'] = _load()
    return _state['module']


def available():
    return module() is not None


def unavailable_reason():
    """Why the extension is not available (None when it is)."""
    module()
    return _state.get('reason')


def receipt():
    """The build receipt of the qualified extension, or None."""
    native = module()
    if native is None:
        return None
    from . import build_physics_native as recipe
    return json.loads(Path(native.__file__).with_name(recipe.RECEIPT).read_text())


def _required():
    native = module()
    if native is None:
        raise RuntimeError(f'PHYSICS_WORLD_UNAVAILABLE: {unavailable_reason()}')
    return native


def scene_from_engine(engine):
    """The native ``Scene`` of a Python engine: its labels, affine, label table and instrument catalogue (copies)."""
    native = _required()
    scene = engine.scene
    regions = [{'id': int(region['id']), 'material': str(region['material']),
                **{key: value for key, value in region.items() if key not in ('id', 'material')}}
               for region in scene.regions]
    instruments = [{'id': str(name), **tool} for name, tool in engine.tools.items()]
    return native.Scene(np.ascontiguousarray(scene.labels, dtype=np.uint16),
                        np.ascontiguousarray(scene.affine, dtype=np.float64), regions, instruments)


def hands_from_engine(engine):
    """The initial hands of a native world from a Python engine's ``state['slots']``."""
    hands = {}
    for slot in ('left', 'right'):
        state = engine.state['slots'][slot]
        hands[slot] = {'instrument': str(state['instrument']),
                       'position': [float(v) for v in state['position']],
                       'quaternion': [float(v) for v in state['quaternion']],
                       'inserted': bool(state.get('inserted')), 'active': bool(state.get('active')),
                       'parameters': {str(k): float(v) for k, v in (state.get('parameters') or {}).items()
                                      if type(v) in (int, float)}}
    return hands
