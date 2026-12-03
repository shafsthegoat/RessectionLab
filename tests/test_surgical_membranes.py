"""Analytic controls for tensioned dura and arachnoid membranes (membraneRevision 1)."""
import math

import numpy as np
import pytest
from scipy.spatial import Delaunay
from scipy.spatial.transform import Rotation

from resectionlab import surgical_membranes as mem


def grid(length=20., width=4., nx=40, ny=8):
    xs, ys = np.meshgrid(np.linspace(0, length, nx + 1), np.linspace(0, width, ny + 1), indexing='ij')
    points = np.column_stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)])
    index = np.arange(points.shape[0]).reshape(nx + 1, ny + 1)
    tris = []
    for i in range(nx):
        for j in range(ny):
            a, b, c, d = index[i, j], index[i + 1, j], index[i + 1, j + 1], index[i, j + 1]
            tris += [(a, b, c), (a, c, d)]
    return points, np.asarray(tris), index


def disk(radius=10., rings=24):
    points = [[0., 0.]]
    for k in range(1, rings + 1):
        count = 6 * k
        angles = 2 * np.pi * (np.arange(count) + .5 * (k % 2)) / count
        points += (radius * k / rings * np.column_stack([np.cos(angles), np.sin(angles)])).tolist()
    points = np.asarray(points)
    tris = Delaunay(points).simplices
    return np.column_stack([points, np.zeros(len(points))]), tris


def dura(points, tris, prestretch=1.01, hinge=0.):
    m = mem.MATERIAL['dura']
    return mem.Membrane(points, tris, young=m['youngModulusMPa'], nu=m['poissonRatio'], thickness=m['thicknessMm'],
                        prestretch=prestretch, hinge=hinge)


def test_membrane_gradient_and_tangent_match_finite_differences():
    points, tris, _ = grid(4., 2., 4, 2)
    membrane = dura(points, tris, hinge=1e-3)
    rng = np.random.default_rng(1)
    x = points + .05 * rng.standard_normal(points.shape)
    energy, grad, k9, kb = membrane.internal(x)
    tangent = membrane.tangent(k9, None).toarray()
    for node, axis in [(0, 0), (4, 2), (7, 1), (14, 2)]:
        step = np.zeros_like(x); step[node, axis] = 1e-6
        numeric = (membrane.internal(x + step)[0] - membrane.internal(x - step)[0]) / 2e-6
        assert numeric == pytest.approx(grad[node, axis], rel=1e-5, abs=1e-9)
        bare = mem.Membrane(points, tris, young=68.1, nu=.45, thickness=.5, prestretch=1.01)
        column = (bare.internal(x + step)[1] - bare.internal(x - step)[1]).ravel() / 2e-6
        np.testing.assert_allclose(tangent[:, 3 * node + axis], column, rtol=1e-5, atol=1e-6 * np.abs(column).max())


def test_rigid_rotation_is_objective():
    points, tris, _ = grid(4., 2., 4, 2)
    membrane = dura(points, tris, hinge=1e-3)
    q = Rotation.from_rotvec([.3, .8, -.4]).as_matrix()
    e0, g0, _, _ = membrane.internal(points)
    e1, g1, _, _ = membrane.internal(points @ q.T + [3., -1., 2.])
    assert e1 == pytest.approx(e0, rel=1e-12)
    np.testing.assert_allclose(g1, g0 @ q.T, atol=1e-12 * np.abs(g0).max())


def test_pretensioned_circular_membrane_under_a_central_point_load():
    radius = 10.
    points, tris = disk(radius)
    membrane = dura(points, tris, prestretch=1.001)
    r = np.linalg.norm(points[:, :2], axis=1)
    rim = r > radius - 1e-9
    tension = membrane.tension(points)
    assert np.ptp(tension) < 1e-9 * tension.mean()
    t = float(tension.mean())
    force = 2 * np.pi * t * 1e-3 / math.log(2.)  # about 1 um at r = R/2: the linear regime
    load = np.zeros_like(points); load[0, 2] = force
    out = mem.solve_static(membrane, fixed=rim, prescribed=points, load=load)
    w = out['x'][:, 2]
    for fraction in (.3, .5, .7):
        ring = np.abs(r - fraction * radius) < .25
        expected = force * np.log(radius / r[ring]) / (2 * np.pi * t)
        assert w[ring].mean() == pytest.approx(expected.mean(), rel=.01)


def test_opening_releases_the_expected_strain_energy():
    length, width, nx, ny = 20., 4., 40, 8
    points, tris, index = grid(length, width, nx, ny)
    stretch = 1.02
    membrane = dura(points, tris, prestretch=stretch)
    fixed = np.zeros((len(points), 3), bool)
    fixed[:, 2] = True
    fixed[index[0], 0] = fixed[index[-1], 0] = True          # rollers at the clamped ends
    fixed[index[:, 0], 1] = fixed[index[:, -1], 1] = True    # rollers along both long edges
    before = mem.solve_static(membrane, fixed=fixed, prescribed=points)
    np.testing.assert_allclose(before['x'], points, atol=1e-12)  # the in-situ state is equilibrium
    e = (stretch ** 2 - 1) / 2  # Green strain of the in-situ state relative to the stress-free frame
    mu, lam = membrane.mu, membrane.lam
    density0 = mu * 2 * e ** 2 + lam / 2 * (2 * e) ** 2
    stress_free_area = length * width / stretch ** 2
    assert before['energy'] == pytest.approx(membrane.thickness * stress_free_area * density0, rel=1e-12)
    column = nx // 2
    cut = [k for k, tri in enumerate(tris) if np.all(np.isin(tri, index[column:column + 2].ravel()))]
    deleted = float(membrane.element_energy(points)[cut].sum())
    membrane.open(cut)
    after = mem.solve_static(membrane, fixed=fixed, prescribed=points)
    # Each half relaxes along x only: E_xx free (S_xx = 0), E_yy held by the lateral rollers.
    exx = -lam * e / (2 * mu + lam)
    density1 = mu * (exx ** 2 + e ** 2) + lam / 2 * (exx + e) ** 2
    remaining = membrane.thickness * stress_free_area * (1 - 1 / nx) * density1
    assert after['energy'] == pytest.approx(remaining, rel=1e-9)
    released = before['energy'] - deleted - after['energy']
    assert released == pytest.approx(before['energy'] * (1 - 1 / nx) - remaining, rel=1e-9)
    assert released > .5 * before['energy']


def test_unilateral_contact_pushes_but_never_pulls():
    points, tris, index = grid(10., 10., 10, 10)
    membrane = dura(points, tris, prestretch=1.005)
    edge = np.zeros(len(points), bool)
    edge[np.r_[index[0], index[-1], index[:, 0], index[:, -1]]] = True
    nodes = np.flatnonzero(~edge)
    dome = mem.Contact(nodes, points[nodes] + [0, 0, -.2] + .3 * np.exp(-np.sum((points[nodes, :2] - 5) ** 2, axis=1) / 8)[:, None] * [0, 0, 1],
                       np.tile([0., 0., 1.], (len(nodes), 1)), 50.)
    out = mem.solve_static(membrane, fixed=edge, prescribed=points, contact=dome)
    _, _, _, gap = dome.terms(out['x'])
    assert out['x'][:, 2].max() > .05            # the dome lifts the tensioned membrane
    assert gap.min() > -5e-3                       # penalty penetration stays small
    pulled = mem.Contact(nodes, points[nodes] + [0, 0, -.5], np.tile([0., 0., 1.], (len(nodes), 1)), 50.)
    free = mem.solve_static(membrane, fixed=edge, prescribed=points, contact=pulled)
    np.testing.assert_allclose(free['x'], points, atol=1e-12)  # a surface below the membrane exerts nothing


def test_tied_arachnoid_releases_tension_along_a_cut():
    points, tris, index = grid(10., 10., 20, 20)
    m = mem.MATERIAL['arachnoid']
    membrane = mem.Membrane(points, tris, young=m['youngModulusMPa'], nu=m['poissonRatio'],
                            thickness=m['thicknessMm'], prestretch=m['inSituPrestretch'])
    edge = np.zeros(len(points), bool)
    edge[np.r_[index[0], index[-1], index[:, 0], index[:, -1]]] = True
    per_area = m['trabecularTractionModulusKPa'] * 1e-3 / m['subarachnoidGapMm']
    area = np.full(len(points), .25)  # nodal tributary area on the 0.5 mm grid (interior)
    ties = (np.arange(len(points)), points.copy(), per_area * area)
    before = mem.solve_static(membrane, fixed=edge, prescribed=points, ties=ties)
    tension0 = membrane.tension(before['x'])
    membrane.open([k for k, tri in enumerate(tris) if np.all(np.isin(tri, index[9:11, 4:16].ravel()))])
    after = mem.solve_static(membrane, fixed=edge, prescribed=points, ties=ties)
    tension1 = membrane.tension(after['x'])
    centre = points[tris].mean(axis=1)
    near = membrane.alive & (np.abs(centre[:, 0] - 5) < 1.) & (np.abs(centre[:, 1] - 5) < 3.)
    far = membrane.alive & (np.abs(centre[:, 0] - 5) > 4.)
    assert tension1[near].mean() < .8 * tension0[near].mean()      # tension released beside the cut
    assert abs(tension1[far].mean() / tension0[far].mean() - 1) < .1  # trabeculae confine the release
    assert np.abs(after['tieForces']).max() > 1e-6
    assert after['energy'] < before['energy']
