"""Numerical controls for the optional stock dissector normal response."""
import numpy as np
import pytest
from scipy import sparse
from types import SimpleNamespace

from resectionlab import surgical_passive_contact as passive
from resectionlab import surgical_tissue_mechanics_v3 as hex8
from tests.test_surgical_pial_boundary import prepare


def blunt_pose(engine, z):
    scene = engine.scene
    point = scene.affine[:3, :3] @ [4., 4., z] + scene.affine[:3, 3]
    return {'instrument': 'dissector', 'position': (point - [.6, 0., 0.]).tolist(),
            'quaternion': [1., 0., 0., 0.]}


def test_blunt_cap_signed_gap_and_rejects_unsupported_pia():
    engine, _ = prepare()
    engine.touched = lambda *args: ()
    inside = passive.blunt_contact(engine, blunt_pose(engine, 5.58), .3)
    outside = passive.blunt_contact(engine, blunt_pose(engine, 5.88), .3)
    np.testing.assert_allclose(inside.penetration, .1, atol=1e-6)
    np.testing.assert_allclose(outside.penetration, -.2, atol=1e-6)
    np.testing.assert_allclose(inside.normals, np.broadcast_to([0., 0., 1.], inside.normals.shape))
    assert passive.blunt_contact(engine, blunt_pose(engine, 6.), .3) is None
    assert passive.blunt_contact(engine, blunt_pose(engine, 5.25), .3) is None
    owner = int(np.ravel_multi_index((4, 4, 5), engine.scene.shape))
    engine.state['removed'] = [owner]
    assert passive.blunt_contact(engine, blunt_pose(engine, 5.58), .3) is None
    opened, _ = prepare(open_top=True)
    opened.touched = lambda *args: ()
    assert passive.blunt_contact(opened, blunt_pose(opened, 5.58), .3) is None


def test_projected_force_uses_existing_tangent_and_releases_without_tension():
    points = hex8.CORNERS.astype(float)
    reference = hex8.reference_element(np.eye(3))
    model = hex8.GridModel(reference, points, [range(8)], [.001], [.02], [.0005], .25,
                           fixed=points[:, 2] == 0)
    solver = hex8.Solver(model, sparse.diags(np.full(24, .00001)))
    zero = np.zeros(24)
    u, z = zero.copy(), np.zeros((1, 8, 3))
    inward = np.zeros((1, 8, 3))
    inward[0, points[:, 2] == 1, 2] = -.25
    matrix = inward.reshape(1, -1)
    for _ in range(5):
        depth = .1 - float((matrix @ u).item())
        samples = passive.NormalWitnesses(np.zeros((1, 3)), np.zeros((1, 3)), np.array([[0., 0., 1.]]),
                                     np.array([depth]))
        u, z, info = hex8.step(model, solver, u, z, zero, .025, passive_pairs=[('right', samples, matrix)])
        assert (matrix @ u).item() == pytest.approx(.1, abs=1e-8)
        reaction = info['passiveReactions']['right']
        assert reaction['forceOnInstrumentRasN'][:2] == [0., 0.]
        assert reaction['magnitudeN'] > 0.
        assert (u.reshape(-1, 3)[points[:, 2] == 1, 2] < 0.).all()
    separated = passive.NormalWitnesses(samples.faces, samples.weights, samples.normals, np.array([-.3]))
    recovery, _, info = hex8.step(model, solver, u, z, zero, .025, passive_pairs=[('right', separated, matrix)])
    assert info['passiveReactions'] == {}
    assert 0. < (matrix @ recovery).item() < .1


def test_momentary_application_is_excluded_from_the_normal_model(monkeypatch):
    def unexpected(*args):
        pytest.fail('An active dissector must never be queried by the passive model')

    monkeypatch.setattr(passive, 'blunt_contact', unexpected)
    engine = SimpleNamespace(scene=SimpleNamespace(spacing=np.ones(3)), state={
        hex8.FIELD: {'material': {'maximumCorotatedStrain': .3}},
        'slots': {'right': {'instrument': 'dissector', 'inserted': True, 'active': False},
                  'left': {'instrument': 'dissector', 'inserted': True, 'active': True}}})
    assert passive.constraints(engine, None, None, 'right') == []


def test_duplicate_shared_edge_constraint_preserves_force_and_separation():
    class DiagonalSolver:
        tol = 1e-10

        def solve(self, _rot, _mu, _kappa, rhs, _initial):
            return rhs.copy(), 0, 0.

    zero = np.zeros(3)
    for duplicate in (False, True):
        inward = [[-1., 0., 0.], [0., 0., -1.], [0., -1., 0.]]
        demand = [.1, .2, -.3]
        if duplicate:
            inward.append(inward[0])
            demand.append(demand[0])
        jacobian = np.asarray(inward)
        witnesses = passive.NormalWitnesses(np.zeros((len(demand), 3)), np.zeros((len(demand), 3)),
                                             -jacobian, np.asarray(demand))
        u, reaction = passive.project(DiagonalSolver(), [('right', witnesses, jacobian)], zero, zero,
                                      None, None, None)
        np.testing.assert_allclose(u, [-.1, 0., -.2], atol=1e-12)
        np.testing.assert_allclose(reaction['right']['forceOnInstrumentRasN'], [.1, 0., .2], atol=1e-12)
        assert reaction['right']['sampleCount'] == 2
