"""Built view fields the live view delta carries or patches, checked against their audited reads, and the
removal field as a practice start option with its changed rows per live step; generated cases only."""
import json

import numpy as np
import pytest

from resectionlab import reference_paths, surgical_bridge
from resectionlab import surgical_view_audit as audit, surgical_view_delta as view_delta
from resectionlab.desktop_bridge import BridgeSession
from resectionlab.surgical_engine import SurgicalEngine

from test_surgical_view_delta import ACTIONS, canonical, expected_reply, inspect, open_client, realism_package, request  # noqa: F401
from test_surgical_live_step_cost import POSITION, stepped


# --- built view fields: audited reads, carried only when their inputs did not change ----------------------

def builders(view):
    from resectionlab import surgical_field_pools as pools
    return {
        'operativeExposureV1': lambda engine: engine._operative_exposure_view(),
        'displayFieldPoolsV1': lambda engine: pools._pools(engine),
        'sourceVacancyV1': lambda engine: surgical_bridge.source_vacancy_display(engine, view),
        'physics': lambda engine: engine._physics_view(),
    }


def test_each_built_field_reads_no_key_it_is_carried_across(realism_package, tmp_path):
    client, engine = stepped(realism_package, tmp_path, 'audit', [POSITION, *ACTIONS])
    try:
        view = client.held['view']
        assert view['removed'] and engine.state['fluid'] and engine._operative
        built = builders(view)
        for name, build in built.items():
            expected = canonical(build(engine))
            if name in view_delta.INDEPENDENT:
                # Every key declared unread is poisoned at once (with the ledgers): the same value.
                unread = view_delta.independent_of(name, engine) & set(engine.state)
                assert unread, name
                kept = (set(engine.state) - unread) | set(audit.ENGINE_LEDGERS)
            else:
                reads = (view_delta.DEPENDS.get(name) or view_delta.DISPLAY_DEPENDS.get(name)
                         or ('slots', 'sources', 'toolMechanicsRevision', 'vascularGraphV1', 'vesselBleedingV1'))
                kept = set(reads)
            assert canonical(build(audit.poisoned(engine, kept))) == expected, name
            # The audit itself finds no read outside the declaration.
            found, value = audit.discover(build, engine)
            assert canonical(value) == expected
            assert found - set(audit.ENGINE_LEDGERS) <= kept, (name, found - kept)
    finally:
        client.session.close()


def test_a_changed_input_rebuilds_the_field_and_an_unread_change_carries_it(realism_package, tmp_path, monkeypatch):
    from resectionlab import surgical_field_pools as pools
    client, engine = stepped(realism_package, tmp_path, 'carry', [POSITION, *ACTIONS])
    try:
        base = client.session.surgical_live_view
        assert base.engine is engine and engine.state['removed']
        assert {'operativeExposureV1', 'displayFieldPoolsV1', 'sourceVacancyV1'} <= set(base.view)
        calls = []
        for owner, name, label in ((SurgicalEngine, '_operative_exposure_view', 'operativeExposureV1'),
                                   (pools, '_pools', 'displayFieldPoolsV1'),
                                   (surgical_bridge, 'source_vacancy_display', 'sourceVacancyV1')):
            stock = getattr(owner, name)
            monkeypatch.setattr(owner, name, (lambda stock, label: lambda *a, **k: calls.append(label) or stock(*a, **k))(stock, label))

        serial = iter(range(1000))

        def built(mutate):
            calls.clear()
            state_id = f'test-{next(serial)}'  # Per-state display memos are keyed on the state id.
            fork = engine.fork()
            mutate(fork.state)
            held, _, _, delta = view_delta.build_view(base, fork, state_id=state_id, display=surgical_bridge._with_display_fields)
            touched = set(calls)
            # Whatever was carried or rebuilt, the view is the one built from scratch.
            fresh = surgical_bridge._with_display_fields(fork, fork.view(_state_id=state_id, include_history=False))
            assert canonical({k: v for k, v in held.items()}) == canonical(
                {k: v for k, v in fresh.items() if k not in ('history', 'observations')})
            return touched

        # Keys none of the three builders reads: nothing is built.
        assert built(lambda state: state.update(travelMm=state['travelMm'] + 1., elapsedSeconds=state['elapsedSeconds'] + .1)) == set()
        # Each declared input rebuilds its field.
        assert 'displayFieldPoolsV1' in built(lambda state: state['fluid'].update({str(engine.state['removed'][0]): .25}))
        assert 'displayFieldPoolsV1' in built(lambda state: state['patientPosition'].update(bodyTiltDeg=20.))
        for key in view_delta.DISPLAY_DEPENDS['sourceVacancyV1']:
            if key in engine.state:
                touched = built(lambda state: state.__setitem__(key, json.loads(json.dumps(state[key]))
                                                                if key != 'removed' else state[key][:-1]))
                assert 'sourceVacancyV1' in touched or key != 'removed', key
        # A key outside the exposure field's unread set rebuilds it.
        assert 'operativeExposureV1' in built(lambda state: state['slots']['left'].update(active=not state['slots']['left']['active']))
        assert 'operativeExposureV1' in built(lambda state: state['removed'].pop())
        assert not {'slots', 'removed', 'operativeExposureV1', 'holds', 'deformation'} & view_delta.independent_of(
            'operativeExposureV1', engine)
    finally:
        client.session.close()


def test_lumen_delta_reuses_only_when_changed_removals_spare_its_support(monkeypatch):
    from test_surgical_vessel_lumen import fixture
    from resectionlab import surgical_vessel_lumen as lumen

    original, _, cell = fixture(local_support=True)
    other = cell(4, 5)
    wall = cell(4)
    calls = []
    read_lumen = lumen.view

    def counted(engine):
        calls.append(True)
        return read_lumen(engine)

    monkeypatch.setattr(lumen, 'view', counted)

    def compare(before, after, *, carry):
        old = before.view(include_history=False)
        base = view_delta.Base('base', None, None, before, None, old, None, [], 0, {})
        calls.clear()
        full, _, _, _ = view_delta.build_view(base, after, state_id=after.state_id,
                                              display=lambda *args: None)
        assert bool(calls) is not carry
        assert (full[lumen.PROPERTY] is old[lumen.PROPERTY]) is carry
        assert canonical(full[lumen.PROPERTY]) == canonical(read_lumen(after))

    cortical_cut = original.fork()
    cortical_cut.state['removed'] = [other]
    compare(original, cortical_cut, carry=True)
    wall_cut = cortical_cut.fork()
    wall_cut.state['removed'] = sorted([wall, other])
    compare(cortical_cut, wall_cut, carry=False)
    compare(wall_cut, cortical_cut, carry=False)
    compare(cortical_cut, original, carry=True)


def test_hydrostatic_bodies_survive_a_delta_without_a_fluid_inventory_change(realism_package, tmp_path):
    from resectionlab import surgical_fluid_hydrostatic as hydrostatic

    client, engine = stepped(realism_package, tmp_path, 'hydrostatic-carry', [POSITION])
    try:
        engine = engine.fork()
        result = engine.step({'slot': 'left', 'operation': 'configure', 'fluidLawRevision': 2})
        assert result['status'] == 'accepted', result
        display = surgical_bridge._with_display_fields
        view = display(engine, engine.view(include_history=False))
        assert {'displayFieldPoolsV1', 'fluidBodiesV2'} <= set(view)
        base = view_delta.Base('token', 'case', 'episode', engine, None, view,
                               engine.state['observations'], (), 0, {})
        for spilled in (0, int(hydrostatic.SCALE)):
            fork = engine.fork()
            fork.state['travelMm'] += 1.
            fork.state[hydrostatic.FIELD]['ledger']['spilledQ'] += spilled
            assert fork.state['fluid'] == engine.state['fluid']
            held, _, _, delta = view_delta.build_view(base, fork, state_id=fork.state_id, display=display)
            fresh = display(fork, fork.view(include_history=False))
            assert canonical(held['fluidBodiesV2']) == canonical(fresh['fluidBodiesV2'])
            assert 'fluidBodiesV2' not in delta['removed']
            assert ('fluidBodiesV2' in delta['changed']) == bool(spilled)
    finally:
        client.session.close()


def test_display_pools_match_the_reference_connectivity_and_order(monkeypatch):
    from types import SimpleNamespace

    from resectionlab import surgical_field_pools as pools
    from resectionlab.surgical_scene import SurgicalScene

    shape = (5, 6, 7)
    affine = np.diag([.7, 1.1, 1.3, 1.])
    scene = SurgicalScene(np.zeros(shape, dtype=np.uint16), affine, [], {}, {})
    position = {'preset': 'supine'}
    # The end of a row and start of the next row are numerically adjacent
    # but must remain separate pools. The first pool also has a top-height tie.
    fluid = {str(np.ravel_multi_index(point, shape)): volume for point, volume in (
        ((0, 0, 5), .1), ((0, 0, 6), .2), ((0, 1, 0), .1 + .2), ((4, 5, 6), .1 + .2),
        ((1, 3, 2), .03), ((1, 4, 2), .1), ((2, 4, 2), .2), ((2, 4, 3), .7))}
    rng = np.random.default_rng(603)
    mask = rng.random(np.prod(shape)) < .45
    random_fluid = {str(cell): float(amount) for cell, amount in zip(np.flatnonzero(mask), rng.random(mask.sum()))}
    for inventory in (fluid, random_fluid):
        engine = SimpleNamespace(scene=scene, state={'patientPosition': position, 'fluid': inventory})
        monkeypatch.setattr(reference_paths, 'use_reference', lambda name: False)
        candidate = pools._pools(engine)
        monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == 'field-pool-connectivity')
        assert json.dumps(candidate) == json.dumps(pools._pools(engine))
        assert len(candidate['pools']) > 1


def test_patches_and_removed_rows_rebuild_the_full_view_exactly():
    before = {'segments': [{'id': 'a', 'flow': 1.0, 'ports': [1, 2]}, {'id': 'b', 'flow': 2.0}], 'source': {'k': 1},
              'removalFieldV1': {'cells': {'5': [1, 2], '9': [3]}, 'emptied': []}}
    after = {'segments': [{'id': 'a', 'flow': 1.0, 'ports': [1, 2, 3]}, {'id': 'b', 'flow': 2.5}], 'source': {'k': 1},
             'removalFieldV1': {'cells': {'5': [1], '11': [7]}, 'emptied': [9]}, 'new': True}
    ops = []
    view_delta._diff(before, after, [], ops)
    rebuilt = view_delta.apply_patch(before, json.loads(json.dumps(ops)))
    assert canonical(rebuilt) == canonical(after)
    assert before['segments'][1]['flow'] == 2.0 and rebuilt['source'] is before['source']
    assert view_delta._removal_field_rows({'removalFieldV1': before['removalFieldV1']},
                                          {'removalFieldV1': after['removalFieldV1']}) == [5, 9, 11]
    assert view_delta._removal_field_rows({}, {'removalFieldV1': after['removalFieldV1']}) is None
    big = {'segments': [{'id': i, 'flow': float(i)} for i in range(200)]}
    small_change = {'segments': [{'id': i, 'flow': float(i) + (i == 7)} for i in range(200)]}
    assert view_delta._patch_for('vesselLumenV1', big, small_change) == [[['segments', 7, 'flow'], 8.0]]
    assert view_delta._patch_for('removed', big, small_change) is None
    assert view_delta._patch_for('vesselLumenV1', {'a': 1}, {'b': 2}) is None  # Not smaller than the value.


def test_live_replies_use_carried_and_patched_fields_and_rebuild_the_full_view(realism_package, tmp_path):
    live = open_client(realism_package, tmp_path / 'live')
    try:
        patched, carried_exposure = set(), 0
        for action in ACTIONS:
            before = live.held
            got = live.step(action)
            raw = live.replies[-1]
            delta = raw.get('viewDelta', {})
            patched.update(delta.get('patches', {}))
            carried_exposure += ('operativeExposureV1' in before['view'] and 'operativeExposureV1' not in delta.get('changed', ()))
            view, rows, _ = expected_reply(live.session, live.case_hash)
            assert canonical(got['view']) == canonical(view)
            assert canonical(got['timeline']) == canonical(rows)
        assert patched and carried_exposure
    finally:
        live.session.close()


# --- the removal field as a practice start option, and its changed rows per live step ---------------------

@pytest.fixture(scope='module')
def field_package(tmp_path_factory):
    """The opened generated glioma case with the selective CUSA (V4), so a practice episode may declare the field."""
    import math
    from dataclasses import replace
    from scripts.generated_glioma_walkthrough_case import build_glioma_case
    from resectionlab import surgical_cusa_v4 as v4
    from resectionlab.core import thaw_json
    from resectionlab.imaging import save_case
    from resectionlab.surgical_scene import from_case
    case, base, _ = build_glioma_case()
    metadata = thaw_json(case.metadata)
    metadata['surgical_properties'] = {**metadata['surgical_properties'], v4.PROPERTY: {'schema': v4.SCHEMA}}
    case = replace(case, metadata=metadata)
    scene = from_case(case, base.regions)
    engine = SurgicalEngine(scene)
    bodies = engine.state['operativeExposureV1']['bodies']
    bone = scene.properties['operativeExposureV1']['bodies']['bone']
    bodies['scalp'].update(angleRad=math.pi / 2, status='supported')
    bodies['bone'].update(status='parked', translationMm=np.subtract(bone['parkCenterMm'], bone['restCenterMm']).tolist())
    bodies['dura'].update(angleRad=math.pi / 2, status='supported')
    assert engine.step(inspect(.5))['status'] == 'accepted'
    record = {'mapping': scene.regions, 'branchId': 'opened', 'position': 1, 'parents': {'opened': None},
              'branches': {'opened': engine.snapshot()}}
    path = tmp_path_factory.mktemp('removal-field') / 'opened.ressectionlab'
    save_case(case, path, artifacts={'surgical_toolbox': record})
    return path


@pytest.mark.parametrize('native', [True, False], ids=['native', 'numpy'])
def test_owned_field_saved_resume_and_verified_practice_replies_are_wire_json(field_package, tmp_path, monkeypatch,
                                                                    native):
    from contextlib import closing
    from resectionlab import surgical_material_native as material, surgical_removal_field as removal
    from resectionlab.imaging import load_case, read_case_artifacts, save_case
    from resectionlab.surgical_scene import from_case

    extension = material._qualified_module()
    if native and extension is None:
        pytest.skip('material extension not built')
    if not native:
        monkeypatch.setattr(material, '_qualified_module', lambda: None)
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
    case = load_case(field_package)
    mapping = read_case_artifacts(field_package)['surgical_toolbox']['mapping']
    scene = from_case(case, mapping)
    engine = SurgicalEngine(scene)
    result = engine.step({'slot': 'left', 'operation': 'configure', 'duration': .1, 'clockRevision': 1,
                          'steppingRevision': 3, 'worldClockHz': 40,
                          'removalField': removal.default_declaration()})
    assert result['status'] == 'accepted', result.get('reason')
    expected = removal.state(engine).json_view()
    record = {'mapping': mapping, 'branchId': 'source', 'position': 1, 'parents': {'source': None},
              'branches': {'source': engine.snapshot()}}
    source = tmp_path / 'owned.ressectionlab'
    save_case(case, source, artifacts={'surgical_toolbox': record})

    for command in ('resumeSavedState', 'practice'):
        with closing(BridgeSession(tmp_path / command)) as session:
            identity = request(session, 'loadCase', path=str(source))['caseHash']
            args = {}
            if command == 'practice':
                shown = request(session, 'surgicalRehearsal', caseHash=identity, command='inspect')
                args = {'position': shown['position'], 'branchId': shown['branchId'],
                        'expectedStateId': shown['view']['stateId'],
                        'checkpointSeal': shown['practiceAdmission']['checkpointSeal']}
            reply = request(session, 'surgicalRehearsal', caseHash=identity, command=command,
                            practiceHistory='selected', **args)
            wire_reply = json.loads(json.dumps(reply, separators=(',', ':'), allow_nan=False))
            assert wire_reply['view']['cusaV4'][removal.PROPERTY] == expected
            assert wire_reply['view']['stateId'] == engine.state_id
            owned = removal.state(session.surgical_sessions[identity][1])
            assert type(owned) is material.MaterialField
            assert type(owned.store) is (extension.FieldStore if native else material._NumpyFieldStore)


def test_a_practice_episode_declares_the_removal_field_and_steps_send_its_changed_rows(field_package, tmp_path):
    session = BridgeSession(tmp_path / 'field')
    case_hash = request(session, 'loadCase', path=str(field_package))['caseHash']
    try:
        with pytest.raises(ValueError, match='REMOVAL_FIELD_REQUIRES_STEPPING_REVISION_2'):
            request(session, 'surgicalRehearsal', caseHash=case_hash, command='resumeSavedState',
                    practiceHistory='selected', removalField=True)
        from test_surgical_view_delta import Client, merge, wire
        client = Client(session, case_hash)
        start = client.send('resumeSavedState', steppingRevision=2, worldClockHz=40, removalField=True,
                            practiceHistory='selected')
        rows = start['timeline']
        assert [row['action'].get('steppingRevision') for row in rows[-2:]] == [2, None]
        assert rows[-1]['action']['operation'] == 'configure' and rows[-1]['action']['removalField']['schema'] == \
            'resectionlab.removal-field.v1'
        assert start['view']['removalModelV1']['model'] == 'removalFieldV1' and 'sub-samples' in \
            start['view']['removalModelV1']['label']
        assert start['view']['cusaV4']['removalFieldV1']['cells'] == {}
        settings = {'amplitude': 1., 'aspiration': .5, 'irrigation': 2., 'duty': 1.}
        hold = {'slot': 'right', 'operation': 'apply', 'duration': .1, 'parameters': settings,
                'path': [{'position': [64., 58., 72.5], 'quaternion': [1., 0., 0., 0.]}]}
        for action in [*tool_cusa(), *[move('right', (64, 58, 80 - 2 * i), .2) for i in range(1, 4)], *[hold] * 8]:
            before = client.held
            got = client.step(action)
            raw = client.replies[-1]
            old = (before['view'].get('cusaV4') or {}).get('removalFieldV1', {}).get('cells', {})
            new = (got['view'].get('cusaV4') or {}).get('removalFieldV1', {}).get('cells', {})
            expected_rows = sorted(int(c) for c in set(old) | set(new) if old.get(c) != new.get(c))
            delta = raw.get('viewDelta')
            assert delta is not None
            if 'cusaV4' in delta['changed']:
                assert delta.get('removalFieldV1Changed') == expected_rows
            else:
                assert not expected_rows
            view, timeline, _ = expected_reply(session, case_hash)
            assert canonical(got['view']) == canonical(view) and canonical(got['timeline']) == canonical(timeline)
    finally:
        session.close()


def test_removal_field_rows_changed_by_live_cusa_steps_are_named_and_patched_exactly():
    from test_surgical_removal_field import block, declaration, episode_actions
    from test_surgical_view_delta import wire
    engine = block(field=declaration())
    for action in episode_actions()[:2]:
        engine.step(action)
    full = lambda e: wire(surgical_bridge._with_display_fields(e, e.view(include_history=False)))  # noqa: E731
    named = 0
    for action in episode_actions()[2:] + [{'slot': 'left', 'operation': 'apply', 'duration': .5,
                                            'pose': {'position': [12., 12., float(z)], 'quaternion': [0., 0., 0., 1.]}}
                                           for z in (12., 13., 13.5)]:
        before = full(engine)
        base = view_delta.Base('t', 'case', 'episode', engine, None,
                               {k: v for k, v in before.items() if k not in ('history', 'observations')},
                               list(engine.state['observations']), [], 0, {})
        nxt = engine.fork()
        assert nxt.step(action)['status'] != 'rejected'
        held, _, sent, delta = view_delta.build_view(base, nxt, state_id=nxt.state_id,
                                                     display=surgical_bridge._with_display_fields)
        after = full(nxt)
        old, new = before['cusaV4']['removalFieldV1']['cells'], after['cusaV4']['removalFieldV1']['cells']
        rows = sorted(int(c) for c in set(old) | set(new) if old.get(c) != new.get(c))
        assert delta.get('removalFieldV1Changed', []) == rows
        named += bool(rows)
        rebuilt = {**base.view, **wire(sent)}
        for name, ops in wire(delta.get('patches', {})).items():
            rebuilt[name] = view_delta.apply_patch(base.view[name], ops)
        for name in delta['removed']:
            rebuilt.pop(name)
        assert canonical({k: v for k, v in rebuilt.items() if k != 'observations'}) == canonical(
            {k: v for k, v in after.items() if k not in ('history', 'observations')})
        engine = nxt
    assert named >= 2


def tool_cusa():
    return [{'slot': 'right', 'operation': 'exchange', 'instrument': 'cusa', 'duration': 1.},
            {'slot': 'right', 'operation': 'place', 'duration': 1., 'path': [{'position': [64., 58., 80.], 'quaternion': [1., 0., 0., 0.]}]},
            {'slot': 'right', 'operation': 'activate', 'duration': .1}]


def move(slot, p, duration):
    return {'slot': slot, 'operation': 'move', 'duration': duration,
            'path': [{'position': [float(v) for v in p], 'quaternion': [1., 0., 0., 0.]}]}
