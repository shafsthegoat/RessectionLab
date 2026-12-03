"""Field-level delta replies of live practice steps (surgical_view_delta) on generated cases; no patient data.

The client reconstruction here mirrors desktop/src/surgical-view-delta.ts. Replies pass through JSON, as on
the wire, so the reconstructed view never shares an object with the bridge.
"""
import json
import math
from dataclasses import replace

import numpy as np
import pytest

from resectionlab import surgical_bridge, surgical_view_delta as view_delta
from resectionlab.core import thaw_json
from resectionlab.desktop_bridge import BridgeSession, _Request
from resectionlab.surgical_engine import SurgicalEngine

Q = [1., 0., 0., 0.]


def wire(value):
    return json.loads(json.dumps(value, separators=(',', ':'), allow_nan=False))


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def merge(base, reply):
    """The client's reconstruction of a full reply from its base reply and a delta reply."""
    delta = reply.get('viewDelta')
    if delta is None:
        return reply
    assert base is not None and delta['base'] == base['viewToken'] and delta['schema'] == view_delta.SCHEMA
    view = dict(base['view'])
    for name in delta['removed']:
        del view[name]
    patches = delta.get('patches', {})
    assert set(patches) <= set(delta['changed'])
    for name in delta['changed']:
        if name in patches:
            assert name not in reply['view']
            view[name] = view_delta.apply_patch(base['view'][name], patches[name])
            continue
        ledger = delta['ledgers'].get(name)
        view[name] = base['view'][name][:ledger['from']] + reply['view'][name] if ledger else reply['view'][name]
    merged = {name: value for name, value in reply.items() if name != 'viewDelta'}
    merged['view'] = view
    for name in delta['carried']:
        merged[name] = base[name]
    if 'timeline' in delta:
        merged['timeline'] = base['timeline'][:delta['timeline']['from']] + reply['timeline']
    return merged


def request(session, operation, **args):
    return session.execute(operation, args, _Request('view-delta-test'), lambda *unused: None)


class Client:
    """A desktop client: it holds the last reply and names it as the base of the next step."""

    def __init__(self, session, case_hash, delta=True):
        self.session, self.case_hash, self.delta, self.held, self.replies = session, case_hash, delta, None, []

    def send(self, command, **args):
        if self.delta and command in ('step', 'practice', 'resumeSavedState', 'inspect'):
            args['viewBase'] = (self.held or {}).get('viewToken', '') if command == 'step' else ''
        raw = wire(request(self.session, 'surgicalRehearsal', caseHash=self.case_hash, command=command, **args))
        reply = merge(self.held, raw)
        self.replies.append(raw)
        if command in ('step', 'practice', 'resumeSavedState', 'inspect'):
            self.held = reply
        return reply

    def step(self, action):
        return self.send('step', expectedStateId=self.held['view']['stateId'], expectedEpisodeId=self.held['branchId'],
                         action=action, practiceHistory='selected')


def expected_reply(session, case_hash):
    """The view and indexed timeline the bridge built before deltas, from the cached engine itself."""
    _, engine, record, *_ = session.surgical_sessions[case_hash]
    view = surgical_bridge._with_display_fields(engine, engine.view(include_history=False))
    rows = surgical_bridge._practice_timeline(record['timeline'][record['branchId']], record['position'])
    view['history'] = rows[:len(engine.actions)]
    return wire(view), wire(rows), engine


# --- the generated glioma case with injury, bleeding, mapping, navigation and brain shift -----------------

def pose(p):
    return {'position': [float(v) for v in p], 'quaternion': Q}


def move(slot, p, duration=1.):
    return {'slot': slot, 'operation': 'move', 'duration': duration, 'path': [pose(p)]}


def tool(slot, name, at):
    return [{'slot': slot, 'operation': 'exchange', 'instrument': name, 'duration': 1.},
            {'slot': slot, 'operation': 'place', 'duration': 1., 'path': [pose(at)]}]


def switch(slot, operation):
    return {'slot': slot, 'operation': operation, 'duration': .1}


def inspect(duration=.5, slot='left'):
    return {'slot': slot, 'operation': 'inspect', 'duration': duration}


REFUSED = {'slot': 'left', 'operation': 'apply', 'duration': .1, 'parameters': {'notAParameter': 1.}}
ACTIONS = [
    inspect(1.),
    *tool('left', 'navigation_pointer', (27, 33, 82)), move('left', (27, 33, 60)), inspect(.3), move('left', (27, 33, 82)),
    {'slot': 'left', 'operation': 'withdraw', 'duration': .5},
    REFUSED,
    *tool('left', 'dissector', (28, 32, 82)), move('left', (28, 32, 46), 2.), move('left', (28, 32, 82)),
    {'slot': 'left', 'operation': 'withdraw', 'duration': .5},
    *tool('right', 'cusa', (38, 28, 82)), switch('right', 'activate'),
    *[move('right', (38, 28, 82 - 2 * i), .2) for i in range(1, 13)],
    switch('right', 'deactivate'), inspect(.5), inspect(.5), move('right', (38, 28, 82)),
    {'slot': 'right', 'operation': 'withdraw', 'duration': .5}, inspect(1.),
]


@pytest.fixture(scope='module')
def realism_package(tmp_path_factory):
    from scripts.generated_glioma_walkthrough_case import build_glioma_case
    from resectionlab import surgical_brain_shift as shift
    from resectionlab import surgical_navigation as navigation
    from resectionlab import surgical_vessel_bleeding as vb
    from resectionlab.imaging import save_case
    from resectionlab.surgical_injury import PROPERTY as INJURY, default_profile
    from resectionlab.surgical_scene import from_case
    case, base, _ = build_glioma_case()
    metadata = thaw_json(case.metadata)
    metadata['surgical_properties'] = {
        **metadata['surgical_properties'],
        'brainShiftV1': shift.default_property(base, settlingSeconds=2.0, settlingSteps=2),
        'navigationV1': navigation.default_property(seed=11), INJURY: default_profile(),
        vb.PROPERTY: vb.declare(base.labels, base.regions, base.affine)}
    case = replace(case, metadata=metadata)
    scene = from_case(case, base.regions)
    engine = SurgicalEngine(scene)
    # The opening is already reached: scalp and dura reflected, bone flap parked.
    bodies = engine.state['operativeExposureV1']['bodies']
    bone = scene.properties['operativeExposureV1']['bodies']['bone']
    bodies['scalp'].update(angleRad=math.pi / 2, status='supported')
    bodies['bone'].update(status='parked', translationMm=np.subtract(bone['parkCenterMm'], bone['restCenterMm']).tolist())
    bodies['dura'].update(angleRad=math.pi / 2, status='supported')
    # Two saved actions: the resumed episode's history (its own steps) is shorter than its action count.
    for action in (inspect(.5), inspect(.5)):
        assert engine.step(action)['status'] == 'accepted'
    record = {'mapping': scene.regions, 'branchId': 'opened', 'position': 2, 'parents': {'opened': None},
              'branches': {'opened': engine.snapshot()}}
    path = tmp_path_factory.mktemp('view-delta') / 'opened.ressectionlab'
    save_case(case, path, artifacts={'surgical_toolbox': record})
    return path


def open_client(path, directory, delta=True):
    session = BridgeSession(directory)
    case_hash = request(session, 'loadCase', path=str(path))['caseHash']
    client = Client(session, case_hash, delta)
    client.send('resumeSavedState', steppingRevision=2, worldClockHz=40, practiceHistory='selected')
    return client


def test_a_delta_reconstructs_the_full_view_over_forty_live_steps(realism_package, tmp_path):
    live, full = open_client(realism_package, tmp_path / 'delta'), open_client(realism_package, tmp_path / 'full', False)
    try:
        statuses, kinds, changed_fields, delta_replies, delta_bytes, full_bytes = [], set(), set(), 0, [], []
        for action in ACTIONS:
            before = live.held
            got, reference = live.step(action), full.step(action)
            raw, plain = live.replies[-1], full.replies[-1]
            cells = raw.get('viewDelta', {}).get('removedCells')
            if cells is not None:
                now, then = set(got['view']['removed']), set(before['view']['removed'])
                assert cells == {'added': sorted(now - then), 'dropped': sorted(then - now)} and cells['added']
            assert 'viewDelta' not in plain and 'viewToken' not in plain
            delta_replies += 'viewDelta' in raw
            if 'viewDelta' in raw:
                changed_fields.update(raw['viewDelta']['changed'])
                delta_bytes.append(len(canonical(raw)))
                full_bytes.append(len(canonical(plain)))
            # Field for field the full view the bridge built before deltas, from the engine itself.
            view, rows, engine = expected_reply(live.session, live.case_hash)
            assert canonical(got['view']) == canonical(view)
            assert canonical(got['timeline']) == canonical(rows)
            assert got['practiceMetrics'] == wire(surgical_bridge.practice.metrics(engine, live.session.cases[live.case_hash].case))
            # And the same reply a client without deltas receives (tokens aside).
            strip = lambda reply: canonical({k: v for k, v in reply.items() if k != 'viewToken'}).replace(
                reply['branchId'], 'EPISODE')
            assert strip(got) == strip(reference)
            statuses.append(got['outcome']['status'])
            kinds.update(event.get('kind') for event in got['outcome'].get('events', []))
        assert len(ACTIONS) >= 30 and delta_replies == len(ACTIONS)
        assert 'rejected' in statuses and 'accepted' in statuses
        view = live.held['view']
        assert view['removed'] and view['fluid'] and view['surgicalInjuryV1']['eventCount'] > 0
        assert {'removed', 'fluid', 'surgicalInjuryV1', 'observations', 'history'} <= changed_fields
        assert sum(delta_bytes) < sum(full_bytes) / 3
    finally:
        live.session.close()
        full.session.close()


def test_a_base_the_client_does_not_hold_or_any_other_request_gets_a_full_reply(realism_package, tmp_path):
    client = open_client(realism_package, tmp_path / 'stale')
    session = client.session
    try:
        first = client.step(ACTIONS[0])
        assert 'viewDelta' in client.replies[-1]
        # A token the bridge never issued, or one from before the last reply: a full reply, newly tokened.
        for token in ('vd1:000000000000:1', client.replies[0]['viewToken']):
            held = client.held
            raw = wire(request(session, 'surgicalRehearsal', caseHash=client.case_hash, command='step',
                               expectedStateId=held['view']['stateId'], expectedEpisodeId=held['branchId'],
                               action=inspect(.1), practiceHistory='selected', viewBase=token))
            assert 'viewDelta' not in raw and raw['viewToken'] != token and 'observations' in raw['view']
            client.held = raw
        # Another request in between (here: an inspect, which may read the archive) drops the base.
        client.step(inspect(.1))
        assert 'viewDelta' in client.replies[-1]
        request(session, 'surgicalRehearsal', caseHash=client.case_hash, command='inspect', practiceHistory='selected')
        client.step(inspect(.1))
        assert 'viewDelta' not in client.replies[-1]
        # A saved package is written as before: no delta field reaches the archive.
        client.step(inspect(.1))
        saved = tmp_path / 'saved.ressectionlab'
        request(session, 'saveCase', caseHash=client.case_hash, path=str(saved))
        assert 'surgical_live_view' not in session.__dict__
        from resectionlab.imaging import read_case_artifacts
        toolbox = read_case_artifacts(saved)['surgical_toolbox']
        assert 'viewToken' not in json.dumps(toolbox) and toolbox['branches'][toolbox['branchId']]['stateId'] == \
            client.held['view']['stateId']
        assert first['view']['stateId'] != client.held['view']['stateId']
    finally:
        session.close()


def test_source_surface_read_keeps_only_the_matching_practice_view_base(realism_package, tmp_path, monkeypatch):
    from resectionlab import reference_paths

    client = open_client(realism_package, tmp_path)
    session = client.session
    paths = reference_paths.REFERENCE_PATHS - {'source-read-view-base'}
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', paths)
    try:
        client.step(inspect(.1))
        held = client.held
        assert session.surgical_pending_commit == client.case_hash
        request(session, 'operativeSourceSurfaces', caseHash=client.case_hash)
        assert session.surgical_live_view.token == held['viewToken']
        assert 'surgical_pending_commit' not in session.__dict__ and 'surgical_step_identity' not in session.__dict__
        next_reply = client.step(inspect(.1))
        assert client.replies[-1]['viewDelta']['base'] == held['viewToken']
        assert next_reply['view'] == expected_reply(session, client.case_hash)[0]

        surgical_bridge.flush_before(session, 'operativeSourceSurfaces', {'caseHash': 'another-case'})
        assert 'surgical_live_view' not in session.__dict__
        client.step(inspect(.1))
        assert 'viewDelta' not in client.replies[-1]
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', paths | {'source-read-view-base'})
        request(session, 'operativeSourceSurfaces', caseHash=client.case_hash)
        assert 'surgical_live_view' not in session.__dict__
    finally:
        session.close()


def test_a_reconnect_or_another_process_never_matches_a_token(realism_package, tmp_path):
    client = open_client(realism_package, tmp_path / 'first')
    client.step(ACTIONS[0])
    token = client.held['viewToken']
    client.session.close()
    again = open_client(realism_package, tmp_path / 'second')
    try:
        held = again.held
        raw = wire(request(again.session, 'surgicalRehearsal', caseHash=again.case_hash, command='step',
                           expectedStateId=held['view']['stateId'], expectedEpisodeId=held['branchId'],
                           action=ACTIONS[0], practiceHistory='selected', viewBase=token))
        assert 'viewDelta' not in raw and raw['viewToken'].split(':')[1] != token.split(':')[1]
        with pytest.raises(ValueError, match='live view base'):
            request(again.session, 'surgicalRehearsal', caseHash=again.case_hash, command='step',
                    expectedStateId=raw['view']['stateId'], expectedEpisodeId=raw['branchId'], action=inspect(.1),
                    practiceHistory='selected', viewBase=['not', 'a', 'token'])
    finally:
        again.session.close()


def test_omitted_view_fields_leave_every_other_field_identical(realism_package, tmp_path):
    """SurgicalEngine.view(_omit_fields=...) is the full view less exactly the named fields."""
    client = open_client(realism_package, tmp_path / 'omit')
    try:
        for action in ACTIONS[:12]:
            client.step(action)
        engine = client.session.surgical_sessions[client.case_hash][1]
        full = wire(engine.view(include_history=False))
        omitted = SurgicalEngine._view_omit_fields
        part = wire(engine.view(include_history=False, _omit_fields=omitted, _metrics=engine.metrics()))
        assert set(full) - set(part) == omitted & set(full)
        assert {name: full[name] for name in part} == part
    finally:
        client.session.close()


def test_registered_pial_ranges_keep_the_complete_source_binding_and_exact_allowed_bytes(monkeypatch):
    from resectionlab.surgical_view_delta import _pial_position_ranges

    packet = {'schema': 'resectionlab.source-pial-boundary.v1', 'positionsSha256': 'p',
              'trianglesSha256': 't', 'ownersSha256': 'o', 'positionsByVertexLE': 'A' * 8196}
    value = packet['positionsByVertexLE']
    edited = value[:1022] + 'ZZZZ' + value[1026:-4] + 'AAA='
    patch = _pial_position_ranges(packet, {**packet, 'positionsByVertexLE': edited})
    assert patch['length'] == len(value)
    assert [offset for offset, _ in patch['edits']] == [512, 8192]
    restored = list(value)
    for offset, chars in patch['edits']:
        restored[offset:offset + len(chars)] = chars
    assert ''.join(restored) == edited
    for replacement in ({'ownersSha256': 'changed', 'positionsByVertexLE': edited},
                        {'positionsByVertexLE': edited[:-4]}, {'positionsByVertexLE': 'Z' * len(value)}):
        assert _pial_position_ranges(packet, {**packet, **replacement}) is None
    without_binding = {key: item for key, item in packet.items() if key != 'ownersSha256'}
    assert _pial_position_ranges(without_binding, {**without_binding, 'positionsByVertexLE': edited}) is None

    class BoundView:
        state = {'observations': []}

        def view(self, **kwargs):
            return {'stateId': kwargs['_state_id'], 'observations': [],
                    'sourcePialBoundaryV1': {**packet, 'positionsByVertexLE': edited}}

    engine = BoundView()
    field = 'sourcePialBoundaryV1'
    base = view_delta.Base('token', 'case', 'episode', object(), object(), {field: packet}, [], [], 0, {})
    for negotiated, reference in [(True, False), (False, False), (True, True)]:
        monkeypatch.setattr(view_delta.reference_paths, 'use_reference', lambda name: reference)
        held, _, sent, description = view_delta.build_view(
            base, engine, state_id='next', display=lambda *args: None, pial_position_ranges=negotiated)
        assert held[field]['positionsByVertexLE'] == edited
        assert field in description['changed']
        if negotiated and not reference:
            assert description['pialPositionRanges'] == patch and field not in sent
        else:
            assert 'pialPositionRanges' not in description and sent[field] == held[field]
