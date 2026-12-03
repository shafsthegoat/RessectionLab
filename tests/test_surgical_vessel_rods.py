import json
import threading

import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from scipy.sparse import csr_matrix

from resectionlab.core import CaseData, SourceRef
from resectionlab import surgical_deformation_v2 as tissue
from resectionlab import surgical_glioma_materials as materials
from resectionlab import surgical_vessel_rods as rods
from resectionlab import surgical_vessel_surface as surfaces
from resectionlab import surgical_vessel_tissue_contact as tissue_contact
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile
from resectionlab.surgical_scene import SurgicalScene, from_case, propagate_original_target_memberships
from resectionlab import native_backend, surgical_wall_sweep, surgical_vessel_vertex_motion as vertex_motion
from resectionlab.surgical_wall_sweep_reference import WallSweepReference


def _fixture(*, guarded=False, vertex_transport=False, section_mechanics=False, conditioned=False,
             section_overrides=None, vessel_contact=False, parallel=False, soft_contact=False, soft_bank=False,
             tissue_friction=None, bounded_tissue=False, shared_support=False):
    shape = (35, 35, 30)
    spacing = .4
    affine = np.diag([spacing, spacing, spacing, 1.])
    grid = np.moveaxis(np.indices(shape), 0, -1)
    sites = [(i, 15, 15) for i in range(11, 24)]
    other = [(i, 15, 19) for i in range(11, 24)] if parallel else [(i, 23, 15) for i in range(11, 14)]
    support = {sites[i]: (sites[i][0], 15, 17) for i in (0, 6, 12)}
    if shared_support:
        support.update({sites[i]: support[sites[6]] for i in (5, 7, 8)})
    if parallel:
        support.update({other[i]: (other[i][0], 15, 21) for i in (0, 6, 12)})
    radius = .77 if parallel else .66
    distances = np.minimum(*(np.linalg.norm(grid - np.clip(grid, chain[0], chain[-1]), axis=-1)
                             for chain in (sites, other)))
    scores = np.clip(.5 + radius - distances * spacing, 0., 1.).astype(np.float32)
    vessels = scores >= .5
    brain = np.zeros(shape, dtype=bool)
    for cell in support.values():
        brain[cell] = True
    if soft_bank:
        brain[11:24, 13:18, 17:21] = True
    props = materials.generated_vascular_properties(shape, sites, other, support, 'native-score-rod',
                                                    vessel_motion_model=rods.MODEL)
    props[materials.PROPERTY][rods.GEOMETRY] = {
        'source': 'Analytic score-bound capsule',
        'sites': {str(np.ravel_multi_index(cell, shape)): [*(np.asarray(cell) * spacing), radius]
                  for cell in sites + other},
    }
    if guarded:
        props[materials.PROPERTY][surgical_wall_sweep.PROPERTY] = surgical_wall_sweep.POLICY
    if vertex_transport:
        props[materials.PROPERTY][vertex_motion.PROPERTY] = vertex_motion.POLICY
    if section_mechanics:
        section = rods.section_profile(vessel_contact=vessel_contact, soft_contact=soft_contact,
                                       tissue_friction=tissue_friction, bounded_tissue=bounded_tissue)
        if section_overrides:
            section.update(section_overrides)
        props[materials.PROPERTY][rods.SECTION_MECHANICS] = section
    case = CaseData('native-score-rod', scores, {'brain': brain, 'vessels': vessels}, affine,
                    (SourceRef('fixture', 'synthetic://native-score-rod', provenance='simulated'),),
                    metadata={'anatomy_layers': {'brain': {'kind': 'brain'}, 'vessels': {'kind': 'vessels'}},
                              **({surfaces.GEOMETRY_PROPERTY: surfaces.CONDITIONED_GEOMETRY} if conditioned else {}),
                              'surgical_properties': {'tissuePhysicsV2': default_profile(), **props}},
                    vascular_probabilities={'vessels': scores})
    return SurgicalEngine(from_case(case))


def _action(operation, *, z=None, dt=.1, **fields):
    return {
        'slot': 'left', 'operation': operation, 'duration': dt,
        **({'pose': {'position': [6.8, 6., z], 'quaternion': [0, 0, 0, 1]}} if z is not None else {}),
        **fields,
    }


@pytest.mark.parametrize(('guarded', 'vertex_transport', 'section_mechanics'),
                         [(False, False, False), (True, False, False), (True, True, False), (True, True, True)])
def test_native_wall_contact_tracks_passive_dissection_and_verified_replay(guarded, vertex_transport, section_mechanics):
    engine = _fixture(guarded=guarded, vertex_transport=vertex_transport, section_mechanics=section_mechanics,
                      conditioned=section_mechanics)
    actions = [_action('exchange', instrument='dissector'), _action('place', z=4.),
               _action('move', z=5.05, dt=.4)]
    for action in actions:
        receipt = engine.step(action)
        assert receipt['status'] == 'accepted', receipt
    view = engine.view()[rods.FIELD]
    assert view['geometryModeByLabel'] == {'2': 'native-probability-wall'}
    assert view['contactedCells']['left']
    movements = np.array([np.subtract(row['positionMm'], row['restPositionMm']) for row in view['sites']])
    peak = np.linalg.norm(movements, axis=1).max()
    assert .05 < peak < .7
    assert np.count_nonzero(np.linalg.norm(movements, axis=1) > .005) >= 3
    assert any(row['radiusMm'] < row['restRadiusMm'] for row in view['sites'])
    # Engine contact uses the exact displayed native-wall vertex positions.
    frame = rods._accepted_frames(engine, rods.definitions(engine))[0]
    wall, offsets, *_ = frame
    shifts = wall.vertex_motion.offsets if vertex_transport else offsets[wall.source.owners]
    vertices = wall.source.vertices + shifts
    close = np.flatnonzero((np.abs(vertices[:, 0] - 6.8) < .3) & (vertices[:, 2] < 6.))
    assert len(close)
    clip = close[np.argmin(vertices[close, 2])]
    vertex = vertices[clip]
    owner = int(wall.source.cells[wall.source.owners[clip]])
    if vertex_transport:
        packet = view['vertexDisplacementsByLabel']['2']
        assert packet['geometryBinding'] == wall.source.geometry_binding
        assert packet['offsetsMm'][packet['indices'].index(clip)] == shifts[clip].tolist()
        assert packet['vertexCount'] == len(wall.source.vertices)
        assert not np.array_equal(shifts, offsets[wall.source.owners])
    else:
        assert view['surfaceDisplacements'][str(owner)] == offsets[wall.source.owners[clip]].tolist()
    assert owner in engine.touched(vertex, vertex, 0.)
    assert owner not in engine.touched(vertex - [0., 0., .12], vertex - [0., 0., .12], 0.)
    clone = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert clone.view()[rods.FIELD] == view
    withdraw = _action('withdraw', z=4., dt=.35)
    receipt = engine.step(withdraw)
    assert receipt['status'] == 'accepted', receipt
    assert clone.step(withdraw) == receipt
    released = engine.view()[rods.FIELD]
    assert max(np.linalg.norm(np.subtract(row['positionMm'], row['restPositionMm'])) for row in released['sites']) < peak


def test_support_removal_changes_motion_and_cut_removes_the_bond():
    engine = _fixture()
    profile = engine.scene.properties[materials.PROPERTY]
    mid_site, center_support = profile['vesselAttachments'][1]
    for action in (_action('exchange', instrument='dissector'), _action('place', z=4.),
                   _action('move', z=5.05, dt=.35)):
        assert engine.step(action)['status'] == 'accepted'
    before = engine.view()[rods.FIELD]
    position = lambda view: next(s['positionMm'] for s in view['sites'] if s['sourceCell'] == mid_site)
    assert center_support in next(s['activeSupportCells'] for s in before['sites'] if s['sourceCell'] == mid_site)
    engine.state['removed'] = [center_support]
    tissue.tick(engine, .15)
    after = engine.view()[rods.FIELD]
    assert next(s['activeSupportCells'] for s in after['sites'] if s['sourceCell'] == mid_site) == []
    assert .01 < np.linalg.norm(np.subtract(position(before), position(after))) < .3
    assert len(after['segments']) == len(before['segments'])
    cut = engine.scene.properties['vascularGraphV1']['edges'][0]['sourceFace']
    from resectionlab import surgical_vascular_graph as graph

    graph.damage(engine, [cut])
    tissue.tick(engine, .1)
    split = engine.view()[rods.FIELD]
    assert {s['sourceCell'] for s in split['sites']} == {s['sourceCell'] for s in before['sites']}
    assert len(split['segments']) == len(after['segments']) - 1
    assert cut not in [s['sourceCells'] for s in split['segments']]
    assert split['geometryModeByLabel'] == {'2': 'edited-native-wall'}
    edited = split['editedWallsByLabel']['2']
    triangles = np.array(edited['triangles'])
    pairs = np.sort(np.concatenate((triangles[:, :2], triangles[:, 1:], triangles[:, ::2])), axis=1)
    _, rows = np.unique(pairs, axis=0, return_counts=True)
    assert np.all(rows == 2)
    # The newly opened cut is also open to a zero-radius collision witness.
    cut_center = np.mean(engine.scene.points(cut), axis=0)
    assert not engine.touched(cut_center, cut_center, 0.)


def test_section_mechanics_responds_to_loaded_support_release_and_drives_lumen_flow():
    from resectionlab import surgical_vascular_graph as graph

    engine = _fixture(guarded=True, vertex_transport=True, section_mechanics=True, conditioned=True)
    mid_site, support = engine.scene.properties[materials.PROPERTY]['vesselAttachments'][1]

    def site(subject):
        return next(row for row in subject.view()[rods.FIELD]['sites'] if row['sourceCell'] == mid_site)

    def measure(subject):
        row = site(subject)
        delta = np.asarray(row['positionMm']) - row['restPositionMm']
        return float(np.linalg.norm(delta)), row['radiusMm']

    unloaded = engine.clone()
    unloaded.state['removed'] = [support]
    rods.tick(unloaded, .15)
    assert site(unloaded)['activeSupportCells'] == []
    assert measure(unloaded) == (0., site(unloaded)['restRadiusMm'])

    for action in (_action('exchange', instrument='dissector'), _action('place', z=4.),
                   _action('move', z=5.05, dt=.4)):
        assert engine.step(action)['status'] == 'accepted'
    assert engine.view()[rods.FIELD]['sectionModel'] == rods.SECTION_MODEL
    loaded_delta, loaded_radius = measure(engine)
    assert .1 < loaded_delta < .4
    assert .9 * site(engine)['restRadiusMm'] < loaded_radius < site(engine)['restRadiusMm']
    row = engine.state[graph.PROPERTY]['edges']['artery']
    assert row['acceptedLumenResistanceRatio'] > row['stretchResistanceRatio'] >= 1.
    edge = engine.scene.properties[graph.PROPERTY]['edges'][0]
    assert graph._edge_conductance(edge, row) < edge['conductanceMm3PerPaS']

    held, released = engine.clone(), engine.clone()
    released.state['removed'] = [support]
    for subject in (held, released):
        rods.tick(subject, .15)
    assert site(held)['activeSupportCells'] == [support]
    assert site(released)['activeSupportCells'] == []
    assert .02 < measure(released)[0] - measure(held)[0] < .12

    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.view()[rods.FIELD] == engine.view()[rods.FIELD]
    withdraw = _action('withdraw', z=4., dt=.35)
    assert restored.step(withdraw) == engine.step(withdraw)
    recoil, recovered_radius = measure(restored)
    assert recoil < loaded_delta
    assert loaded_radius < recovered_radius < site(engine)['restRadiusMm']
    assert restored.state[graph.PROPERTY]['edges']['artery']['acceptedLumenResistanceRatio'] < row['acceptedLumenResistanceRatio']


def test_section_profile_requires_vertex_bound_swept_wall():
    with pytest.raises(ValueError, match='VESSEL_SECTION_MECHANICS_REQUIRES_BOUNDED_SWEPT_SOURCE_GEOMETRY'):
        _fixture(guarded=True, section_mechanics=True)


def test_sliding_tool_moves_contact_tangentially_with_bounded_friction():
    shifts = []
    for friction in (0., .15):
        engine = _fixture(guarded=True, vertex_transport=True, section_mechanics=True, conditioned=True,
                          section_overrides={'frictionCoefficient': friction})
        slide = _action('move', z=5.05, dt=.18)
        slide['pose']['position'][0] += .6
        for action in (_action('exchange', instrument='dissector'), _action('place', z=4.),
                       _action('move', z=5.05, dt=.4), slide):
            assert engine.step(action)['status'] == 'accepted'
        source, _ = engine.scene.properties[materials.PROPERTY]['vesselAttachments'][1]
        site = next(row for row in engine.view()[rods.FIELD]['sites'] if row['sourceCell'] == source)
        shifts.append(np.asarray(site['positionMm']) - site['restPositionMm'])
    assert .01 < shifts[1][0] - shifts[0][0] < .05
    assert abs(shifts[1][2] - shifts[0][2]) < .03


def test_section_stiffness_sensitivity_under_the_same_tool_path():
    excursions = []
    for modulus in (1.8, 3., 5.5):
        moduli = {**rods.section_profile()['axialModulusMPa'], 'artery': modulus}
        engine = _fixture(guarded=True, vertex_transport=True, section_mechanics=True, conditioned=True,
                          section_overrides={'axialModulusMPa': moduli})
        for action in (_action('exchange', instrument='dissector'), _action('place', z=4.),
                       _action('move', z=5.05, dt=.4)):
            assert engine.step(action)['status'] == 'accepted'
        definition = rods.definitions(engine)
        position, _ = rods._current(engine, definition)
        excursions.append(np.linalg.norm(position - definition.rest, axis=1).max())
    assert excursions[0] > excursions[1] > excursions[2]
    assert excursions[2] < .92 * excursions[0]


def test_native_inter_vessel_contact_transfers_load_and_replays_without_crossing():
    control, resolved = (_fixture(guarded=True, vertex_transport=True, section_mechanics=True,
                                  conditioned=True, parallel=True, vessel_contact=enabled)
                         for enabled in (False, True))
    expected_binding = control.scene._vessel_source_walls[0].geometry_binding
    assert resolved.scene._vessel_source_walls[0].geometry_binding == expected_binding
    for engine in (control, resolved):
        for action in (_action('exchange', instrument='dissector'), _action('place', z=4.)):
            assert engine.step(action)['status'] == 'accepted'
        definition = rods.definitions(engine)
        position, radius = rods._current(engine, definition)
        np.testing.assert_array_equal(position, definition.rest)
        np.testing.assert_array_equal(radius, definition.radius)

    advance = _action('move', z=4.9, dt=.4)
    original = control.snapshot()
    rejected = control.step(advance)
    assert (rejected['status'], rejected['reasonCode']) == ('rejected', 'VESSEL_WALL_SWEEP_UNSAFE')
    assert control.snapshot() == original

    definition = rods.definitions(resolved)
    second = definition.rest[:, 2] > 7.
    second_cells = set(np.asarray(definition.cells)[second])

    def passive_excursion(engine):
        frames = rods._accepted_frames(engine, definition)
        assert surgical_wall_sweep.is_clear(engine, frames, frames, static=True)
        view = engine.view()[rods.FIELD]
        assert view['sectionModel'] == rods.SECTION_CONTACT_MODEL
        assert view['vertexDisplacementsByLabel']['2']['geometryBinding'] == expected_binding
        assert not second_cells.intersection(view['contactedCells'].get('left', ()))
        positions, radii = rods._current(engine, definition)
        assert np.min(radii / definition.radius) >= 1. - rods.MAX_COMPRESSION
        return float((positions - definition.rest)[second, 2].max())

    assert resolved.step(advance)['status'] == 'accepted'
    first_contact = passive_excursion(resolved)
    assert .10 < first_contact < .18
    assert resolved.step(_action('move', z=5.05, dt=.26))['status'] == 'accepted'
    loaded = passive_excursion(resolved)
    assert first_contact < loaded < .30

    replay = SurgicalEngine.restore(resolved.scene, json.loads(json.dumps(resolved.snapshot())), force_verify=True)
    assert replay.view()[rods.FIELD] == resolved.view()[rods.FIELD]
    for action in (_action('withdraw', z=4., dt=.35), _action('inspect', dt=.5)):
        receipt = resolved.step(action)
        assert receipt['status'] == 'accepted'
        assert replay.step(action) == receipt
    assert replay.view()[rods.FIELD] == resolved.view()[rods.FIELD]
    assert 0. <= passive_excursion(resolved) < .25 * loaded


@pytest.mark.parametrize('bounded_tissue', [False, True])
def test_native_vessel_contact_pushes_and_releases_retained_soft_tissue(bounded_tissue):
    baseline, coupled = (_fixture(guarded=True, vertex_transport=True, section_mechanics=True,
                                  conditioned=True, vessel_contact=True, soft_contact=enabled, soft_bank=True,
                                  bounded_tissue=bounded_tissue and enabled)
                         for enabled in (False, True))
    assert np.array_equal(baseline.scene.labels, coupled.scene.labels)
    active_vessel = rods.definitions(coupled)
    held_supports = {cell for _, cell in active_vessel.supports}

    def tissue_motion(engine):
        view = engine.view()
        support = np.asarray([view['deformation'][str(cell)] for cell in view['deformationModel']['active']
                              if cell not in held_supports and str(cell) in view['deformation']]).reshape(-1, 3)
        return np.max(support[:, 2], initial=0.)

    for engine in (baseline, coupled):
        for action in (_action('exchange', instrument='dissector'), _action('place', z=4.)):
            assert engine.step(action)['status'] == 'accepted'
        assert tissue_motion(engine) == 0.
        assert engine.step(_action('move', z=5.05, dt=.4))['status'] == 'accepted'
    first = tissue_motion(coupled)
    assert tissue_motion(baseline) == 0.
    assert .015 < first < .035
    center_cell = coupled.scene.properties[materials.PROPERTY]['vesselAttachments'][1][0]
    center = active_vessel.index[center_cell]
    assert rods._current(coupled, active_vessel)[0][center, 2] < rods._current(baseline, active_vessel)[0][center, 2]
    assert coupled.step(_action('move', z=5.15, dt=.25))['status'] == 'accepted'
    loaded = tissue_motion(coupled)
    assert first < loaded < .065
    frames = rods._accepted_frames(coupled, active_vessel)
    assert surgical_wall_sweep.is_clear(coupled, frames, frames, static=True)
    expected = rods.SECTION_TISSUE_CAPACITY_MODEL if bounded_tissue else rods.SECTION_TISSUE_CONTACT_MODEL
    assert coupled.view()[rods.FIELD]['sectionModel'] == expected

    replay = SurgicalEngine.restore(coupled.scene, json.loads(json.dumps(coupled.snapshot())), force_verify=True)
    assert replay.state['deformation'] == coupled.state['deformation']
    for action in (_action('withdraw', z=4., dt=.35), _action('inspect', dt=.8)):
        result = coupled.step(action)
        assert result['status'] == 'accepted'
        assert replay.step(action) == result
    assert replay.state['deformation'] == coupled.state['deformation']
    assert 0. < tissue_motion(coupled) < .35 * loaded


def test_reciprocal_attachments_pull_a_shared_tissue_cell_and_release_on_cut(monkeypatch):
    legacy = _fixture(guarded=True, vertex_transport=True, section_mechanics=True, conditioned=True,
                      soft_contact=True, bounded_tissue=True, shared_support=True)
    source = legacy.scene
    active = SurgicalScene(source.labels, source.affine, source.regions, source.source, {
        **source.properties, rods.ATTACHMENT_COUPLING_PROPERTY: rods.ATTACHMENT_COUPLING_POLICY})
    coupled = SurgicalEngine(propagate_original_target_memberships(source, active))
    definition = rods.definitions(coupled)
    receiver = max((cell for _, cell in definition.supports),
                   key=lambda cell: sum(target == cell for _, target in definition.supports))
    bindings = [(site, cell) for site, cell in definition.supports if cell == receiver]
    severed = coupled.clone()
    severed.state['cutEdges'] = sorted(sorted((definition.cells[site], cell)) for site, cell in bindings)
    for engine in (legacy, coupled, severed):
        for site, _ in bindings:
            engine.state['deformation'][str(definition.cells[site])] = [0., 0., -.045]

    tick = rods.tick
    observed = []

    def capture(engine, *args, **kwargs):
        loads = tick(engine, *args, **kwargs)
        observed.append(loads)
        return loads

    monkeypatch.setattr(rods, 'tick', capture)
    with tissue.diagnostic_scope() as diagnostics:
        for engine in (legacy, severed, coupled):
            tissue.tick(engine, 4 * rods.STEP_SECONDS)
    legacy_loads, cut_loads, coupled_loads = observed
    assert receiver not in legacy_loads.wall_reactions
    assert receiver not in cut_loads.wall_reactions
    assert receiver not in coupled_loads.wall_reactions
    assert receiver not in legacy_loads.attachment_targets and receiver not in cut_loads.attachment_targets
    assert str(receiver) not in legacy.state['deformation'] and str(receiver) not in severed.state['deformation']
    count, summed_offset = coupled_loads.attachment_targets[receiver]
    assert count == len(bindings) == 4
    shift = np.array(coupled.state['deformation'][str(receiver)])
    assert summed_offset[2] / count < shift[2] < -.01
    assert receiver in coupled.state['deformationModel']['active']
    assert receiver not in coupled.state['deformationModel']['anchors']
    assert diagnostics['maxFreeResidualN'] < 1e-8
    assert not severed.state['removed']
    assert rods._topology(severed, definition)[2] == rods._topology(coupled, definition)[2]
    release = coupled.clone()
    release.state['cutEdges'] = severed.state['cutEdges']
    for engine in (coupled, release):
        tissue.tick(engine, .1)
        frames = rods._accepted_frames(engine, definition)
        assert surgical_wall_sweep.is_clear(engine, frames, frames, static=True)
    assert receiver not in observed[-1].attachment_targets
    intact_shift = coupled.state['deformation'][str(receiver)][2]
    released_shift = release.state['deformation'][str(receiver)][2]
    assert abs(intact_shift - released_shift) > .005


def test_parked_dissector_limits_wall_recoil_during_other_hand_inspection():
    source = _fixture(guarded=True, vertex_transport=True, section_mechanics=True, conditioned=True,
                      soft_contact=True, bounded_tissue=True).scene
    properties = {**source.properties, rods.ATTACHMENT_COUPLING_PROPERTY: rods.ATTACHMENT_COUPLING_POLICY}

    def parked_tip(z, *, constrained):
        scene = SurgicalScene(source.labels, source.affine, source.regions, source.source, {
            **properties, **({rods.WORKING_AXIS_PROPERTY: rods.WORKING_AXIS_POLICY} if constrained else {})})
        engine = SurgicalEngine(propagate_original_target_memberships(source, scene))
        definition = rods.definitions(engine)
        engine.state['deformation'] = {str(cell): [0., 0., .12] for cell in definition.cells}
        engine.state[rods.FIELD] = {'remainderSeconds': 0., 'compressionMm': {}, 'contactedCells': {},
                                   'velocitiesMmPerSecond': {str(cell): [0., 0., -4.] for cell in definition.cells}}
        engine.state['slots']['left'].update(instrument='dissector', inserted=True, position=[6.8, 6., z],
                                             quaternion=[0., 0., 0., 1.],
                                             parameters={'radiusMm': .16, 'depthMm': .10, 'forceN': .06})
        _, a, b, *_ = next(rods._work_capsules(engine))
        assert not rods.compliant_cells(engine, engine.touched(a, b, 0.))
        action = _action('inspect', slot='right', dt=rods.STEP_SECONDS)
        assert engine.step(action)['status'] == 'accepted'
        if constrained:
            shown = engine.observe()['slots']['left']['contactGeometry']
            working, = (part for part in shown if part['part'] != 'shaft')
            np.testing.assert_allclose(np.asarray([working['a'], working['b']]) + [6.8, 6., z], [a, b], atol=1e-12, rtol=0.)
            assert working['radiusMm'] == .16
        frames = rods._accepted_frames(engine, definition)
        assert surgical_wall_sweep.is_clear(engine, frames, frames, static=True)
        return engine, rods.compliant_cells(engine, engine.touched(a, b, 0.)), definition

    legacy, penetrated, _ = parked_tip(5.45, constrained=False)
    constrained, hits, definition = parked_tip(5.45, constrained=True)
    distant, distant_hits, _ = parked_tip(5.40, constrained=True)
    assert penetrated and not hits and not distant_hits
    assert constrained.state[rods.FIELD]['workingAxisLimitedTicks'] == {'left': 1}
    assert not distant.state[rods.FIELD].get('workingAxisLimitedTicks')
    displacement = [np.array([run.state['deformation'].get(str(c), [0., 0., 0.]) for c in definition.cells])
                    for run in (legacy, constrained)]
    # The constrained tick commits a genuine partial recoil inside its domain.
    assert displacement[0][:, 2].min() < displacement[1][:, 2].min() < .12


def test_wall_reaction_omission_is_bounded_per_receptor_and_in_aggregate():
    active = {901}
    reactions = {cell: np.array([9e-11, 0., 0.]) for cell in range(160)}
    reactions[900] = np.array([0., 2e-9, 0.])
    reactions[901] = np.array([0., 2e-15, 0.])
    kept, omitted = tissue._bounded_contact_reactions(reactions, active)
    repeats, again = tissue._bounded_contact_reactions(dict(reversed(list(reactions.items()))), active)
    assert set(kept) == set(repeats)
    assert kept[900] is reactions[900] and kept[901] is reactions[901]
    assert set(reactions) - set(kept) == set(range(111))
    assert omitted == again == pytest.approx(111 * 9e-11)
    assert 0. < omitted <= tissue.CONTACT_OMITTED_FORCE_LIMIT_N
    assert all(np.linalg.norm(reactions[cell]) < tissue.CONTACT_ACTIVATION_FORCE_FLOOR_N
               for cell in set(reactions) - set(kept))


def test_contact_neighborhood_reserves_nodes_for_real_loads_without_raising_the_cap():
    engine = _fixture(soft_bank=True)
    model = engine.state['deformationModel']
    seed = int(np.ravel_multi_index((17, 15, 18), engine.scene.shape))
    tissue._activate_contact_patch(engine, model, {seed}, set(), 12, reserve_nodes=4)
    assert len(model['active']) == 8
    available = set(np.flatnonzero(engine.scene.labels.ravel() == 1)) - set(model['active'])
    new_receivers = set(sorted(available)[:4])
    tissue._activate_contact_patch(engine, model, new_receivers, set(), 12, reserve_nodes=4)
    assert len(model['active']) == 12
    assert new_receivers <= set(model['active']) - set(model['anchors'])
    before = model.copy()
    with pytest.raises(ValueError, match='VESSEL_TISSUE_NODE_LIMIT'):
        tissue._activate_contact_patch(engine, model, {min(available - new_receivers)}, set(), 12, reserve_nodes=4)
    assert model == before


def test_tissue_friction_is_dissipative_and_bounded_by_positive_pressure():
    count = 5
    patch = tissue_contact.Patch(csr_matrix(np.eye(count)), (csr_matrix((count, count)),) * 3,
                                 np.arange(count), np.arange(count), np.tile((0., 0., 1.), (count, 1)),
                                 np.tile((True, True, False), (count, 1)), np.zeros((count, 3)), np.zeros(count),
                                 np.ones(count), np.full(count, .2))
    displacement = np.zeros((count, 3))
    displacement[:, 2] = [-.1, -.1, -.1, .05, -.1]
    tissue_rate = np.tile((1., 2., 3.), (count, 1))
    relative_rate = np.array([[100., 0., 9.], [-1., 2., -7.], [0., 0., 2.], [3., 0., 0.], [5., 0., 0.]])
    interface = tissue_contact.Contact(patch, np.zeros_like(displacement), np.array([True] * 4 + [False]),
                                        .3, tissue_rate)
    normal = interface.loads(displacement, np.zeros(count), np.eye(3))
    total = interface.loads(displacement, np.zeros(count), np.eye(3), wall_rate=relative_rate + tissue_rate)
    shear = total - normal
    assert np.all(shear[:, 2] == 0.)
    assert np.all(np.linalg.norm(shear, axis=1) <= .3 * np.linalg.norm(normal, axis=1))
    assert .029 < np.linalg.norm(shear[0]) < .03
    assert np.all(np.einsum('ij,ij->i', relative_rate[:2], shear[:2]) < 0.)
    np.testing.assert_array_equal(shear[2:], np.zeros((3, 3)))


def test_tissue_friction_coefficient_requires_its_version_and_research_bounds():
    with pytest.raises(ValueError, match='VESSEL_SECTION_MECHANICS_REQUIRES_BOUNDED_SWEPT_SOURCE_GEOMETRY'):
        _fixture(guarded=True, vertex_transport=True, section_mechanics=True, tissue_friction=.6)
    with pytest.raises(ValueError, match='VESSEL_SECTION_MECHANICS_REQUIRES_BOUNDED_SWEPT_SOURCE_GEOMETRY'):
        _fixture(guarded=True, vertex_transport=True, section_mechanics=True, soft_contact=True,
                 section_overrides={'tissueFrictionCoefficient': .15})


@pytest.mark.parametrize('direction', [-1, 1])
def test_vessel_sliding_transfers_tangential_motion_to_tissue(direction):
    tissue_shifts = {}
    old = None
    advance = _action('move', z=5.08, dt=.4)
    slide = _action('move', z=5.08, dt=.23)
    slide['pose']['position'][0] += .7 * direction
    for friction in (None, 0., .15, .4):
        engine = _fixture(guarded=True, vertex_transport=True, section_mechanics=True, conditioned=True,
                          soft_contact=True, soft_bank=True, tissue_friction=friction)
        for action in (_action('exchange', instrument='dissector'), _action('place', z=4.), advance):
            assert engine.step(action)['status'] == 'accepted'
        before = engine.state['deformation']
        assert engine.step(slide)['status'] == 'accepted'
        after = engine.state['deformation']
        if friction is None:
            old = engine.state
        if friction == 0.:
            assert engine.state == old
        receivers = [cell for cell in engine.state['deformationModel']['active']
                     if str(cell) in after and 5.2 <= engine.scene.points([cell])[0, 0] <= 8.4]
        changes = np.asarray([np.subtract(after[str(cell)], before.get(str(cell), (0., 0., 0.)))
                              for cell in receivers])
        tissue_shifts[friction] = direction * changes[:, 0].mean()
        frames = rods._accepted_frames(engine, rods.definitions(engine))
        assert surgical_wall_sweep.is_clear(engine, frames, frames, static=True)
        if friction == .15 and direction == 1:
            restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())), force_verify=True)
            assert restored.state == engine.state
            withdraw = _action('withdraw', z=4., dt=.35)
            assert restored.step(withdraw) == engine.step(withdraw)
    assert .00025 < tissue_shifts[.15] - tissue_shifts[0.] < .0007
    assert .0007 < tissue_shifts[.4] - tissue_shifts[0.] < .0015


def test_removed_positive_reextracts_native_wall_without_erasing_untouched_triangles():
    engine = _fixture()
    wall = rods._accepted_frames(engine, rods.definitions(engine))[0][0]
    retired = int(wall.source.cells[0])
    engine.state['removed'] = [retired]
    assert not engine.touched(*([engine.scene.points([retired])[0]] * 2), 0.)
    view = engine.view()[rods.FIELD]
    assert view['geometryModeByLabel'] == {'2': 'edited-native-wall'}
    edited = view['editedWallsByLabel']['2']
    assert retired not in edited['sourceCells']
    baseline = set(map(tuple, wall.source.vertices.round(7)))
    updated = np.asarray(edited['positionsIJK']) @ engine.scene.affine[:3, :3].T + engine.scene.affine[:3, 3]
    assert len(baseline.intersection(map(tuple, updated.round(7)))) > .95 * len(baseline)


@pytest.mark.parametrize(('guarded', 'vertex_transport', 'section_mechanics'),
                         [(False, False, False), (True, False, False), (True, True, False), (True, True, True)])
def test_public_scissors_transect_score_wall_and_replay_the_same_cap(guarded, vertex_transport, section_mechanics):
    engine = _fixture(guarded=guarded, vertex_transport=vertex_transport, section_mechanics=section_mechanics,
                      conditioned=section_mechanics)
    q = Rotation.from_rotvec([0, 0, np.pi / 2]).as_quat().tolist()
    place = _action('place', z=4., parameters={'depthMm': 1.1, 'jawOpeningMm': .2})
    cut = _action('apply', z=5.2, dt=.5)
    place['pose'] = {'position': [7., 6., 4.], 'quaternion': q}
    cut['pose'] = {'position': [7., 6., 5.2], 'quaternion': q}
    for action in (_action('configure', mechanicsRevision=2), _action('exchange', instrument='micro_scissors'),
                   place, cut):
        receipt = engine.step(action)
        assert receipt['status'] == 'accepted', receipt
    assert any(event['kind'] == 'strand_transection' for event in receipt['events'])
    wall = engine.view()[rods.FIELD]['editedWallsByLabel']['2']
    assert not wall.get('cuboidSourceCells')
    if vertex_transport:
        packet = engine.view()[rods.FIELD]['vertexDisplacementsByLabel']['2']
        assert packet['geometryBinding'] == wall['identity']
        assert packet['vertexCount'] == len(wall['positionsIJK'])
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.view()[rods.FIELD]['editedWallsByLabel']['2'] == wall


def test_vertex_transport_requires_the_transactional_wall_sweep():
    with pytest.raises(ValueError, match='VESSEL_VERTEX_TRANSPORT_REQUIRES_SWEPT_NATIVE_WALL'):
        _fixture(vertex_transport=True)


def test_short_edge_transport_pools_motion_and_leaves_protected_components_separate():
    matrix = csr_matrix([[1., 0.], [0., 1.], [.5, .5], [1., 0.], [0., 1.]])
    edges = np.array([[0, 1], [1, 2], [3, 4]])
    protected = np.array([False, False, False, True, False])
    translation, radial = vertex_motion._pool_subresolution_edges((matrix, 2. * matrix), edges, protected, 5)
    expected = [[.5, .5], [.5, .5], [.5, .5], [1., 0.], [0., 1.]]
    np.testing.assert_array_equal(translation.toarray(), expected)
    np.testing.assert_array_equal(radial.toarray(), 2. * np.asarray(expected))


@pytest.mark.parametrize('local_result', [False, True, 'abort'])
def test_parallel_wall_certificate_keeps_local_failure_order_and_drains_worker(monkeypatch, local_result):
    entered = threading.Event()
    finished = threading.Event()
    release = threading.Event()
    owner_thread = threading.get_ident()

    def nonlocal_check(source, before, after, static):
        assert threading.get_ident() != owner_thread
        assert not before.flags.writeable and not after.flags.writeable
        entered.set()
        assert release.wait(3)
        finished.set()
        raise ValueError('nonlocal refusal')

    def local_check(before, after, static):
        assert threading.get_ident() == owner_thread
        try:
            assert entered.wait(3)
            if local_result == 'abort':
                raise RuntimeError('local abort')
            return local_result
        finally:
            release.set()

    monkeypatch.setattr(native_backend, 'verified_wall_sweep_kernel', lambda: nonlocal_check)
    before, after = np.zeros((3, 3)), np.ones((3, 3))
    if local_result == 'abort':
        with pytest.raises(RuntimeError, match='local abort'):
            surgical_wall_sweep._clear_in_parallel(local_check, None, before, after)
    elif local_result:
        with pytest.raises(ValueError, match='nonlocal refusal'):
            surgical_wall_sweep._clear_in_parallel(local_check, None, before, after)
    else:
        assert not surgical_wall_sweep._clear_in_parallel(local_check, None, before, after)
    assert finished.is_set()
    assert surgical_wall_sweep._native_slot.acquire(blocking=False)
    surgical_wall_sweep._native_slot.release()


def test_parallel_wall_certificate_uses_serial_checks_when_worker_busy(monkeypatch):
    calls = []

    def local_check(*args):
        calls.append('local')
        return True

    def native_check(*args):
        calls.append('native')
        return False

    monkeypatch.setattr(native_backend, 'wall_sweep_clear', native_check)
    with surgical_wall_sweep._native_slot:
        assert not surgical_wall_sweep._clear_in_parallel(local_check, None, np.zeros((3, 3)), np.ones((3, 3)))
    assert calls == ['local', 'native']


def test_compiled_hinge_certificate_bounds_only_clear_batches():
    if native_backend._hinge_separation_index is None:
        pytest.skip('Compiled hinge certificate unavailable')
    quads = np.arange(4, dtype=np.int64)[None, :]
    before = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., -1., 0.]])
    after = before + [[0., 0., 0.], [.01, .01, 0.], [0., .01, .02], [.01, 0., .02]]
    assert native_backend.wall_hinges_separated(before, after, quads)
    assert surgical_wall_sweep._hinges_clear(before[quads], after[quads])
    crossing = after.copy()
    crossing[3] = after[2]
    assert not native_backend.wall_hinges_separated(before, crossing, quads)
    assert not surgical_wall_sweep._hinges_clear(before[quads], crossing[quads])

    near = before.copy()
    near[3] = [0., 1., 1e-8]
    assert not native_backend.wall_hinges_separated(near, near, quads)


def test_wall_sweep_rejects_crossing_between_clear_endpoints_and_midpoint():
    vertices = np.array([[-.10, -.10, 0.], [.10, -.10, 0.], [0., .10, 0.],
                         [-.025, -.025, .004], [.025, -.025, .004], [0., .025, .004]])
    faces = np.arange(6, dtype=np.int64).reshape(2, 3)
    rest = vertices[faces]
    start = np.zeros((6, 3))
    crossing = start.copy()
    crossing[3:, 2] = -.016
    near_miss_start = start.copy()
    near_miss_start[3:, 0] = .3
    delayed_crossing = crossing * .75
    reference = WallSweepReference(rest, faces, faces, 6)
    checkers = [reference.clear]
    if native_backend.wall_sweep_available():
        source = native_backend.make_wall_sweep(rest, faces, faces, 6)

        def native_clear(prior, candidate, *, static=False):
            return native_backend.wall_sweep_clear(source, prior, candidate, static)

        checkers.append(native_clear)
    for clear in checkers:
        for pose in (start, crossing * .5, crossing):
            assert clear(pose, pose, static=True)
        assert not clear(start, crossing)
        assert not clear(start, delayed_crossing)
        assert clear(near_miss_start, crossing)


def test_vertex_incident_wall_sweep_rejects_crossing_between_clear_poses():
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [1., 1., 0.],
                         [.8, .2, .15], [.7, .25, .15]])
    faces = np.array([[0, 1, 2], [4, 0, 3]], dtype=np.int64)
    rest = vertices[faces]
    start = np.zeros_like(vertices)
    finish = start.copy()
    finish[3:, 2] = -.6
    nearby = start.copy()
    nearby[3:, 0] = -1.

    legacy = WallSweepReference(rest, faces, faces, len(vertices))
    assert legacy.clear(start, finish)
    reference = WallSweepReference(rest, faces, faces, len(vertices), shared_vertex=True)
    checkers = [reference.clear]
    if native_backend.wall_sweep_available(shared_vertex=True):
        source = native_backend.make_wall_sweep(rest, faces, faces, len(vertices), shared_vertex=True)

        def native_clear(prior, candidate, *, static=False):
            return native_backend.wall_sweep_clear(source, prior, candidate, static)

        checkers.append(native_clear)
    for clear in checkers:
        for pose in (start, finish * .5, finish):
            assert clear(pose, pose, static=True)
        assert not clear(finish * .25, finish * .25, static=True)
        assert not clear(start, finish)
        assert not clear(start + 4., finish - 4.)
        assert clear(nearby, nearby + finish)
        assert clear(nearby, finish)


def test_vertex_incident_wall_requires_consistent_shared_corner_binding():
    faces = np.array([[0, 1, 2], [0, 3, 4]], dtype=np.int64)
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.],
                         [-1., 0., 0.], [0., -1., 0.]])
    rest = vertices[faces]
    owners = faces.copy()
    owners[1, 0] = 4
    constructors = [WallSweepReference]
    if native_backend.wall_sweep_available(shared_vertex=True):
        constructors.append(native_backend.make_wall_sweep)
    for constructor in constructors:
        with pytest.raises(ValueError, match='single position and owner'):
            constructor(rest, faces, owners, len(vertices), shared_vertex=True)


def test_local_sweep_rejects_foldover_of_edge_neighbors_with_clear_endpoints():
    # The faces use a common edge. Their opposite corners pass through the
    # same side of the shared plane inside the step, at a noncollapsing pose.
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., .5, 0.], [0., 1., .5]])
    faces = np.array([[0, 1, 2], [1, 0, 3]])
    clear = surgical_wall_sweep._local_face_guard(vertices[faces], faces, faces)
    start = np.zeros_like(vertices)
    end = start.copy()
    end[3, 2] = -2.
    assert clear(start, start, True)
    assert clear(end, end, True)
    assert not clear(start, end, False)
    assert clear(start, .2 * end, False)


def test_local_sweep_rejects_excessive_facet_compression():
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
    faces = np.array([[0, 1, 2]])
    clear = surgical_wall_sweep._local_face_guard(vertices[faces], faces, faces)
    start = np.zeros_like(vertices)
    end = start.copy()
    end[2, 1] = -.85
    assert not clear(start, end, False)
    assert clear(start, .5 * end, False)


def test_concave_cut_cap_retains_all_ring_edges_and_requires_the_vessel_axis_inside():
    points = np.asarray([[-2., -2., 0.], [2., -2., 0.], [2., 2., 0.], [.4, 2., 0.],
                         [.4, .5, 0.], [-.4, .5, 0.], [-.4, 2., 0.], [-2., 2., 0.]])
    ring = list(range(len(points)))
    axis = np.asarray([0., 0., 1.])
    triangles = surfaces._concave_cap(points, ring, points, axis)
    assert len(triangles) == len(ring) - 2
    edges = {(a, b) for row in triangles for a, b in zip(row, (*row[1:], row[0]))}
    assert all((b, a) in edges for a, b in zip(ring, ring[1:] + ring[:1]))
    assert surfaces._concave_cap(points, ring, points - [0., 1., 0.], axis) is None


def test_wall_sweep_rolls_back_the_whole_stroke_after_a_later_microstep(monkeypatch):
    engine = _fixture(guarded=True)
    for action in (_action('exchange', instrument='dissector'), _action('place', z=4.)):
        assert engine.step(action)['status'] == 'accepted'
    previous = engine.snapshot()
    require_clear = surgical_wall_sweep.require_clear
    attempted_times = set()

    def simulate_late_crossing(candidate, prior, proposed, *, static=False):
        if not static:
            attempted_times.add(candidate.state['elapsedSeconds'])
            if len(attempted_times) == 3:
                raise ValueError('VESSEL_WALL_SWEEP_UNSAFE: synthetic crossing')
        require_clear(candidate, prior, proposed, static=static)

    monkeypatch.setattr(surgical_wall_sweep, 'require_clear', simulate_late_crossing)
    receipt = engine.step(_action('move', z=5.05, dt=.4))
    assert len(attempted_times) == 3
    assert receipt['status'] == 'rejected'
    assert receipt['reasonCode'] == 'VESSEL_WALL_SWEEP_UNSAFE'
    assert engine.snapshot() == previous


def test_unresolved_cut_falls_back_only_in_its_source_component():
    engine = _fixture()
    scene = engine.scene
    cells = [int(np.ravel_multi_index(ijk, scene.shape)) for ijk in ((17, 14, 15), (17, 15, 15))]
    engine.state['cutEdges'] = [cells]
    view = engine.view()[rods.FIELD]
    source = view['editedWallsByLabel']['2']
    assert source['cuboidSourceCells']
    assert np.all(np.unravel_index(source['cuboidSourceCells'], scene.shape)[1] < 20)
    assert np.all(np.unravel_index(source['sourceCells'], scene.shape)[1] > 20)
    assert all(c in engine.touched(p, p, 0.) for c, p in zip(cells, scene.points(cells)))


def test_standard_environment_preserves_native_wall_contact():
    from resectionlab.surgical_environment import standardize

    original = _fixture()
    engine = SurgicalEngine(standardize(original.scene))
    wall = original.scene._vessel_source_walls[0]
    contact = wall.vertices[0]
    assert engine.view()[rods.FIELD]['geometryModeByLabel'] == {'2': 'native-probability-wall'}
    assert engine.touched(contact, contact, 0.) == original.touched(contact, contact, 0.)


def test_segment_triangle_distance_includes_crossings_face_normals_and_edge_grazes():
    plane = np.array([[[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]])
    for a, b, expected, closest in (([.25, .25, -1.], [.25, .25, 1.], 0., [.25, .25, 0.]),
                                    ([.25, .25, .2], [.3, .3, .2], .2, [.25, .25, 0.]),
                                    ([.6, .6, -1.], [.6, .6, 1.], np.sqrt(.02), [.5, .5, 0.])):
        distances, difference = surfaces._triangle_distances(np.array(a), np.array(b), plane)
        measured, vectors, points = surfaces._triangle_distances(np.array(a), np.array(b), plane, with_points=True)
        assert distances[0] == pytest.approx(expected)
        assert np.linalg.norm(difference[0]) == pytest.approx(expected)
        assert measured.tobytes() == distances.tobytes() and vectors.tobytes() == difference.tobytes()
        assert points[0] == pytest.approx(closest)


@pytest.mark.parametrize('with_points', [False, True])
def test_point_triangle_specialization_preserves_reference_witnesses(monkeypatch, with_points):
    from resectionlab import reference_paths

    rng = np.random.default_rng(24)
    triangles = rng.normal(size=(101, 3, 3)) * 25
    triangles[::6, 2] = triangles[::6, 1]
    triangles[::19] = 0.
    triangles[0] = [[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]
    selector = 'point-triangle-contact'
    active = reference_paths.REFERENCE_PATHS - {selector}
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', active)
    point = np.array([0., -0., 0.])
    pose = np.array([12., -21., 5e-9])
    for a, b, faces in ((point, point, triangles), (pose, pose.copy(), triangles[::2]),
                        (pose, pose, triangles[:0]), (point, np.zeros(3), triangles),
                        (pose, pose + [1e-5, 0., 0.], triangles)):
        actual = surfaces._triangle_distances(a, b, faces, with_points=with_points)
        with monkeypatch.context() as reference:
            reference.setattr(reference_paths, 'REFERENCE_PATHS', active | {selector})
            expected = surfaces._triangle_distances(a, b, faces, with_points=with_points)
        for candidate, original in zip(actual, expected, strict=True):
            assert candidate.tobytes() == original.tobytes()


def test_native_point_triangle_has_checked_fallback_and_preserves_features(monkeypatch):
    from resectionlab import reference_paths, surgical_world_state as world

    native = world.native_module()
    if getattr(native, 'point_triangles', None) is None:
        pytest.skip('world extension was built without point–triangle support')
    active = reference_paths.REFERENCE_PATHS - {world.POINT_TRIANGLES, world.NATIVE, world.RESIDENT,
                                               'fields', 'point-triangle-contact'}
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', active)
    point = np.array([0., -0., 0.])
    rng = np.random.default_rng(81)
    triangles = rng.normal(size=(137, 3, 3)) * 30
    triangles[::13, 2] = triangles[::13, 1]
    triangles[0] = 0.
    triangles[1] = [[0., -0., 0.], [1., 0., 0.], [0., 1., -0.]]
    triangles[2] = triangles[1] * 1e-150
    result = world.point_triangle_contact(point, triangles, True)
    assert result is not None
    assert world.point_triangle_contact(point, triangles[::2], True) is None
    assert world.point_triangle_contact(point, np.full((1, 3, 3), 1e15), True) is None
    assert world.point_triangle_contact(np.array([np.nan, 0., 0.]), triangles, True) is None
    with monkeypatch.context() as reference:
        reference.setattr(reference_paths, 'REFERENCE_PATHS', active | {world.POINT_TRIANGLES})
        assert world.point_triangle_contact(point, triangles, True) is None
        expected = surfaces._triangle_distances(point, point, triangles, with_points=True)
    actual = surfaces._triangle_distances(point, point.copy(), triangles, with_points=True)
    for direct, candidate, original in zip(result, actual, expected, strict=True):
        assert direct.tobytes() == candidate.tobytes() == original.tobytes()


@pytest.mark.parametrize('with_points', [False, True])
def test_native_wall_empty_face_search_still_checks_for_an_interior_axis(with_points):
    engine = _fixture(guarded=True, vertex_transport=True)
    frame, = rods._accepted_frames(engine, rods.definitions(engine))
    wall, _, _, _, extent, _ = frame
    inside = np.array([6.8, 6., 6.])
    outside = np.array([6.8, 6., 2.])
    for point in (inside, outside):
        assert not len(surfaces._candidates(wall.tree, point, point, 0., wall.triangle_extent + extent))

    interior = surfaces.contact_features(engine, frame, inside, inside, 0., with_points=with_points)
    assert interior[0].shape == (1, 3) and interior[1].tolist() == [0.]
    if with_points:
        np.testing.assert_array_equal(interior[4][0], inside - interior[2][0])
    empty = surfaces.contact_features(engine, frame, outside, outside, 0., with_points=with_points)
    assert all(len(value) == 0 for value in empty)
