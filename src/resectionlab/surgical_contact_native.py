"""Selection of the optional native flat-tip contact kernels (``resectionlab._contact_cpp``).

The kernels repeat ``surgical_cusa_flat_tip.cylinder_gap``, ``swept_gap`` and
the march-and-bisection loop of ``contact_limited_pose`` in binary64, in the
same order (``contact_native.cpp``). The Python functions stay the reference:
``RESECTIONLAB_REFERENCE_PATHS=flat-tip-native`` runs them instead, and they run
whenever the extension was not built (``python -m resectionlab.build_contact_native``).
Inputs outside the qualified domain (non-float64 or non-finite arrays) take the
reference. The differential tests (``tests/test_surgical_contact_native.py``)
compare every kernel bit for bit with the reference on fixtures and on random
geometry, which also checks this NumPy build's ``@`` and row-sum order.
"""
from __future__ import annotations

import hashlib
from importlib import import_module
from importlib.util import find_spec
import json
from pathlib import Path
import sys
from threading import Lock

import numpy as np

from . import reference_paths

REFERENCE = 'flat-tip-native'
_MODULE = 'resectionlab._contact_cpp'
_KERNELS = ('cylinder_gap', 'swept_gap', 'contact_march')
# pia-clipped-v3 polytope kernels (surgical_material_boundary): optional in a binary built before them.
_KERNELS_3 = ('tube_touch', 'capsule_touch', 'tube_sweep')
REFERENCE_3 = 'material-polytope-native'
_selection = None
_lock = Lock()
_counters = {'native': 0, 'reference': 0}


def _file_digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _load():
    specification = find_spec(_MODULE)
    if specification is None:
        return None, None, None, {}
    binary = Path(specification.origin).resolve()
    try:
        before = None if _MODULE in sys.modules else _file_digest(binary)
        module = import_module(_MODULE)
        if before is not None and _file_digest(binary) != before:
            before = None
    except ImportError:
        return None, None, None, {}
    kernels = {name: getattr(module, name) for name in _KERNELS}
    kernels.update({name: getattr(module, name, None) for name in _KERNELS_3})
    return module, binary, before, kernels


def module():
    """The compiled kernels, or None (not built, or the reference is selected)."""
    global _selection
    if reference_paths.use_reference(REFERENCE):
        return None
    if _selection is None:
        with _lock:
            if _selection is None:
                _selection = _load()
    return _selection[0]


def _kernel(name):
    """Use the function captured with the binary's load-time digest for this run."""
    return _selection[3][name] if module() is not None else None


def counters():
    return dict(_counters)


def strict_live_identity():
    """The selected mode and the loaded binary's build receipt (None fields when reference)."""
    if module() is None:
        return {'mode': 'reference',
                'selection': 'explicit' if reference_paths.use_reference(REFERENCE) else 'unavailable'}
    from . import build_contact_native as recipe
    loaded, binary, digest, kernels = _selection
    if (digest is None or sys.modules.get(_MODULE) is not loaded
            or Path(loaded.__spec__.origin).resolve() != binary or _file_digest(binary) != digest):
        raise ValueError('Selected contact binary changed since load')
    if any(getattr(loaded, name, None) is not entry for name, entry in kernels.items()):
        raise ValueError('Selected contact entry point changed since load')
    receipt = binary.with_name('_contact_cpp.build.json').read_bytes()
    build = json.loads(receipt)
    if (build.get('schema') != recipe.SCHEMA or build.get('module') != _MODULE
            or build.get('binaryName') != binary.name or build.get('binarySha256') != digest
            or build.get('flags') != list(recipe.FLAGS)
            or build.get('sourceSha256') != _file_digest(binary.with_name(recipe.SOURCE))
            or build.get('recipeSha256') != _file_digest(Path(recipe.__file__))):
        raise ValueError('Selected contact binary does not match its build receipt')
    return {'mode': 'native', 'binarySha256': digest, 'buildReceiptSha256': hashlib.sha256(receipt).hexdigest()}


def _points(points):
    """A C-contiguous float64 (n, 3) view of finite values, or None (reference domain only)."""
    if type(points) is not np.ndarray or points.dtype != np.float64 or points.ndim != 2 or points.shape[1] != 3:
        return None
    points = np.ascontiguousarray(points)
    return points if np.isfinite(points).all() else None


def _vector(value):
    value = np.asarray(value)
    if value.dtype != np.float64 or value.shape != (3,) or not np.isfinite(value).all():
        return None
    return np.ascontiguousarray(value)


def _scalar(value):
    return type(value) is float and np.isfinite(value)


def cylinder_gap(points, face, axis, radius, length):
    """Native ``cylinder_gap`` or None (the caller runs the reference)."""
    kernel = _kernel('cylinder_gap')
    if kernel is None:
        return None
    p, f, a = _points(points), _vector(face), _vector(axis)
    if p is None or f is None or a is None or not (_scalar(radius) and _scalar(length)):
        _counters['reference'] += 1
        return None
    _counters['native'] += 1
    return kernel(p, f, a, radius, length)


def swept_gap(points, start, end, axis, radius, length, golden, steps):
    kernel = _kernel('swept_gap')
    if kernel is None:
        return None
    p, s, e, a = _points(points), _vector(start), _vector(end), _vector(axis)
    if (p is None or s is None or e is None or a is None or not (_scalar(radius) and _scalar(length))
            or type(golden) is not float or type(steps) is not int):
        _counters['reference'] += 1
        return None
    _counters['native'] += 1
    return kernel(p, s, e, a, radius, length, golden, steps)


def contact_march(centres, rho, allowed, start, requested, axis, radius, length, steps, bisection):
    """(blocked, low pose) of the reference march, or None (the caller runs the reference)."""
    kernel = _kernel('contact_march')
    if kernel is None:
        return None
    p, s, e, a = _points(centres), _vector(start), _vector(requested), _vector(axis)
    rho, allowed = np.ascontiguousarray(rho), np.ascontiguousarray(allowed)
    if (p is None or s is None or e is None or a is None or not (_scalar(radius) and _scalar(length))
            or rho.dtype != np.float64 or allowed.dtype != np.float64 or rho.shape != (len(p),)
            or allowed.shape != (len(p),) or not (np.isfinite(rho).all() and np.isfinite(allowed).all())
            or type(steps) is not int or type(bisection) is not int):
        _counters['reference'] += 1
        return None
    _counters['native'] += 1
    hit, pose = kernel(p, rho, allowed, s, e, a, radius, length, steps, bisection)
    return bool(hit), pose


def _polytope_kernel(name):
    if reference_paths.use_reference(REFERENCE_3) or module() is None:
        return None
    return _selection[3].get(name)


def _rows(vertices, counts, centres, radii):
    """C-contiguous float64 (P, K, 3) vertices, int64 counts, (P, 3) centres, (P,) radii, or None."""
    if (type(vertices) is not np.ndarray or vertices.dtype != np.float64 or vertices.ndim != 3
            or vertices.shape[2] != 3 or not np.isfinite(vertices).all()):
        return None
    counts = np.ascontiguousarray(counts)
    centres, radii = np.ascontiguousarray(centres), np.ascontiguousarray(radii)
    if (counts.dtype != np.int64 or counts.shape != (len(vertices),) or np.any(counts < 1)
            or np.any(counts > vertices.shape[1]) or centres.dtype != np.float64 or centres.shape != (len(vertices), 3)
            or radii.dtype != np.float64 or radii.shape != (len(vertices),)
            or not (np.isfinite(centres).all() and np.isfinite(radii).all())):
        return None
    return np.ascontiguousarray(vertices), counts, centres, radii


def tube_touch(vertices, counts, centres, radii, face, axis, u, v, z0, z1, rin, rout):
    """Native ``surgical_material_boundary.tube_touch_reference`` or None (the caller runs the reference)."""
    kernel = _polytope_kernel('tube_touch')
    if kernel is None:
        return None
    rows = _rows(vertices, counts, centres, radii)
    vectors = [_vector(w) for w in (face, axis, u, v)]
    if rows is None or any(w is None for w in vectors) or not all(_scalar(x) for x in (z0, z1, rin, rout)):
        _counters['reference'] += 1
        return None
    _counters['native'] += 1
    return kernel(*rows, *vectors, z0, z1, rin, rout).astype(bool)


def capsule_touch(vertices, counts, centres, radii, a, b, axis, u, v, length, radius):
    kernel = _polytope_kernel('capsule_touch')
    if kernel is None:
        return None
    rows = _rows(vertices, counts, centres, radii)
    vectors = [_vector(w) for w in (a, b, axis, u, v)]
    if rows is None or any(w is None for w in vectors) or not (_scalar(length) and _scalar(radius)):
        _counters['reference'] += 1
        return None
    _counters['native'] += 1
    return kernel(*rows, *vectors, length, radius).astype(bool)


def tube_sweep(vertices, counts, centres, radii, start, delta, axis, u, v, z0, z1, rin, rout, bisection):
    kernel = _polytope_kernel('tube_sweep')
    if kernel is None:
        return None
    rows = _rows(vertices, counts, centres, radii)
    vectors = [_vector(w) for w in (start, delta, axis, u, v)]
    if (rows is None or any(w is None for w in vectors) or not all(_scalar(x) for x in (z0, z1, rin, rout))
            or type(bisection) is not int):
        _counters['reference'] += 1
        return None
    _counters['native'] += 1
    hit, fraction = kernel(*rows, *vectors, z0, z1, rin, rout, bisection)
    return bool(hit), float(fraction)
