"""Sandbox declaration set of scripts/integrated_rehearsal.py on generated scenes: one configuration file, the
declaration-state rule, the patch-centre rule and embedded vessels reported not applicable (no patient data)."""
from __future__ import annotations

import copy
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts')]

import integrated_rehearsal as ir  # noqa: E402


def test_prepared_start_searches_the_dural_footprint_with_the_same_clearance_guard(monkeypatch):
    from rehearse_host_glioma import guarded_prepared_site
    from resectionlab import surgical_operative_exposure, surgical_patch_centre

    centre = [0., 0., 0.]
    outer = [6., 0., 0.]
    scene = SimpleNamespace(
        properties={'operativeExposureV1': {'bodies': {'dura': {'cells': [1, 2]}}}},
        points=lambda cells: np.asarray([outer, centre]),
    )
    engine = SimpleNamespace(scene=scene)
    landmarks = {'corticalContactRasMm': centre}
    queries = []

    def blocker(current_engine, site, *, check_vessels, full_profile):
        assert current_engine is engine and check_vessels and full_profile
        queries.append(site.tolist())
        return 'REFLECTED_OR_PARKED:Dura (assumed)' if site[0] == 0. else None

    monkeypatch.setattr(surgical_patch_centre, 'exposed_cortex', lambda scene, point: point.tolist())
    monkeypatch.setattr(surgical_patch_centre, 'registered_sites', lambda scene, marks: iter([
        (np.asarray(marks['corticalContactRasMm']), None)
    ]))
    monkeypatch.setattr(surgical_operative_exposure, 'prepared_corridor_blocker', blocker)
    selected, posed_landmarks, refused, reason = guarded_prepared_site(engine, landmarks, lambda: None)
    assert selected == outer and posed_landmarks['corticalContactRasMm'] == outer
    assert landmarks['corticalContactRasMm'] == centre
    assert queries == [centre, outer]
    assert refused == [{'siteRasMm': centre, 'reason': 'REFLECTED_OR_PARKED:Dura (assumed)'}]
    assert reason is None


def test_prepared_working_site_prefers_a_clear_cone_and_near_normal_surface(monkeypatch):
    import rehearse_host_glioma as rehearsal
    from resectionlab import surgical_operative_exposure as exposure, surgical_patch_centre

    landmarks = {'outwardRasUnit': [0., 0., 1.]}
    narrow, oblique, usable = (np.array([x, 0., 0.]) for x in range(3))
    monkeypatch.setattr(rehearsal, 'prepared_site_anchors', lambda *_: [landmarks])
    monkeypatch.setattr(surgical_patch_centre, 'registered_sites', lambda *_: iter([
        (narrow, np.array([0., 0., 1.])),
        (oblique, np.array([.8, 0., .6])),
        (usable, np.array([0., 0., 1.])),
    ]))
    monkeypatch.setattr(exposure, 'prepared_corridor_blocker', lambda *_, **_options: None)
    monkeypatch.setattr(exposure, 'prepared_working_cone',
                        lambda _engine, site, **_options: 0. if site[0] == 0. else 6.)
    site, registered, refused, reason = rehearsal.guarded_prepared_site(
        SimpleNamespace(scene=None), landmarks, lambda: None, working_field=True,
    )
    assert site == usable.tolist() and registered['corticalContactRasMm'] == site
    assert not refused
    assert reason is None


@pytest.fixture(scope='module')
def host():
    from resectionlab import surgical_host_rehearsal as rehearsal
    from resectionlab.surgical_engine import SurgicalEngine
    from tests.test_surgical_host_rehearsal import sphere_host
    _, scene, landmarks = rehearsal.build_host_rehearsal(sphere_host())
    return SimpleNamespace(scene=scene, landmarks=landmarks, engine=SurgicalEngine(scene))


def _opened(engine):
    """The engine's own exposure record with the flaps reflected and the bone parked (the predicate's input)."""
    from resectionlab.surgical_operative_exposure import PROPERTY
    engine = engine.clone()
    bodies = engine.state[PROPERTY]['bodies']
    bodies['scalp']['angleRad'] = bodies['dura']['angleRad'] = math.pi / 2
    bodies['bone']['status'] = 'parked'
    return engine


def test_configuration_is_the_one_file_and_the_opening_part_follows_the_position():
    configuration = ir.sandbox_configuration()
    assert configuration['removalField']['materialBoundary'] == 'pia-clipped-v1'
    assert configuration['tissueMechanics']['shiftMembershipRevision'] == 1
    # December 13: tissue outside the moving box keeps its history; a blunt switched-off tip stops at contact.
    assert configuration['tissueMechanics']['persistenceRevision'] == 1
    assert configuration['tissueMechanics']['tubeContactRevision'] == 2
    assert configuration['order'][-1] == 'fluidLaw4'
    opening = ir.opening_declarations(configuration)
    assert [sorted(set(a) - {'slot', 'operation'}) for a in opening] == [
        ['steppingRevision', 'worldClockHz'], ['removalField'], ['fluidLawRevision']]
    assert opening[1]['removalField'] == configuration['removalField'] and opening[2]['fluidLawRevision'] == 4
    from resectionlab import surgical_removal_field as removal_field
    assert removal_field.validate(opening[1]['removalField'])['revision'] == 2
    # The November 30 set is unchanged.
    import rehearse_host_glioma as driver
    assert driver.integrated_declarations()[2] == {'slot': 'left', 'operation': 'configure', 'fluidLawRevision': 2}
    assert driver.sandbox_declarations() == (opening, [])
    with pytest.raises(ValueError, match='SCHEMA'):
        bad = ROOT / 'testcases' / 'outputs' / '.integrated-configuration-test.json'
        bad.parent.mkdir(parents=True, exist_ok=True)
        bad.write_text(json.dumps({'schema': 'other'}))
        try:
            ir.sandbox_configuration(bad)
        finally:
            bad.unlink()


def test_declaration_state_rule(host):
    engine = host.engine
    assert 'dura not open' in ir.setup_blockers(engine)
    opened = _opened(engine)
    assert ir.setup_blockers(opened) == []
    inserted = opened.clone()
    inserted.state['slots']['right']['inserted'] = True
    assert ir.setup_blockers(inserted) == ['a tool is inserted or holding']
    moving = opened.clone()
    moving.state['deformationModel']['velocities'] = {'7': [0., 0., .1]}
    assert ir.setup_blockers(moving) == ['lattice moving']
    # A legacy lattice at rest (zero velocities, displacement no revision-3 patch owns) is a declaration state when
    # revision 4 can carry it outside its domain (staticLatticeRevision 1), and only then is the option sent.
    resting = opened.clone()
    resting.state['deformation'] = {'7': [0., 0., .1]}
    resting.state['deformationModel']['velocities'] = {'7': [0., 0., 0.]}
    assert ir.setup_blockers(resting, host.landmarks) == []
    centre = ir.patch_centre(resting, host.landmarks)[0]
    assert ir.tissue_declaration(resting, centre)['staticLatticeRevision'] == 1
    assert 'staticLatticeRevision' not in ir.tissue_declaration(opened, centre)
    index = np.rint(np.linalg.solve(host.scene.affine, np.r_[centre, 1.])[:3]).astype(int)
    inside = opened.clone()
    inside.state['deformation'] = {str(int(np.ravel_multi_index(index, host.scene.shape))): [0., 0., -.1]}
    assert ir.setup_blockers(inside, host.landmarks) == [
        'lattice displaced (TISSUE_MECHANICS_STATIC_LATTICE_INSIDE_PATCH)']


def test_withdrawal_is_the_slots_last_recorded_exit():
    branch = {'actions': [{'slot': 'right', 'operation': 'withdraw', 'path': [1]},
                          {'slot': 'left', 'operation': 'withdraw', 'path': [2]},
                          {'slot': 'right', 'operation': 'withdraw', 'path': [3]},
                          {'slot': 'right', 'operation': 'move'}]}
    assert ir.withdrawal(branch, 'right') == (2, {'slot': 'right', 'operation': 'withdraw', 'path': [3]})
    assert ir.withdrawal(branch, 'left')[0] == 1
    assert ir.withdrawal({'actions': []}, 'left') == (None, {'slot': 'left', 'operation': 'withdraw', 'duration': .5})


def test_patch_centre_is_the_landmark_else_the_dural_opening_never_a_tool(host):
    engine = _opened(host.engine)
    engine.state['slots']['right']['position'] = [0., 0., 99.]
    centre, source = ir.patch_centre(engine, host.landmarks)
    assert centre == [float(v) for v in host.landmarks['corticalContactRasMm']] and source == 'cortical-contact landmark'
    centre, source = ir.patch_centre(engine, {})
    assert source.startswith('centre of the exposed')
    # On the line from the dura flap's centroid inward along the case axis, at the first brain-owned cell.
    cells = host.scene.properties['operativeExposureV1']['bodies']['dura']['cells']
    flap = host.scene.points(np.asarray(cells)).mean(axis=0)
    outward = np.asarray(host.scene.properties['hostRehearsalV1']['entry']['outwardRasUnit'])
    offset = flap - np.asarray(centre)
    assert np.allclose(offset, np.dot(offset, outward) * outward, atol=1e-9) and np.dot(offset, outward) >= 0
    index = np.rint(np.linalg.solve(host.scene.affine, np.r_[centre, 1.])[:3]).astype(int)
    name = next(r['name'] for r in host.scene.regions if r['id'] == host.scene.labels[tuple(index)])
    assert 'cortex' in name.lower() or 'tumour' in name.lower() or 'white' in name.lower(), name
    bare = SimpleNamespace(scene=SimpleNamespace(properties={}))
    assert ir.patch_centre(bare, None) == (None, None)


def test_embedded_vessels_not_applicable_reports_the_distance_and_membranes_follow(host, monkeypatch):
    from resectionlab import surgical_vessel_lumen as lumen
    engine = _opened(host.engine)
    centre = [float(v) for v in host.landmarks['corticalContactRasMm']]
    actions, notes = ir.patch_declarations(engine, centre)
    assert [next(k for k in a if k not in ('slot', 'operation')) for a in actions] == [
        'tissueMechanics', 'cusaPassiveContactRevision', 'membranes']
    assert notes == [{'item': 'embeddedVessels', 'status': 'not-applicable', 'reason': 'the case declares no uncut vessel lumen',
                      'nearestLumenMm': None, 'reachMm': 12}]
    assert actions[0]['tissueMechanics']['shiftMembershipRevision'] == 1
    assert actions[0]['tissueMechanics']['persistenceRevision'] == 1 and actions[0]['tissueMechanics']['tubeContactRevision'] == 2
    assert actions[0]['tissueMechanics']['centerRasMm'] == centre == actions[2]['membranes']['arachnoid']['centerRasMm']
    # A lumen whose nearest point is 20.6 mm away: outside the 12 mm reach, so not applicable with its distance; one through the patch is taken.
    far = np.array(centre) + [[20., -5., 0.], [20., 5., 0.]]
    near = np.array(centre) + [[-4., 0., 1.], [4., 0., 1.]]
    sections = [SimpleNamespace(row={'id': 'far'}, points=far)]
    monkeypatch.setattr(lumen, '_positions', lambda engine, section: section.points)
    fake = copy.copy(engine)
    fake.scene = copy.copy(engine.scene)
    object.__setattr__(fake.scene, '_vessel_lumen_sections', sections)
    actions, notes = ir.patch_declarations(fake, centre)
    assert notes[0]['nearestLumenMm'] == pytest.approx(math.hypot(20., 5.)) and 'within the declared reach' in notes[0]['reason']
    assert not any('embeddedVessels' in a for a in actions)
    sections.append(SimpleNamespace(row={'id': 'near'}, points=near))
    actions, notes = ir.patch_declarations(fake, centre)
    assert notes == [] and actions[2]['embeddedVessels'] == {'revision': 1, 'paths': ['near'], 'marginMm': 6.}


def test_sandbox_declarations_on_a_saved_state_need_a_declaration_state(host):
    import rehearse_host_glioma as driver
    with pytest.raises(ValueError, match='NOT_A_DECLARATION_STATE: dura not open'):
        driver.sandbox_declarations(host.engine, host.landmarks, [])
    recorded = [{'action': a} for a in ir.opening_declarations()]
    actions, notes = driver.sandbox_declarations(_opened(host.engine), host.landmarks, recorded)
    assert [next(k for k in a if k not in ('slot', 'operation')) for a in actions] == [
        'tissueMechanics', 'cusaPassiveContactRevision', 'membranes']
    assert notes[0] == {'item': 'patchCentre', 'centerRasMm': [float(v) for v in host.landmarks['corticalContactRasMm']],
                        'source': 'cortical-contact landmark'}
    actions, _ = driver.sandbox_declarations(_opened(host.engine), host.landmarks, [])
    assert 'removalField' in actions[1] and 'fluidLawRevision' in actions[2]


def test_replay_replaces_recorded_declarations_declares_the_patch_by_rule_and_stops_at_the_standoff(monkeypatch):
    import rehearse_host_glioma as driver

    class Live:
        def __init__(self):
            self.engine = SimpleNamespace(actions=[], state={})
            self.rows = []

        def step(self, label, action, allowed_partial=()):
            self.engine.actions.append(action)
            self.rows.append({'action': action, 'stateAfter': f'id-{len(self.rows)}'})
            return {'status': 'accepted'}

    ready = {'at': None}
    monkeypatch.setattr(ir, 'setup_blockers', lambda engine, landmarks=None: ['lattice moving'] if len(engine.actions) < ready['at'] else [])
    monkeypatch.setattr(driver, 'sandbox_declarations',
                        lambda engine=None, landmarks=None, recorded=(): (ir.opening_declarations(), []) if engine is None
                        else ([{'slot': 'left', 'operation': 'configure', 'membranes': {}}], [{'item': 'embeddedVessels'}]))
    recorded = [{'slot': 'left', 'operation': 'position'},
                {'slot': 'left', 'operation': 'configure', 'steppingRevision': 2, 'worldClockHz': 40},
                {'slot': 'left', 'operation': 'configure', 'fluidLawRevision': 2},
                {'slot': 'right', 'operation': 'withdraw'},
                {'slot': 'right', 'operation': 'exchange', 'instrument': 'cusa'},
                {'slot': 'right', 'operation': 'move'},
                {'slot': 'right', 'operation': 'apply'}]
    ready['at'] = 5
    live = Live()
    summary = driver.replay_standoff(live, recorded, {})
    ops = [next((k for k in a if k not in ('slot', 'operation')), a['operation']) for a in live.engine.actions]
    assert ops == ['position', 'steppingRevision', 'removalField', 'fluidLawRevision', 'withdraw', 'membranes',
                   'instrument', 'move']
    assert summary['patchDeclared'] == {'recordedIndex': 3, 'position': 5, 'stateId': 'id-4'}
    assert summary['stoppedBeforeRecordedIndex'] == 6 and summary['cutterSlot'] == 'right'
    # With a settle budget the operator waits (recorded 1 s inspections) for the lattice to rest.
    ready['at'] = 7
    live = Live()
    summary = driver.replay_standoff(live, recorded, {}, settle_seconds=5., stepping_revision=3)
    assert live.engine.actions[1]['steppingRevision'] == 3
    assert [a['operation'] for a in live.engine.actions[4:8]] == ['withdraw', 'inspect', 'inspect', 'configure']
    assert summary['waits'] == [{'afterRecordedIndex': 3, 'seconds': 2., 'blockers': []}]
