"""The binary live state stream (surgical_state_stream) on generated cases; no patient data.

A view reconstructed from the binary FIELD frames equals the full view of the shown state field for field, for
random acknowledgement (skip) patterns, over a CUSA cut with removal and brain-shift settling and over a Frazier
grip, draw and release; every committed quantum has exactly one POSE frame carrying the engine's accepted pose.
"""
import json
import random
from unittest.mock import patch

import numpy as np
import pytest

from resectionlab import surgical_live_loop as live_loop, surgical_state_stream as stream
from resectionlab.desktop_bridge import _Request

from test_surgical_live_loop import ADVANCE, APPLY, grip_client, grip_intent, prepared  # noqa: F401
from test_surgical_view_delta import canonical, expected_reply, merge, realism_package  # noqa: F401


class StreamDisplay:
    """A desktop that decodes every frame, rebuilds the view from FIELD frames and acknowledges after ``delay(n)``."""

    def __init__(self, client, delay=lambda n: 0):
        self.client, self.delay, self.pending, self.loop = client, delay, [], None
        self.poses, self.fields, self.checked, self.quantum, self.rows, self.ended = [], [], 0, 0, None, False
        self.pose_engine_slots, self.outcomes = [], []

    def emit(self, payload):
        raise AssertionError('a streamed loop must not publish JSON live states')

    def emit_binary(self, kind, job):
        data = job() if callable(job) else job
        k, header_bytes, size, seq, quantum, input_seq, loop_id = stream.parse_header(data)
        assert k == kind and loop_id == self.loop.loop_id and len(data) == header_bytes + size
        payload = data[header_bytes:]
        if kind == stream.END:
            self.ended = True
            return
        if kind == stream.POSE:
            pose = stream.decode_pose(payload)
            engine = self.client.session.surgical_sessions[self.client.case_hash][1]
            self.pose_engine_slots.append({name: (slot['position'], slot['quaternion'], slot['active'])
                                           for name, slot in engine.state['slots'].items()})
            assert seq == len(self.poses) + 1
            self.poses.append((quantum, input_seq, pose))
            return
        header, sections = stream.decode_field(payload)
        assert header['seq'] == seq == len(self.fields) + 1
        reply, self.rows = stream.wire_reply(sections, self.rows)
        self.outcomes.append(reply.get('outcome'))
        # The reconstructed reply equals the JSON path's, through the ordinary view-delta merge.
        held = merge(self.client.held, json.loads(json.dumps(reply)))
        self.client.held = held
        view, rows, _ = expected_reply(self.client.session, self.client.case_hash)
        assert canonical(held['view']) == canonical(view)
        assert canonical(held['timeline']) == canonical(rows)
        assert header['stateId'] == view['stateId'] and held['viewToken'] == header['token']
        self.checked += 1
        self.fields.append(header)
        self.pending.append((self.quantum + self.delay(len(self.fields)), header['token']))

    def make_request(self, index):
        self.quantum = index
        for due, token in list(self.pending):
            if due <= index:
                self.loop.post(ack=token)
                self.pending.remove((due, token))
        return _Request(f'stream-test:{index}')


def run_stream(client, script, *, quantum=.05, delay=lambda n: 0, max_seconds=8., extra=None):
    display = StreamDisplay(client, delay)
    loop = live_loop.LiveLoop('stream-test', quantum=quantum, max_seconds=max_seconds, intent=script[0]['intent'],
                              seq=script[0].get('seq', 1), real_time=False, script=script[1:])
    display.loop = loop
    held = client.held
    args = {'caseHash': client.case_hash, 'expectedStateId': held['view']['stateId'], 'stateStream': True,
            'expectedEpisodeId': held['branchId'], 'practiceHistory': 'selected', 'viewBase': held['viewToken'],
            **(extra or {})}

    def finish_pending(_):
        _, token = display.pending.pop(0)
        assert loop.post(ack=token)

    with patch.object(loop._cond, 'wait', side_effect=finish_pending):
        summary = loop.run(client.session, args, display.make_request, display.emit, display.emit_binary)
    return summary, display


def check_poses(summary, display):
    quanta = summary['quanta']
    assert display.ended and len(display.poses) == len(quanta) == summary['stateStream']['poses']
    for row, (quantum, input_seq, pose), slots in zip(quanta, display.poses, display.pose_engine_slots):
        assert (quantum, input_seq, pose['stateId'], pose['status']) == (
            row['quantum'], row['inputSeq'], row['stateId'], row['status'])
        # Bit-exact float64 accepted poses of the committed engine state.
        assert {name: (s['position'], s['quaternion'], s['active']) for name, s in pose['slots'].items()} == slots


@pytest.mark.parametrize('seed', [0, 5, 17])
def test_field_frames_rebuild_the_full_view_for_random_skip_patterns(realism_package, tmp_path, seed):
    rng = random.Random(seed)
    client = prepared(realism_package, tmp_path / f'stream-{seed}')
    try:
        script = [{'quantum': 0, 'seq': 1, 'intent': ADVANCE}, {'quantum': 5, 'seq': 2, 'intent': APPLY},
                  {'quantum': 9, 'seq': 3, 'intent': ADVANCE}, {'quantum': 16, 'seq': 4, 'intent': None}]
        summary, display = run_stream(client, script, delay=lambda n: rng.choice([0, 0, 1, 2, 4]))
        check_poses(summary, display)
        assert summary['operatorOutcome'] == {'status': summary['outcome']['status'],
                                              'refusalClass': stream.CLASS_NAMES[stream.outcome_class(summary['outcome'])]}
        assert display.checked == len(display.fields) == summary['stateStream']['fields'] >= 3
        assert display.fields[0]['full'] is False
        assert client.held['view']['stateId'] == summary['stateId']
        if seed:
            assert sum(header['skipped'] for header in display.fields) > 0
        # Removal happened and travelled as a typed section somewhere in the run.
        assert client.held['view']['removed']
    finally:
        client.session.close()


def test_grip_draw_and_release_stream_exactly(grip_client):
    client = grip_client
    summary, display = run_stream(client, [{'quantum': 0, 'seq': 1, 'intent': grip_intent(client)},
                                           {'quantum': 5, 'seq': 2, 'intent': None}], quantum=.1,
                                  delay=lambda n: n % 2)
    assert summary['reason'] == 'Hold released.' and summary['gripNeutralized']
    assert [row['operation'] for row in summary['quanta']] == ['activate', 'move', 'move', 'move', 'move', 'deactivate']
    check_poses(summary, display)
    assert display.poses[1][2]['slots']['left']['grip'] or display.poses[1][2]['slots']['left']['held']
    assert client.held['view']['stateId'] == summary['stateId']


def test_pose_frame_layout_and_outcome_classes():
    class Engine:
        state = {'slots': {'right': {'instrument': 'cusa', 'position': [1.5, -2.25, 3.125],
                                     'quaternion': [0., 0., .6, .8], 'active': True, 'inserted': True, 'grip': []},
                           'left': {'instrument': 'dissector', 'position': [0., 0., 0.], 'quaternion': [0, 0, 0, 1],
                                    'active': False, 'inserted': False, 'grip': []}},
                 'holds': {}, 'contact': [5], 'elapsedSeconds': 12.5, 'worldClockV2': {'ticks': 500}}
    state_id = 'sha256:' + 'ab' * 32
    payload = stream.pose_payload(Engine, {'stateId': state_id, 'status': 'partial', 'operation': 'apply',
                                           'simulatedS': .3, 'lagS': .02, 'committedEpochMs': 1.5e12,
                                           'outcome': {'status': 'partial', 'reasonCode': 'PROTECTED_STRUCTURE'}})
    assert len(payload) == 88 + 2 * 112
    data = stream.frame(stream.POSE, 'surgical-x', 7, 3, 2**40, payload)
    kind, header_bytes, size, seq, quantum, input_seq, loop = stream.parse_header(data)
    assert (kind, size, seq, quantum, input_seq, loop) == (stream.POSE, len(payload), 7, 3, 2**40, 'surgical-x')
    assert header_bytes % 8 == 0
    pose = stream.decode_pose(data[header_bytes:])
    assert pose['stateId'] == state_id and pose['worldTicks'] == 500 and pose['flags'] & stream.CONTACT
    # A protected-structure stop is the one contact class, as an operator feels it (surgical_observation_leakage).
    assert pose['outcomeClass'] == 'contact-limit' and pose['status'] == 'partial' and pose['operation'] == 'apply'
    assert list(pose['slots']) == ['left', 'right'] and pose['slots']['right']['position'] == [1.5, -2.25, 3.125]
    assert pose['slots']['right']['active'] and not pose['slots']['left']['inserted']
    assert pose['geometryRevision'] == 0      # undeclared: the viewer never holds this POSE
    # A4: a native POSE names the newest field revision of its tick in the formerly reserved word.
    declared = stream.pose_payload(Engine, {'stateId': state_id, 'geometryRevision': 4321})
    assert len(declared) == len(payload) and stream.decode_pose(declared)['geometryRevision'] == 4321
    # POSE layout revision 2 (O1): a slot's reactionN rides in revision 1's zero padding, flagged; same size. A record
    # without it is byte-identical to revision 1 and decodes without the field.
    assert not pose['flags'] & stream.POSE_REACTION and 'reactionN' not in pose['slots']['right']
    assert payload[88 + 112 + 106:88 + 2 * 112] == b'\0' * 6
    Engine.state['slots']['right']['reactionN'] = .0125
    Engine.state['slots']['left']['reactionN'] = 0.
    reacting = stream.pose_payload(Engine, {'stateId': state_id})
    decoded = stream.decode_pose(reacting)
    assert len(reacting) == len(payload) and decoded['flags'] & stream.POSE_REACTION
    assert decoded['slots']['right']['reactionN'] == pytest.approx(.0125, rel=1e-7)
    assert decoded['slots']['left']['reactionN'] == 0. and 'placedReactionN' not in decoded['slots']['left']
    # Revision 3: three half floats in bytes 106-111 (soft reaction, stop force, placed load); same size, POSE_REACTION
    # clear, so a revision 2 decoder ignores them; reactionN is derived (the stop's force when stopped, else the soft).
    Engine.state['slots']['right'].update(softReactionN=.0125, stopForceN=2.5, placedReactionN=.8)
    split = stream.pose_payload(Engine, {'stateId': state_id})
    placed = stream.decode_pose(split)
    assert len(split) == len(payload) and placed['flags'] & stream.POSE_SPLIT and not placed['flags'] & stream.POSE_REACTION
    right, left = placed['slots']['right'], placed['slots']['left']
    assert (right['softReactionN'], right['stopForceN'], right['placedReactionN']) == pytest.approx((.0125, 2.5, .8), rel=1e-3)
    assert (left['softReactionN'], left['stopForceN'], left['placedReactionN']) == (0., 0., 0.)
    assert right['reactionN'] == 2.5 and right['position'] == [1.5, -2.25, 3.125]
    # Revision 4: the stiff contacts' own force and what stops the tool, in the unused end of the slot's name; same size.
    assert not placed['flags'] & stream.POSE_STOP and 'stopTip' not in right
    Engine.state['slots']['right'].update(stiffForceN=1.5, stopBodies=(0, 5, 0, 7))
    Engine.state['slots']['left'].update(stiffForceN=0., stopBodies=(9, 0, 0, 0))
    named = stream.pose_payload(Engine, {'stateId': state_id})
    slots = stream.decode_pose(named)['slots']
    assert len(named) == len(payload) and list(slots) == ['left', 'right']
    assert slots['right'] == {**right, 'stiffForceN': 1.5, 'stopTip': None, 'stopShaft': 'vein', 'instrumentTip': None, 'instrumentShaft': 'otherInstrument'}
    Engine.state['slots']['right']['stiffForceN'] = float('nan')
    unknown = stream.decode_pose(stream.pose_payload(Engine, {'stateId': state_id}))['slots']['right']
    assert unknown['stiffForceN'] is None and unknown['stopShaft'] == 'vein'
    assert slots['left'] == {**left, 'stiffForceN': 0., 'stopTip': 'contactLimit', 'stopShaft': None, 'instrumentTip': None, 'instrumentShaft': None}
    # Revision 5: the jaws' opening in the slot's last two spare bytes and the driven bit; a row per instrument left in the
    # field after the slots, and not a byte without one.
    assert not decoded['flags'] & stream.POSE_INSTRUMENT and 'left' not in decoded and 'driven' not in slots['right']
    Engine.state['slots']['right'].update(stiffForceN=1.5, jawOpeningMm=3.7, driven=True)
    Engine.state['slots']['left'].update(jawOpeningMm=0.)
    jaws = stream.pose_payload(Engine, {'stateId': state_id})
    drawn = stream.decode_pose(jaws)
    assert len(jaws) == len(payload) and drawn['left'] == [] and drawn['flags'] & stream.POSE_INSTRUMENT
    assert drawn['slots']['right'] == {**slots['right'], 'driven': True, 'jawOpeningMm': pytest.approx(3.7, abs=1e-3)}
    assert drawn['slots']['left'] == {**slots['left'], 'driven': False, 'jawOpeningMm': 0.}
    Engine.state['left'] = [{'id': 7, 'index': 2, 'jawOpeningMm': 2., 'position': (1.5, -2.25, 90.125), 'quaternion': (0., .6, 0., .8)}]
    resting = stream.pose_payload(Engine, {'stateId': state_id})
    assert len(resting) == len(payload) + 36 and stream.decode_pose(resting)['slots'] == drawn['slots']
    assert stream.decode_pose(resting)['left'] == [{'id': 7, 'index': 2, 'jawOpeningMm': 2., 'position': [1.5, -2.25, 90.125],
                                                    'quaternion': pytest.approx([0., .6, 0., .8], abs=1e-6)}]
    del Engine.state['left']
    for slot in Engine.state['slots'].values():
        for key in ('softReactionN', 'stopForceN', 'placedReactionN', 'stiffForceN', 'stopBodies', 'jawOpeningMm', 'driven'):
            slot.pop(key, None)
    for slot in Engine.state['slots'].values():
        del slot['reactionN']
    with pytest.raises(ValueError):
        stream.parse_header(b'XXXX' + data[4:])
    assert stream.outcome_class({'status': 'accepted', 'events': [{'kind': 'contact_stop'}]}) == stream.CONTACT_STOP
    assert stream.outcome_class({'status': 'partial', 'reasonCode': 'BONE_CUTTING_IN_PROGRESS',
                                 'events': [{'kind': 'drill_contact_dwell'}]}) == stream.CUTTING_DWELL
    assert stream.outcome_class({'status': 'rejected', 'reasonCode': 'WORKSPACE_LIMIT'}) == stream.REFUSED_WORKSPACE
    assert stream.outcome_class({'status': 'rejected', 'reasonCode': 'TASK_ADMISSION'}) == stream.REFUSED_GUARD


def test_outcome_classes_never_name_what_the_instrument_met():
    # Every code that names the material or structure met (the leakage check's contact markers) maps to one class
    # per visible status, so a POSE frame or operatorOutcome cannot tell a protected structure from retained tissue.
    from resectionlab.surgical_observation_leakage import CONTACT_CLASS, refusal_class
    codes = ['PROTECTED_STRUCTURE', 'RETAINED_TISSUE_COLLISION', 'VESSEL_WALL_SWEEP_UNSAFE', 'SHAFT_COLLISION',
             'TISSUE_ASPIRATION_IN_PROGRESS', 'SPARED_TRACT_CONTACT', 'MEMBRANE_CONTACT', 'VESSEL_LUMEN_BREACH']
    assert all(refusal_class(code) == CONTACT_CLASS for code in codes)
    for status in ('rejected', 'partial', 'accepted'):
        classes = {stream.outcome_class({'status': status, 'reasonCode': code,
                                         'events': [{'kind': 'cusa_contact_dwell'}]}) for code in codes}
        assert len(classes) == 1, (status, classes)


def test_field_records_round_trip_pial_rows_and_typed_fields():
    rows = np.arange(40, dtype='<u4').reshape(10, 4)
    packet = {'schema': 'resectionlab.source-pial-boundary.v1', 'positionsSha256': 'p', 'trianglesSha256': 't',
              'ownersSha256': 'o'}
    import base64
    encode = lambda r: {**packet, 'positionsByVertexLE': base64.b64encode(r.tobytes()).decode()}
    encoder = stream.FieldEncoder()
    full = {'view': {'stateId': 'sha256:' + '00' * 32, 'sourcePialBoundaryV1': encode(rows), 'removed': [1, 2, 3],
                     'moved': [[1, 2], [3, 4]], 'deformation': {'7': [.5, 1.5, -2.]}, 'fluid': {'4': .5}},
            'viewToken': 'a'}
    header, sections = stream.decode_field(encoder.payload(full, seq=1, skipped=0, build_ms=1.))
    assert header['full'] and {r['op'] for r in sections[stream.RECORD]} == {stream.FULL}
    # The six native-only families have their own round trip in test_physics_episode.py.
    assert {r['field'] for r in sections[stream.RECORD]} == {
        stream.PIAL_POSITIONS, stream.REMOVED_CELLS, stream.MOVED_PAIRS, stream.DEFORMATION_ROWS, stream.FLUID_CELLS}
    assert 'removed' not in sections[stream.REPLY_JSON]['view']  # bulk fields travel only as typed records
    reply, held = stream.wire_reply(sections)
    assert canonical(reply['view']) == canonical(json.loads(json.dumps(full['view'])))
    changed = rows.copy()
    changed[[2, 7], 1] += 1
    view = {'stateId': 'sha256:' + '11' * 32, 'sourcePialBoundaryV1': encode(changed), 'removed': [1, 2, 3, 9],
            'deformation': {'7': [.5, 1.5, -2.], '2': [0., 0., 1.]}, 'fluid': {'4': .5, '6': .25}}
    delta = {'view': view, 'viewToken': 'b',
             'viewDelta': {'base': 'a', 'changed': ['stateId', *view], 'removed': ['moved'], 'ledgers': {}, 'carried': []}}
    header, sections = stream.decode_field(encoder.payload(delta, seq=2, skipped=0, build_ms=1.))
    records = {r['field']: r for r in sections[stream.RECORD]}
    pial = records[stream.PIAL_POSITIONS]
    assert pial['op'] == stream.RANGES and pial['ranges'].tolist() == [[2, 1], [7, 1]] and pial['base'] == 1
    assert records[stream.REMOVED_CELLS]['keys'].tolist() == [9]             # an added cell is one upserted key
    assert records[stream.DEFORMATION_ROWS]['keys'].tolist() == [2]            # one upserted key
    assert records[stream.MOVED_PAIRS]['op'] == stream.ABSENT and not header['full']
    reply, held = stream.wire_reply(sections, held)
    assert canonical(reply['view']) == canonical(view) and stream.MOVED_PAIRS not in held
    # A record that names a revision the decoder does not hold is refused.
    with pytest.raises(ValueError, match='base revision'):
        stream.wire_reply(stream.decode_field(encoder.payload({**delta, 'viewToken': 'c', 'view': {
            **view, 'removed': [1, 2, 3, 4, 9]}, 'viewDelta': {**delta['viewDelta'], 'base': 'b'}},
            seq=3, skipped=0, build_ms=1.))[1], {})


@pytest.mark.parametrize('seed', range(6))
def test_coalesced_records_equal_applying_them_in_order(seed):
    """Union of ranges or keys with the latest rows, for random dense and keyed edits (the renderer's rule)."""
    rng = np.random.default_rng(seed)
    for field in (stream.PIAL_POSITIONS, stream.REMOVED_CELLS, stream.DEFORMATION_ROWS, stream.FLUID_CELLS):
        _, kind, dtype, width = stream.TYPED[field]
        item = stream._DTYPE[dtype]

        def value():
            if kind == 'dense':
                return rng.integers(0, 50, (int(rng.integers(0, 12)), width)).astype(item)
            keys = np.unique(rng.integers(0, 30, int(rng.integers(0, 12)))).astype('<i4')
            return keys, rng.integers(0, 4, (len(keys), width)).astype(item)
        states = [value() for _ in range(4)]
        held = stream.apply_record(None, stream.record(field, 1, states[0]))
        records = [stream.record(field, n + 2, states[n + 1], (n + 1, states[n])) for n in range(3)]
        step = held
        for rec in records:
            step = stream.apply_record(step, rec)
        merged = records[0]
        for rec in records[1:]:
            merged = stream.coalesce(merged, rec)
        once = stream.apply_record(held, merged)
        for a, b in ((step, once), (step, (4, states[3]))):
            assert a[0] == b[0]
            if kind == 'dense':
                assert np.array_equal(a[1], b[1])
            else:
                assert np.array_equal(a[1][0], b[1][0]) and np.array_equal(a[1][1], b[1][1])


GOLDEN = 'desktop/tests/fixtures/state-stream-frames.json'


def golden_frames():
    """Frames decoded by desktop/tests/surgical-state-stream.test.mjs, and the views they must rebuild."""
    import base64
    packet = {'schema': 'resectionlab.source-pial-boundary.v1', 'positionsSha256': 'p', 'trianglesSha256': 't',
              'ownersSha256': 'o'}
    enc = lambda r: {**packet, 'positionsByVertexLE': base64.b64encode(r.tobytes()).decode()}
    rows = (np.arange(11 * 4, dtype='<u4').reshape(11, 4) * 7919).astype('<u4')
    encoder = stream.FieldEncoder()
    full = {'caseHash': 'case', 'branchId': 'ep', 'viewToken': 'vd1:t:1', 'timeline': [{'n': 1}],
            'view': {'stateId': 'sha256:' + '01' * 32, 'sourcePialBoundaryV1': enc(rows), 'removed': [3, 5],
                     'moved': [[1, 2], [3, 4]], 'deformation': {'9': [0.1, -2.5, 3.0]}, 'fluid': {'a': 1},
                     'history': [{'n': 1}]}}
    frames = [stream.frame(stream.FIELD, 'surgical-t', 1, 0, 1, encoder.payload(full, seq=1, skipped=0, build_ms=2.5))]
    changed = rows.copy()
    changed[[0, 4, 10], 2] += 3
    delta = {'caseHash': 'case', 'branchId': 'ep', 'viewToken': 'vd1:t:2', 'timeline': [{'n': 2}],
             'view': {'stateId': 'sha256:' + '02' * 32, 'sourcePialBoundaryV1': enc(changed), 'removed': [3, 5, 8],
                      'moved': [[1, 2]], 'deformation': {'9': [0.1, -2.5, 3.5], '12': [1.0, 2.0, 3.0]},
                      'history': [{'n': 2}]},
             'viewDelta': {'schema': 'resectionlab.view-delta.v1', 'base': 'vd1:t:1',
                           'changed': ['stateId', 'sourcePialBoundaryV1', 'removed', 'moved', 'deformation', 'history'],
                           'removed': [], 'ledgers': {'history': {'from': 1}}, 'carried': [], 'timeline': {'from': 1},
                           'removedCells': {'added': [8], 'dropped': []}, 'removalFieldV1Changed': [8, 77]}}
    frames.append(stream.frame(stream.FIELD, 'surgical-t', 2, 3, 2, encoder.payload(delta, seq=2, skipped=2, build_ms=1.25)))
    engine = type('Engine', (), {'state': {'slots': {'right': {
        'instrument': 'cusa', 'position': [1.5, -2.25, 3.125], 'quaternion': [0., 0., .6, .8], 'active': True,
        'inserted': True, 'grip': []}}, 'holds': {}, 'contact': [], 'elapsedSeconds': 3.25, 'worldClockV2': {'ticks': 130}}})
    frames.append(stream.frame(stream.POSE, 'surgical-t', 4, 3, 2, stream.pose_payload(engine, {
        'stateId': 'sha256:' + '02' * 32, 'status': 'accepted', 'operation': 'apply', 'simulatedS': .4, 'lagS': .1,
        'committedEpochMs': 1700000000000.5, 'startEpochMs': 1699999999800.25, 'outcome': {'status': 'accepted', 'events': [{'kind': 'contact_stop'}]}})))
    second = {**full['view'], **{k: v for k, v in delta['view'].items() if k != 'history'}, 'history': [{'n': 1}, {'n': 2}]}
    return {'generator': 'tests/test_surgical_state_stream.py golden_frames()',
            'frames': [base64.b64encode(f).decode() for f in frames], 'views': json.loads(json.dumps([full['view'], second]))}


def test_golden_frames_for_the_desktop_decoder_are_current():
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / GOLDEN
    assert json.loads(path.read_text()) == golden_frames()


def test_operator_projection_shows_status_and_class_only(realism_package, tmp_path):
    client = prepared(realism_package, tmp_path / 'operator')
    try:
        script = [{'quantum': 0, 'seq': 1, 'intent': ADVANCE}, {'quantum': 5, 'seq': 2, 'intent': APPLY},
                  {'quantum': 12, 'seq': 3, 'intent': None}]
        summary, display = run_stream(client, script, extra={'projection': 'operator'})
        # The reconstruction stays exact (StreamDisplay checks every view); each shown outcome is projected.
        assert display.checked >= 2
        assert all(set(outcome) == {'status', 'refusalClass'} for outcome in display.outcomes if outcome is not None)
        projected = live_loop.operator_summary(summary)
        assert 'outcome' not in projected and projected['projection'] == 'operator'
        assert projected['operatorOutcome'] == summary['operatorOutcome']
        assert all('stop' not in row and row['outcomeClass'] in stream.CLASS_NAMES.values() for row in projected['quanta'])
        assert [row['stateId'] for row in projected['quanta']] == [row['stateId'] for row in summary['quanta']]
    finally:
        client.session.close()


def test_operator_summary_never_carries_engine_refusal_text():
    summary = {'schema': live_loop.SCHEMA, 'loopId': 'l', 'reason': 'Protected structure: corticospinal tract at 1.2 mm',
               'outcome': {'status': 'rejected', 'reasonCode': 'PROTECTED_STRUCTURE', 'reason': 'corticospinal tract'},
               'operatorOutcome': {'status': 'rejected', 'refusalClass': 'contact-stop'},
               'quanta': [{'quantum': 0, 'status': 'rejected', 'stop': 'PROTECTED_STRUCTURE corticospinal',
                           'outcomeClass': 'contact-stop'}]}
    projected = live_loop.operator_summary(summary)
    text = json.dumps(projected)
    assert 'PROTECTED' not in text and 'corticospinal' not in text and 'tract' not in text
    assert projected['reason'] == 'Stopped (contact-stop).'
    assert live_loop.operator_summary({**summary, 'reason': live_loop.HOLD_RELEASED})['reason'] == live_loop.HOLD_RELEASED


def test_bridge_releases_the_privileged_summary_only_on_debrief(tmp_path, monkeypatch):
    import threading
    import time
    from resectionlab.desktop_bridge import BridgeRuntime
    privileged = {'schema': live_loop.SCHEMA, 'loopId': 'op', 'reason': 'Retained tissue collision at the tract',
                  'outcome': {'status': 'rejected', 'reasonCode': 'RETAINED_TISSUE_COLLISION'},
                  'operatorOutcome': {'status': 'rejected', 'refusalClass': 'contact-stop'}, 'quanta': []}
    monkeypatch.setattr(live_loop.LiveLoop, 'run', lambda self, *a, **k: dict(privileged))
    events, done = [], threading.Event()

    def emit(event, **_):
        events.append(event)
        if event.get('event') in ('result', 'error'):
            done.set()
    runtime = BridgeRuntime(tmp_path / 'runtime', emit)

    def call(op, rid, **args):
        done.clear()
        runtime.submit({'id': rid, 'op': op, 'args': args, 'timeoutMs': 60000})
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            found = [e for e in events if e.get('id') == rid and e['event'] in ('result', 'error')]
            if found:
                return found[0]
            done.wait(.05)
        raise AssertionError('no reply to ' + rid)
    try:
        loop_args = dict(caseHash='c', expectedEpisodeId='e', practiceHistory='selected', viewBase='',
                         intent=ADVANCE, seq=1)
        assert call('surgicalLiveLoop', 'bad', projection='debug', **loop_args)['error']['code'] == 'INVALID_ARGUMENT'
        result = call('surgicalLiveLoop', 'op', projection='operator', **loop_args)['result']
        assert 'outcome' not in result and 'RETAINED' not in json.dumps(result) and 'tract' not in json.dumps(result)
        assert result['debrief'] == 'surgicalLiveDebrief' and result['operatorOutcome']['refusalClass'] == 'contact-stop'
        debrief = call('surgicalLiveDebrief', 'd1', loopId='op')['result']['debrief']
        assert debrief['outcome']['reasonCode'] == 'RETAINED_TISSUE_COLLISION'
        # Released once.
        assert call('surgicalLiveDebrief', 'd2', loopId='op')['error']['code'] == 'NOT_FOUND'
        # Without the projection the summary is unchanged and nothing is held.
        assert call('surgicalLiveLoop', 'plain', **loop_args)['result']['outcome']['reasonCode'] == 'RETAINED_TISSUE_COLLISION'
        assert call('surgicalLiveDebrief', 'd3', loopId='plain')['error']['code'] == 'NOT_FOUND'
    finally:
        runtime.close()


@pytest.mark.parametrize('width', [6, 7, 35, 49, 273, 385])
def test_wall_records_encode_full_and_keyed_rows_at_each_declared_width(width):
    keys = np.arange(4, dtype='<i4')
    rows = np.arange(4 * width, dtype='<u4').reshape(4, width)
    full = stream.record(stream.WALL, 1, (keys, rows))
    next_keys = keys[1:]
    next_rows = rows[1:].copy()
    next_rows[0, -1] ^= 0xffffffff
    update = stream.record(stream.WALL, 2, (next_keys, next_rows), (1, (keys, rows)))
    assert update['op'] == stream.KEYED
    from resectionlab.surgical_live_loop import episode_field_payload
    _, sections = stream.decode_field(episode_field_payload(1, 0, [full]))
    full = sections[stream.RECORD][0]
    _, sections = stream.decode_field(episode_field_payload(2, 1, [update]))
    update = sections[stream.RECORD][0]
    both = stream.coalesce(full, update)
    revision, (actual_keys, actual_rows) = stream.apply_record(None, both)
    assert revision == 2 and both['width'] == width
    np.testing.assert_array_equal(actual_keys, next_keys)
    np.testing.assert_array_equal(actual_rows, next_rows)


def test_native_wall_changed_indices_require_the_exact_sent_snapshot():
    rng = np.random.default_rng(907)
    rows = {}
    history = [stream.NativeWallBuffer((np.empty(0, '<i4'), np.empty((0, 35), '<u4')))]
    for revision in range(1, 32):
        keys = np.unique(rng.integers(-80, 80, size=revision % 11, dtype='<i4'))
        update = rng.integers(0, 2**32, (len(keys), 35), dtype='<u4')
        for i, key in enumerate(keys):
            if i % 2 and key in rows:
                update[i] = rows[key]
            rows[key] = update[i]
        current = stream.NativeWallBuffer.patch(history[-1], keys, update)
        expected = stream.NativeWallBuffer((np.array(sorted(rows), '<i4'), np.stack([rows[k] for k in sorted(rows)])))
        for actual, wanted in zip(current, expected):
            np.testing.assert_array_equal(actual, wanted)
        for offset in {1, min(3, revision)}:
            held = (revision - offset, history[-offset])
            actual = stream.record(stream.WALL, revision, current, held)
            reference = stream.record(stream.WALL, revision, expected, held)
            assert stream._record_section(actual) == stream._record_section(reference)
        history.append(current)


def test_the_page_reads_every_field_the_engine_can_send():
    """A field number the page does not know ends the session at its first record (surgical-state-stream.ts, ``SPEC``)."""
    import re
    from pathlib import Path
    source = (Path(__file__).parents[1] / 'desktop/src/surgical-state-stream.ts').read_text()
    numbers = {name: int(value) for name, value in re.findall(r'(FIELD_\w+)=(\d+)', source)}
    page = {numbers[name]: (label, kind, dtype) for name, label, kind, dtype in
            re.findall(r"\[(FIELD_\w+)\]:\{name:(?:'(\w+)'|\w+),kind:'(\w+)',dtype:DTYPE_(\w+)", source)}
    for field, spec in stream.TYPED.items():
        if field == stream.WALL:
            continue
        assert field in page, f'field {field} ({spec[0]}) is unknown to the page'
        assert page[field][0] in (spec[0], '') and page[field][1] == spec[1]


def test_negotiated_pose_writer_reports_overflow_and_recovers_in_order(monkeypatch):
    import os
    import threading

    monkeypatch.setenv('RESSECTIONLAB_EPISODE_LATENCY', '1')
    r, w = os.pipe()
    writer = stream.StreamWriter(w)
    release = threading.Event()
    waiting = threading.Event()

    def block():
        waiting.set()
        assert release.wait(10)
        return b'x'

    def packet(revision):
        return stream.frame(stream.POSE, 'lane', revision, revision, revision, b'', pose_generation=2)

    try:
        writer.put(stream.POSE, block)
        assert waiting.wait(5)
        send, skipped = writer.native_delivery()
        packets = [packet(tick) for tick in range(1, 65)]
        assert all(send(stream.POSE, p) is True for p in packets)
        assert send(stream.POSE, packet(65)) is False
        pair = stream.frame(stream.UNIT, 'lane', 66, 66, 66, packet(66))
        send(stream.UNIT, pair)
        release.set()
        writer.flush()
        assert send(stream.POSE, packet(67)) is True
        send(stream.END, b'end')
        writer.flush()
        assert writer.failure is None
        assert os.read(r, 4096) == b''.join([b'x', *packets, pair, packet(67), b'end'])
        assert skipped == {'pose': 0, 'field': 0}
    finally:
        release.set()
        writer.close()
        os.close(w)
        os.close(r)
