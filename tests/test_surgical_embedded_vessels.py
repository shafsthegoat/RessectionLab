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
