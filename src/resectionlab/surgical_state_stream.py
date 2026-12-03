"""Binary live state stream: POSE and FIELD frames (``resectionlab.state-stream.v1``).

The live loop (``surgical_live_loop``) used to publish one JSON reply per shown state: the view delta, encoded and
written on the simulation thread, at most once per 0.2 s while behind real time. Here a running loop publishes two
streams on a separate binary pipe (the sidecar's fd 3; the JSON protocol on stdout is unchanged):

* **POSE** frames, one per committed quantum, sent at once and never acknowledged or throttled: the engine's
  ACCEPTED instrument poses (float64, bit-exact to ``view.slots``), activation, the quantum's operator-observable
  outcome class, simulated time and the committed state id. A few hundred bytes, built from ``engine.state`` in
  microseconds, never from the JSON view. Nothing interpolated or requested is ever sent as a pose.
* **FIELD** frames: the exact view delta of one committed state against the state the desktop acknowledged (the
  ``surgical_view_delta`` rules), with its bulk numeric fields lifted out of the JSON into typed sections (changed
  pial vertex rows, ``removed``, ``moved``, ``deformation``, the changed removal-field rows). Applying a frame to its
  base gives exactly the full view field for field (``reconstruct``; tests/test_surgical_state_stream.py). At most one
  FIELD frame is unacknowledged; newer states replace unsent ones.

Frames are encoded and written by ``StreamWriter``, a thread that receives only finished Python values (the reply
dict a ``QuietStep`` built, which the engine never edits) and never touches an engine. The engine stays the single
writer: its state is read only on the simulation thread. Layouts: the contract in
``testcases/outputs/engine-continuation-20261203/contracts/STATE-STREAM.md`` (mirrored in docs/rehearsal-performance.md).
"""
import base64
import json
import os
import queue
import struct
import threading
import time

import numpy as np

SCHEMA = 'resectionlab.state-stream.v1'
MAGIC = b'RLS1'
POSE, FIELD, END = 1, 2, 3
MAX_PAYLOAD = 64 * 1024 * 1024
_HEADER = struct.Struct('<4sHHIIIHHQ')          # 32 bytes, then the loop id
_POSE = struct.Struct('<dddddIBBBB32sII')        # 88 bytes, then slots
_SLOT = struct.Struct('<16s32sdddddddB7x')       # 112 bytes
_FIELD = struct.Struct('<IIII32sHHId')            # 64 bytes, then tokens
_SECTION = struct.Struct('<HHIQ')                 # 16 bytes
STATUS = {'accepted': 0, 'partial': 1, 'rejected': 2}
OPERATION = {'move': 0, 'apply': 1, 'activate': 2, 'deactivate': 3}
U8, I32, U32, F32, F64 = 1, 2, 3, 4, 5
_DTYPE = {U8: np.dtype('u1'), I32: np.dtype('<i4'), U32: np.dtype('<u4'), F32: np.dtype('<f4'), F64: np.dtype('<f8')}
# FIELD section codes.
REPLY_JSON, PIAL_ROWS, PIAL_ALL, REMOVED, REMOVED_ADDED, REMOVED_DROPPED, MOVED, DEFORMATION, REMOVAL_ROWS = (
    1, 16, 17, 18, 19, 20, 21, 22, 23)
PIAL = 'sourcePialBoundaryV1'
PIAL_FIELD = 'positionsByVertexLE'
# Pose flags.
FINAL, RELEASE_CHECKED, BEHIND, CONTACT = 1, 2, 4, 8

# Operator-observable outcome classes (never the material or structure the engine met).
ACCEPTED, CONTACT_STOP, CONTACT_LIMIT, CUTTING_DWELL, REFUSED_TOOL, REFUSED_WORKSPACE, REFUSED_GUARD, ENGINE_LIMIT, \
    GRIP_RELEASE_UNAVAILABLE, OTHER = 0, 1, 2, 3, 4, 5, 6, 7, 8, 255
CLASS_NAMES = {ACCEPTED: 'accepted', CONTACT_STOP: 'contact-stop', CONTACT_LIMIT: 'contact-limit',
               CUTTING_DWELL: 'cutting-dwell', REFUSED_TOOL: 'refused-tool', REFUSED_WORKSPACE: 'refused-workspace',
               REFUSED_GUARD: 'refused-guard', ENGINE_LIMIT: 'engine-limit',
               GRIP_RELEASE_UNAVAILABLE: 'grip-release-unavailable', OTHER: 'refused-other'}
_GUARD_CODES = ('PROTECTED_STRUCTURE', 'MISSING_CRITICAL_ANNOTATIONS', 'VASCULAR_GRAPH_RL_HOLD', 'VESSEL_WALL_SWEEP_UNSAFE',
                'PROCEDURE_STOP_CANNOT_MOVE_OR_CHANGE_TOOLS', 'TASK_ADMISSION')
_DWELL = {'TISSUE_ASPIRATION_IN_PROGRESS': 'cusa_contact_dwell', 'BONE_CUTTING_IN_PROGRESS': 'drill_contact_dwell'}


def outcome_class(outcome):
    """The operator-observable class of an action outcome: what an operator at the table could see happen."""
    outcome = outcome or {}
    status, code = outcome.get('status'), str(outcome.get('reasonCode') or '')
    events = outcome.get('events') or ()
    # The declared observation model of surgical_observation_leakage: an operator feels a stop against something,
    # not which labelled material it was, so every code naming what the instrument met (protected structure, vessel,
    # collision, tissue, aspiration ...) is one contact class, split only by the visible status.
    from .surgical_observation_leakage import CONTACT_CLASS, refusal_class
    if code and refusal_class(code) == CONTACT_CLASS:
        return CONTACT_STOP if status != 'partial' else CONTACT_LIMIT
    if status == 'rejected':
        if code in _GUARD_CODES:
            return REFUSED_GUARD
        if 'COLLISION' in code or 'WORKSPACE' in code or 'REACH' in code or code == 'ANATOMICAL_CONTEXT_LIMIT':
            return REFUSED_WORKSPACE
        if code.startswith(('INVALID', 'UNKNOWN_INSTRUMENT', 'WITHDRAW_BEFORE')) or code.endswith('_PARAMETER'):
            return REFUSED_TOOL
        if code.endswith('_LIMIT'):
            return ENGINE_LIMIT
        return OTHER
    if status == 'partial':
        if _DWELL.get(code) is not None and any(e.get('kind') == _DWELL[code] for e in events):
            return CUTTING_DWELL
        if code in _GUARD_CODES:
            return REFUSED_GUARD
        return CONTACT_LIMIT
    if any(e.get('kind') == 'contact_stop' for e in events):
        return CONTACT_STOP
    if outcome.get('reason') or outcome.get('completedFraction', 1.) < 1:
        return ENGINE_LIMIT
    return ACCEPTED


def _text(value, size):
    raw = str(value).encode('utf-8')[:size]
    return raw + b'\0' * (size - len(raw))


def _state_bytes(state_id):
    text = str(state_id or '')
    if text.startswith('sha256:') and len(text) == 71:
        try:
            return bytes.fromhex(text[7:])
        except ValueError:
            pass
    return b'\0' * 32


def _pad(n):
    return (-n) % 8


def frame(kind, loop_id, seq, quantum, input_seq, payload):
    loop = str(loop_id).encode('utf-8')
    if len(loop) > 128:
        raise ValueError('STATE_STREAM_INVALID: loop id')
    header_bytes = _HEADER.size + len(loop) + _pad(_HEADER.size + len(loop))
    if len(payload) > MAX_PAYLOAD:
        raise ValueError('STATE_STREAM_LIMIT: frame payload exceeds 64 MiB')
    head = _HEADER.pack(MAGIC, kind, header_bytes, len(payload), seq & 0xffffffff, quantum & 0xffffffff, len(loop), 0,
                        int(input_seq) & 0xffffffffffffffff)
    return b''.join((head, loop, b'\0' * _pad(_HEADER.size + len(loop)), payload))


def parse_header(data, offset=0):
    """``(kind, header_bytes, payload_bytes, seq, quantum, input_seq, loop_id)`` of the frame at ``offset``."""
    magic, kind, header_bytes, payload, seq, quantum, loop_bytes, _, input_seq = _HEADER.unpack_from(data, offset)
    if magic != MAGIC or kind not in (POSE, FIELD, END) or header_bytes < _HEADER.size + loop_bytes or payload > MAX_PAYLOAD:
        raise ValueError('STATE_STREAM_INVALID: frame header')
    loop = bytes(data[offset + _HEADER.size:offset + _HEADER.size + loop_bytes]).decode('utf-8')
    return kind, header_bytes, payload, seq, quantum, input_seq, loop


# --- POSE -----------------------------------------------------------------------------------------------------
def pose_payload(engine, meta, flags=0):
    """The POSE payload of a committed state: read from ``engine.state`` on the simulation thread (microseconds)."""
    state = engine.state
    slots = state['slots']
    clock = state.get('worldClockV2') or {}
    holds = state.get('holds') or {}
    if state.get('contact'):
        flags |= CONTACT
    parts = [_POSE.pack(float(meta.get('simulatedS', 0.)), float(state.get('elapsedSeconds') or 0.),
                        float(meta.get('lagS', 0.)), float(meta.get('committedEpochMs', 0.)),
                        float(meta.get('startEpochMs', 0.)), int(clock.get('ticks') or 0),
                        STATUS.get(meta.get('status'), 255), OPERATION.get(meta.get('operation'), 255),
                        outcome_class(meta.get('outcome')), len(slots), _state_bytes(meta.get('stateId')), flags, 0)]
    for name in sorted(slots):
        slot = slots[name]
        x, y, z = slot['position']
        qx, qy, qz, qw = slot['quaternion']
        bits = ((1 if slot.get('active') else 0) | (2 if slot.get('inserted') else 0) | (4 if slot.get('grip') else 0)
                | (8 if name in holds else 0))
        parts.append(_SLOT.pack(_text(name, 16), _text(slot.get('instrument') or '', 32), float(x), float(y), float(z),
                                float(qx), float(qy), float(qz), float(qw), bits))
    return b''.join(parts)


def decode_pose(payload):
    """The reference decoder of a POSE payload (desktop/src/surgical-state-stream.ts mirrors it)."""
    (simulated, elapsed, lag, committed, started, ticks, status, operation, klass, count, state, flags,
     _) = _POSE.unpack_from(payload, 0)
    slots = {}
    for i in range(count):
        name, instrument, x, y, z, qx, qy, qz, qw, bits = _SLOT.unpack_from(payload, _POSE.size + i * _SLOT.size)
        slots[name.rstrip(b'\0').decode()] = {
            'instrument': instrument.rstrip(b'\0').decode(), 'position': [x, y, z], 'quaternion': [qx, qy, qz, qw],
            'active': bool(bits & 1), 'inserted': bool(bits & 2), 'grip': bool(bits & 4), 'held': bool(bits & 8)}
    return {'simulatedS': simulated, 'elapsedSeconds': elapsed, 'lagS': lag, 'committedEpochMs': committed,
            'startEpochMs': started,
            'worldTicks': ticks, 'status': {v: k for k, v in STATUS.items()}.get(status),
            'operation': {v: k for k, v in OPERATION.items()}.get(operation, 'other'), 'outcomeClass': CLASS_NAMES[klass],
            'stateId': 'sha256:' + state.hex(), 'flags': flags, 'slots': slots}


# --- FIELD ----------------------------------------------------------------------------------------------------
def _raw_section(code, dtype, count, body):
    return b''.join((_SECTION.pack(code, dtype, count, len(body) + _pad(len(body))), body, b'\0' * _pad(len(body))))


def _section(code, dtype, values):
    if isinstance(values, (bytes, bytearray)):
        return _raw_section(code, dtype, len(values), values)
    array = np.ascontiguousarray(values, _DTYPE[dtype])
    return _raw_section(code, dtype, int(array.size), array.tobytes())


def _two_part(code, dtype, first, second):
    """A section of ``len(first)`` rows: ``first`` (4-byte elements) padded to 8, then ``second``."""
    head = first.tobytes()
    return _raw_section(code, dtype, len(first), head + b'\0' * _pad(len(head)) + second.tobytes())


def _pial_rows(packet):
    """The decoded rows (u32 vertex, f32 xyz bits) of a pial packet, or None when it is not the registered form."""
    if (type(packet) is not dict or packet.get('schema') != 'resectionlab.source-pial-boundary.v1'
            or type(packet.get(PIAL_FIELD)) is not str):
        return None
    raw = base64.b64decode(packet[PIAL_FIELD], validate=True)
    if len(raw) % 16:
        return None
    return np.frombuffer(raw, '<u4').reshape(-1, 4)


def _pairs(value):
    """``moved`` as an (n, 2) int32 array when it is exactly a list of [int, int] in int32 range, else None."""
    if type(value) is not list:
        return None
    if not value:
        return np.zeros((0, 2), '<i4')
    try:
        array = np.asarray(value)
    except (ValueError, TypeError):
        return None
    if array.dtype.kind != 'i' or array.ndim != 2 or array.shape[1] != 2 or not all(
            type(row) is list and len(row) == 2 and type(row[0]) is int and type(row[1]) is int for row in value):
        return None
    if array.size and (array.min() < -2**31 or array.max() >= 2**31):
        return None
    return array.astype('<i4')


def _cells(value):
    if type(value) is not list or any(type(v) is not int for v in value):
        return None
    array = np.asarray(value, dtype=np.int64)
    if array.size and (array.min() < -2**31 or array.max() >= 2**31):
        return None
    return array.astype('<i4')


def _deformation(value):
    """``deformation`` as (keys int32, values float64 (n,3)) when exactly {int-like key: [float]*3}, else None."""
    if type(value) is not dict:
        return None
    keys, rows = [], []
    for key, row in value.items():
        text = str(key)
        if not (type(key) is int or (type(key) is str and text.lstrip('-').isdigit() and str(int(text)) == text)):
            return None
        if type(row) is not list or len(row) != 3 or any(type(v) is not float for v in row):
            return None
        keys.append(int(key))
        rows.append(row)
    keys = np.asarray(keys, dtype=np.int64)
    if keys.size and (keys.min() < -2**31 or keys.max() >= 2**31):
        return None
    return keys.astype('<i4'), np.asarray(rows, '<f8').reshape(-1, 3)


class FieldEncoder:
    """Encodes FIELD frames on the writer thread; keeps the decoded pial rows of the tokens still in flight."""

    def __init__(self):
        self._pial = {}

    def payload(self, reply, *, seq, skipped, build_ms, final=False):
        """The FIELD payload of ``reply`` (a ``QuietStep`` reply: full, or a view delta of its base token)."""
        delta = reply.get('viewDelta')
        token, base = reply.get('viewToken') or '', (delta or {}).get('base') or ''
        view = dict(reply['view'])
        residual = {**reply, 'view': view}
        sections = []
        changed = None if delta is None else set(delta['changed'])

        def lift(name):
            return name in view and (changed is None or name in changed)

        # Pial rows: the registered sparse vertex stream as changed rows against the acknowledged base.
        rows = _pial_rows(view.get(PIAL)) if lift(PIAL) else None
        if rows is not None:
            held = self._pial.get(base) if base else None
            packet = dict(view[PIAL])
            del packet[PIAL_FIELD]
            if (held is not None and held[0] == {k: v for k, v in packet.items()} and len(held[1]) == len(rows)
                    and np.array_equal(held[1][:, 0], rows[:, 0])):
                which = np.flatnonzero(np.any(held[1] != rows, axis=1)).astype('<u4')
                sections.append(_two_part(PIAL_ROWS, U32, which, np.ascontiguousarray(rows[which])))
            else:
                sections.append(_section(PIAL_ALL, U32, rows.reshape(-1)))
            view[PIAL] = packet  # The rest of the packet (schema, bindings) travels in REPLY_JSON.
            self._pial = {key: value for key, value in self._pial.items() if key == base}
            self._pial[token] = (packet, rows)
        elif base in self._pial:
            self._pial = {base: self._pial[base], token: self._pial[base]}
        if lift('removed') and (cells := _cells(view['removed'])) is not None:
            sections.append(_section(REMOVED, I32, cells))
            del view['removed']
        if delta is not None and 'removedCells' in delta:
            added, dropped = _cells(delta['removedCells']['added']), _cells(delta['removedCells']['dropped'])
            if added is not None and dropped is not None:
                sections.append(_section(REMOVED_ADDED, I32, added))
                sections.append(_section(REMOVED_DROPPED, I32, dropped))
                residual['viewDelta'] = {**residual['viewDelta']}
                del residual['viewDelta']['removedCells']
        if lift('moved') and (pairs := _pairs(view['moved'])) is not None:
            sections.append(_section(MOVED, I32, pairs.reshape(-1)))
            del view['moved']
        if lift('deformation') and (parts := _deformation(view['deformation'])) is not None:
            sections.append(_two_part(DEFORMATION, F64, *parts))
            del view['deformation']
        if delta is not None and 'removalFieldV1Changed' in delta and (cells := _cells(delta['removalFieldV1Changed'])) is not None:
            sections.append(_section(REMOVAL_ROWS, I32, cells))
            residual['viewDelta'] = {**residual['viewDelta']}
            del residual['viewDelta']['removalFieldV1Changed']
        text = json.dumps(residual, separators=(',', ':'), allow_nan=False).encode('utf-8')
        sections.insert(0, _section(REPLY_JSON, U8, text))
        token_bytes, base_bytes = token.encode(), base.encode()
        tokens = token_bytes + base_bytes
        head = _FIELD.pack(seq, len(sections), (1 if delta is None else 0) | (2 if final else 0), skipped,
                           _state_bytes(reply['view'].get('stateId')), len(token_bytes), len(base_bytes), 0,
                           float(build_ms))
        return b''.join((head, tokens, b'\0' * _pad(len(tokens)), *sections))


def decode_field(payload):
    """``(header, {code: value})`` of a FIELD payload; the reference decoder (surgical-state-stream.ts mirrors it)."""
    seq, count, flags, skipped, state, token_bytes, base_bytes, _, build_ms = _FIELD.unpack_from(payload, 0)
    offset = _FIELD.size
    token = bytes(payload[offset:offset + token_bytes]).decode()
    base = bytes(payload[offset + token_bytes:offset + token_bytes + base_bytes]).decode()
    offset += token_bytes + base_bytes + _pad(token_bytes + base_bytes)
    sections = {}
    for _ in range(count):
        code, dtype, n, size = _SECTION.unpack_from(payload, offset)
        body = memoryview(payload)[offset + _SECTION.size:offset + _SECTION.size + size]
        offset += _SECTION.size + size
        if code in sections:
            raise ValueError('STATE_STREAM_INVALID: repeated section')
        if code == REPLY_JSON:
            sections[code] = json.loads(bytes(body[:n]).decode('utf-8'))
        elif code == PIAL_ROWS:
            index_bytes = n * 4 + _pad(n * 4)
            sections[code] = (np.frombuffer(body[:n * 4], '<u4'), np.frombuffer(body[index_bytes:index_bytes + n * 16],
                                                                                 '<u4').reshape(-1, 4))
        elif code == DEFORMATION:
            key_bytes = n * 4 + _pad(n * 4)
            sections[code] = (np.frombuffer(body[:n * 4], '<i4'),
                              np.frombuffer(body[key_bytes:key_bytes + n * 24], '<f8').reshape(-1, 3))
        elif code in (PIAL_ALL, REMOVED, REMOVED_ADDED, REMOVED_DROPPED, MOVED, REMOVAL_ROWS):
            sections[code] = np.frombuffer(body[:n * _DTYPE[dtype].itemsize], _DTYPE[dtype])
        else:
            raise ValueError(f'STATE_STREAM_INVALID: unknown section {code}')
    if offset != len(payload):
        raise ValueError('STATE_STREAM_INVALID: trailing bytes')
    return {'seq': seq, 'full': bool(flags & 1), 'final': bool(flags & 2), 'skipped': skipped,
            'stateId': 'sha256:' + state.hex(), 'token': token, 'base': base, 'buildMs': build_ms}, sections


def wire_reply(sections, held_rows=None):
    """The JSON-form reply (view delta or full) a FIELD frame stands for; ``held_rows`` are the base's pial rows.

    Returns ``(reply, rows)``: the reply exactly as the JSON path would have sent it (with ``sourcePialBoundaryV1``
    whole), and the decoded pial rows the client now holds. The client then merges it with the existing view-delta
    rules (surgical-view-delta.ts).
    """
    reply = sections[REPLY_JSON]
    view = reply['view']
    rows = held_rows
    if PIAL_ROWS in sections or PIAL_ALL in sections:
        if PIAL_ALL in sections:
            rows = np.array(sections[PIAL_ALL].reshape(-1, 4))
        else:
            which, values = sections[PIAL_ROWS]
            if held_rows is None:
                raise ValueError('STATE_STREAM_INVALID: pial rows without a held base')
            rows = np.array(held_rows)
            rows[which] = values
        view[PIAL] = {**view[PIAL], PIAL_FIELD: base64.b64encode(rows.tobytes()).decode('ascii')}
    if REMOVED in sections:
        view['removed'] = sections[REMOVED].tolist()
    if REMOVED_ADDED in sections:
        reply['viewDelta']['removedCells'] = {'added': sections[REMOVED_ADDED].tolist(),
                                              'dropped': sections[REMOVED_DROPPED].tolist()}
    if MOVED in sections:
        view['moved'] = sections[MOVED].reshape(-1, 2).tolist()
    if DEFORMATION in sections:
        keys, values = sections[DEFORMATION]
        view['deformation'] = {str(k): row for k, row in zip(keys.tolist(), values.tolist())}
    if REMOVAL_ROWS in sections:
        reply['viewDelta']['removalFieldV1Changed'] = sections[REMOVAL_ROWS].tolist()
    return reply, rows


# --- transport ------------------------------------------------------------------------------------------------
class StreamWriter:
    """Writes frames to one binary file descriptor from its own thread; the simulation thread only enqueues.

    ``put(job)`` takes finished bytes, or a callable returning bytes (encoded on this thread). The thread never
    reads or writes an engine. ``stats`` records bytes and encode/write milliseconds per frame kind.
    """

    def __init__(self, fd, *, clock=time.perf_counter):
        self.fd, self.clock = fd, clock
        self._queue = queue.SimpleQueue()
        self.stats = []
        self.failure = None
        self._thread = threading.Thread(target=self._run, name='resection-stream-writer', daemon=True)
        self._thread.start()

    def put(self, kind, job, on_written=None):
        self._queue.put((kind, job, on_written))

    def flush(self, timeout=30.):
        done = threading.Event()
        self._queue.put((None, None, done.set))
        done.wait(timeout)

    def close(self):
        self._queue.put(None)
        self._thread.join(5.)

    def _run(self):
        while True:
            item = self._queue.get()
            if item is None:
                return
            kind, job, on_written = item
            if kind is None:
                on_written()
                continue
            started = self.clock()
            try:
                data = job() if callable(job) else job
                encoded = self.clock()
                view = memoryview(data)
                while view:
                    view = view[os.write(self.fd, view):]
                self.stats.append({'kind': kind, 'bytes': len(data), 'encodeMs': (encoded - started) * 1000,
                                   'writeMs': (self.clock() - encoded) * 1000})
                if on_written is not None:
                    on_written(len(data))
            except Exception as error:  # noqa: BLE001 - reported once; the loop ends its stream
                if self.failure is None:
                    self.failure = error
