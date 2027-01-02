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
import math
import os
import queue
import struct
import threading
import time
import weakref

import numpy as np

SCHEMA = 'resectionlab.state-stream.v1'
MAGIC = b'RLS1'
POSE, FIELD, END, UNIT = 1, 2, 3, 4
MAX_PAYLOAD = 64 * 1024 * 1024
_HEADER = struct.Struct('<4sHHIIIHHQ')          # 32 bytes, then the loop id
_POSE = struct.Struct('<dddddIBBBB32sII')        # 88 bytes, then slots
_SLOT = struct.Struct('<16s32sdddddddBB2xf')     # 112 bytes; the f32 is the slot's reaction (POSE_REACTION), else 0 (padding)
_SLOT_SPLIT = struct.Struct('<16s32sdddddddBBeee')  # 112 bytes under POSE_SPLIT (revision 3): three f16 in bytes 106-111
_SLOT_STOP = struct.Struct('<eBBBB2x')             # under POSE_STOP (revision 4): slot bytes 8-15, the unused end of the slot's name
_SLOT_JAW = struct.Struct('<eBBBBe')               # under POSE_INSTRUMENT (revision 5): the same with the jaw opening in bytes 14-15
_LEFT = struct.Struct('<IHe7f')                   # 36 bytes: one instrument left in the field, after the slots
_FIELD = struct.Struct('<IIII32sHHId')            # 64 bytes, then tokens
_SECTION = struct.Struct('<HHIQ')                 # 16 bytes
STATUS = {'accepted': 0, 'partial': 1, 'rejected': 2}
OPERATION = {'move': 0, 'apply': 1, 'activate': 2, 'deactivate': 3}
U8, I32, U32, F32, F64 = 1, 2, 3, 4, 5
_DTYPE = {U8: np.dtype('u1'), I32: np.dtype('<i4'), U32: np.dtype('<u4'), F32: np.dtype('<f4'), F64: np.dtype('<f8')}
PIAL = 'sourcePialBoundaryV1'
PIAL_FIELD = 'positionsByVertexLE'
# Pose flags.
FINAL, RELEASE_CHECKED, BEHIND, CONTACT = 1, 2, 4, 8
# POSE layout revision 2 (O1, December 21): the slots carry ``reactionN`` (f32 at slot byte 108, which revision 1 wrote as
# zero padding). Same size; an older record has the flag clear and decodes without the field.
POSE_REACTION = 256
# POSE layout revision 3 (O1, December 21): under the flag a slot's bytes 106-111 are three IEEE half floats (three
# significant digits), ``softReactionN`` (the soft solve's reaction plus free bodies' impulse while the tool touches
# anything), ``stopForceN`` (the hand's force a stop by stiff anatomy or the other tool balances; 0 when nothing stops
# it) and ``placedReactionN`` (the load on the instruments this hand placed, held by G or left in the field; 0 when none).
# Same 112-byte slot; a revision 3 record does not set POSE_REACTION (its decoders derive ``reactionN``: the stop's force
# when the tool is stopped, else the soft reaction), so a revision 2 decoder ignores it.
POSE_SPLIT = 512
_SPLIT_KEYS = ('softReactionN', 'stopForceN', 'placedReactionN')
# POSE layout revision 4 (December 26): under the flag, with POSE_SPLIT, a slot's bytes 8-13 are ``stiffForceN`` (half float: what the stiff
# contacts push with together; NaN, decoded None: UNKNOWN) and four STOP_BODIES codes: the anatomy met at the tip and along the shaft, then the
# other instrument met there. Same 112-byte slot; an older page ends the name at its first zero and ignores them.
POSE_STOP = 1024
STOP_BODIES = (None, 'bone', 'dura', 'foldedDura', 'foldedScalp', 'vein', 'artery', 'otherInstrument', 'placedInstrument', 'contactLimit',
               'vessel', 'scalp', 'tissue', 'looseBody')    # runner.hpp StopBody
_STOP_KEYS = ('stopTip', 'stopShaft', 'instrumentTip', 'instrumentShaft')
# POSE layout revision 5 (December 26): under the flag, with POSE_STOP, a slot's bytes 14-15 are ``jawOpeningMm`` (half float, the opening the tick
# ended with), its flag bit SLOT_DRIVEN says that the engine drove the tool this tick, and one _LEFT row per instrument left in the field follows
# the slots: its id, its place in ``nativeWorld.assembliesV1``, its opening and its pose. No row, no byte: the record keeps its size.
POSE_INSTRUMENT = 2048
# POSE revision 6. Two bits per slot, in wire order. Only a known grip uses slot name bytes 6-7 for its reaction.
_GRIP_SHIFT = 12
_GRIP_CONTENTS = (None, 'attached', 'free', 'mixed')
# POSE 7. A null-terminated short instrument ID leaves the tail for
# measured quantities. Negative means absent. Zero degrees is a reading.
_CONTACT_FIELDS = ('softContactN', 'footLoadN', 'underEdgeMm', 'tableAngleDeg')
_CONTACT_TAIL = struct.Struct('<eeee')
_CONTACT_SHIFT = 16
# POSE 8. Bits 20..27, four per hand in _STOP_KEYS order. The corresponding
# RAS+ points follow all slots and precede any tools left in the field.
_POINT_SHIFT = 20
_POINT = struct.Struct('<3fHBx')  # x,y,z mm, tissue label (0 absent), shaft
SLOT_DRIVEN = 128
SLOT_CONTACT, SLOT_CONTACT_STOP, SLOT_PLACED = 16, 32, 64   # SLOT_PLACED: native episode, an instrument of this hand is left in the field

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


def frame(kind, loop_id, seq, quantum, input_seq, payload, *, published_epoch_ms=None, tail=b'', pose_generation=0):
    loop = str(loop_id).encode('utf-8')
    if len(loop) > 128:
        raise ValueError('STATE_STREAM_INVALID: loop id')
    timing = b"" if published_epoch_ms is None else struct.pack("<d", published_epoch_ms)
    header_bytes = _HEADER.size + len(loop) + _pad(_HEADER.size + len(loop)) + len(timing)
    size = len(payload) + len(tail)
    if size > MAX_PAYLOAD:
        raise ValueError('STATE_STREAM_LIMIT: frame payload exceeds 64 MiB')
    head = _HEADER.pack(MAGIC, kind, header_bytes, size, seq & 0xffffffff, quantum & 0xffffffff, len(loop), pose_generation,
                        int(input_seq) & 0xffffffffffffffff)
    return b''.join((head, loop, b'\0' * _pad(_HEADER.size + len(loop)), timing, payload, tail))


def parse_header(data, offset=0):
    """``(kind, header_bytes, payload_bytes, seq, quantum, input_seq, loop_id)`` of the frame at ``offset``."""
    magic, kind, header_bytes, payload, seq, quantum, loop_bytes, _, input_seq = _HEADER.unpack_from(data, offset)
    if magic != MAGIC or kind not in (POSE, FIELD, END, UNIT) or header_bytes < _HEADER.size + loop_bytes or payload > MAX_PAYLOAD:
        raise ValueError('STATE_STREAM_INVALID: frame header')
    loop = bytes(data[offset + _HEADER.size:offset + _HEADER.size + loop_bytes]).decode('utf-8')
    return kind, header_bytes, payload, seq, quantum, input_seq, loop


# --- POSE -----------------------------------------------------------------------------------------------------
def pose_payload(engine, meta, flags=0):
    """The POSE payload of a committed state: read from ``engine.state`` on the simulation thread (microseconds)."""
    from .surgical_observation_leakage import CONTACT_CLASS, refusal_class
    state = engine.state
    slots = state['slots']
    clock = state.get('worldClockV2') or {}
    holds = state.get('holds') or {}
    controls = meta.get('controls')
    if state.get('contact'):
        flags |= CONTACT
    parts = []
    if any('reactionN' in slot for slot in slots.values()):
        flags |= POSE_REACTION
    split = any(key in slot for slot in slots.values() for key in _SPLIT_KEYS)
    if split:
        flags = (flags | POSE_SPLIT) & ~POSE_REACTION
    stops = split and all('stopBodies' in slot and len(name.encode()) < 8 for name, slot in slots.items())
    if stops:
        flags |= POSE_STOP
    opening = stops and all('jawOpeningMm' in slot for slot in slots.values())
    if opening:
        flags |= POSE_INSTRUMENT
    marks = []
    for name in sorted(slots):
        slot = slots[name]
        x, y, z = slot['position']
        qx, qy, qz, qw = slot['quaternion']
        bits = ((1 if slot.get('active') else 0) | (2 if slot.get('inserted') else 0) | (4 if slot.get('grip') else 0)
                | (8 if name in holds else 0) | (SLOT_PLACED if slot.get('placed') else 0) | (SLOT_DRIVEN if slot.get('driven') else 0))
        # A gesture-loop POSE keeps its original zero-filled padding. Episode POSE always supplies controls.
        control = None if controls is None else controls.get(name)
        klass = ACCEPTED if controls is None else OTHER
        if control is not None:
            klass = outcome_class(control)
            code = control['reasonCode']
            # Only evidence attributed by the tick to this control. The global contact ledger is keyed by cell,
            # accumulates across ticks, and cannot tell us which instrument made contact at rest.
            if code in _DWELL or refusal_class(code) == CONTACT_CLASS:
                bits |= SLOT_CONTACT
                flags |= CONTACT
                if code not in _DWELL and klass in (CONTACT_LIMIT, CONTACT_STOP):
                    bits |= SLOT_CONTACT_STOP
        stop = (min(slot['stiffForceN'], 65504.), *slot['stopBodies']) if stops else ()
        label = (_text(name, 16) if not stops else _text(name, 8) + (_SLOT_JAW.pack(*stop, slot['jawOpeningMm']) if opening
                                                                    else _SLOT_STOP.pack(*stop)))
        contents = slot.get('gripContents')
        if opening and slot.get('grip') and contents in (1, 2, 3) and len(parts) < 2 and len(name.encode()) < 6:
            flags |= contents << (_GRIP_SHIFT + 2 * len(parts))
            label = label[:6] + struct.pack('<e', min(slot['gripReactionN'], 65504.)) + label[8:]
        instrument = slot.get('instrument') or ''
        tool = _text(instrument, 32)
        if opening and len(parts) < 2 and len(instrument.encode()) < 24 and (
                slot.get('footAgainstBone') or any(key in slot for key in _CONTACT_FIELDS)):
            flags |= (1 | (2 if slot.get('footAgainstBone') else 0)) << (_CONTACT_SHIFT + 2 * len(parts))
            tool = tool[:24] + _CONTACT_TAIL.pack(*(min(65504., float(slot.get(key, -1.))) for key in _CONTACT_FIELDS))
        if opening and len(parts) < 2 and slot.get('stopPoints'):
            for j, point in enumerate(slot['stopPoints']):
                if point is None:
                    continue
                if j >= len(_STOP_KEYS) or not slot['stopBodies'][j] or not all(math.isfinite(v) for v in point[:3]):
                    raise ValueError('POSE_POINT: contact location without a finite, named witness')
                flags |= 1 << (_POINT_SHIFT + len(parts) * 4 + j)
                marks.append(_POINT.pack(*point))
        head = (label, tool, float(x), float(y), float(z),
                float(qx), float(qy), float(qz), float(qw), bits, klass)
        parts.append(_SLOT_SPLIT.pack(*head, *(min(65504., float(slot.get(key) or 0.)) for key in _SPLIT_KEYS)) if split
                     else _SLOT.pack(*head, float(slot.get('reactionN') or 0.)))
    if opening:
        parts.extend(marks)
        parts.extend(_LEFT.pack(tool['id'], tool['index'], tool['jawOpeningMm'], *tool['position'], *tool['quaternion'])
                     for tool in state.get('left') or ())
    head = _POSE.pack(float(meta.get('simulatedS', 0.)), float(state.get('elapsedSeconds') or 0.),
                      float(meta.get('lagS', 0.)), float(meta.get('committedEpochMs', 0.)),
                      float(meta.get('startEpochMs', 0.)), int(clock.get('ticks') or 0),
                      STATUS.get(meta.get('status'), 255), OPERATION.get(meta.get('operation'), 255),
                      outcome_class(meta.get('outcome')), len(slots), _state_bytes(meta.get('stateId')), flags,
                      int(meta.get('geometryRevision') or 0) & 0xffffffff)
    return b''.join((head, *parts))


def decode_pose(payload):
    """The reference decoder of a POSE payload (desktop/src/surgical-state-stream.ts mirrors it)."""
    (simulated, elapsed, lag, committed, started, ticks, status, operation, klass, count, state, flags,
     geometry) = _POSE.unpack_from(payload, 0)
    slots = {}
    after = _POSE.size + count * _SLOT.size
    mark_bits = (flags >> _POINT_SHIFT) & 255
    if mark_bits and (not flags & POSE_INSTRUMENT or not flags & POSE_STOP or mark_bits >> (min(2, count)*4)):
        raise ValueError('POSE_POINT: unexpected witness')
    for i in range(count):
        if flags & POSE_SPLIT:
            name, instrument, x, y, z, qx, qy, qz, qw, bits, slot_class, *split = _SLOT_SPLIT.unpack_from(
                payload, _POSE.size + i * _SLOT.size)
            reaction = split[1] if split[1] > 0. else split[0]
        else:
            name, instrument, x, y, z, qx, qy, qz, qw, bits, slot_class, reaction = _SLOT.unpack_from(
                payload, _POSE.size + i * _SLOT.size)
            split = None
        stop = {}
        if flags & POSE_STOP:
            force, *codes, jaw = _SLOT_JAW.unpack_from(name, 8)
            name, stop = name[:8], {'stiffForceN': None if math.isnan(force) else force, **{k: STOP_BODIES[c] for k, c in zip(_STOP_KEYS, codes)}}
            if flags & POSE_INSTRUMENT:
                stop.update(jawOpeningMm=jaw, driven=bool(bits & SLOT_DRIVEN))
                contents = (flags >> (_GRIP_SHIFT + 2 * i)) & 3
                if i < 2 and contents and bits & 4:
                    stop.update(gripContents=_GRIP_CONTENTS[contents], gripReactionN=struct.unpack_from('<e', name, 6)[0])
                    name = name[:6]
                contact = (flags >> (_CONTACT_SHIFT + 2 * i)) & 3
                if i < 2 and contact & 1:
                    values = _CONTACT_TAIL.unpack_from(instrument, 24)
                    instrument = instrument[:24]
                    stop.update((key, value) for key, value in zip(_CONTACT_FIELDS, values) if value >= 0.)
                    if contact & 2:
                        stop['footAgainstBone'] = True
                if i < 2 and flags & (15 << (_POINT_SHIFT + 4*i)):
                    marks = {}
                    for j, key in enumerate(_STOP_KEYS):
                        if flags & (1 << (_POINT_SHIFT + 4*i + j)):
                            x1, y1, z1, label, shaft = _POINT.unpack_from(payload, after)
                            after += _POINT.size
                            if not stop[key] or not all(map(math.isfinite, (x1, y1, z1))) or shaft > 1:
                                raise ValueError('POSE_POINT: invalid contact witness')
                            marks[key] = dict(point=[x1, y1, z1], label=label, shaft=bool(shaft))
                    stop['stopPoints'] = marks
        slots[name.rstrip(b'\0').decode()] = {
            'instrument': instrument.rstrip(b'\0').decode(), 'position': [x, y, z], 'quaternion': [qx, qy, qz, qw],
            'active': bool(bits & 1), 'inserted': bool(bits & 2), 'grip': bool(bits & 4), 'held': bool(bits & 8),
            'contact': bool(bits & SLOT_CONTACT), 'contactStop': bool(bits & SLOT_CONTACT_STOP),
            'placed': bool(bits & SLOT_PLACED),
            'outcomeClass': None if slot_class == OTHER else CLASS_NAMES.get(slot_class),
            **({'reactionN': reaction} if flags & (POSE_REACTION | POSE_SPLIT) else {}),
            **(dict(zip(_SPLIT_KEYS, split)) if split else {}), **stop}
    return {'simulatedS': simulated, 'elapsedSeconds': elapsed, 'lagS': lag, 'committedEpochMs': committed,
            'startEpochMs': started,
            'worldTicks': ticks, 'status': {v: k for k, v in STATUS.items()}.get(status),
            'operation': {v: k for k, v in OPERATION.items()}.get(operation, 'other'), 'outcomeClass': CLASS_NAMES[klass],
            'stateId': 'sha256:' + state.hex(), 'flags': flags, 'geometryRevision': geometry, 'slots': slots,
            **({'left': [{'id': i, 'index': index, 'jawOpeningMm': jaw, 'position': pose[:3], 'quaternion': pose[3:]}
                         for i, index, jaw, *pose in _LEFT.iter_unpack(payload[after:])]}
               if flags & POSE_INSTRUMENT else {})}


# --- FIELD ----------------------------------------------------------------------------------------------------
# Field records (``resectionlab.field-records.v1``): each bulk physical field of the view travels as one RECORD
# section per changed field, a revisioned typed buffer the renderer keeps and edits in place:
#
#   record header (32 bytes, '<HBBIIIIIII' less padding, see _RECORD): field id u16, op u8, dtype u8,
#   width u32 (elements per row), rows u32 (rows after apply), revision u32, base u32 (revision the record edits;
#   0 for FULL), count u32 (ranges or upserted keys), deleted u32 (KEYED: deleted keys), then
#     FULL    rows*width elements: the whole field;
#     RANGES  count (start u32, count u32) pairs, padded to 8, then the rows of those ranges in order; the field is
#             first resized to ``rows`` (dropped tail rows go; added rows are inside the ranges);
#     KEYED   count keys i32 (ascending), padded, then count rows, then ``deleted`` keys i32 (ascending), padded:
#             upsert then delete in a key-ascending map of fixed-width rows;
#     ABSENT  nothing: the field is no longer in the view.
#
# Elements are little-endian; float rows are bit-exact (f32 pial positions travel as their u32 bits). A record's
# revision is the FIELD seq that wrote it; ``base`` is the revision of the buffer it edits, so a decoder that holds
# another revision refuses it. Two consecutive records of one field compose into one (coalesce: union of ranges or
# keys, latest rows) - the renderer coalesces frames it has not drawn, and a native core can write the same bytes
# from its own arrays. Fields that are not bulk numeric data stay in the REPLY_JSON view delta.
FIELD_RECORDS = 'resectionlab.field-records.v1'


def _raw_section(code, dtype, count, body):
    return b''.join((_SECTION.pack(code, dtype, count, len(body) + _pad(len(body))), body, b'\0' * _pad(len(body))))


def _section(code, dtype, values):
    if isinstance(values, (bytes, bytearray)):
        return _raw_section(code, dtype, len(values), values)
    array = np.ascontiguousarray(values, _DTYPE[dtype])
    return _raw_section(code, dtype, int(array.size), array.tobytes())

REPLY_JSON, REMOVED_ADDED, REMOVED_DROPPED, REMOVAL_ROWS, RECORD = 1, 19, 20, 23, 32
CAVITY_WALL = 33                                  # physics/wall.hpp `wall_record`, only to an episode that asked for it
FULL, RANGES, KEYED, ABSENT = 0, 1, 2, 3
_RECORD = struct.Struct('<HBBIIIIII4x')          # 32 bytes
# Typed fields: id -> (view field, kind, dtype, width).
PIAL_POSITIONS, REMOVED_CELLS, MOVED_PAIRS, DEFORMATION_ROWS, FLUID_CELLS = 1, 2, 3, 4, 5
WALL = 6   # id 7 is reserved; the label wall includes vacant rows and carriers in the same record
_WALL_WIDTHS = frozenset(1 + words for n in (2, 4, 8)
                         for words in ((n**3 + 31) // 32 + 2 * (n**3 // 4), 3 * (n**3 // 4)))
TYPED = {PIAL_POSITIONS: (PIAL, 'dense', U32, 4), REMOVED_CELLS: ('removed', 'keyed', I32, 0),
         MOVED_PAIRS: ('moved', 'dense', I32, 2), DEFORMATION_ROWS: ('deformation', 'keyed', F64, 3),
         FLUID_CELLS: ('fluid', 'keyed', F64, 1)}
TYPED[WALL] = ('materialBoundaryV1', 'keyed', U32, None)   # the declaration gives the width of each episode row
# Native-world families (physics_episode.py), each under its native publication name and row layout; no Python view
# carries these names, so a Python episode never writes them.
FLUID_SPECIES, WOUNDS, COAGULATION, RIGID_BODIES, DETACHED_CELLS, TEMPERATURE = 8, 9, 10, 11, 12, 13
FLUID_LEDGER, INJURY, RELEASED_INSTRUMENTS, BODY_CELLS = 14, 15, 16, 17
CRUMBS, LOOSE_LEDGER, START_ISLANDS = 18, 19, 20
STAYS, SOFT_NODES, SOFT_PIECES, CUT_LINKS = 21, 22, 23, 24
TYPED.update({FLUID_SPECIES: ('fluidSpeciesV1', 'keyed', F64, 3), WOUNDS: ('woundsV1', 'keyed', F64, 12),
              COAGULATION: ('coagulationV1', 'keyed', F64, 1), RIGID_BODIES: ('rigidBodies', 'keyed', F64, 13),
              DETACHED_CELLS: ('detachedCells', 'keyed', U32, 1), TEMPERATURE: ('temperatureV1', 'keyed', F64, 3),
              FLUID_LEDGER: ('fluidLedgerV1', 'keyed', F64, 12), INJURY: ('injuryV1', 'keyed', U32, 2),
              RELEASED_INSTRUMENTS: ('releasedInstrumentsV1', 'keyed', F64, 5), BODY_CELLS: ('bodyCellsV1', 'keyed', U32, 3),
              CRUMBS: ('crumbsV1', 'keyed', U32, 2), LOOSE_LEDGER: ('looseLedgerV1', 'keyed', U32, 2),
              START_ISLANDS: ('startIslandsV1', 'keyed', U32, 3), STAYS: ('staysV1', 'keyed', F64, 9),
              SOFT_NODES: ('softNodesV1', 'keyed', U32, 3), SOFT_PIECES: ('softPiecesV1', 'keyed', U32, 25),
              CUT_LINKS: ('cutLinksV1', 'keyed', U32, 3)})
BY_NAME = {spec[0]: field for field, spec in TYPED.items() if field != WALL}


def _pial_rows(packet):
    """The decoded rows (u32 vertex, f32 xyz bits) of a pial packet, or None when it is not the registered form."""
    if (type(packet) is not dict or packet.get('schema') != 'resectionlab.source-pial-boundary.v1'
            or type(packet.get(PIAL_FIELD)) is not str):
        return None
    raw = base64.b64decode(packet[PIAL_FIELD], validate=True)
    if len(raw) % 16:
        return None
    return np.frombuffer(raw, '<u4').reshape(-1, 4)


def _int32(values):
    array = np.asarray(values, dtype=np.int64)
    if array.size and (array.min() < -2**31 or array.max() >= 2**31):
        return None
    return array.astype('<i4')


def _cells(value):
    if type(value) is not list or any(type(v) is not int for v in value):
        return None
    return _int32(value)


def _pairs(value):
    """``moved`` as (n, 2) int32 when it is exactly a list of [int, int] in int32 range, else None."""
    if type(value) is not list or not all(
            type(row) is list and len(row) == 2 and type(row[0]) is int and type(row[1]) is int for row in value):
        return None
    array = _int32([v for row in value for v in row])
    return None if array is None else array.reshape(-1, 2)


def _keyed(value, width):
    """``{int-text key: float or [float]*width}`` as (ascending int32 keys, float64 rows), else None."""
    if type(value) is not dict:
        return None
    keys, rows = [], []
    for key, row in value.items():
        if type(key) is not str or not key.lstrip('-').isdigit() or str(int(key)) != key:
            return None
        if width == 1:
            if type(row) is not float:
                return None
            row = [row]
        elif type(row) is not list or len(row) != width or any(type(v) is not float for v in row):
            return None
        keys.append(int(key))
        rows.append(row)
    array = _int32(keys)
    if array is None:
        return None
    order = np.argsort(array, kind='stable')
    if len(order) > 1 and np.any(np.diff(array[order]) == 0):
        return None
    return array[order], np.asarray(rows, '<f8').reshape(-1, width)[order]


def typed_value(field, value):
    """The typed buffer of view field value ``value`` (dense rows, or (keys, rows)), or None to keep it in JSON."""
    name, kind, dtype, width = TYPED[field]
    if field == PIAL_POSITIONS:
        return _pial_rows(value)
    if field == REMOVED_CELLS:
        # A strictly ascending cell list is a key set (rows of width 0); any other order stays in JSON.
        cells = _cells(value)
        if cells is None or (len(cells) > 1 and not np.all(np.diff(cells) > 0)):
            return None
        return cells, np.zeros((len(cells), 0), '<i4')
    if field == MOVED_PAIRS:
        return _pairs(value)
    return _keyed(value, width)


def json_value(field, buffer, packet=None):
    """The view field value a typed buffer stands for (the inverse of ``typed_value``)."""
    name, kind, dtype, width = TYPED[field]
    if field == PIAL_POSITIONS:
        return {**packet, PIAL_FIELD: base64.b64encode(np.ascontiguousarray(buffer, '<u4').tobytes()).decode('ascii')}
    if field == REMOVED_CELLS:
        return buffer[0].tolist()
    if field == MOVED_PAIRS:
        return buffer.reshape(-1, 2).tolist()
    keys, rows = buffer
    if width == 1:
        return {str(k): v for k, v in zip(keys.tolist(), rows.reshape(-1).tolist())}
    return {str(k): row for k, row in zip(keys.tolist(), rows.tolist())}


def _bits(rows):
    rows = np.ascontiguousarray(rows)
    return rows.view(f'V{rows.dtype.itemsize * rows.shape[1]}').reshape(-1) if rows.ndim == 2 and rows.size else rows


def _runs(index):
    """Consecutive runs of sorted row indices as (start, count) pairs."""
    if not len(index):
        return np.zeros((0, 2), '<u4')
    breaks = np.flatnonzero(np.diff(index) != 1) + 1
    starts = np.concatenate(([0], breaks))
    ends = np.concatenate((breaks, [len(index)]))
    return np.column_stack((index[starts], ends - starts)).astype('<u4')


class NativeWallBuffer(tuple):
    """Canonical (keys, rows) with native-only sparse transmission on the binary lane."""

    @classmethod
    def patch(cls, held, keys, rows):
        """Merge sorted, unique wall upserts. Only a FULL can remove a native sheet row.

        Save exact changed positions for a send against this particular predecessor.
        A blocked unit, reset or resend may use an older base. Keep no chain of snapshots.
        """
        old_keys, old_rows = held
        at = np.searchsorted(old_keys, keys)
        exists = at < len(old_keys)
        exists[exists] = old_keys[at[exists]] == keys[exists]
        changed = ~exists
        if exists.any():
            changed[exists] = _bits(old_rows)[at[exists]] != _bits(rows)[exists]
        take = at[changed]
        added = ~exists[changed]
        if added.any():
            # Each preceding insertion shifts the next output row by one.
            take += np.cumsum(added) - added
            size = len(old_keys) + int(added.sum())
            new_keys = np.empty(size, dtype=old_keys.dtype)
            new_rows = np.empty((size, old_rows.shape[1]), dtype=old_rows.dtype)
            retained = np.ones(size, bool)
            retained[take[added]] = False
            new_keys[retained], new_rows[retained] = old_keys, old_rows
            new_keys[take] = keys[changed]
        else:
            new_keys = old_keys
            new_rows = old_rows.copy() if take.size else old_rows
        if take.size:
            new_rows[take] = rows[changed]
        result = cls((new_keys, new_rows))
        result._prior = weakref.ref(old_keys), weakref.ref(old_rows)
        result._changed = take
        return result

    def changes_from(self, prior):
        if hasattr(self, '_prior') and self._prior[0]() is prior[0] and self._prior[1]() is prior[1]:
            return self._changed
        return None


_PACKED_WALL = 0x80  # op modifier, material-mask-v1 at n=4 only
_WALL_BLOCKS = ((1 << 16, 1, 3), (1 << 17, 3, 19), (3 << 18, 19, 35))


def _packed_wall(rows):
    """Flag column followed by each non-null block in row order. Omit uniform negative clamps too."""
    flags = rows[:, 0].copy()
    flags[np.all(rows[:, 19:] == 0x81818181, axis=1)] |= 1 << 19
    blocks = [flags.tobytes()]
    for skip, lo, hi in _WALL_BLOCKS:
        blocks.append(rows[(flags & skip) == 0, lo:hi].tobytes())
    return b''.join(blocks)


def record(field, revision, buffer, held=None):
    """The record turning ``held`` ((revision, buffer) or None) into ``buffer``: (op, base, ranges/keys, data)."""
    name, kind, dtype, width = TYPED[field]
    variable = width is None
    if variable:
        width = buffer[1].shape[1]
        if width not in _WALL_WIDTHS:
            raise ValueError('STATE_STREAM_INVALID: wall record width')
    dimensions = {'width': width} if variable else {}
    packed = field == WALL and width == 35 and isinstance(buffer, NativeWallBuffer)
    if packed:
        dimensions['packedWall'] = True
    if held is None or (variable and held[1][1].shape[1] != width):
        return {'field': field, 'op': FULL, 'revision': revision, 'base': 0, 'buffer': buffer, **dimensions}
    base_revision, old = held
    if kind == 'dense':
        m = min(len(old), len(buffer))
        changed = np.flatnonzero(_bits(old[:m]) != _bits(buffer[:m])) if m else np.zeros(0, np.int64)
        index = np.concatenate((changed, np.arange(m, len(buffer)))).astype(np.int64)
        if len(index) * 2 > len(buffer):
            return {'field': field, 'op': FULL, 'revision': revision, 'base': 0, 'buffer': buffer}
        return {'field': field, 'op': RANGES, 'revision': revision, 'base': base_revision, 'rows': len(buffer),
                'ranges': _runs(index), 'data': np.ascontiguousarray(buffer[index])}
    (old_keys, old_rows), (keys, rows) = old, buffer
    if packed and (indices := buffer.changes_from(old)) is not None:
        return {'field': field, 'op': KEYED, 'revision': revision, 'base': base_revision, 'rows': len(keys),
                'keys': keys[indices], 'data': rows[indices], 'deleted': keys[:0], **dimensions}
    if keys is old_keys:
        # The native publisher reuses the immutable key column when only values change.
        # Compare the exact bits, including signed zero, in row order without a second join.
        upsert = _bits(old_rows) != _bits(rows) if width and len(keys) else np.zeros(len(keys), bool)
        deleted = keys[:0]
    else:
        upsert, deleted = _key_changes(old_keys, old_rows, keys, rows, width)
    if not packed and int(upsert.sum()) * 2 > len(keys) + len(deleted):
        return {'field': field, 'op': FULL, 'revision': revision, 'base': 0, 'buffer': buffer, **dimensions}
    return {'field': field, 'op': KEYED, 'revision': revision, 'base': base_revision, 'rows': len(keys),
            'keys': keys[upsert], 'data': np.ascontiguousarray(rows[upsert]), 'deleted': deleted.astype('<i4'),
            **dimensions}


def _key_changes(old_keys, old_rows, keys, rows, width):
    at = np.searchsorted(old_keys, keys)
    present = at < len(old_keys)
    present[present] = old_keys[at[present]] == keys[present]
    same = np.zeros(len(keys), bool)
    if present.any():
        same[present] = True if width == 0 else _bits(old_rows[at[present]]) == _bits(rows[present])
    return ~same, old_keys[~np.isin(old_keys, keys, assume_unique=True)]


def _record_section(rec, *, direct=False):
    field, op = rec['field'], rec['op']
    name, kind, dtype, width = TYPED[field]
    if width is None:
        width = rec.get('width', 0)  # ABSENT has no row width
    item = _DTYPE[dtype]
    packed = rec.get('packedWall', False)
    wire_op = op | _PACKED_WALL if packed else op

    def column(data, dtype):
        rows = np.ascontiguousarray(data, dtype)
        return rows.reshape(-1).view(np.uint8) if direct else rows.tobytes()

    def keyed_data(data):
        return _packed_wall(np.ascontiguousarray(data, item)) if packed else column(data, item)

    if op == ABSENT:
        head, parts = _RECORD.pack(field, op, dtype, width, 0, rec['revision'], rec['base'], 0, 0), []
    elif op == FULL:
        if kind == 'dense':
            data = np.ascontiguousarray(rec['buffer'], item)
            rows, parts = len(data), [column(data, item)]
            head = _RECORD.pack(field, op, dtype, width, rows, rec['revision'], 0, 0, 0)
        else:
            keys, data = rec['buffer']
            parts = [column(keys, '<i4'), b'\0' * _pad(4 * len(keys)), keyed_data(data)]
            head = _RECORD.pack(field, wire_op, dtype, width, len(keys), rec['revision'], 0, len(keys), 0)
    elif op == RANGES:
        ranges = rec['ranges']
        parts = [column(ranges, '<u4'), column(rec['data'], item)]
        head = _RECORD.pack(field, op, dtype, width, rec['rows'], rec['revision'], rec['base'], len(ranges), 0)
    else:
        keys, deleted = rec['keys'], rec['deleted']
        parts = [column(keys, '<i4'), b'\0' * _pad(4 * len(keys)), keyed_data(rec['data']),
                 column(deleted, '<i4'), b'\0' * _pad(4 * len(deleted))]
        head = _RECORD.pack(field, wire_op, dtype, width, rec['rows'], rec['revision'], rec['base'], len(keys), len(deleted))
    if direct:
        # The join owns all bytes before the publisher can advance its immutable base.
        size = len(head) + sum(map(len, parts))
        return b''.join((_SECTION.pack(RECORD, U8, size, size + _pad(size)), head, *parts, b'\0' * _pad(size)))
    body = b''.join((head, *parts))
    return _raw_section(RECORD, U8, len(body), body)


def _parse_record(body):
    field, op, dtype, width, rows, revision, base, count, deleted = _RECORD.unpack_from(body, 0)
    packed = op & _PACKED_WALL
    op &= ~_PACKED_WALL
    if packed and (field != WALL or width != 35 or op not in (FULL, KEYED)):
        raise ValueError('STATE_STREAM_INVALID: packed wall')
    spec = TYPED.get(field)
    exact_width = ((width == 0 if op == ABSENT else width in _WALL_WIDTHS) if field == WALL
                   else spec is not None and spec[3] == width)
    if spec is None or spec[2] != dtype or not exact_width or op not in (FULL, RANGES, KEYED, ABSENT):
        raise ValueError('STATE_STREAM_INVALID: record header')
    if field == WALL and op == RANGES:
        raise ValueError('STATE_STREAM_INVALID: wall records are keyed')
    item = _DTYPE[dtype]
    offset = _RECORD.size
    kind = TYPED[field][1]
    rec = {'field': field, 'op': op, 'revision': revision, 'base': base, 'rows': rows}
    if field == WALL:
        rec['width'] = width

    def take(n, dtype_):
        nonlocal offset
        array = np.frombuffer(body, dtype_, n, offset)
        offset += n * dtype_.itemsize
        return array

    def skip_pad():
        nonlocal offset
        offset += _pad(offset)

    def keyed_data():
        if not packed:
            return take(count * width, item).reshape(count, width).copy()
        flags = take(count, item)
        if np.any(flags >= (1 << 20)) or np.any((flags & (3 << 18)) == (3 << 18)):
            raise ValueError('STATE_STREAM_INVALID: packed wall flags')
        data = np.full((count, width), 0x7f7f7f7f, item)
        data[:, 0] = flags & 0x7ffff
        data[:, 1:3] = 0
        data[(flags & (1 << 19)) != 0, 19:] = 0x81818181
        for skip, lo, hi in _WALL_BLOCKS:
            present = (flags & skip) == 0
            data[present, lo:hi] = take(int(present.sum()) * (hi-lo), item).reshape(-1, hi-lo)
        return data

    if op == FULL and kind == 'dense':
        rec['buffer'] = take(rows * width, item).reshape(-1, width).copy()
    elif op == FULL:
        keys = take(count, np.dtype('<i4')).copy()
        skip_pad()
        rec['buffer'] = keys, keyed_data()
    elif op == RANGES:
        rec['ranges'] = take(2 * count, np.dtype('<u4')).reshape(-1, 2).copy()
        n = int(rec['ranges'][:, 1].sum()) if count else 0
        rec['data'] = take(n * width, item).reshape(-1, width).copy()
    elif op == KEYED:
        rec['keys'] = take(count, np.dtype('<i4')).copy()
        skip_pad()
        rec['data'] = keyed_data()
        rec['deleted'] = take(deleted, np.dtype('<i4')).copy()
        offset += _pad(4 * deleted)
    if offset != len(body):
        raise ValueError('STATE_STREAM_INVALID: record size')
    return rec


def apply_record(held, rec):
    """The buffer after ``rec`` ((revision, buffer) or None before); the reference of the renderer's apply."""
    field, op = rec['field'], rec['op']
    if op == ABSENT:
        return None
    if op == FULL:
        return rec['revision'], rec['buffer']
    if held is None or held[0] != rec['base']:
        raise ValueError('STATE_STREAM_INVALID: record base revision')
    width = TYPED[field][3]
    if width is None:
        width = rec['width']
        if width != held[1][1].shape[1]:
            raise ValueError('STATE_STREAM_INVALID: changed wall width on keyed delta')
    if op == RANGES:
        old = held[1]
        buffer = np.empty((rec['rows'], width), old.dtype)
        keep = min(len(old), rec['rows'])
        buffer[:keep] = old[:keep]
        written = np.zeros(rec['rows'], bool)
        written[:keep] = True
        at = 0
        for start, count in rec['ranges'].tolist():
            if start + count > rec['rows']:
                raise ValueError('STATE_STREAM_INVALID: record range')
            buffer[start:start + count] = rec['data'][at:at + count]
            written[start:start + count] = True
            at += count
        if not written.all():
            raise ValueError('STATE_STREAM_INVALID: record leaves rows unwritten')
        return rec['revision'], buffer
    keys, rows = held[1]
    merged = dict(zip(keys.tolist(), rows))
    for key, row in zip(rec['keys'].tolist(), rec['data']):
        merged[key] = row
    for key in rec['deleted'].tolist():
        merged.pop(key, None)
    order = sorted(merged)
    if len(order) != rec['rows']:
        raise ValueError('STATE_STREAM_INVALID: record key count')
    return rec['revision'], (np.asarray(order, '<i4'), np.asarray([merged[k] for k in order], rows.dtype).reshape(len(order), width))


class FieldEncoder:
    """Encodes FIELD frames on the writer thread; keeps the typed buffers of the tokens still in flight."""

    def __init__(self):
        self._held = {}   # token -> {field: (revision, buffer)}

    def payload(self, reply, *, seq, skipped, build_ms, final=False):
        """The FIELD payload of ``reply`` (a ``QuietStep`` reply: full, or a view delta of its base token)."""
        delta = reply.get('viewDelta')
        token, base = reply.get('viewToken') or '', (delta or {}).get('base') or ''
        view = dict(reply['view'])
        residual = {**reply, 'view': view}
        changed = None if delta is None else set(delta['changed'])
        held = self._held.get(base, {}) if delta is not None else {}
        now = dict(held)
        records = []
        for field, (name, kind, dtype, width) in TYPED.items():
            if name not in view or (changed is not None and name not in changed):
                if changed is not None and name in changed and field in now:
                    records.append({'field': field, 'op': ABSENT, 'revision': seq, 'base': now.pop(field)[0]})
                continue
            buffer = typed_value(field, view[name])
            if buffer is None:
                if field in now:  # Sent in JSON this time: the decoder's buffer no longer stands for the field.
                    records.append({'field': field, 'op': ABSENT, 'revision': seq, 'base': now.pop(field)[0]})
                continue
            records.append(record(field, seq, buffer, held.get(field)))
            now[field] = (seq, buffer)
            if field == PIAL_POSITIONS:
                packet = dict(view[name])
                del packet[PIAL_FIELD]  # The rest of the packet (schema, bindings) travels in REPLY_JSON.
                view[name] = packet
            else:
                del view[name]
        if delta is not None:
            for name in delta.get('removed', ()):
                if name in BY_NAME and BY_NAME[name] in now:
                    records.append({'field': BY_NAME[name], 'op': ABSENT, 'revision': seq, 'base': now.pop(BY_NAME[name])[0]})
        self._held = {key: value for key, value in self._held.items() if key == base}
        self._held[token] = now
        sections = []
        if delta is not None and 'removedCells' in delta:
            added, dropped = _cells(delta['removedCells']['added']), _cells(delta['removedCells']['dropped'])
            if added is not None and dropped is not None:
                sections.append(_section(REMOVED_ADDED, I32, added))
                sections.append(_section(REMOVED_DROPPED, I32, dropped))
                residual['viewDelta'] = {**residual['viewDelta']}
                del residual['viewDelta']['removedCells']
        if delta is not None and 'removalFieldV1Changed' in delta and (cells := _cells(delta['removalFieldV1Changed'])) is not None:
            sections.append(_section(REMOVAL_ROWS, I32, cells))
            residual['viewDelta'] = {**residual['viewDelta']}
            del residual['viewDelta']['removalFieldV1Changed']
        text = json.dumps(residual, separators=(',', ':'), allow_nan=False).encode('utf-8')
        sections = [_section(REPLY_JSON, U8, text), *sections, *(_record_section(rec) for rec in records)]
        token_bytes, base_bytes = token.encode(), base.encode()
        tokens = token_bytes + base_bytes
        head = _FIELD.pack(seq, len(sections), (1 if delta is None else 0) | (2 if final else 0), skipped,
                           _state_bytes(reply['view'].get('stateId')), len(token_bytes), len(base_bytes), 0,
                           float(build_ms))
        return b''.join((head, tokens, b'\0' * _pad(len(tokens)), *sections))


def decode_field(payload):
    """``(header, {code: value})`` of a FIELD payload (``RECORD``: the list of records); the reference decoder."""
    seq, count, flags, skipped, state, token_bytes, base_bytes, _, build_ms = _FIELD.unpack_from(payload, 0)
    offset = _FIELD.size
    token = bytes(payload[offset:offset + token_bytes]).decode()
    base = bytes(payload[offset + token_bytes:offset + token_bytes + base_bytes]).decode()
    offset += token_bytes + base_bytes + _pad(token_bytes + base_bytes)
    sections = {RECORD: []}
    for _ in range(count):
        code, dtype, n, size = _SECTION.unpack_from(payload, offset)
        body = bytes(payload[offset + _SECTION.size:offset + _SECTION.size + size])
        offset += _SECTION.size + size
        if code == RECORD:
            sections[RECORD].append(_parse_record(body[:n]))
            continue
        if code in sections:
            raise ValueError('STATE_STREAM_INVALID: repeated section')
        if code == REPLY_JSON:
            sections[code] = json.loads(body[:n].decode('utf-8'))
        elif code in (REMOVED_ADDED, REMOVED_DROPPED, REMOVAL_ROWS):
            sections[code] = np.frombuffer(body[:n * 4], '<i4')
        elif code == CAVITY_WALL:
            sections[code] = body[:n]
        else:
            raise ValueError(f'STATE_STREAM_INVALID: unknown section {code}')
    if offset != len(payload):
        raise ValueError('STATE_STREAM_INVALID: trailing bytes')
    if len({rec['field'] for rec in sections[RECORD]}) != len(sections[RECORD]):
        raise ValueError('STATE_STREAM_INVALID: repeated record')
    return {'seq': seq, 'full': bool(flags & 1), 'final': bool(flags & 2), 'skipped': skipped,
            'stateId': 'sha256:' + state.hex(), 'token': token, 'base': base, 'buildMs': build_ms}, sections


def wire_reply(sections, held=None):
    """The JSON-form reply (view delta or full) a FIELD frame stands for, and the typed buffers now held.

    ``held`` is ``{field: (revision, buffer)}`` of the frame's base (None: nothing held). Returns ``(reply,
    buffers)``: the reply exactly as the JSON path would have sent it, which the client merges with the view-delta
    rules (surgical-view-delta.ts).
    """
    reply = sections[REPLY_JSON]
    view = reply['view']
    buffers = dict(held or {}) if 'viewDelta' in reply else {}
    for rec in sections[RECORD]:
        field = rec['field']
        value = apply_record(buffers.get(field), rec)
        if value is None:
            buffers.pop(field, None)
            continue
        buffers[field] = value
        name = TYPED[field][0]
        view[name] = json_value(field, value[1], view.get(name)) if field == PIAL_POSITIONS else json_value(field, value[1])
    if REMOVED_ADDED in sections:
        reply['viewDelta']['removedCells'] = {'added': sections[REMOVED_ADDED].tolist(),
                                              'dropped': sections[REMOVED_DROPPED].tolist()}
    if REMOVAL_ROWS in sections:
        reply['viewDelta']['removalFieldV1Changed'] = sections[REMOVAL_ROWS].tolist()
    return reply, buffers


def coalesce(first, second):
    """One record equal to applying ``first`` then ``second`` (the same field; ``second`` edits ``first``'s revision).

    The reference of the renderer's coalescing: union of ranges or keys, the later rows win.
    """
    if first['field'] != second['field']:
        raise ValueError('STATE_STREAM_INVALID: coalesce across fields')
    if second['op'] in (FULL, ABSENT):
        return second
    if second['base'] != first['revision'] or first['op'] == ABSENT:
        raise ValueError('STATE_STREAM_INVALID: record base revision')
    kind, width = TYPED[first['field']][1], TYPED[first['field']][3]
    if width is None:
        width = first['width']
        if width != second['width']:
            raise ValueError('STATE_STREAM_INVALID: coalesce across wall widths')
    if first['op'] == FULL:
        revision, buffer = apply_record((first['revision'], first['buffer']), second)
        return {**first, 'revision': revision, 'buffer': buffer}
    if kind == 'dense':
        rows = second['rows']
        data = {}
        at = 0
        for rec in (first, second):
            for start, count in rec['ranges'].tolist():
                for i in range(count):
                    if start + i < rows:
                        data[start + i] = rec['data'][at + i]
                at += count
            at = 0
        index = np.asarray(sorted(data), np.int64)
        return {**second, 'base': first['base'], 'ranges': _runs(index),
                'data': np.asarray([data[i] for i in index.tolist()], second['data'].dtype).reshape(-1, width)}
    upserts = dict(zip(first['keys'].tolist(), first['data']))
    deleted = set(first['deleted'].tolist())
    for key in second['deleted'].tolist():
        upserts.pop(key, None)
        deleted.add(key)
    for key, row in zip(second['keys'].tolist(), second['data']):
        upserts[key] = row
        deleted.discard(key)
    keys = sorted(upserts)
    return {**second, 'base': first['base'], 'keys': np.asarray(keys, '<i4'),
            'data': np.asarray([upserts[k] for k in keys], second['data'].dtype).reshape(len(keys), width),
            'deleted': np.asarray(sorted(deleted), '<i4')}


# --- transport ------------------------------------------------------------------------------------------------
_NATIVE_UNTRACED = object()


class StreamWriter:
    """Writes frames to one binary file descriptor from its own thread; the simulation thread only enqueues.

    ``put(job)`` takes finished bytes, or a callable returning bytes (encoded on this thread). The thread never
    reads or writes an engine. ``stats`` records bytes and encode/write milliseconds per frame kind.
    """

    def __init__(self, fd, *, clock=time.perf_counter):
        self.fd, self.clock = fd, clock
        self._queue = queue.SimpleQueue()
        self._trace = os.environ.get('RESSECTIONLAB_EPISODE_LATENCY') == '1'
        self.stats = []
        self.failure = None
        self._thread = threading.Thread(target=self._run, name='resection-stream-writer', daemon=True)
        self._thread.start()

    def put(self, kind, job, on_written=None):
        sample = (self.clock(), self._queue.qsize()) if self._trace else None
        self._queue.put((kind, job, on_written, sample))

    def native_delivery(self):
        """One native episode. Only a complete hands snapshot and a cumulative FIELD may supersede
        unsent work. Each queue ticket takes the oldest surviving sample, preserving publication order.
        A write in progress owns its bytes. END follows both tickets on the ordinary FIFO.
        """
        pending = {}
        lock = threading.Lock()
        coalesced = {'pose': 0, 'field': 0}
        # Ordered hands have their own bounded tickets, independent of
        # field credits. Losing a ticket forces a paired UNIT to resync.
        pose_slots = threading.BoundedSemaphore(64)

        def take():
            with lock:
                return pending.pop(next(iter(pending)))

        def offer(kind, data):
            # Only a traced native episode exports pipe rows at END. Ordinary
            # live-loop writers still need their per-kind timing reports.
            if (kind == POSE and len(data) >= _HEADER.size and data[:4] == MAGIC and
                    struct.unpack_from('<H', data, 22)[0]):
                if not pose_slots.acquire(blocking=False):
                    return False
                sample = (self.clock(), self._queue.qsize()) if self._trace else _NATIVE_UNTRACED
                self._queue.put((kind, data, lambda _: pose_slots.release(), sample))
                return True
            if kind not in (POSE, FIELD):
                sample = (self.clock(), self._queue.qsize()) if self._trace else _NATIVE_UNTRACED
                self._queue.put((kind, data, None, sample))
                return
            with lock:
                sample = (self.clock(), len(pending)) if self._trace else _NATIVE_UNTRACED
                if kind in pending:
                    del pending[kind]
                    coalesced['pose' if kind == POSE else 'field'] += 1
                else:
                    self._queue.put(take)
                pending[kind] = (kind, data, None, sample)

        return offer, coalesced

    def flush(self, timeout=30.):
        done = threading.Event()
        self._queue.put((None, None, done.set, None))
        done.wait(timeout)

    def close(self):
        self._queue.put(None)
        self._thread.join(5.)

    def _run(self):
        while True:
            item = self._queue.get()
            if item is None:
                return
            kind, job, on_written, sample = item() if callable(item) else item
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
                if sample is not _NATIVE_UNTRACED:
                    row = {'kind': kind, 'bytes': len(data), 'encodeMs': (encoded - started) * 1000,
                           'writeMs': (self.clock() - encoded) * 1000}
                    if sample is not None:
                        queued, depth = sample
                        row.update(depth=depth, queueMs=(started - queued) * 1000.,
                                   revision=struct.unpack_from('<I', data, 12)[0] if len(data) >= 16 else None)
                    self.stats.append(row)
                if on_written is not None:
                    on_written(len(data))
            except Exception as error:  # noqa: BLE001 - reported once; the loop ends its stream
                if self.failure is None:
                    self.failure = error
