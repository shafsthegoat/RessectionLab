"""Analytic controls for embedded vessel rods coupled to a Hex8 host (embeddedVesselRevision 1)."""
import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab import surgical_embedded_vessels as ev
from resectionlab import surgical_tissue_mechanics_v3 as hex_model


def host_block(counts=(10, 4, 4), h=2., mu=6e-4, nu=.48):
    counts = np.asarray(counts)
    ijk = np.indices(counts + 1).reshape(3, -1).T
    nodes = ijk * h
    index = np.full(counts + 1, -1)
    index[tuple(ijk.T)] = np.arange(len(ijk))
    e_ijk = np.indices(counts).reshape(3, -1).T
    elements = index[tuple((e_ijk[:, None, :] + hex_model.CORNERS[None]).reshape(-1, 3).T)].reshape(-1, 8)
    ref = hex_model.reference_element(np.eye(3) * h)
    e = len(elements)
    model = hex_model.GridModel(ref, nodes, elements, np.full(e, mu), np.full(e, hex_model.lame_to_bulk(mu, nu)))
    return model, counts, h


def embed(model, counts, h, points):
    e_ijk = np.clip(np.floor(points / h).astype(int), 0, counts - 1)
    flat = np.ravel_multi_index(e_ijk.T, counts)
    t = points / h - e_ijk
    return model.elements[flat], hex_model._corner_weights(t)


def straight_rod(start, end, spacing=.5, radius=.5, modulus=.65, prestretch=1.12):
    count = int(round(np.linalg.norm(np.subtract(end, start)) / spacing)) + 1
    rest = np.linspace(start, end, count)
    ea, ei = ev.section_rigidity(radius, .15, modulus)
    return ev.Rod(rest, ea, ei, prestretch)


def curved_rod(centre, radius_mm=4., arc=1.6, count=26, modulus=.65, prestretch=1.12):
    angles = np.linspace(-arc / 2, arc / 2, count)
    rest = np.asarray(centre) + radius_mm * np.column_stack([np.sin(angles), 1 - np.cos(angles), .3 * angles])
    ea, ei = ev.section_rigidity(.5, .15, modulus)
    return ev.Rod(rest, ea, ei, prestretch)


def tie_set(model, counts, h, rod, fraction=None, per_mm=ev.LAW['tieNPerMmPerMm']):
    nodes, weights = embed(model, counts, h, rod.rest)
    stiffness = per_mm * rod.tributary * (1. if fraction is None else fraction)
    return ev.Ties(nodes, weights, stiffness, model.n)


def test_rod_gradients_match_finite_differences():
    rod = curved_rod([5., 3., 3.])
    rng = np.random.default_rng(3)
    x = rod.rest + .05 * rng.standard_normal(rod.rest.shape)
    energy, grad, _, _ = rod.internal(x)
    for node, axis in [(0, 0), (5, 1), (12, 2), (25, 0)]:
        step = np.zeros_like(x); step[node, axis] = 1e-6
        numeric = (rod.internal(x + step)[0] - rod.internal(x - step)[0]) / 2e-6
        assert numeric == pytest.approx(grad[node, axis], rel=1e-6, abs=1e-10)


def test_embedded_rod_in_homogeneous_host_strain_takes_exactly_the_host_strain():
    model, counts, h = host_block()
    rod = straight_rod([1.3, 3.7, 4.1], [18.7, 4.6, 3.9])
    ties = tie_set(model, counts, h, rod)
    gradient = np.array([[.03, .01, -.004], [.002, -.01, .003], [-.006, .004, .008]])
    prescribed = model.nodes @ gradient.T
    anchored = np.zeros(rod.m, bool); anchored[[0, -1]] = True
    support = ev.in_situ_support(rod)
    out = ev.solve_static(rod, ties, host_matrix=model.assemble(model.mu, model.kappa), host_fixed=np.ones(model.n, bool),
                          host_prescribed=prescribed, anchored=anchored, anchor_displacement=rod.rest @ gradient.T,
                          support=support)
    np.testing.assert_allclose(out['d'], rod.rest @ gradient.T, atol=1e-12)
    axis = (rod.rest[-1] - rod.rest[0]) / np.linalg.norm(rod.rest[-1] - rod.rest[0])
    host_stretch = np.linalg.norm((np.eye(3) + gradient) @ axis)
    np.testing.assert_allclose(rod.stretch(out['x']) / rod.prestretch, host_stretch, rtol=1e-12)
    assert np.abs(out['tieForces']).max() < 1e-12


def test_tie_forces_sum_to_the_rod_axial_load():
    model, counts, h = host_block()
    # Along a principal axis of the host strain, so the rod stays straight and carries no bending shear.
    rod = straight_rod([1.3, 3.7, 4.1], [18.7, 3.7, 4.1])
    ties = tie_set(model, counts, h, rod)
    gradient = np.diag([.02, -.01, -.01])
    out = ev.solve_static(rod, ties, host_matrix=model.assemble(model.mu, model.kappa), host_fixed=np.ones(model.n, bool),
                          host_prescribed=model.nodes @ gradient.T, support=ev.in_situ_support(rod))
    x = out['x']
    tension = rod.tension(x) - rod.tension(rod.rest)  # incremental load carried through the ties
    direction = np.diff(x, axis=0); direction /= np.linalg.norm(direction, axis=1)[:, None]
    full = rod.tension(x)[:, None] * direction
    cumulative = np.cumsum(out['tieForces'], axis=0)[:-1] + np.cumsum(ev.in_situ_support(rod), axis=0)[:-1]
    np.testing.assert_allclose(cumulative, -full, atol=1e-9 * np.abs(rod.tension(x)).max())
    assert np.abs(tension).max() > 1e-3  # the host strain really loads the rod
    np.testing.assert_allclose(out['tieForces'].sum(axis=0), 0., atol=1e-9)


def test_rigid_rotation_gives_zero_tie_force_and_zero_net_moment():
    model, counts, h = host_block()
    rod = curved_rod([10., 1.5, 3.])
    ties = tie_set(model, counts, h, rod)
    support = ev.in_situ_support(rod)
    assert np.abs(support).max() > 1e-4  # a curved pre-stretched vessel needs lateral support in situ
    q = Rotation.from_rotvec([.4, -.3, .7]).as_matrix()
    shift = np.array([1., -2., .5])
    prescribed = model.nodes @ q.T + shift - model.nodes
    out = ev.solve_static(rod, ties, host_matrix=model.assemble(model.mu, model.kappa), host_fixed=np.ones(model.n, bool),
                          host_prescribed=prescribed, support=support,
                          support_rotation=np.broadcast_to(q, (rod.m, 3, 3)),
                          d0=rod.rest @ q.T + shift - rod.rest + .01)
    np.testing.assert_allclose(out['x'], rod.rest @ q.T + shift, atol=1e-10)
    assert np.abs(out['tieForces']).max() < 1e-10
    assert np.abs(ev.rod_moment(out['x'], out['tieForces'])).max() < 1e-10


def tensioned_beam_deflection(load, span, tension, ei):
    k = math.sqrt(tension / ei)
    return load / (2 * tension * k) * (k * span / 2 - math.tanh(k * span / 2))


@pytest.mark.parametrize('modulus,prestretch', [(.65, 1.12), (.65, 1.01), (.16, 1.05)])
def test_unsupported_span_under_transverse_load_matches_the_tensioned_beam_formula(modulus, prestretch):
    rod = straight_rod([0., 0., 0.], [20., 0., 0.], modulus=modulus, prestretch=prestretch)
    ties = ev.Ties(np.zeros((rod.m, 8), int), np.full((rod.m, 8), 1 / 8), np.zeros(rod.m), 1)
    anchored = np.zeros(rod.m, bool); anchored[[0, -1]] = True
    load = np.zeros((rod.m, 3)); mid = rod.m // 2
    tension = float(rod.tension(rod.rest)[0])
    ei = float(rod.hinge_ei[0])
    expected_per_newton = tensioned_beam_deflection(1., 20., tension, ei)
    load[mid, 1] = 1e-3 / expected_per_newton  # about 1 um of sag: the linear regime of the formula
    out = ev.solve_static(rod, ties, host_matrix=np.zeros((3, 3)), host_fixed=np.ones(1, bool), anchored=anchored,
                          rod_load=load)
    expected = tensioned_beam_deflection(load[mid, 1], 20., tension, ei)
    assert out['d'][mid, 1] == pytest.approx(expected, rel=.01)


def test_monolithic_reciprocity_and_global_equilibrium():
    model, counts, h = host_block()
    rod = straight_rod([1., 4.1, 6.3], [19., 3.9, 6.1])
    ties = tie_set(model, counts, h, rod)
    k_host = model.assemble(model.mu, model.kappa)
    fixed = model.nodes[:, 2] == 0.
    load = np.zeros((model.n, 3))
    top = np.flatnonzero(model.nodes[:, 2] == model.nodes[:, 2].max())
    load[top, 0] = 2e-5  # shear the block along the vessel
    out = ev.solve_static(rod, ties, host_matrix=k_host, host_load=load, host_fixed=fixed, support=ev.in_situ_support(rod))
    bare = ev.solve_static(rod, ev.Ties(ties.host_nodes, ties.weights, 0 * ties.stiffness, model.n), host_matrix=k_host,
                           host_load=load, host_fixed=fixed, anchored=np.ones(rod.m, bool))
    host_from_ties = ties.host_load(out['tieForces'])
    np.testing.assert_allclose(host_from_ties.sum(axis=0), -out['tieForces'].sum(axis=0), atol=1e-15)
    # Free host nodes: elastic force = applied load + reciprocal tie load.
    elastic = (k_host @ out['u'].ravel()).reshape(-1, 3)
    np.testing.assert_allclose(elastic[~fixed], load[~fixed] + host_from_ties[~fixed], atol=1e-10)
    # The vessel resists the shear along its axis: the coupled block moves less.
    assert out['u'][top, 0].mean() < .99 * bare['u'][top, 0].mean()
    assert np.abs(out['tieForces']).max() > 1e-5


def test_support_loss_releases_the_span_and_in_situ_state_is_at_rest():
    model, counts, h = host_block()
    rod = curved_rod([10., 1.5, 3.])
    support = ev.in_situ_support(rod)
    k_host = model.assemble(model.mu, model.kappa)
    fixed = np.zeros(model.n, bool); fixed[(model.nodes[:, 0] == 0) | (model.nodes[:, 0] == model.nodes[:, 0].max())] = True
    anchored = np.zeros(rod.m, bool); anchored[[0, -1]] = True
    rest = ev.solve_static(rod, tie_set(model, counts, h, rod), host_matrix=k_host, host_fixed=fixed,
                           anchored=anchored, support=support)
    assert np.abs(rest['d']).max() < 1e-12 and np.abs(rest['u']).max() < 1e-12
    fraction = np.ones(rod.m); fraction[9:17] = 0.
    out = ev.solve_static(rod, tie_set(model, counts, h, rod, fraction), host_matrix=k_host, host_fixed=fixed,
                          anchored=anchored, support=support, support_fraction=fraction)
    moved = np.linalg.norm(out['d'], axis=1)
    assert moved[9:17].max() > 3 * moved[:5].max()
    assert moved[9:17].max() > .1  # the pre-tensioned curved span pulls toward its chord, dragging the soft host


# --------------------------------------------------------------------------- engine coupling (generated scene)

import json

from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab import surgical_vascular_graph as graph
from resectionlab import surgical_vessel_bleeding as bleeding
from resectionlab import surgical_vessel_lumen as lumen
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile
from resectionlab.surgical_scene import SurgicalScene
from scripts.prepare_host_vessel_lumens import RESEARCH_GRADIENT, assumed_hydraulics

Q = [0., 0., 0., 1.]


def pose(position):
    return {'position': [float(v) for v in position], 'quaternion': Q}


def vessel_scene():
    from resectionlab import surgical_suction_traction as st
    labels = np.zeros((24, 20, 16), np.uint16)
    labels[:, :, 8:] = 1
    labels[1:23, 12, 10] = 3
    regions = [{'id': 1, 'name': 'Cerebral cortex', 'material': 'soft_tissue'},
               {'id': 3, 'name': 'Vessel (generated)', 'material': 'vessel'}]
    shape = labels.shape

    def cell(x):
        return int(np.ravel_multi_index((x, 12, 10), shape))

    wall = list(range(1, 23))
    row = {'id': 'path-0', 'sourcePathIndex': 0, 'pointsRasMm': [[float(x), 12., 10.] for x in (1, 6, 12, 17, 22)],
           'lumenRadiiMm': [.45] * 5, 'wallThicknessMm': .15, 'kind': 'unknown',
           'wallOwnerCells': [cell(x) for x in wall], 'sourceCells': [cell(x) for x in (1, 6, 12, 17, 22)],
           'flowEdgeId': None, 'hydraulicArcMm': None}
    properties = {'tissuePhysicsV2': default_profile(), st.PROPERTY: {'schema': st.SCHEMA}}
    base = SurgicalScene(labels, np.eye(4), regions, {'caseId': 'generated-embedded-vessel'}, properties)
    properties[graph.PROPERTY] = assumed_hydraulics(base, row, [cell(12), cell(13)], [6., 15.], RESEARCH_GRADIENT)
    properties[lumen.PROPERTY] = {'schema': lumen.SCHEMA,
        'source': {'assetSha256': '1' * 64, 'centrelineSha256': '2' * 64, 'calibreBasis': 'Generated round conduit',
                   'wallBasis': 'Generated wall test thickness'},
        'coverage': {'sourcePaths': 1, 'boundPaths': 1, 'excludedPaths': 0}, 'segments': [row]}
    return SurgicalScene(labels, np.eye(4), regions, base.source, properties)


def declare(engine, *, embedded=True, half_width=6.):
    action = {'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2, 'worldClockHz': 40,
              'tissueMechanics': hex4.default_declaration((12., 12., 10.), half_width_mm=half_width, cells_per_element=2)}
    result = engine.step(action)
    assert result['status'] == 'accepted', result['reason']
    if embedded:
        result = engine.step({'slot': 'left', 'operation': 'configure',
                              'embeddedVessels': ev.default_declaration(['path-0'])})
        assert result['status'] == 'accepted', result['reason']
    return result


def grip_and_pull(dz):
    return [{'slot': 'right', 'operation': 'exchange', 'instrument': 'frazier_suction', 'duration': .1},
            {'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': pose([12, 14, 3])},
            {'slot': 'right', 'operation': 'activate', 'duration': .1},
            {'slot': 'right', 'operation': 'move', 'duration': .5, 'pose': pose([12, 14, 6.6])},
            {'slot': 'right', 'operation': 'move', 'duration': .5, 'pose': pose([12, 14, 6.6 - dz])}]


def run(engine, actions):
    results = [engine.step(a) for a in actions]
    assert all(r['status'] == 'accepted' for r in results), [r.get('reason') for r in results]
    return results


def test_embedded_vessel_declaration_is_opt_in_and_requires_revision4():
    engine = SurgicalEngine(vessel_scene())
    result = engine.step({'slot': 'left', 'operation': 'configure', 'embeddedVessels': ev.default_declaration(['path-0'])})
    assert result['status'] == 'rejected' and 'REVISION_4' in result['reason']
    declare(engine, embedded=False)
    bad = engine.step({'slot': 'left', 'operation': 'configure', 'embeddedVessels': ev.default_declaration(['nope'])})
    assert bad['status'] == 'rejected'
    result = engine.step({'slot': 'left', 'operation': 'configure', 'embeddedVessels': ev.default_declaration(['path-0'])})
    event, = [e for e in result['events'] if e['kind'] == 'embedded_vessels_enabled']
    assert event['paths']['path-0']['nodes'] > 20


def test_embedded_vessel_moves_with_tissue_carries_tension_and_replays():
    engine = SurgicalEngine(vessel_scene())
    declare(engine)
    run(engine, grip_and_pull(.5))
    tick = engine.state[ev.FIELD]['lastTick']['path-0']
    assert tick['tiedNodes'] > 10 and tick['maxTieForceN'] > 0.
    assert tick['maxDisplacementMm'] > 1e-3
    view = lumen.view(engine)['segments'][0]
    moved = np.linalg.norm(np.subtract(view['pointsRasMm'], engine.scene._vessel_lumen_sections[0].points), axis=1)
    assert moved.max() > 1e-3  # the lumen geometry reads the rod nodes
    identity = engine.state_id
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == identity
    replayed = SurgicalEngine(engine.scene)
    run(replayed, engine.actions)
    assert replayed.state_id == identity


def test_removed_host_releases_ties_and_a_breach_reaches_flow_and_blood():
    engine = SurgicalEngine(vessel_scene())
    declare(engine)
    run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .1}])
    assert engine.state[ev.FIELD]['lastTick']['path-0']['unsupportedNodes'] == 0
    shape = engine.scene.shape
    host = [int(np.ravel_multi_index((x, y, z), shape)) for x in range(8, 16) for y in range(10, 15)
            for z in range(8, 13) if engine.scene.labels[x, y, z] == 1]
    engine.state['removed'] = sorted(set(engine.state['removed']) | set(host))
    run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .1}])
    tick = engine.state[ev.FIELD]['lastTick']['path-0']
    assert tick['unsupportedNodes'] >= 10 and tick['tiedNodes'] > 0
    flow_before = engine.state['vascularGraphV1']['edgeFlowMm3PerSecond']['path-0']
    geometry = ev._geometry(engine)['path-0']
    x = geometry.rod.rest + np.asarray(engine.state[ev.FIELD]['paths']['path-0']['displacement'])
    opened = ev._lateral_breach(engine, geometry.section, 10.5, x, geometry, 19, None)
    assert opened['flowStatus'] == 'assumed-research'
    assert 'path-0' in engine.state[lumen.PROPERTY]['lateralBreaches']
    run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .5}])
    port = engine.state['vascularGraphV1']['ports']['vascular:path-0:lateral']
    assert port['generatedMm3'] > 0.
    assert engine.state['vascularGraphV1']['edgeFlowMm3PerSecond']['path-0'] != flow_before
    source = next(s for s in engine.state['sources'] if s['id'] == 'vascular:path-0:lateral')
    assert source['emittedMm3'] > 0.


def test_capsule_box_filter_preserves_every_ordered_rod_contact_bit():
    from types import SimpleNamespace

    rng = np.random.default_rng(20261212)
    emitted = 0
    for n in range(500):
        rod = np.cumsum(rng.normal(0., .5, (20 + n % 41, 3)), axis=0)
        outer = rng.uniform(.05, .7, len(rod))
        capsules = []
        for i in range(30):
            a = rod[rng.integers(len(rod))] + rng.uniform(-2., 2., 3)
            b = a + rng.normal(0., .7, 3)
            radius = float(rng.uniform(.1, .8))
            if i % 4 == 0:
                # Candidate just beyond a separated axis, including the roundoff margin.
                a[0] = b[0] = rod[:, 0].max() + radius + outer.max() + (i - 12) * 1e-7
            capsules.append(('left' if i < 15 else 'right', a, b, radius, str(i)))
        if n % 10 == 0:
            rod[0, 0] = np.nan
        if n % 9 == 0:
            capsules[-1][1][0] = np.inf
        geometry = SimpleNamespace(outer=outer)
        with np.errstate(invalid='ignore'):
            original = ev._contacts(None, geometry, rod, capsules)
            filtered = ev._contacts(None, geometry, rod, capsules, ev._capsule_boxes(capsules))
        assert len(original) == len(filtered)
        emitted += len(original)
        for a, b in zip(original, filtered):
            assert a[:2] == b[:2]
            assert np.array([a[2], *a[3], a[4]], dtype=np.float64).tobytes() == \
                np.array([b[2], *b[3], b[4]], dtype=np.float64).tobytes()
    assert emitted > 0

    # A nearly touching pair exercises the rounding margin with the outer radius attained on the closest rod.
    rod = np.array([[0., 0., 0.], [0., 1., 0.]])
    geometry = SimpleNamespace(outer=np.ones(2))
    a, b = rod + [1.2 - 1e-10, 0., 0.]
    capsule = [('right', a, b, .2, 'working')]
    reference = ev._contacts(None, geometry, rod, capsule)
    filtered = ev._contacts(None, geometry, rod, capsule, ev._capsule_boxes(capsule))
    assert reference and len(filtered) == len(reference)
    assert filtered[0][4] == reference[0][4]
