"""Generated controls for the opt-in local hex mechanics and its engine coupling."""
import json
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab import reference_paths, surgical_bridge, surgical_removal_field as removal
from resectionlab import surgical_tissue_mechanics_v3 as hex_model
from resectionlab import surgical_view_delta as view_delta
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile
from tests.test_surgical_removal_field import block, episode_actions
from tests.test_surgical_suction_traction import engage, pull, scene


def act(engine, op, *, hand='left', point=None, duration=.1, permitted_stop=None, **fields):
    action = {'slot': hand, 'operation': op, 'duration': duration, **fields}
    if point is not None:
        action['pose'] = {'position': list(point), 'quaternion': [0., 0., 0., 1.]}
    result = engine.step(action)
    assert (result['status'] == 'accepted'
            or result['status'] == 'partial' and result['reasonCode'] == permitted_stop), result['reason']
    return result


def declare(engine, center=(14., 14., 8.), *, half_width=4., cells=1, **fields):
    return act(engine, 'configure', clockRevision=1, steppingRevision=2, worldClockHz=20,
               tissueMechanics=hex_model.default_declaration(center, half_width_mm=half_width, cells_per_element=cells),
               **fields)


def test_oblique_hex_affine_gradient_and_rigid_rotation():
    edges = np.array([[1., .25, .4], [.4, 2.5, 0.], [.1, .2, 3.]])
    ref = hex_model.reference_element(edges)
    rest = hex_model.CORNERS @ edges.T
    gradient = np.array([[.1, .02, .03], [.03, -.025, .01], [.03, .02, -.02]])
    for g in ref['gauss']:
        np.testing.assert_allclose((rest @ gradient.T).T @ g, gradient, atol=1e-15)
    model = hex_model.GridModel(ref, rest, [list(range(8))], [.001], [.025])
    rotation = Rotation.from_rotvec([.3, -.5, .25]).as_matrix()
    u = (rest @ rotation.T + [2., 1., -4.] - rest).ravel()
    fit = model.rotations(u)
    np.testing.assert_allclose(fit[0], rotation, atol=1e-15)
    assert model.energy(u, fit, model.mu, model.kappa) == pytest.approx(0., abs=1e-26)
    u = (.02 * rest).ravel()
    energy = model.energy(u, np.eye(3)[None, :, :], model.mu, model.kappa)
    assert energy == pytest.approx(.5 * model.kappa[0] * .06 ** 2 * ref['volume'])


def _admit_gradient(gradient):
    # This affine control makes the Gauss contraction reproduce the input.
    model = SimpleNamespace(elements=np.arange(3)[None], ref={'gauss': np.eye(3)[None]})
    data = {'interpolation': np.eye(3)}
    old = np.zeros(9)
    proposed = (gradient - np.eye(3)).T.ravel()
    return hex_model._admissible(None, {'material': hex_model._LAW}, model, data, old, proposed)


def test_hex_strain_certificate_still_runs_obstacle_guard(monkeypatch):
    gradient = np.eye(3) + np.diag([.01, -.01, .01])
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS',
                        reference_paths.REFERENCE_PATHS - {'hex-admissible-strain'})
    certificate = hex_model._certifies_local_strain
    calls, certified = [], []

    def observe(*args):
        result = certificate(*args)
        certified.append(bool(result))
        return result

    def obstacle(engine, data, old, proposed):
        calls.append((old, proposed))
        return True

    monkeypatch.setattr(hex_model, '_certifies_local_strain', observe)
    monkeypatch.setattr(hex_model, '_crosses_obstacle', obstacle)
    assert not _admit_gradient(gradient)
    assert certified == [True] and len(calls) == 1
    np.testing.assert_array_equal(calls[0][0], np.zeros((3, 3)))
    np.testing.assert_array_equal(calls[0][1], (gradient - np.eye(3)).T)


def test_hex_strain_falls_back_at_limits_and_for_loaded_or_inverted_elements(monkeypatch):
    monkeypatch.setattr(hex_model, '_crosses_obstacle', lambda *args: False)
    admissible_load = np.diag([1.19, .91, 1.])
    excessive_strain = np.diag([1.35, 1. / 1.35, 1.])
    inverted = np.diag([-1., 1., 1.])
    boundary = []
    for limit in (.75, 1.25, 1.3):
        for value in (np.nextafter(limit, -np.inf), limit, np.nextafter(limit, np.inf)):
            boundary.append(np.diag([value, 1. / value if limit == 1.3 else 1., 1.]))
    rotation = Rotation.from_rotvec([0., .6, 0.]).as_matrix()
    for gradient in [admissible_load, excessive_strain, inverted, rotation, *boundary]:
        assert not hex_model._certifies_local_strain(gradient - np.eye(3), .75, 1.25, .3)
        actual = _admit_gradient(gradient)
        with monkeypatch.context() as reference:
            reference.setattr(reference_paths, 'REFERENCE_PATHS',
                              reference_paths.REFERENCE_PATHS | {'hex-admissible-strain'})
            assert actual == _admit_gradient(gradient)
    assert _admit_gradient(admissible_load)
    assert _admit_gradient(rotation)
    assert not _admit_gradient(excessive_strain)
    assert not _admit_gradient(inverted)


@pytest.mark.parametrize('name', ['det', 'svd'])
def test_hex_strain_keeps_replaced_numerical_checks_in_guard(name, monkeypatch):
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS',
                        reference_paths.REFERENCE_PATHS - {'hex-admissible-strain'})
    original = getattr(np.linalg, name)
    calls = []

    def recorded(*args, **kwargs):
        calls.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(np.linalg, name, recorded)
    monkeypatch.setattr(hex_model, '_crosses_obstacle', lambda *args: False)
    assert _admit_gradient(np.eye(3))
    assert len(calls) == 1


def test_maxwell_branch_relaxes_the_reaction_force_between_its_elastic_limits():
    # Uniaxial step compression of one free-sided element: symmetry planes x=0, y=0, z=0,
    # top face prescribed. The reaction must start at the instantaneous (mu + mu1) elastic
    # value, decay monotonically with the world period and settle at the equilibrium value.
    ref = hex_model.reference_element(np.eye(3))
    rest = hex_model.CORNERS.astype(float)
    fixed = np.zeros((8, 3), bool)
    fixed[:, 0] = rest[:, 0] == 0.; fixed[:, 1] = rest[:, 1] == 0.; fixed[:, 2] = True
    top = rest[:, 2] == 1.
    u0 = np.zeros((8, 3)); u0[top, 2] = -.01
    u0 = u0.ravel()
    eye = np.eye(3)[None, :, :]
    mu, mu1, kappa = .001, .0005, .025

    def elastic_reaction(shear):
        model = hex_model.GridModel(ref, rest, [list(range(8))], [shear], [kappa], fixed=fixed)
        u, _, _ = hex_model.Solver(model).solve(eye, model.mu, model.kappa, np.zeros(24), u0)
        return model.apply(u, eye, model.mu, model.kappa).reshape(8, 3)[top, 2].sum()

    instantaneous, relaxed = elastic_reaction(mu + mu1), elastic_reaction(mu)
    model = hex_model.GridModel(ref, rest, [list(range(8))], [mu], [kappa], [mu1], .25, fixed)
    solver = hex_model.Solver(model)
    u, z, forces = u0.copy(), np.zeros((1, 8, 3)), []
    for h in [1e-6] + [.05] * 80:
        gamma = .25 / (.25 + h)
        load = gamma * model.memory_load(z, eye)
        u, z, _ = hex_model.step(model, solver, u, z, np.zeros(24), h, rot=eye)
        coefficient, _ = model.coefficients(gamma)
        forces.append((model.apply(u, eye, coefficient, model.kappa) - load).reshape(8, 3)[top, 2].sum())
    # Uniaxial stress on a unit cube: force = E * strain, E = 9 K G / (3 K + G).
    np.testing.assert_allclose([instantaneous, relaxed],
                               [-.01 * 9 * kappa * g / (3 * kappa + g) for g in (mu + mu1, mu)], rtol=1e-9)
    np.testing.assert_allclose(forces[0], instantaneous, rtol=1e-4)
    np.testing.assert_allclose(forces[-1], relaxed, rtol=1e-4)
    assert np.all(np.diff(forces) > 0.)


def test_subcell_faces_separate_even_if_both_source_owners_survive():
    fraction = np.ones((2, 1, 1))
    offsets = {10: (0, 0, 0), 11: (1, 0, 0)}
    assert hex_model._connected_faces(fraction, (), (), offsets, 2)[0].item()
    # Opposing halves have no common y-coordinate on the shared x-face.
    holes = ((10, (0b00110011,)), (11, (0b11001100,)))
    assert not hex_model._connected_faces(fraction, holes, (), offsets, 2)[0].item()


def test_declaration_is_opt_in_bounded_and_atomic():
    engine = SurgicalEngine(scene())
    payload = hex_model.default_declaration([14., 14., 8.])
    before = engine.state_id
    refused = engine.step({'slot': 'left', 'operation': 'configure', 'tissueMechanics': payload})
    assert refused['reasonCode'] == 'TISSUE_MECHANICS_REQUIRES_STEPPING_REVISION_2'
    assert engine.state_id == before
    with_clock = {'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2}
    for value, reason in (({**payload, 'revision': 3.}, 'INVALID_TISSUE_MECHANICS_DECLARATION'),
                          ({**payload, 'centerRasMm': [100., 100., 100.]}, 'TISSUE_MECHANICS_CENTER_OUTSIDE_SOURCE'),
                          ({**payload, 'centerRasMm': [14., 14., 0.], 'halfWidthMm': 2.},
                           'TISSUE_MECHANICS_DOMAIN_HAS_NO_RETAINED_TISSUE'),
                          ({**payload, 'halfWidthMm': 20.}, 'TISSUE_MECHANICS_DOMAIN_TOO_LARGE')):
        refused = engine.step({**with_clock, 'tissueMechanics': value})
        assert refused['reasonCode'] == reason
        assert engine.state_id == before
    act(engine, 'configure', clockRevision=1, steppingRevision=2)
    assert hex_model.FIELD not in engine.state and hex_model.FIELD not in engine.metrics()
    assert engine.view()['physics']['brain']['model'] != hex_model.FIELD
    engine.state['deformationModel']['velocities']['1'] = [0., .1, 0.]
    before = engine.state_id
    refused = engine.step({'slot': 'left', 'operation': 'configure', 'tissueMechanics': payload})
    assert refused['reasonCode'] == 'TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE'
    assert engine.state_id == before


def test_cut_transport_declaration_replays_and_leaves_default_view_unchanged():
    engine = block(extra={'tissuePhysicsV2': default_profile()})
    declaration = hex_model.default_declaration([12., 12., 12.], half_width_mm=4.)
    configure = {'slot': 'left', 'operation': 'configure', 'clockRevision': 1,
                 'steppingRevision': 2, 'worldClockHz': 20}
    transport = {**declaration, 'cutBoundaryRevision': 1}
    missing_field = engine.step({**configure, 'tissueMechanics': transport})
    assert missing_field['reasonCode'] == 'CUT_BOUNDARY_TRANSPORT_REQUIRES_REMOVAL_FIELD'
    legacy = engine.fork()
    act(legacy, 'configure', clockRevision=1, steppingRevision=2, tissueMechanics=declaration)
    assert hex_model.CUT_BOUNDARY_FIELD not in legacy.view()
    invalid = engine.step({**configure, 'tissueMechanics': {**transport, 'cutBoundaryRevision': True},
                           'removalField': removal.default_declaration()})
    assert invalid['reasonCode'] == 'INVALID_CUT_BOUNDARY_TRANSPORT_REVISION'
    assert removal.state(engine) is None
    act(engine, 'configure', clockRevision=1, steppingRevision=2, worldClockHz=20, tissueMechanics=transport,
        removalField=removal.default_declaration())
    rest = engine.fork()
    rest_view = rest.view(include_history=False)
    base = view_delta.Base('t', 'case', 'episode', rest, None,
                           {k: v for k, v in rest_view.items() if k not in ('history', 'observations')},
                           list(rest.state['observations']), [], 0, {})
    act(engine, 'position', position={'preset': 'left_lateral'})
    name = hex_model.CUT_BOUNDARY_FIELD
    packet = engine.view()[name]
    assert packet['sceneId'] == engine.scene.identity and packet['schema'] == hex_model.CUT_BOUNDARY_SCHEMA
    assert packet['motionBoundMm'] > 0.
    assert all(len(offsets) == 24 for _, offsets in packet['elements'])
    assert packet['owners'] == sorted(packet['owners'])
    _, _, sent, delta = view_delta.build_view(base, engine, state_id=engine.state_id,
                                            display=surgical_bridge._with_display_fields)
    assert name in delta['changed']
    patched = delta.get('patches', {}).get(name)
    resulting = view_delta.apply_patch(rest_view[name], patched) if patched is not None else sent[name]
    assert resulting == packet
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == engine.state_id
    assert restored.view()[hex_model.CUT_BOUNDARY_FIELD] == packet


def test_cut_transport_refuses_to_reinterpret_an_existing_subcell_cut():
    engine = block(field=removal.default_declaration(), extra={'tissuePhysicsV2': default_profile()})
    for action in episode_actions():
        engine.step(action)
    assert removal.state(engine)['removedSubSamples'] > 0
    act(engine, 'withdraw', point=(12., 12., 8.), duration=.5)
    before = engine.state_id
    declaration = hex_model.default_declaration([12., 12., 12.], cut_boundary_revision=1)
    refused = engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1,
                           'steppingRevision': 2, 'tissueMechanics': declaration})
    assert refused['reasonCode'] == 'CUT_BOUNDARY_TRANSPORT_REQUIRES_UNCARVED_REMOVAL_FIELD'
    assert engine.state_id == before


def test_cut_transport_samples_shared_scenario_at_separate_local_hex_sides():
    shape = (8, 8, 8)
    affine = np.eye(4)
    affine[:3, :3] = Rotation.from_rotvec([.2, -.1, .3]).as_matrix() * [1., 1.5, 2.]
    affine[:3, 3] = [5., -4., 1.]
    scene = SimpleNamespace(affine=affine, shape=shape)
    nodes = np.ones((2, 1, 1))
    cut = (np.zeros((1, 1, 1), dtype=bool), np.zeros((2, 0, 1), dtype=bool),
           np.zeros((2, 1, 0), dtype=bool))
    model, data = hex_model.build_domain(scene, [2, 2, 2], [2, 1, 1], 1, cell_mu=nodes,
        cell_kappa=nodes, cell_mu1=nodes, rigid=np.zeros_like(nodes, dtype=bool),
        tau=.25, face_links=cut, clamp_box=False)
    ids = np.ravel_multi_index([[2, 3], [2, 2], [2, 2]], shape)
    data.update(cells=ids, indices=np.array([[2, 2, 2], [3, 2, 2]]), elementIds=['0', '1'])
    offsets = np.zeros((model.n, 3))
    offsets[model.elements[0], 1] = .16
    offsets[model.elements[1], 1] = -.1

    def scenario(cells):
        indices = np.column_stack(np.unravel_index(cells, shape))
        return indices * [.1, .02, -.03]

    transport = hex_model.CutBoundaryTransport(scene, model, data, offsets,
                                               SimpleNamespace(displacement_mm=scenario))
    rest = [2.5, 2.1, 2.2]
    world, supported = transport.points_ras([*ids, ids[0], -1], [rest, rest, [3., 2., 2.], rest])
    assert supported.tolist() == [True, True, False, False]
    expected = affine[:3, :3] @ rest + affine[:3, 3] + np.asarray(rest) * [.1, .02, -.03]
    np.testing.assert_allclose(world[:2], expected + [[0., .16, 0.], [0., -.1, 0.]])
    assert np.linalg.norm(world[0] - (affine[:3, :3] @ rest + affine[:3, 3])) <= transport.motion_bound_mm


def test_suction_traction_release_preview_and_cold_replay():
    engine = SurgicalEngine(scene())
    config = declare(engine)
    assert config['events'][-1]['retainedElements'] == 256
    assert hex_model.FIELD not in config['metrics']
    for action in engage():
        result = engine.step(action)
        assert result['status'] == 'accepted', result['reason']
    before = engine.state_id
    peak = engine.metrics()['brainMaxDisplacementMm']
    assert peak > .1
    assert engine.state[hex_model.FIELD]['history']
    reaction, = [row for row in result['events'] if row['kind'] == 'tissue_reaction_estimate']
    assert reaction['magnitudeN'] > 0.
    from resectionlab.surgical_operator_observation import project
    assert project(engine, before)['suctionGrip']['left'] == {'engaged': True}
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == before
    action = pull(6.1, .2)
    estimate = engine.preview(action, include_view=False)
    assert engine.state_id == before
    applied = engine.step(action)
    assert estimate['stateId'] == applied['stateId'] == restored.step(action)['stateId']
    assert engine.metrics()['brainMaxDisplacementMm'] > .05
    for candidate in (engine, restored):
        act(candidate, 'deactivate')
        observation = project(candidate, candidate.state_id)
        assert observation['suctionGrip']['left']['release']['reason'] == 'vacuum-off'
        act(candidate, 'inspect', duration=.6)
        assert candidate.metrics()['brainMaxDisplacementMm'] < peak / 4.
        assert not candidate.state['holds']
    assert engine.state_id == restored.state_id
    assert engine.view()['physics']['brain']['model'] == hex_model.FIELD


def test_retractor_refuses_gripping_outside_the_declared_patch():
    engine = SurgicalEngine(scene(traction=False))
    declare(engine)
    act(engine, 'exchange', hand='right', instrument='brain_retractor')
    act(engine, 'place', hand='right', point=(4., 4., 3.))
    result = engine.step({'slot': 'right', 'operation': 'hold', 'duration': .2,
                          'pose': {'position': [4., 4., 6.], 'quaternion': [0., 0., 0., 1.]}})
    assert result['reasonCode'] == 'TISSUE_MECHANICS_HOLD_OUTSIDE_DOMAIN'
    assert 'right' not in engine.state['holds']
    assert not engine.state['deformation']


def test_retractor_hauls_and_releases_a_coupled_patch_without_suction():
    engine = SurgicalEngine(scene(traction=False))
    declare(engine)
    act(engine, 'exchange', hand='right', instrument='brain_retractor')
    act(engine, 'place', hand='right', point=(14., 14., 3.))
    act(engine, 'hold', hand='right', duration=.2, point=(14., 14., 6.))
    result = act(engine, 'move', hand='right', duration=.3, point=(14.3, 14., 6.))
    assert any(row['kind'] == 'tissue_reaction_estimate' for row in result['events'])
    before = engine.metrics()['brainMaxDisplacementMm']
    assert before > .1
    act(engine, 'release', hand='right', duration=.2)
    assert engine.metrics()['brainMaxDisplacementMm'] < before / 2.


def test_posture_loading_and_partial_cusa_removal_share_world_and_source_ids():
    engine = block(extra={'tissuePhysicsV2': default_profile()})
    declare(engine, (12., 12., 12.), removalField=removal.default_declaration())
    act(engine, 'position', position={'preset': 'left_lateral'})
    pre = engine.state[hex_model.FIELD]['lastTick']
    assert pre['retainedVolumeMm3'] == 256.
    assert pre['elasticEnergyNmm'] > 0.
    assert engine.metrics()['brainMaxDisplacementMm'] > 0.
    act(engine, 'place', hand='right', point=(12., 12., 8.))
    act(engine, 'apply', hand='right', point=(12., 12., 10.25), duration=.3,
        parameters={'amplitude': .4, 'irrigation': 4.}, permitted_stop='TISSUE_ASPIRATION_IN_PROGRESS')
    field = removal.state(engine)
    assert field['cells']
    after = engine.state[hex_model.FIELD]['lastTick']
    assert pre['retainedVolumeMm3'] - after['retainedVolumeMm3'] == pytest.approx(
        field['removedSubSamples'] * removal.sub_volume_mm3(engine), abs=1e-10)
    act(engine, 'apply', hand='right', point=(12., 12., 12.), duration=.8,
        parameters={'amplitude': 1., 'irrigation': 4.}, permitted_stop='TISSUE_ASPIRATION_IN_PROGRESS')
    assert engine.state['removed']
    assert not {str(c) for c in engine.state['removed']}.intersection(engine.state['deformation'])
    assert SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot()))).state_id == engine.state_id


def test_resections_and_cuts_take_support_from_the_hex_faces():
    engine = SurgicalEngine(scene())
    declare(engine, (14., 14., 9.), half_width=2.)
    act(engine, 'position', position={'preset': 'left_lateral'})
    pre = engine.state[hex_model.FIELD]['lastTick']
    # Build a complete source cut between the x-high boundary and its halo.
    shape = engine.scene.shape
    engine.state['cutEdges'] = [[int(np.ravel_multi_index((15, y, z), shape)),
                                 int(np.ravel_multi_index((16, y, z), shape))]
                                for y in range(12, 16) for z in range(8, 11)]
    act(engine, 'inspect')
    cut = engine.state[hex_model.FIELD]['lastTick']
    assert cut['supportedNodes'] < pre['supportedNodes']
    assert cut['retainedVolumeMm3'] == pre['retainedVolumeMm3']
    assert cut['elasticEnergyNmm'] != pre['elasticEnergyNmm']
    cells = list(hex_model._model(engine)[1]['cells'])
    engine.state['removed'] = sorted(map(int, cells))
    act(engine, 'inspect')
    assert engine.state[hex_model.FIELD]['lastTick']['retainedElements'] == 0
    assert not engine.state[hex_model.FIELD]['history']
    assert not engine.state['deformation']
