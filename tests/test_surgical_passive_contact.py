"""Numerical controls for the optional stock dissector normal response."""
from types import SimpleNamespace

import numpy as np
import pytest
from scipy import sparse

from resectionlab import surgical_brain_shift as brain_shift
from resectionlab import surgical_material_boundary as boundary
from resectionlab import surgical_passive_contact as passive
from resectionlab import surgical_pial_boundary as pial
from resectionlab import surgical_removal_field as removal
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


def test_background_shift_contact_row_matches_local_motion_of_retained_pia(monkeypatch):
    engine, _ = prepare(5.8)
    scene = engine.scene
    surface = pial._surface(scene)
    face = surface.faces[2:3]
    owners = surface.owners[face[0]]
    centers = np.column_stack(np.unravel_index(owners, scene.shape))
    # All three vertices extend above their source cells. The first clamps to
    # the upper corner of a minority piece with its own coincident DOFs.
    model = SimpleNamespace(n=32, elements=np.arange(32).reshape(4, 8))
    element_centers = centers[[0, 1, 2, 0]]
    corners = element_centers[:, None, :] + hex8.CORNERS
    labels = np.zeros((4, 4, 4), dtype=int)
    labels[:2, 0, -1] = 1
    data = {'origin': np.zeros(3, dtype=int), 'blocks': scene.shape, 's': 1,
            'cells': owners, 'rows': {int(cell): row for row, cell in enumerate(owners)},
            'cellElement': np.arange(3), 'element_ijk': element_centers,
            'node_ids': np.ravel_multi_index(corners.reshape(-1, 3).T, scene.shape), 'node_shape': scene.shape,
            'pieceKeys': ['0:0', '1', '2', '0:1'], 'pieceRows': {0: [0, 3]}, 'pieceLabels': {0: labels},
            'volumes': np.ones(3), 'floating': np.zeros(model.n, dtype=bool),
            'backgroundShiftPhase': (0, 0, 0)}
    state = engine.state[hex8.FIELD] = {
        'declaration': {'revision': 4, 'cellsPerElement': 1, 'cutBoundaryRevision': 1, 'backgroundShiftRevision': 1},
        'originIndex': [0, 0, 0], 'history': {}}
    local = np.zeros((model.n, 3))
    shift = SimpleNamespace(displacement_mm=lambda cells: np.tile([0., 0., -.375], (len(cells), 1)))
    table = SimpleNamespace(surface=surface, info=lambda cells: (None, np.ones((len(cells), 1), bool), None))
    monkeypatch.setattr(brain_shift, 'active_map', lambda _: shift)
    monkeypatch.setattr(boundary, 'table', lambda _: table)
    monkeypatch.setattr(removal, 'material_boundary', lambda _: boundary.LAW_3)
    monkeypatch.setattr(hex8, '_model', lambda _: (model, data))
    monkeypatch.setattr(hex8, '_history', lambda *_: (local.ravel(), None))

    contacts = passive.NormalWitnesses(face, np.array([[.25, .5, .25]]), np.array([[0., 0., 1.]]), np.array([.1]))
    size = 3 * model.n + 2
    (jacobian, weights, receivers), reason = passive._node_rows_revision4(engine, model, data, contacts, size)
    assert reason is None
    np.testing.assert_array_equal(receivers, [0, 1, 2])
    assert weights[0, model.elements[3, 1]] == .25
    assert not weights[0, model.elements[0]].any()
    assert not jacobian[:, 3 * model.n:].any()

    posed = pial._motion(engine, surface)[0][face[0]]
    np.testing.assert_allclose(posed[:, 2] - surface.rest[face[0], 2], -.375)
    local[model.elements[0], 2] = -.25
    local[model.elements[3, 1], 2] = .125
    state['history'] = {'moved': True}
    moved = pial._motion(engine, surface)[0][face[0]]
    actual = -(contacts.weights @ (moved - posed) @ contacts.normals[0]).item()
    predicted = (jacobian @ np.pad(local.ravel(), (0, 2))).item()
    assert actual == pytest.approx(-.03125)
    assert predicted == pytest.approx(actual)

    engine._protected_ids = {int(owners[0])}
    assert passive._node_rows_revision4(engine, model, data, contacts, size) == (
        None, 'receiver-removed-protected-or-held')
    engine._protected_ids.clear()
    labels[0, 0, -1] = -1
    data.pop('_splitTables')
    state['history'] = {'void': True}
    assert passive._node_rows_revision4(engine, model, data, contacts, size) == (None, 'receiver-unsupported')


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
