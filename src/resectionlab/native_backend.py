"""Fixed numerical backend selection; compilation happens only during installation.

Auto falls back when the extension is absent or the geometry dispatcher identifies
an unsupported configuration. A present but invalid extension is always an error.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import sys
import sysconfig
import threading
from contextlib import contextmanager
import numpy as np
from types import BuiltinFunctionType, CodeType, FunctionType, WrapperDescriptorType

_ENVIRONMENT = 'RESSECTIONLAB_NUMERICAL_BACKEND'
_MODULE_NAME = 'resectionlab._geometry_cpp'
MAX_PRIMITIVES = 32768
MAX_BATCH_ITEMS = 64
MAX_ENGINE_COPY_ITEMS = 262144
MAX_ENGINE_COPY_DEPTH = 64
_WALL_SWEEP_VERSIONS = (1, 2)
_WALL_SWEEP_ENTRY_POINTS = ('make_wall_sweep', 'wall_sweep_clear')


class NativeUnavailableError(RuntimeError):
    pass


class NativeIntegrityError(RuntimeError):
    pass


class NativeUnsupportedError(RuntimeError):
    pass


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _stat(path):
    value = path.stat()
    return value.st_size, value.st_mtime_ns, value.st_ctime_ns, value.st_ino


_configured_environment = os.environ.get(_ENVIRONMENT)
_requested = 'auto' if _configured_environment is None else _configured_environment
if _requested not in ('reference', 'cpp', 'auto'):
    raise ValueError(f'{_ENVIRONMENT} must be reference, cpp, or auto')
_module = None
_entry_points = ()
_displacement_snapshot_index = None
_has_exposure_moved_pairs = False
_has_lumen_annulus = False
_has_json_budget = False
_hinge_separation_index = None
_embedded_identity = None
_binary_path = None
_files = {}
_file_helpers = ()
_file_methods = ()
_file_cache = None
_stat_functions = tuple((function, function.__code__, function.__defaults__,
                        None if function.__kwdefaults__ is None else tuple(function.__kwdefaults__.items()))
                       for function in (_stat, Path.stat, Path.__str__, Path.__fspath__))
_os_stat = os.stat
_path_class = type(Path())
_identity = {'schema': 'resectionlab-numerical-backend-v1', 'requested': _requested,
             'selected': 'reference', 'fallbackReason': None, 'nativeThreads': 1}


def _load():
    global _module, _entry_points, _embedded_identity, _binary_path, _file_helpers, _file_methods
    global _displacement_snapshot_index, _hinge_separation_index, _has_exposure_moved_pairs
    global _has_lumen_annulus, _has_json_budget
    if _requested == 'reference':
        return
    if importlib.util.find_spec(_MODULE_NAME) is None:
        if _requested == 'cpp':
            raise NativeUnavailableError('C++ numerical backend unavailable; install a compiled resectionlab wheel')
        _identity['fallbackReason'] = 'extension-unavailable'
        return
    try:
        module = importlib.import_module(_MODULE_NAME)
        _file_helpers = (module.FileIdentities, module.FileIdentities.changed, module.bindings_unchanged)
        _file_methods = tuple((name, vars(module.FileIdentities).get(name)) for name in ('__init__', '__new__', 'changed'))
        binary = Path(module.__file__).resolve(strict=True)
        manifest_path = binary.with_name('_geometry_cpp.build.json')
        if manifest_path.stat().st_size > 1024 * 1024:
            raise ValueError('oversized build manifest')
        manifest = json.loads(manifest_path.read_text())
        build = manifest['buildIdentity']
        if (manifest['schema'] != 'resectionlab-geometry-cpp-build-v1'
                or manifest['binaryName'] != binary.name
                or module.BUILD_IDENTITY != _canonical(build)
                or build['schema'] != 'resectionlab-geometry-cpp-v1'
                or build['flags'][-3:] != ['-O3', '-fno-fast-math', '-ffp-contract=off']
                or build['cppStandard'] != 17
                or build['python']['abi'] != sysconfig.get_config_var('SOABI')
                or build['platform'] != {'system': platform.system(), 'machine': platform.machine()}
                or module.MAX_PRIMITIVES != MAX_PRIMITIVES or module.MAX_BATCH_ITEMS != MAX_BATCH_ITEMS
                or module.MAX_ENGINE_COPY_ITEMS != MAX_ENGINE_COPY_ITEMS
                or module.MAX_ENGINE_COPY_DEPTH != MAX_ENGINE_COPY_DEPTH):
            raise ValueError('build/runtime identity mismatch')
        binary_digest = _digest(binary)
        if binary_digest != manifest['binarySha256']:
            raise ValueError('binary digest differs from build manifest')
        for name, expected in build['sources'].items():
            if Path(name).name != name:
                raise ValueError('invalid source name')
            path = binary.parent / name
            if _digest(path) != expected:
                raise ValueError('native source differs from build')
            _files[path] = (_stat(path), expected)
        for path in (binary, manifest_path):
            _files[path] = (_stat(path), _digest(path))
        sweep_version = build.get('wallSweepVersion')
        if (sweep_version is not None and (type(sweep_version) is not int or sweep_version not in _WALL_SWEEP_VERSIONS)
                or getattr(module, 'WALL_SWEEP_VERSION', None) != sweep_version
                or ((sweep_version is None) != all(not hasattr(module, name) for name in _WALL_SWEEP_ENTRY_POINTS))):
            raise ValueError('wall sweep capability differs from build manifest')
        base_entry_points = ('capsule_chunk', 'copy_builtin_json', 'segment_predicate', 'copy_engine_graph',
                               'segment_predicate_batch', 'run_trajectory', 'physical_substep', 'owned_digest',
                               'function_identities', 'occupancy_values', 'canonical_json_digest',
                               'motion_envelopes', 'cranial_cells_partition',
                               'deformation_sweep', 'deformation_strain_candidates',
                               'simulation_create', 'simulation_identity', 'simulation_clone',
                               'simulation_data', 'simulation_import', 'simulation_step',
                               'simulation_prepare', 'simulation_query', 'simulation_json', 'simulation_stats',
                               'simulation_json_guard', 'bindings_unchanged')
        capabilities = _WALL_SWEEP_ENTRY_POINTS if sweep_version is not None else ()
        lumen_version = build.get('lumenAnnulusVersion')
        if (lumen_version is not None and (type(lumen_version) is not int or lumen_version != 1)
                or getattr(module, 'LUMEN_ANNULUS_VERSION', None) != lumen_version
                or ((lumen_version is None) == hasattr(module, 'lumen_annulus_fields'))):
            raise ValueError('lumen annulus capability differs from build manifest')
        _has_lumen_annulus = lumen_version is not None
        if _has_lumen_annulus:
            capabilities += ('lumen_annulus_fields',)
        if hasattr(module, 'wall_hinges_separated'):
            capabilities += ('wall_hinges_separated',)
        _has_exposure_moved_pairs = hasattr(module, 'exposure_moved_pairs')
        if _has_exposure_moved_pairs:
            capabilities += ('exposure_moved_pairs',)
        budget_version = build.get('jsonBudgetVersion')
        if (budget_version is not None and (type(budget_version) is not int or budget_version != 1)
                or getattr(module, 'JSON_BUDGET_VERSION', None) != budget_version
                or ((budget_version is None) == hasattr(module, 'builtin_json_budget_fits'))):
            raise ValueError('JSON budget capability differs from build manifest')
        _has_json_budget = budget_version is not None
        if _has_json_budget:
            capabilities += ('builtin_json_budget_fits',)
        snapshot_entry = getattr(module, 'displacement_snapshot', None)
        if snapshot_entry is not None:
            capabilities += ('displacement_snapshot',)
        _entry_points = tuple((name, getattr(module, name)) for name in base_entry_points + capabilities)
        if (sys.modules.get(_MODULE_NAME) is not module
                or Path(module.__spec__.origin).resolve() != binary
                or any(type(function) is not BuiltinFunctionType
                       or function.__name__ != name or function.__module__ != _MODULE_NAME
                       for name, function in _entry_points)):
            raise ValueError('invalid native module origin or entrypoint')
        _embedded_identity = module.BUILD_IDENTITY
        _binary_path = str(binary)
        _displacement_snapshot_index = len(_entry_points) - 1 if snapshot_entry is not None else None
        _hinge_separation_index = next((i for i, (name, _) in enumerate(_entry_points)
                                        if name == 'wall_hinges_separated'), None)
        _module = module
        _identity.update(selected='cpp', buildIdentity=build, binaryPath=str(binary),
                         binarySha256=binary_digest, manifestPath=str(manifest_path))
    except (ImportError, OSError, ValueError, KeyError, AttributeError, TypeError) as exc:
        raise NativeIntegrityError('C++ numerical backend integrity failure: ' + str(exc)) from exc


_load()
_identity_json = _canonical(_identity)
_counters = {}
_execution = threading.local()


def reset_counters():
    _counters.clear()
    _counters.update(bindingCalls=0, geometryBindingCalls=0, segmentPredicateCalls=0,
                     segmentPredicateRefinements=0, segmentBatchCalls=0, segmentBatchItems=0,
                     segmentBatchExamined=0, batchCalls=0, batchItems=0, maxBatchItems=0,
                     primitiveCandidates=0, maxPrimitiveCandidates=0, ambiguousCandidates=0,
                     referenceCalls=0, unsupportedCalls=0, jsonCopyCalls=0, jsonCopyFallbackCalls=0,
                     engineCopyCalls=0, engineCopyFallbackCalls=0, trajectoryCalls=0,
                     physicalSubstepCalls=0, ownedDigestCalls=0, cacheIdentityCalls=0,
                     occupancyCalls=0, exposureMovedPairCalls=0, exposureMovedPairAdmissions=0,
                     canonicalDigestCalls=0, canonicalDigestFallbackCalls=0,
                     motionEnvelopeCalls=0, cranialCellsCalls=0, lumenAnnulusCalls=0,
                     lumenAnnulusPoints=0, lumenAnnulusRefinements=0,
                     jsonBudgetCalls=0, jsonBudgetAdmissions=0, batchSizes={})
    _counters['residentActionCalls'] = 0
    if _module is not None:
        _module.simulation_stats(True)


reset_counters()


def _check_live(*, resident_sources=True):
    global _file_cache
    if os.environ.get(_ENVIRONMENT) != _configured_environment:
        raise NativeIntegrityError('Numerical backend environment changed after selection')
    if _module is None:
        return
    file_class, file_changed, bindings_guard = _file_helpers
    try:
        changed = (sys.modules.get(_MODULE_NAME) is not _module
            or _module.BUILD_IDENTITY is not _embedded_identity
            or _module.__file__ != _binary_path
            or _module.__spec__.origin != _binary_path
            or not bindings_guard(_module, _entry_points))
    except (AttributeError, TypeError, ValueError) as exc:
        raise NativeIntegrityError('Loaded numerical backend metadata unavailable') from exc
    if changed:
        raise NativeIntegrityError('Loaded numerical backend implementation changed')
    # The bounded executor verifies disk identity before entry and before exit.
    # Inner bindings still validate environment, module and entrypoints above.
    if getattr(_execution, 'depth', 0):
        return
    try:
        if (_module.FileIdentities is not file_class or
                any(vars(file_class).get(name) is not method for name, method in _file_methods)):
            raise NativeIntegrityError('Loaded numerical backend file guard changed')
        # Legacy substeps use the original kernels; outer/resident boundaries check every source.
        inventory = tuple(_files.items()) if resident_sources else tuple(
            (path, facts) for path, facts in _files.items() if not path.name.startswith('simulation_'))
        stock_stat = (os.stat is _os_stat and _path_class.__getattribute__ is object.__getattribute__
            and all(getattr(_path_class, name) is getattr(Path, name) for name in ('stat', '__str__', '__fspath__'))
            and all(path.__class__ is _path_class for path, _ in inventory) and
            all(current is original and current.__code__ is code and current.__defaults__ is defaults
                and (None if current.__kwdefaults__ is None else tuple(current.__kwdefaults__.items())) == keywords
                for current, (original, code, defaults, keywords) in zip(
                    (_stat, Path.stat, Path.__str__, Path.__fspath__), _stat_functions)))
        if stock_stat:
            if _file_cache is None or _file_cache[0] != inventory:
                _file_cache = (inventory, file_class([str(path) for path, _ in inventory],
                    [facts[0] for _, facts in inventory]))
            changed = file_changed(_file_cache[1])
            selected = (inventory[index] for index in changed)
        else:
            selected = inventory
        for path, (previous_stat, expected) in selected:
            current_stat = _stat(path)
            if current_stat != previous_stat:
                if _digest(path) != expected:
                    raise NativeIntegrityError('Loaded numerical backend file changed: ' + path.name)
                _files[path] = (current_stat, expected)
                _file_cache = None
    except OSError as exc:
        raise NativeIntegrityError('Loaded numerical backend file unavailable') from exc


@contextmanager
def action_scope():
    """Check the backend's files on disk once before and once after one engine action.

    ``_check_live`` guards two things. The loaded module, its build identity and every bound entry point
    must be the objects selected at import; that in-memory check still runs at every native call inside
    the scope. The binary, its manifest and its sources must still be the files that were digested at
    load (a rebuild or replacement mid-run would make the reported implementation identity false); inside
    the scope that disk check runs at entry and at exit instead of at every call, so a file replaced during
    the action raises ``NativeIntegrityError`` before the action's result leaves the scope. This is the same
    contract the bounded substep executor already uses (``_substep_file_guard``), applied to a whole action.
    ``RESECTIONLAB_REFERENCE_PATHS=native-file-check`` keeps the per-call disk check.
    """
    from . import reference_paths
    if _module is None or reference_paths.use_reference('native-file-check'):
        yield
        return
    _check_live()
    parent_depth = getattr(_execution, 'depth', 0)
    _execution.depth = parent_depth + 1
    try:
        yield
    finally:
        _execution.depth = parent_depth
        _check_live()


def strict_live_identity():
    """Stable detached identity, checking selected code and disk drift."""
    _check_live()
    return json.loads(_identity_json)


def implementation_identity():
    _check_live()
    return _identity_json, _module, _entry_points


def backend_identity():
    result = strict_live_identity()
    result['counters'] = json.loads(_canonical(_counters))
    if _module is not None:
        result['residentExecution'] = _module.simulation_stats()
    return result


def cpp_enabled():
    _check_live()
    return _module is not None


def deformation_kernels():
    """Pin the checked buffer kernels for one Python deformation tick."""
    if not cpp_enabled():
        return None, None, _identity['fallbackReason'] or 'reference-selected'
    return _module.deformation_sweep, _module.deformation_strain_candidates, None


def wall_sweep_available(*, shared_vertex=False):
    _check_live()
    minimum = 2 if shared_vertex else 1
    supported = _module is not None and _identity['buildIdentity'].get('wallSweepVersion', 0) >= minimum
    if not supported and _requested == 'cpp':
        raise NativeUnsupportedError('C++ wall sweep requires a wheel with the native wall sweep capability')
    return supported


def make_wall_sweep(rest, vertices, owners, owner_count, *, shared_vertex=False):
    _check_live()
    if shared_vertex:
        return _module.make_wall_sweep(rest, vertices, owners, owner_count, True)
    return _module.make_wall_sweep(rest, vertices, owners, owner_count)


def wall_sweep_clear(source, prior, candidate, static_check):
    _check_live()
    return _module.wall_sweep_clear(source, prior, candidate, static_check)


def verified_wall_sweep_kernel():
    _check_live()
    return _module.wall_sweep_clear


def wall_hinges_separated(before, after, quads):
    index = _hinge_separation_index
    if index is None:
        return False
    _check_live()
    if (type(index) is not int or not 0 <= index < len(_entry_points)
            or _entry_points[index][0] != 'wall_hinges_separated'):
        raise NativeIntegrityError('Native hinge certificate entrypoint changed')
    return _entry_points[index][1](before, after, quads)


def displacement_snapshot(field):
    index = _displacement_snapshot_index
    if index is None:
        return NotImplemented
    _check_live()
    if (type(index) is not int or not 0 <= index < len(_entry_points)
            or _entry_points[index][0] != 'displacement_snapshot'):
        raise NativeIntegrityError('Native displacement snapshot entrypoint changed')
    return _entry_points[index][1](field)


def reference_call(count=1, *, unsupported=False):
    if unsupported and _requested == 'cpp':
        raise NativeUnsupportedError('C++ geometry configuration is unsupported; select reference explicitly')
    _counters['referenceCalls'] += count
    _counters['unsupportedCalls'] += count if unsupported else 0


def capsule_chunk(queries, spans, affine, spacing, cell_radius, eps):
    _check_live()
    if _module is None:
        raise NativeUnavailableError('C++ numerical backend unavailable')
    items, primitives = len(queries), int(spans[:, 7].sum())
    _counters['bindingCalls'] += 1
    _counters['geometryBindingCalls'] += 1
    result = _module.capsule_chunk(queries, spans, affine, spacing, cell_radius, eps)
    _counters['batchCalls'] += 1
    _counters['batchItems'] += items
    _counters['maxBatchItems'] = max(_counters['maxBatchItems'], items)
    _counters['primitiveCandidates'] += primitives
    _counters['maxPrimitiveCandidates'] = max(_counters['maxPrimitiveCandidates'], primitives)
    _counters['ambiguousCandidates'] += sum(len(pair[1]) for pair in result)
    histogram = _counters['batchSizes']
    histogram[str(items)] = histogram.get(str(items), 0) + 1
    return result


def lumen_annulus_available():
    return _has_lumen_annulus


def lumen_annulus_fields(points, segments, pieces, clips, main_pieces, thickness):
    _check_live()
    if not _has_lumen_annulus:
        raise NativeUnavailableError('C++ lumen annulus kernel unavailable')
    fields, ambiguous = _module.lumen_annulus_fields(points, segments, pieces, clips, main_pieces, thickness)
    _counters['bindingCalls'] += 1
    _counters['geometryBindingCalls'] += 1
    _counters['lumenAnnulusCalls'] += 1
    _counters['lumenAnnulusPoints'] += len(points)
    if np.any(ambiguous):
        _counters['lumenAnnulusRefinements'] += len(points)
        return None
    return fields


def native_json_budget_fits(value, limit):
    """Prove a conservative stock-encoder bound using a validated optional kernel."""
    if not _has_json_budget:
        return False
    _check_live()
    _counters['bindingCalls'] += 1
    _counters['jsonBudgetCalls'] += 1
    fits = _module.builtin_json_budget_fits(value, limit)
    if fits:
        _counters['jsonBudgetAdmissions'] += 1
    return fits


def native_json_copy(value, fallback_marker, depth=0):
    _check_live()
    if _module is None:
        return fallback_marker
    _counters['bindingCalls'] += 1
    _counters['jsonCopyCalls'] += 1
    result = _module.copy_builtin_json(value, fallback_marker, depth)
    if result is fallback_marker:
        _counters['jsonCopyFallbackCalls'] += 1
    return result


def native_engine_copy(value, memo, fallback_marker):
    """Copy a bounded exact-builtin graph; unsupported inputs leave memo intact."""
    _check_live()
    if _module is None:
        return fallback_marker
    _counters['bindingCalls'] += 1
    _counters['engineCopyCalls'] += 1
    result = _module.copy_engine_graph(value, memo, fallback_marker)
    if result is fallback_marker:
        _counters['engineCopyFallbackCalls'] += 1
    return result


def try_segment_predicate(a0, a1, b0, b1, threshold, eps):
    _check_live()
    if _module is None:
        return None
    endpoints = np.array((a0, a1, b0, b1), dtype=np.float64)
    _counters['bindingCalls'] += 1
    _counters['geometryBindingCalls'] += 1
    _counters['segmentPredicateCalls'] += 1
    result = _module.segment_predicate(endpoints, threshold, eps)
    if result < 0:
        _counters['segmentPredicateRefinements'] += 1
    return result


def try_segment_batch(endpoints, thresholds, eps):
    """First HIT/AMBIGUOUS in at most 64 rows; unsupported EPS retains scalar dispatch."""
    _check_live()
    if _module is None or type(eps) is not float or not math.isfinite(eps) or eps <= 0.:
        return None
    submitted = len(endpoints)
    _counters['bindingCalls'] += 1
    _counters['geometryBindingCalls'] += 1
    _counters['segmentBatchCalls'] += 1
    _counters['segmentBatchItems'] += submitted
    result = _module.segment_predicate_batch(endpoints, thresholds, eps)
    _counters['segmentBatchExamined'] += result[2]
    _check_live()
    return result


def run_trajectory(*args):
    _check_live()
    _counters['bindingCalls'] += 1
    _counters['trajectoryCalls'] += 1
    return _module.run_trajectory(*args)


@contextmanager
def _substep_file_guard(*, resident_sources):
    """Check files around one bounded candidate step and bindings at every use."""
    _check_live(resident_sources=resident_sources)
    parent_depth = getattr(_execution, 'depth', 0)
    _execution.depth = parent_depth + 1
    try:
        yield
    finally:
        _execution.depth = parent_depth
        _check_live(resident_sources=resident_sources)


def physical_substep(*args):
    with _substep_file_guard(resident_sources=False):
        _counters['bindingCalls'] += 1
        _counters['physicalSubstepCalls'] += 1
        return _module.physical_substep(*args)


def operative_python_substep(advance, *args):
    """Python owns tissue state; constituent geometry kernels remain native."""
    with _substep_file_guard(resident_sources=True):
        return advance(*args)


def owned_digest(value, dumps, sha256, fallback):
    if _module is None:
        return fallback
    if type(value) in (dict, list, tuple):
        result = canonical_digest(value, dumps, sha256, fallback, owned=True)
        if result is not fallback:
            _counters['ownedDigestCalls'] += 1
            return result
    _check_live()
    _counters['bindingCalls'] += 1
    _counters['ownedDigestCalls'] += 1
    return _module.owned_digest(value, dumps, sha256, fallback)


def function_identities(functions, atoms):
    # Called immediately after implementation_identity validated this binding.
    _counters['bindingCalls'] += 1
    _counters['cacheIdentityCalls'] += 1
    return _module.function_identities(functions, atoms)


def occupancy_values(labels, ids, cleared, moved, fallback):
    if _module is None:
        return fallback
    _check_live()
    _counters['bindingCalls'] += 1
    _counters['occupancyCalls'] += 1
    return _module.occupancy_values(labels, ids, cleared, moved, fallback)


def exposure_moved_pairs(sources, ijk, shape, removed):
    """Return ordered source/destination pairs, or None for the NumPy path."""
    if not _has_exposure_moved_pairs:
        return None
    _check_live()
    _counters['bindingCalls'] += 1
    _counters['exposureMovedPairCalls'] += 1
    result = _module.exposure_moved_pairs(sources, ijk, shape, removed)
    if result is not None:
        _counters['exposureMovedPairAdmissions'] += 1
    return result


def _capture_json_encoder():
    """Admit the stock canonical encoder; changed helpers keep their callbacks."""
    import _json
    import json.encoder as encoder
    try:
        cls = encoder.JSONEncoder
        if (json.JSONEncoder is not cls or type(cls) is not type
                or len(cls.__bases__) != 1 or cls.__bases__[0] is not object
                or type(encoder.encode_basestring_ascii) is not BuiltinFunctionType
                or encoder.encode_basestring_ascii.__name__ != 'encode_basestring_ascii'
                or encoder.encode_basestring_ascii.__module__ != '_json'
                or encoder.encode_basestring_ascii.__self__ is not _json
                or encoder.encode_basestring_ascii is not _json.encode_basestring_ascii
                or encoder.c_make_encoder is not _json.make_encoder
                or type(_json.make_encoder) is not type
                or _json.make_encoder.__name__ != 'Encoder'
                or _json.make_encoder.__module__ != '_json'
                or type(_json.make_encoder.__call__) is not WrapperDescriptorType
                or _json.make_encoder.__call__.__objclass__ is not _json.make_encoder
                or type(_json.make_encoder.__new__) is not BuiltinFunctionType
                or _json.make_encoder.__new__.__self__ is not _json.make_encoder):
            return None
        bindings, functions = [], []
        for owner, names in ((vars(json), ('dumps', 'JSONEncoder')),
                (vars(encoder), ('JSONEncoder', 'c_make_encoder', 'encode_basestring_ascii', 'INFINITY')),
                (vars(_json), ('make_encoder', 'encode_basestring_ascii')),
                (_json.make_encoder, ('__new__', '__call__', '__init__', '__getattribute__',
                                     '__getattr__', '__setattr__', '__delattr__', '__del__')),
                (cls, ('__init__', 'encode', 'iterencode', 'default', '__getattribute__',
                       '__getattr__', '__setattr__', '__delattr__', '__new__', '__del__',
                       'skipkeys', 'ensure_ascii', 'check_circular', 'allow_nan', 'sort_keys',
                       'indent', 'item_separator', 'key_separator'))):
            namespace = vars(owner) if type(owner) is type else owner
            bindings.extend((owner, name, namespace.get(name), name in namespace) for name in names)
        defaults = {'skipkeys': False, 'ensure_ascii': True, 'check_circular': True,
                    'allow_nan': True, 'sort_keys': False, 'indent': None,
                    'separators': None, 'default': None}
        for module, class_name, names in ((json, None, ('dumps',)),
                (encoder, 'JSONEncoder', ('__init__', 'encode', 'iterencode', 'default'))):
            source = module.__spec__.loader.get_code(module.__name__)
            if class_name is not None:
                source, = (code for code in source.co_consts
                           if type(code) is CodeType and code.co_name == class_name)
            originals = {code.co_name: code for code in source.co_consts if type(code) is CodeType}
            for name in names:
                function = vars(module)[name] if class_name is None else vars(cls)[name]
                if (type(function) is not FunctionType or function.__globals__ is not vars(module)
                        or function.__code__ != originals[name]):
                    return None
                expected_kw = {**defaults, 'cls': None} if name == 'dumps' else defaults if name == '__init__' else None
                keywords = function.__kwdefaults__
                if expected_kw is None:
                    if keywords is not None:
                        return None
                elif (type(keywords) is not dict or any(type(key) is not str for key in keywords)
                        or keywords.keys() != expected_kw.keys()
                        or any(keywords[key] is not value for key, value in expected_kw.items())):
                    return None
                positional = function.__defaults__
                if (name == 'iterencode' and (type(positional) is not tuple
                        or len(positional) != 1 or positional[0] is not False)) or (
                        name != 'iterencode' and positional is not None):
                    return None
                functions.append((function, function.__code__, function.__defaults__, keywords,
                                  () if keywords is None else tuple(keywords.items())))
                # These are the builtin operations used by the source-qualified wrappers.
                for key, original in (('str', ''.__class__), ('float', (0.).__class__),
                        ('list', [].__class__), ('tuple', ().__class__),
                        ('isinstance', isinstance), ('repr', repr), ('ValueError', ValueError)):
                    if function.__builtins__.get(key) is not original:
                        return None
                    namespace = function.__globals__
                    if key in namespace and namespace[key] is not original:
                        return None
                    bindings.append((function.__builtins__, key, original, True))
                    bindings.append((namespace, key, namespace.get(key), key in namespace))
        functions.append((native_json_copy, native_json_copy.__code__, native_json_copy.__defaults__,
                          native_json_copy.__kwdefaults__, ()))
        return tuple(bindings), tuple(functions)
    except (AttributeError, ImportError, KeyError, OSError, NotImplementedError, TypeError, ValueError):
        return None


_canonical_dumps = (json.dumps,)
_json_encoder_guard = _capture_json_encoder()


def canonical_digest(value, dumps, sha256, fallback, *, owned=False):
    if _module is None or _json_encoder_guard is None or dumps is not _canonical_dumps[0]:
        return fallback
    _check_live()
    _counters['bindingCalls'] += 1
    _counters['canonicalDigestCalls'] += 1
    result = _module.canonical_json_digest(value, sha256, fallback, owned,
                                         64 if owned else 32, _json_encoder_guard)
    if result is fallback:
        _counters['canonicalDigestFallbackCalls'] += 1
    return result


_canonical_probe_fallback = object()


class _CanonicalCapture:
    """Stands in for hashlib.sha256 to keep the canonical bytes the native writer hashes."""
    __slots__ = ('payload',)

    def __call__(self, payload):
        self.payload = payload
        return self

    def hexdigest(self):
        return ''


def canonical_bytes_available():
    """Check the binding once before a run of ``canonical_bytes`` calls."""
    if _module is None or _json_encoder_guard is None:
        return False
    _check_live()
    # The writer verifies the stock JSON encoder before it writes anything; a
    # replaced encoder or default descriptor makes even an empty dict decline.
    return canonical_bytes({}, _canonical_probe_fallback) is not _canonical_probe_fallback


def canonical_bytes(value, fallback):
    """``json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)`` as bytes.

    Exact built-in graphs only (tuples encode as lists), within the native
    writer's item and byte budget; anything else returns ``fallback``. Call
    ``canonical_bytes_available()`` first.
    """
    capture = _CanonicalCapture()
    if _module.canonical_json_digest(value, capture, fallback, True, 64, _json_encoder_guard) is fallback:
        return fallback
    return capture.payload


def motion_envelopes(*args):
    _check_live()
    if _module is None:
        return args[-1]
    _counters['bindingCalls'] += 1
    _counters['motionEnvelopeCalls'] += 1
    return _module.motion_envelopes(*args)


def cranial_cells_partition(*args):
    _check_live()
    _counters['bindingCalls'] += 1
    _counters['cranialCellsCalls'] += 1
    return _module.cranial_cells_partition(*args)
