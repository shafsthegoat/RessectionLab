"""Resumable, segmented verification of a recorded surgical trajectory, sealed into the verified cache.

A recorded branch (``actions`` and the endpoint ``stateId``) is accepted under
this checkout's implementation when replaying its actions from intact anatomy
reproduces it. This module proves that in pieces that can be resumed and run on
several cores, and seals the result as an ordinary signed cache entry, so a
later open is one authenticated read (``VerifiedSurgicalCache.restore``).

Proof by induction over segments ``[s_0, s_1], (s_1, s_2], ...`` with
``s_0`` = 0 (intact anatomy) or the end of a sealed head of this implementation:

* Segment 0 starts from intact anatomy (or a sealed head, which an earlier run
  of this implementation reached the same way).
* Segment i > 0 starts from a recorded snapshot at ``s_i``. Its state must have
  the recorded state id at ``s_i`` (a snapshot whose digest differs is
  rejected), its action prefix is the record's, and its history rows before
  ``s_i`` are *seed rows* (``SeedRow``): every field a transition reads is
  logged, any field the source does not hold aborts the segment, and the parent
  later requires each logged value to equal, byte for byte and type for type,
  the row that the earlier segment produced.
* Each segment replays with the step loop of ``SurgicalEngine.restore``
  (``replay_segment``) and must reproduce every recorded state id on its way,
  including the one at its end.
* At each seam the parent requires: the end state id of segment i-1 equals the
  start state id of segment i; their *order digests* (JSON in dict insertion
  order) are equal; and segment i-1's end state holds only exact JSON types with
  no shared containers, so the JSON-loaded start state is the same Python value
  the sequential replay holds. Optionally segment i-1 runs ``overlap`` actions
  past the seam with its warm process caches, and those ids must equal segment
  i's, an empirical check of the remaining assumption below.
* All segments must report this implementation's fingerprint, and the parent
  re-checks it before sealing.

Assumption that remains (it is the verified cache's own): an engine rebuilt
from (state, actions, history) behaves like the one that computed that state.
Engine attributes outside these are process caches keyed by content (occupancy,
cell cover, shifted occupancy, geometry, native resident) or flags that the
replay loop sets itself (``_restoring_legacy_guard_partial``) or that replay
does not read (``_legacy_guard_partial_actions``); see
``docs/operative-rehearsal-resume.md`` for the list and the evidence.

Only when every segment and seam passes is the trajectory sealed (provenance
``segmented-canonical-replay``), with a proof receipt (``proof-ENTRY.json`` in
the cache directory, its digest bound in the signed manifest). Segment 0 seals
partial heads every ``seal_every`` actions; a later run resumes from the
longest head of this implementation. A source edit is noticed within one action
(a cheap stamp of the package sources); if the implementation fingerprint
changed, the run stops at once with the changed modules, keeping the heads
already sealed.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import queue as queue_module
import shutil
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

from .core import semantic_digest
from .surgical_removal_field import state_for_export
from . import surgical_verified_cache as vc

SNAPSHOT_SCHEMA = 'resectionlab.surgical-segment-snapshot.v1'
PROOF_SCHEMA = 'resectionlab.segmented-verification-proof.v1'
PARTIAL = 'canonical-replay-partial'
SEGMENTED = 'segmented-canonical-replay'
RECEIPT_SEED_FIELDS = ('action', 'status', 'reason', 'stateBefore', 'stateAfter')
SOURCE_ROOT = Path(__file__).resolve().parent


class VerificationStopped(Exception):
    """The verification stopped; ``evidence['reason']`` names why."""

    def __init__(self, reason, **evidence):
        self.evidence = {'reason': reason, **evidence}
        super().__init__(json.dumps(self.evidence, sort_keys=True, default=str))


class SeedHistoryRead(BaseException):
    """A transition read a field of a history row before its segment that the segment's source does not hold.

    A BaseException, so the engine's domain handlers cannot turn it into a refusal.
    """


# -- exact values ------------------------------------------------------------------------------

def order_digest(value):
    """SHA-256 of the JSON text in insertion order (the state id sorts keys; this one does not)."""
    return hashlib.sha256(json.dumps(state_for_export(value) if type(value) is dict else value,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


# NumPy float64 scalars a seam state may hold, by path ('*' matches one segment), each with the reason the
# exact-type readers of that path cannot branch on float64 against float. A sequential replay holds float64
# where a segment rebuilt from JSON holds float, and exact-type gates elsewhere (``type(x) is float`` in
# surgical_world_state._escape_value, surgical_effects._overflow, Resident.load) would take different
# branches. Empty: the one path seen on the real operation (operativeExposureV1/objects/*/surfaceOffsetMm)
# is now written as a built-in float at its source.
NUMPY_FLOAT64_ALLOWLIST = {}


def _allowlisted(path, allowlist):
    parts = path.split('/')
    for pattern in allowlist:
        wanted = pattern.split('/')
        if len(wanted) == len(parts) and all(w == '*' or w == p for w, p in zip(wanted, parts)):
            return True
    return False


def json_exact(value, scalars=None, *, accept_float64=False, allowlist=None):
    """None when a JSON round trip returns ``value`` unchanged as a Python value, else (path, why).

    Unchanged means exact dict/list/str/int/bool/None/finite float types and no
    container reached twice (aliasing does not survive a round trip). With a
    ``scalars`` list, a finite NumPy float64 (a ``float`` subclass with the same
    IEEE value, which JSON loads as a plain float) is accepted only at a path of
    ``allowlist`` (default ``NUMPY_FLOAT64_ALLOWLIST``), or anywhere with
    ``accept_float64``, and its path is appended to ``scalars``; elsewhere it is
    a problem.
    """
    allowlist = NUMPY_FLOAT64_ALLOWLIST if allowlist is None else allowlist
    seen = set()
    stack = [(value, None, None)]
    parents = {}
    while stack:
        item, parent, key = stack.pop()
        kind = type(item)
        if kind is dict or kind is list:
            if id(item) in seen:
                return _path(parents, parent, key), 'shared ' + kind.__name__
            seen.add(id(item))
            parents[id(item)] = (parent, key)
            if kind is dict:
                for name, child in item.items():
                    if type(name) is not str:
                        return _path(parents, id(item), name), 'non-string key'
                    stack.append((child, id(item), name))
            else:
                stack.extend((child, id(item), index) for index, child in enumerate(item))
        elif kind is float:
            if not math.isfinite(item):
                return _path(parents, parent, key), 'non-finite float'
        elif (scalars is not None and isinstance(item, float) and kind.__name__ == 'float64'
              and kind.__module__ == 'numpy' and math.isfinite(item)):
            path = _path(parents, parent, key)
            if not (accept_float64 or _allowlisted(path, allowlist)):
                return path, 'float64 (NumPy scalar without an allowlist entry)'
            scalars.append(path)
        elif not (kind is str or kind is int or kind is bool or item is None):
            return _path(parents, parent, key), kind.__name__
    return None


def _path(parents, parent, key):
    parts = [] if key is None else [key]
    while parent is not None:
        parent, key = parents[parent]
        if key is not None:
            parts.append(key)
    return '/' + '/'.join(str(part) for part in reversed(parts))


def _value_digest(value):
    # History-row values: a finite float64 digests as its float (unchanged behaviour). Transitions read a
    # row's logged fields (status and reason on the real operation), not exact float types; the seam state
    # check below has no such allowance.
    problem = json_exact(value, [], accept_float64=True)
    return 'inexact:' + problem[1] + ' at ' + problem[0] if problem else order_digest(value)


# -- seed history rows ------------------------------------------------------------------------

class SeedRow(dict):
    """A history row before a segment's start: only reads of the fields it holds are answered, and logged.

    Whole-row operations (iteration, length, equality, copying, encoding,
    mutation) and fields it does not hold raise ``SeedHistoryRead``.
    """
    __slots__ = ('_position', '_reads')

    def __init__(self, position, fields, reads):
        dict.__init__(self, fields)
        self._position = position
        self._reads = reads

    def _read(self, key):
        if type(key) is not str or not dict.__contains__(self, key):
            raise SeedHistoryRead(f'history row {self._position} (before this segment) field {key!r} '
                                  'is not held by the segment source')
        value = dict.__getitem__(self, key)
        self._reads.setdefault(self._position, {})[key] = _value_digest(value)
        return value

    def __getitem__(self, key):
        return self._read(key)

    def get(self, key, default=None):
        return self._read(key)

    def __contains__(self, key):
        self._read(key)
        return True

    def _refuse(self, *args, **kwargs):
        raise SeedHistoryRead(f'history row {self._position} (before this segment) was used as a whole')

    __iter__ = __len__ = __eq__ = __ne__ = __repr__ = __reversed__ = _refuse
    keys = items = values = copy = __copy__ = __deepcopy__ = __reduce__ = __reduce_ex__ = _refuse
    __setitem__ = __delitem__ = pop = popitem = setdefault = update = clear = _refuse
    __or__ = __ror__ = __ior__ = __getstate__ = _refuse
    __hash__ = None


def seed_history(start, exact_rows, receipt_rows, reads):
    """Seed rows for positions 0..start-1: exact rows where a source holds them, else the receipt's fields."""
    rows = []
    for position in range(start):
        fields = exact_rows.get(position)
        if fields is None:
            receipt = receipt_rows.get(position)
            fields = {} if receipt is None else {k: receipt[k] for k in RECEIPT_SEED_FIELDS if k in receipt}
        rows.append(SeedRow(position, fields, reads))
    return rows


# -- source stamp ------------------------------------------------------------------------------

class SourceStamp:
    """Cheap per-action test for an edited package source (names, sizes, modification times)."""

    def __init__(self, root=SOURCE_ROOT):
        self.root = Path(root)
        self.value = self._read()

    def _read(self):
        rows = []
        for entry in sorted(os.scandir(self.root), key=lambda e: e.name):
            if entry.name.endswith('.py'):
                info = entry.stat()
                rows.append((entry.name, info.st_size, info.st_mtime_ns))
        return tuple(rows)

    def changed(self):
        current = self._read()
        if current == self.value:
            return False
        self.value = current
        return True


def implementation_problem(fingerprint, components):
    """None while the implementation fingerprint is ``fingerprint``, else the reason and changed modules."""
    current = vc.implementation_fingerprint()
    if current == fingerprint:
        return None
    if current is None:
        return {'reason': 'fingerprint-unavailable', 'detail': getattr(vc, '_last_unavailable', None)}
    return {'reason': 'implementation-changed', **vc.classify_change(components, vc.last_components())}


# -- recorded identities and the record ---------------------------------------------------------

def receipt_rows(receipt):
    """Receipt rows by history position (0-based) from a package receipt (``PACKAGE.json``)."""
    if not receipt:
        return {}
    return {row['index'] - 1: row for row in receipt.get('actions', []) if isinstance(row.get('index'), int)}


def recorded_ids(record, receipt=None):
    """Recorded state id at each position: receipt rows, its parent, and the record endpoint."""
    ids = {}
    if receipt:
        parent = receipt.get('parent') or {}
        if 'position' in parent and 'stateId' in parent:
            ids[parent['position']] = parent['stateId']
        for row in receipt.get('actions', []):
            if 'stateBefore' in row and isinstance(row.get('index'), int):
                ids.setdefault(row['index'] - 1, row['stateBefore'])
            if 'stateAfter' in row and isinstance(row.get('index'), int):
                ids[row['index']] = row['stateAfter']
    ids[len(record['actions'])] = record['stateId']
    return ids


def head_record(record, count, state_id):
    """The record of the first ``count`` actions (a partial head), with its recorded endpoint."""
    head = {key: value for key, value in record.items() if key not in ('checkpoint', 'provisional')}
    head['actions'] = record['actions'][:count]
    head['stateId'] = state_id
    if 'legacyGuardPartialActions' in head:
        head['legacyGuardPartialActions'] = [i for i in head['legacyGuardPartialActions'] if i < count]
    return head


def prefix_chain(scene_id, actions):
    """Digest binding a scene and an action prefix, for snapshots written without the branch record."""
    current = hashlib.sha256(('snapshot-prefix:' + scene_id).encode()).hexdigest()
    chain = [current]
    for action in actions:
        current = hashlib.sha256((current + semantic_digest(action)).encode()).hexdigest()
        chain.append(current)
    return chain


# -- compact snapshots ---------------------------------------------------------------------------

class SnapshotStore:
    """Compressed state snapshots every ``every`` actions: state, its id, the action-prefix digest and the history.

    Snapshots are not trusted. A verifier admits one only when its state's
    digest equals the recorded id at its position, and checks every history
    field a transition reads against the earlier segment's own rows.
    """

    def __init__(self, directory, every=50):
        self.directory = Path(directory)
        self.every = int(every)
        self.last_error = None

    def _folder(self, scene_id):
        return self.directory / hashlib.sha256(scene_id.encode()).hexdigest()[:16]

    def write(self, engine, position, state_id, history=None, history_from=0, chain=None):
        """Write one snapshot; returns its path and size. ``history`` rows are from ``history_from`` to ``position``."""
        folder = self._folder(engine.scene.identity)
        folder.mkdir(parents=True, exist_ok=True)
        name = f'{position:06d}-{state_id.split(":")[-1][:16]}.json.gz'
        existing = _snapshot_header(folder / name) if (folder / name).exists() else None
        if existing is not None and existing.get('historyFrom', position) <= history_from:
            # The same state is already held with at least as much exact history.
            return folder / name, (folder / name).stat().st_size, None
        rows = engine.history[history_from:position] if history is None else history
        payload = {'schema': SNAPSHOT_SCHEMA, 'sceneId': engine.scene.identity, 'position': position,
                   'stateId': state_id,
                   'prefix': (chain or prefix_chain(engine.scene.identity, engine.actions[:position]))[position],
                   'historyFrom': history_from, 'history': rows, 'state': state_for_export(engine.state)}
        raw = json.dumps(payload, separators=(',', ':'), allow_nan=False).encode()
        data = gzip.compress(raw, compresslevel=6, mtime=0)
        temporary = folder / ('.' + name + f'.{os.getpid()}.tmp')
        temporary.write_bytes(data)
        os.replace(temporary, folder / name)
        return folder / name, len(data), len(raw)

    def after_live_step(self, engine):
        """Called after each captured live step (``_ReplayWriter.after_step``); writes every ``every`` actions."""
        position = len(engine.actions)
        if self.every <= 0 or position == 0 or position % self.every:
            return None
        try:
            state_id = engine.history[-1]['stateAfter']
            return self.write(engine, position, state_id)
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.last_error = f'{type(error).__name__}: {error}'[:300]
            return None

    def available(self, scene_id, record):
        """Snapshot files that hold a prefix of ``record``: {position: (path, stateId, historyFrom)}."""
        folder = self._folder(scene_id)
        found = {}
        if not folder.is_dir():
            return found
        chain = None
        for path in sorted(folder.glob('*.json.gz')):
            try:
                position = int(path.name.split('-', 1)[0])
            except ValueError:
                continue
            if not 0 < position <= len(record['actions']):
                continue
            header = _snapshot_header(path)
            if header is None or header.get('schema') != SNAPSHOT_SCHEMA or header.get('sceneId') != scene_id:
                continue
            if chain is None:
                chain = prefix_chain(scene_id, record['actions'])
            if header.get('position') == position and header.get('prefix') == chain[position]:
                found[position] = (path, header['stateId'], header.get('historyFrom', position))
        return found


def _snapshot_header(path):
    """The snapshot's leading fields, read without decoding its state."""
    try:
        with gzip.open(path, 'rb') as stream:
            head = stream.read(4096).decode('utf-8', 'replace')
    except (OSError, EOFError):
        return None
    cut = head.find('"history":')
    if cut < 0:
        return None
    try:
        return json.loads(head[:cut].rstrip(', ') + '}')
    except ValueError:
        return None


def read_snapshot(path):
    with gzip.open(path, 'rb') as stream:
        return json.loads(stream.read())


def configured_snapshots(directory, every=None):
    """A live snapshot store for a bridge cache root, or None (RESSECTIONLAB_SEGMENT_SNAPSHOT_EVERY=0 disables)."""
    if directory is None:
        return None
    if every is None:
        try:
            every = int(os.environ.get('RESSECTIONLAB_SEGMENT_SNAPSHOT_EVERY', '50'))
        except ValueError:
            every = 50
    return SnapshotStore(directory, every) if every > 0 else None


# -- planning ------------------------------------------------------------------------------------

def plan_cuts(start, end, available, weights, parts):
    """Cut positions start < c_1 < ... < end from ``available`` into at most ``parts`` segments,
    minimising the largest summed weight of a segment (weights[p] is the cost of the action ending at p)."""
    points = [start] + sorted(p for p in set(available) if start < p < end) + [end]
    prefix = {start: 0.}
    total = 0.
    for p in range(start + 1, end + 1):
        total += weights.get(p, 1.)
        prefix[p] = total
    cost = lambda a, b: prefix[b] - prefix[a]
    n = len(points)
    parts = max(1, min(parts, n - 1))
    inf = float('inf')
    best = [[inf] * n for _ in range(parts + 1)]
    back = [[None] * n for _ in range(parts + 1)]
    best[0][0] = 0.
    for k in range(1, parts + 1):
        for j in range(1, n):
            for i in range(j):
                if best[k - 1][i] == inf:
                    continue
                value = max(best[k - 1][i], cost(points[i], points[j]))
                if value < best[k][j]:
                    best[k][j], back[k][j] = value, i
    chosen = min(range(1, parts + 1), key=lambda k: (best[k][n - 1], k))
    cuts, j, k = [points[n - 1]], n - 1, chosen
    while k > 0:
        j = back[k][j]
        cuts.append(points[j])
        k -= 1
    return sorted(cuts), best[chosen][n - 1]


def _states_header(line):
    """position and stateId of one ``*.states.jsonl.gz`` line, without decoding its state."""
    cut = line.find('"state":')
    return json.loads(line[:cut].rstrip(', ') + '}') if cut > 0 else json.loads(line)


# -- the segment worker ---------------------------------------------------------------------------

def load_record(package):
    """(record, receipt) of a saved package's selected branch, without building its scene."""
    from .imaging import read_case_artifacts
    package = Path(package)
    toolbox = read_case_artifacts(package)['surgical_toolbox']
    receipt_path = package.with_suffix('.json')
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else None
    return toolbox['branches'][toolbox['branchId']], receipt


def load_package(package):
    """(scene, record, receipt) of a saved package's selected branch."""
    from .imaging import read_case_artifacts
    from .surgical_environment import load_environment
    package = Path(package)
    branch = read_case_artifacts(package)['surgical_toolbox']['branchId']
    record, receipt = load_record(package)
    return load_environment(package, branch_id=branch), record, receipt


def _scene_for(spec):
    if 'package' in spec:
        return load_package(spec['package'])[0]
    module, name = spec['factory'].split(':')
    import importlib
    return getattr(importlib.import_module(module), name)()


def engine_options(scene, record):
    options = {}
    if 'protectionContract' in record:
        from .surgical_rl_protection import restore_protection_contract
        protection, config = restore_protection_contract(scene, record['protectionContract'])
        options = {'protection': protection, 'guard_config': config}
    return options


def intact_engine(scene, record):
    """Intact anatomy through ``SurgicalEngine.restore`` of the empty head, so its admission checks apply."""
    from .surgical_engine import SurgicalEngine
    if 'cranialStagesContract' in record:
        raise VerificationStopped('cranial-stage-proof-requires-replay')
    legacy = record.get('legacyGuardPartialActions', [])
    if (type(legacy) is not list or any(type(i) is not int or not 0 <= i < len(record['actions']) for i in legacy)
            or record.get('hardConstraintPolicy') not in (None, 'atomic-protection-v1')):
        raise VerificationStopped('invalid-hard-constraint-policy')
    probe = SurgicalEngine(scene, **engine_options(scene, record))
    zero = head_record(record, 0, probe.state_id)
    zero.pop('legacyGuardPartialActions', None)
    return SurgicalEngine.restore(scene, zero)


def replay_segment(engine, record, start, end, on_step):
    """``SurgicalEngine.restore``'s step loop for recorded actions start+1..end (positions), same flags and checks.

    ``on_step(position, outcome)`` runs after each committed action and may raise to stop.
    """
    legacy = set(record.get('legacyGuardPartialActions', []))
    historical = 'hardConstraintPolicy' not in record
    stored = (any(engine._configures_tissue_v4(a) for a in record['actions'][start:end])
              and engine._recorded_surface_green(record))
    for index in range(start, end):
        action = record['actions'][index]
        engine._restoring_legacy_guard_partial = historical or index in legacy
        try:
            outcome = engine._step_recorded(action, stored_surface_green=stored)
        finally:
            engine.__dict__.pop('_restoring_legacy_guard_partial', None)
        if outcome['status'] == 'rejected':
            raise VerificationStopped('saved-action-no-longer-replays', position=index + 1,
                                      refusal=str(outcome.get('reason'))[:300])
        if outcome['status'] == 'partial' and outcome.get('reasonCode') == 'PROTECTED_STRUCTURE':
            engine._legacy_guard_partial_actions = engine._legacy_guard_partial_actions | {index}
        if len(engine.actions) != index + 1:
            raise VerificationStopped('action-count-differs', position=index + 1, actions=len(engine.actions))
        on_step(index + 1, outcome)


def _row_digests(row):
    return {key: _value_digest(value) for key, value in row.items()}


def _start_engine(task, scene, record, cache, reads):
    """The engine at the segment start and a description of how it was placed."""
    from .surgical_engine import SurgicalEngine
    source = task['source']
    start = task['start']
    expected = task['expected']
    engine = intact_engine(scene, record)
    if source['kind'] == 'intact':
        if start != 0:
            raise VerificationStopped('intact-start-not-at-zero', start=start)
        if expected.get(0) is not None and engine.state_id != expected[0]:
            raise VerificationStopped('intact-state-differs-from-recording', expected=expected[0], actual=engine.state_id)
        return engine, {'kind': 'intact'}, None
    if source['kind'] == 'head':
        head = head_record(record, start, source['stateId'])
        restored = cache.restore(SurgicalEngine, scene, head, include_history=False)
        if restored is None:
            raise VerificationStopped('sealed-head-unreadable', entry=source['entry'], miss=cache.last_miss)
        return restored, {'kind': 'head', 'entry': source['entry']}, None
    exact_rows = {}
    if source['kind'] == 'entry':
        state, declared, history, implementation = cache.read_entry_position(source['entry'], start)
        exact_rows = dict(enumerate(history))
        described = {'kind': 'entry', 'entry': source['entry'], 'implementation': implementation}
    elif source['kind'] == 'snapshot':
        snapshot = read_snapshot(source['path'])
        if (snapshot.get('schema') != SNAPSHOT_SCHEMA or snapshot.get('position') != start
                or snapshot.get('sceneId') != record['sceneId']
                or snapshot.get('prefix') != prefix_chain(record['sceneId'], record['actions'][:start])[start]):
            raise VerificationStopped('snapshot-does-not-belong-to-this-record', path=source['path'])
        state, declared = snapshot['state'], snapshot['stateId']
        exact_rows = {snapshot['historyFrom'] + k: row for k, row in enumerate(snapshot['history'])}
        described = {'kind': 'snapshot', 'path': source['path']}
    elif source['kind'] == 'states-file':
        state = declared = None
        with gzip.open(source['path'], 'rt') as stream:
            for line in stream:
                if _states_header(line).get('position') == start:
                    row = json.loads(line)
                    state, declared = row['state'], row['stateId']
                    break
        if state is None:
            raise VerificationStopped('states-file-has-no-position', path=source['path'], position=start)
        described = {'kind': 'states-file', 'path': source['path']}
    elif source['kind'] == 'checkpoint':
        from .imaging import read_case_artifacts
        toolbox = read_case_artifacts(Path(source['path']))['surgical_toolbox']
        saved = toolbox['branches'][toolbox['branchId']]
        checkpoint = saved['checkpoint']
        if (checkpoint['position'] != start or saved['actions'] != record['actions'][:start]
                or saved['sceneId'] != record['sceneId']):
            raise VerificationStopped('checkpoint-not-on-this-branch', path=source['path'])
        state, declared = checkpoint['state'], checkpoint['stateId']
        described = {'kind': 'checkpoint', 'path': source['path']}
    else:
        raise VerificationStopped('unknown-source', kind=source['kind'])
    engine.state = state
    engine.actions = json.loads(json.dumps(record['actions'][:start], allow_nan=False))
    engine.history = seed_history(start, exact_rows, task['receiptRows'], reads)
    actual = engine.state_id
    want = expected.get(start)
    if want is None or actual != want or declared != want:
        raise VerificationStopped('snapshot-digest-differs-from-recorded-id', position=start, recorded=want,
                                  declared=declared, computed=actual, source=described)
    described['exactHistoryRows'] = len(exact_rows)
    return engine, described, order_digest(engine.state)


def run_segment(task, report=None, scene=None):
    """Verify one segment; returns its result row (never raises for a verification failure)."""
    began = time.perf_counter()
    reads = {}
    stamp = SourceStamp()
    cache = vc.VerifiedSurgicalCache(task['cacheDirectory'], max_disk_bytes=task['maxDiskBytes'])
    index, start, end = task['index'], task['start'], task['end']
    result = {'index': index, 'start': start, 'end': end, 'pid': os.getpid()}
    writer = None
    sealed = {'entry': None, 'position': None, 'previous': None}
    try:
        fingerprint = vc.implementation_fingerprint()
        components = vc.last_components()
        result['implementation'] = fingerprint
        if fingerprint is None or fingerprint != task['implementation']:
            raise VerificationStopped('worker-implementation-differs', worker=fingerprint, parent=task['implementation'],
                                      **vc.classify_change(task.get('components', {}), components))
        record = task['record']
        if scene is None:
            scene = _scene_for(task['scene'])
        if scene.identity != record['sceneId']:
            raise VerificationStopped('scene-differs', scene=scene.identity, record=record['sceneId'])
        task = {**task, 'expected': {int(k): v for k, v in task['expected'].items()},
                'receiptRows': {int(k): v for k, v in task['receiptRows'].items()}}
        expected = task['expected']
        loaded = time.perf_counter()
        engine, described, start_order = _start_engine(task, scene, record, cache, reads)
        result.update(source=described, startStateId=engine.state_id, startOrderDigest=start_order,
                      placeSeconds=round(time.perf_counter() - began, 2), loadSeconds=round(loaded - began, 2))
        key = cache._key()
        pending = cache._pending(owner_pid=task['ownerPid'])
        writer = vc._ReplayWriter(cache, pending, key, fingerprint, semantic_digest(record))
        writer.components = components
        states = {}
        if described['kind'] == 'head':
            for position, blob in enumerate(cache.link_entry_states(source_entry=task['source']['entry'],
                                                                     count=start, destination=pending)):
                states[position] = blob
            writer.states = [states[p] for p in range(start + 1)]
        elif start == 0:
            writer.capture(engine, state_id=engine.state_id)
            if writer.closed:
                raise VerificationStopped('capture-stopped', **(cache.last_skip or {}))
            states[0] = writer.states[-1]
        snapshots = SnapshotStore(task['snapshotDirectory'], task['snapshotEvery']) if task.get('snapshotDirectory') else None
        if snapshots is not None and snapshots.every == 0:
            snapshots = None
        chain = prefix_chain(record['sceneId'], record['actions']) if snapshots else None
        # Rows before a seeded start are SeedRows and are never written; intact and head starts hold all rows.
        exact_from = 0 if described['kind'] in ('intact', 'head') else start
        seal_every = task.get('sealEvery') if start == 0 or described['kind'] == 'head' else None
        produced, ids, written, seconds_by_position = [], {}, [], {}
        sealed['previous'] = task['source'].get('entry') if described['kind'] == 'head' else None
        checked = [0]
        clock = [time.perf_counter()]

        def on_step(position, outcome):
            now = time.perf_counter()
            seconds = now - clock[0]
            state_id = outcome['stateId']
            ids[position] = state_id
            want = expected.get(position)
            if want is not None:
                checked[0] += 1
                if state_id != want:
                    raise VerificationStopped('state-id-differs', position=position, recorded=want, replayed=state_id)
            row = engine.history[-1]
            produced.append(_row_digests(row))
            writer.capture(engine, state_id=state_id)
            if writer.closed:
                raise VerificationStopped('capture-stopped', position=position, **(cache.last_skip or {}))
            states[position] = writer.states[-1]
            if stamp.changed():
                problem = implementation_problem(fingerprint, components)
                if problem is not None:
                    raise VerificationStopped(problem.pop('reason'), position=position, **problem,
                                              sealedHead=sealed['position'])
            if snapshots is not None and position % snapshots.every == 0 and position < end:
                written.append(_write_segment_snapshot(snapshots, engine, position, state_id, exact_from, chain))
            if seal_every and position % seal_every == 0 and position < end:
                _seal_head(cache, writer, engine, record, position, state_id, fingerprint, components, sealed)
            seconds_by_position[position] = round(seconds, 3)
            if report is not None:
                report({'segment': index, 'position': position, 'seconds': round(seconds, 3)})
            clock[0] = time.perf_counter()

        replay_segment(engine, record, start, end, on_step)
        end_id = engine.state_id
        if end_id != ids.get(end, end_id) or (expected.get(end) is not None and end_id != expected[end]):
            raise VerificationStopped('end-state-id-differs', position=end, recorded=expected.get(end), replayed=end_id)
        scalars = []
        exact = json_exact(state_for_export(engine.state), scalars)
        result.update(endStateId=end_id, endOrderDigest=order_digest(engine.state), endJsonExact=exact,
                      endNumpyFloat64={'count': len(scalars), 'paths': sorted(scalars)[:20]},
                      endSemanticDigest=semantic_digest(engine.state) if end == len(record['actions']) else None,
                      idsChecked=checked[0], stateIds={str(p): v for p, v in ids.items()},
                      stepSeconds={str(p): v for p, v in seconds_by_position.items()})
        overlap = []
        stop = min(end + task.get('overlap', 0), len(record['actions']))
        if stop > end:
            def on_overlap(position, outcome):
                want = expected.get(position)
                overlap.append({'position': position, 'stateId': outcome['stateId'], 'recorded': want})
                if want is not None and outcome['stateId'] != want:
                    raise VerificationStopped('overlap-state-id-differs', position=position, recorded=want,
                                              replayed=outcome['stateId'])
            replay_segment(engine, record, end, stop, on_overlap)
        if stamp.changed():
            problem = implementation_problem(fingerprint, components)
            if problem is not None:
                raise VerificationStopped(problem.pop('reason'), position=end, **problem, sealedHead=sealed['position'])
        pending_history = pending / 'history.json.gz'
        rows = [row for row in engine.history[start:end]]
        pending_history.write_bytes(gzip.compress(json.dumps(rows, separators=(',', ':'), allow_nan=False).encode(), 1))
        result.update(verified=True, overlap=overlap, pending=str(pending),
                      states={str(p): states[p] for p in sorted(states)},
                      producedRows=produced, seedReads={str(p): v for p, v in sorted(reads.items())},
                      snapshots=written)
        writer = None  # The parent owns the pending directory now.
    except VerificationStopped as stopped:
        result.update(verified=False, failure=stopped.evidence)
    except SeedHistoryRead as read:
        result.update(verified=False, failure={'reason': 'history-before-segment-read', 'detail': str(read)})
    except Exception as error:  # noqa: BLE001 - reported to the parent instead of a silent worker exit
        import traceback
        result.update(verified=False, failure={'reason': 'worker-error', 'error': f'{type(error).__name__}: {error}'[:500],
                                               'traceback': traceback.format_exc()[-3000:]})
    finally:
        if writer is not None:
            writer.abort()
        result.update(sealedHead=sealed['entry'], sealedHeadPosition=sealed['position'],
                      wallSeconds=round(time.perf_counter() - began, 2), peakRssMb=_peak_rss_mb())
    return result


def _peak_rss_mb():
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / 2**20 if sys.platform == 'darwin' else peak / 1024, 1)


def _write_segment_snapshot(snapshots, engine, position, state_id, exact_from, chain):
    """A snapshot with the history rows this segment holds exactly (from ``exact_from``)."""
    rows = engine.history[exact_from:position]
    path, size, raw = snapshots.write(engine, position, state_id, history=rows, history_from=exact_from, chain=chain)
    return {'position': position, 'path': str(path), 'bytes': size, 'rawBytes': raw}


def _seal_head(cache, writer, engine, record, position, state_id, fingerprint, components, sealed):
    """Seal the replay so far as a partial head entry, replacing this run's previous one."""
    problem = implementation_problem(fingerprint, components)
    if problem is not None:
        raise VerificationStopped(problem.pop('reason'), position=position, **problem, sealedHead=sealed['position'])
    head = head_record(record, position, state_id)
    try:
        destination = writer._publish_copy(engine, head, semantic_digest(head),
                                           {'provenance': PARTIAL, 'replayVerifiedThrough': position,
                                            'ofActions': len(record['actions'])})
    except (OSError, ValueError) as error:
        cache.last_skip = {'reason': 'partial-seal-failed', 'error': str(error)[:200], 'position': position}
        return
    previous = sealed['entry'] or sealed['previous']
    if previous and previous != destination.name:
        cache.remove_partial(previous, superseded_by=destination.name)
    sealed.update(entry=destination.name, position=position, previous=None)


# -- the parent ------------------------------------------------------------------------------------

def _plan_sources(cache, record, expected, scene_id, fingerprint, snapshots, states_files, checkpoints):
    """Every position a segment may start from (declared id equal to the recorded one) and the longest sealed head."""
    sources = {}
    head = None
    summaries = cache.summaries() if (cache.directory / 'key').exists() else {}
    context = vc.record_context(record)
    chain = vc.action_chain(record, context)
    count = len(record['actions'])
    from .surgical_engine import SurgicalEngine
    first_v4 = next((p for p, action in enumerate(record['actions'], 1)
                     if SurgicalEngine._configures_tissue_v4(action)), count + 1)

    def rank(source):
        # Prefer sources that hold exact history rows: entries, then snapshots holding every row.
        if source['kind'] == 'entry':
            return 0
        if source['kind'] == 'snapshot':
            return 1 if source.get('historyFrom') == 0 else 2
        return 3

    def offer(position, source):
        if 0 < position < count and expected.get(position) == source['stateId']:
            current = sources.get(position)
            if current is None or rank(source) < rank(current):
                sources[position] = source

    for name, summary in summaries.items():
        if 'unreadable' in summary or summary.get('sceneId') != scene_id or summary.get('contextDigest') != context:
            continue
        held = min(len(summary.get('stateIds', ())) - 1, count)
        agree = 0
        while agree < held and summary['chain'][agree + 1] == chain[agree + 1]:
            agree += 1
        if agree >= first_v4:
            # Identical untagged revision-4 action chains exist with and without a
            # stored calibration. Resume only up to a confirmed boundary after the
            # declaration, or the shared predecessor when no witness matches.
            last_witness = first_v4 - 1
            for position in sorted(p for p in expected if first_v4 <= p <= agree):
                if summary['stateIds'][position] != expected[position]:
                    break
                last_witness = position
            agree = last_witness
        if agree == 0:
            continue
        if summary.get('implementation') == fingerprint:
            if head is None or agree > head['position']:
                head = {'kind': 'head', 'entry': name, 'position': agree, 'stateId': summary['stateIds'][agree],
                        'provenance': (summary.get('provenance') or {}).get('provenance')}
        else:
            for position in range(1, agree + 1):
                offer(position, {'kind': 'entry', 'entry': name, 'stateId': summary['stateIds'][position],
                                 'implementation': summary.get('implementation')})
    if snapshots is not None:
        for position, (path, state_id, history_from) in snapshots.available(scene_id, record).items():
            offer(position, {'kind': 'snapshot', 'path': str(path), 'stateId': state_id, 'historyFrom': history_from})
    for path in checkpoints:
        from .imaging import read_case_artifacts
        try:
            toolbox = read_case_artifacts(Path(path))['surgical_toolbox']
        except Exception:  # noqa: BLE001 - an unreadable candidate is simply not offered
            continue
        saved = toolbox['branches'][toolbox['branchId']]
        position = len(saved['actions'])
        if (saved.get('sceneId') == scene_id and saved['actions'] == record['actions'][:position]
                and (saved.get('checkpoint') or {}).get('position') == position):
            offer(position, {'kind': 'checkpoint', 'path': str(path), 'stateId': saved['stateId']})
    for path in states_files:
        with gzip.open(path, 'rt') as stream:
            for line in stream:
                row = _states_header(line)
                if isinstance(row.get('position'), int):
                    offer(row['position'], {'kind': 'states-file', 'path': str(path), 'stateId': row['stateId']})
    return sources, head


def _weights(receipt, count, measured=None):
    """Cost per action for balancing segments: replay seconds measured by an earlier proof of this record where
    known, else the receipt's recorded live ``wallMs`` scaled to them."""
    rows = receipt_rows(receipt)
    walls = [row.get('wallMs') for row in rows.values() if isinstance(row.get('wallMs'), (int, float))]
    default = sorted(walls)[len(walls) // 2] if walls else 1.
    live = {p: float(rows.get(p - 1, {}).get('wallMs') or default) / 1000 for p in range(1, count + 1)}
    measured = measured or {}
    shared = [p for p in measured if p in live]
    scale = sum(measured[p] for p in shared) / max(sum(live[p] for p in shared), 1e-9) if shared else 1.
    return {p: measured.get(p, live[p] * scale) for p in range(1, count + 1)}


def measured_seconds(cache_directory, record):
    """Per-action replay seconds of this record from earlier proof receipts in the cache directory."""
    found = {}
    digest = semantic_digest(record)
    for path in sorted(Path(cache_directory).glob('proof-*.json'), key=lambda p: p.stat().st_mtime):
        try:
            proof = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if proof.get('recordSha') == digest:
            for segment in proof.get('segments', []):
                found.update({int(p): v for p, v in (segment.get('stepSeconds') or {}).items()})
    return found


def _launch(tasks, processes, progress):
    """Run segment tasks in separate processes (or inline); fail fast on the first failure after it."""
    results = {}
    if not processes:
        for task in tasks:
            results[task['index']] = run_segment(task, report=progress, scene=task.get('_scene'))
            if not results[task['index']]['verified']:
                break
        return results, None
    import multiprocessing
    context = multiprocessing.get_context('spawn')
    channel = context.Queue()
    workers = {}
    for task in tasks:
        process = context.Process(target=_process_main, args=(task, channel), daemon=False)
        process.start()
        workers[task['index']] = process
    peak = {'totalRssMb': 0., 'samples': 0}
    sampling = threading.Event()

    def sample():
        # Every second: the summed resident size of all workers and this parent.
        while not sampling.wait(1.):
            pids = [str(p.pid) for p in workers.values() if p.is_alive()]
            if not pids:
                continue
            try:
                out = subprocess.run(['ps', '-o', 'rss=', '-p', ','.join(pids + [str(os.getpid())])],
                                     capture_output=True, text=True, timeout=10).stdout.split()
                total = sum(int(v) for v in out) / 1024
            except (OSError, ValueError, subprocess.SubprocessError):
                continue
            peak['samples'] += 1
            peak['totalRssMb'] = max(peak['totalRssMb'], round(total, 1))
    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    failed_at = None
    try:
        while len(results) < len(tasks):
            try:
                kind, payload = channel.get(timeout=2.)
            except queue_module.Empty:
                for index, process in workers.items():
                    if index not in results and not process.is_alive():
                        results[index] = {'index': index, 'verified': False, 'start': tasks[index]['start'],
                                          'end': tasks[index]['end'],
                                          'failure': {'reason': 'worker-exited', 'exitCode': process.exitcode}}
                continue
            if kind == 'progress':
                if progress is not None:
                    progress(payload)
                continue
            results[payload['index']] = payload
            if not payload['verified']:
                failed_at = payload['index'] if failed_at is None else min(failed_at, payload['index'])
                # Later segments cannot be sealed without this one; earlier ones may still extend the head.
                for index, process in workers.items():
                    if index > failed_at and index not in results and process.is_alive():
                        process.terminate()
                        results[index] = {'index': index, 'verified': False, 'start': tasks[index]['start'],
                                          'end': tasks[index]['end'],
                                          'failure': {'reason': 'stopped-after-earlier-failure', 'segment': failed_at}}
    finally:
        sampling.set()
        for process in workers.values():
            process.join(timeout=30)
            if process.is_alive():
                process.terminate()
    return results, peak


def _process_main(task, channel):
    result = run_segment(task, report=lambda row: channel.put(('progress', row)))
    channel.put(('result', result))




def _check_proof(record, results, head, head_rows):
    """Seams, seed reads, overlaps and the endpoint. Returns (end of the verified prefix, problems)."""
    problems = []
    count = len(record['actions'])
    produced = {position: _row_digests(row) for position, row in enumerate(head_rows)}
    ordered = [results[i] for i in sorted(results)]
    verified_end = head['position'] if head else 0
    for row in ordered:
        if not row.get('verified'):
            problems.append({'segment': row['index'], **row.get('failure', {'reason': 'not-run'})})
            break
        start = row['start']
        for offset, digests in enumerate(row['producedRows']):
            produced[start + offset] = digests
        if row['index'] > 0:
            previous = results[row['index'] - 1]
            seam = {'segment': row['index'], 'position': start}
            if previous['endStateId'] != row['startStateId']:
                problems.append({**seam, 'reason': 'seam-state-id-differs'})
            elif previous['endOrderDigest'] != row['startOrderDigest']:
                problems.append({**seam, 'reason': 'seam-order-differs'})
            elif previous['endJsonExact'] is not None:
                problems.append({**seam, 'reason': 'seam-state-not-json-exact', 'at': previous['endJsonExact']})
            for check in previous.get('overlap', []):
                mine = row['stateIds'].get(str(check['position']))
                if mine is not None and mine != check['stateId']:
                    problems.append({**seam, 'reason': 'overlap-differs', 'at': check['position']})
        for position, keys in row['seedReads'].items():
            mine = produced.get(int(position))
            for field, digest in keys.items():
                if mine is None or mine.get(field) != digest:
                    problems.append({'segment': row['index'], 'reason': 'seed-history-differs',
                                     'position': int(position), 'field': field})
        if problems:
            break
        verified_end = row['end']
    if not problems:
        final = ordered[-1]
        if final['end'] != count or final['endStateId'] != record['stateId']:
            problems.append({'reason': 'endpoint-differs', 'replayed': final.get('endStateId'),
                             'recorded': record['stateId']})
        checkpoint = record.get('checkpoint')
        if checkpoint is not None and (checkpoint.get('position') != count or checkpoint.get('stateId') != record['stateId']
                                       or semantic_digest(checkpoint.get('state')) != final.get('endSemanticDigest')):
            problems.append({'reason': 'checkpoint-differs-from-verified-replay'})
    return verified_end, problems


def _assemble(cache, key, fingerprint, components, record, results, end, head_rows, provenance, proof_digest=None):
    """Join segment states 0..end and their history into one sealed entry (the whole record or a head)."""
    assembled = cache._pending()
    try:
        states, history = {}, list(head_rows)
        for row in [results[i] for i in sorted(results)]:
            if row['start'] >= end or not row.get('verified'):
                break
            pending = Path(row['pending'])
            for path in pending.iterdir():
                if path.name.startswith('part-') and not (assembled / path.name).exists():
                    os.link(path, assembled / path.name)
            for position, blob in row['states'].items():
                position = int(position)
                if position in states or position > end:
                    continue
                name = f'seg{row["index"]}-{blob["file"]}'
                os.link(pending / blob['file'], assembled / name)
                states[position] = {**blob, 'file': name}
            rows = json.loads(gzip.decompress((pending / 'history.json.gz').read_bytes()))
            history.extend(rows[:end - row['start']])
        if sorted(states) != list(range(end + 1)) or len(history) != end:
            raise VerificationStopped('assembly-incomplete', states=len(states), history=len(history), end=end)
        target = record if end == len(record['actions']) else head_record(record, end, states[end]['stateId'])
        writer = vc._ReplayWriter(cache, assembled, key, fingerprint, semantic_digest(target))
        writer.components = components
        writer.states = [states[p] for p in range(end + 1)]
        problem = writer._fingerprint_problem()
        if problem is not None:
            raise VerificationStopped(problem.pop('reason'), **problem)
        engine = SimpleNamespace(actions=target['actions'], history=history,
                                 scene=SimpleNamespace(identity=record['sceneId']))
        return writer._publish_copy(engine, target, semantic_digest(target),
                                    {**provenance, **({'proofSha256': proof_digest} if proof_digest else {})})
    finally:
        shutil.rmtree(assembled, ignore_errors=True)


def _sweep_own_pending(cache):
    for pending in cache.directory.glob('.pending-*'):
        try:
            if int((pending / 'owner.pid').read_text()) == os.getpid():
                shutil.rmtree(pending, ignore_errors=True)
        except (OSError, ValueError):
            pass


def verify(record, *, receipt=None, scene, cache_directory, workers=1, snapshot_directory=None,
           snapshot_every=50, seal_every=100, overlap=1, states_files=(), checkpoints=(), allow_cold=False,
           resume=True, max_disk_bytes=2 * 1024**3, processes=True, progress=None, log=print, weights_from=None):
    """Verify ``record`` against this implementation and seal it; returns the proof receipt (a dict).

    ``scene`` is ``{'package': PATH}`` or ``{'factory': 'module:function'}`` (each worker builds it); with
    ``processes=False`` it may also be a scene object, and segments run one after another in this process.
    Raises ``VerificationStopped`` before any replay when the run would be a cold replay that was not allowed.
    """
    began = time.perf_counter()
    count = len(record['actions'])
    if count == 0:
        raise VerificationStopped('nothing-to-verify')
    if isinstance(scene, dict) is False and processes:
        raise VerificationStopped('scene-object-needs-inline-run')
    cache = vc.VerifiedSurgicalCache(Path(cache_directory), max_disk_bytes=max_disk_bytes)
    fingerprint = vc.implementation_fingerprint()
    if fingerprint is None:
        raise VerificationStopped('fingerprint-unavailable', detail=getattr(vc, '_last_unavailable', None))
    components = vc.last_components()
    key = cache._key()
    scene_id = record['sceneId']
    hit = cache.diagnose(scene_id, record)
    if hit['status'] == 'hit' and hit['position'] == count:
        log(json.dumps({'alreadySealed': hit}))
        return {'schema': PROOF_SCHEMA, 'verified': True, 'alreadySealed': hit}
    expected = recorded_ids(record, receipt)
    snapshots = SnapshotStore(snapshot_directory, snapshot_every) if snapshot_directory else None
    sources, head = _plan_sources(cache, record, expected, scene_id, fingerprint, snapshots, states_files, checkpoints)
    if not resume:
        head = None
    if head is not None and head['position'] >= count:
        raise VerificationStopped('record-endpoint-differs-from-sealed-replay', entry=head['entry'],
                                  sealed=head['stateId'], recorded=record['stateId'])
    start = head['position'] if head else 0
    if head is None and not allow_cold:
        other = sorted({s['implementation'] for s in sources.values() if s['kind'] == 'entry'})
        detail = {}
        if other:
            last = max(p for p, s in sources.items() if s['kind'] == 'entry')
            diagnosis = cache.diagnose(scene_id, head_record(record, last, sources[last]['stateId']))
            detail = {'changedModules': diagnosis.get('modules'), 'codeChanged': diagnosis.get('codeChanged')}
        raise VerificationStopped('cold-replay-not-allowed', actions=count,
                                  explanation='no sealed head of this implementation holds these actions, so segment '
                                              '0 replays from intact anatomy; allow it explicitly (--allow-cold)',
                                  entriesUnderOtherImplementations=other, **detail)
    weights = _weights(receipt, count, measured_seconds(cache.directory, record) if weights_from is None
                       else weights_from)
    cuts, makespan = plan_cuts(start, count, sources, weights, max(1, workers))
    rows = receipt_rows(receipt)
    tasks = []
    for index, (a, b) in enumerate(zip(cuts, cuts[1:])):
        source = (head if head else {'kind': 'intact'}) if index == 0 else sources[a]
        span = range(a, min(b + overlap, count) + 1)
        tasks.append({'index': index, 'start': a, 'end': b, 'source': source, 'record': record,
                      'scene': scene if isinstance(scene, dict) else {},
                      'expected': {p: expected[p] for p in span if p in expected},
                      'receiptRows': {p: rows[p] for p in range(a) if p in rows} if index else {},
                      'cacheDirectory': str(cache.directory), 'maxDiskBytes': max_disk_bytes,
                      'implementation': fingerprint, 'components': components, 'ownerPid': os.getpid(),
                      'snapshotDirectory': str(snapshot_directory) if snapshot_directory else None,
                      'snapshotEvery': snapshot_every, 'sealEvery': seal_every if index == 0 else None,
                      'overlap': overlap if b < count else 0})
        if not isinstance(scene, dict):
            tasks[-1]['_scene'] = scene
    plan = [{'segment': t['index'], 'start': t['start'], 'end': t['end'], 'source': t['source']['kind'],
             'estimatedSeconds': round(sum(weights[p] for p in range(t['start'] + 1, t['end'] + 1)), 1)}
            for t in tasks]
    log(json.dumps({'plan': plan, 'resumedFrom': head, 'implementation': fingerprint[:16]}, default=str))
    head_rows = cache.read_entry_history(head['entry'], head['position']) if head else []
    results, rss = {}, None
    proof = {'schema': PROOF_SCHEMA, 'actions': count, 'recordSha': semantic_digest(record), 'sceneId': scene_id,
             'implementation': fingerprint, 'components': vc.compact_components(components), 'resumedFrom': head,
             'cuts': cuts, 'plan': plan, 'overlap': overlap}
    try:
        results, rss = _launch(tasks, processes, progress)
        verified_end, problems = _check_proof(record, results, head, head_rows)
        proof.update(verified=not problems, problems=problems, peakTotalRssMb=rss and rss['totalRssMb'],
                     segments=[{k: v for k, v in results[i].items()
                                if k not in ('producedRows', 'states', 'stateIds', 'pending', 'seedReads', 'snapshots')}
                               | {'seedReads': {p: sorted(v) for p, v in results[i].get('seedReads', {}).items()},
                                  'idsReproduced': len(results[i].get('stateIds', {}))}
                               for i in sorted(results)])
        proof['replaySeconds'] = round(time.perf_counter() - began, 1)
        if not problems:
            proof['entry'] = cache._entry_name(semantic_digest(record), fingerprint)
            body = json.dumps(proof, indent=1, sort_keys=True, default=str).encode()
            destination = _assemble(cache, key, fingerprint, components, record, results, count, head_rows,
                                    {'provenance': SEGMENTED, 'replayVerifiedThrough': count,
                                     'segments': [[a, b] for a, b in zip(cuts, cuts[1:])],
                                     'resumedFrom': head and head['position']},
                                    hashlib.sha256(body).hexdigest())
            (cache.directory / f'proof-{destination.name}.json').write_bytes(body)
            cache.remove_partials(scene_id, record, keep=destination.name)
            proof['proof'] = str(cache.directory / f'proof-{destination.name}.json')
        else:
            sealed = max([r.get('sealedHeadPosition') or 0 for r in results.values()] + [start])
            proof['sealedHead'] = {'position': sealed}
            if verified_end > sealed:
                destination = _assemble(cache, key, fingerprint, components, record, results, verified_end, head_rows,
                                        {'provenance': PARTIAL, 'replayVerifiedThrough': verified_end,
                                         'ofActions': count})
                proof['sealedHead'] = {'entry': destination.name, 'position': verified_end}
    finally:
        _sweep_own_pending(cache)
    proof['wallSeconds'] = round(time.perf_counter() - began, 1)
    return proof
