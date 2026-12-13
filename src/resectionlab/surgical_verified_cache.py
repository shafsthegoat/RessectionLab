"""Disposable local acceleration for independently replay-verified archives.

Native checkpoints are never trusted by this module on their own. Only the
engine's successful canonical restore path, or a segmented verification whose
every segment and seam passed (``surgical_segmented_verification``, the same
step loop), can publish a signed cache entry; partial heads of such a run are
published as ``canonical-replay-partial`` entries.
The private local key authenticates cached history and every state blob; source,
complete native snapshot and loaded implementation identities bind each entry.
No pickle or executable serialization is used. Missing/invalid entries fall back
to ordinary public-action replay. No effect state is retained in memory here.

Diagnostics. Every restore attempt leaves ``last_miss`` (None after a hit) and
every abandoned capture or publish leaves ``last_skip``, each a JSON object with
a ``reason`` code and its evidence: which fingerprint components changed and
whether a module-level container changed at runtime or code changed, sizes
against limits, budget, authentication. ``diagnose`` answers hit or miss for a
record without replaying it.

Prefixes and live continuation. Each published entry carries a signed summary
with the chained digest of its actions and the state id at every position, so
a saved checkpoint whose actions are a prefix of a published entry is restored
from that entry. A caller may keep a writer following the restored engine
(``continue_capture``): each later canonical ``SurgicalEngine.step`` of that
same engine object is captured, and ``publish_live`` publishes the engine's
current history when a checkpoint is saved. Such entries record the position
up to which states came from a replay (``replayVerifiedThrough``); the states
after it are this process's canonical steps of the same recorded actions.

Provisional restores. When only the implementation fingerprint differs, a
development caller may ask for ``provisional=True``. The authenticated state is
loaded, labelled ``provisional: implementation changed since verification``
with the changed components, never published, carried as a label in any
snapshot taken from it, and upgraded only by a real replay.
"""
from __future__ import annotations

from contextlib import contextmanager
import ast
import copy
import gzip
import hashlib
import hmac
import importlib
import inspect
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import stat
import sys
import tempfile
import time
import types

from .core import array_digest, semantic_digest

SCHEMA = 'resectionlab.verified-surgical-cache.v2'
STATE_SCHEMA = 'resectionlab.verified-surgical-state-fields.v1'
MAX_DISK_BYTES = 512 * 1024**2
MAX_DISK_ALLOWANCE_BYTES = 8 * 1024**3
DISK_BUDGET_ENV = 'RESSECTIONLAB_VERIFIED_CACHE_MAX_DISK_BYTES'
MAX_JSON_BYTES = 128 * 1024**2
DEFAULT_DIRECTORY = Path(__file__).resolve().parents[2] / 'testcases/outputs/.verified-surgical-cache'
_MODULES = ('core', 'reference_paths', 'geometry', 'anatomy_geometry', 'surface_fairing', 'surgical_scene',
            'surgical_engine', 'surgical_tools', 'surgical_action_contract',
            'surgical_tool_profiles', 'surgical_bone_rest', 'surgical_bone_holder_contact',
            'surgical_bone_transport', 'surgical_craniotomy', 'surgical_milling', 'surgical_cranial_guards',
            'surgical_exterior', 'surgical_operative_exposure',
            'surgical_exposure_geometry', 'surgical_operative_clip', 'surgical_glioma_materials',
            'surgical_host_rehearsal', 'surgical_specimen_sweep',
            'surgical_motion', 'surgical_effects', 'surgical_flow_display', 'surgical_physics', 'surgical_physics_v2',
            'surgical_drilling_v2', 'surgical_vessels_v2', 'surgical_deformation_v2',
            'surgical_continuum', 'surgical_continuum_solve', 'surgical_planar_contact', 'surgical_planar_maneuver',
            'surgical_retractor_runtime', 'surgical_retractor_surface', 'surgical_retractor_contact',
            'surgical_contact_complementarity', 'surgical_mechanical_exposure', 'surgical_task_domain',
            'surgical_procedure_policy', 'surgical_planning_admission', 'surgical_sequence_outcomes', 'surgical_modeled_outcomes',
            'surgical_vascular_graph', 'surgical_bipolar_thermal', 'surgical_vessel_bleeding', 'surgical_vessel_lumen',
            'surgical_occupancy', 'surgical_rl_protection', 'surgical_geometry_cache',
            'surgical_vessel_rods', 'surgical_vessel_surface', 'surgical_vessel_vertex_motion',
            'surgical_wall_sweep', 'surgical_wall_sweep_reference', 'surgical_wall_contact', 'surgical_vessel_tissue_contact',
            'surgical_verified_cache', 'surgical_cusa_v3', 'surgical_clock', 'surgical_idle_native',
            'build_surgical_idle_native', 'surgical_cranial_stages', 'surgical_membrane_transport',
            'native_backend', 'surgical_native_engine', 'surgical_native_control',
            'surgical_injury', 'surgical_functional_mapping',
            'surgical_brain_shift', 'surgical_navigation', 'surgical_resection_assessment',
            'surgical_closure_readiness', 'surgical_operator_observation',
            'surgical_field_dressing', 'surgical_field_composition', 'surgical_field_pools', 'surgical_topical_sheet',
            'surgical_cusa_v4', 'surgical_suction_traction', 'surgical_suction_acquisition',
            'surgical_position', 'surgical_world_clock', 'surgical_world_state', 'surgical_rollback_journal',
            'surgical_fluid_hydrostatic', 'surgical_fluid_transient', 'surgical_fluid_container', 'surgical_removal_field',
            'surgical_tissue_mechanics_v3', 'surgical_pial_boundary',
            'surgical_frazier_contact', 'surgical_passive_contact', 'surgical_cusa_inactive_contact',
            'surgical_tissue_mechanics_v4', 'surgical_mechanics_coupling', 'surgical_embedded_vessels',
            'surgical_membranes', 'surgical_material_boundary', 'surgical_cusa_flat_tip',
            'surgical_contact_native', 'build_contact_native', 'build_world_native',
            'surgical_material_native', 'build_material_native')


def _code_signature(code):
    """Stable public bytecode/constant identity, independent of marshal interns.

    Python 3.14 can change marshal reference flags after a generator executes;
    those serialization flags are not an implementation change.
    """
    def constant(value):
        if isinstance(value, types.CodeType):
            return ['code', _code_signature(value)]
        if isinstance(value, (tuple, frozenset)):
            items = [constant(item) for item in value]
            if isinstance(value, frozenset):
                items.sort(key=lambda item: json.dumps(item, sort_keys=True))
            return [type(value).__name__, items]
        return [type(value).__name__, repr(value)]
    return [code.co_code.hex(), [constant(value) for value in code.co_consts],
            code.co_names, code.co_varnames, code.co_freevars, code.co_cellvars,
            code.co_argcount, code.co_posonlyargcount, code.co_kwonlyargcount,
            code.co_flags, code.co_exceptiontable.hex(), code.co_firstlineno]


def _fingerprint():
    """Bind disk sources AND loaded Python code, constants and dependency builds.

    File hashes alone would misidentify an old running process after a source
    edit. Loaded code hashes distinguish that process from a fresh import.
    Foreign runtime monkeypatches disable admission rather than hiding a change.
    """
    import numpy
    import scipy
    digest = hashlib.sha256()
    components = {}
    def add(name, data):
        digest.update(data)
        components[name] = hashlib.sha256(data).hexdigest()
    root = Path(__file__).resolve().parent
    for path in sorted(root.glob('*.py')):
        add('source:' + path.name, path.name.encode() + path.read_bytes())
    for name in _MODULES:
        module = importlib.import_module('resectionlab.' + name)
        declared = {node.name for node in ast.parse(Path(module.__file__).read_text()).body
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        functions = []
        for key, value in sorted(vars(module).items()):
            if key in declared and hasattr(value, '__wrapped__'):
                # Bind the declared body of a decorated function as well as
                # any Python wrapper, including context-manager scopes.
                wrapped = inspect.unwrap(value)
                if not inspect.isfunction(wrapped) or wrapped.__module__ != module.__name__:
                    return None
                functions.append((key, wrapped))
                if inspect.isfunction(value):
                    functions.append((key + '.__wrapper__', value))
            elif inspect.isfunction(value):
                if not value.__module__.startswith('resectionlab.') and key not in declared:
                    continue  # An ordinary imported standard-library helper.
                functions.append((key, value))
            elif inspect.isclass(value) and value.__module__ == module.__name__:
                for member, method in sorted(vars(value).items()):
                    if isinstance(method, (staticmethod, classmethod)):
                        method = method.__func__
                    elif isinstance(method, property):
                        method = method.fget
                    if inspect.isfunction(method):
                        functions.append((key + '.' + member, method))
            if key.isupper():
                component = 'constant:' + module.__name__ + ':' + key
                if isinstance(value, numpy.ndarray):
                    if value.dtype.hasobject:
                        return None
                    add(component, array_digest(value).encode())
                elif isinstance(value, (dict, list, tuple, set, frozenset, str, int, float, bool, type(None))):
                    try:
                        if isinstance(value, (set, frozenset)):
                            value = sorted(value, key=semantic_digest)
                        add(component, semantic_digest(value).encode())
                    except (ValueError, TypeError):
                        pass  # Non-JSON declarations are covered by source/code.
        for key, function in functions:
            if not function.__module__.startswith('resectionlab.') and not (
                    function.__module__ == 'dataclasses' and key.endswith(('.__getstate__', '.__setstate__'))):
                return None
            add('code:' + module.__name__ + ':' + key, (module.__name__ + ':' + key).encode()
                + json.dumps(_code_signature(function.__code__), separators=(',', ':')).encode())
    add('runtime', repr((sys.version, sys.implementation.cache_tag, platform.platform(),
                        numpy.__version__, scipy.__version__)).encode())
    # Version strings do not distinguish numerical-library build variants.
    # The hex solver uses NumPy linalg, SciPy sparse operations and SuperLU.
    for name in ('numpy._core._multiarray_umath', 'numpy.linalg._umath_linalg', 'scipy.spatial._ckdtree',
                 'scipy.spatial.transform._rotation', 'scipy.integrate._odepack',
                 'scipy.ndimage._nd_image', 'scipy.linalg._fblas', 'scipy.linalg._flapack',
                 'scipy.sparse._sparsetools', 'scipy.sparse.csgraph._traversal', 'scipy.sparse.linalg._dsolve._superlu'):
        dependency = importlib.import_module(name)
        add('dependency:' + name, name.encode() + Path(dependency.__file__).read_bytes())
    # Optional native code has no Python bytecode for the loop above to inspect.
    # Bind the selected mode and its load-time binary/build identity; the adapter
    # rejects changed disk bytes rather than calling them the loaded code.
    from .surgical_idle_native import strict_live_identity
    add('optional-idle-native', json.dumps(strict_live_identity(), sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode())
    from .native_backend import strict_live_identity as cpp_identity
    backend = cpp_identity()
    # The adapter already checked the loaded paths. A source export with the
    # same checked build and binary must share the primary checkout's seal.
    backend.pop('binaryPath', None)
    backend.pop('manifestPath', None)
    add('cpp-backend', json.dumps(backend, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode())
    from .surgical_world_state import strict_live_identity as world_identity
    add('optional-world-native', json.dumps(world_identity(), sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode())
    from .surgical_material_native import field_identity, strict_live_identity as material_identity
    add('optional-material-native', json.dumps(material_identity(), sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode())
    add('material-field-store', json.dumps(field_identity(), sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode())
    globals()['_last_components'] = components
    return digest.hexdigest()


def implementation_fingerprint():
    """Return None during an unavailable/changing implementation, never guess."""
    try:
        result = _fingerprint()
    except (OSError, SyntaxError, ValueError, TypeError, ImportError, AttributeError) as error:
        globals()['_last_unavailable'] = f'{type(error).__name__}: {error}'[:300]
        return None
    globals()['_last_unavailable'] = (None if result is not None else
                                      'a covered module holds a function from outside resectionlab (runtime patch)')
    return result


def last_components():
    """Fingerprint components (name -> digest) of the most recent computation."""
    return dict(globals().get('_last_components', {}))


def compact_components(components):
    """Per-module digests of the fingerprint components (source, code, constants), for signed summaries."""
    groups = {}
    for name, digest in sorted(components.items()):
        if name.startswith('source:'):
            module, kind = 'resectionlab.' + name.split(':', 1)[1][:-3], 'source'
        elif name.startswith(('code:', 'constant:')):
            kind, module = name.split(':', 2)[:2]
        else:
            module, kind = name.split(':', 1)[0], 'runtime'
        groups.setdefault(module, {}).setdefault(kind, hashlib.sha256())
        groups[module][kind].update((name + digest).encode())
    return {module: {kind: h.hexdigest()[:16] for kind, h in kinds.items()} for module, kinds in groups.items()}


def classify_compact(old, new):
    """``classify_change`` at module granularity, for summaries written by another process."""
    code, runtime, other = [], [], []
    for module in sorted(old.keys() | new.keys()):
        a, b = old.get(module, {}), new.get(module, {})
        if a == b:
            continue
        if a.get('source') != b.get('source') or a.get('code') != b.get('code'):
            code.append(module)
        elif a.get('constant') != b.get('constant'):
            runtime.append(module)
        else:
            other.append(module)
    return {'codeChanged': code, 'runtimeContainerMutated': runtime, 'runtimeOrDependency': other,
            'modules': sorted(code + runtime + other)}


def classify_change(old, new):
    """Changed fingerprint components, split into code changes and runtime-mutated module containers.

    A ``constant:`` component that changed while its module's source and code
    did not is a module-level container mutated at runtime, not an edit.
    """
    names = sorted(name for name in old.keys() | new.keys() if old.get(name) != new.get(name))
    code, runtime, other = [], [], []
    edited = {name.split(':', 2)[1] for name in names if name.startswith('code:')}
    edited |= {'resectionlab.' + name.split(':', 1)[1][:-3] for name in names if name.startswith('source:')}
    for name in names:
        if name.startswith('constant:'):
            (runtime if name.split(':', 2)[1] not in edited else code).append(name)
        elif name.startswith(('code:', 'source:')):
            code.append(name)
        else:
            other.append(name)
    modules = sorted({name.split(':', 2)[1] if name.startswith(('code:', 'constant:')) else
                      'resectionlab.' + name.split(':', 1)[1][:-3] for name in code + runtime})
    return {'codeChanged': code, 'runtimeContainerMutated': runtime, 'runtimeOrDependency': other,
            'modules': modules}


def _check(check):
    if check is not None:
        check()


def _encode(value):
    return _encode_sized(value)[0]


def _encode_sized(value):
    from .surgical_removal_field import cusa_for_export
    raw = json.dumps(cusa_for_export(value), separators=(',', ':'), allow_nan=False).encode()
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError('Verified cache JSON exceeds transient decode budget')
    return gzip.compress(raw, compresslevel=1, mtime=0), len(raw)


def _decode(data):
    return _decode_sized(data)[0]


def _decode_sized(data):
    # Bound decompression before parsing even an authenticated obsolete entry.
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
        raw = stream.read(MAX_JSON_BYTES + 1)
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError('Verified cache JSON exceeds transient decode budget')
    return json.loads(raw), len(raw)


SUMMARY_SCHEMA = 'resectionlab.verified-surgical-summary.v1'
_CONTEXT_EXCLUDED = ('actions', 'stateId', 'checkpoint', 'provisional')


def record_context(record):
    """Digest of everything in a branch record that is not its action history or endpoint."""
    return semantic_digest({key: value for key, value in record.items() if key not in _CONTEXT_EXCLUDED})


def action_chain(record, context=None):
    """Chained digests: element k binds the context and the first k actions."""
    current = hashlib.sha256((context or record_context(record)).encode()).hexdigest()
    chain = [current]
    for action in record['actions']:
        current = hashlib.sha256((current + semantic_digest(action)).encode()).hexdigest()
        chain.append(current)
    return chain


def _miss_reason(reason, **evidence):
    return {'reason': reason, **evidence}


def _state_overhead(names):
    return 2 + max(0, len(names) - 1) + sum(
        len(json.dumps(name, ensure_ascii=True).encode()) + 1 for name in names)


def _restore_state(entry, descriptor, limit):
    """Reassemble only SHA-bound fields from a signed canonical descriptor."""
    if descriptor.get('schema') != STATE_SCHEMA or set(descriptor) != {'schema', 'fields'}:
        raise ValueError('Verified cache state encoding differs')
    fields = descriptor['fields']
    if not isinstance(fields, dict):
        raise ValueError('Verified cache state fields differ')
    result = {}
    total = _state_overhead(fields)
    for name, blob in fields.items():
        digest = blob['sha256']
        if (not isinstance(digest, str) or len(digest) != 64
                or any(c not in '0123456789abcdef' for c in digest)
                or blob['file'] != 'part-' + digest + '.json.gz'
                or type(blob['uncompressedBytes']) is not int
                or not 0 <= blob['uncompressedBytes'] <= MAX_JSON_BYTES):
            raise ValueError('Verified cache state field identity differs')
        total += blob['uncompressedBytes']
        if total > MAX_JSON_BYTES:
            raise ValueError('Verified cache state exceeds transient decode budget')
        compressed = _read(entry / blob['file'], limit)
        if hashlib.sha256(compressed).hexdigest() != digest:
            raise ValueError('Verified cache state field authentication failed')
        value, size = _decode_sized(compressed)
        if size != blob['uncompressedBytes']:
            raise ValueError('Verified cache state field length differs')
        result[name] = value
    return result


def _read(path, limit):
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError('Invalid verified cache file')
        return stream.read(limit + 1)


class VerifiedSurgicalCache:
    _disk_budget_limit = MAX_DISK_ALLOWANCE_BYTES

    def __init__(self, directory=None, *, max_disk_bytes=None):
        if max_disk_bytes is None:
            configured = os.environ.get(DISK_BUDGET_ENV)
            if configured is None:
                max_disk_bytes = MAX_DISK_BYTES
            else:
                try:
                    max_disk_bytes = int(configured)
                except ValueError as error:
                    raise ValueError(f'{DISK_BUDGET_ENV} must be integer bytes in 1..{self._disk_budget_limit}') from error
                if not 1 <= max_disk_bytes <= self._disk_budget_limit:
                    raise ValueError(f'{DISK_BUDGET_ENV} must be integer bytes in 1..{self._disk_budget_limit}')
        if type(max_disk_bytes) is not int or not 1 <= max_disk_bytes <= self._disk_budget_limit:
            raise ValueError(f'Verified cache disk budget must be 1..{self._disk_budget_limit // 1024**2} MiB')
        self.directory = Path(directory) if directory is not None else DEFAULT_DIRECTORY
        self.max_disk_bytes = max_disk_bytes
        self.hits = self.misses = self.publications = 0
        self.snapshots = None  # Optional SnapshotStore written by followed live engines.
        self.last_skip = None
        self.last_miss = None
        self.last_hit = None

    def _key(self):
        if self.max_disk_bytes < 32:
            raise ValueError('Verified cache budget cannot hold its private key')
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.directory.is_symlink():
            raise ValueError('Verified cache directory cannot be a symlink')
        self.directory.chmod(0o700)
        path = self.directory / 'key'
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(secrets.token_bytes(32))
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
            raise ValueError('Verified cache key must be a regular 0600 file')
        if hasattr(os, 'getuid') and info.st_uid != os.getuid():
            raise ValueError('Verified cache key belongs to another user')
        key = _read(path, 32)
        if len(key) != 32:
            raise ValueError('Invalid verified cache key')
        return key

    @contextmanager
    def _locked(self):
        # This optional local optimization is unavailable on systems without a
        # process file lock; callers then retain full replay semantics.
        import fcntl
        fd = os.open(self.directory / 'lock', os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def _bytes(self):
        from . import reference_paths
        walk = getattr(os, 'fwalk', None)
        if walk is None or reference_paths.use_reference('verified-cache-byte-scan'):
            return self._bytes_reference()

        def on_error(error):
            if not isinstance(error, (FileNotFoundError, NotADirectoryError)):
                raise error

        seen, total = set(), 0
        # Anchor both the directory walk and each file lookup to open directories.
        try:
            for _, _, names, directory_fd in walk(self.directory, onerror=on_error, follow_symlinks=False):
                for name in names:
                    try:
                        info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    if stat.S_ISREG(info.st_mode):
                        key = (info.st_dev, info.st_ino)
                        if key not in seen:
                            seen.add(key)
                            total += info.st_size
        except (FileNotFoundError, NotADirectoryError):
            # A cache need not exist until its first write.
            pass
        return total

    def _bytes_reference(self):
        # Entries published from one live capture share content-addressed parts
        # through hard links; each file is counted once.
        seen, total = set(), 0
        for path in self.directory.rglob('*'):
            if path.is_file() and not path.is_symlink():
                info = path.lstat()
                if (info.st_dev, info.st_ino) not in seen:
                    seen.add((info.st_dev, info.st_ino))
                    total += info.st_size
        return total

    @property
    def statistics(self):
        return {'diskBytes': self._bytes() if self.directory.exists() else 0,
                'maxDiskBytes': self.max_disk_bytes, 'maxFileBytes': self.max_file_bytes, 'ownedMemoryCacheBytes': 0,
                'maxMemoryCacheBytes': 128 * 1024**2, 'maxTransientJsonBytes': MAX_JSON_BYTES,
                'hits': self.hits, 'misses': self.misses, 'publications': self.publications,
                'lastMiss': self.last_miss, 'lastSkip': self.last_skip, 'lastHit': self.last_hit}

    @property
    def max_file_bytes(self):
        # Aggregate disk policy must not widen the existing compressed read
        # allowance or the separate MAX_JSON_BYTES decompression limit.
        return min(self.max_disk_bytes, MAX_DISK_BYTES)

    def _room(self, incoming, keep):
        entries = sorted((path for path in self.directory.iterdir()
                          if path.is_dir() and not path.is_symlink() and path.name.startswith('entry-')
                          and path != keep), key=lambda path: path.stat().st_mtime)
        while self._bytes() + incoming > self.max_disk_bytes and entries:
            evicted = entries.pop(0)
            self.evicted = getattr(self, 'evicted', []) + [evicted.name]
            shutil.rmtree(evicted)
        return self._bytes() + incoming <= self.max_disk_bytes

    @staticmethod
    def _entry_name(snapshot_hash, implementation):
        return 'entry-' + hashlib.sha256((snapshot_hash + ':' + implementation).encode()).hexdigest()

    def _miss(self, reason, **evidence):
        self.misses += 1
        self.last_miss = _miss_reason(reason, **evidence)
        self.last_hit = None
        return None

    # -- signed entry summaries ------------------------------------------------------------

    def summaries(self, key=None):
        """Authenticated summaries of the published entries (name -> summary); unreadable ones are listed as such."""
        key = key or self._key()
        found = {}
        for entry in sorted(self.directory.glob('entry-*')):
            try:
                compressed = _read(entry / 'summary.json.gz', self.max_file_bytes)
                signature = _read(entry / 'summary.mac', 64)
                if not hmac.compare_digest(signature, hmac.digest(key, compressed, 'sha256').hex().encode()):
                    found[entry.name] = {'unreadable': 'summary authentication failed'}
                    continue
                summary = _decode(compressed)
                if summary.get('schema') != SUMMARY_SCHEMA:
                    found[entry.name] = {'unreadable': 'summary schema differs'}
                    continue
                found[entry.name] = summary
            except (OSError, ValueError, KeyError, EOFError) as error:
                found[entry.name] = {'unreadable': f'no signed summary ({type(error).__name__})'}
        return found

    def _match(self, summaries, scene_identity, record, fingerprint):
        """The entry and position that hold this record's endpoint, preferring the current implementation.

        Returns (name, summary, position, sameImplementation) or None.
        """
        count = len(record['actions'])
        context = record_context(record)
        chain = None
        best = None
        for name, summary in summaries.items():
            if 'unreadable' in summary or summary.get('sceneId') != scene_identity:
                continue
            if summary.get('contextDigest') != context or len(summary.get('stateIds', ())) <= count:
                continue
            if summary['stateIds'][count] != record['stateId']:
                continue
            if chain is None:
                chain = action_chain(record, context)
            if summary['chain'][count] != chain[count]:
                continue
            same = summary.get('implementation') == fingerprint
            if best is None or (same and not best[3]):
                best = (name, summary, count, same)
        return best

    def diagnose(self, scene_identity, record):
        """Hit or miss for this branch record, and why, without replaying it."""
        fingerprint = implementation_fingerprint()
        if fingerprint is None:
            return {'status': 'miss', 'reason': 'fingerprint-unavailable', 'detail': globals().get('_last_unavailable')}
        current = last_components()
        if not self.directory.exists() or not (self.directory / 'key').exists():
            return {'status': 'miss', 'reason': 'no-cache', 'directory': str(self.directory)}
        key = self._key()
        snapshot_hash = semantic_digest(record)
        exact = self.directory / self._entry_name(snapshot_hash, fingerprint)
        if exact.exists():
            return {'status': 'hit', 'entry': exact.name, 'position': len(record['actions']), 'match': 'exact'}
        summaries = self.summaries(key)
        found = self._match(summaries, scene_identity, record, fingerprint)
        if found is not None and found[3]:
            return {'status': 'hit', 'entry': found[0], 'position': found[2], 'match': 'prefix'}
        if found is not None:
            change = classify_compact(found[1].get('components', {}), compact_components(current))
            return {'status': 'miss', 'reason': 'implementation-differs', 'entry': found[0], 'position': found[2],
                    'provisionalAvailable': True, **change}
        scenes = {s.get('sceneId') for s in summaries.values() if 'unreadable' not in s}
        return {'status': 'miss', 'reason': 'no-entry' if scene_identity in scenes or not scenes else 'scene-differs',
                'entries': len(summaries), 'unreadableEntries': sum('unreadable' in s for s in summaries.values())}

    def entries(self):
        """Published entries with their size, positions and implementation, for status displays."""
        rows = []
        if not self.directory.exists():
            return rows
        summaries = self.summaries() if (self.directory / 'key').exists() else {}
        for entry in sorted(self.directory.glob('entry-*'), key=lambda path: path.stat().st_mtime):
            summary = summaries.get(entry.name, {})
            size = sum(path.lstat().st_size for path in entry.rglob('*') if path.is_file())
            rows.append({'entry': entry.name, 'bytes': size, 'modified': entry.stat().st_mtime,
                         'positions': len(summary.get('stateIds', ())) - 1 if 'stateIds' in summary else None,
                         'implementation': summary.get('implementation'), 'sceneId': summary.get('sceneId'),
                         'provenance': summary.get('provenance'), 'unreadable': summary.get('unreadable')})
        return rows

    # -- restore ------------------------------------------------------------------------------

    def restore(self, cls, scene, record, *, position=None, check=None, include_history=False,
                provisional=False, continue_capture=False):
        """Read a sealed canonical replay, or return None (``last_miss`` says why) for ordinary replay."""
        _check(check)
        scene.require_cache_source()
        from .surgical_engine import SurgicalEngine
        if 'cranialStagesContract' in record:
            return self._miss('cranial-stage-proof-requires-replay')
        if cls is not SurgicalEngine:
            return self._miss('engine-subclass', cls=cls.__name__)
        try:
            fingerprint = implementation_fingerprint()
            if fingerprint is None:
                return self._miss('fingerprint-unavailable', detail=globals().get('_last_unavailable'))
            current = last_components()
            snapshot_hash = semantic_digest(record)
            key = self._key()
            entry = self.directory / self._entry_name(snapshot_hash, fingerprint)
            label = None
            if entry.exists():
                endpoint, verified = len(record['actions']), fingerprint
            else:
                found = self._match(self.summaries(key), scene.identity, record, fingerprint)
                if found is None:
                    return self._miss('no-entry', snapshotHash=snapshot_hash, positions=len(record['actions']))
                name, summary, endpoint, same = found
                if not same:
                    change = classify_compact(summary.get('components', {}), compact_components(current))
                    if not provisional:
                        return self._miss('implementation-differs', entry=name, provisionalAvailable=True, **change)
                    label = {'status': 'provisional: implementation changed since verification',
                             'verifiedImplementation': summary['implementation'], 'currentImplementation': fingerprint,
                             'entry': name, **change}
                entry, verified = self.directory / name, summary['implementation']
            compressed = _read(entry / 'manifest.json.gz', self.max_file_bytes)
            signature = _read(entry / 'manifest.mac', 64)
            if not hmac.compare_digest(signature, hmac.digest(key, compressed, 'sha256').hex().encode()):
                return self._miss('authentication-failed', entry=entry.name)
            manifest = _decode(compressed)
            if (manifest['schema'] != SCHEMA or manifest['sceneId'] != scene.identity
                    or manifest['implementation'] != verified
                    or len(manifest['states']) != len(manifest['history']) + 1
                    or len(manifest['states']) < endpoint + 1):
                return self._miss('ancestry-differs', entry=entry.name)
            if label is None and manifest['snapshotHash'] != snapshot_hash and entry.name == self._entry_name(
                    snapshot_hash, fingerprint):
                return self._miss('ancestry-differs', entry=entry.name)
            count = endpoint if position is None else position
            if type(count) is not int or not 0 <= count <= endpoint:
                raise ValueError('Invalid verified history position')
            blob = manifest['states'][count]
            if blob['file'] != f'{count}.json.gz':
                return self._miss('ancestry-differs', entry=entry.name, position=count)
            compressed_state = _read(entry / blob['file'], self.max_file_bytes)
            if hashlib.sha256(compressed_state).hexdigest() != blob['sha256']:
                return self._miss('authentication-failed', entry=entry.name, position=count)
            state = _restore_state(entry, _decode(compressed_state), self.max_file_bytes)
            options = {}
            if 'protectionContract' in record:
                from .surgical_rl_protection import restore_protection_contract
                protection, config = restore_protection_contract(scene, record['protectionContract'])
                options = {'protection': protection, 'guard_config': config}
            result = cls(scene, **options)
            result.state = state
            result.actions = json.loads(json.dumps(record['actions'][:count], allow_nan=False))
            result.history = (copy.deepcopy(manifest['history'][:count]) if include_history
                              else manifest['history'][:count])
            expected = manifest['states'][count]['stateId']
            if result.state_id != expected:
                return self._miss('state-identity-differs', entry=entry.name, position=count)
            if count == len(record['actions']) and expected != record['stateId']:
                return self._miss('endpoint-differs', entry=entry.name)
            checkpoint = record.get('checkpoint')
            if checkpoint is not None and (checkpoint.get('position') != len(record['actions'])
                                           or checkpoint.get('stateId') != record['stateId']
                                           or (count == len(record['actions'])
                                               and semantic_digest(checkpoint.get('state')) != semantic_digest(state))):
                return self._miss('checkpoint-differs', entry=entry.name)
            if semantic_digest(record) != snapshot_hash or implementation_fingerprint() != fingerprint:
                return self._miss('inputs-changed-while-loading', entry=entry.name)
            scene.require_cache_source()
        except ValueError as error:
            if 'Invalid verified history position' in str(error):
                return self._miss('position-outside-entry', position=position)
            return self._miss('unreadable-entry', error=str(error)[:200])
        except (OSError, KeyError, TypeError, ImportError, EOFError) as error:
            return self._miss('unreadable-entry', error=f'{type(error).__name__}: {error}'[:200])
        _check(check)
        try:
            os.utime(entry, None)
        except OSError:
            pass
        self.hits += 1
        self.last_miss = None
        self.last_hit = {'entry': entry.name, 'position': count, 'match': 'exact' if count == len(record['actions'])
                         and manifest['snapshotHash'] == snapshot_hash else 'prefix',
                         **({'provisional': label} if label else {})}
        if label is not None:
            result.__dict__['_provisional'] = label
        elif continue_capture and count == len(record['actions']):
            self._follow_from_entry(result, entry, manifest, count, key, fingerprint)
        return (result, manifest['history']) if include_history else result

    # -- capture --------------------------------------------------------------------------------

    def _sweep_pending(self):
        """Remove pending captures whose writing process has gone."""
        for pending in self.directory.glob('.pending-*'):
            try:
                pid = int((pending / 'owner.pid').read_text())
                os.kill(pid, 0)
            except ProcessLookupError:
                shutil.rmtree(pending, ignore_errors=True)
            except (OSError, ValueError):
                if pending.stat().st_mtime < time.time() - 86400:
                    shutil.rmtree(pending, ignore_errors=True)

    def _pending(self, owner_pid=None):
        """A private staging directory, swept once its owner process has gone (a verifier's parent owns its workers')."""
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        pending = Path(tempfile.mkdtemp(prefix='.pending-', dir=self.directory))
        pending.chmod(0o700)
        (pending / 'owner.pid').write_text(str(owner_pid or os.getpid()))
        return pending

    # -- reading entries for segmented verification ----------------------------------------------

    def _manifest(self, name, key=None):
        """The authenticated manifest of a published entry."""
        key = key or self._key()
        entry = self.directory / name
        if not name.startswith('entry-') or entry.is_symlink() or not entry.is_dir():
            raise ValueError('Unknown verified cache entry')
        compressed = _read(entry / 'manifest.json.gz', self.max_file_bytes)
        signature = _read(entry / 'manifest.mac', 64)
        if not hmac.compare_digest(signature, hmac.digest(key, compressed, 'sha256').hex().encode()):
            raise ValueError('Verified cache manifest authentication failed')
        manifest = _decode(compressed)
        if manifest.get('schema') != SCHEMA or len(manifest['states']) != len(manifest['history']) + 1:
            raise ValueError('Verified cache manifest differs')
        return entry, manifest

    def read_entry_position(self, name, position):
        """(state, stateId, history[:position], implementation) at ``position`` of an authenticated entry, of any
        implementation. The caller must still check the state's digest against its own recorded id."""
        entry, manifest = self._manifest(name)
        if type(position) is not int or not 0 <= position < len(manifest['states']):
            raise ValueError('Invalid verified history position')
        blob = manifest['states'][position]
        compressed = _read(entry / blob['file'], self.max_file_bytes)
        if hashlib.sha256(compressed).hexdigest() != blob['sha256']:
            raise ValueError('Verified cache state authentication failed')
        state = _restore_state(entry, _decode(compressed), self.max_file_bytes)
        return state, blob['stateId'], manifest['history'][:position], manifest['implementation']

    def read_entry_history(self, name, count):
        """The first ``count`` authenticated history rows of an entry."""
        return self._manifest(name)[1]['history'][:count]

    def link_entry_states(self, *, source_entry, count, destination):
        """Hard-link an entry's parts and state descriptors 0..count into ``destination``; returns their blobs."""
        entry, manifest = self._manifest(source_entry)
        for path in entry.iterdir():
            if path.name.startswith('part-') and not (destination / path.name).exists():
                os.link(path, destination / path.name)
        blobs = []
        for position, blob in enumerate(manifest['states'][:count + 1]):
            name = f'head-{position}.json.gz'
            os.link(entry / blob['file'], destination / name)
            blobs.append({'file': name, 'sha256': blob['sha256'], 'stateId': blob['stateId']})
        return blobs

    def remove_partial(self, name, *, superseded_by=None):
        """Delete a partial head entry (and its proof) once a longer seal of the same run supersedes it."""
        summaries = self.summaries()
        summary = summaries.get(name, {})
        if (summary.get('provenance') or {}).get('provenance') != 'canonical-replay-partial':
            return False
        if superseded_by is not None:
            successor = summaries.get(superseded_by, {})
            count = len(summary['stateIds'])
            if (summary['stateIds'] != successor.get('stateIds', [])[:count]
                    or summary['chain'] != successor.get('chain', [])[:count]):
                return False
        with self._locked():
            shutil.rmtree(self.directory / name, ignore_errors=True)
            (self.directory / f'proof-{name}.json').unlink(missing_ok=True)
        return True

    def remove_partials(self, scene_identity, record, keep=None):
        """Delete this implementation's partial heads of ``record`` once ``keep`` holds all of it."""
        fingerprint = implementation_fingerprint()
        context = record_context(record)
        chain = None
        removed = []
        keep = keep or self._entry_name(semantic_digest(record), fingerprint)
        for name, summary in self.summaries().items():
            if (name == keep or 'unreadable' in summary or summary.get('sceneId') != scene_identity
                    or summary.get('contextDigest') != context or summary.get('implementation') != fingerprint
                    or (summary.get('provenance') or {}).get('provenance') != 'canonical-replay-partial'):
                continue
            count = len(summary['stateIds']) - 1
            chain = chain or action_chain(record, context)
            if (count < len(chain) and summary['chain'][count] == chain[count]
                    and self.remove_partial(name, superseded_by=keep)):
                removed.append(name)
        return removed

    def _begin_replay(self, engine, record, check=None):
        """Internal staging only. No signature exists before restore validates."""
        from .surgical_engine import SurgicalEngine
        if type(engine) is not SurgicalEngine:
            self.last_skip = {'reason': 'engine-subclass'}
            return None
        pending = None
        try:
            engine.scene.require_cache_source()
            fingerprint = implementation_fingerprint()
            if fingerprint is None:
                self.last_skip = {'reason': 'fingerprint-unavailable', 'detail': globals().get('_last_unavailable')}
                return None
            key = self._key()
            self._sweep_pending()
            pending = self._pending()
            writer = _ReplayWriter(self, pending, key, fingerprint, semantic_digest(record))
            return writer
        except (OSError, ValueError, ImportError) as error:
            self.last_skip = {'reason': 'capture-not-started', 'error': str(error)[:200]}
            if pending is not None:
                shutil.rmtree(pending, ignore_errors=True)
            return None

    def _follow_from_entry(self, engine, entry, manifest, count, key, fingerprint):
        """Seed a live writer from a published entry: its first ``count + 1`` states.

        They are hard-linked from the entry when the writer first publishes,
        not at the open: linking every part of a long operation took seconds
        of a warm open. If the entry is gone by then, that publication is
        skipped with its reason.
        """
        try:
            self._sweep_pending()
            pending = self._pending()
            writer = _ReplayWriter(self, pending, key, fingerprint, None)
            writer.components = last_components()
            writer.base = (entry, [dict(blob) for blob in manifest['states'][:count + 1]])
            writer.states = [dict(blob) for blob in manifest['states'][:count + 1]]
            writer.verified_through = min(count, manifest.get('replayVerifiedThrough', len(manifest['history'])))
            writer.follow(engine)
        except (OSError, ValueError) as error:
            self.last_skip = {'reason': 'live-capture-not-started', 'error': str(error)[:200]}


class _ReplayWriter:
    def __init__(self, owner, directory, key, fingerprint, snapshot_hash):
        self.owner, self.directory, self.key = owner, directory, key
        self.fingerprint, self.snapshot_hash = fingerprint, snapshot_hash
        self.components = dict(globals().get('_last_components', {}))
        self.states = []
        self.closed = False
        self.engine_id = None
        self.verified_through = None
        # Bytes in the cache directory as last counted, plus this writer's
        # writes since. Recounting the whole tree before every one of the
        # thousands of part files of a long episode made capture quadratic.
        self._used = None
        self._writes_since_count = 0
        self.base = None  # (entry, state blobs) still to be hard-linked from a published entry.

    def _materialize_base(self):
        """Hard-link the seeding entry's parts and states into this writer's directory (once)."""
        if self.base is None:
            return
        entry, blobs = self.base
        for path in entry.iterdir():
            if path.name.startswith('part-'):
                try:
                    os.link(path, self.directory / path.name)
                except FileExistsError:
                    pass  # Content-addressed: the same bytes were captured here already.
        for blob in blobs:
            os.link(entry / blob['file'], self.directory / blob['file'])
        self.base = None

    def abort(self, reason=None, **evidence):
        if reason is not None:
            self.owner.last_skip = {'reason': reason, **evidence}
        if not self.closed:
            shutil.rmtree(self.directory, ignore_errors=True)
            self.closed = True

    # Recount the real directory at least this often, so writers in other
    # processes cannot carry the total far past the disk budget unnoticed.
    _RECOUNT_WRITES = 128

    def _write(self, name, data):
        with self.owner._locked():
            if (self._used is None or self._used + len(data) > self.owner.max_disk_bytes
                    or self._writes_since_count >= self._RECOUNT_WRITES):
                if not self.owner._room(len(data), self.directory):
                    raise _BudgetExhausted(self.owner._bytes(), len(data), self.owner.max_disk_bytes)
                self._used = self.owner._bytes()
                self._writes_since_count = 0
            fd = os.open(self.directory / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(data)
            self._used += len(data)
            self._writes_since_count += 1

    def capture(self, engine, check=None, state_id=None):
        """Store the engine's state fields; ``state_id`` is the engine's own id of this state when known."""
        _check(check)
        if self.closed:
            return
        try:
            fields = {}
            total = _state_overhead(engine.state)
            for field, value in engine.state.items():
                compressed, size = _encode_sized(value)
                total += size
                if total > MAX_JSON_BYTES:
                    self.abort('state-over-size-limit', position=len(self.states), stateBytes=total,
                               limitBytes=MAX_JSON_BYTES, field=field)
                    return
                digest = hashlib.sha256(compressed).hexdigest()
                part_name = 'part-' + digest + '.json.gz'
                # Content addressing stays inside this private, unpublished
                # entry. Repeated large topology fields consume disk once.
                if not (self.directory / part_name).exists():
                    self._write(part_name, compressed)
                fields[field] = {'file': part_name, 'sha256': digest, 'uncompressedBytes': size}
            data = _encode({'schema': STATE_SCHEMA, 'fields': fields})
            name = str(len(self.states)) + '.json.gz'
            self._write(name, data)
            self.states.append({'file': name, 'sha256': hashlib.sha256(data).hexdigest(),
                                'stateId': engine.state_id if state_id is None else state_id})
        except _BudgetExhausted as error:
            self.abort('disk-budget-exhausted', position=len(self.states), usedBytes=error.used,
                       incomingBytes=error.incoming, budgetBytes=error.budget, evicted=getattr(self.owner, 'evicted', []))
        except (OSError, ValueError, ImportError) as error:
            self.abort('capture-failed', position=len(self.states), error=str(error)[:200])
        _check(check)

    def _publish_copy(self, engine, record, snapshot_hash, provenance, chain=None):
        """Sign a manifest and summary for this record and place them, with its states, as an entry.

        ``chain`` lists the captured state blobs of this history in order (default: the
        states captured so far); they are linked under their position names.
        """
        self._materialize_base()
        count = len(engine.actions)
        chain = self.states[:count + 1] if chain is None else chain
        placed = [{**blob, 'file': f'{k}.json.gz'} for k, blob in enumerate(chain)]
        data = _encode({'schema': SCHEMA, 'sceneId': engine.scene.identity,
                        'implementation': self.fingerprint, 'snapshotHash': snapshot_hash,
                        'states': placed, 'history': engine.history[:count],
                        **provenance})
        context = record_context(record)
        summary = _encode({'schema': SUMMARY_SCHEMA, 'sceneId': engine.scene.identity,
                           'implementation': self.fingerprint, 'components': compact_components(self.components),
                           'snapshotHash': snapshot_hash, 'contextDigest': context,
                           'chain': action_chain(record, context),
                           'stateIds': [blob['stateId'] for blob in placed],
                           'provenance': provenance})
        destination = self.owner.directory / self.owner._entry_name(snapshot_hash, self.fingerprint)
        staging = self.owner._pending()
        try:
            for path in self.directory.iterdir():
                if path.name.startswith('part-'):
                    os.link(path, staging / path.name)
            for blob, target in zip(chain, placed):
                os.link(self.directory / blob['file'], staging / target['file'])
            for name, value in (('manifest.json.gz', data),
                                ('manifest.mac', hmac.digest(self.key, data, 'sha256').hex().encode()),
                                ('summary.json.gz', summary),
                                ('summary.mac', hmac.digest(self.key, summary, 'sha256').hex().encode())):
                fd = os.open(staging / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(value)
            (staging / 'owner.pid').unlink()
            with self.owner._locked():
                if not self.owner._room(len(data) + len(summary), staging):
                    raise _BudgetExhausted(self.owner._bytes(), len(data) + len(summary), self.owner.max_disk_bytes)
                if destination.exists():
                    shutil.rmtree(destination)
                os.replace(staging, destination)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        self.owner.publications += 1
        self.owner.last_skip = None
        return destination

    def _fingerprint_problem(self):
        current = implementation_fingerprint()
        if current == self.fingerprint:
            return None
        if current is None:
            return {'reason': 'fingerprint-unavailable', 'detail': globals().get('_last_unavailable')}
        change = classify_change(self.components, last_components())
        kind = ('module-level container mutated at runtime' if change['runtimeContainerMutated']
                and not change['codeChanged'] else 'code changed')
        return {'reason': 'implementation-changed', 'kind': kind, **change}

    def publish(self, engine, record, check=None, *, keep=False):
        _check(check)
        if self.closed:
            return
        try:
            engine.scene.require_cache_source()
            problem = self._fingerprint_problem()
            if problem is not None:
                self.abort(**problem)
                return
            if semantic_digest(record) != self.snapshot_hash:
                self.abort('snapshot-changed')
                return
            if len(self.states) != len(engine.actions) + 1:
                self.abort('state-count-differs', states=len(self.states), actions=len(engine.actions))
                return
            self.verified_through = len(engine.actions)
            self._publish_copy(engine, record, self.snapshot_hash,
                               {'provenance': 'canonical-replay', 'replayVerifiedThrough': len(engine.actions)})
        except _BudgetExhausted as error:
            self.abort('disk-budget-exhausted', usedBytes=error.used, incomingBytes=error.incoming,
                       budgetBytes=error.budget)
            return
        except (OSError, ValueError, ImportError) as error:
            self.abort('publish-failed', error=str(error)[:200])
            return
        _check(check)
        if not keep:
            shutil.rmtree(self.directory, ignore_errors=True)
            self.closed = True

    # -- live continuation --------------------------------------------------------------------

    def follow(self, engine):
        """Capture each later canonical step that continues this writer's last state.

        The bridge may commit a step on a transactional copy of the engine, so
        lineage, not object identity, decides: a step is captured only when its
        recorded ``stateBefore`` is the writer's last state id. ``publish_live``
        re-checks every captured state id against the engine's own receipts.
        """
        if self.closed or len(self.states) != len(engine.actions) + 1 or self.states[-1]['stateId'] != engine.state_id:
            self.abort('live-capture-not-aligned')
            return
        engine.__dict__['_verified_writer'] = self

    def after_step(self, engine, before_id=None):
        """Called by SurgicalEngine.step after a committed transition of an engine carrying this writer."""
        if self.closed or '_provisional' in engine.__dict__:
            return
        if not engine.history or not isinstance(engine.history[-1], dict):
            return
        known = {blob['stateId'] for blob in self.states}
        if engine.history[-1].get('stateBefore') not in known or engine.history[-1].get('stateAfter') in known:
            return  # Not a continuation of a captured state, or already captured.
        # The committed step's stateAfter is the id of this unchanged state.
        self.capture(engine, state_id=engine.history[-1].get('stateAfter'))
        snapshots = getattr(self.owner, 'snapshots', None)
        if snapshots is not None and not self.closed:
            # Compact periodic snapshots let any later verification of this recording run in segments
            # (surgical_segmented_verification); they are untrusted until a verifier checks them.
            snapshots.after_live_step(engine)

    def publish_live(self, engine, record):
        """Publish the followed engine's current history for a saved checkpoint record. Returns the entry or None."""
        if self.closed:
            self.owner.last_skip = self.owner.last_skip or {'reason': 'live-capture-closed'}
            return None
        if '_provisional' in engine.__dict__:
            self.owner.last_skip = {'reason': 'provisional-state-never-published'}
            return None
        try:
            problem = self._fingerprint_problem()
            if problem is not None:
                self.abort(**problem)
                return None
            if record['actions'] != engine.actions or record['stateId'] != engine.state_id:
                self.owner.last_skip = {'reason': 'saved-record-differs-from-live-engine'}
                return None
            by_state = {blob['stateId']: blob for blob in self.states}
            ids = ([engine.history[0].get('stateBefore')] if engine.history else [engine.state_id]) + [
                row.get('stateAfter') if isinstance(row, dict) else None for row in engine.history]
            chain = [by_state.get(state_id) for state_id in ids]
            if len(ids) != len(engine.actions) + 1 or None in chain or ids[-1] != engine.state_id:
                self.owner.last_skip = {'reason': 'live-capture-does-not-match-this-history',
                                        'missingStates': sum(blob is None for blob in chain), 'actions': len(engine.actions)}
                return None
            return self._publish_copy(engine, record, semantic_digest(record),
                                      {'provenance': 'canonical-replay-then-live-canonical-steps',
                                       'replayVerifiedThrough': self.verified_through}, chain)
        except _BudgetExhausted as error:
            self.owner.last_skip = {'reason': 'disk-budget-exhausted', 'usedBytes': error.used,
                                    'incomingBytes': error.incoming, 'budgetBytes': error.budget}
        except (OSError, ValueError, ImportError) as error:
            self.owner.last_skip = {'reason': 'publish-failed', 'error': str(error)[:200]}
        return None


class _BudgetExhausted(ValueError):
    def __init__(self, used, incoming, budget):
        super().__init__('Verified cache disk budget exhausted')
        self.used, self.incoming, self.budget = used, incoming, budget


def publish_live(engine, record):
    """Publish a followed engine's history for a just-saved checkpoint record; returns a status dict."""
    writer = engine.__dict__.get('_verified_writer')
    if writer is None:
        reason = 'provisional-state-never-published' if '_provisional' in engine.__dict__ else 'no-live-capture'
        return {'published': False, 'reason': reason}
    destination = writer.publish_live(engine, record)
    return ({'published': True, 'entry': destination.name, 'positions': len(engine.actions)} if destination else
            {'published': False, **(writer.owner.last_skip or {'reason': 'unknown'})})
