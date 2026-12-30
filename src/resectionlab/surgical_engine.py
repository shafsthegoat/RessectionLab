"""Deterministic instrument transitions, independent of UI and wall clock.

Source cells retain their identity through removal and reversible, grid-snapped
patch translations. Collision and display both consume this SAME occupancy.
This deliberately coarse deformation model is not FEM or measured mechanics.
"""
from __future__ import annotations

import contextlib
import contextvars
import copy
import builtins as _removed_builtins
import _operator as _removed_operator
import hashlib
import json
import math
import os
import sys
import itertools
from array import array
from collections.abc import Mapping
from itertools import repeat as _strict_int_repeat
from operator import is_ as _strict_int_is
from operator import is_ as _flat_is
from itertools import repeat as _flat_repeat
from types import FunctionType as _copy_function_type, CodeType as _copy_code_type
import numpy as np
from scipy.spatial.transform import Rotation, Slerp
from .core import semantic_digest
from .native_backend import native_engine_copy
from . import native_backend
from . import reference_paths
from . import surgical_vessel_rods as vessel_rods
from .geometry import GeometryScene, capsule_voxel_indices
from .surgical_tools import TOOLS, catalog
from .surgical_action_contract import ACTION_FIELD_SET
# Stepping revision 3's quantum carries its controls (validated by surgical_world_clock.validate_action).
_REVISION_3_ACTION_FIELDS = frozenset(('slot', 'operation', 'duration', 'controls'))
from .surgical_cusa_v3 import profile as cusa_profile
from . import surgical_clock
from . import surgical_injury as injury
from . import surgical_cusa_v4 as cusa_v4
from . import surgical_suction_traction as suction_traction
from . import surgical_removal_field as removal_field
from .surgical_material_native import MaterialField
from . import surgical_world_clock as world_clock

# Opt-in instrument laws with no compiled ledger; such scenes run the reference.
_REFERENCE_INSTRUMENT_PROPERTIES = (cusa_v4.PROPERTY, suction_traction.PROPERTY)

SCHEMA = 'resectionlab.surgical-toolbox.v1'
MAX_STEPS = 8192

# Admission inspects bindings without invoking mutable caller type/all/map
# dispatch. The original inline predicates below still own every fallback.
_removed_stock_type = ().__class__.__class__
_removed_stock_list, _removed_stock_len = [].__class__, [].__class__.__len__
_removed_stock_dict = {}.__class__
_removed_c_function_type = [].append.__class__
_removed_stock_is, _removed_stock_repeat = _strict_int_is, _strict_int_repeat
_removed_stock_bindings = (('type', _removed_builtins.type), ('int', _removed_builtins.int),
                          ('all', _removed_builtins.all), ('map', _removed_builtins.map),
                          ('list', _removed_builtins.list), ('__import__', _removed_builtins.__import__))


def _removed_known_c_function(value, name, owner, module_name):
    return (_removed_stock_type(value) is _removed_c_function_type and
            value.__self__ is owner and value.__name__ == name and
            _removed_stock_type(value.__module__) is ''.__class__ and value.__module__ == module_name)


# Recognize captures before trusting later identity equality. In particular,
# Python replacements already installed at import must retain legacy dispatch.
# repeat is a genuine heap type: its own C __new__ binds it without rejecting
# heap types generally or invoking a captured constructor/descriptor.
_removed_repeat_new = (_removed_stock_repeat.__dict__.get('__new__')
                       if _removed_stock_type(_removed_stock_repeat) is _removed_stock_type else None)
_removed_captures_genuine = (
    _removed_stock_bindings[0][1] is _removed_stock_type and
    _removed_stock_bindings[1][1] is (0).__class__ and
    _removed_stock_bindings[4][1] is _removed_stock_list and
    _removed_known_c_function(_removed_stock_bindings[2][1], 'all', _removed_builtins, 'builtins') and
    _removed_known_c_function(_removed_stock_bindings[5][1], '__import__', _removed_builtins, 'builtins') and
    _removed_known_c_function(_removed_stock_is, 'is_', _removed_operator, '_operator') and
    _removed_stock_type(_removed_stock_bindings[3][1]) is _removed_stock_type and
    not (_removed_stock_bindings[3][1].__flags__ & 512) and
    _removed_stock_bindings[3][1].__name__ == 'map' and
    _removed_stock_type(_removed_stock_bindings[3][1].__module__) is ''.__class__ and
    _removed_stock_bindings[3][1].__module__ == 'builtins' and
    _removed_stock_type(_removed_stock_repeat) is _removed_stock_type and
    _removed_stock_repeat.__name__ == 'repeat' and
    _removed_stock_type(_removed_stock_repeat.__module__) is ''.__class__ and
    _removed_stock_repeat.__module__ == 'itertools' and
    _removed_stock_type(_removed_repeat_new) is _removed_c_function_type and
    _removed_repeat_new.__self__ is _removed_stock_repeat and _removed_repeat_new.__name__ == '__new__')


def _try_removed_native(value):
    if not _removed_captures_genuine:
        return None
    # Keep the fixed live-identity check off smaller ledgers; explicit adapter
    # calls still validate the selection for every input size.
    if _removed_stock_type(value) is not _removed_stock_list or _removed_stock_len(value) < 32768:
        return None
    if (_removed_stock_type(_removed_caller_globals) is not _removed_stock_dict or
            _removed_stock_type(_removed_caller_builtins) is not _removed_stock_dict):
        return None
    for name, original in _removed_stock_bindings:
        if (_removed_caller_globals.get(name, original) is not original or
                _removed_caller_builtins.get(name) is not original):
            return None
    if (_removed_caller_globals.get('_strict_int_is') is not _removed_stock_is or
            _removed_caller_globals.get('_strict_int_repeat') is not _removed_stock_repeat):
        return None
    from .surgical_idle_native import try_exact_int_list
    return try_exact_int_list(value)


# Function lookup uses the execution namespace's builtin mapping, which may be
# a copy rather than builtins.__dict__. Keep the actual caller mapping bound.
_removed_caller_globals = _try_removed_native.__globals__
_removed_caller_builtins = _try_removed_native.__builtins__


_removed_proof_tuple = ().__class__
_removed_proof_all = _removed_stock_bindings[2][1]
_removed_proof_map = _removed_stock_bindings[3][1]


def _removed_snapshot_dispatch(value):
    """Qualify only the dispatch skipped by reusing an integer snapshot.

    The native-selection call still runs first in occupancy. Use intrinsic
    container lengths here: a replaced builtin len was never part of the
    original predicate. Bound retained proof references to 32,768 source IDs.
    """
    if (not _removed_captures_genuine or _removed_stock_type(value) is not _removed_stock_list or
            _removed_stock_len(value) > 32768 or
            _removed_stock_type(_removed_caller_globals) is not _removed_stock_dict or
            _removed_stock_type(_removed_caller_builtins) is not _removed_stock_dict):
        return False
    for name, original in _removed_stock_bindings:
        if (_removed_caller_globals.get(name, original) is not original or
                _removed_caller_builtins.get(name) is not original):
            return False
    return (_removed_caller_globals.get('_strict_int_is') is _removed_stock_is and
            _removed_caller_globals.get('_strict_int_repeat') is _removed_stock_repeat and
            _removed_caller_globals.get('tuple', _removed_proof_tuple) is _removed_proof_tuple and
            _removed_caller_builtins.get('tuple') is _removed_proof_tuple)


def _reuse_removed_snapshot(value, snapshot):
    # A strong reference to each proved, immutable exact int prevents object-ID
    # reuse. Equality would admit bools, NumPy scalars and arbitrary hooks.
    # Called only after the caller dispatch check, before the legacy predicate.
    if (_removed_stock_type(snapshot) is _removed_proof_tuple and
            _removed_stock_type(value) is _removed_stock_list and
            _removed_stock_len(value) == _removed_proof_tuple.__len__(snapshot) and
            _removed_proof_all(_removed_proof_map(_removed_stock_is, value, snapshot))):
        return snapshot
    return None


_digest_fallback = object()


def _tube_side_contact(engine, key):
    """pia-clipped-v3: the side-contact event of a dwelling open CUSA tube (surgical_cusa_flat_tip.side_contact)."""
    from . import surgical_removal_field as removal_field
    if removal_field.state(engine) is None or removal_field.revision(engine) != removal_field.REVISION_2:
        return None
    from .surgical_cusa_flat_tip import side_contact
    return side_contact(engine, key)


def _owned_digest(value):
    if native_backend._module is not None:
        result = native_backend.owned_digest(value, json.dumps, hashlib.sha256, _digest_fallback)
        if result is not _digest_fallback:
            return result
    return _owned_digest_reference(value)


_STOCK_SEMANTIC_DIGEST = semantic_digest


def _thaw_owned(value):
    """``thaw_json(freeze_json(value))`` without passing ordinary subgraphs through Python.

    A real-head state holds a few NumPy scalars among tens of thousands of
    built-in values, which sent every state id through freeze/thaw of the
    whole state. Exact dicts with exact string keys and exact lists are
    rebuilt here in freeze_json's order. A subgraph the exact built-in copier
    accepts is the same JSON as its freeze/thaw copy and cannot raise there;
    every other node, including the first one freeze_json would reject, goes
    through freeze/thaw itself, so conversions and errors are unchanged.
    """
    from .core import freeze_json, thaw_json
    kind = type(value)
    if kind is dict or kind is list:
        copied = native_backend.native_json_copy(value, _digest_fallback)
        if copied is not _digest_fallback:
            return copied
        if kind is list:
            return [_thaw_owned(item) for item in value]
        if all(type(key) is str for key in value):
            return {key: _thaw_owned(item) for key, item in value.items()}
    return thaw_json(freeze_json(value))


def _owned_semantic_digest(value):
    """``semantic_digest(value)`` for an owned state graph with a few unusual leaves.

    The detached copy is an exact built-in graph, so the canonical encoder
    semantic_digest uses first gives the digest of its JSON dump; when that
    encoder is unavailable or declines, the dump below is the one
    semantic_digest makes.
    """
    copied = _thaw_owned(value)
    if native_backend._module is not None:
        result = native_backend.canonical_digest(copied, json.dumps, hashlib.sha256, _digest_fallback)
        if result is not _digest_fallback:
            return result
    payload = json.dumps(copied, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return 'sha256:' + hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _owned_digest_reference(value):
    """Canonical hash of synchronously owned engine JSON, without detaching it.

    Transitions and cursor reads are serialized by the engine owner. Validate
    exact built-in containers/leaves before encoding so custom objects retain
    semantic_digest's validation/conversion path. No mutable copy escapes.
    """
    pending, seen = [value], set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        kind = type(current)
        if kind is dict:
            if any(type(key) is not str for key in current):
                return semantic_digest(value)
            children = current.values()
        elif kind is list or kind is tuple:
            children = current
        else:
            return semantic_digest(value)
        for item in children:
            child_kind = type(item)
            if child_kind is dict or child_kind is list or child_kind is tuple:
                pending.append(item)
            elif not (child_kind is float or child_kind is int or child_kind is str or
                      child_kind is bool or child_kind is type(None)):
                # A replaced module-level semantic_digest keeps receiving the graph.
                if semantic_digest is _STOCK_SEMANTIC_DIGEST:
                    return _owned_semantic_digest(value)
                return semantic_digest(value)
    try:
        payload = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    except (TypeError, ValueError):
        return semantic_digest(value)
    return 'sha256:' + hashlib.sha256(payload.encode('utf-8')).hexdigest()


_STOCK_JSON_DUMPS = json.dumps
_CHUNK_DEPTH = 64


# Canonical bytes of the append-only ledgers' entries from the previous live step, by ledger index
# (_append_only_ledgers order): (entries, parts). Used only inside _ledger_digest_scope.
_ledger_digest_bytes = {}
_ledger_digest_active = contextvars.ContextVar('surgical_ledger_digest_active', default=None)


@contextlib.contextmanager
def _ledger_digest_scope(cache=None):
    """Reuse the canonical bytes of ledger entries already encoded by an earlier live step.

    Opened by ``step`` only for the bridge's sole-writer live steps. An entry of an append-only ledger
    (``_append_only_ledgers``) is never edited after it is appended, and the engine and its forks share
    the entry objects, so an entry that is the very object encoded before has the same canonical bytes.
    A ledger whose cached entries are not, by identity, a prefix of its current entries is encoded
    whole. A caller may supply a separate cache if its sole-writer guarantee ends at a different boundary.
    The bytes hashed are the bytes the full encoding gives (observations were 15 of the 22 ms of
    a late real-head state id). ``RESECTIONLAB_REFERENCE_PATHS=digest-ledger-cache`` encodes every entry.
    """
    if reference_paths.use_reference('digest-ledger-cache') or _ledger_digest_active.get() is not None:
        yield
        return
    token = _ledger_digest_active.set(_ledger_digest_bytes if cache is None else cache)
    try:
        yield
    finally:
        _ledger_digest_active.reset(token)


# Replays and other sole writers (step zero of December 10).
_sole_writer = contextvars.ContextVar('surgical_sole_writer', default=False)
_step_metrics = contextvars.ContextVar('surgical_step_metrics', default=True)


@contextlib.contextmanager
def sole_writer():
    """The caller is the only writer of every engine's state between that engine's steps.

    ``step`` keeps the id it computed for the state it commits (``_committed_identity``: the state object and its
    id). Inside this scope, while ``engine.state`` is still that very object, ``state_id`` returns the kept id and
    the next ``step`` takes it as its known before-state id (and reuses ledger bytes, ``_ledger_digest_scope``),
    so each committed state is hashed once. A state replaced by assignment is a different object and is hashed
    again; the scope's contract is that nobody edits a committed state in place between steps (replays, the
    segment bench). ``RESECTIONLAB_REFERENCE_PATHS=state-id-memo`` hashes at every request.
    """
    if reference_paths.use_reference('state-id-memo') or _sole_writer.get():
        yield
        return
    token = _sole_writer.set(True)
    try:
        yield
    finally:
        _sole_writer.reset(token)


@contextlib.contextmanager
def without_step_metrics():
    """``step`` outcomes leave out ``'metrics'`` (callers that read only status, reasons and ids: replays).

    ``metrics()`` is a function of the state with no effect on it, so the state, its id and the recorded history
    are unchanged; a caller that needs the metrics calls ``engine.metrics()``. ``RESECTIONLAB_REFERENCE_PATHS=
    step-metrics`` computes them at every step.
    """
    if reference_paths.use_reference('step-metrics'):
        yield
        return
    token = _step_metrics.set(False)
    try:
        yield
    finally:
        _step_metrics.reset(token)


@contextlib.contextmanager
def replaying():
    """The scope of a replay of recorded actions: ``sole_writer``, ``without_step_metrics`` and one scene metadata
    scope across the steps (``surgical_scene.metadata_scope``), in which each step ends with
    ``metadata_checkpoint``: the end-of-action proof, kept for the next step's first check (as the live loop
    does), so the scene's metadata is encoded once per action instead of at the start and end of each.
    ``RESECTIONLAB_REFERENCE_PATHS=scene-check-scope`` keeps the per-check proofs."""
    from .surgical_scene import metadata_scope
    with sole_writer(), without_step_metrics(), metadata_scope():
        yield


def _ledger_chunk(value, slot, depth):
    """Canonical bytes of a split ledger list, reusing the bytes of its cached entry prefix."""
    cache = _ledger_digest_active.get()
    cached = cache.get(slot)
    count = 0
    if cached is not None and len(cached[0]) <= len(value) and all(map(_flat_is, cached[0], value)):
        count = len(cached[0])
    parts = cached[1][:count] if count else []
    for item in value[count:]:
        part = _canonical_chunk(item, depth + 1)
        if part is None:
            return None
        parts.append(part)
    cache[slot] = (value[:], parts)
    return b'[' + b','.join(parts) + b']'


def _canonical_chunk(value, depth, whole=True, ledgers=None):
    """Canonical bytes of one subgraph, exactly as the whole-state reference encodes it.

    Canonical JSON with sorted keys composes: a dict is '{' + ','.join(key:value)
    + '}' in sorted key order and a list is '[' + ','.join(items) + ']'. Each
    subgraph goes to the native writer, whose output is the json.dumps output;
    a subgraph it declines (over its item budget, or holding a NumPy scalar or
    another unusual leaf) is split into its children, and an unusual leaf is
    encoded as the reference does, through ``_thaw_owned`` and json.dumps.
    None means the whole value must take the reference path.
    """
    kind = type(value)
    if kind is MaterialField:
        return _canonical_chunk(value.json_view(), depth, whole=whole, ledgers=ledgers)
    split = (kind is list or kind is tuple) and len(value) > 64 and type(value[0]) is dict
    if whole and not split:
        payload = native_backend.canonical_bytes(value, _digest_fallback)
        if payload is not _digest_fallback:
            return payload
    if depth >= _CHUNK_DEPTH:
        return None
    if kind is dict:
        if not all(type(key) is str for key in value):
            return None
        parts = []
        for key in sorted(value):
            # The top-level 'state' dict is known to exceed the writer's budget.
            part = _canonical_chunk(value[key], depth + 1, whole=depth > 0, ledgers=ledgers)
            if part is None:
                return None
            parts.append(_STOCK_JSON_DUMPS(key).encode() + b':' + part)
        return b'{' + b','.join(parts) + b'}'
    if kind is list or kind is tuple:
        if split and ledgers and id(value) in ledgers:
            return _ledger_chunk(value, ledgers[id(value)], depth)
        parts = []
        for item in value:
            part = _canonical_chunk(item, depth + 1, ledgers=ledgers)
            if part is None:
                return None
            parts.append(part)
        return b'[' + b','.join(parts) + b']'
    try:
        return _STOCK_JSON_DUMPS(_thaw_owned(value), sort_keys=True, separators=(',', ':'),
                                 allow_nan=False).encode()
    except (TypeError, ValueError, OverflowError, RecursionError):
        return None


def _chunked_owned_digest(value):
    """``_owned_digest(value)`` for a large state, encoded by the native writer in chunks.

    A late real-head state exceeds the native writer's single-call budget
    (65,536 items), which sent every state id through a Python walk and
    json.dumps. The same canonical byte stream is assembled from chunks that
    fit, and hashed once. Returns None (use the reference) when the stock
    encoder, digest or native writer is not in place, or for any value the
    reference would reject or convert specially.
    """
    if (type(value) is not dict or semantic_digest is not _STOCK_SEMANTIC_DIGEST
            or json.dumps is not _STOCK_JSON_DUMPS or not native_backend.canonical_bytes_available()):
        return None
    ledgers = None
    if _ledger_digest_active.get() is not None and type(value.get('state')) is dict:
        ledgers = {id(ledger): index for index, ledger in enumerate(_append_only_ledgers(value['state']))}
    payload = _canonical_chunk(value, 0, whole=False, ledgers=ledgers)
    if payload is None:
        return None
    return 'sha256:' + hashlib.sha256(payload).hexdigest()


def _copy_atomic_type(kind):
    # Membership/equality would dispatch an unusual metaclass __eq__.
    # Only these exact built-in scalar types may bypass deepcopy.
    return kind is float or kind is int or kind is str or kind is bool or kind is type(None)


def _displacement_snapshot(field):
    """Exact private cache identity for built-in finite float triples.

    A fresh sorted-key/IEEE-byte snapshot detects public in-place edits and
    preserves signed zero without repeatedly formatting the displacement map
    as JSON. Unusual containers/leaves retain the canonical validation path.
    This identity never replaces a public state digest or serialized value.
    """
    if type(field) is not dict:
        return None
    # Large active patches would otherwise revalidate and repack thousands
    # of Python floats at each query. Small fields keep the local fast path.
    if len(field) >= 256:
        native = native_backend.displacement_snapshot(field)
        if native is not NotImplemented:
            return native
    if not all(type(key) is str for key in field):
        return None
    keys = tuple(sorted(field))
    rows = [field[key] for key in keys]
    if not all(type(row) is list and len(row) == 3 and type(row[0]) is float and
               type(row[1]) is float and type(row[2]) is float for row in rows):
        return None
    values = array('d', itertools.chain.from_iterable(rows))
    if values.itemsize != 8 or not np.isfinite(np.frombuffer(values, dtype=np.float64)).all():
        return None
    return keys, values.tobytes()


_engine_copy_fallback = object()
_engine_copy_names = ('deepcopy', '_deepcopy_atomic', '_deepcopy_list', '_deepcopy_dict', '_keep_alive')
_engine_copy_functions = tuple(getattr(copy, name, None) for name in _engine_copy_names)
_engine_copy_genuine = all(type(function) is _copy_function_type
    and function.__module__ == 'copy' and function.__name__ == name
    and function.__globals__ is copy.__dict__
    for name, function in zip(_engine_copy_names, _engine_copy_functions))
_engine_copy_originals = (tuple((function.__code__, function.__defaults__)
    for function in _engine_copy_functions) if _engine_copy_genuine else ())
_engine_copy_dispatch = getattr(copy, '_deepcopy_dispatch', None)
_engine_copy_entries = tuple(zip((type(None), int, float, bool, str, list, dict),
    (*(_engine_copy_functions[1],) * 5, _engine_copy_functions[2], _engine_copy_functions[3])))
_engine_copy_genuine = (_engine_copy_genuine and type(_engine_copy_dispatch) is dict
    and all(_engine_copy_dispatch.get(kind) is function for kind, function in _engine_copy_entries))
try:
    # Unexecuted loader code detects hooks installed before this module imported.
    _engine_copy_module_code = copy.__spec__.loader.get_code('copy')
    _engine_copy_source_codes = {code.co_name: code for code in _engine_copy_module_code.co_consts
                                if type(code) is _copy_code_type}
    _engine_copy_genuine = (_engine_copy_genuine and all(function.__code__ == _engine_copy_source_codes.get(name)
        for name, function in zip(_engine_copy_names, _engine_copy_functions)))
except (AttributeError, ImportError, OSError, NotImplementedError, TypeError, ValueError):
    _engine_copy_genuine = False
if _engine_copy_genuine:
    _engine_copy_defaults = _engine_copy_functions[0].__defaults__
    _engine_copy_genuine = (type(_engine_copy_defaults) is tuple and len(_engine_copy_defaults) == 2
        and _engine_copy_defaults[0] is None and type(_engine_copy_defaults[1]) is list
        and len(_engine_copy_defaults[1]) == 0
        and _engine_copy_functions[1].__defaults__ is None
        and all(type(function.__defaults__) is tuple and len(function.__defaults__) == 1
            and function.__defaults__[0] is _engine_copy_functions[0]
            for function in _engine_copy_functions[2:4])
        and _engine_copy_functions[4].__defaults__ is None)


def _engine_copy_hooks_unchanged():
    return (_engine_copy_genuine and copy.__dict__.get('_deepcopy_dispatch') is _engine_copy_dispatch
        and all(copy.__dict__.get(name) is function and function.__code__ is code
            and function.__defaults__ is defaults
            for name, function, (code, defaults) in zip(
                _engine_copy_names, _engine_copy_functions, _engine_copy_originals))
        and all(_engine_copy_dispatch.get(kind) is function for kind, function in _engine_copy_entries))


def _seed_material_copy(value, memo):
    """Supply the owned field's fork to the exact-builtin copier through its usual memo."""
    cusa = value.get(cusa_v4.PROPERTY) if type(value) is dict else None
    field = cusa.get(removal_field.PROPERTY) if type(cusa) is dict else None
    if (type(field) is MaterialField and id(field) not in memo and id(value) not in memo
            and not reference_paths.use_reference('material-copy-memo') and _engine_copy_hooks_unchanged()):
        copy.deepcopy(field, memo)


def _copy_engine_data(value, memo=None):
    """Detach engine graphs with native or unchanged reference copy semantics."""
    memo = {} if memo is None else memo
    _seed_material_copy(value, memo)
    copied = native_engine_copy(value, memo, _engine_copy_fallback)
    return _copy_engine_data_reference(value, memo) if copied is _engine_copy_fallback else copied


def _copy_engine_data_split(value, memo=None, _whole=True):
    """``_copy_engine_data`` for a large graph the bounded native copy declines as a whole.

    A saved record or a real-head state is declined for its size or for a few
    NumPy scalars, which sent all of it through the Python reference copy.
    Containers are rebuilt here exactly as the reference rebuilds them (same
    memo entries, same order), and each child is again offered to the native
    copy, whose result for an admitted child is the reference result.
    ``_whole=False`` skips the native attempt on ``value`` itself (a caller
    that knows it would be declined; a declined attempt costs about as much
    as the copy it abandons), never on its children.
    """
    memo = {} if memo is None else memo
    kind = type(value)
    if _copy_atomic_type(kind):
        return value
    if id(value) in memo:
        return memo[id(value)]
    copied = native_engine_copy(value, memo, _engine_copy_fallback) if _whole else _engine_copy_fallback
    if copied is not _engine_copy_fallback:
        return copied
    if kind is list and not all(_copy_atomic_type(type(item)) for item in value) and not (
            len(value) == 8 and all(type(row) is list and len(row) == 3 and type(row[0]) is float and
                                    type(row[1]) is float and type(row[2]) is float for row in value)):
        result = []
        memo[id(value)] = result
        result.extend(_copy_engine_data_split(item, memo) for item in value)
        return result
    if (kind is dict and all(_copy_atomic_type(type(key)) for key in value)
            and not all(_copy_atomic_type(type(item)) for item in value.values())):
        result = {}
        memo[id(value)] = result
        for key, item in value.items():
            result[key] = _copy_engine_data_split(item, memo)
        return result
    return _copy_engine_data_reference(value, memo)


def _detached(value):
    """``copy.deepcopy(value)`` of engine data; with stock deepcopy hooks, by the split native copy."""
    return _copy_engine_data_split(value) if _engine_copy_hooks_unchanged() else copy.deepcopy(value)


def _copy_engine_data_reference(value, memo=None):
    """Detach engine JSON graphs without visiting every scalar via deepcopy.

    Long histories contain large flat cell/pose/event arrays. Built-in scalar
    leaves are immutable; copying their containing list/dict in C preserves
    their exact values and order. The shared memo retains aliases and cycles.
    Subclasses and other values keep ordinary deepcopy behavior.
    """
    memo = {} if memo is None else memo
    kind = type(value)
    if _copy_atomic_type(kind):
        return value
    if id(value) in memo:
        return memo[id(value)]
    if kind is list:
        if all(_copy_atomic_type(type(item)) for item in value):
            result = value.copy()
            memo[id(value)] = result
            return result
        if (len(value)==8 and all(type(row) is list and len(row)==3 and
                type(row[0]) is float and type(row[1]) is float and
                type(row[2]) is float for row in value)):
            # Source-cell corner fields are eight scalar triples. Copy rows in
            # C, while preserving every pre-existing/cross-field memo alias.
            result=[];memo[id(value)]=result
            for row in value:
                key=id(row)
                if key not in memo:memo[key]=row.copy()
                result.append(memo[key])
            return result
        result = []
        memo[id(value)] = result
        result.extend(_copy_engine_data_reference(item, memo) for item in value)
        return result
    if kind is dict and all(_copy_atomic_type(type(key)) for key in value):
        if all(_copy_atomic_type(type(item)) for item in value.values()):
            result = value.copy()
            memo[id(value)] = result
            return result
        result = {}
        memo[id(value)] = result
        for key, item in value.items():
            result[key] = _copy_engine_data_reference(item, memo)
        return result
    return copy.deepcopy(value, memo)


class _OperationCheckFailed(Exception):
    """Keep cancellation callbacks out of surgical domain-error handlers."""
    def __init__(self, cause):
        self.cause = cause


def _checked_operation(check):
    try:
        check()
    except BaseException as cause:
        raise _OperationCheckFailed(cause) from None


_sequential_sums = {}


def _sequential_sum(value, count):
    """``0.`` plus ``value`` added ``count`` times in sequence, with the rounding of each addition."""
    table = _sequential_sums.setdefault(value, [0.])
    while len(table) <= count:
        table.append(table[-1] + value)
    return table[count]


def _removal_volumes(engine, lacerated, prepared_removed=frozenset()):
    """``metrics()``'s removed volume by label name and its target volume, exactly as the per-cell sums.

    Each per-name total and the target total add the same voxel volume once per cell, so each depends
    only on its cell count; the counts come from one vectorised label lookup and the sums from a table
    of the sequential additions (bit-identical, including the integer 0 of an empty target sum). Names
    keep the order of their first cell. ``RESECTIONLAB_REFERENCE_PATHS=metrics-counts`` sums per cell.
    """
    removed, volume = engine.state['removed'], engine.scene.voxel_mm3
    if prepared_removed:
        removed = [i for i in removed if i not in prepared_removed]
    labels = engine.scene.labels.ravel()
    if (reference_paths.use_reference('metrics-counts') or type(removed) is not list or type(volume) is not float
            or not all(type(cell) is int for cell in removed)):
        by_label = {}
        for i in removed:
            name = engine.by_label[int(labels[i])]['name']
            by_label[name] = by_label.get(name, 0.) + volume
        return by_label, sum(volume for i in removed if i not in lacerated and engine.by_label[int(labels[i])].get('target'))
    if not removed:
        return {}, 0
    ids = np.asarray(removed, dtype=np.int64)
    cell_labels = labels[ids]
    found, first, counts = np.unique(cell_labels, return_index=True, return_counts=True)
    named = {}
    for k in np.argsort(first, kind='stable').tolist():
        name = engine.by_label[int(found[k])]['name']
        named[name] = named.get(name, 0) + int(counts[k])
    by_label = {name: _sequential_sum(volume, count) for name, count in named.items()}
    targets = [int(label) for label in found.tolist() if engine.by_label[int(label)].get('target')]
    chosen = np.isin(cell_labels, targets)
    if lacerated:
        chosen &= ~np.isin(ids, np.fromiter(lacerated, dtype=np.int64, count=len(lacerated)))
    count = int(np.count_nonzero(chosen))
    return by_label, (_sequential_sum(volume, count) if count else 0)


def _scene_bounded_check(check):
    """``check`` preceded by the scene metadata scope boundary (surgical_scene.metadata_scope).

    A caller callback is foreign code that may edit the scene; every scene check answered from an
    earlier proof is proved again before it runs, and the next check after it proves anew. A native
    stop token wrapper keeps its token and deadline.
    """
    if check is None or reference_paths.use_reference('scene-check-scope'):
        return check
    bridge = sys.modules.get(__package__ + '.desktop_bridge')
    if bridge is not None and bridge._stock_request_cancellation(check):
        return check  # The desktop's own cancellation check (exact code identity) edits nothing.
    from .surgical_scene import metadata_scope_boundary
    from .surgical_native_control import NativeCheck

    def bounded():
        metadata_scope_boundary()
        return check()
    if type(check) is NativeCheck:
        return NativeCheck(bounded, check._token, deadline=check._deadline)
    return bounded


def finite(value, size=None):
    a = np.asarray(value, float)
    if not np.isfinite(a).all() or size is not None and a.shape != (size,):
        raise ValueError('Finite coordinates with the declared dimension are required')
    return a


def rotation(q):
    q = finite(q, 4)
    if abs(np.linalg.norm(q) - 1) > 1e-5: raise ValueError('Orientation must be a unit xyzw quaternion')
    return Rotation.from_quat(q)


# Slack added to pair_conflict's threshold before the box screen may decide.
# Segment coordinates are tens to hundreds of millimetres, so the reference
# distance has rounding error near 1e-12 mm; 1e-6 mm leaves a wide margin.
_SEPARATION_SLACK_MM = 1e-6

# Six face diagonals and four body diagonals. Leave the projections
# unnormalised so each one is just a signed sum of coordinates.
_SEPARATION_DIAGONALS = np.array([
    [1., 1., 0.], [1., -1., 0.], [1., 0., 1.], [1., 0., -1.],
    [0., 1., 1.], [0., 1., -1.], [1., 1., 1.], [1., 1., -1.],
    [1., -1., 1.], [1., -1., -1.],
]).T
_SEPARATION_LENGTHS = np.linalg.norm(_SEPARATION_DIAGONALS, axis=0)
_SEPARATION_DIAGONALS.setflags(write=False)
_SEPARATION_LENGTHS.setflags(write=False)


def _capsules_separated(first, second, predicate):
    """True only when every capsule pair is provably clear of ``pair_conflict``.

    The Euclidean distance between two segments is at least the gap between
    their axis-aligned bounding boxes along any axis. When that gap exceeds
    ``ar + br + 1e-9`` (pair_conflict's threshold) plus a rounding slack for
    every pair, pair_conflict must return False, so the exact scalar/native
    predicate need not run. Any doubt (a patched predicate or helper, unusual
    shapes, non-finite input, a pair inside the slack) returns False and the
    caller runs the unchanged exact check.
    """
    from . import surgical_motion as motion
    if (predicate is not _PAIR_CONFLICT or not first or not second
            or not motion._contact_helpers_unchanged(motion.segments_within_distance)):
        return False
    try:
        a = np.array([(capsule[0], capsule[1]) for capsule in first], dtype=np.float64)
        b = np.array([(capsule[0], capsule[1]) for capsule in second], dtype=np.float64)
        ra = np.array([capsule[2] for capsule in first], dtype=np.float64)
        rb = np.array([capsule[2] for capsule in second], dtype=np.float64)
    except (TypeError, ValueError, IndexError):
        return False
    if (a.shape != (len(first), 2, 3) or b.shape != (len(second), 2, 3)
            or not (np.isfinite(a).all() and np.isfinite(b).all() and np.isfinite(ra).all() and np.isfinite(rb).all())
            or (ra < 0).any() or (rb < 0).any()):
        return False
    gap = np.maximum(b.min(axis=1)[None] - a.max(axis=1)[:, None],
                     a.min(axis=1)[:, None] - b.max(axis=1)[None]).max(axis=-1)
    threshold = ra[:, None] + rb[None] + (1e-9 + _SEPARATION_SLACK_MM)
    clear = gap > threshold
    if clear.all():
        return True
    if reference_paths.use_reference('action-axis-boxes'):
        return False
    # Long oblique tools can have overlapping boxes for an entire stroke.
    # A gap between their projections onto d is bounded by |d| times
    # their separation. Each pair needs one strict separating direction.
    # Keep roundoff well below the slack and defer atypical scales.
    if np.abs(a).max() > 1e6 or np.abs(b).max() > 1e6 or ra.max() > 1e6 or rb.max() > 1e6:
        return False
    x, y = a @ _SEPARATION_DIAGONALS, b @ _SEPARATION_DIAGONALS
    diagonal_gap = np.maximum(y.min(axis=1)[None] - x.max(axis=1)[:, None],
                              x.min(axis=1)[:, None] - y.max(axis=1)[None])
    return bool((clear | (diagonal_gap > threshold[..., None] * _SEPARATION_LENGTHS).any(axis=-1)).all())


def _flat_scalar_map(value):
    """An exact dict of exact str keys to exact int or float values.

    The same test as ``all(type(key) is str and type(amount) in (int, float))``
    by type identity, run in C over the keys and values of a map that grows
    with every bone or tissue cell the drill has touched.
    """
    if type(value) is not dict:
        return False
    if not all(map(_flat_is, map(type, value), _flat_repeat(str))):
        return False
    amounts = value.values()
    return (sum(map(_flat_is, map(type, amounts), _flat_repeat(int)))
            + sum(map(_flat_is, map(type, amounts), _flat_repeat(float)))) == len(value)


def _microstep_checkpoint(state, _seed=None):
    """Copy rollback state, preserving aliases and independently owned fields.

    ``_seed`` (used only by ``_shared_ledger_checkpoint``) pre-fills the copy
    memo with objects the checkpoint shares instead of copying.

    Surgical state is a JSON data graph with built-in scalar leaves. Exact
    flat removed/debris containers and three scalar drilling maps can be copied
    in C and seeded into the deepcopy memo. Continuum/kinematic JSON fields use
    the same alias-preserving copier as engine clones; unusual nested/subclass
    values retain ordinary deepcopy. Fresh guards also handle public state edits.
    This preserves data-graph semantics, not adversarial custom __deepcopy__
    methods whose behavior depends on when another object enters the memo.

    Component summaries retain their existing exemption: microsteps never
    mutate them; finalize_action replaces them. Existing memo entries take
    precedence even if unusual public state aliases one of these fields.
    """
    components = state.get('flapComponents')
    memo = {id(components): components} if components is not None else {}
    if _seed:
        memo = {**_seed, **memo}
    for name in ('removed', 'debris'):
        value = state.get(name)
        if id(value) in memo:
            continue
        if name == 'removed':
            flat = type(value) is list and (_try_removed_native(value) is True or
                all(map(_strict_int_is, map(type, value), _strict_int_repeat(int))))
        else:
            flat = _flat_scalar_map(value)
        if flat:
            memo[id(value)] = value.copy()
    drilling = state.get('drillingV2')
    if type(drilling) is dict:
        for name in ('workJ', 'temperatureC', 'thermalDoseCSeconds'):
            value = drilling.get(name)
            if id(value) in memo:
                continue
            if _flat_scalar_map(value):
                memo[id(value)] = value.copy()
    # Preserve caller-installed deepcopy hooks and the established flat-field admission.
    if _engine_copy_hooks_unchanged():
        # Operative exposure bodies can hold NumPy scalars, which decline the
        # bounded native copy of the whole graph and sent every microstep of a
        # real-head rehearsal through deepcopy. Copy the remaining fields
        # natively and that one field with the engine-clone copier, sharing one
        # memo so every cross-field alias is preserved exactly as before. A
        # declined native copy leaves memo intact for the paths below.
        exposure = state.get('operativeExposureV1') if type(state) is dict else None
        whole = state if exposure is None else {name: value for name, value in state.items()
                                                 if name != 'operativeExposureV1'}
        _seed_material_copy(state, memo)
        copied = native_engine_copy(whole, memo, _engine_copy_fallback)
        if copied is not _engine_copy_fallback:
            if exposure is not None:
                _copy_engine_data(exposure, memo)
            return copy.deepcopy(state, memo)
    # Corner fields contain thousands of immutable scalar leaves. Recursing
    # through deepcopy for every float dominated rollback during retraction.
    # Use one shared memo across all fields so public cross-field aliases and
    # cycles retain exactly the existing data-graph semantics.
    for name in ('brainContinuumV1', 'deformation', 'deformationModel'):
        value = state.get(name)
        if type(value) is dict and id(value) not in memo:
            _copy_engine_data(value, memo)
    return copy.deepcopy(state, memo)


_STOCK_MICROSTEP_CHECKPOINT = _microstep_checkpoint

# Verification of unchanged-world scopes: every pinned occupancy answer is
# re-keyed and must be the same owner (tests and RESECTIONLAB_VERIFY_OCCUPANCY_PIN=1).
_occupancy_pin_verify = [os.environ.get('RESECTIONLAB_VERIFY_OCCUPANCY_PIN', '') not in ('', '0')]


_OBSERVE_OMIT_FIELDS = frozenset({'observations', 'protection', 'physics', 'operativeExposureV1'})


def _append_only_ledgers(state):
    """State lists the engine only ever appends to.

    Invariant (relied on by the shared rollback and the transition clone): an
    entry of ``observations``, ``injuryV1.events`` or ``navigationV1.readings``
    is a freshly built dict that no code edits after appending it. The append
    sites are surgical_effects (mapping), surgical_navigation and
    surgical_resection_assessment (surface-fluid inspection) for observations,
    surgical_injury._event for events and surgical_navigation for readings.
    A step event built from such an entry is a detached copy, so a caller
    editing a returned event cannot edit the shared ledger.
    """
    if type(state) is not dict:
        return []
    found = []
    observations = state.get('observations')
    if type(observations) is list:
        found.append(observations)
    for field, name in (('injuryV1', 'events'), ('navigationV1', 'readings')):
        owner = state.get(field)
        if type(owner) is dict and type(owner.get(name)) is list:
            found.append(owner[name])
    return found


def _ledger_entry_seed(state, seed=None):
    """Copy memo entries that share each ledger entry instead of copying it."""
    seed = {} if seed is None else seed
    for ledger in _append_only_ledgers(state):
        for entry in ledger:
            if type(entry) is dict or type(entry) is list:
                seed.setdefault(id(entry), entry)
    return seed


def _shared_ledger_checkpoint(state):
    """``_microstep_checkpoint`` that shares the append-only ledgers with the live state.

    The ledgers dominate a late real-head state (observations were 78 percent
    of its items) and a substep only appends to them, so the rollback keeps
    each ledger object and its entries and records the entries it held. A
    rollback restores exactly those entries (``_restore_ledgers``); every other
    field is the ordinary checkpoint copy.
    """
    seed, restore = {}, []
    for ledger in _append_only_ledgers(state):
        if id(ledger) in seed:
            continue
        seed[id(ledger)] = ledger
        restore.append((ledger, tuple(ledger)))
    _ledger_entry_seed(state, seed)
    return _microstep_checkpoint(state, seed), restore


def _restore_ledgers(restore):
    for ledger, entries in restore:
        ledger[:] = entries


def _operative_body_owners(scene):
    """Exposure body of each source cell, built once per scene declaration (read-only for engines)."""
    declaration = scene.properties['operativeExposureV1']
    cached = getattr(scene, '_operative_body_owner_cache', None)
    if cached is None or cached[0] is not declaration:
        cached = (declaration, {cell: name for name, body in declaration['bodies'].items()
                                for cell in body['cells']})
        scene._operative_body_owner_cache = cached
    return cached[1]


class SurgicalEngine:
    # Display adapters may reuse only fields with an authenticated resident
    # value. This advertises optional copy omission to older replay adapters;
    # ordinary/public views retain the complete detached payload. The live
    # view delta (surgical_view_delta) omits the fields its client already
    # holds unchanged; nothing is omitted unless a caller names it.
    _view_omit_fields = frozenset({
        'flapComponents', 'observations', 'protection', 'scene', 'catalog', 'originalTargetResidualMm3',
        'removed', 'moved', 'cuts', 'holds', 'contact', 'thermal', 'fluid', 'cutEdges', 'separatedAttachments',
        'transectedEdges', 'debris', 'sources', 'meshCutEdges', 'meshSeams', 'vesselConnections', 'vesselWounds',
        'deformation', 'deformationModel', 'drillingV2', 'vesselsV2', 'vascularGraphV1', 'bipolarThermalV1',
        'cusaV3', 'cusaV4', 'suctionTractionV1', 'brainShiftV1', 'physics', 'operativeExposureV1',
        'displayFieldPoolsV1', 'vesselLumenV1', 'cutBoundaryTransportV1', 'sourcePialBoundaryV1', 'materialBoundaryV1',
        'declaredModelsV1'})

    def __getattr__(self, name):
        if name in ('state', 'actions', 'history') and self.__dict__.get('_resident') is not None:
            from .surgical_native_engine import field
            return field(self, name)
        raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")

    def __init__(self, scene, *, protection=None, guard_config=None, cranial_stages=None):
        scene.require_cache_source()
        self.scene = scene
        self._operative = 'operativeExposureV1' in scene.properties
        from .surgical_motion import AXIAL_SWEEP_PROPERTY, AXIAL_SWEEP_POLICY
        self._axial_tool_sweep = AXIAL_SWEEP_PROPERTY in scene.properties
        if self._axial_tool_sweep and (
                scene.properties[AXIAL_SWEEP_PROPERTY] != AXIAL_SWEEP_POLICY
                or self._operative
                or not (scene.source.get('adapter') or {}).get('nativeWall')
                or not getattr(scene, '_vessel_source_walls', ())
                or not vessel_rods.wall_sweep_enabled(self)
                or not vessel_rods.bounded_tissue_capacity_enabled(self)):
            raise ValueError('TOOL_SWEEP_POLICY_REQUIRES_SUPPORTED_NATIVE_WALL')
        self._vessel_tool_clock = scene.properties.get(vessel_rods.TOOL_CONTACT_CLOCK_PROPERTY)
        if vessel_rods.TOOL_CONTACT_CLOCK_PROPERTY in scene.properties and (
                self._vessel_tool_clock not in vessel_rods.TOOL_CONTACT_CLOCK_POLICIES
                or self._operative
                or not getattr(scene, '_vessel_source_walls', ())
                or not vessel_rods.wall_sweep_enabled(self)
                or not vessel_rods.bounded_tissue_capacity_enabled(self)):
            raise ValueError('VESSEL_TOOL_CONTACT_CLOCK_REQUIRES_SUPPORTED_NATIVE_WALL')
        if vessel_rods.ATTACHMENT_COUPLING_PROPERTY in scene.properties:
            from .surgical_deformation_v2 import _settings
            if (not vessel_rods.reciprocal_attachments_enabled(self)
                    or self._operative
                    or not scene.properties.get('tissuePhysicsV2') or 'brainContinuumV1' in scene.properties
                    or not getattr(scene, '_vessel_source_walls', ())
                    or not vessel_rods.wall_sweep_enabled(self)
                    or not vessel_rods.bounded_tissue_capacity_enabled(self)
                    or _settings(self)['fixedStepSeconds'] != vessel_rods.STEP_SECONDS):
                raise ValueError('VESSEL_ATTACHMENT_COUPLING_REQUIRES_SUPPORTED_NATIVE_WALL')
        if vessel_rods.WORKING_AXIS_PROPERTY in scene.properties and (
                not vessel_rods.working_axis_constraint_enabled(self)
                or self._operative
                or not getattr(scene, '_vessel_source_walls', ())
                or not vessel_rods.wall_sweep_enabled(self)
                or not vessel_rods.bounded_tissue_capacity_enabled(self)):
            raise ValueError('VESSEL_WORKING_AXIS_POLICY_REQUIRES_SUPPORTED_NATIVE_WALL')
        self.tools = TOOLS
        self._operative_tool_revision = 0
        # Opt-in injury mode; absent, every transition and state id is unchanged.
        self._injury = injury.profile(scene)
        if self._operative:
            # An operative exposure runs on any reconstruction, whatever its
            # source class. A host provenance declaration, when present, must
            # be well formed; it records evidence, not permission.
            from .surgical_host_rehearsal import declaration as host_rehearsal
            host_rehearsal(scene)
            from .surgical_tools import tools_for_operative_profile
            declaration = scene.properties['operativeExposureV1']
            revision = declaration.get('instrumentGeometryRevision', 1) if isinstance(declaration, dict) else None
            if type(revision) is not int or revision not in (1, 2, 3):
                raise ValueError('OPERATIVE_INSTRUMENT_GEOMETRY_REVISION_REQUIRED')
            if (not scene.properties.get('tissuePhysicsV2') or cranial_stages is not None or
                    any(contract in scene.properties for contract in ('planarBladeManeuverV1', 'cranialMillingV1', 'cranialAccessV1'))):
                raise ValueError('OPERATIVE_EXPOSURE_REQUIRES_COMPATIBLE_PHYSICS')
            self._operative_tool_revision = revision
            self.tools = tools_for_operative_profile(True)
        from .surgical_milling import resolve_contract
        self._cranial_access = resolve_contract(scene)
        from .surgical_rl_protection import GuardConfig, ProtectionSet, missing_critical, protection_contract, declared_scene_protection
        declared = declared_scene_protection(scene, protection)
        from .surgical_procedure_policy import PROPERTY as PROCEDURE_PROPERTY, procedure_protection, procedure_admission
        self._procedure_policy = None
        if PROCEDURE_PROPERTY in scene.properties:
            admission = procedure_admission(scene, declared)
            if not admission['available']:
                block = admission['blockers'][0]
                raise ValueError(block['code'] + ': ' + block['message'])
            declared = procedure_protection(scene, declared)
            self._procedure_policy = {'schema': admission['schema'], 'policyId': admission['policyId'],
                'policyHash': admission['policyHash']}
        if declared is not protection:
            # Missing evidence remains explicit unknown coverage. Declared
            # memberships are nevertheless mandatory for every live caller.
            protection = declared
            if guard_config is None:
                guard_config = GuardConfig(require_critical_coverage=self._procedure_policy is not None)
        self.protection = protection
        self.guard_config = guard_config
        self._protection_contract = None
        self._protected_ids = frozenset()
        if protection is not None or guard_config is not None:
            self.protection = protection if protection is not None else ProtectionSet(scene)
            self.guard_config = guard_config if guard_config is not None else GuardConfig()
            if not isinstance(self.guard_config, GuardConfig): raise ValueError('Shared GuardConfig required')
            if self.protection.scene.identity != scene.identity: raise ValueError('Protection scene mismatch')
            missing = missing_critical(self.protection)
            if self.guard_config.require_critical_coverage and missing:
                raise ValueError('MISSING_CRITICAL_ANNOTATIONS: ' + ', '.join(missing))
            self._protected_ids = frozenset(map(int, self.protection.cells))
            self._protection_contract = protection_contract(self.protection, self.guard_config)
        self.grid = GeometryScene(np.zeros(scene.shape, bool), scene.affine)
        from .surgical_geometry_cache import SurgicalCellCoverCache
        self._cell_cover_cache = SurgicalCellCoverCache(self.grid, scene.identity)
        self.by_label = {r['id']: r for r in scene.regions}
        corners = np.array(list(itertools.product(*[(0, n - 1) for n in scene.shape]))) @ scene.affine[:3, :3].T + scene.affine[:3, 3]
        center = corners.mean(axis=0)
        self.state = {'removed': [], 'cuts': [], 'separated': [], 'holds': {}, 'fluid': {}, 'thermal': {},
                      'contact': {}, 'vesselEncounters': [], 'materialExposure': {}, 'sources': copy.deepcopy(scene.properties.get('bleedingSources', [])),
                      'observations': [], 'elapsedSeconds': 0., 'travelMm': 0., 'fluidAddedMm3': 0.,
                      'fluidRemovedMm3': 0., 'fluidEscapedMm3': 0., 'debrisMm3': 0.,
                      'slots': {s: {'instrument': tool, 'position': [float(center[0] + dx), float(center[1]), float(corners[:, 2].min() - 5)],
                                    'quaternion': [0., 0., 0., 1.], 'active': False, 'inserted': False, 'grip': [], 'parameters': {}}
                                for s, tool, dx in [('left', 'cranial_drill', -6), ('right', 'cusa', 6)]}}
        self.actions = []
        self.history = []
        self._legacy_guard_partial_actions = frozenset()
        self._occupancy_cache = None
        self._removed_ids_proof = None
        from .surgical_effects import initialize_effect_state
        initialize_effect_state(self)
        if self._injury is not None:
            injury.initialize(self)
        # Opt-in selective CUSA and suction traction; absent, nothing changes.
        cusa_v4.initialize(self)
        suction_traction.initialize(self)
        if 'vesselLumenV1' in scene.properties:
            from .surgical_vessel_lumen import initialize as initialize_vessel_lumen
            initialize_vessel_lumen(self)
        self._cranial_stages = None
        self._cranial_stage_bone_prefix = None
        self._cranial_stage_permission = None
        if cranial_stages is not None:
            from .surgical_cranial_stages import validate_stage_contract
            self._cranial_stages = validate_stage_contract(self, cranial_stages)
        if self._operative:
            from . import surgical_operative_exposure as exposure
            from .surgical_exterior import parked_slots
            self.state['toolMechanicsRevision'] = 2
            surgical_clock.configure(self)
            from .surgical_cusa_v3 import initialize as initialize_cusa
            initialize_cusa(self)
            parked_slots(self)
            exposure.initialize(self)
            from . import surgical_bone_rest
            surgical_bone_rest.initialize(self)
            self._operative_body_for_cell = _operative_body_owners(scene)
            self.state['operativeInstrumentCatalogHash'] = semantic_digest(catalog(operative=self._operative_tool_revision))
        if vessel_rods.wall_sweep_enabled(self):
            vessel_rods.check_wall_topology(self)
        # Opt-in brain-shift and navigation scenarios; absent, nothing changes.
        from .surgical_brain_shift import declaration as brain_shift_declaration
        from .surgical_navigation import declaration as navigation_declaration
        self._brain_shift = brain_shift_declaration(scene)
        self._navigation = navigation_declaration(scene)
        if 'sourcePialBoundaryV1' in scene.properties:
            from .surgical_pial_boundary import initialize as initialize_pial_boundary
            initialize_pial_boundary(self)
        if self._navigation is not None:
            from .surgical_tools import NAVIGATION_POINTER
            self.tools = {**self.tools, 'navigation_pointer': NAVIGATION_POINTER}
        self._native_initial_state_id = self.state_id

    def _kept_state_id(self):
        """The id ``step`` kept for this very state object, inside ``sole_writer`` only (else None)."""
        held = self.__dict__.get('_committed_identity')
        if held is not None and held[0] is self.__dict__.get('state') and _sole_writer.get():
            return held[1]
        return None

    @property
    def state_id(self):
        kept = self._kept_state_id()
        if kept is not None:
            return kept
        if self.__dict__.get('_resident') is not None:
            from .surgical_native_engine import sync
            if sync(self):
                return native_backend._module.simulation_identity(self.__dict__['_resident'])
        value = {'scene': self.scene.identity, 'state': self.state,
            **({'protectionContract': self._protection_contract['contentHash']} if self._protection_contract else {}),
            **({'cranialStagesContract': self._cranial_stages.content_hash} if self._cranial_stages is not None else {})}
        if not reference_paths.use_reference('digest'):
            digest = _chunked_owned_digest(value)
            if digest is not None:
                return digest
        return _owned_digest(value)

    def fresh(self):
        """Intact anatomy with the same evidence and guard policy."""
        result = type(self)(self.scene, protection=self.protection, guard_config=self.guard_config,
            **({'cranial_stages':self._cranial_stages} if self._cranial_stages is not None else {}))
        if '_recorded_jaw_type' in self.__dict__:
            result._recorded_jaw_type = self._recorded_jaw_type
        return result

    def guard_report(self):
        from .surgical_rl_protection import missing_critical
        if self.protection is None:
            return {'configured': False, 'mode': 'unconfigured-research', 'contractId': None,
                'status': 'unknown-coverage', 'missingRequired': ['brainstem'], 'clearanceMm': 0.,
                'criticalMaxDisplacementMm': None, 'anatomicalCompleteness': 'unknown',
                'clinicalValidation': 'none', 'structures': [], 'unknownStructures': ['critical anatomy not supplied']}
        missing = missing_critical(self.protection)
        return {**self.protection.report(), 'configured': True,
            'mode': 'strict-research' if self.guard_config.require_critical_coverage else 'relaxed-research',
            'contractId': self._protection_contract['contentHash'], 'missingRequired': list(missing),
            'status': 'unknown-coverage' if missing else 'declared-masks-only',
            'criticalMaxDisplacementMm': self.guard_config.critical_max_displacement_mm}

    def clone(self):
        if self.__dict__.get('_resident') is not None:
            from .surgical_native_engine import clone
            result = clone(self)
            if result is not None:
                return result
        other = copy.copy(self)
        # A real-head state is declined whole by the bounded native copy (its
        # size, a few NumPy scalars), which sent all of it through the Python
        # reference copy (about 60 ms late in the operation). The split copy
        # rebuilds the same containers with the same memo and offers each child
        # to the native copy; the result is the reference result.
        if _engine_copy_hooks_unchanged() and not reference_paths.use_reference('clone-split'):
            # The whole state is declined, so it is not offered (that attempt
            # alone cost 35 ms on the haemostasis checkpoint); its fields are.
            other.state = _copy_engine_data_split(self.state, _whole=type(self.state) is not dict)
            other.actions = _copy_engine_data_split(self.actions)
            other.history = _copy_engine_data_split(self.history)
        else:
            other.state = _copy_engine_data(self.state)
            other.actions = _copy_engine_data(self.actions)
            other.history = _copy_engine_data(self.history)
        return other

    def fork(self):
        """A cheap engine fork: detached for every engine transition and every container edit.

        Every mutable container of the state is copied; the entries of the
        three append-only ledgers (``_append_only_ledgers``: observations,
        injury events, navigation readings) and of the committed ``actions``
        and ``history`` are shared, because the engine only ever appends a
        freshly built entry and never edits one. Each ledger is its own list
        in each engine, so appends, truncation and replacement in either stay
        its own, and a step, rollback or field edit of either never shows in
        the other. Editing a shared ledger entry in place is the one edit a
        fork does not detach; use ``clone()`` for a fully detached editable
        copy. Scene data (labels, prepared tables, the occupancy memo) is per
        scene and shared by both, as for any engine of that scene.
        """
        return self._transition_clone()

    def _transition_clone(self):
        """Transactional state copy with append-only committed ancestry.

        Engine transitions never edit an earlier action or receipt. Sharing
        those entries while copying the two append targets avoids quadratic
        copying as a rehearsal grows. Public clone/view/snapshot still detach
        ancestry; callers should use those APIs when retaining editable copies.
        Invoke the subclass clone hook on an empty-ancestry shell so observers
        and reward ledgers preserve their transactional behavior too.
        """
        if self.__dict__.get('_resident') is not None:
            return self.clone()
        if (type(self).clone is SurgicalEngine.clone and type(self.state) is dict
                and not reference_paths.use_reference('shared-observations')):
            # The stock clone, with the append-only ledger entries shared
            # (each ledger is still a new list, so the candidate's appends
            # stay its own). See _append_only_ledgers for the invariant.
            other = copy.copy(self)
            other.state = _copy_engine_data(self.state, _ledger_entry_seed(self.state))
            other.actions, other.history = self.actions[:], self.history[:]
            return other
        shell = copy.copy(self)
        shell.actions, shell.history = [], []
        other = shell.clone()
        other.actions, other.history = self.actions[:], self.history[:]
        return other

    def occupancy(self):
        # An unchanged-world scope (surgical_world_state.unchanged_world, revision 2
        # only) pins the first owner built inside it to this exact state object;
        # no writer runs inside such a scope, so the owner stays the keyed one.
        pin = self.__dict__.get('_occupancy_pin')
        if pin is not None and pin.state is self.state:
            if pin.owner is None:
                pin.owner = self._keyed_occupancy()
            elif _occupancy_pin_verify[0] and self._keyed_occupancy() is not pin.owner:
                raise RuntimeError('OCCUPANCY_PIN_STALE')
            return pin.owner
        return self._keyed_occupancy()

    def _keyed_occupancy(self):
        changes = {'holds': self.state['holds'], **({'detachedFragments': self.state['detachedFragments']} if 'detachedFragments' in self.state else {}), **({'deformation': self.state['deformation']} if 'deformation' in self.state else {})}
        if 'brainShiftV1' in self.state:
            changes['brainShiftV1'] = self.state['brainShiftV1']
        if self._operative:
            from . import surgical_operative_exposure as exposure
            changes['operativeExposureGeometry'] = exposure.geometry_key(self)
        removed_ids = self.state['removed']
        proved = self._removed_ids_proof
        self._removed_ids_proof = None
        removed_snapshot = None
        removed_dispatch = False
        # Built-in integer sequences have the same exact ordered identity in
        # tuples and canonical JSON. Avoid freezing/encoding thousands of IDs
        # at every occupancy lookup; snapshot the contents to detect in-place
        # edits. Other representations retain the complete legacy JSON key.
        if isinstance(removed_ids, list) and (
                (_try_removed_native(removed_ids) is True or
                 ((removed_dispatch := _removed_snapshot_dispatch(removed_ids)) and
                  (removed_snapshot := _reuse_removed_snapshot(removed_ids, proved)) is not None) or
                 all(map(_strict_int_is, map(type, removed_ids), _strict_int_repeat(int))))
                if type(removed_ids) is list else all(type(cell) is int for cell in removed_ids)):
            if removed_dispatch:
                # Capture immediately after the genuine predicate, before a
                # custom changes/digest fallback could alter the public list.
                # The key below still constructs its tuple at the legacy point.
                self._removed_ids_proof = (removed_snapshot if removed_snapshot is not None
                                          else _removed_proof_tuple(removed_ids))
            displacement = _displacement_snapshot(changes['deformation']) if 'deformation' in changes else None
            if displacement is None:
                change_key = _owned_digest(changes)
            else:
                change_key = (_owned_digest({name: value for name, value in changes.items()
                                             if name != 'deformation'}), displacement)
            key = (tuple(removed_ids), change_key)
        else:
            key = _owned_digest({'removed': removed_ids, **changes})
        previous = self._occupancy_cache
        if previous is not None and previous[0] == key:
            return previous[1]
        if self.__dict__.get('_brain_shift') is not None and self.state.get('brainShiftV1', {}).get('level'):
            # The settled scenario shift is the base raster; holds, local
            # displacement and exposure bodies compose on top of it.
            from .surgical_brain_shift import occupancy as shifted_occupancy
            soft_pairs = rounded = None
            if (type(key) is tuple and type(key[1]) is tuple
                    and not reference_paths.use_reference('occupancy-rounded-key')):
                # The displacement reaches the shifted owner only through its rounded raster pairs. An idle tick
                # after a cut relaxes the lattice by fractions of a cell: the field differs, the rounded pairs
                # and every other input do not, so the owner built for them is the owner. The memo holds only
                # while the owner it names is the keyed one, so every reset of the keyed cache also drops it.
                from .surgical_brain_shift import shifted_raster
                try:
                    soft_pairs = shifted_raster(self, include_rods=False, local_only=True)
                except ValueError:  # The owner raises it, in its own order with its other checks.
                    soft_pairs = None
                rounded = None if soft_pairs is None else (key[0], key[1][0], soft_pairs)
                memo = self.__dict__.get('_occupancy_rounded')
                if (rounded is not None and memo is not None and previous is not None and memo[1] is previous[1]
                        and memo[0] == rounded):
                    self._occupancy_cache = (key, memo[1])
                    return memo[1]
            owner = shifted_occupancy(self, soft_pairs=soft_pairs)
            self._occupancy_cache = (key, owner)
            if rounded is not None:
                self._occupancy_rounded = (rounded, owner)
            return owner
        from .surgical_occupancy import MaterialOccupancy, add_operative_destinations, reuse_operative_destinations
        removed = set(self.state['removed'])
        cleared = set(removed)
        if vessel_rods.enabled(self):
            cleared.update(vessel_rods.definitions(self).index)
        moves = []
        held_ids = set()
        for hold in [*self.state['holds'].values(), *self.state.get('detachedFragments', [])]:
            if 'target' in hold: continue
            retained = np.array([i for i in hold['cells'] if i not in removed], dtype=np.int64)
            if not len(retained): continue
            if held_ids.intersection(retained): raise ValueError('MATERIAL_ALREADY_HELD')
            held_ids.update(retained)
            indices = np.column_stack(np.unravel_index(retained, self.scene.shape)) + hold['offset']
            if np.any(indices < 0) or np.any(indices >= self.scene.shape): raise ValueError('DISPLACEMENT_OUTSIDE_GRID')
            destination = np.ravel_multi_index(indices.T, self.scene.shape)
            cleared.update(retained.tolist() if all(type(cell) is int for cell in cleared) else retained)
            moves.append((retained, destination))
        destinations = {}
        base = self.scene.labels.ravel()
        use_overlay = (self._operative and type(self) is SurgicalEngine and 'worldClockV2' in self.state
                       and not reference_paths.use_reference('unshifted-operative-overlay'))
        if self._operative:
            # Validate destinations in the current field. A reflected membrane
            # vacates its source cells, while its folded surface still obstructs
            # an instrument or a specimen at its new location.
            if use_overlay:
                from .surgical_brain_shift import _operative_pairs
                operative_pairs, moved_sources = _operative_pairs(self, exposure, removed)
                cleared.update(moved_sources)
            else:
                operative_pairs = exposure.moved(self)
                cleared.update(original for original, _ in operative_pairs)
            from .surgical_physics_v2 import raster
            soft_pairs = raster(self, include_rods=False) if 'deformation' in self.state else []
            cleared.update(original for original, _ in soft_pairs)
        for retained, destination in moves:
            for original, target in zip(retained, destination):
                if target in destinations or (base[target] and target not in cleared):
                    raise ValueError('DISPLACEMENT_COLLISION')
                destinations[int(target)] = int(original) + 1
        memberships = {}
        if 'deformation' in self.state:
            from .surgical_physics_v2 import raster
            pairs = soft_pairs if self._operative else raster(self, include_rods=False)
            cleared.update(a for a, b in pairs)
            for original, target in pairs:
                if self._operative and target in destinations:
                    raise ValueError('DISPLACEMENT_COLLISION')
                if base[target] and target not in cleared:
                    material = self.by_label[int(base[target])]['material']
                    if material not in ('soft_tissue', 'tumor'): raise ValueError('DISPLACEMENT_COLLISION')
                    memberships.setdefault(target, []).append(target)
                memberships.setdefault(target, []).append(original)
            for target, originals in memberships.items():
                memberships[target] = sorted(set(originals))
                precedence = {r['id']: rank for rank, r in enumerate(self.scene.regions)}
                destinations[target] = max(originals, key=lambda c: (precedence[int(base[c])], c)) + 1
        if self._operative:
            if not (use_overlay and reuse_operative_destinations(
                    self, base, cleared, operative_pairs, destinations, memberships)):
                add_operative_destinations(base, cleared, operative_pairs, self._operative_body_for_cell,
                                           destinations, memberships)
        owner = MaterialOccupancy(self.scene.labels, cleared, destinations, memberships)
        self._occupancy_cache = (key, owner)
        return owner

    def cells(self, a, b, radius):
        return self._cell_cover_cache.query(self.grid, a, b, radius, kernel=capsule_voxel_indices,
            check=getattr(self, '_transition_check', None))

    def cells_many(self, queries):
        from .surgical_drilling_v2 import _stock_contact_queries
        if not _stock_contact_queries(self):
            return tuple(self.cells(*query) for query in queries)
        return self._cell_cover_cache.query_many(self.grid, queries, kernel=capsule_voxel_indices,
            check=getattr(self, '_transition_check', None))

    def touched(self, a, b, radius):
        cells = self.cells(a, b, radius)
        contacts = self.occupancy().material_ids(cells)
        if 'vesselLumenV1' in self.state:
            from .surgical_vessel_lumen import refine_contacts
            contacts = refine_contacts(self, a, b, radius, contacts)
        if self.scene.properties.get('gliomaMaterialsV1', {}).get('vesselMotionModel'):
            from .surgical_glioma_materials import continuous_vessel_contacts
            contacts = continuous_vessel_contacts(self, a, b, radius, contacts)
        if removal_field.material_boundary(self) is not None:
            # Removal field revision 2 with the pia-clipped material boundary: every
            # capsule reads the one material field (no pial trust band or exterior heuristic).
            from .surgical_material_boundary import refine_contacts as refine_material_contacts
            return refine_material_contacts(self, a, b, radius, contacts)
        if removal_field.enabled(self):
            # removalFieldV1: a partly taken cell touches a capsule only through its remaining sub-cubes.
            contacts = removal_field.refine_contacts(self, a, b, radius, contacts)
        if 'sourcePialBoundaryV1' in self.state:
            from .surgical_pial_boundary import refine_contacts as refine_pial_contacts
            contacts = refine_pial_contacts(self, a, b, radius, contacts, cells)
        return contacts

    def touched_many(self, queries):
        from .surgical_drilling_v2 import _stock_contact_queries, _stock_contact_owner
        lumen = 'vesselLumenV1' in self.state
        if ('sourcePialBoundaryV1' in self.state or removal_field.enabled(self) or
                self.scene.properties.get('gliomaMaterialsV1', {}).get('vesselMotionModel') or
                not _stock_contact_queries(self) or self._occupancy_cache is None or
                not _stock_contact_owner(self._occupancy_cache[1], _DRILL_CONTACT_QUERY_ORIGINALS[3][2])):
            return tuple(self.touched(*query) for query in queries)
        if lumen:
            queries = tuple(queries)
        covers = self._cell_cover_cache.query_many(self.grid, queries, kernel=capsule_voxel_indices,
            check=getattr(self, '_transition_check', None))
        if not covers:
            return ()
        # Material lookups do not change the occupancy key, so every cover of
        # this query reads the same owner. Resolve it once instead of rebuilding
        # the removed-cell and displacement key for each capsule.
        owner = self.occupancy()
        if lumen:
            from .surgical_vessel_lumen import refine_contacts
            from . import surgical_world_state as world_state
            if world_state.active(self):
                # Revision 2: the batch is one query of one state, so each
                # section's wall geometry is derived once for all its capsules.
                from .surgical_vessel_lumen import unchanged_state
                with unchanged_state(self):
                    return tuple(refine_contacts(self, *query, owner.material_ids(cells))
                                 for query, cells in zip(queries, covers, strict=True))
            return tuple(refine_contacts(self, *query, owner.material_ids(cells))
                         for query, cells in zip(queries, covers, strict=True))
        return tuple(owner.material_ids(cells) for cells in covers)

    def parameters(self, slot):
        tool = self.tools[slot['instrument']]
        extra = {'rpm': 40000., 'forceN': 1., 'duty': 1.} if self.scene.properties.get('tissuePhysicsV2') else {}
        parameters = {**extra, 'radiusMm': tool['radiusMm'], 'depthMm': 2., 'flowMm3PerSecond': 20., 'power': 1., 'jawOpeningMm': 2., **slot['parameters'], **({'contactGeometryRevision':2} if self.state.get('toolMechanicsRevision')==2 else {}),
            **({'retractorFaceContactRevision':1} if slot['instrument']=='brain_retractor' and 'retractorSurfaceContactV1' in self.scene.properties else {})}

        if self._operative and slot['instrument'] == 'navigation_pointer':
            from .surgical_tools import navigation_pointer_parameters
            return navigation_pointer_parameters(parameters, self._operative_tool_revision)
        if self._operative:
            from .surgical_tools import operative_tool_parameters
            if self._operative_tool_revision == 1:
                return operative_tool_parameters(slot['instrument'], parameters)
            result = operative_tool_parameters(slot['instrument'], parameters, self._operative_tool_revision)
            if (slot['instrument'] == 'cusa' and removal_field.revision(self) == removal_field.REVISION_2
                    and self._operative_tool_revision in (2, 3)):
                # cusaTipRevision 2 selects the flat tube profile; the stock 'cusa' profile is unchanged.
                from .surgical_cusa_flat_tip import profile_index
                result['operativeToolProfileV1'] = profile_index()
            return result
        return parameters

    def _shaft_held_cells(self,key):
        from .surgical_retractor_runtime import is_surface_slot
        from .surgical_passive_contact import tube_contact_cells
        if is_surface_slot(self,key) or self.state['slots'][key]['instrument'] in ('bone_flap_holder', 'membrane_forceps'):
            return set()
        # tubeContactRevision: a resting tube's compliant contact is not a post-deformation collision.
        return set(self.state['holds'].get(key,{}).get('cells',())) | tube_contact_cells(self, key)

    def preview(self, action, *, check=None, include_view=True, include_history=True, _history_projection=None):
        if check is not None: check()
        if (type(self) is SurgicalEngine and all(
                name not in self.__dict__ and getattr(SurgicalEngine, name) is method
                for name, method in _PREVIEW_NATIVE_METHODS)):
            # Preparation already owns one detached candidate. Publishing it to
            # another disposable engine would copy its state a second time.
            candidate, result = self._prepare_step(action, check=check)
            if candidate is not None:
                result = {**result, 'metrics': candidate.metrics()}
            elif include_view:
                # Validation/execution can mutate a rejected candidate. Render
                # a clean detached source, as the public step path always did.
                candidate = self._transition_clone()
        else:
            # Observers and extensions retain their clone and public step hooks.
            candidate = self._transition_clone()
            result = candidate.step(action) if check is None else candidate.step(action, check=check)
            result.pop('passiveContact', None)
        view = None
        if include_view:
            view = candidate.view(_state_id=result['stateId'], include_history=include_history and _history_projection is None)
            if include_history and _history_projection is not None:
                view['history'] = _history_projection(candidate.history, len(candidate.history))
        if check is not None: check()
        return {**result, 'preview': True, **({'view': view} if include_view else {})}

    def reset(self, scene=None):
        if scene is not None and scene.identity != self.scene.identity:
            if self.guard_config is not None:
                raise ValueError('Construct a new engine with protection bound to the new scene')
            initial = type(self)(scene).__dict__
        else:
            initial = self.fresh().__dict__
        self.__dict__.clear()
        self.__dict__.update(initial)
        return self.observe()

    @staticmethod
    def _stores_surface_green(state):
        patch = state.get('tissueMechanicsV3') if isinstance(state, Mapping) else None
        material = patch.get('material') if isinstance(patch, Mapping) else None
        return isinstance(material, Mapping) and 'surfaceGreen' in material

    @staticmethod
    def _configures_tissue_v4(action):
        if not isinstance(action, Mapping) or action.get('operation') != 'configure':
            return False
        declaration = action.get('tissueMechanics')
        return isinstance(declaration, Mapping) and declaration.get('revision') == 4

    @staticmethod
    def _integer_jaw_request(action):
        parameters = action.get('parameters') if isinstance(action, Mapping) else None
        return isinstance(parameters, Mapping) and type(parameters.get('jawOpeningMm')) is int

    def _select_recorded_jaw_type(self, record, check):
        """Two historical guarded executors encoded an articulated endpoint as 0 or 0.0.

        A checkpoint can hint at its number type. With actions alone, try the
        resident representation privately before exposing any replay boundaries.
        Full replay still has to verify the state ID and the entire checkpoint.
        """
        if (not self._protected_ids or self._operative or self._cranial_access is not None
                or record.get('hardConstraintPolicy') != 'atomic-protection-v1'
                or record.get('legacyGuardPartialActions')):
            return
        request = next((a for a in reversed(record['actions']) if self._integer_jaw_request(a)), None)
        if request is None:
            return
        state = (record.get('checkpoint') or {}).get('state')
        if (isinstance(state, Mapping) and isinstance(state.get('slots'), Mapping)
                and isinstance(request.get('slot'), str)):
            slot = state['slots'].get(request['slot'])
            params = slot.get('parameters') if isinstance(slot, Mapping) else None
            jaw = params.get('jawOpeningMm') if isinstance(params, Mapping) else None
            if type(jaw) in (int, float) and jaw == request['parameters']['jawOpeningMm']:
                self._recorded_jaw_type = type(jaw)
                return
        trial = self.fresh()
        trial._recorded_jaw_type = float
        trial._restoring_legacy_guard_partial = False
        with replaying():
            for action in record['actions']:
                if trial._step_recorded(action, check=check)['status'] == 'rejected':
                    return
        self._recorded_jaw_type = float if trial.state_id == record['stateId'] else int

    def _step_recorded(self, action, *, stored_surface_green=False, check=None):
        """Replay the short-lived stored-calibration format without altering the recorded action."""
        if stored_surface_green and self._configures_tissue_v4(action):
            self._replaying_stored_surface_green = True
            try:
                return self.step(action) if check is None else self.step(action, check=check)
            finally:
                self.__dict__.pop('_replaying_stored_surface_green', None)
        return self.step(action) if check is None else self.step(action, check=check)

    def _recorded_surface_green(self, record, *, check=None):
        """Select between two historical encodings of the same revision-4 configure action.

        A full checkpoint provides a format hint only: replay recomputes the calibration and
        verifies the whole checkpoint. With just actions and an endpoint digest, a silent
        trial of the original encoding disambiguates before any observer or cache sees a state.
        """
        envelope = record.get('checkpoint')
        if envelope is not None and not isinstance(envelope, Mapping):
            raise ValueError('Checkpoint differs from verified replay')
        checkpoint = envelope.get('state') if envelope is not None else None
        if checkpoint is not None:
            return self._stores_surface_green(checkpoint)
        if not any(self._configures_tissue_v4(action) for action in record['actions']):
            return False
        trial = self.fresh()
        legacy = set(record.get('legacyGuardPartialActions', ()))
        historical = 'hardConstraintPolicy' not in record
        with replaying():
            for index, action in enumerate(record['actions']):
                trial._restoring_legacy_guard_partial = historical or index in legacy
                if check is not None:
                    check()
                outcome = trial.step(action) if check is None else trial.step(action, check=check)
                if outcome['status'] == 'rejected':
                    # The authoritative replay will still check the alternate format's admission and endpoint.
                    return True
            return trial.state_id != record['stateId']

    def replay(self, actions):
        result = self.fresh()
        result._restoring_legacy_guard_partial = False
        stored = self._stores_surface_green(self.state)
        with replaying():
            for index, action in enumerate(actions):
                stored = stored and index < len(self.actions) and action == self.actions[index]
                if result._step_recorded(action, stored_surface_green=stored)['status'] == 'rejected':
                    raise ValueError('Replay contains an inadmissible action')
        result.__dict__.pop('_restoring_legacy_guard_partial', None)
        return result

    def _validate(self, action):
        if not isinstance(action, dict) or not (ACTION_FIELD_SET.issuperset(action) or
                                                 _REVISION_3_ACTION_FIELDS.issuperset(action)):
            raise ValueError('Unsupported action fields')
        if 'tissueMechanics' in action and action.get('operation') != 'configure':
            raise ValueError('TISSUE_MECHANICS_REQUIRES_CONFIGURE')
        if 'cusaPassiveContactRevision' in action and action.get('operation') != 'configure':
            raise ValueError('CUSA_PASSIVE_CONTACT_REQUIRES_CONFIGURE')
        if ('embeddedVessels' in action or 'membranes' in action) and action.get('operation') != 'configure':
            raise ValueError('STRUCTURE_MECHANICS_REQUIRES_CONFIGURE')
        if 'steppingRevision' in action and (action.get('operation') != 'configure' or type(action['steppingRevision']) is not int
                                             or action['steppingRevision'] not in world_clock.REVISIONS):
            raise ValueError('INVALID_STEPPING_REVISION')
        if 'worldClockHz' in action and 'steppingRevision' not in action:
            raise ValueError('INVALID_STEPPING_REVISION')
        if 'fluidLawRevision' in action and (action.get('operation') != 'configure' or type(action['fluidLawRevision']) is not int
                                             or action['fluidLawRevision'] not in (2, 3, 4, 5)):
            raise ValueError('INVALID_FLUID_LAW_REVISION')
        if 'fluidBoundaryRevision' in action and (action.get('operation') != 'configure'
                or action.get('fluidLawRevision') != 5 or type(action['fluidBoundaryRevision']) is not int
                or action['fluidBoundaryRevision'] != 2):
            raise ValueError('INVALID_FLUID_BOUNDARY_REVISION')
        if 'vesselWallLossRevision' in action and action.get('operation') != 'configure':
            raise ValueError('VESSEL_WALL_LOSS_REQUIRES_CONFIGURE')
        if 'vesselWallLossRevision' in action:
            from .surgical_vessel_lumen import WALL_LOSS_REVISIONS
            wall_loss = action['vesselWallLossRevision']
            if type(wall_loss) is not int or wall_loss not in WALL_LOSS_REVISIONS:
                raise ValueError('INVALID_VESSEL_WALL_LOSS_REVISION')
        if 'removalField' in action and action.get('operation') != 'configure':
            raise ValueError('REMOVAL_FIELD_REQUIRES_CONFIGURE')
        if 'exposureGateRevision' in action and (action.get('operation') != 'configure' or not self._operative
                                                 or action['exposureGateRevision'] != 1
                                                 or type(action['exposureGateRevision']) is not int):
            raise ValueError('INVALID_EXPOSURE_GATE_REVISION')
        if 'startEdits' in action and action.get('operation') != 'configure':
            raise ValueError('START_EDITS_REQUIRE_CONFIGURE')
        if 'startEditsV1' in self.state:   # the opening is the native world's: this state still holds the closed head
            from .surgical_start_edits import SANDBOX_ONLY
            raise ValueError(SANDBOX_ONLY)
        if action.get('slot') not in self.state['slots']: raise ValueError('Choose left or right instrument slot')
        if 'sheetAreaMm2' in action and 'fieldDressingRevision' not in action:
            raise ValueError('SHEET_AREA_REQUIRES_FIELD_COVER_REVISION')
        if 'vesselLumenBreachRevision' in action:
            from .surgical_vessel_lumen import validate_breach_action
            validate_breach_action(self, action)
        if 'fieldDressingRevision' in action or 'fieldObservationIndex' in action:
            from .surgical_field_dressing import validate
            validate(self, action)
        if action.get('operation') == 'assessResection':
            from .surgical_resection_assessment import validate
            validate(self, action)
            if len(self.actions) >= MAX_STEPS: raise ValueError('Action limit reached; save and start a new episode')
            return 0., []
        if action.get('operation') == 'assessClosure' or 'closureReadiness' in action:
            from .surgical_closure_readiness import validate as validate_closure
            validate_closure(self, action)
            if len(self.actions) >= MAX_STEPS: raise ValueError('Action limit reached; save and start a new episode')
            return 0., []
        if 'assessment' in action:
            raise ValueError('RESECTION_ASSESSMENT_REQUIRES_ASSESSMENT_ACTION')
        if 'bedSiteRasMm' in action:
            from .surgical_resection_assessment import validate_field_inspection
            validate_field_inspection(self, action)
        elif 'surveyDuralOpening' in action or 'fieldOpticsRevision' in action or 'fieldRadiusMm' in action:
            raise ValueError('FIELD_SURVEY_REQUIRES_LOCAL_INSPECTION')
        if action.get('operation') in ('advance', 'quantum', 'quanta'):
            # Stepping revision 3 only: an idle span of whole world ticks, or one tick of controls for both slots.
            if len(self.actions) >= MAX_STEPS: raise ValueError('Action limit reached; save and start a new episode')
            return world_clock.validate_action(self, action, self._validate)
        if 'controls' in action:
            raise ValueError('Unsupported action fields')
        if action.get('operation') not in {'place', 'move', 'activate', 'deactivate', 'apply', 'hold', 'grasp', 'release', 'exchange', 'withdraw', 'extract', 'inspect', 'configure', 'position', 'bladeManeuver'}:
            raise ValueError('Unsupported instrument operation')
        if 'maneuverPhase' in action and action.get('operation') != 'bladeManeuver':
            raise ValueError('PLANAR_MANEUVER_PHASE_REQUIRES_MANEUVER_ACTION')
        duration = float(action.get('duration', 1.))
        if not math.isfinite(duration) or not 0 < duration <= 30: raise ValueError('Duration must be in (0, 30] seconds')
        if len(self.actions) >= MAX_STEPS: raise ValueError('Action limit reached; save and start a new episode')
        points = action.get('path', [action['pose']] if 'pose' in action else [])
        if 'mechanicsRevision' in action and (action['operation'] != 'configure' or type(action['mechanicsRevision']) is not int or action['mechanicsRevision'] not in (1,2)): raise ValueError('INVALID_INSTRUMENT_MECHANICS_REVISION')
        if 'clockRevision' in action and (action['operation'] != 'configure' or type(action['clockRevision']) is not int or action['clockRevision'] != surgical_clock.REVISION):
            raise ValueError('INVALID_PHYSICAL_CLOCK_REVISION')
        if 'position' in action and action['operation'] != 'position': raise ValueError('POSITION_PAYLOAD_REQUIRES_POSITION_OPERATION')
        if action['operation'] in ('configure', 'position'):
            if points or action.get('parameters') or action.get('instrument'): raise ValueError('SETUP_CANNOT_MOVE_INSTRUMENT')
            if action['operation'] == 'position':
                from .surgical_position import validate_position
                validate_position(action.get('position', {}))
        if not isinstance(points, list) or len(points) > 512: raise ValueError('Path requires at most 512 poses')
        for p in points:
            if set(p) != {'position', 'quaternion'}: raise ValueError('Each pose needs position and quaternion')
            finite(p['position'], 3); rotation(p['quaternion'])
        parameters = action.get('parameters', {})
        limits = {'radiusMm': (.1, 12.), 'depthMm': (.1, 20.), 'flowMm3PerSecond': (0., 1000.),
                  'power': (0., 10.), 'jawOpeningMm': (0., 12.),
                  'amplitudeMa': (0., 20.), 'frequencyHz': (0., 500.), 'pulseWidthUs': (0., 1000.)}
        if self.scene.properties.get('tissuePhysicsV2'):
            limits.update(rpm=(0., 80000.), forceN=(0., 20.), duty=(0., 1.))
        if any(name in self.scene.properties for name in _REFERENCE_INSTRUMENT_PROPERTIES):
            limits.update(amplitude=(0., 1.), aspiration=(0., 1.), duty=(0., 1.),
                          irrigation=(0., cusa_v4.IRRIGATION_LIMIT_ML_PER_MINUTE))
        if suction_traction.SHIFT_REVISION_PARAMETER in parameters:
            suction_traction.validate_shift_control(self, action)
            limits[suction_traction.SHIFT_REVISION_PARAMETER] = (1, 1)
        if suction_traction.ACQUISITION_REVISION_PARAMETER in parameters:
            suction_traction.validate_acquisition_control(self, action)
            limits[suction_traction.ACQUISITION_REVISION_PARAMETER] = (1, 1)
        if set(parameters) - set(limits): raise ValueError('Unsupported instrument parameters')
        for name, value in parameters.items():
            if type(value) not in (int, float) or not math.isfinite(value) or not limits[name][0] <= value <= limits[name][1]:
                raise ValueError('Invalid parameter: ' + name)
        if self._operative and 'radiusMm' in parameters:
            name = action.get('instrument') if action['operation'] == 'exchange' else self.state['slots'][action['slot']]['instrument']
            if name in self.tools and parameters['radiusMm'] != self.tools[name]['radiusMm']:
                raise ValueError('OPERATIVE_INSTRUMENT_FIXED_RADIUS')
        if self.scene.properties.get('tissuePhysicsV2'):
            slot = self.state['slots'][action['slot']]
            instrument = action.get('instrument', slot['instrument']) if action['operation'] == 'exchange' else slot['instrument']
            if instrument == 'cranial_drill':
                existing = {} if action['operation'] == 'exchange' else slot['parameters']
                radius = parameters.get('radiusMm', existing.get('radiusMm', self.tools[instrument]['radiusMm']))
                if radius > self.scene.properties['tissuePhysicsV2']['bone']['maxRadiusMm']:
                    raise ValueError('DRILL_RADIUS_EXCEEDS_PROFILE: geometry and cutting radius must agree')
        return duration, points

    def step(self, action, *, check=None):
        # A caller that is the sole writer of this engine since it computed the state's identity may hand
        # it over (surgical_bridge does so between consecutive live steps of one session); it is consumed
        # here so it never reaches a candidate, a clone or a later step.
        known = self.__dict__.pop('_step_base_state_id', None)
        if known is None:
            known = self._kept_state_id()
        # The compiled backend's files are checked on disk at entry and exit of the action
        # (native_backend.action_scope; RESECTIONLAB_REFERENCE_PATHS=native-file-check keeps per-call checks).
        # The scene's metadata is proved once per action and again before each caller callback and at the
        # end (surgical_scene.metadata_scope; RESECTIONLAB_REFERENCE_PATHS=scene-check-scope proves per check).
        from .surgical_scene import metadata_scope
        with native_backend.action_scope(), metadata_scope(), (
                _ledger_digest_scope() if known is not None else contextlib.nullcontext()):
            check = _scene_bounded_check(check)
            candidate, result = (self._prepare_step(action, check=check) if known is None else
                                 self._prepare_step(action, check=check, _before_state_id=known))
        if _sole_writer.get():
            # Inside ``replaying`` this action's scope nested in the replay's: prove its end here (nothing
            # outside a scope).
            from .surgical_scene import metadata_checkpoint
            metadata_checkpoint()
        if candidate is None:
            return result
        passive_contact = candidate.__dict__.pop('_accepted_passive_contact', None)
        if candidate.__dict__.get('_resident') is not None:
            for name in ('state', 'actions', 'history'):
                self.__dict__.pop(name, None)
        if '_wall_transition' in candidate.__dict__:
            from .surgical_material_boundary import accept_wall_transition
            accept_wall_transition(self, candidate)
        self.__dict__.update(candidate.__dict__)
        writer = self.__dict__.get('_verified_writer')
        if writer is not None:
            # Opt-in live capture for checkpoint publication (surgical_verified_cache); no state is written.
            writer.after_step(self, None)
        if _sole_writer.get() and self.__dict__.get('_resident') is None:
            self.__dict__['_committed_identity'] = (self.state, result['stateId'])
        else:
            self.__dict__.pop('_committed_identity', None)
        # Keep committed-step metrics after publication, including subclass hooks.
        return {**result, **({'metrics': self.metrics()} if _step_metrics.get() else {}),
                **({'passiveContact': passive_contact} if passive_contact is not None else {})}

    def step_detached(self, action, *, check=None, before_state_id=None):
        """``fork().step(action)`` without the fork's state copy: the committed successor, this engine untouched.

        The bridge's live step forked the cached engine (a whole state copy) only so that the cached engine
        stays untouched if anything after the step fails, and ``step`` then copied the fork's state again
        for its transaction candidate. Here the transaction runs on a shallow shell of this engine, which
        shares this engine's state as the fork's copy would have held it: up to the candidate's copy,
        ``_prepare_step`` only reads the state (the candidate is the one copy). The successor is the shell
        updated with the candidate, exactly as ``step`` updates the fork. ``before_state_id`` is this exact
        state's identity (the bridge's sole-writer id), as ``_step_base_state_id`` hands it to ``step``.

        Returns ``(successor, outcome)``; ``successor`` is None for a refusal (the outcome is then ``step``'s,
        with this state's metrics). An accepted outcome carries no ``'metrics'``: they are the successor's
        ``metrics()``, which ``step`` computes at once and the caller may compute when it needs them
        (``committed_outcome``). Returns NotImplemented where only ``step`` applies (a subclass step, a
        resident native engine, a verified-cache writer). ``RESECTIONLAB_REFERENCE_PATHS=live-transaction``
        keeps the bridge on fork and step.
        """
        if (type(self).step is not SurgicalEngine.step or type(self)._prepare_step is not SurgicalEngine._prepare_step
                or self.__dict__.get('_resident') is not None or '_verified_writer' in self.__dict__
                or '_step_base_state_id' in self.__dict__):
            return NotImplemented
        from .surgical_scene import metadata_scope
        shell = copy.copy(self)
        with native_backend.action_scope(), metadata_scope(), (
                _ledger_digest_scope() if before_state_id is not None else contextlib.nullcontext()):
            check = _scene_bounded_check(check)
            candidate, result = (shell._prepare_step(action, check=check) if before_state_id is None else
                                 shell._prepare_step(action, check=check, _before_state_id=before_state_id))
        if candidate is None:
            return None, result
        passive_contact = candidate.__dict__.pop('_accepted_passive_contact', None)
        if candidate.__dict__.get('_resident') is not None:
            for name in ('state', 'actions', 'history'):
                shell.__dict__.pop(name, None)
        shell.__dict__.update(candidate.__dict__)
        return shell, {**result, **({'passiveContact': passive_contact} if passive_contact is not None else {})}

    @staticmethod
    def committed_outcome(engine, outcome):
        """The outcome ``step`` returns for a ``step_detached`` successor: ``'metrics'`` in ``step``'s key order."""
        if outcome.get('status') == 'rejected' or 'metrics' in outcome:
            return outcome
        passive = {'passiveContact': outcome['passiveContact']} if 'passiveContact' in outcome else {}
        return {**{key: value for key, value in outcome.items() if key != 'passiveContact'},
                'metrics': engine.metrics(), **passive}

    def _prepare_step(self, action, *, check=None, _before_state_id=None, _uncommitted=False, _control_evidence=None):
        """Evaluate one transaction without publishing its detached candidate.

        A rejected candidate is discarded. Only public step publishes a valid
        candidate; preview consumes it without changing the authoritative owner.
        ``_before_state_id`` is this exact state's identity, supplied only by ``step`` (see there).
        ``_uncommitted`` (``tick_uncommitted`` only): the same admission, execution and finalization, but the
        candidate gets no state id, action or history entry; returns ``(candidate, result, action)`` with the
        action as it would be recorded.
        """
        if check is not None: check()
        if ('vesselLumenV1' in self.scene.properties and
                '_restoring_legacy_guard_partial' not in self.__dict__):
            from .surgical_vessel_lumen import revise_new_action
            action = revise_new_action(self, action)
            action = self._revised_quantum(action)
        if self._operative:
            self.scene.require_cache_source()
        from .surgical_procedure_policy import procedure_action_rejection
        refusal = procedure_action_rejection(self, action, check=check or (lambda: None))
        if refusal is not None:
            return (None, refusal, action) if _uncommitted else (None, refusal)
        if not _uncommitted:
            from .surgical_native_engine import prepare
            prepared = prepare(self, action, check)
            if prepared is not NotImplemented:
                return prepared
        before = None if _uncommitted else self.state_id if _before_state_id is None else _before_state_id
        after = before
        before_time = self.state['elapsedSeconds']
        before_removed = set(self.state['removed'])
        candidate = self._transition_clone()
        if '_wall_journal' in self.__dict__:
            from .surgical_material_boundary import begin_wall_transition
            begin_wall_transition(self, candidate)
        candidate.__dict__.pop('_accepted_passive_contact', None)
        if _control_evidence is not None:
            candidate._episode_control_evidence = _control_evidence
        vascular_source = (candidate.scene if 'vascularGraphV1' in candidate.state or
                           'vascularGraphV1' in candidate.scene.properties else None)
        try:
            candidate._transition_check=(lambda:_checked_operation(check)) if check is not None else None
            if candidate._cranial_stages is not None:
                from .surgical_cranial_stages import prepare_transition
                prepare_transition(candidate)
            if candidate._cranial_access is not None:
                candidate.scene.require_cache_source()
                from .surgical_milling import validate_source_scope
                candidate._cranial_access = validate_source_scope(candidate)
            from .surgical_task_domain import action_rejection, reviewed_domain
            domain = reviewed_domain(candidate.scene)
            if domain is not None:
                refusal = action_rejection(candidate, action, domain=domain,
                    check=candidate._transition_check or (lambda: None))
                if refusal is not None:
                    return (None, refusal, action) if _uncommitted else (None, refusal)
            duration, points = candidate._validate(action)
            if 'vesselLumenBreachRevision' in action:
                candidate._lumen_breach_hand = action['slot']
            if (candidate._axial_tool_sweep or candidate._vessel_tool_clock) and action['operation'] in ('move', 'withdraw'):
                candidate._fixed_dissector_extent = not {'radiusMm', 'depthMm'}.intersection(action.get('parameters', {}))
            if vascular_source is not None and _stock_graph_transition(candidate):
                from .surgical_vascular_graph import _checked_transition_source
                with _checked_transition_source(candidate, check):
                    result = candidate._execute(copy.deepcopy(action), duration, points, check=check)
            else:
                result = candidate._execute(copy.deepcopy(action), duration, points, check=check)
            if 'closureReadinessV1' in candidate.state and result['status'] != 'rejected':
                # Opt-in only: absent a readiness record no closure action is checked.
                from .surgical_closure_readiness import check_transition
                check_transition(self, candidate, action)
        except _OperationCheckFailed as interrupted:
            raise interrupted.cause from None
        except (ValueError, KeyError, TypeError, OverflowError) as error:
            if check is not None: check()
            refused = {'status': 'rejected', 'reason': str(error), 'reasonCode': str(error).split(':')[0] if str(error).split(':')[0].isupper() else 'INVALID_ACTION', 'completedFraction': 0., 'elapsedSeconds': 0., 'stateId': before, 'events': [], 'deltas': {}}
            if _uncommitted:
                return None, refused, action
            return None, {**refused, 'metrics': self.metrics()}
        finally:
            candidate.__dict__.pop('_episode_control_evidence', None)
            candidate.__dict__.pop('_transition_check',None)
            candidate.__dict__.pop('_fixed_dissector_extent', None)
            candidate.__dict__.pop('_injury_seen', None)
            candidate.__dict__.pop('_lumen_breach_hand', None)
        if check is not None: check()
        result['reasonCode'] = result['reason'].split(':')[0] if result.get('reason') else None
        result.setdefault('elapsedSeconds', candidate.state['elapsedSeconds'] - before_time if result['status'] != 'rejected' else 0.)
        if result['status'] != 'rejected':
            # The physical trajectory only returns events from completed substeps.
            # Contact feedback belongs to this action receipt, outside saved history.
            if self._operative and action['operation'] in ('move', 'withdraw'):
                parts = {event['part'] for event in result['events'] if event['kind'] == '_passive_guard_contact'}
                proximity = (candidate.state.get('cusaPassiveContactRevision') == 1
                             and any(event['kind'] == 'inactive_cusa_effect_proximity' for event in result['events']))
                if parts or proximity:
                    result['events'] = [event for event in result['events'] if event['kind'] != '_passive_guard_contact']
                    if proximity:
                        result['events'] = [event for event in result['events'] if event['kind'] != 'inactive_cusa_effect_proximity']
                        result['events'].append({'kind': 'inactive_cusa_effect_proximity', 'slot': action['slot']})
                    if result['status'] == 'accepted':
                        candidate._accepted_passive_contact = {'slot': action['slot'], 'parts': sorted(parts),
                                                               **({'cusaEffectProximity': True} if proximity else {})}
            from .surgical_effects import finalize_action
            finalize_action(candidate)
            if cusa_v4.PROPERTY in candidate.state:
                cusa_v4.reconcile_removed(candidate)
            if check is not None: check()
            result['elapsedSeconds'] = candidate.state['elapsedSeconds'] - before_time
            if _uncommitted:
                return candidate, result, action
            # Finalization is the last state mutation. Reuse this exact digest
            # for result/history instead of serializing the large state three times.
            after = candidate.state_id
            result['deltas'] = {'removedCells': sorted(set(candidate.state['removed']) - before_removed),
                                'geometryRevision': after}
            candidate.actions.append(copy.deepcopy(action))
            candidate.history.append({'action': copy.deepcopy(action), 'stateBefore': before,
                                      'stateAfter': after, **_copy_engine_data(result)})
            if self._procedure_policy is not None:
                from .surgical_procedure_policy import procedure_transition_assessment, _refusal
                assessment = procedure_transition_assessment(candidate, source=self)
                if not assessment['admissible']:
                    first = assessment['violations'][0]
                    return None, _refusal(self, first['code'],
                        'The proposed transition violates the declared complete-sequence procedure constraints.',
                        violations=assessment['violations'])
            if check is not None: check()
            if vascular_source is not None:
                if candidate.scene is not vascular_source:
                    raise ValueError('Source scene changed; construct a newly versioned scene before cached replay')
                vascular_source.require_cache_source()
            return candidate, {**result, 'stateId': after}
        if _uncommitted:
            return None, result, action
        return None, {**result, 'stateId': after, 'metrics': self.metrics()}

    def _execute(self, action, duration, points, *, check=None):
        """Execute a validated action; under stepping revision 3 an ordinary action then ends on a world tick
        (``world_clock.align``, outermost execution only; not inside a quantum)."""
        from .surgical_passive_contact import applying
        if (not world_clock.revision_3(self) or action['operation'] in ('advance', 'quantum', 'quanta')
                or self.__dict__.get('_world_deferred') or self.__dict__.get('_aligning')):
            with applying(self, [action]):
                return self._execute_action(action, duration, points, check=check)
        self.__dict__['_aligning'] = True
        try:
            with applying(self, [action]):
                result = self._execute_action(action, duration, points, check=check)
        finally:
            self.__dict__.pop('_aligning', None)
        if result['status'] != 'rejected' and world_clock.revision_3(self):
            result['events'].extend(world_clock.align(self, action['slot']))
        return result

    def _execute_action(self, action, duration, points, *, check=None):
        if 'planarBladeManeuverV1' in self.scene.properties or action['operation'] == 'bladeManeuver':
            from .surgical_planar_maneuver import PROPERTY, execute
            if PROPERTY not in self.scene.properties:
                raise ValueError('PLANAR_MANEUVER_EXPLICIT_DECLARATION_REQUIRED')
            return execute(self, action, check=check)
        key, op = action['slot'], action['operation']
        if world_clock.FIELD in self.state:
            if op == 'advance':
                return world_clock.execute_advance(self, action, duration, check)
            world_clock.wake(self)
            if op == 'quantum':
                from .surgical_passive_contact import applying
                with applying(self, action['controls']):
                    return self._execute_quantum(action, check)
            if op == 'quanta':
                return self._execute_quanta(action, check)
        if 'fieldDressingRevision' in action:
            from .surgical_field_dressing import apply
            return apply(self, action, duration, points, check)
        if op == 'assessResection':
            from .surgical_resection_assessment import record
            return record(self, action['assessment'])
        if op == 'assessClosure':
            from .surgical_closure_readiness import record as record_closure
            return record_closure(self, action)
        if 'bedSiteRasMm' in action:
            from .surgical_resection_assessment import inspect_field
            return inspect_field(self, action, duration, check)
        slot = self.state['slots'][key]
        if self._operative:
            from . import surgical_operative_exposure as exposure
            from .surgical_exterior import require_exterior
        previous_jaw = self.parameters(slot)['jawOpeningMm']
        events = []
        if op in ('configure', 'position'):
            if any(s['active'] or s['inserted'] for s in self.state['slots'].values()) or self.state['holds']:
                raise ValueError('WITHDRAW_BOTH_TOOLS_BEFORE_SETUP')
            if op == 'configure':
                if self._operative and action.get('mechanicsRevision', 2) != 2:
                    raise ValueError('OPERATIVE_EXPOSURE_REQUIRES_MECHANICS_REVISION_2')
                if 'mechanicsRevision' in action or ('clockRevision' not in action and 'removalField' not in action
                                                     and 'steppingRevision' not in action and 'fluidLawRevision' not in action
                                                     and 'tissueMechanics' not in action
                                                     and 'cusaPassiveContactRevision' not in action
                                                     and 'embeddedVessels' not in action and 'membranes' not in action
                                                     and 'vesselWallLossRevision' not in action
                                                     and 'exposureGateRevision' not in action and 'startEdits' not in action):
                    self.state['toolMechanicsRevision'] = action.get('mechanicsRevision', 2 if self._operative else 1)
                    from .surgical_cusa_v3 import initialize
                    initialize(self)
                    events.append({'kind': 'instrument_mechanics_enabled', 'revision': self.state['toolMechanicsRevision']})
                if 'clockRevision' in action:
                    events.append(surgical_clock.configure(self))
                if 'removalField' in action:
                    events.append(removal_field.configure(self, action['removalField']))
                if 'steppingRevision' in action:
                    events.append(world_clock.configure(self, action.get('worldClockHz'), action['steppingRevision']))
                if 'fluidLawRevision' in action:
                    from .surgical_fluid_hydrostatic import configure as configure_fluid_law
                    events.append(configure_fluid_law(self, action['fluidLawRevision'],
                                                      boundary_revision=action.get('fluidBoundaryRevision')))
                if 'tissueMechanics' in action:
                    from .surgical_tissue_mechanics_v3 import configure as configure_tissue_mechanics
                    events.append(configure_tissue_mechanics(self, action['tissueMechanics']))
                if 'cusaPassiveContactRevision' in action:
                    from .surgical_cusa_inactive_contact import configure as configure_cusa_passive_contact
                    events.append(configure_cusa_passive_contact(self, action['cusaPassiveContactRevision']))
                if 'embeddedVessels' in action:
                    from .surgical_embedded_vessels import configure as configure_embedded_vessels
                    events.append(configure_embedded_vessels(self, action['embeddedVessels']))
                if 'membranes' in action:
                    from .surgical_membranes import configure as configure_membranes
                    events.append(configure_membranes(self, action['membranes']))
                if 'vesselWallLossRevision' in action:
                    from .surgical_vessel_lumen import configure_wall_loss
                    events.append(configure_wall_loss(self, action['vesselWallLossRevision']))
                if 'exposureGateRevision' in action:
                    # Opt-in: the operative exposure's procedural gates are lifted (surgical_operative_exposure).
                    self.state['exposureGateRevision'] = 1
                    events.append({'kind': 'exposure_gates_declared', 'revision': 1})
                if 'startEdits' in action:
                    from .surgical_start_edits import configure as configure_start_edits
                    events.append(configure_start_edits(self, action['startEdits']))
            else:
                from .surgical_position import apply_position
                if not self.scene.properties.get('tissuePhysicsV2'): raise ValueError('POSITION_REQUIRES_V2_MECHANICS')
                apply_position(self.state, action['position'])
                events = [{'kind': 'patient_position', 'preset': self.state['patientPosition']['preset']}]
                for _ in range(max(1, math.ceil(duration/.1))):
                    if check is not None: _checked_operation(check)
                    events.extend(self._substep(key, 'inspect', np.asarray(slot['position']), np.asarray(slot['quaternion']), False, duration/max(1, math.ceil(duration/.1))))
            return {'status': 'accepted', 'reason': None, 'completedFraction': 1., 'events': events}
        if op == 'extract' and self.state.get('toolMechanicsRevision') in (1, 2):
            if slot['instrument'] not in ('tumor_forceps', 'bone_flap_holder', 'membrane_forceps') or points: raise ValueError('UNSUPPORTED_EXTRACTION')
            from .surgical_effects import extract_at_exit
            if key not in self.state['holds']: raise ValueError('GRASP_BEFORE_EXTRACTION')
            events = extract_at_exit(self, key)
            slot['active'] = False
            count=max(1,math.ceil(duration/.1))
            for _ in range(count):
                if check is not None: _checked_operation(check)
                events.extend(self._substep(key,'deactivate',np.asarray(slot['position']),np.asarray(slot['quaternion']),False,duration/count))
            return {'status': 'accepted', 'reason': None, 'completedFraction': 1., 'events': events}
        if op == 'exchange':
            if self._operative:
                require_exterior(self, key, slot)
            if slot['inserted'] or slot['active'] or slot['grip'] or key in self.state['holds'] or (self._operative and exposure.holding(self, key)):
                raise ValueError('WITHDRAW_BEFORE_EXCHANGE: deactivate, release, and withdraw first')
            if action.get('instrument') not in self.tools: raise ValueError('UNKNOWN_INSTRUMENT')
            slot['instrument'] = action['instrument']; slot['parameters'] = {}
            if self._operative:
                require_exterior(self, key, slot)
        slot['parameters'].update(action.get('parameters', {}))
        tool = self.tools[slot['instrument']]
        params = self.parameters(slot)
        if not self._operative and slot['instrument'] == 'bone_flap_holder' and op != 'exchange':
            from .surgical_bone_transport import validate_holder
            validate_holder(self, key)
        if not self._operative and slot['instrument'] == 'membrane_forceps' and op != 'exchange':
            from .surgical_membrane_transport import validate_holder
            validate_holder(self, key)
        jaw_target = params['jawOpeningMm']
        articulate = self.state.get('toolMechanicsRevision') in (1, 2) and tool['geometry'] in ('forceps','scissors') and previous_jaw != jaw_target
        # An observer or cancellation callback can require Python replay of a
        # resident checkpoint. Preserve the endpoint type without editing the action.
        if (articulate and '_restoring_legacy_guard_partial' in self.__dict__
                and self.__dict__.get('_recorded_jaw_type') is float):
            jaw_target = float(jaw_target)
        if articulate: slot['parameters']['jawOpeningMm'] = previous_jaw
        # cusa_v3 marks the contact-limited CUSA; cusaV4, when declared, replaces V3.
        selective = slot['instrument'] == 'cusa' and cusa_v4.enabled(self)
        cusa_v3 = slot['instrument'] == 'cusa' and (selective or cusa_profile(self) is not None)
        if selective:
            cusa_v4.validate_parameters(params, cusa_v4.profile(self))
        elif cusa_v3:
            from .surgical_cusa_v3 import validate_parameters
            validate_parameters(params)
        progress_reason = ('BONE_CUTTING_IN_PROGRESS' if slot['instrument'] == 'cranial_drill' and self.scene.properties.get('tissuePhysicsV2')
            else 'TISSUE_ASPIRATION_IN_PROGRESS' if cusa_v3 else None)
        extra_grasp = self._operative and op == 'grasp' and slot['instrument'] in ('dressing_forceps', 'raney_clip_applier')
        if op == 'hold' and tool['effect'] != 'retract' or op in ('grasp', 'extract') and tool['effect'] != 'grasp' and not extra_grasp:
            raise ValueError('UNSUPPORTED_OPERATION_FOR_TOOL')
        if op in ('exchange', 'release', 'deactivate', 'activate', 'inspect', 'extract') and points:
            raise ValueError('This operation cannot also move the instrument')
        if op == 'deactivate': slot['active'] = False
        if op == 'activate': slot['active'] = True
        if slot['instrument'] == 'frazier_suction' and (op == 'deactivate' or 'aspiration' in action.get('parameters', {})):
            events.extend(suction_traction.update_vacuum(self, key))
        if op == 'release':
            if self._operative:
                events.extend(exposure.release(self, key) or [])
            retained = self.state['holds'].get(key)
            if retained and 'target' not in retained and self.state.get('toolMechanicsRevision') in (1, 2):
                self.state.setdefault('detachedFragments', []).append(copy.deepcopy(retained))
            self.state['holds'].pop(key, None); slot['grip'] = []; slot['active'] = False
            self.occupancy()
        if op == 'place':
            if slot['inserted'] or slot['active'] or slot['grip']: raise ValueError('WITHDRAW_BEFORE_PLACE')
            if self._operative and hasattr(self, '_bone_rest'):
                if not points:
                    raise ValueError('Placement requires an exterior pose or path')
                for pose in points:
                    require_exterior(self, key, pose)
                # Keep the withdrawn hand at its actual starting pose. The
                # normal substep loop records and checks the exterior transfer.
            else:
                if len(points) != 1: raise ValueError('Placement requires one pose in free space')
                tip = points[0]['position']; axis = rotation(points[0]['quaternion']).apply([0, 0, 1])
                if self._operative:
                    require_exterior(self, key, points[0])
                elif self.touched(np.asarray(tip) - axis * 40, tip, max(params['radiusMm'], tool['shaftRadiusMm'])):
                    raise ValueError('PLACE_OUTSIDE_MATERIAL: insert by a checked move or active stroke')
                slot.update(points[0])
                points = []
        if op == 'withdraw' and not points:
            axis = rotation(slot['quaternion']).apply([0, 0, 1])
            points = [{'position': (np.asarray(slot['position']) - 50 * axis).tolist(), 'quaternion': slot['quaternion']}]
        if op == 'withdraw':
            if slot['grip'] or key in self.state['holds'] or (self._operative and exposure.holding(self, key)): raise ValueError('RELEASE_BEFORE_WITHDRAWAL')
            slot['active'] = False
        active = op in ('apply', 'hold', 'grasp', 'extract', 'activate') or slot['active'] and op == 'move' or op == 'inspect' and tool['effect'] in ('probe', 'navigate')
        # The explicit thermal model shares one physical clock: a persistent
        # activation continues during inspection regardless of the selected hand.
        # Historical recordings retain their original scheduling semantics.
        if 'bipolarThermalV1' in self.scene.properties and op == 'inspect' and slot['active']:
            active = True
        if surgical_clock.enabled(self):
            active = bool(active or slot['active'])
        poses = [{'position': slot['position'], 'quaternion': slot['quaternion']}, *points]
        if len(poses) == 1: poses.append(poses[0])
        segments = []
        for p, q in zip(poses, poses[1:]):
            distance = np.linalg.norm(np.subtract(q['position'], p['position']))
            angle = (rotation(q['quaternion']) * rotation(p['quaternion']).inv()).magnitude()
            n = max(1, math.ceil((distance + 40 * angle) / min(.4, float(self.scene.spacing.min()) / 3)),
                    math.ceil(duration / max(1, len(poses) - 1) / .1),
                    math.ceil(abs(jaw_target-previous_jaw)/min(.4,float(self.scene.spacing.min())/3)/max(1,len(poses)-1)) if articulate else 1)
            segments.append((p, q, n))
        total = sum(n for _, _, n in segments)
        if total > 20000: raise ValueError('PATH_TOO_LONG: split this stroke into shorter actions')
        if any(np.linalg.norm(np.subtract(q['position'], p['position'])) > 250 for p, q, _ in segments):
            raise ValueError('PATH_TOO_LONG')
        if world_clock.FIELD in self.state:
            # Stepping revision 2: broad-phase free flight, world clock for passive physics.
            done, reason, contact_position, path_fraction = world_clock.run_trajectory(
                self, key, op, segments, active, duration, total, articulate,
                jaw_target, previous_jaw, progress_reason, cusa_v3, check, events)
        elif (native_backend._module is not None and not self._operative and not vessel_rods.enabled(self)
                and self.__dict__.get('_injury') is None and self.__dict__.get('_navigation') is None
                and 'vesselLumenV1' not in self.state
                and not any(name in self.scene.properties for name in _REFERENCE_INSTRUMENT_PROPERTIES)):
            done, reason, contact_position, path_fraction = native_backend.run_trajectory(
                self, key, op, segments, active, duration, total, articulate,
                jaw_target, previous_jaw, progress_reason, cusa_v3, check, events)
        else:
            done = 0
            reason = None
            contact_position = None
            path_fraction = None
            completed_length = 0.
            from .surgical_motion import _trajectory_quaternion
            # A replaced checkpoint helper, or the 'rollback' reference path,
            # keeps the full copy of every field at every substep.
            shared_rollback = (_microstep_checkpoint is _STOCK_MICROSTEP_CHECKPOINT
                               and not reference_paths.use_reference('rollback'))
            for start, end, n in segments:
                interpolation = Slerp([0, 1], Rotation.from_quat([start['quaternion'], end['quaternion']]))
                quaternion_chunk = None
                for j in range(n):
                    if check is not None: _checked_operation(check)
                    t = (j + 1) / n
                    p = ((1 - t) * finite(start['position'], 3) + t * finite(end['position'], 3))
                    quat, quaternion_chunk = _trajectory_quaternion(
                        interpolation, j, n, quaternion_chunk, Rotation, Slerp)
                    if quat is None:
                        quat = interpolation(t).as_quat()
                    if shared_rollback:
                        old, restore = _shared_ledger_checkpoint(self.state)
                    else:
                        old, restore = _microstep_checkpoint(self.state), ()
                    savepoint = None
                    if '_wall_transition' in self.__dict__:
                        from .surgical_material_boundary import save_wall_checkpoint
                        savepoint = save_wall_checkpoint(self, old)
                    try:
                        if articulate and self._operative:
                            self._operative_prior_jaw = (key, self.parameters(self.state['slots'][key])['jawOpeningMm'])
                        if articulate: self.state['slots'][key]['parameters']['jawOpeningMm'] = jaw_target if done+1==total else previous_jaw+(jaw_target-previous_jaw)*(done+1)/total
                        delta_events = self._substep(key, op, p, quat, active, duration / total)
                    except ValueError as error:
                        if check is not None: _checked_operation(check)
                        code = str(error).split(':', 1)[0]
                        if ((code == 'PROTECTED_STRUCTURE' and not getattr(self, '_restoring_legacy_guard_partial', False))
                                or self._cranial_access is not None
                                or code.startswith(('CRANIAL_ACCESS_', 'CRANIOTOMY_', 'BONE_FLAP_', 'VESSEL_WALL_SWEEP_'))):
                            # Discard the complete proposed transaction, including
                            # safe treatment earlier in this same drawn stroke.
                            raise
                        self.state = old
                        if savepoint is not None:
                            from .surgical_material_boundary import restore_wall_checkpoint
                            restore_wall_checkpoint(self, savepoint)
                        _restore_ledgers(restore)
                        reason = str(error)
                        contact_position = p.tolist()
                        break
                    finally:
                        if articulate and self._operative:
                            self.__dict__.pop('_operative_prior_jaw', None)
                    events.extend(delta_events)
                    done += 1
                if reason: break
                segment_length = float(np.linalg.norm(np.subtract(end['position'], start['position'])))
                # A stalled waypoint cannot be skipped in favor of a later leg:
                # that would change a drawn trajectory into an unintended shortcut.
                if len(segments) > 1 and active and progress_reason:
                    remaining = float(np.linalg.norm(np.subtract(self.state['slots'][key]['position'], end['position'])))
                    if remaining > 1e-5:
                        length = sum(float(np.linalg.norm(np.subtract(b['position'], a['position']))) for a, b, _ in segments)
                        path_fraction = (completed_length + max(0., segment_length - remaining)) / max(length, 1e-15)
                        reason = progress_reason
                        contact_position = self.state['slots'][key]['position'][:]
                        side = _tube_side_contact(self, key) if cusa_v3 else None
                        if side is not None:
                            reason = side['reason']
                        events.append(side or {'kind': 'cusa_contact_dwell' if cusa_v3 else 'drill_contact_dwell', 'position': contact_position, 'remainingPathMm': length * (1. - path_fraction)})
                        if side is not None:
                            side['remainingPathMm'] = length * (1. - path_fraction)
                        break
                completed_length += segment_length
        if reason and op == 'place' and self._operative and hasattr(self, '_bone_rest'):
            raise ValueError(reason)
        if (not reason and self._operative and op == 'grasp' and slot['instrument'] == 'bone_flap_holder'
                and not exposure.holding(self, key)):
            from .surgical_bone_holder_contact import enabled
            if enabled(self):
                raise ValueError('BONE_FLAP_HOLDER_NO_BILATERAL_PURCHASE')
        if reason:
            events.append({'kind': 'contact_stop', 'reason': reason, 'position': contact_position})
        if done == 0: return {'status': 'rejected', 'reason': reason, 'completedFraction': 0., 'events': events}
        if op == 'withdraw' and not reason:
            if self._operative:
                require_exterior(self, key, self.state['slots'][key])
            if self._cranial_access is not None:
                from .surgical_cranial_guards import require_exterior_withdrawal
                require_exterior_withdrawal(self, key)
            slot = self.state['slots'][key]; slot['inserted'] = False
        if op in ('hold', 'grasp') and key in self.state['holds'] and 'target' not in self.state['holds'][key]:
            if self.state['holds'][key].get('kind') != 'bone-flap-v1':
                hold = self.state['holds'][key]
                if self._operative and slot['instrument'] == 'tumor_forceps':
                    hold['baseOffset'] = hold['offset'][:]
                hold['origin'] = self.state['slots'][key]['position'][:]
        if active and not events:
            events.append({'kind': 'no_material_effect', 'reason': 'No compatible structure intersected by the working tip'})
        if suction_traction.enabled(self) or 'tissueMechanicsV3' in self.state:
            # Read-only end-of-action reaction on each coupled hold; dynamics unchanged.
            events.extend(suction_traction.reaction_estimates(self))
        events.insert(0, {'kind': op, 'instrument': tool['name'], 'slot': key})
        fraction = done / total if path_fraction is None else path_fraction
        if not reason and points and active and progress_reason:
            remaining = float(np.linalg.norm(np.subtract(self.state['slots'][key]['position'], points[-1]['position'])))
            if remaining > 1e-5:
                length = sum(float(np.linalg.norm(np.subtract(b['position'], a['position']))) for a, b, _ in segments)
                fraction = max(0., 1. - remaining / max(length, remaining))
                reason = progress_reason
                contact_position = self.state['slots'][key]['position'][:]
                side = _tube_side_contact(self, key) if cusa_v3 else None
                if side is not None:
                    reason = side['reason']
                    side['remainingPathMm'] = remaining
                events.append(side or {'kind': 'cusa_contact_dwell' if cusa_v3 else 'drill_contact_dwell', 'position': contact_position, 'remainingPathMm': remaining})
        return {'status': 'partial' if reason else 'accepted', 'reason': reason, 'completedFraction': fraction, 'contactPosition': contact_position, 'events': events}

    def _execute_quanta(self, action, check):
        """Stepping revision 3: a recorded run of quanta (one per tick), each executed and finalized as its own
        ``quantum`` action would be; the receipt is ``world_clock.combine`` of the ticks' outcomes."""
        from .surgical_passive_contact import applying
        outcomes = []
        for controls in action['controls']:
            if check is not None: _checked_operation(check)
            quantum = world_clock.quantum_of(action, controls)
            with applying(self, quantum['controls']):
                outcome = self._execute_quantum(quantum, check)
            world_clock._finalize_tick(self)
            outcomes.append(outcome)
        return world_clock.combine(outcomes, 'quanta')

    def tick_uncommitted(self, action, *, check=None, control_evidence=None):
        """Stepping revision 3's episode loop: one ``quantum`` or one-tick ``advance``, adopted but not recorded.

        The tick goes through the same admission, execution and finalization as ``step`` (``_prepare_step`` with
        ``_uncommitted``: the vessel-lumen action revision, the procedure, domain and cranial transition checks,
        validation, the closure-readiness transition check, finalization and CUSA reconciliation); on success the
        candidate's state is adopted and the outcome returned with no state id and no history entry, together with
        the action as it would be recorded (``'action'``). A refusal returns the rejected outcome and leaves the
        engine unchanged. ``commit_ticks`` later records the ticks run since the last commit as one action.

        An optional ``control_evidence`` mapping receives transient effects by hand after acceptance.

        Refused outright where a check needs a committed state per transition, which an uncommitted tick does not
        have (``uncommitted_ticks_refusal``): a complete-sequence procedure policy and closure readiness.
        """
        from .surgical_scene import metadata_scope
        if action.get('operation') not in ('quantum', 'advance') or not world_clock.revision_3(self):
            raise ValueError('UNCOMMITTED_TICKS_REQUIRE_REVISION_3_QUANTUM_OR_ADVANCE')
        refusal = self.uncommitted_ticks_refusal()
        if refusal is not None:
            raise ValueError(refusal)
        with native_backend.action_scope(), metadata_scope():
            check = _scene_bounded_check(check)
            evidence = {} if control_evidence is not None else None
            candidate, result, recorded = self._prepare_step(action, check=check, _uncommitted=True,
                                                              _control_evidence=evidence)
        if candidate is None:
            return {**result, 'action': recorded}
        candidate.__dict__.pop('_accepted_passive_contact', None)
        if candidate.__dict__.get('_resident') is not None:
            for name in ('state', 'actions', 'history'):
                self.__dict__.pop(name, None)
        if '_wall_transition' in candidate.__dict__:
            from .surgical_material_boundary import accept_wall_transition
            accept_wall_transition(self, candidate)
        self.__dict__.update(candidate.__dict__)
        self.__dict__.pop('_committed_identity', None)
        if control_evidence is not None:
            control_evidence.update(evidence)
        return {**result, 'action': recorded}

    def uncommitted_ticks_refusal(self):
        """Why this engine cannot run uncommitted ticks (a reason code), or None: the complete-sequence procedure
        gate and the closure-readiness transition check judge each committed transition by its state ids and action
        count, so under them every tick must be a committed step."""
        if self._procedure_policy is not None:
            return 'UNCOMMITTED_TICKS_UNSUPPORTED_UNDER_PROCEDURE_POLICY'
        if 'closureReadinessV1' in self.state:
            return 'UNCOMMITTED_TICKS_UNSUPPORTED_UNDER_CLOSURE_READINESS'
        return None

    def _revised_quantum(self, action):
        """A quantum whose controls carry the vessel-lumen breach revision a standalone action would record (moving
        active scissors), so the recording declares it; ``_execute_quantum`` applies the same revision to a control
        that lacks it (a ``quanta`` run built elsewhere), from the state of its own tick."""
        if (not isinstance(action, dict) or action.get('operation') != 'quantum' or type(action.get('controls')) is not list
                or '_restoring_legacy_guard_partial' in self.__dict__):
            return action
        from .surgical_vessel_lumen import revise_new_action
        controls = [revise_new_action(self, control) if isinstance(control, dict) and control.get('slot') in self.state['slots']
                    else control for control in action['controls']]
        return action if controls == action['controls'] else {**action, 'controls': controls}

    def commit_ticks(self, action, outcomes, *, before_id, before_time, before_removed):
        """Record ticks already run by ``tick_uncommitted`` as the one action ``action`` (a ``quanta`` run or an
        ``advance``) whose execution equals them; the receipt is what ``step`` would record for it, with the state id
        computed once, here."""
        result = world_clock.combine(outcomes, 'advance' if action['operation'] == 'advance' else 'quanta',
                                     self.state[world_clock.FIELD]['rateHz'])
        result['reasonCode'] = result['reason'].split(':')[0] if result.get('reason') else None
        result['elapsedSeconds'] = self.state['elapsedSeconds'] - before_time
        after = self.state_id
        result['deltas'] = {'removedCells': sorted(set(self.state['removed']) - before_removed), 'geometryRevision': after}
        self.actions.append(copy.deepcopy(action))
        self.history.append({'action': copy.deepcopy(action), 'stateBefore': before_id, 'stateAfter': after,
                             **_copy_engine_data(result)})
        return {**result, 'stateId': after}

    def _execute_quantum(self, action, check):
        """Stepping revision 3: exactly one world tick carrying one control per slot, applied left then right.

        Each control is prepared, admitted and executed as the same standalone action of one tick's duration (the
        vessel-lumen breach revision of moving scissors, the procedure and domain refusals, validation, the fixed
        dissector extent, the operative passive-guard feedback), starting at the quantum's start time: both hands
        move during the same interval, in the declared slot order, with no world tick between them
        (``world_clock.deferred``). A control stopped by contact is a partial of that control, at its first
        substep too (completed fraction 0, the hand stays at its start pose), and the hand is stationary for the
        rest of the tick (``world_clock.dwell``). Then the tick runs once, at the derived time of the next tick,
        with the controlled hands as the moving hands (every hand without a control is stationary and acts on the
        tick) and the active controlled hand as the mechanics' active hand. Only an invalid or refused control
        (validation, procedure or domain policy, a guard that discards the transaction, or an action with no
        motion that cannot run at all) rejects the quantum, atomically.
        """
        from .surgical_procedure_policy import procedure_action_rejection
        from .surgical_task_domain import action_rejection, reviewed_domain
        world = self.state[world_clock.FIELD]
        tick = 1. / world['rateHz']
        if abs(self.state['elapsedSeconds'] - world_clock.aligned(world)) > 1e-9:
            raise ValueError('WORLD_CLOCK_OUT_OF_STEP')
        start = world_clock.aligned(world)
        controls = action['controls']
        domain = reviewed_domain(self.scene)
        admit = check or (lambda: None)
        revise = ('vesselLumenV1' in self.scene.properties and '_restoring_legacy_guard_partial' not in self.__dict__)
        outcomes, events = [], []
        evidence = self.__dict__.get('_episode_control_evidence')
        try:
            with world_clock.deferred(self, [control['slot'] for control in controls]):
                for control in controls:
                    sub = {**control, 'duration': tick}
                    if revise:
                        from .surgical_vessel_lumen import revise_new_action
                        sub = revise_new_action(self, sub)
                    refusal = procedure_action_rejection(self, sub, check=admit)
                    if refusal is None and domain is not None:
                        refusal = action_rejection(self, sub, domain=domain, check=admit)
                    if refusal is not None:
                        raise ValueError('QUANTUM_CONTROL_REFUSED:' + control['slot'] + ': ' + str(refusal.get('reason')))
                    duration, points = self._validate(sub)
                    if 'vesselLumenBreachRevision' in sub:
                        self._lumen_breach_hand = sub['slot']
                    if (self._axial_tool_sweep or self._vessel_tool_clock) and sub['operation'] in ('move', 'withdraw'):
                        self._fixed_dissector_extent = not {'radiusMm', 'depthMm'}.intersection(sub.get('parameters', {}))
                    self.state['elapsedSeconds'] = start
                    hand = self._hand_snapshot(sub['slot'])
                    fields_before = None
                    if evidence is not None and sub['operation'] == 'apply' and hand[0]['instrument'] == 'cusa':
                        fields_before = (self._episode_material_stamp(), dict(self.state['fluid']), dict(self.state['debris']))
                    try:
                        outcome = self._execute(copy.deepcopy(sub), duration, points, check=check)
                    finally:
                        self.__dict__.pop('_fixed_dissector_extent', None)
                        self.__dict__.pop('_lumen_breach_hand', None)
                    if outcome['status'] == 'rejected':
                        moving = sub['operation'] in ('move', 'apply', 'withdraw', 'hold', 'grasp') and (
                            points or sub['operation'] == 'withdraw')
                        if not moving or outcome.get('reason') is None:
                            raise ValueError('QUANTUM_CONTROL_REJECTED:' + control['slot'] + ': ' + str(outcome.get('reason')))
                        # Stopped by contact at its first substep: the standalone action is rejected with nothing
                        # changed, so the control changes nothing for its hand (what it set before its first
                        # substep is undone) and the hand is stationary on the tick as a hand without a control.
                        self._restore_hand(sub['slot'], hand)
                        self.state['elapsedSeconds'] = start
                        self.__dict__['_moving_hands'] = self.__dict__['_moving_hands'] - {sub['slot']}
                        slot = self.state['slots'][sub['slot']]
                        outcome = {'status': 'partial', 'reason': outcome['reason'], 'completedFraction': 0.,
                                   'contactPosition': outcome.get('contactPosition'), 'unchanged': True,
                                   'events': [{'kind': 'quantum_control_stopped', 'operation': sub['operation'],
                                               'instrument': self.tools[slot['instrument']]['name'],
                                               'slot': sub['slot'], 'reason': outcome['reason'],
                                               'position': outcome.get('contactPosition')}]}
                        outcomes.append((control, outcome))
                        if evidence is not None:
                            evidence[sub['slot']] = self._episode_hand_effect(sub, hand, outcome, (), fields_before)
                        events.extend(outcome['events'])
                        continue
                    self._quantum_passive_feedback(sub, outcome)
                    outcomes.append((control, outcome))
                    events.extend(outcome['events'])
                    remaining = start + tick - self.state['elapsedSeconds']
                    dwell_events = ()
                    if remaining > 1e-12 and self.state['slots'][sub['slot']]['inserted']:
                        dwell_events = world_clock.dwell(self, sub['slot'], remaining)
                        events.extend(dwell_events)
                    if evidence is not None:
                        evidence[sub['slot']] = self._episode_hand_effect(sub, hand, outcome, dwell_events, fields_before)
            # A control's rollback may have replaced the state: read the clock afresh.
            world = self.state[world_clock.FIELD]
            injured = injury.converting(self)
            count = len(self.state['injuryV1']['events']) if injured else None
            self.state['elapsedSeconds'] = world_clock.aligned(world, world['ticks'] + 1)
            self._injury_seen = set()
            stopped = {control['slot'] for control, outcome in outcomes if outcome.get('unchanged')}
            active = [control['slot'] for control in controls
                      if control['slot'] not in stopped and self._control_active(control)]
            contact = self.state.get('tissueMechanicsV3', {}).get('declaration', {}).get('passiveContactRevision')
            if active and contact is not None:
                events.extend(world_clock.world_tick(self, controls[0]['slot'], active_hand=active[0]))
            else:
                events.extend(world_clock.world_tick(self, controls[0]['slot']))
            world_clock._post_checks(self)
            world = self.state[world_clock.FIELD]
            self.state['elapsedSeconds'] = world_clock.aligned(world)
        finally:
            self.__dict__.pop('_moving_hands', None)
            self.__dict__.pop('_injury_seen', None)
        if count is not None:
            events.extend(copy.deepcopy(self.state['injuryV1']['events'][count:]))
        partial = next((outcome for _, outcome in outcomes if outcome['status'] == 'partial'), None)
        events.append({'kind': 'quantum', 'tickSeconds': tick, 'controls': [
            {'slot': control['slot'], 'operation': control['operation'], 'status': outcome['status'],
             'reason': outcome.get('reason'), 'completedFraction': outcome['completedFraction'],
             **({'unchanged': True} if outcome.get('unchanged') else {})}
            for control, outcome in outcomes]})
        return {'status': 'partial' if partial else 'accepted', 'reason': partial['reason'] if partial else None,
                'completedFraction': min(outcome['completedFraction'] for _, outcome in outcomes),
                'contactPosition': partial.get('contactPosition') if partial else None, 'events': events}

    def _episode_material_stamp(self):
        field = removal_field.state(self)
        owned = getattr(field, 'store', None)
        return (field, self.__dict__.get('_material_epoch', 0), getattr(owned, 'stamp', None))

    def _episode_hand_effect(self, control, snapshot, outcome, dwell_events, fields_before):
        """Evidence from this hand's accepted substeps and its own dwell, before the shared world tick."""
        from itertools import chain

        key = control['slot']
        before, hold_before, _ = snapshot
        after = self.state['slots'][key]
        moved = math.dist(before['position'], after['position'])
        rotated = min(math.dist(before['quaternion'], after['quaternion']),
                      math.dist(before['quaternion'], [-x for x in after['quaternion']])) > 1e-8
        changed = any(before[name] != after[name] for name in ('active', 'inserted', 'instrument', 'grip'))
        changed |= (hold_before is not None) != (key in self.state['holds'])
        cut_cells = set()
        sub_samples, raster_cells, aspirated = 0, 0, 0.
        cuts, reason, fragments_aspirated = [], None, False
        for event in chain(outcome['events'], dwell_events):
            if event['kind'] == 'cusa_contact':
                cut_cells.update(event['removedCells'])
                field = event.get(removal_field.PROPERTY)
                if field is not None:
                    sub_samples += field['carvedSubSamples']
                    cuts.append((field, event.get('cusaTip')))
                aspirated += event.get('fluidAspiratedMm3', 0.) + event.get('debrisAspiratedMm3', 0.)
                fragments_aspirated |= bool(event.get('fragmentsAspiratedMm3'))
            elif event['kind'] == 'removal':
                raster_cells += event['cells']
            elif event['kind'] == 'aspiration':
                aspirated += event.get('fluid', 0.) + event.get('debris', 0.)
            elif event['kind'] == 'suction_no_purchase':
                reason = event['reasonClass']
            elif event['kind'] == 'no_material_effect':
                reason = event['reason']
        partial_reason = outcome.get('reason') if outcome['status'] == 'partial' else None
        stop = partial_reason if outcome.get('contactPosition') is not None else None
        operation = control['operation']
        no_removal = None
        if operation == 'apply' and cuts and not (sub_samples or cut_cells):
            if all(not cut['candidateSubSamples'] and not (tip or {}).get('materialInStroke') for cut, tip in cuts):
                no_removal = 'NO_TISSUE_IN_CUTTING_REGION'
            elif any(cut['budgetLimited'] for cut, _ in cuts):
                no_removal = 'CUTTING_CAPACITY_BELOW_SUB_SAMPLE'
        liquid_changed = material_changed = None
        if fields_before is not None:
            stamp, fluid, debris = fields_before
            liquid_changed = fluid != self.state['fluid'] or debris != self.state['debris']
            current = self._episode_material_stamp()
            if sub_samples or cut_cells or raster_cells or fragments_aspirated:
                material_changed = True
            elif (no_removal == 'NO_TISSUE_IN_CUTTING_REGION' or
                  stamp[0] is current[0] and stamp[1:] == current[1:]):
                material_changed = False
        if partial_reason and outcome['completedFraction'] == 0:
            reason = partial_reason
        elif operation in ('activate', 'deactivate', 'place', 'withdraw', 'release') and not changed and not moved and not rotated:
            reason = 'TOOL_STATE_ALREADY_SET'
        elif cuts and liquid_changed is False and material_changed is False and not (
                sub_samples or cut_cells or raster_cells or moved or rotated or changed or fragments_aspirated):
            # Irrigant may enter the aperture and leave in the same control. The
            # physical fields at the two boundaries establish whether it stayed.
            reason = no_removal or 'NO_RETAINED_MATERIAL_OR_LIQUID_CHANGE'
        return {'operation': operation, 'status': outcome['status'], 'removedSubSamples': sub_samples,
                'removedCells': len(cut_cells) + raster_cells, 'movedMm': moved, 'rotated': rotated,
                'toolStateChanged': changed, 'aspiratedMm3': aspirated, 'liquidChanged': liquid_changed,
                'materialChanged': material_changed, 'contactStop': stop,
                'noEffectReason': reason, 'noRemovalReason': no_removal}

    def _hand_snapshot(self, key):
        """What a control may change for its hand before its first substep (slot, the hand's hold, the
        suction-traction coupling), so a control stopped at its first substep can be undone exactly."""
        from . import surgical_suction_traction as suction_traction
        holds = self.state['holds']
        traction = self.state.get(suction_traction.PROPERTY)
        return (copy.deepcopy(self.state['slots'][key]), copy.deepcopy(holds[key]) if key in holds else None,
                copy.deepcopy(traction) if traction is not None else None)

    def _restore_hand(self, key, snapshot):
        from . import surgical_suction_traction as suction_traction
        slot, hold, traction = snapshot
        self.state['slots'][key] = slot
        if hold is None:
            self.state['holds'].pop(key, None)
        else:
            self.state['holds'][key] = hold
        if traction is not None:
            self.state[suction_traction.PROPERTY] = traction
        self.occupancy()

    def _control_active(self, control):
        """Whether a quantum control's hand acts on tissue this tick (the standalone action's ``active``)."""
        slot = self.state['slots'][control['slot']]
        op = control['operation']
        tool = self.tools[slot['instrument']]
        return bool(op in ('apply', 'hold', 'grasp', 'extract', 'activate') or slot['active']
                    or op == 'inspect' and tool['effect'] in ('probe', 'navigate'))

    def _quantum_passive_feedback(self, action, result):
        """The operative passive-guard feedback of a standalone move or withdraw, for one quantum control: the
        internal contact events leave the recorded receipt; the feedback is kept for the quantum's receipt."""
        if not (self._operative and action['operation'] in ('move', 'withdraw')):
            return
        parts = {event['part'] for event in result['events'] if event['kind'] == '_passive_guard_contact'}
        proximity = (self.state.get('cusaPassiveContactRevision') == 1
                     and any(event['kind'] == 'inactive_cusa_effect_proximity' for event in result['events']))
        if not (parts or proximity):
            return
        result['events'] = [event for event in result['events'] if event['kind'] != '_passive_guard_contact']
        if proximity:
            result['events'] = [event for event in result['events'] if event['kind'] != 'inactive_cusa_effect_proximity']
            result['events'].append({'kind': 'inactive_cusa_effect_proximity', 'slot': action['slot']})
        if result['status'] == 'accepted':
            self._accepted_passive_contact = {'slot': action['slot'], 'parts': sorted(parts),
                                              **({'cusaEffectProximity': True} if proximity else {})}

    def _positions(self):
        """Current protected source membership in the shared occupancy raster."""
        if not self._protected_ids: return None
        mapping = {}
        for hold in [*self.state['holds'].values(), *self.state.get('detachedFragments', [])]:
            if 'target' in hold or not any(hold['offset']): continue
            for cell in self._protected_ids.intersection(hold['cells']):
                destination = np.asarray(np.unravel_index(cell, self.scene.shape)) + hold['offset']
                mapping[cell] = int(np.ravel_multi_index(destination, self.scene.shape))
        from .surgical_physics_v2 import raster
        if self.__dict__.get('_brain_shift') is not None and 'brainShiftV1' in self.state:
            # Same pairs as the full composed raster, without listing every shifted cell.
            from .surgical_brain_shift import forward_pairs
            mapping.update((cell, destination) for cell, destination in forward_pairs(self, self.protection.cells)
                           if cell != destination)
            mapping.update((cell, destination) for cell, destination in raster(self, brain_shift='local') if cell in self._protected_ids)
        else:
            mapping.update((cell, destination) for cell, destination in raster(self) if cell in self._protected_ids)
        if self._operative:
            from .surgical_operative_exposure import moved
            mapping.update((cell, target) for cell, target in moved(self) if cell in self._protected_ids)
        motion = {}
        if self.scene.properties.get('gliomaMaterialsV1', {}).get('vesselMotionModel'):
            from .surgical_glioma_materials import vessel_displacements
            motion = {cell: delta for cell, delta in vessel_displacements(self).items() if cell in self._protected_ids}
        if vessel_rods.enabled(self):
            centers = self.scene.points(self.protection.cells)
            accepted = vessel_rods.source_points(self, self.protection.cells)
            motion.update({cell: accepted[cell] - centers[i] for i, cell in enumerate(self.protection.cells)
                           if cell in accepted})
        if not motion:
            if not any(cell != destination for cell, destination in mapping.items()): return None
            return self.scene.points([mapping.get(int(cell), int(cell)) for cell in self.protection.cells])
        points = self.scene.points([int(cell) if cell in motion else mapping.get(int(cell), int(cell))
                                    for cell in self.protection.cells])
        for index, cell in enumerate(self.protection.cells):
            if cell in motion:
                points[index] += motion[cell]
        return points

    def _sweep_parameters(self, key, slot):
        params = self.parameters(slot)
        previous = getattr(self, '_operative_prior_jaw', None)
        if previous is not None and previous[0] == key:
            params['operativeJawSweepFromMm'] = previous[1]
        return params

    def _guard_sweep(self, key, p, q, positions):
        for other_key, other in self.state['slots'].items():
            end = {'position': p, 'quaternion': q} if other_key == key else other
            hits = self.protection.sweep_hits(self.tools[other['instrument']], self._sweep_parameters(other_key, other), other, end, positions=positions)
            if len(hits):
                # Guarded mode raises; injury mode records the named structure.
                injury.protected(self, 'PROTECTED_STRUCTURE: instrument or shaft enters the declared clearance', hits, other_key)

    def _protected_exposure(self):
        fields = {'thermal': self.state['thermal'],
            'bipolarTemperatureRise': self.state.get('bipolarThermalV1', {}).get('temperatureRiseK', {}),
            'bipolarTemperatureIntegral': self.state.get('bipolarThermalV1', {}).get('excessTemperatureIntegralKSeconds', {}),
            'boneTemperature': self.state.get('drillingV2', {}).get('temperatureC', {}),
            'boneDose': self.state.get('drillingV2', {}).get('thermalDoseCSeconds', {})}
        return {(name, cell): value for name, values in fields.items() for cell, value in values.items() if int(cell) in self._protected_ids}

    def _substep(self, key, op, p, q, active, dt):
        if not self._protected_ids:
            return self._physical_substep(key, op, p, q, active, dt)
        self._guard_sweep(key, p, q, self._positions())
        previous_thermal = self._protected_exposure()
        events = self._physical_substep(key, op, p, q, active, dt)
        impacted = set(self.state['removed'])
        for field in ('cutEdges', 'transectedEdges'):
            impacted.update(cell for edge in self.state.get(field, []) for cell in edge)
        # Each guard raises in guarded mode; injury mode records the named
        # structure and the mechanism instead (surgical_injury.protected).
        if impacted & self._protected_ids:
            injury.protected(self, 'PROTECTED_STRUCTURE: indirect removal or cutting is blocked', impacted & self._protected_ids, key)
        limit = self.guard_config.critical_max_displacement_mm + 1e-9
        moved = [int(cell) for cell, displacement in self.state.get('deformation', {}).items()
                 if int(cell) in self._protected_ids and np.linalg.norm(displacement) > limit]
        if moved:
            injury.protected(self, 'PROTECTED_STRUCTURE: indirect deformation exceeds the declared limit', moved, key)
        for hold in self.state['holds'].values():
            if 'target' not in hold and self._protected_ids.intersection(hold['cells']) and np.linalg.norm(self.scene.affine[:3, :3] @ np.asarray(hold['offset'])) > limit:
                injury.protected(self, 'PROTECTED_STRUCTURE: grasp displaces protected fragment membership', self._protected_ids.intersection(hold['cells']), key)
        ambient = self.scene.properties.get('tissuePhysicsV2', {}).get('bone', {}).get('ambientTemperatureC', 37.)
        heated = [int(cell) for (name, cell), value in self._protected_exposure().items()
                  if value > previous_thermal.get((name, cell), ambient if name == 'boneTemperature' else 0.)]
        if heated:
            injury.protected(self, 'PROTECTED_STRUCTURE: indirect thermal exposure is blocked', heated, key)
        for face in self.state.get('vesselsV2', {}).get('faces', {}).values():
            if face['damage'] > 0 and self._protected_ids.intersection(face['cells']):
                injury.protected(self, 'PROTECTED_STRUCTURE: indirect vessel injury is blocked', self._protected_ids.intersection(face['cells']), key)
        graph_state = self.state.get('vascularGraphV1')
        if graph_state:
            for edge in self.scene.properties['vascularGraphV1']['edges']:
                row = graph_state['edges'][edge['id']]
                if (row['cutFace'] is not None or row['compressionFraction'] > 0 or row['occlusionFraction'] > 0) and self._protected_ids.intersection(edge['sourceCells']):
                    injury.protected(self, 'PROTECTED_STRUCTURE: indirect vascular conductance change is blocked', self._protected_ids.intersection(edge['sourceCells']), key)
        # A coupled patch can enter a parked instrument after the tool sweep.
        positions = self._positions()
        if positions is not None: self._guard_sweep(key, p, q, positions)
        return events

    def _physical_substep(self, key, op, p, q, active, dt):
        if native_backend._module is not None:
            if self._operative:
                return native_backend.operative_python_substep(self._physical_substep_reference, key, op, p, q, active, dt)
            # Injury mode has no compiled ledger; it runs the reference substep.
            if (vessel_rods.enabled(self) or self.__dict__.get('_injury') is not None
                    or self.__dict__.get('_navigation') is not None or world_clock.FIELD in self.state
                    or 'vesselLumenV1' in self.state
                    or any(name in self.scene.properties for name in _REFERENCE_INSTRUMENT_PROPERTIES)):
                return self._physical_substep_reference(key, op, p, q, active, dt)
            return native_backend.physical_substep(self, key, op, p, q, active, dt)
        return self._physical_substep_reference(key, op, p, q, active, dt)

    def _physical_substep_reference(self, key, op, p, q, active, dt):
        if op == 'bladeManeuver':
            from .surgical_planar_maneuver import advance
            return advance(self, key, p, q, dt)
        from .surgical_motion import axial_dissector_sweep, envelopes, swept_envelopes, pair_conflict
        guarded_wall = vessel_rods.wall_sweep_enabled(self)
        if guarded_wall:
            wall_topology = vessel_rods.wall_topology(self)
        slot = self.state['slots'][key]; tool = self.tools[slot['instrument']]; params = self.parameters(slot)
        if self.state['holds'].get(key, {}).get('kind') == 'membrane-patch-v1':
            if (rotation(q)*rotation(slot['quaternion']).inv()).magnitude() > 1e-8:
                raise ValueError('MEMBRANE_PATCH_ROTATION_UNSUPPORTED')
        if self.state['holds'].get(key, {}).get('kind') == 'bone-flap-v1':
            if (rotation(q)*rotation(slot['quaternion']).inv()).magnitude() > 1e-8:
                raise ValueError('BONE_FLAP_ROTATION_UNSUPPORTED: translate the source-bound fragment')
        axis = rotation(q).apply([0, 0, 1]); previous = finite(slot['position'], 3)
        injured = injury.converting(self)
        if injured:
            # Per-substep contact bookkeeping; each cell takes one dose per substep.
            self._injury_seen = set()
            injury_events = len(self.state['injuryV1']['events'])
            tip_travel = float(np.linalg.norm(finite(p, 3) - previous))
            shaft_travel = tip_travel + 40 * (rotation(q) * rotation(slot['quaternion']).inv()).magnitude()
        else:
            tip_travel = shaft_travel = 0.
        previous_vessel_tool_rotation = None
        if (dt > 0 and op in ('move', 'apply', 'withdraw') and vessel_rods.mechanics(self) is not None
                and vessel_rods.allows_tip_contact(self, key, 'move')):
            previous_vessel_tool_rotation = rotation(slot['quaternion'])
        v2 = bool(self.scene.properties.get('tissuePhysicsV2'))
        if v2:
            from . import surgical_drilling_v2 as drill
            drill.begin_step(self)
            from . import surgical_bipolar_thermal as bipolar_heat
            bipolar_heat.begin_step(self)
            if active and slot['instrument'] == 'cranial_drill':
                p, _ = drill.contact_limited_pose(self, previous, p, params['radiusMm'])
        selective = slot['instrument'] == 'cusa' and cusa_v4.enabled(self)
        cusa_v3 = slot['instrument'] == 'cusa' and (selective or cusa_profile(self) is not None)
        flat_tip = selective and removal_field.revision(self) == removal_field.REVISION_2
        if flat_tip and not (self._operative and self._operative_tool_revision in (2, 3)):
            raise ValueError('CUSA_TIP_REVISION_2_REQUIRES_OPERATIVE_CATALOGUE')
        if cusa_v3 and active:
            if flat_tip:
                from .surgical_cusa_flat_tip import contact_limited_pose as flat_tip_pose
                # tubeContactRevision: the tube's side indents compliant tissue (None without it: the full stop).
                from .surgical_passive_contact import tube_limited_pose
                limited = tube_limited_pose(self, key, previous, p, q)
                p, _ = limited if limited is not None else flat_tip_pose(self, previous, p, q)
            elif selective:
                p, _ = cusa_v4.contact_limited_pose(self, previous, p, params['radiusMm'])
            else:
                from .surgical_cusa_v3 import contact_limited_pose
                p, _ = contact_limited_pose(self, previous, p, params['radiusMm'])
        profile_contact = self._operative or (self.state.get('toolMechanicsRevision') in (1, 2)
            and tool['effect'] not in ('remove', 'suction', 'irrigate', 'probe'))
        tip_cells = [] if self._operative else self.touched(previous, p, params['radiusMm'])
        end_pose = {'position': p, 'quaternion': q}
        sweep = swept_envelopes
        fixed_passive_dissector = (not active and slot['instrument'] == 'dissector'
                                   and getattr(self, '_fixed_dissector_extent', False))
        if self._axial_tool_sweep and fixed_passive_dissector:
            sweep = axial_dissector_sweep
        swept = sweep(tool, self._sweep_parameters(key, slot) if self._operative else params, slot, end_pose)
        if self._operative:
            from . import surgical_operative_exposure as exposure
            exposure.check_motion(self, key, op, p, q)
            if hasattr(self, '_bone_rest'):
                from .surgical_bone_rest import check_tool
                check_tool(self, swept)
                if op == 'place':
                    from .surgical_exterior import require_outside_plane
                    require_outside_plane(self, swept)
        if self._cranial_access is not None:
            from .surgical_bone_transport import check_tool_sweep
            check_tool_sweep(self, key, end_pose, op)
        if self._cranial_stages is not None:
            from .surgical_membrane_transport import check_tool_sweep as check_membrane_tool_sweep
            check_membrane_tool_sweep(self, key, end_pose, op)
        shaft_cells = set()
        revised_contact = profile_contact
        working_cells = set() if revised_contact else set(tip_cells)
        frazier_contact = frazier_tube = False
        if slot['instrument'] == 'frazier_suction' and 'tissueMechanicsV3' in self.state:
            from . import surgical_frazier_contact as frazier
            frazier_contact = frazier.enabled(self, slot)
            frazier_tube = frazier.exact_tube(self, slot)
        contact_parts = [capsule for capsule in swept if capsule[3] == 'shaft'] if frazier_tube else swept
        covers = self.touched_many(tuple((a, b, radius) for a, b, radius, _ in contact_parts))
        for capsule, cells in zip(contact_parts, covers):
            part = capsule[3]
            if part == 'shaft': shaft_cells.update(cells)
            else:
                if frazier_contact:
                    cells = frazier.refine_working(self, cells, capsule, slot, end_pose)
                working_cells.update(cells)
        if frazier_tube:
            frazier_metal, aperture = frazier.tube_working(self, end_pose)
            working_cells.update(frazier_metal | aperture)
        if flat_tip:
            # The distal flat tube is tested exactly (translation exact, rotation bounded). Its
            # display capsules lie inside it, so their inflated sweep is replaced, not added.
            from .surgical_cusa_flat_tip import swept_contacts as flat_tip_contacts
            working_cells = set(flat_tip_contacts(self, previous, slot['quaternion'], p, q))
        if revised_contact: tip_cells = sorted(working_cells)
        if self._cranial_access is not None:
            from .surgical_cranial_guards import enforce
            enforce(self, key, op, p, q, working_cells)
        held = set(self.state['holds'].get(key, {}).get('cells', []))
        special_contacts = set()
        if self._operative:
            held.update(exposure.held_cells(self, key))
            if slot['instrument'] == 'bone_flap_holder':
                from .surgical_bone_holder_contact import false_carried_raster_contacts
                false_working, false_shaft = false_carried_raster_contacts(
                    self, key, p, q, swept, working_cells, shaft_cells, held)
                shaft_cells.difference_update(false_shaft)
                if false_working:
                    working_cells.difference_update(false_working)
                    tip_cells = sorted(working_cells)
            special_contacts.update(exposure.permits_contact(self, key, op, working_cells))
        compliant = vessel_rods.compliant_cells(self, working_cells) if vessel_rods.allows_tip_contact(self, key, op) else set()
        # tubeContactRevision (Hex8 revision 4): retained tissue the tube indents within the limit is compliant
        # contact carried by the patch solve, not a collision (an empty set without the declaration).
        from .surgical_passive_contact import blunt_inactive, retracting, standing_contacts, tube_compliant_cells
        tube_contact = tube_compliant_cells(self, key, p, q)
        shaft_cells.difference_update(tube_contact)
        # tubeContactRevision 2: a blunt switched-off tip is refused only on tissue it newly meets; its compliant
        # contact, what it already rests against and what the exposure law lets it touch never block it (empty otherwise).
        blunt_standing = frozenset()
        if blunt_inactive(self, slot):
            blunt_standing = set(tube_contact) | standing_contacts(self, slot) | special_contacts
            if retracting(slot, p, q):     # backing out along its own axis: nothing it meets blocks it
                blunt_standing |= working_cells | set(tip_cells)
        if compliant:
            special_contacts.update(compliant)
        if selective and active:
            # The selective tip may rest on vessel wall or membrane; V4 decides.
            special_contacts.update(cusa_v4.spared_contacts(self, working_cells))
        # Physical refusals below go through injury.admit: guarded mode raises
        # the same code; injury mode records contusion/laceration/vessel injury
        # and the motion continues, while rigid contact still raises.
        shaft_contact = set(shaft_cells) - self._shaft_held_cells(key)
        shaft_pressed = bool(shaft_contact and injury.admit(
            self, 'SHAFT_COLLISION', shaft_contact, key, op, dt, params, travel_mm=shaft_travel))
        tip_pressed = False
        admit_passive_working = injury.admit
        cusa_effect_proximity = False
        if (injured and selective and not active and op in ('move', 'withdraw')
                and self.state.get('cusaPassiveContactRevision') == 1):
            from .surgical_cusa_inactive_contact import effect_only_receivers

            def admit_passive_working(engine, code, cells, hand, operation, duration, parameters, **kwargs):
                nonlocal cusa_effect_proximity
                receivers = set(cells)
                separated = effect_only_receivers(engine, parameters, receivers, shaft_cells, previous, p)
                cusa_effect_proximity |= bool(separated)
                return injury.admit(engine, code, receivers - separated, hand, operation, duration, parameters, **kwargs)

        if cusa_v3 and active and self.state.get('toolMechanicsRevision') != 2:
            body_contact = working_cells - held - set(self.touched(p, p, params['radiusMm'])) - tube_contact
            if body_contact:
                injury.admit(self, 'RETAINED_TISSUE_COLLISION: CUSA body requires a cleared corridor', body_contact,
                             key, op, dt, params, travel_mm=tip_travel)
        for other_key, other in self.state['slots'].items():
            if other_key == key: continue
            other_tool = self.tools[other['instrument']]
            other_envelopes = envelopes(other_tool, self.parameters(other), other['position'], other['quaternion'])
            if _capsules_separated(swept, other_envelopes, pair_conflict):
                continue
            if pair_conflict(swept, other_envelopes):
                raise ValueError('TOOL_COLLISION:' + other_key)
        if tool['effect'] not in ('suction', 'irrigate') and working_cells - held and op not in ('withdraw', 'release', 'deactivate', 'inspect', 'exchange'):
            # tubeContactRevision 2: a blunt switched-off tip's compliant contact is not an effect on that material.
            pressed = blunt_standing
            if any(self.by_label[int(self.scene.labels.ravel()[i])]['material'] not in tool['materials'] for i in working_cells - held - special_contacts - pressed):
                # Guarded mode raises before any further material lookup.
                injury.admit(self, 'UNSUPPORTED_MATERIAL', [i for i in working_cells - held - special_contacts - pressed
                             if self.by_label[int(self.scene.labels.ravel()[i])]['material'] not in tool['materials']] if injured else (),
                             key, op, dt, params, active=active, travel_mm=tip_travel)
            if not active and key not in self.state['holds'] and working_cells - held - compliant - tube_contact - blunt_standing:
                admit_passive_working(self, 'RETAINED_TISSUE_COLLISION', working_cells - held - compliant - tube_contact - blunt_standing,
                                      key, op, dt, params, travel_mm=tip_travel)
        effect_cells = sorted(working_cells) if self.state.get('toolMechanicsRevision') in (1, 2) and tool['effect'] not in ('remove','suction','irrigate','probe') else tip_cells
        if 'vesselLumenV1' in self.state and tool['effect'] in ('transect', 'coagulate'):
            effect_cells = sorted(working_cells)
        eligible = [i for i in effect_cells if i not in compliant
                    and (i in special_contacts or self.by_label[int(self.scene.labels.ravel()[i])]['material'] in tool['materials'])]
        field_action = active and tool['effect'] in ('suction', 'irrigate')
        if frazier_tube:
            if op not in ('withdraw', 'release', 'deactivate', 'inspect', 'exchange'):
                obstruction = frazier_metal - held - tube_contact
                if obstruction:
                    tip_pressed = injury.admit(self, 'RETAINED_TISSUE_COLLISION', obstruction,
                                               key, op, dt, params, active=active, travel_mm=tip_travel)
        elif field_action and self._operative and working_cells:
            # A fluid tool has no cutting law. Rotation and lateral travel of the
            # entire nozzle require the same cleared corridor as axial advance.
            if frazier_contact:
                old_contact = frazier.stationary_working(self, tool, params, slot)
            else:
                old_contact = set()
                for a, b, radius, part in envelopes(tool, params, previous, slot['quaternion']):
                    if part != 'shaft':
                        old_contact.update(self.touched(a, b, radius))
            if working_cells - old_contact:
                injury.admit(self, 'RETAINED_TISSUE_COLLISION', working_cells - old_contact, key, op, dt, params, travel_mm=tip_travel)
        elif field_action and np.linalg.norm(p - previous) > 1e-8:
            physical = set(self.touched(p, p, tool['shaftRadiusMm']))
            fresh = physical - set(self.touched(previous, previous, tool['shaftRadiusMm']))
            if fresh:
                injury.admit(self, 'RETAINED_TISSUE_COLLISION', fresh, key, op, dt, params, travel_mm=tip_travel)
        if op == 'withdraw':
            previous_contacts = set(self.touched(previous, previous, params['radiusMm']))
            current_contacts = set(tip_cells)
            if frazier_tube:
                previous_contacts, _ = frazier.tube_working(self, slot)
                current_contacts = frazier_metal - held - tube_contact
            elif frazier_contact:
                previous_contacts = frazier.stationary_working(self, tool, params, slot)
                current_contacts = frazier.stationary_working(self, tool, params, end_pose)
            elif revised_contact:
                previous_contacts = set()
                current_contacts = set()
                for a,b,radius,part in envelopes(tool,params,previous,slot['quaternion']):
                    if part != 'shaft': previous_contacts.update(self.touched(a,b,radius))
                for a,b,radius,part in envelopes(tool,params,p,q):
                    if part != 'shaft': current_contacts.update(self.touched(a,b,radius))
                if flat_tip:
                    from .surgical_cusa_flat_tip import pose_contacts as flat_tip_pose_contacts
                    previous_contacts = flat_tip_pose_contacts(self, previous, slot['quaternion'])
                    current_contacts = flat_tip_pose_contacts(self, p, q)
            if current_contacts - previous_contacts:
                tip_pressed = admit_passive_working(self, 'WITHDRAWAL_PATH_BLOCKED', current_contacts - previous_contacts,
                                                    key, op, dt, params, travel_mm=tip_travel)
        tip_checks = [i for i in tip_cells if i not in compliant and i not in tube_contact and i not in blunt_standing
                      and (not self._operative or i not in held)]
        if tip_checks and not frazier_tube and not field_action and (not active and key not in self.state['holds'] or any(self.by_label[int(self.scene.labels.ravel()[i])]['material'] not in tool['materials'] for i in tip_checks if i not in special_contacts)):
            if op not in ('withdraw', 'release', 'deactivate', 'inspect', 'exchange'):
                blocking = (() if not injured else tip_checks if not active and key not in self.state['holds'] else
                            [i for i in tip_checks if i not in special_contacts and self.by_label[int(self.scene.labels.ravel()[i])]['material'] not in tool['materials']])
                tip_pressed = admit_passive_working(self, 'UNSUPPORTED_MATERIAL' if active else 'RETAINED_TISSUE_COLLISION',
                                                    blocking, key, op, dt, params, active=active, travel_mm=tip_travel)
        events = []
        shared_clock = surgical_clock.enabled(self)
        if shared_clock:
            events = surgical_clock.advance_instruments(self, key, op, p, q, active, dt, working_cells, eligible,
                **(world_clock.narrow_hands(self, key) if world_clock.FIELD in self.state else {}))
        elif active:
            events = self._effect(key, op, eligible, p, q, dt)
        if self._operative and not active and op in ('move', 'withdraw'):
            if shaft_pressed:
                events.append({'kind': '_passive_guard_contact', 'part': 'shaft'})
            if tip_pressed:
                events.append({'kind': '_passive_guard_contact', 'part': 'tip'})
            if cusa_effect_proximity:
                events.append({'kind': 'inactive_cusa_effect_proximity', 'slot': key})
        if self._operative and not active:
            events.extend(exposure.interact(self, key, op, p, q, False, dt, working_cells) or [])
        operative_specimen = self._operative and slot['instrument'] == 'tumor_forceps' and key in self.state['holds']
        if operative_specimen and params['jawOpeningMm'] > .5:
            raise ValueError('OPERATIVE_RELEASE_SPECIMEN_BEFORE_OPENING_JAWS')
        if self._operative and self.state['holds']:
            from .surgical_specimen_sweep import check as check_specimen
            for hand, hold in self.state['holds'].items():
                if hand != key and self.state['slots'][hand]['instrument'] == 'tumor_forceps':
                    check_specimen(self, hand, key, swept, hold['offset'])
        if key in self.state['holds']:
            self.occupancy()
        if key in self.state['holds'] and (op == 'move' or operative_specimen or self.state['holds'][key].get('kind') in ('bone-flap-v1', 'membrane-patch-v1')):
            from .surgical_effects import validate_hold_motion
            if not operative_specimen or op == 'move':
                self._validate_hold_motion(validate_hold_motion, key)
            hold = self.state['holds'][key]
            if v2 and 'target' in hold:
                from .surgical_deformation_v2 import set_target
                set_target(self, key, p)
            else:
                if self.state.get('toolMechanicsRevision') in (1, 2) and (rotation(q)*rotation(slot['quaternion']).inv()).magnitude() > 1e-8:
                    raise ValueError('FRAGMENT_ROTATION_UNSUPPORTED: translate the source-bound fragment')
                delta = self.scene.inverse[:3, :3] @ (p - finite(hold['origin'], 3))
                offset = (np.rint(delta).astype(int) + np.asarray(hold.get('baseOffset', [0,0,0]))).tolist()
                if operative_specimen:
                    if op != 'move' and offset != hold['offset']:
                        self._validate_hold_motion(validate_hold_motion, key)
                    check_specimen(self, key, key, swept, offset)
                if slot['instrument'] == 'bone_flap_holder':
                    from .surgical_bone_transport import check_sweep
                    check_sweep(self, key, offset, end_pose)
                if slot['instrument'] == 'membrane_forceps':
                    from .surgical_membrane_transport import check_sweep as check_membrane_sweep
                    check_membrane_sweep(self, key, offset, end_pose)
                hold['offset'] = offset
            self.occupancy()
        # A stationary active instrument shares the same clock and exposure.
        for other_key, other in self.state['slots'].items():
            if shared_clock or other_key == key or not other['active']: continue
            other_tool = self.tools[other['instrument']]
            other_cells = self.touched(other['position'], other['position'], self.parameters(other)['radiusMm'])
            if self.state.get('toolMechanicsRevision') in (1, 2) and other_tool['effect'] not in ('remove','suction','irrigate','probe'):
                contacts = set()
                for a,b,radius,part in envelopes(other_tool,self.parameters(other),other['position'],other['quaternion']):
                    if part != 'shaft': contacts.update(self.touched(a,b,radius))
                other_cells = sorted(contacts)
            other_eligible = [i for i in other_cells if self.by_label[int(self.scene.labels.ravel()[i])]['material'] in other_tool['materials']]
            compliant_other = vessel_rods.compliant_cells(self, other_cells) if vessel_rods.allows_tip_contact(
                self, other_key, 'apply') else set()
            if other['instrument'] == 'cusa' and cusa_v4.enabled(self):
                compliant_other = compliant_other | cusa_v4.spared_contacts(self, other_cells)
            if other_tool['materials'] and set(other_cells) - set(other_eligible) - compliant_other:
                injury.admit(self, 'OTHER_ACTIVE_TOOL_UNSUPPORTED_MATERIAL:' + other_key, set(other_cells) - set(other_eligible) - compliant_other,
                             other_key, 'apply', dt, self.parameters(other), active=True)
                other_eligible = [i for i in other_eligible if i not in set(self.state['removed'])]
            events.extend(self._effect(other_key, 'apply', [i for i in other_eligible if i not in compliant_other],
                                       np.asarray(other['position']), np.asarray(other['quaternion']), dt))
            if v2:
                from .surgical_vessels_v2 import contact
                contact(self, other_cells, dt, self.parameters(other)['forceN'])
        vessels = [i for i in working_cells if self.by_label[int(self.scene.labels.ravel()[i])]['material'] == 'vessel']
        if not shared_clock:
            self.state['vesselEncounters'] = sorted(set(self.state['vesselEncounters']) | set(vessels))
            for i in working_cells:
                material = self.by_label[int(self.scene.labels.ravel()[i])]['material']
                self.state['materialExposure'][material] = self.state['materialExposure'].get(material, 0.) + dt
        contact_cells = set(working_cells) if tool['effect'] in ('elevate', 'dissect') else set()
        from .surgical_retractor_runtime import is_surface_slot
        for hold_key,hold in self.state['holds'].items():
            if not is_surface_slot(self,hold_key):contact_cells.update(hold['cells'])
        contact_cells.difference_update(self.state['removed'])
        for cell in contact_cells if not shared_clock else ():
            k = str(cell); self.state['contact'][k] = self.state['contact'].get(k, 0.) + dt
        if frazier_tube:
            if op == 'exchange':
                slot.pop('frazierTubeMotionV1', None)
            else:
                frazier.remember_motion(slot, end_pose)
        slot.update(position=p.tolist(), quaternion=q.tolist())
        if op not in ('place', 'exchange', 'release', 'inspect', 'deactivate'): slot['inserted'] = True
        self.state['elapsedSeconds'] += dt
        self.state['travelMm'] += float(np.linalg.norm(p - previous))
        if world_clock.FIELD in self.state:
            # Stepping revision 2: heat on this substep's dt, passive physics on the world clock.
            return world_clock.close_substep(self, key, dt, events, injury_events if injured else None,
                                             active_hand=key if active else None)
        if self.__dict__.get('_brain_shift') is not None:
            from .surgical_brain_shift import advance as advance_brain_shift
            events.extend(advance_brain_shift(self))
        from .surgical_effects import tick_fields
        if v2:
            from . import surgical_deformation_v2 as brain
            from . import surgical_vessels_v2 as vessel
            # Force is an explicit proxy, never inferred from a segmentation.
            if not shared_clock: vessel.contact(self, vessels, dt, params['forceN'] if active else 0.)
            if guarded_wall:
                wall_topology = vessel_rods.check_wall_topology(self, wall_topology)
            if previous_vessel_tool_rotation is None:
                brain.tick(self, dt)
            else:
                turn = (rotation(q) * previous_vessel_tool_rotation.inv()).as_rotvec()
                travel = p - previous
                tool_motion = {key: (p, travel / dt, turn / dt)}
                sample_clock = (self._vessel_tool_clock is not None and fixed_passive_dissector
                                and self.state.get('toolMechanicsRevision') != 2)
                if sample_clock and self._vessel_tool_clock == vessel_rods.AXIAL_TOOL_CONTACT_CLOCK_POLICY:
                    sample_clock = (np.linalg.norm(turn) <= 1e-12
                                    and np.linalg.norm(travel - np.dot(travel, axis) * axis) <= 1e-6)
                if sample_clock:
                    brain.tick(self, dt, vessel_tool_motion=tool_motion, vessel_tool_clock_hand=key)
                else:
                    brain.tick(self, dt, vessel_tool_motion=tool_motion)
            if suction_traction.enabled(self):
                events.extend(suction_traction.after_tick(self, key))
            if vessel_rods.working_axis_constraint_enabled(self):
                vessel_rods.require_working_axes_clear(self)
            elif compliant:
                vessel_rods.check_working_axis(self, key, op)
            self.occupancy()
            # Coupled tissue moves after the ordinary swept-tool check.
            # Recheck every physical shaft against the updated occupancy so a
            # patch cannot enter a stationary instrument on the last substep.
            # Match the existing per-hand exemption for its own held cells.
            if self.state.get('deformation'):
                removed_before_shafts = len(self.state['removed'])
                for shaft_key, shaft_slot in self.state['slots'].items():
                    own_held = self._shaft_held_cells(shaft_key)
                    shaft_tool = self.tools[shaft_slot['instrument']]
                    for a, b, radius, part in envelopes(shaft_tool, self.parameters(shaft_slot),
                            shaft_slot['position'], shaft_slot['quaternion']):
                        pressed = set(self.touched(a, b, radius))-own_held if part == 'shaft' else ()
                        if pressed:
                            injury.admit(self, 'POST_DEFORMATION_SHAFT_COLLISION:'+shaft_key, pressed,
                                         shaft_key, 'inspect', dt, self.parameters(shaft_slot))
                if len(self.state['removed']) != removed_before_shafts:
                    events.extend(suction_traction.reconcile_late_removal(self))
            drill.end_step(self, dt)
            bipolar_heat.end_step(self, dt)
            vessel.tick(self, dt)
            if guarded_wall:
                vessel_rods.check_wall_topology(self, wall_topology)
        # A coupled field or the other hand can approach a parked flap too.
        for hold_key, hold in self.state['holds'].items():
            if hold.get('kind') == 'bone-flap-v1':
                from .surgical_bone_transport import check_sweep
                check_sweep(self, hold_key, hold['offset'], self.state['slots'][hold_key])
        if self._cranial_access is not None:
            from .surgical_bone_transport import check_detached
            check_detached(self)
        tick_fields(self, dt)
        if self._cranial_stages is not None:
            from .surgical_membrane_transport import check_sweep as check_membrane_sweep, check_detached as check_membrane_detached
            from .surgical_cranial_stages import validate_effects
            for hold_key, hold in self.state['holds'].items():
                if hold.get('kind') == 'membrane-patch-v1':
                    check_membrane_sweep(self, hold_key, hold['offset'], self.state['slots'][hold_key])
            check_membrane_detached(self)
            validate_effects(self)
        if injured:
            # Surface this substep's recorded injury with the action events.
            events.extend(copy.deepcopy(self.state['injuryV1']['events'][injury_events:]))
            self.__dict__.pop('_injury_seen', None)
        return events

    def _validate_hold_motion(self, validate, key):
        """Guarded mode refuses a pull against an intact attachment; injury mode avulses it."""
        try:
            validate(self, key)
        except ValueError as error:
            injury.avulse(self, str(error), key)
            validate(self, key)

    def _effect(self, key, op, cells, p, q, dt):
        slot = self.state['slots'][key]; tool = self.tools[slot['instrument']]
        if tool['effect'] == 'navigate':
            from .surgical_navigation import read_pointer
            return read_pointer(self, key, p, q)
        if self._operative:
            from .surgical_operative_exposure import interact
            handled = interact(self, key, op, p, q, True, dt, cells)
            if handled is not None:
                return handled
        if slot['instrument'] == 'frazier_suction' and suction_traction.enabled(self):
            return suction_traction.apply(self, key, op, cells, p, q, dt)
        if tool['effect'] == 'remove':
            if slot['instrument'] == 'cusa' and cusa_v4.enabled(self):
                if removal_field.revision(self) == removal_field.REVISION_2:
                    # The flat tip law takes its zone from the pose; no ball contacts are formed.
                    return cusa_v4.apply(self, [], dt, self.parameters(slot), position=p, key=key, quaternion=q)
                contacts = self.touched(p, p, self.parameters(slot)['radiusMm'])
                return cusa_v4.apply(self, contacts, dt, self.parameters(slot), position=p, key=key)
            if slot['instrument'] == 'cusa' and cusa_profile(self) is not None:
                from .surgical_cusa_v3 import apply
                contacts = self.touched(p, p, self.parameters(slot)['radiusMm'])
                return apply(self, contacts, dt, self.parameters(slot), position=p)
            if slot['instrument'] == 'cranial_drill' and self.scene.properties.get('tissuePhysicsV2'):
                from .surgical_drilling_v2 import apply
                events, _, _ = apply(self, cells, dt, self.parameters(slot), cool=False)
                return events
            new = set(cells) - set(self.state['removed'])
            self.state['removed'] = sorted(set(self.state['removed']) | new)
            if slot['instrument'] == 'cranial_drill':
                for i in new: self.state['debris'][str(i)] = self.state['debris'].get(str(i), 0.) + self.scene.voxel_mm3
                self.state['debrisMm3'] = sum(self.state['debris'].values())
                # Preserve v1 replay interpretation for earlier scenes. The
                # explicit material profile enables updated bone connectivity.
                if new and (self.scene.properties.get('tissuePhysics') or self._cranial_access is not None):
                    self.state['boneTopologyDirty'] = True
            return [{'kind': 'removal', 'cells': len(new), 'volumeMm3': len(new) * self.scene.voxel_mm3}] if new else []
        if tool['effect'] == 'retract':
            if not cells and key not in self.state['holds']: return []
            if key not in self.state['holds']:
                if self.scene.properties.get('tissuePhysicsV2'):
                    from .surgical_deformation_v2 import begin_hold
                    begin_hold(self, key, cells, p)
                    return [{'kind': 'coupled_hold_created', 'cells': len(cells)}]
                self.state['holds'][key] = {'cells': cells, 'origin': p.tolist(), 'offset': [0, 0, 0]}
                return [{'kind': 'hold_created', 'cells': len(cells)}]
            return []
        from .surgical_effects import apply_effect
        return apply_effect(self, key, op, cells, p, q, dt)

    def metrics(self):
        prepared_removed = frozenset()
        if 'preparedExposureV1' in self.scene.properties:
            from .surgical_operative_exposure import prepared_removed_cells
            prepared_removed = prepared_removed_cells(self.scene)
        if self.__dict__.get('_resident') is not None and not prepared_removed:
            from .surgical_native_engine import sync
            if sync(self, 'metrics'):
                return native_backend._module.simulation_data(self.__dict__['_resident'], 'metrics')
        from .surgical_physics import physics_metrics
        from .surgical_physics_v2 import metrics as v2_metrics
        # Injury mode: lacerated cells stay removed (cavity) but earn no treatment credit.
        lacerated, injury_share = injury.removal_share(self) if 'injuryV1' in self.state else (frozenset(), {})
        by_label, target = _removal_volumes(self, lacerated, prepared_removed)
        from .surgical_cusa_v3 import metrics as cusa_metrics
        from .surgical_vessel_bleeding import metrics as bleeding_metrics
        sim_count = (sum(1 for c in self.state['removed'] if c not in prepared_removed)
                     if prepared_removed else len(self.state['removed']))
        prep_share = {'preparationRemovedMm3': len(prepared_removed) * self.scene.voxel_mm3} if prepared_removed else {}
        return {**physics_metrics(self), **v2_metrics(self), **(cusa_metrics(self) if 'cusaV3' in self.state else {}), **(bleeding_metrics(self) if 'vesselBleedingV1' in self.state else {}),
                **(cusa_v4.metrics(self) if cusa_v4.PROPERTY in self.state else {}),
                **(suction_traction.metrics(self) if suction_traction.PROPERTY in self.state else {}), 'removedByLabelMm3': by_label, 'targetRemovedMm3': target,
                'nonTargetRemovedMm3': sim_count * self.scene.voxel_mm3 - target - injury_share.get('injuryLaceratedTargetMm3', 0.),
                **prep_share, **injury_share,
                'elapsedSeconds': self.state['elapsedSeconds'], 'travelMm': self.state['travelMm'],
                'contactCellSeconds': sum(self.state['contact'].values()), 'debrisMm3': self.state['debrisMm3'],
                'fluidAddedMm3': self.state['fluidAddedMm3'], 'fluidRemovedMm3': self.state['fluidRemovedMm3'],
                'debrisRemovedMm3': self.state.get('debrisRemovedMm3', 0.), 'debrisEscapedMm3': self.state.get('debrisEscapedMm3', 0.),
                'fluidPresentMm3': sum(self.state['fluid'].values()) + sum(s.get('reservoirMm3', 0.) for s in self.state['sources']),
                'fluidEscapedMm3': self.state['fluidEscapedMm3'],
                'thermalExposure': sum(self.state['thermal'].values()),
                'vesselEncounters': len(self.state['vesselEncounters']),
                'exposureByMaterialCellSeconds': copy.deepcopy(self.state['materialExposure']),
                'unknownStimulationSites': sum(o.get('result') == 'unknown' for o in self.state['observations']),
                'collisions': sum(h['status'] == 'partial' and h.get('reason') != 'TISSUE_ASPIRATION_IN_PROGRESS' and (not self.scene.properties.get('tissuePhysicsV2') or h.get('reason') != 'BONE_CUTTING_IN_PROGRESS') for h in self.history),
                'unknownMaterialCells': int(sum(np.count_nonzero(self.scene.labels == r['id']) for r in self.scene.regions if r['material'] == 'unknown')),
                **(injury.metrics(self) if self.__dict__.get('_injury') is not None else {}),
                **(self._scenario_metrics() if self.__dict__.get('_brain_shift') is not None
                   or self.__dict__.get('_navigation') is not None else {})}

    def _scenario_metrics(self):
        result = {}
        if self.__dict__.get('_brain_shift') is not None:
            from .surgical_brain_shift import metrics as brain_shift_metrics
            result.update(brain_shift_metrics(self))
        if self.__dict__.get('_navigation') is not None:
            from .surgical_navigation import metrics as navigation_metrics
            result.update(navigation_metrics(self))
        return result

    def tool_geometry(self, slot):
        """What is drawn of the instrument in one hand: its contact capsules and, where they apply, the flat CUSA tube and the sucker mouth."""
        found = {}
        if self.state.get('toolMechanicsRevision') in (1, 2) or vessel_rods.working_axis_constraint_enabled(self):
            from .surgical_motion import envelopes
            found['contactGeometry'] = [{'a': a.tolist(), 'b': b.tolist(), 'radiusMm': radius, 'part': part}
                for a, b, radius, part in envelopes(self.tools[slot['instrument']], self.parameters(slot), [0.,0.,0.], [0.,0.,0.,1.])]
            if (slot['instrument'] == 'cusa' and removal_field.revision(self) == removal_field.REVISION_2
                    and cusa_v4.enabled(self)):
                from .surgical_cusa_flat_tip import descriptor as flat_tip_descriptor
                found['cusaTip'] = flat_tip_descriptor(self, self.parameters(slot))
        if suction_traction.acquisition_enabled(self, slot):
            found['suctionMouthGeometry'] = suction_traction.mouth_descriptor()
        return found

    def observe(self, *, _state_id=None, _omit_fields=(), _metrics=None):
        """The public observation. ``_omit_fields`` (``observations``, ``protection``) and ``_metrics`` (this
        exact state's ``metrics()``, already computed by the caller) serve the live view delta only."""
        from .surgical_position import describe_position
        slots = copy.deepcopy(self.state['slots'])
        for slot in slots.values():
            slot.update(self.tool_geometry(slot))
        physics = None if 'physics' in _omit_fields else self._physics_view()
        cranial = {}
        if self._cranial_access is not None:
            from .surgical_bone_transport import describe
            cranial['craniotomy'] = describe(self)
        if self._operative:
            if 'operativeExposureV1' not in _omit_fields:
                cranial['operativeExposureV1'] = self._operative_exposure_view()
            if 'resectionAssessmentV1' in self.state:
                cranial['resectionAssessmentV1'] = copy.deepcopy(self.state['resectionAssessmentV1'])
            if 'closureReadinessV1' in self.state:
                cranial['closureReadinessV1'] = copy.deepcopy(self.state['closureReadinessV1'])
        if self._cranial_stages is not None:
            from .surgical_cranial_stages import stage_readiness
            cranial['cranialStages'] = stage_readiness(self)
        return {'schema': SCHEMA, 'stateId': self.state_id if _state_id is None else _state_id, 'slots': slots,
                **cranial,
                **({'physicalClock': surgical_clock.descriptor()} if surgical_clock.enabled(self) else {}),
                **({'toolMechanicsRevision': self.state['toolMechanicsRevision']} if 'toolMechanicsRevision' in self.state else {}),
                **({'patientPosition': copy.deepcopy(self.state['patientPosition']), 'positionEffects': describe_position(self.state['patientPosition'])} if 'patientPosition' in self.state else {}),
                **({} if 'protection' in _omit_fields else {'protection': self.guard_report()}),
                **({} if physics is None else {'physics': physics}),
                'metrics': self.metrics() if _metrics is None else _metrics,
                **({} if 'observations' in _omit_fields else {'observations': copy.deepcopy(self.state['observations'])}),
                'unknowns': ['unmapped anatomy', 'uncalibrated mechanics', 'clinical outcomes unknown']}

    def view(self, *, _state_id=None, include_history=True, _omit_fields=(), _include_operator=True, _metrics=None):
        """The public view. ``_omit_fields`` (any of ``_view_omit_fields``) leaves those fields out without
        building them; the result is otherwise the same dict, field for field. ``_metrics`` is this exact
        state's ``metrics()`` when the caller already has it. Both serve display adapters (recorded frames,
        the live view delta of surgical_view_delta), which hold the omitted values themselves."""
        planar_view = {}
        if 'planarBladeManeuverV1' in self.scene.properties:
            from .surgical_planar_maneuver import view as describe_planar_maneuver
            planar_view['planarBladeManeuver'] = describe_planar_maneuver(self)
        omitted = frozenset(_omit_fields)
        if omitted - self._view_omit_fields:
            raise ValueError('Unsupported display field omission')
        identity = self.state_id if _state_id is None else _state_id
        operator_view = {}
        if 'fieldCompositionV1' in self.state:
            from .surgical_field_composition import view as field_composition_view
            operator_view.update(field_composition_view(self, identity))
            if self.state['fluid']:
                from .surgical_field_film import view as field_film_view
                operator_view.update(field_film_view(self, identity))
        if self._operative and 'patientPosition' in self.state and 'displayFieldPoolsV1' not in omitted:
            # Display only (displayFieldPoolsV1): gravity and free-surface levels from the whole fluid
            # inventory, cached per state; not an operator observation and no state is written.
            from .surgical_field_pools import view as field_pools_view
            operator_view.update(field_pools_view(self, identity))
        if _include_operator and self._operative and ('lastSurfaceFluidInspection' in self.state or 'resectionAssessmentV1' in self.state or
                ('hostRehearsalV1' in self.scene.properties and
                 self.scene.properties.get('functionalMappingV1', {}).get('responseMode') == 'anatomy-only')):
            from .surgical_operator_observation import project
            operator_view['operatorObservationV1'] = project(self, identity)
        moved = []
        if 'moved' not in omitted:
            removed = set(self.state['removed'])
            for hold in [*self.state['holds'].values(), *self.state.get('detachedFragments', [])]:
                if not any(hold['offset']): continue
                for i in hold['cells']:
                    if i in removed: continue
                    target = np.asarray(np.unravel_index(i, self.scene.shape)) + hold['offset']
                    moved.append([i, int(np.ravel_multi_index(target, self.scene.shape))])
            if 'deformation' in self.state:
                from .surgical_physics_v2 import raster
                # A scenario brain shift is described compactly below, not per cell.
                moved.extend(raster(self, brain_shift=False))
            if self._operative:
                from . import surgical_operative_exposure as exposure
                moved.extend([int(a), int(b)] for a, b in exposure.moved(self))
        from .surgical_exposure_geometry import local_deformation
        from .surgical_sequence_outcomes import original_target_residual_mm3
        from .surgical_vessel_bleeding import view as bleeding_view
        from .surgical_vessel_lumen import view as lumen_view
        if 'sourcePialBoundaryV1' in self.state:
            if 'sourcePialBoundaryV1' not in omitted:
                from .surgical_pial_boundary import view as pial_view
                operator_view['sourcePialBoundaryV1'] = pial_view(self)
            if self._operative and cusa_v4.enabled(self):
                from .surgical_cusa_inactive_contact import FIELD, supported as cusa_passive_supported
                if cusa_passive_supported(self):
                    operator_view['cusaPassiveContactModel'] = {'revision': self.state.get(FIELD, 0)}
        if removal_field.material_boundary(self) is not None and 'materialBoundaryV1' not in omitted:
            from .surgical_material_boundary import view as material_boundary_view
            operator_view['materialBoundaryV1'] = material_boundary_view(self)
        # The declarations of the opt-in embedded vessel rods and tensioned membranes, read from state (omitted when
        # neither model is declared, so other views are unchanged).
        declared_models = {name: copy.deepcopy(self.state[name]['declaration'])
                           for name in ('embeddedVesselsV1', 'membranesV1')
                           if isinstance(self.state.get(name), dict) and 'declaration' in self.state[name]}
        if declared_models and 'declaredModelsV1' not in omitted:
            operator_view['declaredModelsV1'] = declared_models
        if 'tissueMechanicsV3' in self.state and 'cutBoundaryTransportV1' not in omitted:
            from .surgical_tissue_mechanics_v3 import CUT_BOUNDARY_FIELD, cut_boundary_transport_view
            transport_view = cut_boundary_transport_view(self)
            if transport_view is not None:
                operator_view[CUT_BOUNDARY_FIELD] = transport_view
        keep = lambda name: name not in omitted
        observe_omitted = omitted & _OBSERVE_OMIT_FIELDS
        observed = (self.observe(_state_id=identity) if not observe_omitted and _metrics is None else
                    self.observe(_state_id=identity, _omit_fields=observe_omitted, _metrics=_metrics))
        return {**observed, **operator_view,
                **({'scene': self.scene.descriptor()} if keep('scene') else {}),
                **({'catalog': catalog(operative=self._operative_tool_revision) if self._operative else catalog()} if keep('catalog') else {}),
                **({'originalTargetResidualMm3': original_target_residual_mm3(self)} if keep('originalTargetResidualMm3') else {}),
                'geometryRevision': identity,
                **({'removed': self.state['removed'][:]} if keep('removed') else {}),
                **({'moved': moved} if keep('moved') else {}),
                **({'cuts': copy.deepcopy(self.state['cuts'])} if keep('cuts') else {}),
                **({'holds': copy.deepcopy(self.state['holds'])} if keep('holds') else {}),
                **({'contact': list(map(int, self.state['contact']))} if keep('contact') else {}),
                **({'thermal': copy.deepcopy(self.state['thermal'])} if keep('thermal') else {}),
                **({'vesselBleedingV1': bleeding_view(self)} if 'vesselBleedingV1' in self.state else {}),
                **({'vesselLumenV1': lumen_view(self)} if 'vesselLumenV1' in self.state and keep('vesselLumenV1') else {}),
                **({'fluid': copy.deepcopy(self.state['fluid'])} if keep('fluid') else {}),
                'history': _detached(self.history) if include_history else [],
                **{name: _copy_engine_data(local_deformation(self) if name == 'deformation' else self.state.get(name))
                    for name in ('cutEdges', 'separatedAttachments',
                    'transectedEdges', 'flapComponents', 'debris', 'sources', 'meshCutEdges', 'meshSeams',
                    'vesselConnections', 'vesselWounds', 'deformation', 'deformationModel', 'drillingV2', 'vesselsV2') if name not in omitted},
                **({'vascularGraphV1': copy.deepcopy(self.state['vascularGraphV1'])} if 'vascularGraphV1' in self.state and keep('vascularGraphV1') else {}),
                **({vessel_rods.FIELD: vessel_rods.view(self)} if vessel_rods.enabled(self) else {}),
                **({'bipolarThermalV1': copy.deepcopy(self.state['bipolarThermalV1'])} if 'bipolarThermalV1' in self.state and keep('bipolarThermalV1') else {}),
                **({'cusaV3': copy.deepcopy(self.state['cusaV3'])} if 'cusaV3' in self.state and keep('cusaV3') else {}),
                **{name: copy.deepcopy(removal_field.cusa_for_export(self.state[name]))
                   for name in _REFERENCE_INSTRUMENT_PROPERTIES if name in self.state and keep(name)},
                **(self._scenario_view() if keep('brainShiftV1') else self._scenario_view_without_brain_shift()),
                **planar_view}

    def _physics_view(self):
        """The view's ``physics`` descriptor (``observe``)."""
        from .surgical_physics import physics_descriptor
        if self.scene.properties.get('tissuePhysicsV2'):
            from .surgical_physics_v2 import descriptor as physics_descriptor
        physics = physics_descriptor(self)
        if 'cusaV3' in self.state:
            from .surgical_cusa_v3 import descriptor
            physics['cusaV3'] = descriptor(self)
        for module in (cusa_v4, suction_traction):
            if module.PROPERTY in self.state:
                physics[module.PROPERTY] = module.descriptor(self)
        return physics

    def _operative_exposure_view(self):
        """The view's ``operativeExposureV1`` summary (``observe``, operative engines only)."""
        from .surgical_operative_exposure import summary
        result = summary(self)
        if hasattr(self, '_bone_rest'):
            from .surgical_bone_rest import public_view
            result['boneRest'] = public_view(self)
        return result

    def _scenario_view_without_brain_shift(self):
        """``_scenario_view`` less ``brainShiftV1``, which is not built (the live view delta holds it)."""
        if self.__dict__.get('_navigation') is None:
            return {}
        from .surgical_navigation import view as navigation_view
        return {'navigationV1': navigation_view(self)}

    def _scenario_view(self):
        result = {}
        if self.__dict__.get('_brain_shift') is not None:
            from .surgical_brain_shift import view as brain_shift_view
            result['brainShiftV1'] = brain_shift_view(self)
        if self.__dict__.get('_navigation') is not None:
            from .surgical_navigation import view as navigation_view
            result['navigationV1'] = navigation_view(self)
        return result

    def _historical_guard_partials(self):
        # Cache restorers hydrate verified history directly; derive the legacy
        # indices from that causal history as well as canonical full replay.
        return self._legacy_guard_partial_actions | frozenset(i for i, row in enumerate(self.history)
            if row.get('status') == 'partial' and str(row.get('reason', '')).split(':', 1)[0] == 'PROTECTED_STRUCTURE')

    def snapshot(self):
        if self.__dict__.get('_resident') is not None:
            from .surgical_native_engine import sync
            if sync(self):
                return native_backend._module.simulation_data(self.__dict__['_resident'], 'snapshot')
        legacy = self._historical_guard_partials()
        # One digest serves both fields; nothing changes the state in between.
        state_id = self.state_id
        return {'schema': SCHEMA, 'sceneId': self.scene.identity, 'actions': _detached(self.actions), 'stateId': state_id,
                **({'procedurePolicy': copy.deepcopy(self._procedure_policy)} if self._procedure_policy is not None else {}),
                **({'hardConstraintPolicy': 'atomic-protection-v1',
                    **({'legacyGuardPartialActions': sorted(legacy)} if legacy else {})}
                   if self._protected_ids else {}),
                **({'protectionContract': copy.deepcopy(self._protection_contract)} if self._protection_contract else {}),
                **({'cranialStagesContract': self._cranial_stages.as_dict()} if self._cranial_stages is not None else {}),
                **({'provisional': copy.deepcopy(self.__dict__['_provisional'])} if '_provisional' in self.__dict__ else {}),
                'checkpoint': {'position': len(self.actions), 'stateId': state_id,
                               'state': _detached(removal_field.state_for_export(self.state))}}

    @classmethod
    def restore(cls, scene, record, *, check=None, use_cache=False, force_verify=False, verified_cache=None, on_boundary=None,
                progress=None, require_warm=None, provisional=False, continue_capture=False, observe=None):
        """Replay a saved snapshot from its intact start, or admit a signed local cache entry.

        ``progress(done, total)`` is called after each replayed action. It only
        reports; it cannot alter, skip or reorder any verification step.

        With ``use_cache``: ``require_warm`` (default: environment
        RESSECTIONLAB_REQUIRE_WARM_OPEN=1 unless RESSECTIONLAB_ALLOW_COLD_REPLAY=1)
        raises ``CACHE_MISS`` with the cache's reason instead of replaying;
        ``provisional`` admits an authenticated entry of a different
        implementation, labelled provisional and never published;
        ``continue_capture`` keeps capturing this engine's later steps so a
        saved checkpoint can be published (``surgical_verified_cache.publish_live``).
        ``observe(engine, position)`` is called after each replayed step has been
        captured; it reads only (for dumps and timing) and must not change the engine.
        """
        if check is not None: check()
        if record['schema'] != SCHEMA or record['sceneId'] != scene.identity: raise ValueError('Saved scene or engine version differs')
        from .surgical_procedure_policy import PROPERTY as PROCEDURE_PROPERTY, procedure_admission
        if PROCEDURE_PROPERTY in scene.properties:
            admission = procedure_admission(scene)
            expected = {'schema': admission.get('schema'), 'policyId': admission['policyId'], 'policyHash': admission['policyHash']}
            if not admission['available'] or record.get('procedurePolicy') != expected:
                raise ValueError('PROCEDURE_SNAPSHOT_INCOMPATIBLE: exact versioned procedure binding required')
            if record.get('hardConstraintPolicy') != 'atomic-protection-v1' or record.get('legacyGuardPartialActions'):
                raise ValueError('PROCEDURE_SNAPSHOT_INCOMPATIBLE: historical partial protection is not admitted')
        elif 'procedurePolicy' in record:
            raise ValueError('PROCEDURE_SNAPSHOT_INCOMPATIBLE: source scene has no procedure policy')
        # Boundary observers need the intact state and every causal step, even when a verified endpoint is cached.
        cache = None
        if use_cache and on_boundary is None and 'cranialStagesContract' not in record:
            from .surgical_verified_cache import VerifiedSurgicalCache
            scene.require_cache_source()
            cache = verified_cache if verified_cache is not None else VerifiedSurgicalCache()
            if require_warm is None:
                import os
                require_warm = (os.environ.get('RESSECTIONLAB_REQUIRE_WARM_OPEN') == '1'
                                and os.environ.get('RESSECTIONLAB_ALLOW_COLD_REPLAY') != '1')
            if not force_verify:
                cached = cache.restore(cls, scene, record, check=check, provisional=provisional,
                                       continue_capture=continue_capture)
                if cached is not None:
                    return cached
                if require_warm:
                    import json as _json
                    raise ValueError('CACHE_MISS: ' + _json.dumps(cache.last_miss, sort_keys=True, default=str))
        elif require_warm:
            raise ValueError('CACHE_MISS: ' + ('{"reason": "cache-not-admitted-for-this-open"}'))
        options = {}
        if 'protectionContract' in record:
            from .surgical_rl_protection import restore_protection_contract
            protection, config = restore_protection_contract(scene, record['protectionContract'])
            options = {'protection': protection, 'guard_config': config}
        if 'cranialStagesContract' in record:
            options['cranial_stages'] = record['cranialStagesContract']
        result = cls(scene, **options)
        legacy = record.get('legacyGuardPartialActions', [])
        if (type(legacy) is not list or any(type(i) is not int or not 0 <= i < len(record['actions']) for i in legacy)
                or record.get('hardConstraintPolicy') not in (None, 'atomic-protection-v1')):
            raise ValueError('Invalid saved hard constraint policy')
        legacy = set(legacy)
        historical = 'hardConstraintPolicy' not in record
        stored = result._recorded_surface_green(record, check=check)
        result._select_recorded_jaw_type(record, check)
        if on_boundary is not None:
            on_boundary(result)
        writer = cache._begin_replay(result, record) if cache is not None else None
        total = len(record['actions'])
        # Callbacks into foreign code (on_boundary, observe) may touch the state between steps: no sole writer then.
        scope = replaying() if on_boundary is None and observe is None else contextlib.nullcontext()
        try:
            scope.__enter__()
            if writer is not None:
                writer.capture(result, check)
            if progress is not None:
                progress(0, total)
            for index, action in enumerate(record['actions']):
                if check is not None: check()
                result._restoring_legacy_guard_partial = historical or index in legacy
                try:
                    outcome = result._step_recorded(action, stored_surface_green=stored, check=check)
                finally:
                    result.__dict__.pop('_restoring_legacy_guard_partial', None)
                if outcome['status'] == 'rejected': raise ValueError('Saved action no longer replays')
                if outcome['status'] == 'partial' and outcome.get('reasonCode') == 'PROTECTED_STRUCTURE':
                    result._legacy_guard_partial_actions = result._legacy_guard_partial_actions | {index}
                if check is not None: check()
                if on_boundary is not None:
                    on_boundary(result)
                if writer is not None:
                    # The step's own id of this state; nothing changed it since.
                    writer.capture(result, check, state_id=outcome['stateId'])
                if observe is not None:
                    observe(result, index + 1)
                if progress is not None:
                    progress(index + 1, total)
            if result.state_id != record['stateId']: raise ValueError('Replay state identity differs')
            checkpoint = record.get('checkpoint')
            if checkpoint is not None and (checkpoint.get('position') != len(result.actions) or checkpoint.get('stateId') != result.state_id or semantic_digest(checkpoint.get('state')) != semantic_digest(result.state)):
                raise ValueError('Checkpoint differs from verified replay')
            if check is not None: check()
            if writer is not None:
                writer.publish(result, record, check, keep=continue_capture)
                if continue_capture and not writer.closed:
                    writer.follow(result)
                    writer = None  # It now follows the live engine.
        finally:
            scope.__exit__(None, None, None)
            if writer is not None:
                writer.abort()
        return result

    def branch(self, position, *, check=None, progress=None):
        if type(position) is not int or not 0 <= position <= len(self.actions): raise ValueError('Invalid history position')
        result = self.fresh()
        legacy = self._historical_guard_partials()
        stored = self._stores_surface_green(self.state)
        with replaying():
            for action in self.actions[:position]:
                if progress is not None: progress(len(result.actions), position)
                if check is not None: check()
                result._restoring_legacy_guard_partial = len(result.actions) in legacy
                try:
                    result._step_recorded(action, stored_surface_green=stored, check=check)
                finally:
                    result.__dict__.pop('_restoring_legacy_guard_partial', None)
                if len(result.actions)-1 in legacy:
                    result._legacy_guard_partial_actions = result._legacy_guard_partial_actions | {len(result.actions)-1}
        if check is not None: check()
        return result


# Definition-time original: a replaced pair_conflict always runs unscreened.
from .surgical_motion import pair_conflict as _PAIR_CONFLICT

# Definition-time originals for the drill's local pure-query fast path. Looking
# up both sides on SurgicalEngine later would incorrectly admit a class patch.
from . import geometry as _drill_contact_geometry
from . import surgical_geometry_cache as _drill_contact_cache
from .surgical_occupancy import MaterialOccupancy as _DrillContactOccupancy

_DRILL_CONTACT_QUERY_ORIGINALS = (
    SurgicalEngine, SurgicalEngine.__getattribute__,
    tuple((name, method, method.__code__, method.__defaults__, method.__kwdefaults__)
          for name in ('touched', 'cells', 'cells_many', 'touched_many', 'occupancy')
          for method in (getattr(SurgicalEngine, name),)),
    tuple((cls, cls.__getattribute__, tuple((name, vars(cls)[name]) for name in names)) for cls, names in (
        (_drill_contact_cache.SurgicalCellCoverCache, ('query', 'query_many', '_query_values',
            '_implementation_key', '_validate_frame', '_remember', '_frame_identity', '_candidate_grid')),
        (GeometryScene, ('world_to_voxel', 'voxel_to_world', 'shape')),
        (_DrillContactOccupancy, ('material_ids', '__getitem__')))),
    tuple((namespace, name, function, function.__code__, function.__defaults__,
           None if function.__kwdefaults__ is None else tuple(function.__kwdefaults__.items()))
          for namespace, names in (
              (globals(), ('capsule_voxel_indices',)),
              (vars(_drill_contact_geometry), ('capsule_voxel_indices', 'capsule_voxel_indices_batch',
                  '_capsule_voxel_indices_reference', '_native_capsule_supported', '_vector', '_immutable',
                  'point_segment_distances', '_segment_cell_distances', '_capsule_candidate_grid')),
              (vars(_drill_contact_cache), ('immutable_array', '_function_identity')),
              (vars(_drill_contact_cache.SurgicalCellCoverCache), ('query', 'query_many', '_query_values',
                  '_implementation_key', '_validate_frame', '_remember', '_frame_identity', '_candidate_grid')),
              (vars(GeometryScene), ('world_to_voxel', 'voxel_to_world')),
              ({'shape': GeometryScene.shape.fget}, ('shape',)),
              (vars(_DrillContactOccupancy), ('material_ids', '__getitem__')))
          for name in names for function in (namespace[name],)))

# Definition-time identities keep patched/instance methods on the public hook
# path, as well as every subclass. No public clone or extension contract changes.
_PREVIEW_NATIVE_METHODS = tuple((name, getattr(SurgicalEngine, name)) for name in
    ('step', 'clone', '_transition_clone', 'metrics', 'view'))

_GRAPH_TRANSITION_METHODS = tuple((name, method, method.__code__)
    for name in ('_execute', '_substep', '_physical_substep', '_physical_substep_reference', '_effect',
                 'parameters', 'touched', 'touched_many', 'cells', 'cells_many', 'occupancy')
    for method in (getattr(SurgicalEngine, name),))


def _stock_graph_transition(engine):
    # Extensions can execute code between hydraulic helpers. Such transitions
    # retain each helper's original source verification point.
    return type(engine) is SurgicalEngine and all(
        name not in engine.__dict__ and getattr(SurgicalEngine, name) is method and method.__code__ is code
        for name, method, code in _GRAPH_TRANSITION_METHODS)
