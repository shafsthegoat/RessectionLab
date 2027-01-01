"""Unit U2 of the resident native physics world: soft tissue (``Soft`` in ``physics/soft.hpp``, kernel ``hex8.hpp``).

Kernel parity with the Python Hex8 of revisions 3 and 4; analytic checks on homogeneous coupons (patch test, uniaxial
stress, simple shear, no volumetric locking, Prony relaxation, refinement); pieces by sub-cell connectivity; holds,
loads, Dirichlet and contact rows; snapshot, restore and digest; publication; and, on the real prepared start (optional
local data), a 2 mm hold at the registered site against the Python engine's Hex8 patch. Skipped when the extension is
not built (``python -m resectionlab.build_physics_native``).

The coupon helpers (``coupon``, ``run_program``) take a homogeneous block, a prescribed displacement or load program
and return the force-displacement curve, the form the frozen reference cases A1a to A1c
(manifests/physics-reference-cases-v1.json) need.
"""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

native = physics_world.module()
ROOT = Path(__file__).resolve().parents[1]
DT = 1. / 40.
PRONY = [[1., .3], [.5, 20.]]
E_GREY = 866.


# --- coupons ---------------------------------------------------------------------------------------------------------

def coupon(size=(8, 8, 8), *, spacing=1., cells_per_element=2, young=E_GREY, nu=.495, prony=(), margin=4,
           extra_labels=None, sliding=(), pial=None, gravity=None, alpha=None, region_name='brain',
           tools=(), hands=None, law=None):
    """A world whose label 1 fills a block of ``size`` cells (aligned to elements of 1, 2 and 4 cells) starting at
    ``margin``; RAS = (voxel + .5 - margin) * spacing, so the block spans [0, size * spacing] mm. Returns (world, soft)."""
    shape = tuple(int(n) + 2 * margin for n in size)
    labels = np.zeros(shape, np.uint16)
    labels[margin:margin + size[0], margin:margin + size[1], margin:margin + size[2]] = 1
    if extra_labels is not None:
        extra_labels(labels)
    affine = np.eye(4) * spacing
    affine[3, 3] = 1.
    affine[:3, 3] = (.5 - margin) * spacing
    regions = [{'id': 1, 'material': 'soft_tissue'}, {'id': 2, 'material': 'bone'}, {'id': 3, 'material': 'soft_tissue'}]
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
                'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
                'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
    soft = {'regions': [{'name': region_name, 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': nu,
                         'prony': [list(p) for p in prony], 'cellsPerElement': cells_per_element,
                         'slidingLabels': list(sliding)}]}
    soft['regions'][0].update(law or {})
    if alpha is not None:
        soft['regions'][0].update(materialLaw='ogden-1', ogdenAlpha=[alpha])
    if pial is not None:
        soft.update(pialVertices=np.arange(len(pial), dtype=np.uint32), pialIjk=pial)
    scene = native.Scene(labels, affine, regions, list(tools), material, soft, gravity)
    world = native.World(scene, hands)
    return world, world.soft


def extent(size, spacing=1.):
    return np.asarray(size, float) * spacing


def declare_all(soft, size, spacing=1.):
    centre = extent(size, spacing) / 2.
    soft.declare('brain', centre, centre + 1.)


def face_box(size, axis, side, spacing=1., inner=False):
    """(centre, half) of the nodes on one face of the block (``inner``: without the face's rim)."""
    L = extent(size, spacing)
    centre = L / 2.
    half = L / 2. + 1e-6
    if inner:
        half = L / 2. - 1e-6
    centre = centre.copy()
    half = half.copy()
    centre[axis] = side * L[axis]
    half[axis] = 1e-6
    return centre, half


def tick(world, n=1):
    for _ in range(n):
        world.tick()


def uniaxial(size=(8, 8, 8), strain=-.01, **kw):
    """Rollers on x=0, y=0, z=0; the top face moved by ``strain`` * height along z. Returns the top reaction (N)."""
    world, soft = coupon(size, **kw)
    declare_all(soft, size)
    L = extent(size)
    for i, (axis, mask) in enumerate(((0, 1), (1, 2), (2, 4))):
        c, h = face_box(size, axis, 0)
        soft.set_dirichlet('brain', 10 + i, c, h, (0., 0., 0.), mask)
    c, h = face_box(size, 2, 1)
    soft.set_dirichlet('brain', 20, c, h, (0., 0., strain * L[2]), 4)
    tick(world)
    return world, soft


def boundary_nodes(soft, size, spacing=1.):
    """Indices and rest positions of the nodes on the block's outer surface."""
    L = extent(size, spacing)
    rest = soft.nodes('brain')['rest']
    on = np.any((rest < 1e-9) | (rest > L - 1e-9), axis=1)
    return np.flatnonzero(on), rest


def prescribe(soft, size, field, base=100000):
    """A Dirichlet row per boundary node with u = field(rest); returns {row id: rest position}."""
    index, rest = boundary_nodes(soft, size)
    rows = {}
    for n in index:
        x = rest[n]
        soft.set_dirichlet('brain', base + int(n), x, (1e-6, 1e-6, 1e-6), tuple(float(v) for v in field(x)))
        rows[base + int(n)] = x
    return rows


def top_force(soft, rows, size):
    L = extent(size)
    reactions = soft.report('brain')['dirichlet']
    return np.sum([reactions[i] for i, x in rows.items() if x[2] > L[2] - 1e-9], axis=0)


def run_program(program, *, size=(8, 8, 8), **kw):
    """A coupon under a prescribed top displacement program [(ticks, top displacement (x, y, z))] with the bottom
    clamped: returns [(time s, top displacement, top reaction)] (the force-displacement curve)."""
    world, soft = coupon(size, **kw)
    declare_all(soft, size)
    c, h = face_box(size, 2, 0)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    curve = []
    for ticks, top in program:
        c, h = face_box(size, 2, 1)
        soft.set_dirichlet('brain', 2, c, h, top)
        for _ in range(ticks):
            world.tick()
            curve.append((world.sim_seconds, tuple(top), soft.report('brain')['dirichlet'][2]))
    return curve


# --- kernel parity ---------------------------------------------------------------------------------------------------

def _python_element(edges, mu, nu):
    from resectionlab import surgical_tissue_mechanics_v3 as v3
    ref = v3.reference_element(edges)
    nodes = np.array([edges @ c for c in v3.CORNERS], float)
    model = v3.GridModel(ref, nodes, np.arange(8)[None], np.array([mu]), np.array([v3.lame_to_bulk(mu, nu)]))
    return ref, model


@pytest.mark.parametrize('seed', range(6))
def test_kernel_parity_with_the_python_hex8(seed):
    """Reference operators, polar rotation, internal force with Prony memories, tangent action, memory update and
    strain agree with surgical_tissue_mechanics_v3.GridModel / v4.equilibrium_terms / v4.update_memory."""
    from resectionlab import surgical_tissue_mechanics_v4 as v4
    rng = np.random.default_rng(seed)
    oblique = np.array([[.7508, -.6282, -.2044], [.6606, .7139, .2323], [0., -.3094, .9509]])
    edges = oblique * (1 + seed % 3) + rng.normal(scale=.08, size=(3, 3)) * (seed > 0)
    mu, nu = E_GREY / (2 * 1.495) * 1e-6, .495
    ref, model = _python_element(edges, mu, nu)
    r = native.hex8_reference(edges)
    scale = lambda a: max(float(np.abs(a).max()), 1e-300)  # noqa: E731
    assert np.abs(r['kdev'] - ref['k_dev']).max() / scale(ref['k_dev']) < 1e-12
    assert np.abs(r['kvol'] - ref['k_vol']).max() / scale(ref['k_vol']) < 1e-12
    assert abs(r['volume'] - ref['volume']) / ref['volume'] < 1e-14
    theta = rng.uniform(-1., 1.)
    axis = rng.normal(size=3)
    axis /= np.linalg.norm(axis)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    turn = np.eye(3) + math.sin(theta) * k + (1 - math.cos(theta)) * k @ k
    local = model.nodes - model.nodes.mean(axis=0)
    u = rng.normal(scale=.2, size=(8, 3)) + local @ turn.T - local
    rot = model.rotations(u.ravel())
    assert np.abs(native.hex8_rotation(edges, u) - rot[0]).max() < 1e-12
    x = rng.normal(size=(8, 3))
    expected = model.apply(x.ravel(), rot, model.mu, model.kappa)
    got = native.hex8_apply(edges, rot[0], mu, float(model.kappa[0]), x)
    assert np.abs(got.ravel() - expected).max() / scale(expected) < 1e-9
    law = {'prony': PRONY}
    z = rng.normal(scale=.1, size=(2, 1, 8, 3))
    mu_eff, rhs, gammas = v4.equilibrium_terms(model, law, z, rot, DT)
    expected = model.apply(u.ravel(), rot, mu_eff, model.kappa) - rhs     # the residual the Python solve drives to zero
    got = native.hex8_force(edges, rot[0], float(mu_eff[0]), float(model.kappa[0]), u, gammas,
                            [ratio * mu for ratio, _ in PRONY], z[:, 0])
    assert np.abs(got.ravel() - expected).max() / scale(expected) < 1e-9
    expected = v4.update_memory(model, z, u.ravel(), rot, gammas)
    got = native.hex8_prony(edges, rot[0], u, gammas, z[:, 0])
    assert np.abs(got - expected[:, 0]).max() / scale(expected) < 1e-9
    expected = model.strains(u.ravel(), rot)[0]
    assert np.abs(native.hex8_strain(edges, rot[0], u) - expected).max() / scale(expected) < 1e-9


def test_polar_rotation_of_an_inverted_gradient_matches_the_reference_reflection():
    """det F < 0: the rotation reflects the smallest singular direction, as the Python SVD path does."""
    rng = np.random.default_rng(4)
    for _ in range(20):
        f = rng.normal(size=(3, 3))
        if np.linalg.det(f) > 0:
            f[:, 0] *= -1
        w, _, vt = np.linalg.svd(f)
        w[:, 2] *= -1
        expected = w @ vt
        got = native.hex8_polar(f)
        assert np.abs(got - expected).max() < 1e-9
        assert np.linalg.det(got) > 0


# --- analytic coupons ------------------------------------------------------------------------------------------------

def test_external_sync_reports_topology_change_for_exactly_one_step():
    world, soft = coupon()
    declare_all(soft, (8, 8, 8))
    soft.sync(world)
    soft.sync(world)  # another family querying an already current topology
    world.tick()
    assert soft.report('brain')['topologyChanged']
    world.tick()
    assert not soft.report('brain')['topologyChanged']


def test_patch_test_reproduces_a_linear_field_exactly():
    size = (8, 8, 8)
    world, soft = coupon(size)
    declare_all(soft, size)
    soft.sync(world)
    G = np.array([[.004, -.002, .001], [.003, -.006, .002], [-.001, .002, .005]])
    prescribe(soft, size, lambda x: G @ x)
    tick(world)
    report = soft.report('brain')
    assert report['converged'] and report['iterations'] > 0
    nodes = soft.nodes('brain')
    expected = nodes['rest'] @ G.T
    assert np.abs(nodes['u'] - expected).max() < 1e-9 * np.abs(expected).max() * 1e3
    # The displacement query is trilinear in the piece: exact for a linear field at any interior point.
    points = np.random.default_rng(2).uniform(.1, 7.9, size=(50, 3))
    assert np.abs(soft.displacement_at('brain', points) - points @ G.T).max() < 1e-9


@pytest.mark.parametrize('nu', [.45, .495])
def test_uniaxial_stress_gives_the_declared_modulus_and_poisson_ratio(nu):
    size, strain = (8, 8, 8), -.01
    world, soft = uniaxial(size, strain, nu=nu)
    report = soft.report('brain')
    assert report['converged']
    force = report['dirichlet'][20][2]
    expected = E_GREY * 1e-6 * strain * 64.
    assert abs(force - expected) / abs(expected) < 1e-6           # within 1 % required; exact for a homogeneous field
    nodes = soft.nodes('brain')
    corner = np.argmin(np.linalg.norm(nodes['rest'] - [8., 8., 8.], axis=1))
    assert abs(nodes['u'][corner][0] - (-nu * strain * 8.)) < 1e-6 * 8.


def test_simple_shear_gives_the_shear_modulus():
    size, gamma = (8, 8, 8), .01
    world, soft = coupon(size, nu=.495)
    declare_all(soft, size)
    soft.sync(world)
    rows = prescribe(soft, size, lambda x: (gamma * x[2], 0., 0.))
    tick(world)
    assert soft.report('brain')['converged']
    force = top_force(soft, rows, size)
    mu = E_GREY * 1e-6 / (2 * 1.495)
    assert abs(force[0] - mu * gamma * 64.) / (mu * gamma * 64.) < 1e-6
    assert abs(force[2]) < 1e-6 * mu * gamma * 64.


def _indentation(nu, cells_per_element=2):
    """Bottom clamped, a downward point load at the top centre, shear modulus held fixed: the load point's descent."""
    size = (8, 8, 8)
    mu = E_GREY / (2 * 1.495)
    world, soft = coupon(size, young=2 * mu * (1 + nu), nu=nu, cells_per_element=cells_per_element)
    declare_all(soft, size)
    c, h = face_box(size, 2, 0)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    soft.set_load('brain', 2, (4., 4., 8.), (0., 0., -1e-4))
    tick(world)
    report = soft.report('brain')
    assert report['converged']
    return float(soft.displacement_at('brain', np.array([[4., 4., 8.]]))[0, 2]), report


def test_near_incompressibility_does_not_lock():
    """Mean dilatation: at fixed shear modulus the indentation at nu 0.495 is within the elastic (1 - nu) ratio of the
    one at 0.45 (a locking element would be several times stiffer)."""
    soft45, _ = _indentation(.45)
    soft495, report = _indentation(.495)
    ratio = soft495 / soft45
    print(f'indentation nu .45 {soft45:.6e} mm, nu .495 {soft495:.6e} mm, ratio {ratio:.4f} '
          f'(half-space (1 - nu) ratio {(1 - .495) / (1 - .45):.4f}); PCG iterations {report["iterations"]}')
    assert soft45 < 0 and soft495 < 0
    assert .85 < ratio < 1.


def test_stress_relaxation_follows_the_prony_series():
    """Held simple shear: the shear stress over time against mu_inf (1 + sum r_b exp(-t / tau_b)) within 1 %."""
    size, gamma = (4, 4, 4), .01
    world, soft = coupon(size, nu=.495, prony=PRONY)
    declare_all(soft, size)
    soft.sync(world)
    rows = prescribe(soft, size, lambda x: (gamma * x[2], 0., 0.))
    mu = E_GREY * 1e-6 / (2 * 1.495)
    area = 16.
    errors = {}
    checks = {4: .1, 12: .3, 40: 1., 200: 5., 800: 20.}
    for n in range(1, 801):
        world.tick()
        if n in checks:
            t = checks[n]
            assert abs(world.sim_seconds - t) < 1e-12
            stress = top_force(soft, rows, size)[0] / area
            expected = mu * gamma * (1 + sum(r * math.exp(-t / tau) for r, tau in PRONY))
            errors[t] = (stress - expected) / expected
    print('relaxation relative error by time (s):', {k: round(v, 5) for k, v in errors.items()})
    assert all(abs(e) < .01 for e in errors.values())


def test_refinement_changes_the_bonded_compression_force_by_less_than_five_percent():
    """Bottom clamped, top clamped and pushed 1 % down (inhomogeneous: barrelling) at h = 4, 2 and 1 mm; uniaxial
    stress and simple shear are exact at every h (tests above)."""
    forces = {}
    for s in (4, 2, 1):
        curve = run_program([(1, (0., 0., -.08))], cells_per_element=s, nu=.495)
        forces[s] = curve[-1][2][2]
    change = {f'{a}->{b} mm': abs(forces[b] - forces[a]) / abs(forces[a]) for a, b in ((4, 2), (2, 1))}
    print('bonded compression top force (N) by element edge (mm):', forces, 'change:', change)
    assert all(v < .05 for v in change.values())


# --- pieces ----------------------------------------------------------------------------------------------------------

EYE = [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]


def _slab(world, x, half_y=100., centre_y=4.):
    """Clear the sub-samples whose centres lie within 0.13 mm of the plane x (two sub-sample layers)."""
    world.grid.clear_solid({'kind': 'box', 'centre': [x, centre_y, 4.], 'half': [.13, half_y, 100.], 'axes': EYE}, None)


@pytest.mark.parametrize('ticks', [4, pytest.param(1, marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason='Lagged element rotations leave 4.81e-8 mm on the free side after one tick (limit 1e-12)'))])
def test_a_cleared_plane_separates_the_block_into_pieces_that_move_independently(ticks):
    size = (8, 8, 8)
    world, soft = coupon(size, nu=.495)
    declare_all(soft, size)
    for i, side in enumerate((0, 1)):
        c, h = face_box(size, 0, side)
        soft.set_dirichlet('brain', 1 + i, c, h, (0., 0., 0.))
    soft.set_load('brain', 5, (6., 4., 4.), (0., 0., -1e-4))
    tick(world)
    left = np.array([[2., 4., 4.]])
    before = soft.displacement_at('brain', left)[0]
    assert abs(before[2]) > 1e-4
    assert soft.report('brain')['splitElements'] == 0
    _slab(world, 4.)
    tick(world)
    report = soft.report('brain')
    assert report['topologyChanged'] and report['converged']
    pieces = soft.pieces('brain')
    assert len(pieces['gid']) == report['elements'] == 64      # cut on element faces: no element split, links broken
    # The left half is unloaded: at rest up to the lag of the element rotations (second order in the rotation it had
    # while loaded), and exactly at rest a few ticks later; the right half carries the load alone.
    lagged = np.abs(soft.displacement_at('brain', left)).max()
    assert lagged < 1e-2 * abs(before[2])
    tick(world, ticks)
    report = soft.report('brain')
    assert soft.displacement_at('brain', np.array([[6., 4., 4.]]))[0, 2] < -1e-4
    reactions = report['dirichlet']
    assert np.abs(reactions[1]).max() < 1e-12
    assert abs(reactions[2][2] - 1e-4) < 1e-9
    assert np.abs(soft.displacement_at('brain', left)).max() < 1e-12


def test_a_cut_through_elements_splits_them_and_history_follows_the_piece_that_keeps_the_material():
    size = (8, 8, 8)
    world, soft = coupon(size, nu=.495, prony=PRONY)
    declare_all(soft, size)
    c, h = face_box(size, 0, 0)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    soft.set_hold('brain', 2, (8., 4., 4.), (8., 4., 3.), .01)
    tick(world, 5)
    held = soft.report('brain')['holds'][2]
    count = len(soft.pieces('brain')['gid'])
    _slab(world, 3.)                                     # x = 2.875 and 3.125: through the elements of x in [2, 4]
    tick(world)
    report = soft.report('brain')
    pieces = soft.pieces('brain')
    assert report['topologyChanged'] and report['splitElements'] == 16 and len(pieces['gid']) == count + 16
    assert report['converged']
    # Split elements: two pieces with their own nodes on the cut faces, stiffness from the retained slabs.
    gids, counts = np.unique(pieces['gid'], return_counts=True)
    split = gids[counts == 2]
    for gid in split[:3]:
        rows = np.flatnonzero(pieces['gid'] == gid)
        assert len(set(pieces['nodes'][rows[0]]) & set(pieces['nodes'][rows[1]])) == 0
        # Three of the eight sample layers each: the stiffness fraction of a slab is its volume fraction.
        assert list(pieces['samples'][rows]) == [192, 192] and np.allclose(pieces['stiffness'][rows], 3. / 8., rtol=0, atol=1e-15)
    # The far piece is free of the clamp and hangs on the hold spring alone: it follows the target and the spring
    # unloads (before the cut the clamped block resisted the pull).
    before = np.linalg.norm(held)
    after = np.linalg.norm(report['holds'][2])
    print(f'hold reaction before the cut {before:.3e} N, after {after:.3e} N')
    assert report['heldNodes'] == 0 and after < 1e-6 * before


def test_a_bridge_carries_load_until_it_is_cleared():
    size = (8, 8, 8)
    world, soft = coupon(size, nu=.495)
    declare_all(soft, size)
    c, h = face_box(size, 0, 0)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    soft.set_load('brain', 2, (8., 4., 4.), (0., 0., -1e-5))
    _slab(world, 4., half_y=3., centre_y=3.)             # clears y in [0, 6]: a 2 mm bridge at y in [6, 8] remains
    tick(world)
    report = soft.report('brain')
    assert report['converged'] and report['heldNodes'] == 0
    assert abs(report['dirichlet'][1][2] - 1e-5) < 1e-9          # the clamp carries the load through the bridge
    tip = soft.displacement_at('brain', np.array([[8., 4., 4.]]))[0, 2]
    world2, soft2 = coupon(size, nu=.495)
    declare_all(soft2, size)
    c, h = face_box(size, 0, 0)
    soft2.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    soft2.set_load('brain', 2, (8., 4., 4.), (0., 0., -1e-5))
    tick(world2)
    intact = soft2.displacement_at('brain', np.array([[8., 4., 4.]]))[0, 2]
    print(f'tip descent intact {intact:.4e} mm, through a 2 mm bridge {tip:.4e} mm')
    assert tip < intact < 0                                       # the bridge is more compliant than the block
    _slab(world, 4., half_y=1., centre_y=7.)             # clear the bridge
    tick(world)
    report = soft.report('brain')
    assert report['topologyChanged'] and report['heldNodes'] > 0
    assert np.abs(report['dirichlet'][1]).max() < 1e-12           # nothing reaches the clamp any more


def _comb(strands, tolerance=1e-8, workers=4):
    """A clamped block whose upper half is cut into free-standing quills, 0.25 mm wide and 4 mm tall."""
    size = (16, 8, 8)
    world, soft = coupon(size, nu=.45, cells_per_element=1)
    soft.set_parameters({'strandRevision': strands, 'tolerance': tolerance, 'workers': workers})
    declare_all(soft, size)
    soft.set_dirichlet('brain', 1, *face_box(size, 2, 0), (0., 0., 0.), 7)
    clear = lambda centre, half: world.grid.clear_solid({'kind': 'box', 'centre': centre, 'half': half, 'axes': EYE}, None)
    for x in np.arange(1., 15.):
        clear([x + .625, 4., 6.], [.37, 9., 2.])              # one of four sub-samples of each voxel stays in x
    for y in range(8):
        clear([8., y + .625, 6.], [6.99, .37, 2.])            # and in y: loose quills
    for i, x in enumerate((2.125, 5.125, 8.125, 11.125)):
        soft.set_load('brain', 10 + i, (x, 4.125, 7.8), (2e-7, 0., -1e-7))
    return world, soft


def test_strands_give_the_same_answer_in_fewer_iterations():
    """The smoother changes, not the equations: both solvers approach one converged answer, and no worker count,
    restore or reload changes a byte."""
    exact_world, exact = _comb(0, 1e-12)
    tick(exact_world)
    reference = exact.nodes('brain')['u']
    found = {}
    for strands in (0, 1):
        world, soft = _comb(strands)
        tick(world)
        report = soft.report('brain')
        assert report['converged']
        found[strands] = report['iterations'], float(np.abs(soft.nodes('brain')['u'] - reference).max())
    print('iterations and error (mm)', found, 'largest displacement', np.abs(reference).max())
    assert found[1][0] < .75 * found[0][0]
    assert found[1][1] < max(found[0][1], 1e-6 * np.abs(reference).max())


def test_a_world_with_strands_is_archived_restored_and_independent_of_workers(monkeypatch):
    world, soft = _comb(1)
    other, _ = _comb(1, workers=1)
    plain, _ = _comb(0)
    tick(world, 2)
    snap = world.snapshot()
    plain.restore(snap)                                     # the archive carries the declaration
    assert plain.soft.parameters['strandRevision'] == 1 and plain.snapshot() == snap
    tick(other, 2)
    assert other.digest() == world.digest()
    for w in (world, plain):
        w.soft.set_load('brain', 10, (2.125, 4.125, 7.8), (-3e-7, 0., 0.))
    tick(world)
    world.restore(snap)
    for w in (world,):
        w.soft.set_load('brain', 10, (2.125, 4.125, 7.8), (-3e-7, 0., 0.))
    for w in (world, plain):
        tick(w, 3)
    assert world.digest() == plain.digest()
    with pytest.raises(ValueError, match='strands 1'):
        world.soft.set_parameters({'solverRevision': 2})
    monkeypatch.setenv('RESECTIONLAB_NATIVE_STRANDS', '1')
    assert coupon()[1].parameters['strandRevision'] == 1
    monkeypatch.setenv('RESECTIONLAB_NATIVE_STRANDS', '2')
    with pytest.raises(ValueError, match='strand revision'):
        coupon()


# --- persistence and determinism ----------------------------------------------------------------------------------

def _loaded_world():
    size = (8, 8, 8)
    world, soft = coupon(size, nu=.495, prony=PRONY)
    declare_all(soft, size)
    c, h = face_box(size, 2, 0)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    soft.set_hold('brain', 2, (4., 4., 8.), (4., 4., 10.), .01)
    soft.set_contacts('brain', np.array([[2., 2., 8.]]), np.array([[0., 0., -1.]]), [-.05], [.05])
    return world, soft


def test_snapshot_restore_and_digest_mid_relaxation():
    world, soft = _loaded_world()
    tick(world, 10)
    _slab(world, 5.)
    tick(world, 3)
    bytes_ = world.snapshot()
    digest = world.digest()
    tick(world, 20)
    after = world.digest()
    u_after = soft.nodes('brain')['u']
    world.restore(bytes_)
    assert world.digest() == digest and world.snapshot() == bytes_
    tick(world, 20)
    assert world.digest() == after
    assert np.array_equal(soft.nodes('brain')['u'], u_after)
    # Into a fresh world of the same scene: the same continuation.
    other, other_soft = _loaded_world()
    other.restore(bytes_)
    tick(other, 20)
    assert other.digest() == after
    report = soft.report('brain')
    assert report['converged'] and report['activeContacts'] == 1 and report['contactForces'][0] > 0
    assert report['holds'][2][2] > 0


def _relaxing(monkeypatch, reference):
    """A held, pressed block relaxing through its 20 s Prony branch; (per-tick initial residuals, iterations, u)."""
    if reference:
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'soft-single-gram-schmidt')
    else:
        monkeypatch.delenv('RESECTIONLAB_REFERENCE_PATHS', raising=False)
    world, soft = _loaded_world()
    residuals, iterations = [], []
    for _ in range(120):
        world.tick()
        r = soft.report('brain')
        assert r['converged'] and r['residual'] <= 1e-8
        residuals.append(r['initialResidual'])
        iterations.append(r['totalIterations'])
    return np.asarray(residuals[40:]), np.asarray(iterations[40:]), soft.nodes('brain')['u']


def test_the_warm_start_projection_is_rank_revealing_on_near_duplicate_solutions(monkeypatch):
    # While a field relaxes slowly, u + h v and the last four solutions are nearly collinear. One modified
    # Gram-Schmidt pass then loses A-orthogonality and the "projection" can be far worse than the best in the span;
    # two passes with A w recomputed keep it a Galerkin projection (soft_solver.cpp, warm start).
    new_residual, new_iterations, u_new = _relaxing(monkeypatch, False)
    old_residual, old_iterations, u_old = _relaxing(monkeypatch, True)
    print(f'[S3 warm start] initial residual median {np.median(new_residual):.2e} (single pass {np.median(old_residual):.2e}), '
          f'iterations median {np.median(new_iterations)} (single pass {np.median(old_iterations)})')
    assert np.median(new_residual) <= np.median(old_residual)
    assert new_iterations.sum() <= old_iterations.sum()
    # Both converge every tick to the declared tolerance: the same field to well within 1e-6 relative.
    assert np.abs(u_new - u_old).max() <= 1e-6 * np.abs(u_old).max()


def test_same_inputs_give_the_same_bytes():
    digests = []
    for _ in range(2):
        world, soft = _loaded_world()
        tick(world, 6)
        _slab(world, 3.)
        tick(world, 6)
        digests.append(world.digest())
    assert digests[0] == digests[1]


def _published_soft(world, step, full):
    pub = native.Publication()
    world.publish(pub, step, full)
    return {d['name']: tuple(d[field].tobytes() for field in ('keys', 'rows', 'deleted'))
            for d in pub.take() if d['name'] in ('deformation', 'sourcePialBoundaryV1')}


@pytest.mark.parametrize('seed,edge', [(357, 1), (901, 2)])
def test_incremental_edits_equal_full_rebuild_and_fresh_restore(monkeypatch, seed, edge):
    """Compare the v2 archive and display deltas each tick, including a split, island, lost element,
    face vertex fallback, edits outside the active box, sliding ownership and journal overflow."""
    rng = np.random.default_rng(seed)
    size = (12, 8, 8)
    shape = tuple(x + 8 for x in size)

    def make(reference, workers):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'soft-full-rebuild,soft-repeat-ranges,soft-reproject-fields,soft-cover-cells' if reference else '')

        def floor(labels):
            labels[4:16, 4:12, 3] = 2

        vertices = np.array([[6., 4., 4.], [6.5, 4.5, 4.5], [5., 3., 3.], [8., 6., 8.]], np.float32)
        world, soft = coupon(size, cells_per_element=edge, prony=PRONY, sliding=(2,), extra_labels=floor,
                             pial=vertices + 3.5)
        soft.set_parameters({'workers': workers, 'permuteTasks': workers == 4})
        soft.set_density('brain', [1040.])
        soft.declare('brain', (6., 4., 4.), (4., 4., 4.))
        return world

    worlds = [make(False, 4), make(True, 1)]
    # Repeated elements, split samples on both sides of a cut, a face,
    # removed material and points outside the interpolated domain.
    query = np.array([[x, y, z] for x in (-2., 3.5, 5.375, 5.5, 5.625, 7., 8., 15.)
                      for y, z in ((4., 4.), (5., 5.), (5.125, 5.125), (5., 5.))])
    cells = np.arange(np.prod(shape)).reshape(shape)
    for step in range(129):
        if step == 40:
            fresh = make(False, 2)
            snapshot = worlds[0].snapshot()
            fresh.restore(snapshot)
            assert fresh.snapshot() == snapshot
            worlds.append(fresh)
            assert _published_soft(fresh, step, True) == _published_soft(worlds[0], step, True)
        target = (3., 4. + .01 * math.sin(step), 8.1)
        cell = int(rng.choice(cells[5:15, 4:12, 4:12].ravel()))
        bits = (1 << 64) - 1 if step % 7 == 0 else int(rng.bit_generator.random_raw())
        for w in worlds:
            w.soft.set_hold('brain', 1, (3., 4., 8.), target, .01)
            if step == 1:
                _slab(w, 5.5)
            elif step == 2:
                _slab(w, 8.)
            elif step == 3:
                w.grid.clear_solid({'kind': 'box', 'centre': [7., 5., 5.], 'half': [1.] * 3, 'axes': EYE}, None)
            elif step == 4:
                # Remove far-field support by editing a layer outside the declared domain.
                w.grid.clear_solid({'kind': 'box', 'centre': [1.5, 4., 4.], 'half': [.5, 4., 4.], 'axes': EYE}, None)
            elif step in (5, 6):
                for c in cells[6:8, 6:8, 3].ravel():
                    w.grid.set_owner(int(c), 9 if step == 5 else 0)
            elif step == 80:
                w.grid.set_journal_limit(1)
                _slab(w, 3.5)
                w.grid.set_journal_limit(65536)
            elif step:
                w.grid.clear(cell, bits)
            w.tick()
        baseline = worlds[0]
        report = baseline.soft.report('brain')
        if step == 1:
            assert report['splitElements'] > 0
        if step == 3:
            assert report['elements'] < (8 // edge) ** 3
        rows = _published_soft(baseline, step, step == 0)
        if step == 0:
            assert all(rows[k][1] for k in ('sourcePialBoundaryV1', 'deformation'))
        displacement = baseline.soft.displacement_at('brain', query).tobytes()
        for w in worlds[1:]:
            assert w.soft.displacement_at('brain', query).tobytes() == displacement, step
            assert w.snapshot() == baseline.snapshot(), step
            assert w.digest() == baseline.digest(), step
            assert _published_soft(w, step, step == 0) == rows, step
            for key, values in baseline.soft.supports('brain').items():
                assert values.tobytes() == w.soft.supports('brain')[key].tobytes(), (key, step)
    print(f'[U2c] {seed=} {edge=} final {baseline.digest()}')


def _threaded_run(workers, permute, waves=False):
    """A 16^3-element block (several multigrid levels, many row chunks) with a clamped base, a hold, a contact row and
    Prony history, cut through by a slab mid-run; returns the digest, displacements and the last reports. ``waves``
    replaces the hold and the row by a wavy plate of 361 rows whose sides change over several contact rounds a tick."""
    size = (16, 16, 16)
    world, soft = coupon(size, nu=.495, prony=PRONY, cells_per_element=1)
    soft.set_parameters({'workers': workers, 'permuteTasks': permute})
    declare_all(soft, size)
    c, h = face_box(size, 2, 0)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    soft.set_contacts('brain', np.array([[4., 4., 16.]]), np.array([[0., 0., -1.]]), [-.05], [.05])
    if waves:
        x, y = (g.ravel() for g in np.meshgrid(np.arange(1.25, 15., .75), np.arange(1.25, 15., .75), indexing='ij'))
    reports = []
    for i in range(12):
        if waves:
            soft.set_contacts('brain', np.stack([x, y, np.full(len(x), 16.)], 1), np.tile([0., 0., -1.], (len(x), 1)),
                              .05 * np.sin(.9 * x + .7 * i) * np.cos(.8 * y - .4 * i) - .02 * i, np.full(len(x), .05))
        else:
            soft.set_hold('brain', 2, (8., 8., 16.), (8., 8. + .1 * i, 16. + .15 * i), .01)
        if i == 6:
            _slab(world, 6.5, half_y=5., centre_y=8.)
        world.tick()
        reports.append(soft.report('brain'))
    return world.digest(), soft.nodes('brain')['u'], reports


def test_dense_contact_rank_assembly_preserves_each_tick(monkeypatch):
    """Overlapping rows on shared fine nodes and coarse pieces, before and after a slit."""
    def run(reference, workers, permute):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', reference)
        size = (8, 8, 8)
        world, soft = coupon(size, nu=.495, cells_per_element=1)
        soft.set_parameters({'workers': workers, 'permuteTasks': permute})
        declare_all(soft, size)
        centre, half = face_box(size, 2, 0)
        soft.set_dirichlet('brain', 1, centre, half, (0., 0., 0.))
        points = np.array([(x / 2, y / 2, 8.) for x in range(1, 16) for y in range(1, 16)])
        normals = np.array([(.6, 0., -.8), (0., -.6, -.8), (0., 0., -1.)] * 75)
        soft.set_contacts('brain', points, normals, np.full(len(points), -.05), np.full(len(points), .001))
        result = []
        for step in range(5):
            soft.set_hold('brain', 2, (5., 5., 8.), (5., 5. + .02 * step, 8.), .01)
            if step == 2:
                _slab(world, 2.5, half_y=2., centre_y=4.)
            world.tick()
            report = soft.report('brain')
            if step == 0:
                assert report['activeContacts'] >= 96 and report['levels'] >= 2
            if step == 2:
                assert report['splitElements'] > 0
            result.append((world.digest(), world.snapshot(), soft.nodes('brain')['u'].tobytes(),
                           report['roundIterations'], report['residual'], report['activeContacts']))
        return result

    expected = run('soft-serial-ranks', 4, False)
    assert run('soft-repeat-rank-bases', 4, True) == expected
    for workers, permute in ((1, False), (2, False), (4, True)):
        assert run('', workers, permute) == expected


def test_contact_changes_replay_shared_rows_in_order(monkeypatch):
    """Check every pressure decision, including rejected sets, across a cut and a restore."""
    def run(paths, workers):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        size = (8, 8, 8)
        world, soft = coupon(size, cells_per_element=1, prony=PRONY)
        soft.set_parameters({'workers': workers, 'permuteTasks': workers > 1})
        declare_all(soft, size)
        soft.set_dirichlet('brain', 1, *face_box(size, 2, 0), (0., 0., 0.))
        # 529 rows span four full projection chunks and one partial chunk.
        points = np.array([(x / 3, y / 3, 8.) for x in range(1, 24) for y in range(1, 24)])
        normals = np.array([[0., 0., -1.]] * len(points))
        soft.trace_contacts(True)
        results = []
        entered = released = 0
        for i, depth in enumerate((.08, .12, .04, .10, .01, .06)):
            if i == 2:
                _slab(world, 3.5, half_y=2.)
            if i == 4:
                world.restore(world.snapshot())
                soft.trace_contacts(True)
            soft.set_contacts('brain', points, normals, .01 * points[:, 1] - depth, np.full(len(points), .02))
            soft.set_hold('brain', 2, (4., 4., 8.), (4., 4., 8. + .02 * i), .05)
            world.tick()
            r = soft.report('brain')
            assert r['levels'] >= 3 and r['converged']
            rounds = soft.contact_trace('brain')['rounds']
            entered += sum(s['added'] for s in rounds)
            released += sum(s['removed'] for s in rounds)
            results.append((world.snapshot(), tuple(r['contactForces']),
                            [(s['activeRows'], s['changedRows'], s['cgSteps'], s['residual']) for s in rounds]))
        assert entered and released
        return results

    expected = run('soft-full-contact-assembly,soft-serial-gaps,soft-repeat-ranges', 1)
    assert run('', 1) == expected
    assert run('', 4) == expected


def test_pcg_ignores_converged_pieces_only_until_the_next_solve(monkeypatch):
    """Alternate the load across a complete slit, then press both sides and release one."""
    def run(reference, workers):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', reference)
        size = (12, 8, 8)
        world, soft = coupon(size, cells_per_element=1)
        soft.set_parameters({'workers': workers, 'permuteTasks': workers > 1})
        declare_all(soft, size)
        for side in (0, 1):
            centre, half = face_box(size, 0, side)
            soft.set_dirichlet('brain', side + 1, centre, half, (0., 0., 0.))
        _slab(world, 4.)
        points = np.array([[2., 2., 8.], [7., 3., 8.]])
        normals = np.array([[0., 0., -1.], [0., .6, -.8]])
        answers = []
        for gaps in ((-.05, 1.), (1., -.1), (-.02, -.04), (-.01, 1.)):
            soft.set_contacts('brain', points, normals, list(gaps), [.01, .05])
            world.tick()
            r = soft.report('brain')
            assert r['converged'] and r['levels'] >= 3
            answers.append((world.snapshot(), r['roundIterations'], r['totalIterations'],
                            r['residual'], tuple(r['contactForces'])))
        assert answers[0][-1][0] > 0. and answers[0][-1][1] == 0.
        assert answers[1][-1][0] == 0. and answers[1][-1][1] > 0.
        return answers

    reference = run('soft-all-components,soft-single-blocks,soft-dense-projection,soft-column-solve', 1)
    for workers in (1, 2, 4, 6, 8):
        assert run('', workers) == reference


def test_worker_count_and_task_order_do_not_change_the_bytes(monkeypatch):
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', '')
    digest, u, reports = _threaded_run(4, False)
    assert all(r['converged'] and r['residual'] <= 1e-8 for r in reports)
    assert reports[-1]['levels'] >= 3 and reports[-1]['splitElements'] > 0
    assert max(r['iterations'] for r in reports[2:]) < 60          # multigrid: tens of iterations, not hundreds
    assert reports[-1]['historyUsed'] >= 2                        # the warm start uses the recent solutions
    for reference in ('', 'soft-full-rebuild', 'soft-separate-history', 'soft-cycle-passes,pool-locked-dispatch',
                      'soft-scalar-kernels,soft-search-single-piece,pool-per-task-completion'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', reference)
        for workers, permute in ((1, False), (2, False), (4, True), (3, True), (4, False)):
            if not reference and (workers, permute) == (4, False):
                continue
            other_digest, other_u, other_reports = _threaded_run(workers, permute)
            assert other_digest == digest and np.array_equal(other_u, u), (reference, workers, permute)
            for key in ('initialResidual', 'residual', 'roundIterations', 'converged', 'activeContacts'):
                assert [r[key] for r in other_reports] == [r[key] for r in reports], (key, reference, workers, permute)


def test_contact_rounds_that_redo_only_changed_rows_equal_whole_rebuilds(monkeypatch):
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'soft-round-rebuild')
    digest, u, reports = _threaded_run(4, False, waves=True)
    assert all(r['converged'] for r in reports) and reports[-1]['levels'] >= 4 and reports[-1]['splitElements'] > 0
    assert min(r['rounds'] for r in reports) >= 4 and min(r['activeContacts'] for r in reports) >= 20
    for reference, workers, permute in (('', 1, False), ('', 4, False), ('', 3, True), ('soft-cycle-passes', 2, False)):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', reference)
        other_digest, other_u, other_reports = _threaded_run(workers, permute, waves=True)
        assert other_digest == digest and np.array_equal(other_u, u), (reference, workers, permute)
        for key in ('roundIterations', 'residual', 'activeContacts'):
            assert [r[key] for r in other_reports] == [r[key] for r in reports], (key, reference, workers, permute)


def test_independent_pcg_components_stop_and_wake_with_identical_histories(monkeypatch):
    """A complete cut leaves two clamped regions with different loads and convergence times."""
    def run(paths, workers, reverse):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        size = (12, 8, 8)
        world, soft = coupon(size, cells_per_element=1, nu=.495)
        soft.set_parameters({'workers': workers, 'permuteTasks': reverse})
        declare_all(soft, size)
        for side in (0, 1):
            centre, half = face_box(size, 0, side)
            soft.set_dirichlet('brain', side + 1, centre, half, (0., 0., 0.))
        _slab(world, 4.)
        history = []
        simultaneous = False
        for step in range(8):
            if step == 4:
                world.restore(world.snapshot())
            # First the right side alone. Wake the left during relaxation,
            # then load the other side again after the mid-run restore.
            soft.set_load('brain', 3, (10., 4., 5.), (0., 0., -1e-4 if step < 3 or step > 5 else 0.))
            if step >= 2:
                soft.set_load('brain', 4, (2., 4., 5.), (0., 3e-5 if step < 6 else 0., 0.))
            world.tick()
            r = soft.report('brain')
            assert r['converged'] and r['levels'] > 1
            simultaneous |= r['totalIterations'] > sum(r['roundIterations'])
            history.append((world.snapshot(), r['roundIterations'], r['totalIterations'],
                            r['initialResidual'], r['residual'], r['activeContacts']))
        assert simultaneous
        return history

    reference = run('soft-all-components,soft-dense-projection,soft-single-blocks', 1, False)
    assert run('soft-dense-projection', 4, False) == reference
    assert run('', 4, True) == reference
    assert run('', 1, False) == reference


def test_mass_is_off_without_a_declared_density_and_gravity_is_the_worlds():
    size = (8, 8, 8)
    world, soft = coupon(size, nu=.495, gravity=(0., 0., -9.81))
    declare_all(soft, size)
    c, h = face_box(size, 2, 0)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    assert 'gravity' not in soft.parameters and soft.density('brain') == [0.]
    with pytest.raises(ValueError, match='gravity'):
        soft.set_parameters({'gravity': [0., 0., -9.81]})
    tick(world)
    assert soft.report('brain')['maxDisplacementMm'] == 0.                  # no mass: no weight
    soft.set_density('brain', [1040.])
    tick(world, 200)
    report = soft.report('brain')
    weight = 1040. * 512e-9 * 9.81
    assert report['converged'] and report['heldNodes'] == 0
    # Damped by backward Euler, the block settles under its weight; the clamp carries it.
    assert abs(report['dirichlet'][1][2] - weight) / weight < .02
    assert soft.displacement_at('brain', np.array([[4., 4., 8.]]))[0, 2] < 0


# --- publication ---------------------------------------------------------------------------------------------------

def test_publication_of_deformation_and_pial_rows():
    size = (8, 8, 8)
    shape = tuple(n + 8 for n in size)
    vertices = np.array([3, 10, 11], np.uint32)
    ijk = np.array([[7.5, 7.5, 11.5], [9.25, 6.75, 11.5], [2., 2., 2.]], np.float32)   # two on the top face, one outside
    world, soft = coupon(size, nu=.495)
    scene_soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [E_GREY], 'poissonRatio': .495,
                               'cellsPerElement': 2}], 'pialVertices': vertices, 'pialIjk': ijk}
    labels = np.zeros(shape, np.uint16)
    labels[4:12, 4:12, 4:12] = 1
    affine = np.eye(4)
    affine[:3, 3] = -3.5
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none'}
    scene = native.Scene(labels, affine, [{'id': 1, 'material': 'soft_tissue'}], [], material, scene_soft)
    world = native.World(scene)
    soft = world.soft
    declare_all(soft, size)
    c, h = face_box(size, 2, 0)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    pub = native.Publication()
    world.publish(pub, 0, True)
    fields = {d['name']: d for d in pub.take()}
    assert fields['deformation']['full'] and len(fields['deformation']['keys']) == 0
    soft.set_hold('brain', 2, (4., 4., 8.), (4., 4., 9.), .01)
    tick(world)
    world.publish(pub, 1, False)
    fields = {d['name']: d for d in pub.take()}
    deformation = fields['deformation']
    assert deformation['width'] == 3 and len(deformation['keys']) > 400
    keys = np.asarray(deformation['keys'])
    rows = np.asarray(deformation['rows']).reshape(-1, 3)
    cell = int(np.ravel_multi_index((7, 7, 11), shape))
    centre = np.array([[3.5, 3.5, 7.5]])
    assert np.allclose(rows[list(keys).index(cell)], soft.displacement_at('brain', centre)[0], rtol=0, atol=1e-15)
    pial = fields['sourcePialBoundaryV1']
    assert pial['width'] == 4 and list(pial['keys']) == [3, 10]
    prow = np.asarray(pial['rows'], np.uint32).reshape(-1, 4)
    moved = soft.displacement_at('brain', ijk[:2].astype(float) - 3.5)
    expected = (ijk[:2].astype(float) + moved).astype(np.float32)
    assert np.array_equal(prow[:, 1:].view(np.float32), expected) and list(prow[:, 0]) == [3, 10]
    # Nothing changed: nothing published. Released: every row returns to rest and is erased.
    world.publish(pub, 2, False)
    assert pub.take() == []
    soft.remove('brain', 2)
    tick(world, 3)                       # elastic return (the first tick keeps the lagged rotations' second order)
    world.publish(pub, 3, False)
    fields = {d['name']: d for d in pub.take()}
    assert list(fields['sourcePialBoundaryV1']['deleted']) == [3, 10] and len(fields['sourcePialBoundaryV1']['keys']) == 0


def _drawn(fields, region, points):
    """The displacement (mm) that a reader of ``softPiecesV1`` and ``softNodesV1`` finds at rest points inside a retained sample (voxels)."""
    pieces = dict(zip(fields['softPiecesV1']['keys'].tolist(), np.asarray(fields['softPiecesV1']['rows'], np.uint32).reshape(-1, 25)))
    nodes = dict(zip(fields['softNodesV1']['keys'].tolist(), np.asarray(fields['softNodesV1']['rows'], np.uint32).reshape(-1, 3).view(np.float32)))
    out = []
    for p in points:
        sample = np.floor((np.asarray(p) + .5) * 4).astype(int)
        e, at = sample // 8, sample % 8
        bit = int((at[0] * 8 + at[1]) * 8 + at[2])
        mine = [row for key, row in pieces.items() if key >> 24 == region and int(row[0]) == e[0] | e[1] << 10 | e[2] << 20
                and int(row[9 + bit // 32]) >> bit % 32 & 1]
        assert len(mine) == 1, 'a retained sample belongs to one piece'
        t = (np.asarray(p) + .5) / 2 - e
        weight = [np.prod([t[a] if c >> 2 - a & 1 else 1 - t[a] for a in range(3)]) for c in range(8)]
        out.append(sum(w * nodes.get(int(n), np.zeros(3)) for w, n in zip(weight, mine[0][1:9])))
    return np.array(out)


def test_a_region_that_declares_it_publishes_its_pieces_and_nodes_and_both_lips_of_a_cut_are_read_apart():
    shape, affine = (16, 16, 16), np.eye(4)
    affine[:3, 3] = -3.5
    labels = np.zeros(shape, np.uint16)
    labels[4:12, 4:12, 4:12] = 1
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none'}
    region = {'name': 'brain', 'labels': [1], 'youngPa': [E_GREY], 'poissonRatio': .495, 'cellsPerElement': 2}
    digests = []
    for declared in (False, True):
        world = native.World(native.Scene(labels, affine, [{'id': 1, 'material': 'soft_tissue'}], [], material,
                                          {'regions': [{**region, **({'drawnElements': True} if declared else {})}]}))
        soft, pub, held = world.soft, native.Publication(), {}
        declare_all(soft, (8, 8, 8))
        soft.set_dirichlet('brain', 1, *face_box((8, 8, 8), 2, 0), (0., 0., 0.))
        # an incision one sample wide, half way through one row of elements, down to 2 mm above the floor
        world.grid.clear_solid({'kind': 'box', 'centre': [4.875, 4., 6.], 'half': [.13, 9., 4.], 'axes': EYE}, None)
        soft.set_hold('brain', 2, (6.5, 4., 7.), (7.5, 4., 7.), .05)
        for step in range(4):
            tick(world)
            world.publish(pub, step, step == 0)
            for d in pub.take():
                if d['name'] not in ('softNodesV1', 'softPiecesV1'):
                    continue
                rows = {} if d['full'] else dict(zip(held[d['name']]['keys'].tolist(), held[d['name']]['rows']))
                rows.update(zip(d['keys'].tolist(), np.asarray(d['rows'], np.uint32).reshape(-1, d['width'])))
                for key in d['deleted'].tolist():
                    rows.pop(key)
                keys = np.array(sorted(rows), int)
                held[d['name']] = {'keys': keys, 'rows': np.array([rows[k] for k in keys], np.uint32)}
        digests.append(world.digest())
        if not declared:
            assert not held, 'a region that does not ask for it publishes no such field'
            continue
        # voxels; the kerf is the sample from 8.25 to 8.5
        points = np.array([[8.1, y, z] for y in (4.2, 7.6, 11.1) for z in (8.1, 11.4)] + [[8.6, y, z] for y in (4.2, 7.6, 11.1) for z in (8.1, 11.4)])
        drawn, engine = _drawn(held, 0, points), soft.displacement_at('brain', points - 3.5)
        assert np.allclose(drawn, engine, rtol=0, atol=1e-6)
        assert (drawn[6:, 0] - drawn[:6, 0]).min() > .02, 'the lips stand apart as far as the world has them'
        # A saved world is drawn before its first tick, by a new world and by one that holds nodes already.
        saved, fresh = world.snapshot(), native.World(native.Scene(labels, affine, [{'id': 1, 'material': 'soft_tissue'}], [], material,
                                                                   {'regions': [{**region, 'drawnElements': True}]}))
        for reader in (fresh, world):
            reader.restore(saved)
            pub = native.Publication()
            reader.publish(pub, 9, True)
            assert np.allclose(_drawn({d['name']: d for d in pub.take()}, 0, points), engine, rtol=0, atol=1e-6)
            assert reader.digest() == digests[1]
    assert digests[0] == digests[1], 'what is published for the drawing is not state'


def test_soft_publication_reference_on_shared_pia_and_skipped_samples(monkeypatch):
    labels = np.zeros((16, 16, 16), np.uint16)
    labels[4:8, 4:12, 4:12] = 1
    labels[8:12, 4:12, 4:12] = 3
    affine = np.eye(4)
    affine[:3, 3] = -3.5
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none'}
    # The vertices' keys interleave across the regions. Vertex 9 sits on
    # their shared element face and both regions may move it.
    ijk = [[10.5, 7.5, 11.5], [6.5, 7.5, 11.5], [7.5, 7.5, 11.5], [10.5, 8.5, 11.5]]
    soft_scene = {
        'pialVertices': np.array([2, 4, 9, 12], np.uint32),
        'pialIjk': np.array(ijk, np.float32),
        'regions': [{'name': name, 'labels': [label], 'youngPa': [E_GREY], 'poissonRatio': .495,
                     'cellsPerElement': 2} for label, name in ((1, 'left'), (3, 'right'))],
    }
    region_metadata = [{'id': label, 'material': 'soft_tissue'} for label in (1, 3)]
    scene = native.Scene(labels, affine, region_metadata, [], material, soft_scene)
    worlds = []
    for paths in ('', 'soft-publication-map'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        world = native.World(scene)
        for name in ('left', 'right'):
            world.soft.declare(name, (4., 4., 4.), (5., 5., 5.))
        worlds.append(world)
    fields = ('sourcePialBoundaryV1', 'deformation')

    def publish(world, revision, full):
        publication = native.Publication()
        world.publish(publication, revision, full)
        rows = [d for d in publication.take() if d['name'] in fields]
        return {d['name']: (d['revision'], d['full'], *(d[k].tobytes() for k in ('keys', 'rows', 'deleted')))
                for d in rows}

    def compare(revision, full=False):
        assert worlds[0].snapshot() == worlds[1].snapshot()
        left = publish(worlds[0], revision, full)
        assert left == publish(worlds[1], revision, full)
        return left

    def move(right):
        for world in worlds:
            for name, x in (('left', -.125), ('right', right)):
                world.soft.set_dirichlet(name, 4, (4., 4., 4.), (5., 5., 5.), (x, 0., 0.))
            world.tick()

    start = [w.snapshot() for w in worlds]
    assert all(compare(0, True)[name][2] == b'' for name in fields)
    move(.25)
    row = compare(1)['sourcePialBoundaryV1']
    assert np.frombuffer(row[2], np.int64).tolist() == [2, 4, 9, 12]
    moved = np.frombuffer(row[3], np.uint32).reshape(-1, 4)[:, 1:].view(np.float32)
    assert list(moved[:, 0]) == [10.75, 6.375, 7.75, 10.75]
    assert compare(2) == {}

    move(.5)
    move(.75)
    assert compare(3)['sourcePialBoundaryV1'][3]
    for world in worlds:
        for index in np.argwhere(labels == 3):
            cell = int(np.ravel_multi_index(index, labels.shape))
            world.grid.clear(cell, (1 << 64) - 1)
        world.tick()
    after_edit = compare(4)['sourcePialBoundaryV1']
    assert np.frombuffer(after_edit[4], np.int64).tolist() == [2, 12]
    # Now the earlier region owns the formerly shared vertex.
    rows = np.frombuffer(after_edit[3], np.uint32).reshape(-1, 4)
    assert np.frombuffer(after_edit[2], np.int64).tolist() == [9]
    assert rows[0, 1:].view(np.float32)[0] == 7.375
    assert compare(5, True)['sourcePialBoundaryV1'][1]
    for world, snapshot in zip(worlds, start, strict=True):
        world.restore(snapshot)
    assert all(compare(6, True)[name][2] == b'' for name in fields)


# --- the real prepared start (optional local data) ----------------------------------------------------------------

_opened = {}
CACHE = ROOT / 'testcases/outputs/physics-material-cache'   # git-ignored: the scene-static pia table


def _start():
    """(engine, scene, site point, outward unit vector, hold point, Frazier hold stiffness) of the prepared start."""
    import tempfile
    from sandbox_start import SANDBOX_START
    if not Path(SANDBOX_START).exists():
        pytest.skip(f'local Sandbox start absent: {SANDBOX_START}')
    if 'start' not in _opened:
        from resectionlab.desktop_bridge import BridgeSession, _Request
        from resectionlab import surgical_tissue_mechanics_v4 as v4
        from resectionlab.surgical_tool_profiles import frazier_suction_mouth
        session = BridgeSession(Path(tempfile.mkdtemp()))
        try:
            ident = session.execute('loadCase', {'path': str(Path(SANDBOX_START).resolve())}, _Request('t'),
                                    lambda *a, **k: None)['caseHash']
            session.execute('surgicalRehearsal', {'caseHash': ident, 'command': 'resumeSavedState',
                                                  'practiceHistory': 'selected'}, _Request('t'), lambda *a, **k: None)
            engine = session.surgical_sessions[ident][1].fork()
        finally:
            session.close()
        scene = physics_world.scene_from_engine(engine, cache=CACHE)
        site = json.loads((Path(SANDBOX_START).parent / 'registered-site.json').read_text())
        point = np.asarray(site['posedPiaRasMm'], float)
        outward = np.asarray(site['cusaStandoffRasMm'], float) - point
        outward /= np.linalg.norm(outward)
        voxel = np.linalg.solve(engine.scene.affine, np.r_[point, 1.])[:3]
        held = engine.scene.affine[:3, :3] @ np.rint(voxel) + engine.scene.affine[:3, 3]   # the site's cell centre
        law = engine.state[v4.FIELD]['material']
        k = v4.suction_hold_stiffness(law['youngsModulusPa']['grey'], law['poissonRatio'],
                                      frazier_suction_mouth().inner_radius_mm)
        _opened['start'] = engine, scene, point, outward, held, k
    return _opened['start']


def _start_world(engine, scene):
    world = native.World(scene, physics_world.hands_from_engine(engine))
    for body, cells in physics_world.moved_body_cells(engine).items():   # the opened dura and the parked bone flap
        for cell in cells:
            world.grid.set_owner(int(cell), body)
    return world


def _python_hold(engine, held, pull, k, ticks):
    """The Python engine's revision-4 Hex8 patch of the start's declaration (same box, supports and law) with one
    cell-centre hold spring: the reaction (N) per tick (v4.build, equilibrium_terms, CoupledSolver, update_memory)."""
    from scipy import sparse
    from resectionlab import surgical_tissue_mechanics_v4 as v4
    law = engine.state[v4.FIELD]['material']
    model, data = v4.build(engine)
    voxel = np.rint(np.linalg.solve(engine.scene.affine, np.r_[held, 1.])[:3]).astype(int)
    N = data['interpolation'][data['rows'][int(np.ravel_multi_index(tuple(voxel), engine.scene.shape))]].toarray().ravel()
    u = np.zeros(3 * model.n)
    z = np.zeros((len(law['prony']), len(model.elements), 8, 3))
    stopped = np.repeat(data['floating'], 3)
    out = []
    for _ in range(ticks):
        rot = model.rotations(u)
        mu_eff, rhs, gammas = v4.equilibrium_terms(model, law, z, rot, DT)
        scale = 1. + sum(g * r for g, (r, _) in zip(gammas, law['prony']))
        robin = law['robinCoefficient'] * scale * data['robinMuArea'] / data['robinDistance']
        extra = (sparse.diags(np.repeat(robin, 3)) + scale * data['sliding'] +
                 sparse.kron(sparse.csr_matrix(np.outer(N, N)) * k, np.eye(3)))
        u, _, _ = v4.CoupledSolver(model, extra).solve(rot, mu_eff, model.kappa, rhs + np.kron(N, k * pull), u,
                                                        stopped=stopped, structural=stopped)
        z = v4.update_memory(model, z, u, rot, gammas)
        out.append(k * (pull - N @ u.reshape(-1, 3)))
    return out, len(model.elements), int((data['robinMuArea'] > 0).sum()), int(data['sliding'].nnz // 9)


@pytest.mark.parametrize('revision, check_first', [(6, True), (None, False), pytest.param(None, True, marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason='Shear viscosity raises the first reaction to 3.710 mN vs 2.921 mN without it (+27.0%)'))])
def test_real_start_hold_pulled_two_millimetres_at_the_registered_site(revision, check_first):
    """The Python patch has no viscosity: it is revision 6's law from the first tick, and revision 7's after the transient."""
    engine, scene, point, outward, held, k = _start()
    world = _start_world(engine, scene)
    soft = world.soft
    assert soft.regions == ['brain', 'scalp', 'dura']   # the brain first; the P3a layers after it
    assert soft.parameters['failureRevision'] == 7
    if revision is not None:
        soft.set_parameters({'failureRevision': revision})
    region = soft.region_input('brain')
    labels = {int(r['id']): r for r in engine.scene.regions}
    assert all(labels[l]['material'] in ('soft_tissue', 'tumor') and 'scalp' not in labels[l]['name'].lower()
               for l in region['labels'])
    assert region['cellsPerElement'] == 2 and region['poissonRatio'] == .495 and region['prony'] == [(1., .3), (.5, 20.)]
    soft.declare('brain', point, (6., 6., 6.))                  # the start's own Hex8 declaration
    pull = 2. * outward
    soft.set_hold('brain', 1, held, held + pull, k)
    native_reactions = []
    for _ in range(40):
        world.tick()
        report = soft.report('brain')
        assert report['converged'] and report['heldNodes'] == 0
        native_reactions.append(np.asarray(report['holds'][1]))
    # Displacement decays away from the hold (into the brain).
    depth = [np.linalg.norm(soft.displacement_at('brain', (held - outward * d)[None])[0]) for d in (0., 2., 4., 6.)]
    assert all(a > b for a, b in zip(depth, depth[1:]))
    python, elements, robin, sliding = _python_hold(engine, held, pull, k, 40)
    first, last = (np.linalg.norm(native_reactions[i]) / np.linalg.norm(python[i]) - 1. for i in (0, 39))
    print(f'[U2 real start] hold k {k:.4e} N/mm pulled 2 mm: native |R| {np.linalg.norm(native_reactions[0]):.4e} N at '
          f'tick 1, {np.linalg.norm(native_reactions[39]):.4e} N at 1 s (elements {report["elements"]}, PCG '
          f'{report["iterations"]}); Python patch {np.linalg.norm(python[0]):.4e} N, {np.linalg.norm(python[39]):.4e} N '
          f'(elements {elements}, far-field nodes {robin}, sliding nodes {sliding}); relative difference {first:+.3f}, '
          f'{last:+.3f}; displacement by depth 0/2/4/6 mm {[round(d, 4) for d in depth]}')
    assert abs(last) < .25
    if check_first:
        assert abs(first) < .25


def test_real_start_bone_and_dura_faces_only_slide():
    engine, scene, point, outward, held, k = _start()
    world = _start_world(engine, scene)
    world.soft.set_parameters({'couplingRevision': 1})
    soft = world.soft
    soft.declare('brain', point - outward * 6., (12., 12., 12.))
    soft.set_hold('brain', 1, held - outward * 4., held - outward * 4. + 2. * outward, 10 * k)
    tick(world, 5)
    assert soft.report('brain')['converged']
    supports = soft.supports('brain')
    u = soft.nodes('brain')['u']
    rows = np.flatnonzero(np.abs(supports['sliding']).sum(axis=(1, 2)) > 0)
    assert len(rows) > 20
    ratios = []
    for n in rows:
        values, vectors = np.linalg.eigh(supports['sliding'][n])
        constrained = vectors[:, values > 1e-2 * values[-1]]   # the face normals the node is held along
        if np.linalg.norm(u[n]) > 1e-4:
            ratios.append(np.linalg.norm(constrained.T @ u[n]) / np.linalg.norm(u[n]))
    print(f'[U2 real start] sliding nodes {len(rows)}, moving {len(ratios)}: |n.u|/|u| median {np.median(ratios):.4f} '
          f'max {np.max(ratios):.4f}')
    assert len(ratios) > 5 and np.median(ratios) < .1           # a penalty (100 mu): normal motion is small, not zero


def _tick_times(engine, scene, point, outward, held, k, half, workers, permute=False):
    """Tick times by stage at one active size: at rest, under a moving hold (2 mm over 0.5 s, then held) and on the
    tick after a cut; returns the timings and the final node displacements (for the determinism comparison)."""
    world = _start_world(engine, scene)
    soft = world.soft
    soft.set_parameters({'maxElements': 20000, 'workers': workers, 'permuteTasks': permute})
    soft.declare('brain', point - outward * half * .6, (half, half, half))
    world.tick()
    out = {'elements': soft.report('brain')['elements'], 'rest': [], 'moving': [], 'iterations': [], 'stages': []}
    for _ in range(20):
        t = time.perf_counter()
        world.tick()
        out['rest'].append(time.perf_counter() - t)
    for i in range(30):
        soft.set_hold('brain', 1, held, held + outward * 2. * min(1., (i + 1) / 20.), k)
        t = time.perf_counter()
        world.tick()
        out['moving'].append(time.perf_counter() - t)
        report = soft.report('brain')
        assert report['converged'] and report['residual'] <= 1e-8
        out['iterations'].append(report['iterations'])
        out['stages'].append(report['ms'])
    world.grid.clear_solid({'kind': 'capsule', 'a': list(held + outward), 'b': list(held - outward * 3.),
                            'radius': 1.}, None)
    t = time.perf_counter()
    world.tick()
    out['cut'] = time.perf_counter() - t
    out['cutReport'] = soft.report('brain')
    assert out['cutReport']['converged']
    out['u'] = soft.nodes('brain')['u']
    out['digest'] = world.digest()
    return out


@pytest.mark.skipif(os.environ.get('RESECTIONLAB_SOFT_PERF') != '1', reason='set RESECTIONLAB_SOFT_PERF=1 (slow)')
@pytest.mark.parametrize('half', [12., 18., 23.])
def test_real_start_tick_times(half):
    """Tick time by active size and worker count; 1, 2 and 4 workers and a reversed task order give the same bytes."""
    engine, scene, point, outward, held, k = _start()
    runs = {}
    for workers, permute in ((4, False), (1, False), (2, False), (4, True)):
        runs[(workers, permute)] = _tick_times(engine, scene, point, outward, held, k, half, workers, permute)
    base = runs[(4, False)]
    for key, run in runs.items():
        assert np.array_equal(run['u'], base['u']) and run['digest'] == base['digest'], key
    for (workers, permute), run in runs.items():
        if permute:
            continue
        moving = 1e3 * np.asarray(run['moving'])
        stages = {name: np.median([s[name] for s in run['stages']]) for name in run['stages'][0]}
        cut = run['cutReport']
        print(f'[U2b perf] elements {run["elements"]} workers {workers}: rest median {1e3 * np.median(run["rest"]):.3f} ms; '
              f'moving hold median {np.median(moving):.1f} ms p95 {np.percentile(moving, 95):.1f} max {moving.max():.1f} '
              f'(stages: ' + ', '.join(f'{n} {v:.2f}' for n, v in stages.items()) + f'), PCG median '
              f'{int(np.median(run["iterations"]))} max {max(run["iterations"])}; tick after a cut {1e3 * run["cut"]:.1f} ms '
              f'({cut["splitElements"]} split, PCG {cut["iterations"]}, levels {cut["levels"]}, stages: '
              + ', '.join(f'{n} {v:.1f}' for n, v in cut['ms'].items()) + f'); load {os.getloadavg()[0]:.2f}')


def test_last_round_contact_change_is_counted_as_unconverged():
    world, soft = coupon()
    soft.set_parameters({'failureRevision': 3})   # the law this test checks (not the default of new worlds)
    declare_all(soft, (8, 8, 8))
    soft.set_parameters({'contactRounds': 1})
    soft.set_contacts('brain', np.array([[4., 4., 8.]]), np.array([[0., 0., -1.]]), [-.1], [.05])
    world.tick()
    report = soft.report('brain')
    assert report['roundIterations'] == [0]  # zero RHS until the row activates
    assert not report['converged'] and report['unconvergedTicks'] == 1
    assert report['fallback'] and report['fallbackTicks'] == 1
    assert report['contactForces'] == [0.] and report['activeContacts'] == 0


def test_failed_step_arrests_motion_and_relaxes_held_strain_for_the_whole_tick():
    # Two identical shear holds. Force the second tick's contact set to change
    # on the last permitted round in just one world. The next shear reaction
    # must include the same amount of Maxwell relaxation in both.
    size = (4, 4, 4)
    forces = []
    for fail in (False, True):
        world, soft = coupon(size, prony=PRONY)
        soft.set_parameters({'failureRevision': 3})   # the law this test checks (not the default of new worlds)
        declare_all(soft, size)
        soft.sync(world)
        rows = prescribe(soft, size, lambda x: (.01*x[2], 0., 0.))
        world.tick()
        before = soft.nodes('brain')['u'].copy()
        if fail:
            soft.set_parameters({'contactRounds': 1})
            soft.set_contacts('brain', np.array([[2., 2., 4.]]), np.array([[0., 0., -1.]]), [-.1], [.05])
        world.tick()
        assert world.sim_seconds == .05
        report = soft.report('brain')
        assert report['fallback'] == fail
        if fail:
            assert not report['dirichlet'] and report['contactForces'] == [0.]
            assert np.array_equal(soft.nodes('brain')['u'], before)
            assert not np.any(soft.nodes('brain')['v'])
            soft.set_parameters({'contactRounds': 24})
            soft.set_contacts('brain', np.empty((0, 3)), np.empty((0, 3)), [], [])
        snap = world.snapshot()
        world.restore(snap)
        assert world.snapshot() == snap
        world.tick()
        assert soft.report('brain')['converged'] and soft.report('brain')['fallbackTicks'] == int(fail)
        forces.append(top_force(soft, rows, size)[0])
    assert forces[0] > 0. and forces[1] == pytest.approx(forces[0], rel=1e-8)


def test_massless_detached_piece_under_one_contact_keeps_its_free_modes():
    world, soft = coupon((2, 2, 2))
    declare_all(soft, (2, 2, 2))
    # With no other support, the minimum-motion solution at the centroid is a rigid translation.
    soft.set_contacts('brain', np.array([[1., 1., 1.]]), np.array([[0., 0., -1.]]), [-.1], [.05])
    world.tick()
    r = soft.report('brain')
    assert r['converged'] and r['residual'] <= 1e-8
    assert np.max(np.abs(soft.nodes('brain')['u'] - [0., 0., -.1])) < 1e-9


def test_opposing_contacts_on_a_free_piece_still_solve_for_compression():
    world, soft = coupon((2, 2, 2))
    declare_all(soft, (2, 2, 2))
    # No rigid translation can clear both planes. On the second tick the rows are warm.
    soft.set_contacts('brain', np.array([[1., 1., 0.], [1., 1., 2.]]),
                      np.array([[0., 0., 1.], [0., 0., -1.]]), [-.1, -.1], [.05, .05])
    for _ in range(2):
        world.tick()
        r = soft.report('brain')
        assert r['converged'] and r['residual'] <= 1e-8
        assert r['heldNodes'] == 0 and r['activeContacts'] == 2
        a, b = r['contactForces']
        assert a > 0. and a == pytest.approx(b, rel=1e-8)


@pytest.mark.parametrize('failure, law', [
    (6, 1), (6, 2),
    pytest.param(None, 1, marks=pytest.mark.xfail(
        strict=True, raises=AssertionError, reason='Late rotations leave 2.97e-07 mm of artificial bending (old control >0.1 mm)')),
    pytest.param(None, 2, marks=pytest.mark.xfail(
        strict=True, raises=AssertionError, reason='Late rotations need zero extra iterations in 130 ticks (peak 2.97e-7 mm)')),
])
def test_rotation_consistency_in_tension_and_legacy_restore(failure, law):
    """Q2. A clamped strip contracts on both faces. Only motion of the mid-plane is bending."""
    def pull(size, revision, workers, permute=False):
        world, soft = coupon(size, spacing=.34, cells_per_element=1, young=70e6, nu=.45)
        old = world.snapshot()
        # Failure 7 turns the elements later, which alone holds down the bending that law 1 invents.
        if failure is not None:
            soft.set_parameters({'failureRevision': failure})
        soft.set_parameters({'lawRevision': revision, 'workers': workers, 'permuteTasks': permute})
        declare_all(soft, size, .34)
        soft.set_dirichlet('brain', 1, *face_box(size, 0, 0, .34), (0., 0., 0.))
        moving = face_box(size, 0, 1, .34)
        peak = extra = 0
        for i in range(1, 131):
            soft.set_dirichlet('brain', 2, *moving, (.11 * .34 * size[0] * i / 130., 0., 0.))
            world.tick()
            r = soft.report('brain')
            assert r['converged']
            if revision == 2:
                assert r['rotationIncrement'] <= .001
            extra += r['rotationIterations']
            nodes = soft.nodes('brain')
            mid = np.isclose(nodes['rest'][:, 2], .17 * size[2])
            peak = max(peak, np.abs(nodes['u'][mid, 2]).max(initial=0.))
            if i == 85:
                checkpoint = world.snapshot()
                world.restore(old)
                assert soft.parameters['lawRevision'] == 1 and world.snapshot() == old
                world.restore(checkpoint)
                assert soft.parameters['lawRevision'] == revision
        return peak, extra, world.digest()

    assert pull((1, 1, 1), law, 1)[:2] == (0., 0)
    size = (29, 12, 2)
    if law == 1:
        assert pull(size, 1, 2)[0] > .1
    else:
        peak, extra, digest = pull(size, 2, 1)
        assert pull(size, 2, 4, True) == (peak, extra, digest)
        assert peak < .005 and 0 < extra < 130


def test_tensile_tear_without_tool_is_a_single_plane_and_unloads_after_split():
    size = (8, 2, 2)
    world, soft = coupon(size, cells_per_element=1, nu=0.)
    soft.set_parameters({'lawRevision': 3})
    declare_all(soft, size)
    soft.set_dirichlet('brain', 1, *face_box(size, 0, 0), (0., 0., 0.))
    moving = face_box(size, 0, 1)
    limit = soft.region_input('brain')['tensileTearStrain']
    soft.set_dirichlet('brain', 2, *moving, ((limit - .001) * size[0], 0., 0.))
    world.tick()
    assert not world.cutting.ledger()['lacerated']
    soft.set_dirichlet('brain', 2, *moving, ((limit + .001) * size[0], 0., 0.))
    before = world.snapshot()
    world.tick()
    force = soft.report('brain')['dirichlet'][2][0]
    causes = world.cutting.ledger()['lacerated']
    assert force > 0. and len(causes) == 4 and set(causes.values()) == {8}
    world.tick()
    assert soft.report('brain')['splitElements'] == 4
    assert abs(soft.report('brain')['dirichlet'][2][0]) < .01 * force
    assert world.cutting.ledger()['lacerated'] == causes
    digest = world.digest()
    world.restore(before)
    tick(world, 2)
    assert world.digest() == digest


def test_an_elastic_layer_with_a_viscosity_comes_back_in_its_own_time():
    """``viscositySeconds``: a strip that is let go keeps v / (v + dt) of its bend each tick, and it bends as far under a held pull."""
    size, tip = (16, 4, 2), np.array([[15.5, 2., 1.]])
    bend = {}
    for viscosity in (0., .05, .1):
        world, soft = coupon(size, young=4.4e6, nu=.45, law=dict(viscositySeconds=viscosity, tensileTearStrain=0.))
        declare_all(soft, size)
        soft.set_dirichlet('brain', 1, *face_box(size, 0, 0), (0., 0., 0.))
        soft.set_hold('brain', 2, (15.5, 2., 1.), (15.5, 2., 21.), .0002)
        rows = []
        for step in range(130):
            if step == 120:
                soft.remove('brain', 2)
            world.tick()
            rows.append(soft.displacement_at('brain', tip)[0, 2])
        bend[viscosity] = np.array(rows)
    assert bend[0.][119] > .3
    for viscosity in (.05, .1):
        z = bend[viscosity]
        assert z[0] < .5 * bend[0.][0]
        assert z[119] == pytest.approx(bend[0.][119], rel=.01)
        assert z[121:125] / z[120:124] == pytest.approx([viscosity / (viscosity + .025)] * 4, rel=.05)
    assert abs(bend[0.][120]) < .05 * bend[0.][119]


def test_reduced_gauge_necks_and_tears_at_the_local_material_limit():
    """A 2 mm gauge between 6 mm shoulders concentrates the tensile strain without any hand."""
    size = (12, 6, 2)
    margin = 4

    def narrow(labels):
        # Four cells along the gauge, two across and two through.
        gauge = labels[margin + 4:margin + 8, margin:margin + 6, :]
        gauge[:, :2, :] = gauge[:, 4:, :] = 0

    world, soft = coupon(size, cells_per_element=1, nu=.45, margin=margin, extra_labels=narrow)
    soft.set_parameters({'lawRevision': 3})
    declare_all(soft, size)
    soft.set_dirichlet('brain', 1, *face_box(size, 0, 0), (0., 0., 0.))
    moving = face_box(size, 0, 1)
    limit = soft.region_input('brain')['tensileTearStrain']
    for step in range(1, 251):
        nominal = .001 * step
        soft.set_dirichlet('brain', 2, *moving, (nominal * size[0], 0., 0.))
        world.tick()
        report = soft.report('brain')
        assert report['converged']
        strain = soft.strains('brain')['tensile'].max()
        tears = world.cutting.ledger()['lacerated']
        if tears:
            break
        assert strain <= limit
    assert nominal < limit < strain < limit + .002
    points = np.array([[6., 2., 1.], [6., 4., 1.], [2., 0., 1.], [2., 6., 1.]])
    y = soft.displacement_at('brain', points)[:, 1]
    assert (y[0] - y[1]) / 2 > (y[2] - y[3]) / 6 > 0.
    assert len(tears) == 4 and set(tears.values()) == {8}
    ijk = np.array(np.unravel_index(list(tears), np.array(size) + 2 * margin)) - margin
    assert len(set(ijk[0])) == 1 and 4 <= ijk[0, 0] < 8
    world.tick()
    assert world.cutting.ledger()['lacerated'] == tears
    assert abs(soft.report('brain')['dirichlet'][2][0]) < .01 * report['dirichlet'][2][0]


@pytest.mark.parametrize('alpha', [-25.3, -24.3, -18.7, -19., 2., 5.])
def test_ogden_consistent_tangent_and_small_strain_limit(alpha):
    edges = np.array([[1., .18, 0.], [0., .8, -.2], [.04, .1, 1.3]])
    ref = native.hex8_reference(edges)
    mu, nu = 1.43, .495
    bulk = 2 * mu * (1 + nu) / (3 * (1 - 2 * nu))
    rng = np.random.default_rng(174)
    memory = np.zeros((8, 3, 3))

    def law(u):
        f, k = native.hex8_ogden(edges, u, mu, alpha, bulk, memory)
        return f.reshape(-1), k

    def rel(a, b):
        return np.linalg.norm(a - b) / np.linalg.norm(b)

    rest = ref['rest']
    linear = mu * ref['kdev'] + bulk * ref['kvol']
    u = 1e-6 * rest[:, [1, 2, 0]]
    fp, kp = law(u)
    fm, km = law(-u)
    # Extract the linear term at +/- 1e-6. The one-sided stress also has a quadratic term.
    df = rel(.5 * (fp - fm), linear @ u.ravel())
    dk = rel(.5 * (kp + km), linear)
    assert max(df, dk) < 1e-9
    print('alpha, centred F/K, one-sided F/K', alpha, df, dk, rel(fp, linear @ u.ravel()), rel(kp, linear))
    memory = rng.normal(0, .1, memory.shape)
    memory += memory.transpose(0, 2, 1).copy()
    errors = []
    for u in [rest * 0, rest * [.04, .04, -.08], *(rng.normal(0, .07, rest.shape) for _ in range(4))]:
        _, k = law(u)
        columns = [(law(u + h)[0] - law(u - h)[0]) / 2e-6 for h in np.eye(24).reshape(24, 8, 3) * 1e-6]
        errors.append(rel(k, np.array(columns).T))
        assert np.array_equal(k, k.T)
    print('worst FD', max(errors))
    assert max(errors) < 1e-6
    with pytest.raises(ValueError, match='invalid deformation'):
        law(rest * [-2, 0, 0])


def test_ogden_newton_restore_and_invalid_trial():
    size = (4, 4, 4)
    world, soft = uniaxial(size, strain=-.03, alpha=-19., prony=PRONY)
    report = soft.report('brain')
    history = report['newtonResiduals']
    print('loaded block Newton residuals', history)
    assert report['materialLaw'] == soft.region_input('brain')['materialLaw'] == 'ogden-1'
    assert soft.region_input('brain')['ogdenAlpha'] == [-19.]
    assert report['converged'] and report['residual'] <= 1e-8
    assert len(history) >= 3 and history[-1] / history[0] < 1e-8
    snapshot = world.snapshot()
    tick(world, 4)
    other, restored = coupon(size, alpha=-19., prony=PRONY)
    other.restore(snapshot)
    assert other.snapshot() == snapshot
    restored.set_parameters({'workers': 2, 'permuteTasks': True})
    tick(other, 4)
    assert other.snapshot() == world.snapshot()
    soft.set_dirichlet('brain', 20, *face_box(size, 2, 1), (0., 0., -5.), 4)
    before = soft.nodes('brain')['u']
    tick(world)
    report = soft.report('brain')
    assert not report['converged'] and report['invalidTrials']
    assert report['fallback'] and not np.any(soft.nodes('brain')['v'])
    assert np.array_equal(soft.nodes('brain')['u'], before)
    with pytest.raises(ValueError):
        coupon(size, alpha=0.)


def test_ogden_rigid_rotation_and_material_history_are_objective():
    edges = np.diag([1., 2., 1.5])
    rest = native.hex8_reference(edges)['rest']
    rotation = np.array([[0., 1., 0.], [-1., 0., 0.], [0., 0., 1.]])
    u = rest * [.03, -.01, .02]
    memory = np.tile(np.diag([.1, -.1, 0.]), (8, 1, 1))

    def force(displacement, z):
        return native.hex8_ogden(edges, displacement, 1., -19., 100., z)[0]

    assert np.linalg.norm(force(rest @ rotation - rest, memory * 0)) < 1e-12
    assert np.allclose(force((rest + u) @ rotation - rest, memory), force(u, memory) @ rotation, atol=1e-12, rtol=0)


def test_ogden_rest_is_exact_and_snapshots_are_scene_bound():
    world, soft = coupon(alpha=-19., prony=PRONY)
    declare_all(soft, (8, 8, 8))
    tick(world)
    u = soft.nodes('brain')['u']
    assert np.array_equal(u, np.zeros_like(u))
    tick(world, 20)
    assert np.array_equal(soft.nodes('brain')['u'], u)
    assert soft.report('brain')['rounds'] == 0
    for alpha in (None, -18.7):
        other, _ = coupon(alpha=alpha, prony=PRONY)
        with pytest.raises(ValueError, match='another scene'):
            other.restore(world.snapshot())


# --- S8: restore at every tick boundary of recorded sessions, under both solver revisions -----------------------------
# Local recordings (not in Git): S4's CUSA cut session under testcases/, and the A4 full1050 app episode on the owner's
# drive (skipped when it is not mounted). The app window holds the tick (4,345) where a restore once lost the fluid's
# tissue intrusion.
RESTORE_WINDOWS = [
    (Path(__file__).resolve().parents[1] / 'testcases/outputs/sandbox-20261214/s3/recordings/workload', 320, 420),
    (Path('/Volumes/shafrir/old coding projects/RessectionLabData/qc/sandbox-20261214/a4/recordings/full1050/'
          '20261215T100136-surgical-d816655b-5995-497e-9232-599e8ad34d84'), 4330, 4360),
    # S9: the lead's clean 1440 x 900 session of December 15 (today's default laws): the brain retractor's hold is
    # placed at tick 3,940 with the bipolar beside it.
    (Path(__file__).resolve().parents[1] / 'testcases/outputs/sandbox-20261214/lead/clean2/recordings/full1440/'
     '20261215T181220-surgical-4c1647b9-a671-48c7-b2fa-52f5c5edd101', 3925, 3965),
]


@pytest.mark.parametrize('solver,contact', [(1, 1), (2, 1), (1, 4), (3, 1)])
@pytest.mark.parametrize('window', RESTORE_WINDOWS, ids=['cut', 'app', 'hold'])
def test_restore_at_every_tick_of_a_recorded_session(window, solver, contact):
    """Each tick of the window taken three ways from the same archive: straight on; after restoring the world from its
    own snapshot; and after a discarded tick and a restore (a rollback). Every tick's archive is identical."""
    import pickle
    recording, first, last = window
    if not (recording / 'recording.json').exists():
        pytest.skip(f'recording not present: {recording}')
    meta = json.loads((recording / 'recording.json').read_text())
    with open(recording / 'scene.pkl', 'rb') as stream:
        scene = native.Scene(*pickle.load(stream))
    by = {}
    for revision, seq, command in meta['log']:
        by.setdefault(int(revision), []).append((int(seq), command))

    def world():
        w = native.World(scene, meta['hands'], float(meta['rateHz']))
        w.restore((recording / 'baseline.bin').read_bytes())
        w.set_solver_revision(solver)
        if contact == 4:
            w.set_contact_revision(contact)
        return w

    worlds = [world(), world(), world()]
    pub = native.Publication()
    full = True
    for revision in range(last):
        for w in worlds:
            for seq, command in by.get(revision, ()):
                assert command['command'] in ('setGoal', 'cancelGoal')
                if command['command'] == 'setGoal':
                    w.set_goal(command['goal'], seq)
                else:
                    w.cancel_goal(command['slot'], seq, command.get('reason', ''))
        inside = revision >= first
        if inside:
            snap = worlds[1].snapshot()
            worlds[1].restore(snap)
            snap = worlds[2].snapshot()
            worlds[2].tick()
            worlds[2].restore(snap)
        for w in worlds:
            w.tick_timed(pub, revision + 1, full or inside)
            pub.take()
        full = False
        if inside:
            expected = worlds[0].snapshot()
            assert worlds[1].snapshot() == expected, revision + 1
            assert worlds[2].snapshot() == expected, revision + 1


def test_factor_schedule_restores_live_and_pending_across_workers():
    """Both sides of each swap, including a discarded tick, give the same archive."""
    size = (10, 8, 8)
    expected = []
    for workers in range(1, 5):
        w, soft = coupon(size, prony=PRONY)
        w.set_solver_revision(3)
        soft.set_parameters({'workers': workers, 'permuteTasks': workers % 2 == 0})
        declare_all(soft, size)
        soft.set_dirichlet('brain', 1, *face_box(size, 2, 0), (0., 0., 0.), 7)
        for i in range(18):
            soft.set_dirichlet('brain', 2, *face_box(size, 2, 1), (0., 0., -.01*(i+1)), 4)
            if workers > 1:
                snap = w.snapshot()
                if workers == 4:
                    w.tick()
                w.restore(snap)
                assert w.snapshot() == snap
            w.tick()
            r = soft.report('brain')
            assert r['converged'] and r['residual'] <= 1e-8
            assert r['factorLaunches'] == int(i % 8 == 0)
            assert (r['factorBytes'] > 0) == (i >= 4)
            assert (r['factorMs'] > 0) == (i % 8 == 4)
            if workers == 1:
                expected.append(w.digest())
            else:
                assert w.digest() == expected[i]


def test_factor_cut_discards_both_jobs_and_restarts_on_the_split_graph():
    w, s = coupon(prony=PRONY)
    w.set_solver_revision(3)
    declare_all(s, (8, 8, 8))
    for i in range(2):
        s.set_dirichlet('brain', i, *face_box((8, 8, 8), 0, i), (0., 0., -.1*i))
    tick(w, 9)
    assert s.report('brain')['factorBytes'] and s.report('brain')['factorLaunches']
    _slab(w, 3.)
    snap = w.snapshot()
    w.tick()
    report = s.report('brain')
    assert report['splitElements'] == 16 and report['converged']
    assert not report['factorBytes'] and report['factorDiscarded'] == report['factorLaunches'] == 1
    tick(w, 4)
    assert s.report('brain')['factorBytes'] and s.report('brain')['converged']
    digest = w.digest()
    w.restore(snap)
    tick(w, 5)
    assert w.digest() == digest


def test_factor_compliance_enlarges_the_working_set_and_corrects_the_true_equations():
    size = (8, 8, 8)
    results = []
    for solver in (1, 3):
        w, s = coupon(prony=PRONY)
        w.set_solver_revision(solver)
        declare_all(s, size)
        s.set_dirichlet('brain', 1, *face_box(size, 2, 0), (0., 0., 0.))
        tick(w, 6)
        # A force drives the initially clear first point through its plane.
        # The second point stays far from contact.
        s.set_load('brain', 2, (4., 4., 8.), (0., 0., .001))
        s.set_contacts('brain', np.array([[4., 4., 8.], [6., 6., 8.]]),
                       np.array([[0., 0., -1.]]*2), [.01, 10.], [.05, .05])
        w.tick()
        r = s.report('brain')
        assert r['converged'] and r['activeContacts'] == 1
        results.append((s.nodes('brain')['u'], r['contactForces']))
    assert r['workingRows'] == 1 and r['constraintSolves'] >= 2
    assert r['pgsSweeps'] and r['trueResidual'] <= 1e-8 and r['complementarityMm'] == 0.
    for a, b, band in zip(*results, (1e-5, 1e-6)):
        np.testing.assert_allclose(a, b, rtol=0., atol=band)


def test_synchronous_factor_matches_the_original_thin_sheet_and_rebuilds_on_restore():
    """One element thick, 70 MPa. Same free DOF residual ≤1e-8, displacements and forces within 1e-6 mm and N."""
    size = (16, 16, 2)
    points = np.array([[x, y, 2.] for x in (6., 10., 14.) for y in (2., 6., 10., 14.)])
    normals = np.tile([0., 0., -1.], (len(points), 1))
    k = [437.5] * len(points)
    reference, expected = [], []
    for rev, workers in ((1, 4), (4, 1), (4, 2), (4, 4), (4, 6)):
        w, s = coupon(size, young=70e6, nu=.35)
        declare_all(s, size)
        s.set_dirichlet('brain', 1, *face_box(size, 0, 0), (0., 0., 0.))
        w.set_solver_revision(rev)
        s.set_parameters(dict(workers=workers, permuteTasks=workers in (2, 6)))
        for i, depth in enumerate((.01, .02, .03, .01)):
            s.set_contacts('brain', points, normals, list(.001 * points[:, 1] - depth), k)
            if rev == 4 and workers != 1:
                snapshot = w.snapshot()
                w.restore(snapshot)
                assert w.snapshot() == snapshot and s.parameters['solverRevision'] == 4
            w.tick()
            r = s.report('brain')
            assert r['converged'] and r['residual'] <= 1e-8
            u = s.nodes('brain')['u']
            if rev == 1:
                assert not r['factorBytes']
                reference.append((u.copy(), r['contactForces']))
                continue
            assert r['factorLaunches'] and r['factorBytes'] and not r['factorWaits']
            assert r['trueResidual'] <= 1e-8
            np.testing.assert_allclose(u, reference[i][0], rtol=0., atol=1e-6)
            np.testing.assert_allclose(r['contactForces'], reference[i][1], rtol=0., atol=1e-6)
            if workers == 1:
                expected.append(w.snapshot())
            else:
                assert w.snapshot() == expected[i]


def _p3c_press(monkeypatch, h, rate, attached):
    from test_physics_gravity import p3c_world
    w, _ = p3c_world(monkeypatch, (8, 8, 8), floor=None if attached else 'bone',
                     h=h, rate=rate, attached=attached)
    points = np.array([(x+.5, y+.5, 8.) for x in range(8) for y in range(8)])
    normals = np.tile([0., 0., -1.], (len(points), 1))
    forces, work = [], []
    for depth in (.05, .1, .2):
        w.soft.set_contacts('brain', points, normals, [-depth]*64, [2.5]*64)
        for i in range(int(.25*rate)):
            w.tick()
            r = w.soft.report('brain')
            assert r['converged'] and r['pieces'] == (8//h)**3
            if i == 0:
                work.append(r['totalIterations'] + r['rounds'])
        forces.append(sum(r['contactForces']))
    return np.array(forces), max(work)


def test_p3c_punch(monkeypatch):
    """Full-face flat punch 0.05/0.1/0.2 mm. ΣF (N) within 5% of attached base, dt/2 and h/2 at each depth."""
    reference, _ = _p3c_press(monkeypatch, 2, 40., True)
    free, _ = _p3c_press(monkeypatch, 2, 40., False)
    time, _ = _p3c_press(monkeypatch, 2, 80., False)
    space, _ = _p3c_press(monkeypatch, 1, 40., False)
    print('P3c punch N', reference, free, time, space)
    assert np.all(np.diff(free) > 0) and min(free) > 0
    for comparison in (reference, time, space):
        assert free == pytest.approx(comparison, rel=.05)


def test_p3c_work(monkeypatch):
    """N=64 Hex8, peak CG iterations + rounds per moving step ≤3× attached press, zero rounds at rest."""
    from test_physics_gravity import p3c_world
    _, baseline = _p3c_press(monkeypatch, 2, 40., True)
    _, pressed = _p3c_press(monkeypatch, 2, 40., False)
    w, _ = p3c_world(monkeypatch, floor='bone', gap=20)
    w.tick()
    r = w.soft.report('brain')
    falling = r['totalIterations'] + r['rounds']
    print('P3c work attached, pressed, falling', baseline, pressed, falling)
    assert r['pieces'] == 64 and 0 < falling <= 3*baseline and 0 < pressed <= 3*baseline
    for _ in range(60):
        w.tick()
    assert w.soft.report('brain')['rounds'] == 0


def layer_cantilever(layer, through, couple, **parameters):
    """D2 numerical reference. Rectangular strip with zero inertia, no tears, 20:2:1 and a full clamp.
    End traction or pure couple gives L/20,000 displacement in Euler–Bernoulli theory. Report the area
    mean over the end face. The reference omits transverse shear and the 3D boundary layer at the clamp.
    """
    young, thickness = {'dura': (70e6, 1.), 'scalp': (22.5e6, 4.)}[layer]
    length, width, h = 20 * thickness, 2 * thickness, thickness / through
    size = (20 * through, 2 * through, through)
    w, s = coupon(size, spacing=h, cells_per_element=1, young=young, nu=.45, region_name=layer)
    if parameters:
        s.set_parameters(parameters)
    centre = extent(size, h) / 2.
    s.declare(layer, centre, centre + 1.)
    s.set_dirichlet(layer, 1, *face_box(size, 0, 0, h), (0., 0., 0.))
    rigidity = young * 1e-6 * width * thickness**3 / 12  # N mm²
    reference = thickness * 1e-3
    force = 3 * rigidity * reference / length**3
    moment = 2 * rigidity * reference / length**2
    key = 1
    for j in range(size[1]):
        y = (j + .5) * h
        if couple:
            for z, sign in ((0., -1.), (thickness, 1.)):
                key += 1
                s.set_load(layer, key, (length, y, z), (sign * moment / thickness / size[1], 0., 0.))
        else:
            for k in range(through):
                key += 1
                s.set_load(layer, key, (length, y, (k + .5) * h), (0., 0., -force / (through * size[1])))
    w.tick()
    r = s.report(layer)
    assert r['converged'] and r['residual'] <= 1.e-8
    nodes = s.nodes(layer)
    end = np.isclose(nodes['rest'][:, 0], length)
    y, z = nodes['rest'][end, 1:].T
    weights = np.where((y < 1e-6) | (y > width - 1e-6), .5, 1.) * np.where((z < 1e-6) | (z > thickness - 1e-6), .5, 1.)
    return -np.average(nodes['u'][end, 2], weights=weights) / reference


@pytest.mark.parametrize('layer,through,traction,couple', [
    ('dura', 1, 1.34476617, 1.34697122), ('dura', 2, .96411556, .96701944),
    ('dura', 4, .97713502, .98048115), ('scalp', 2, .96411556, .96701944),
    ('scalp', 4, .97713502, .98048115),
])
def test_layer_cantilever_reference(layer, through, traction, couple):
    """Freeze the old discretization's response, including its one-element failure."""
    for mode, expected in enumerate((traction, couple)):
        ratio = layer_cantilever(layer, through, mode, sheetRevision=1)
        assert ratio == pytest.approx(expected, abs=1e-6)
        assert (abs(ratio - 1.) <= .05) == (through >= 2)


@pytest.mark.parametrize('layer', ['dura', 'scalp'])
def test_sheet_revision_reproduces_cantilever_and_affine_patch(layer):
    for mode in (0, 1):
        for through in (1, 2, 4):
            assert layer_cantilever(layer, through, mode, sheetRevision=2) == pytest.approx(1., abs=.05)
    w, s = coupon((4, 4, 4), cells_per_element=1, young=70e6, nu=.45, region_name=layer)
    s.set_parameters({'sheetRevision': 2})
    s.declare(layer, [2.] * 3, [3.] * 3)
    s.sync(w)
    centre = (2., 2., 2.)
    grad = np.array([[.004, -.002, .001], [.003, -.006, .002], [-.001, .002, .005]])
    rest = s.nodes(layer)['rest']
    for i in np.where((np.abs(rest-centre) == 2.).any(axis=1))[0]:
        s.set_dirichlet(layer, int(i + 1), rest[i], [1e-6] * 3, grad @ rest[i])
    w.tick()
    assert s.report(layer)['converged']
    np.testing.assert_allclose(s.nodes(layer)['u'], rest @ grad.T, atol=1e-9)


@pytest.mark.parametrize('cells_per_element', [1, 2])
def test_anatomy_neighbours_follow_edits_and_restore(monkeypatch, cells_per_element):
    def floor(labels):
        labels[1:-1, 1:-1, 3] = 2
        labels[3:6, 9, 3] = 0

    def run(paths, workers):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        world, soft = coupon((8, 8, 2), cells_per_element=cells_per_element, young=70e6, nu=.45,
                             region_name='scalp', extra_labels=floor, gravity=(0., 0., -9.81))
        soft.set_parameters({'workers': workers, 'permuteTasks': workers > 1})
        soft.declare('scalp', (4., 4., 1.), (5., 5., 2.))
        soft.set_density('scalp', [1040.])
        out = []
        for j, dx in enumerate((0., .125, .25, .5, .125, -.125, -.5, .25, 0.)):
            if j == 1:
                saved = world.snapshot()
            if j == 2:
                world.grid.clear_solid(dict(kind='capsule', a=[1., 1., -.125], b=[5., 6., -.125], radius=.32), ['bone'])
            if j == 3:
                world.grid.set_owner((6 * 16 + 10) * 10 + 3, 17)
            if j == 6:
                world.restore(saved)
            soft.set_dirichlet('scalp', 1, (4., 4., 1.), (5., 5., 2.), (dx, -.125, -.01))
            world.tick()
            r = soft.report('scalp')
            assert r['converged'] and r['anatomyRows'] > 0
            out.append((world.digest(), r['anatomyRows'], r['anatomyActive'], r['anatomyForceN']))
        return out

    assert run('', 4) == run('soft-direct-neighbours', 1)


@pytest.mark.parametrize('sheet', [1, 2])
def test_anatomy_box_search_matches_full_rings_outside_the_image(monkeypatch, sheet):
    # Shift the entire fixed sheet past a trimmed bone surface and beyond
    # the image. The second tick after a shift searches with the entering
    # velocity. Include a tie between samples and a cell erased in flight.
    def floor(labels):
        labels[:, :, 3] = 2

    def run(paths):
        monkeypatch.setenv('RESECTIONLAB_NATIVE_SHEET', str(sheet))
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w, s = coupon((4, 4, 1), cells_per_element=1, young=70e6, nu=.45, region_name='dura',
                      extra_labels=floor, gravity=(0., 0., -9.81))
        s.declare('dura', (2., 2., .5), (4., 4., 1.))
        s.set_density('dura', [1040.])
        out = []
        for j, dx in enumerate((0., 10., 9.5, -10., -9.5, 0., 0.)):
            s.set_dirichlet('dura', 1, (2., 2., .5), (3., 3., 1.), (dx, 0., 0.))
            if j == 4:
                w.grid.clear_solid(dict(kind='box', centre=[-3.5, 1., -.5], half=[.7]*3, axes=EYE), ['bone'])
            w.tick()
            r = s.report('dura')
            assert r['converged']
            out.append((w.digest(), r['anatomyRows'], r['anatomyActive'], r['anatomyForceN']))
        assert out[2][1] > 0 and out[4][1] > 0
        return out

    assert run('') == run('soft-anatomy-blind') == run('soft-anatomy-boxes') == run('soft-anatomy-rings')


@pytest.mark.parametrize('sheet', [1, 2])
def test_anatomy_nearest_centres_match_exhaustive_search_after_partial_cuts_and_restore(monkeypatch, sheet):
    # A moving sheet sees full cells, holes, oblique edge ties and changing owners under a fixed load.
    def floor(labels):
        labels[:, :, 3] = 2

    def run(paths, workers):
        monkeypatch.setenv('RESECTIONLAB_NATIVE_SHEET', str(sheet))
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w, s = coupon((6, 6, 1), cells_per_element=1, young=70e6, nu=.45, region_name='dura',
                      extra_labels=floor, gravity=(0., 0., -9.81))
        s.set_parameters({'workers': workers, 'permuteTasks': workers > 1})
        s.declare('dura', (3., 3., .5), (4., 4., 1.))
        s.set_density('dura', [1040.])
        out = []
        for j, dx in enumerate((0., .125, .125 + 1e-10, .25, .48, .51, -.125, -.125 - 1e-10, 0.)):
            if j == 1:
                w.grid.clear_solid(dict(kind='capsule', a=[1., 1., -.1], b=[4., 5., -.1], radius=.35), ['bone'])
                snapshot = w.snapshot()
            if j == 3:
                w.grid.set_owner((6 * 14 + 6) * 9 + 3, 17)
            if j == 6:
                w.restore(snapshot)
            s.set_dirichlet('dura', 1, (3., 3., .5), (4., 4., 1.), (dx, .125, -.01))
            w.tick()
            r = s.report('dura')
            assert r['converged'] and r['anatomyRows'] > 0
            out.append((w.digest(), r['anatomyRows'], r['anatomyActive'], r['anatomyForceN']))
        return out

    assert run('', 4) == run('soft-anatomy-boxes', 1)


def test_sheet_pairs_restore_on_load_and_are_released_on_separation(monkeypatch):
    def floor(labels):
        labels[:, :, 3] = 2

    def make():
        w, s = coupon((6, 4, 1), cells_per_element=1, young=70e6, nu=.45, region_name='dura',
                      extra_labels=floor, gravity=(0., 0., -9.81))
        s.declare('dura', (3., 2., .5), (4., 3., 1.))
        s.set_density('dura', [1040.])
        s.set_dirichlet('dura', 1, *face_box((6, 4, 1), 0, 0), (0., 0., 0.))
        return w

    monkeypatch.setenv('RESECTIONLAB_NATIVE_SHEET', '1')
    old = make().snapshot()
    monkeypatch.setenv('RESECTIONLAB_NATIVE_SHEET', '2')
    w = make()
    assert w.soft.parameters['sheetRevision'] == 2
    w.restore(old)
    assert w.snapshot() == old and w.soft.parameters['sheetRevision'] == 1
    w.soft.set_parameters({'sheetRevision': 2})
    at = (5.5, 2., .5)
    w.soft.set_load('dura', 2, at, (0., 0., -.01))
    w.tick()
    r = w.soft.report('dura')
    assert r['converged'] and r['anatomyActive'] > 0 and r['anatomyForceN'] > 0.
    loaded = w.snapshot()
    monkeypatch.setenv('RESECTIONLAB_NATIVE_SHEET', '1')
    clone = make()
    clone.restore(loaded)
    assert clone.snapshot() == loaded and clone.soft.parameters['sheetRevision'] == 2
    clone.soft.set_parameters({'workers': 1, 'permuteTasks': True})
    for t in (w, clone):
        t.soft.set_load('dura', 2, at, (0., 0., .01))
        t.tick()
        r = t.soft.report('dura')
        assert r['converged'] and r['anatomyRows'] > 0 and r['anatomyForceN'] == 0.
        assert t.soft.displacement_at('dura', [at])[0, 2] > 0.
    assert clone.snapshot() == w.snapshot()


def test_sheet_revision_requires_constant_bulk_to_shear_ratio():
    w, s = coupon(region_name='dura', prony=((.3, .05),))
    before = w.snapshot()
    with pytest.raises(ValueError, match='elastic'):
        s.set_parameters({'sheetRevision': 2})
    assert w.snapshot() == before


# --- the failure policy of a new world (S16 item 0a) -----------------------------------------------------------------

def _policy_world(failure=None):
    labels = np.zeros((10, 10, 10), np.uint16)
    labels[2:8, 2:8, 2:6] = 1
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
                'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
                'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
    soft = {'regions': [dict(name='brain', labels=[1], youngPa=[E_GREY], poissonRatio=.45, cellsPerElement=1)]}
    if failure is not None:
        soft['failureRevision'] = failure
    scene = native.Scene(labels, np.eye(4), [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': 1040.}], [],
                         material, soft, [0., 0., -9.80665])
    world = native.World(scene)
    world.soft.declare('brain', [4.5, 4.5, 3.5], [4., 4., 4.])
    return scene, world


@pytest.mark.parametrize('declared', [None, 1, 2, 3])
def test_a_new_world_declares_its_failure_policy_and_its_archive_keeps_it(declared, monkeypatch):
    monkeypatch.delenv('RESECTIONLAB_NATIVE_FAILURE', raising=False)
    scene, world = _policy_world(declared)
    assert world.soft.parameters['failureRevision'] == (declared or 7)
    for _ in range(3):
        world.tick()
    # Restoring into a world of the same scene that a different environment would start under another policy.
    monkeypatch.setenv('RESECTIONLAB_NATIVE_FAILURE', '2' if declared != 2 else '3')
    other = native.World(scene)
    assert other.soft.parameters['failureRevision'] != (declared or 7)
    snap = world.snapshot()
    other.restore(snap)
    assert other.soft.parameters['failureRevision'] == (declared or 7) and other.snapshot() == snap
    world.tick()
    other.tick()
    assert other.digest() == world.digest()


def _hover_over_a_resting_sheet(revision, **parameters):
    """A 1 mm sheet of dura on bone at rest under its weight, and a probe that travels 14 mm over it, 5 mm clear."""
    def floor(labels):
        labels[4:-4, 4:-4, 3] = 2

    part = dict(a0=[0, 0, -60], a1=[0, 0, 0], b0=[0, 0, -1], b1=[0, 0, 0], radius=1., role='working', form='probe-tip')
    shape = dict(profileId='sphere', parts=[part], distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.)
    pose = lambda x: dict(position=[x, 12., 6.], quaternion=[1., 0., 0., 0.])   # shaft up
    empty = dict(instrument='', position=[0., 0., 900.], quaternion=[0., 0., 0., 1.], inserted=False, active=False, parameters={})
    held = dict(pose(5.), instrument='probe', inserted=True, active=False, parameters={})
    world, soft = coupon((32, 24, 1), cells_per_element=1, young=60e6, nu=.45, region_name='dura', extra_labels=floor,
                         gravity=(0., 0., -9.81), tools=[dict(id='probe', toolShape=shape)], hands=dict(left=empty, right=held))
    soft.set_density('dura', [1130.])
    soft.set_parameters(dict(parameters, failureRevision=revision))
    world.contact.set_parameters({'regionHalfMm': (7., 7., 7.), 'recentreMm': 1.5})
    for _ in range(80):
        world.tick()
    assert soft.report('dura')['rounds'] == 0
    world.set_goal(dict(kind='move', slot='right', pose=pose(19.), speedMmPerSecond=15.))
    return world


def test_a_resting_sheet_sleeps_through_the_moving_cover_and_wakes_for_an_edit():
    solved, field = {}, {}
    for revision in (5, 6):
        world = _hover_over_a_resting_sheet(revision)
        solved[revision] = installs = 0
        for _ in range(60):
            world.tick()
            report = world.soft.report('dura')
            installs += report['topologyChanged']
            solved[revision] += report['rounds'] > 0
        assert installs >= 3 and report['rounds'] == 0
        nodes = world.soft.nodes('dura')
        field[revision] = np.abs(nodes['u']).max()
    assert solved[5] >= 3 and solved[6] == 0
    assert max(field.values()) < 1e-3   # neither field leaves the scan by a micrometre
    # Taking tissue out of the sheet wakes it in the same tick.
    world.grid.clear_solid({'kind': 'capsule', 'a': [19., 12., -.5], 'b': [19., 12., 1.5], 'radius': 1.2}, None)
    world.tick()
    assert world.soft.report('dura')['topologyChanged'] and world.soft.report('dura')['rounds'] > 0


def _lift_off_pressed_tissue(revision):
    """A probe presses into a block of brain on bone, stays there for three seconds and is taken out."""
    def floor(labels):
        labels[4:-4, 4:-4, 3] = 2

    part = dict(a0=[0, 0, -60], a1=[0, 0, 0], b0=[0, 0, -1], b1=[0, 0, 0], radius=2., role='working', form='probe-tip')
    shape = dict(profileId='sphere', parts=[part], distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.)
    pose = lambda z: dict(position=[12., 12., z], quaternion=[1., 0., 0., 0.])   # shaft up, tip centre 1 mm below
    empty = dict(instrument='', position=[0., 0., 900.], quaternion=[0., 0., 0., 1.], inserted=False, active=False, parameters={})
    held = dict(pose(14.), instrument='probe', inserted=True, active=False, parameters={})
    world, soft = coupon((24, 24, 8), cells_per_element=2, nu=.45, prony=[(.5, 4.)], extra_labels=floor,
                         tools=[dict(id='probe', toolShape=shape)], hands=dict(left=empty, right=held))
    soft.set_parameters({'failureRevision': revision})
    world.contact.set_parameters({'regionHalfMm': (7., 7., 7.), 'recentreMm': 1.5})
    world.set_goal(dict(kind='move', slot='right', pose=pose(7.), speedMmPerSecond=15.))
    for _ in range(160):
        world.tick()
    world.set_goal(dict(kind='withdraw', slot='right', speedMmPerSecond=15.))
    return world


def test_tissue_recovers_after_the_tool_has_left_instead_of_going_to_rest_in_one_tick():
    points = np.stack(np.meshgrid(np.arange(1., 24.), np.arange(1., 24.), np.arange(1., 8.), indexing='ij'), -1).reshape(-1, 3)
    left = {}
    for revision in (6, 7):
        world = _lift_off_pressed_tissue(revision)
        before = np.linalg.norm(world.soft.displacement_at('brain', points), axis=1).max()
        assert before > 1.
        left[revision] = 0.   # the largest displacement of tissue that one tick puts exactly to rest
        size = np.linalg.norm(world.soft.displacement_at('brain', points), axis=1)
        for tick in range(400):
            world.tick()
            now = np.linalg.norm(world.soft.displacement_at('brain', points), axis=1)
            dropped = (now == 0.) & (size > 0.)
            if dropped.any():
                left[revision] = max(left[revision], size[dropped].max())
            size = now
            if revision == 7 and tick == 60:   # recovering: the kept elements come back with a snapshot
                assert world.soft.report('brain')['elements'] > 0
                other = _lift_off_pressed_tissue(7)
                other.restore(world.snapshot())
                other.soft.set_parameters({'workers': 2, 'permuteTasks': True})
        assert world.soft.report('brain')['elements'] == 0   # recovered tissue costs nothing
    for _ in range(400 - 61):
        other.tick()
    assert other.digest() == world.digest()
    assert left[6] > .1 and left[7] <= .04, left


def test_a_point_that_carried_load_starts_the_next_tick_in_contact():
    """The tool draws back 0.001 mm from tissue it holds down. The tissue follows it, and revision 7 finds that in one round."""
    point, normal, at, rounds = np.array([[4., 4., 16.]]), np.array([[0., 0., -1.]]), {}, {}
    for revision in (6, 7):
        world, soft = coupon((8, 8, 16))
        soft.declare('brain', [4., 4., 12.], [5., 5., 4.])
        soft.set_parameters({'failureRevision': revision})
        for gap in (-.1, -.1, -.097):
            soft.set_contacts('brain', point, normal, [gap], [.05])
            world.tick()
        report = soft.report('brain')
        assert report['converged'] and report['activeContacts'] == 1
        at[revision], rounds[revision] = soft.displacement_at('brain', point), report['rounds']
    assert rounds == {6: 2, 7: 1} and np.allclose(at[6], at[7], atol=1e-7)


def test_a_sheet_cut_ahead_of_the_cover_wakes_when_the_cover_reaches_it():
    world = _hover_over_a_resting_sheet(6)
    world.grid.clear_solid({'kind': 'capsule', 'a': [19., 4., .5], 'b': [19., 20., .5], 'radius': .8}, None)
    solved = 0
    for _ in range(60):
        world.tick()
        solved += world.soft.report('dura')['rounds'] > 0
    assert solved


def test_a_sleeping_sheet_restores_at_any_tick_for_any_worker_count():
    world = _hover_over_a_resting_sheet(6)
    snapshots = [world.snapshot()]
    for tick in range(45):
        if tick == 20:   # an edit beside the sleeping tissue
            world.grid.clear_solid({'kind': 'capsule', 'a': [15., 12., -.5], 'b': [15., 12., 1.5], 'radius': .7}, None)
        world.tick()
        snapshots.append(world.snapshot())
    for start, workers in ((0, 1), (7, 2), (13, 3), (20, 4), (31, 2)):
        other = _hover_over_a_resting_sheet(6)
        other.restore(snapshots[start])
        other.soft.set_parameters({'workers': workers, 'permuteTasks': True})
        for tick in range(start, 45):
            if tick == 20:
                other.grid.clear_solid({'kind': 'capsule', 'a': [15., 12., -.5], 'b': [15., 12., 1.5], 'radius': .7}, None)
            other.tick()
            assert other.snapshot() == snapshots[tick + 1], (start, tick)


def test_failure_policy_declaration_enters_the_digest_only_when_declared_and_is_validated(monkeypatch):
    monkeypatch.delenv('RESECTIONLAB_NATIVE_FAILURE', raising=False)
    plain, _ = _policy_world()
    assert plain.digest != _policy_world(3)[0].digest
    monkeypatch.setenv('RESECTIONLAB_NATIVE_FAILURE', '1')
    scene, world = _policy_world(3)
    assert world.soft.parameters['failureRevision'] == 1   # the environment overrides the scene on creation
    with pytest.raises(ValueError, match='failure revision'):
        _policy_world(11)
    monkeypatch.setenv('RESECTIONLAB_NATIVE_FAILURE', '11')
    with pytest.raises(ValueError, match='failure revision'):
        native.World(scene)


# --- I1 (December 21): the bleeding step's dura on the frozen 1440 recording ------------------------------------------

I1_BLEEDING = (ROOT / 'testcases/outputs/sandbox-20261220/i1/rec1440/rec/'
               '20261221T044710-surgical-d5eb65d8-30e1-414b-ae88-b8bf5d84abcd')


@pytest.mark.xfail(strict=True, reason=(
    'I1 (December 21): under failure revision 3 (2a62a277, 2a02a83f) a failed regional solve is rolled back and its '
    'contact state cleared (reject_trial), so the next tick starts the same problem cold and fails again: in the quiet '
    '1440 recording the dura fell back on 39 of 67 solves at the 24-round cap (19 rounds, 734 CG iterations, 97.5 ms a '
    'tick) while the frazier steered beside it; revision 1 converged 64 of 67 at 7.6 rounds, 44.6 ms'))
def test_the_recorded_bleeding_step_does_not_fall_back_tick_after_tick():
    """Frozen workload (optional local data): episode d5eb65d8 of the I1 session, replayed unpaced from its recorded start
    and command log to revision 1,450. Work counters over revisions 1,380 to 1,450 (the frazier suction steering beside the
    vessel target): dura fallbacks and contact rounds."""
    import pickle
    if not I1_BLEEDING.exists():
        pytest.skip(f'frozen recording absent: {I1_BLEEDING}')
    meta = json.loads((I1_BLEEDING / 'recording.json').read_text())
    scene = native.Scene(*pickle.loads((I1_BLEEDING / 'scene.pkl').read_bytes()))
    world = native.World(scene, meta['hands'], float(meta['rateHz']))
    try:
        if scene.digest != meta['sceneDigest']:
            raise ValueError('scene digest differs')
        world.restore((I1_BLEEDING / 'baseline.bin').read_bytes())
    except (ValueError, RuntimeError) as error:   # a later scene or archive format: the frozen workload no longer applies as recorded
        pytest.skip(f'the frozen recording does not restore on this build: {error}')
    log = {}
    for revision, seq, command in meta['log']:
        log.setdefault(int(revision), []).append((int(seq), command))
    fallbacks = solves = rounds = 0
    for revision in range(1450):
        for seq, command in log.get(revision, ()):
            if command['command'] == 'setGoal':
                world.set_goal(command['goal'], seq)
            elif command['command'] == 'cancelGoal':
                world.cancel_goal(command['slot'], seq, command.get('reason', ''))
        world.tick()
        if revision + 1 >= 1380:
            report = world.soft.report('dura')
            solves += bool(report['rounds'])
            rounds += report['rounds']
            fallbacks += bool(report.get('fallback'))
    print(f'[I1 bleeding dura] failure revision {world.soft.parameters.get("failureRevision")}: {solves} solves, '
          f'{rounds / max(solves, 1):.1f} rounds each, {fallbacks} fallbacks')
    assert solves > 30
    assert fallbacks <= 3


# --- failure revision 5 counterparts of the failure-policy tests (S16) ----------------------------------------------

def test_last_round_contact_change_stops_and_keeps_the_held_reaction_under_failure_revision_5():
    # As test_last_round_contact_change_is_counted_as_unconverged (revision 3: the reaction is cleared), under 5 the
    # stopped step's row keeps the reaction of the held field: stiffness x penetration at the entering displacement.
    world, soft = coupon()
    declare_all(soft, (8, 8, 8))
    soft.set_parameters({'contactRounds': 1, 'failureRevision': 5})
    soft.set_contacts('brain', np.array([[4., 4., 8.]]), np.array([[0., 0., -1.]]), [-.1], [.05])
    world.tick()
    report = soft.report('brain')
    assert not report['converged'] and report['fallback'] and report['fallbackTicks'] == 1
    uz = float(soft.displacement_at('brain', np.array([[4., 4., 8.]]))[0][2])
    assert report['activeContacts'] == 1
    assert report['contactForces'][0] == pytest.approx(.05 * (.1 + uz), rel=1e-12) and report['contactForces'][0] > 0.


def test_failed_step_keeps_the_held_reaction_and_relaxes_held_strain_under_failure_revision_5():
    # As test_failed_step_arrests_motion_and_relaxes_held_strain_for_the_whole_tick, under 5: the arrested step keeps
    # the held field (no motion), its row carries the held field's reaction, and the Maxwell relaxation matches.
    size = (4, 4, 4)
    forces = []
    for fail in (False, True):
        world, soft = coupon(size, prony=PRONY)
        soft.set_parameters({'failureRevision': 5})
        declare_all(soft, size)
        soft.sync(world)
        rows = prescribe(soft, size, lambda x: (.01*x[2], 0., 0.))
        world.tick()
        before = soft.nodes('brain')['u'].copy()
        if fail:
            soft.set_parameters({'contactRounds': 1})
            soft.set_contacts('brain', np.array([[2., 2., 4.]]), np.array([[0., 0., -1.]]), [-.1], [.05])
        world.tick()
        report = soft.report('brain')
        assert report['fallback'] == fail
        if fail:
            assert np.array_equal(soft.nodes('brain')['u'], before) and not np.any(soft.nodes('brain')['v'])
            uz = float(soft.displacement_at('brain', np.array([[2., 2., 4.]]))[0][2])
            assert report['contactForces'][0] == pytest.approx(.05 * (.1 + uz), rel=1e-12)
            soft.set_parameters({'contactRounds': 24})
            soft.set_contacts('brain', np.empty((0, 3)), np.empty((0, 3)), [], [])
        world.tick()
        assert soft.report('brain')['converged'] and soft.report('brain')['fallbackTicks'] == int(fail)
        forces.append(top_force(soft, rows, size)[0])
    assert forces[0] > 0. and forces[1] == pytest.approx(forces[0], rel=1e-8)



# --- S16: brain-dura coupling through the pia-arachnoid complex (soft coupling revision 2) ---------------------------

COUPLE_MATERIAL = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                   'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
                   'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
                   'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
KN, KT = .0126, .0117   # N/mm^3: Benko 2021 normal traction modulus, Jin 2011 shear modulus, each over a 1 mm gap


def coupled_block(cells_per_element=1, young=1e3, nu=0., dura_density=False, gravity=0.):
    """An 8 x 8 x 4 mm brain block (label 2, z cells 2-5) under a one-cell dura plate (label 1, z cell 6); 1 mm cells,
    RAS = voxel index. The interface is the plane z = 5.5 with area 64 mm^2."""
    labels = np.zeros((12, 12, 12), np.uint16)
    labels[2:10, 2:10, 2:6] = 2
    labels[2:10, 2:10, 6] = 1
    table = [{'id': 1, 'material': 'membrane', **({'densityKgPerM3': 1040.} if dura_density else {})},
             {'id': 2, 'material': 'soft_tissue'}]
    regions = [dict(name='brain', labels=[2], youngPa=[float(young)], poissonRatio=nu,
                    cellsPerElement=cells_per_element, slidingLabels=[1]),
               dict(name='dura', labels=[1], youngPa=[70e6], poissonRatio=.45, cellsPerElement=1)]
    w = native.World(native.Scene(labels, np.eye(4), table, [], COUPLE_MATERIAL, {'regions': regions},
                                  [0., 0., -gravity]))
    w.soft.set_parameters({'couplingRevision': 2})
    w.soft.declare('brain', [5.5, 5.5, 3.5], [6., 6., 6.])
    w.soft.declare('dura', [5.5, 5.5, 6.], [6., 6., 1.])
    return w


def test_dura_pressed_onto_the_brain_meets_the_brains_stiffness():
    """The plate is held 0.02 mm deep in the brain's rest surface. Its rows carry the two contact penalties in series."""
    penalty = lambda young: 25. * young * 1e-6 * .25   # N/mm per row
    own, brain = penalty(70e6), penalty(1e3)
    for revision, stiffness in ((6, own), (7, own * brain / (own + brain))):
        w = coupled_block(dura_density=True, gravity=G_COUPLE)
        w.soft.set_parameters({'couplingRevision': 1, 'failureRevision': revision})
        w.soft.set_dirichlet('dura', 1, [5.5, 5.5, 6.], [6., 6., 1.], (0., 0., -.02), 7, None)
        w.tick()
        r = w.soft.report('dura')
        assert r['converged'] and r['anatomyActive'] == 256
        assert r['anatomyForceN'] == pytest.approx(256 * stiffness * .02, rel=1e-6)


def test_regions_solved_at_the_same_time_give_the_bytes_of_one_after_another(monkeypatch):
    def run(paths, workers, reverse=False):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w = coupled_block(dura_density=True, gravity=9.81)
        w.soft.set_parameters({'couplingRevision': 1, 'workers': workers, 'permuteTasks': reverse})
        w.soft.set_dirichlet('brain', 3, [5.5, 5.5, 1.5], [6., 6., .2], (0., 0., 0.), 7, None)
        w.soft.set_dirichlet('dura', 4, [1.5, 5.5, 6.], [.2, 6., 1.], (0., 0., 0.), 7, None)
        out = []
        for t in range(12):
            w.soft.set_load('brain', 1, (5., 5., 4.), (.0001 * t, 0., -.0002))
            w.soft.set_load('dura', 2, (6., 5., 6.), (0., .01 * t, -.01))
            if t == 5:
                w.grid.clear_solid({'kind': 'capsule', 'a': [4., 4., 4.], 'b': [4., 8., 4.], 'radius': .7}, None)
            w.tick()
            reports = [w.soft.report(name) for name in ('brain', 'dura')]
            assert all(r['rounds'] > 0 and r['converged'] for r in reports) and reports[1]['anatomyRows'] > 0
            out.append(w.snapshot())
        return out

    expected = run('soft-serial-regions,soft-serial-anatomy', 1)
    for paths, workers, reverse in (('', 2, False), ('', 4, True), ('', 6, False), ('soft-size-order', 4, True),
                                    ('soft-size-lanes', 4, False), ('soft-size-lanes,soft-single-blocks', 6, True),
                                    ('soft-serial-regions', 4, False)):
        assert run(paths, workers, reverse) == expected


@pytest.mark.parametrize('cells_per_element', [1, 2])
def test_coupling_normal_and_tangential_compliance_match_the_series_springs(cells_per_element):
    # A rigid dura plate (all nodes held) over the block; the block's far face is displaced. Normal: the interface and
    # the block (nu = 0, uniaxial) in series, reaction = d / (1 / (kn A) + H / (E A)). Tangential, on a rigid block:
    # reaction = kt A d. Within 1 % at both element sizes, so refinement changes them by less than 5 %.
    A, H, d = 64., 4., .01
    for young, components, shift, expected in ((1e3, 4, (0., 0., -d), d / (1. / (KN * A) + H / (1e3 * 1e-6 * A))),
                                               (1e9, 4, (0., 0., -d), d / (1. / (KN * A) + H / (1e9 * 1e-6 * A))),
                                               (1e9, 7, (d, 0., 0.), d * KT * A)):
        w = coupled_block(cells_per_element, young)
        w.soft.set_dirichlet('dura', 1, [5.5, 5.5, 6.], [6., 6., 1.], (0., 0., 0.), 7, None)
        w.soft.set_dirichlet('brain', 2, [5.5, 5.5, 1.5], [6., 6., .2], shift, components, None)
        w.tick()
        r = w.soft.report('brain')
        assert r['converged'] and r['couplingNodes'] > 0
        reaction = math.dist([0., 0., 0.], r['dirichlet'][2])
        assert reaction == pytest.approx(expected, rel=.01)
        assert r['couplingForceN'] == pytest.approx(expected, rel=.01)
        # The dura sees the block's displaced interface through the same springs (Gauss-Seidel, scene order).
        w.tick()
        assert w.soft.report('dura')['couplingForceN'] > 0.


@pytest.mark.parametrize('failure', [6, pytest.param(None, marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason='Compliant brain under open dura carries 0.032 N at 0.02 mm (old floor 1.6128 N)'))])
def test_an_opened_interface_separates_under_tension_and_carries_compression(failure):
    # Intact: lifting the dura plate 0.02 mm off the held block stretches the coupling, kn A d. A cut in every brain
    # cell under the plate (one sub-sample each, away from the interface) opens the interface: the same lift then
    # pulls only the plate's weight, and pressing 0.02 mm into the block engages the anatomy rows (unilateral).
    A, d = 64., .02
    w = coupled_block(dura_density=True, gravity=G_COUPLE)
    if failure is not None:
        w.soft.set_parameters({'failureRevision': failure})
    w.soft.set_dirichlet('brain', 2, [5.5, 5.5, 3.5], [6., 6., 6.], (0., 0., 0.), 7, None)
    w.soft.set_dirichlet('dura', 1, [5.5, 5.5, 6.], [6., 6., 1.], (0., 0., d), 7, None)
    w.tick()
    r = w.soft.report('dura')
    weight = 1040. * 64e-9 * G_COUPLE
    lift = r['dirichlet'][1][2]
    assert r['converged'] and r['couplingNodes'] > 0 and r['anatomyActive'] == 0
    assert lift == pytest.approx(KN * A * d + weight, rel=.01)
    shape = (12, 12, 12)
    for i in range(2, 10):
        for j in range(2, 10):
            w.grid.clear((i * shape[1] + j) * shape[2] + 5, 1)
    w.tick()
    r = w.soft.report('dura')
    assert r['converged'] and r['couplingNodes'] == 0 and r['anatomyActive'] == 0
    assert r['dirichlet'][1][2] == pytest.approx(weight, rel=.01)
    assert w.soft.report('brain')['couplingNodes'] == 0
    w.soft.set_dirichlet('dura', 1, [5.5, 5.5, 6.], [6., 6., 1.], (0., 0., -d), 7, None)
    w.tick()
    r = w.soft.report('dura')
    assert r['converged'] and r['anatomyActive'] > 0 and r['anatomyForceN'] > 100 * KN * A * d


G_COUPLE = 9.80665


def test_coupling_revision_restores_exactly_and_rejects_other_laws():
    w = coupled_block(dura_density=True, gravity=G_COUPLE)
    w.soft.set_dirichlet('brain', 2, [5.5, 5.5, 1.5], [6., 6., .2], (0., 0., .01), 7, None)
    for _ in range(3):
        w.tick()
    snap = w.snapshot()
    other = coupled_block(dura_density=True, gravity=G_COUPLE)
    other.restore(snap)
    assert other.snapshot() == snap and other.soft.parameters['couplingRevision'] == 2
    for _ in range(4):
        w.tick()
        other.tick()
    assert w.digest() == other.digest()
    with pytest.raises(ValueError, match='coupling 2 requires'):
        w.soft.set_parameters({'solverRevision': 3})
    plain = coupled_block()
    plain.soft.set_parameters({'couplingRevision': 1})
    assert plain.soft.parameters['couplingRevision'] == 1


# S18. Freeze these gates independently of the law. RESECTIONLAB_TEST_COUPLING=2 runs the negative control.
S18_REVISION = int(os.environ.get('RESECTIONLAB_TEST_COUPLING', '3'))
S18_REGIONS = ('brain', 'dura')


def s18_world(*, edge=1, top=4, width=2, bottom=2, partial=False, side=False, rho=(0., 0.), gravity=0.,
              young=(1e3, 1e6)):
    """One mm voxels, plane z=top-.5. The optional side wall meets the SAME dural cell as the floor."""
    labels = np.zeros((8, 8, 8), np.uint16)
    labels[2:2+width, 2:2+width, bottom:top] = 2
    labels[2:2+width, 2:2+width, top] = 1
    if side:
        labels[1, 2, top] = 2
    material = dict(COUPLE_MATERIAL)
    if partial:
        # Keep only the lower x half of the brain cell. The facing area centroid is at x=1.75.
        values = np.zeros((1, 64), np.int8)
        values[0, :32] = 1
        material.update(piaCells=np.array([np.ravel_multi_index((2, 2, top-1), labels.shape)], np.int64),
                        piaValues=values)
    table = [dict(id=2-i, material=kind, densityKgPerM3=rho[i]) for i, kind in enumerate(('soft_tissue', 'membrane'))]
    regions = [dict(name=name, labels=[2-i], youngPa=[young[i]], poissonRatio=0.,
                    immersionDensityKgPerM3=0. if i else 1000., cellsPerElement=1 if i else edge, slidingLabels=[] if i else [1])
               for i, name in enumerate(S18_REGIONS)]
    if rho[0] == 1040.:  # Sleep fixture only. Anchor the base so the detachment flood keeps this weighted coupon.
        labels[2:2+width, 2:2+width, bottom-1] = 3
        table.append(dict(id=3, material="bone"))
        regions[0]["tiedLabels"] = [3]
    w = native.World(native.Scene(labels, np.eye(4), table, [], material, {'regions': regions}, [0., 0., -gravity]))
    w.soft.set_parameters({'couplingRevision': S18_REVISION, 'failureRevision': 5})
    for name in S18_REGIONS:
        w.soft.declare(name, [3.5]*3, [5.]*3)
    w.soft.sync(w)
    return w


def s18_fix(w, name, delta, z=None, mask=7):
    w.soft.set_dirichlet(name, 1, (3., 3., 3. if z is None else z), (6., 6., 6. if z is None else .01),
                         delta, mask, None)


def s18_forces(w):
    reports = [w.soft.report(r) for r in S18_REGIONS]
    assert all(r['converged'] and not r['fallback'] for r in reports)
    return np.array([r['dirichlet'][1] for r in reports])


@pytest.mark.parametrize('axis', [2, 0])
def test_s18_balance(axis):
    w = s18_world(edge=2, top=6)
    s18_fix(w, 'brain', np.eye(3)[axis]*.01, z=1.5, mask=4 if axis == 2 else 7)
    s18_fix(w, 'dura', [0.]*3)
    w.tick()
    b, d = s18_forces(w)
    print('signed N', b, d, 'ratio', -d[axis]/b[axis])
    assert abs(b[axis]) > 1e-7
    np.testing.assert_allclose(b+d, 0., atol=1e-9)


@pytest.mark.parametrize('rotate', [False, True])
def test_s18_rigid_motion(rotate):
    w = s18_world(edge=2)
    errors = []
    for a in (.01, .02, .02):
        t = a if rotate else 0.
        c, s = math.cos(t), math.sin(t)
        Q = np.array([[c, 0., s], [0., 1., 0.], [-s, 0., c]])
        for name in S18_REGIONS:
            for j, p in enumerate(w.soft.nodes(name)['rest']):
                u = (Q-np.eye(3)) @ (p-3.) + [a, 0., a]
                w.soft.set_dirichlet(name, j+1, p, [1e-5]*3, u, 7, None)
        w.tick()
        for name in S18_REGIONS:
            r = w.soft.report(name)
            assert r['converged'] and r['couplingNodes']
            errors.append(r['couplingForceN'])
    print('moving, moving, static N', errors)
    assert max(errors) < 1e-10


def test_s18_interior_face():
    w = s18_world(edge=2, top=5)
    s18_fix(w, 'brain', [0., 0., .01])
    s18_fix(w, 'dura', [0.]*3)
    w.tick()
    f = s18_forces(w)[:, 2]
    print('interior reactions N', f)
    np.testing.assert_allclose(f, np.array([1., -1.])*KN*4*.01, atol=1e-10)


def test_s18_partial_centroid():
    w = s18_world(width=1, bottom=3, partial=True)
    s18_fix(w, 'brain', [0., 0., .01])
    nodes = w.soft.nodes('dura')['rest']
    for j, p in enumerate(nodes):
        w.soft.set_dirichlet('dura', j+1, p, [1e-5]*3, [0.]*3, 7, None)
    w.tick()
    r = w.soft.report('dura')
    f = np.array([r['dirichlet'][j+1][2] for j in range(len(nodes))])
    assert r['converged'] and sum(f) == pytest.approx(-.5*KN*.01, abs=1e-10)
    assert (nodes[:, 0] @ f)/sum(f) == pytest.approx(1.75, abs=1e-9)


def test_s18_unloaded_follows():
    w = s18_world()
    s18_fix(w, 'dura', [0., 0., .01])
    for _ in range(3):
        w.tick()
    np.testing.assert_allclose(w.soft.nodes('brain')['u'][:, 2], .01, atol=1e-8)


@pytest.mark.parametrize('edit', [False, True])
def test_s18_sleep_wake(edit):
    w = s18_world(edge=2, rho=(1040., 0.), gravity=.1)
    w.soft.set_submerged('brain', True)
    s18_fix(w, 'dura', [0.]*3)
    for _ in range(12):
        w.tick()
    assert w.soft.report('brain')['rounds'] == 0
    before = w.soft.nodes('brain')['u'].copy()
    if edit:
        # One of four cells of the partner at a coarse face. All four corner weights remain positive.
        w.grid.clear(int(np.ravel_multi_index((2, 2, 4), (8,)*3)), 1)
    else:
        s18_fix(w, 'dura', [0., 0., .001])
    w.tick()
    r = w.soft.report('brain')
    travel = np.max(np.abs(w.soft.nodes('brain')['u'] - before))
    print('wake, rounds, travel mm', r['couplingWake'], r['rounds'], travel)
    assert r['converged'] and r['rounds'] > 0 and travel > (1e-8 if edit else .0009)


def test_s18_open_side_of_coupled_cell():
    # Hold dura still and move the opened floor onto it, then away. The intact side is also held still.
    active = []
    for dz in (.03, -.03):
        w = s18_world(width=1, bottom=3, side=True, rho=(0., 1040.), gravity=.1)
        w.grid.clear(int(np.ravel_multi_index((2, 2, 3), (8,)*3)), 1)
        w.soft.set_dirichlet('brain', 1, [2., 2., 3.], [.51]*3, [0., 0., dz], 7, None)
        s18_fix(w, 'dura', [0.]*3)
        for _ in range(2):
            w.tick()
        r = w.soft.report('dura')
        assert r['converged'] and r['couplingNodes'] > 0
        active.append(r['anatomyForceN'])
    print('press, withdraw N', active)
    assert active[0] > 0. and active[1] == 0.


def test_s18_paired_stop():
    w = s18_world()
    s18_fix(w, 'brain', [0., 0., .01])
    w.soft.set_parameters({'contactRounds': 1})
    w.soft.set_contacts('dura', np.array([[2., 2., 4.5]]), np.array([[0., 0., -1.]]), [-.1], [.05])
    w.tick()
    assert w.soft.report('dura')['fallback']
    assert w.soft.report('brain')['fallback']
    for name in S18_REGIONS:
        assert not np.any(w.soft.nodes(name)['u']) and not np.any(w.soft.nodes(name)['v'])


def test_s18_driven_passivity():
    # Artificial 1 mm cube with mass chosen to put its rigid translation mode at 4 Hz (10 samples/cycle).
    # Check actuator work against kinetic + spring + uniaxial strain energy and impulse every tick.
    omega = 2*math.pi*4
    mass = KN/omega**2  # N s^2/mm
    w = s18_world(width=1, bottom=3, rho=(mass*1e12, 0.), young=(1e6, 1e6))
    s18_fix(w, 'brain', [0.]*3, mask=3)
    previous = work = momentum = imbalance = gain = 0.
    for i in range(400):
        z = .01*math.sin(omega*(i+1)*DT)
        s18_fix(w, 'dura', [0., 0., z])
        w.tick()
        force = s18_forces(w)[1, 2]
        nodes = w.soft.nodes('brain')
        u, v = nodes['u'][:, 2], nodes['v'][:, 2]
        top = nodes['rest'][:, 2] > 3.
        work += force*(z-previous)
        previous = z
        imbalance = max(imbalance, abs(force - (mass*v.mean()-momentum)/DT))
        momentum = mass*v.mean()
        energy = .5*(mass*np.mean(v*v) + KN*np.mean((z-u[top])**2) + (u[top].mean()-u[~top].mean())**2)
        gain = max(gain, energy-work)
    print('max excess energy N mm, impulse residual N', gain, imbalance)
    assert gain <= 1e-10 and imbalance <= 1e-9


def test_s18_tensile_release_is_irreversible_and_keeps_unilateral_contact():
    # A displacement-controlled retractor draws a single cortical cell away from fixed dura.
    w = s18_world(width=1, bottom=3, rho=(0., 1040.), gravity=.1)
    s18_fix(w, 'dura', [0.]*3)
    s18_fix(w, 'brain', [0., 0., -.34])
    w.tick()
    assert w.soft.report('dura')['couplingForceN'] == pytest.approx(.34*KN)
    intact = w.snapshot()
    s18_fix(w, 'brain', [0., 0., -.36])
    w.tick()
    assert w.soft.report('dura')['converged']
    assert not w.soft.report('dura')['couplingNodes']
    assert w.soft.report('dura')['couplingForceN'] == 0.
    opened = w.snapshot()
    for snap, attached in ((intact, True), (opened, False)):
        w.restore(snap)
        assert w.snapshot() == snap
        s18_fix(w, 'brain', [0., 0., -.1])
        w.tick()
        assert bool(w.soft.report('dura')['couplingNodes']) == attached
    s18_fix(w, 'brain', [0., 0., .03])
    for _ in range(2):
        w.tick()
    r = w.soft.report('dura')
    assert r['converged'] and not r['couplingNodes'] and r['anatomyForceN'] > 0.


def test_s18_puncture_uses_only_held_pressure_on_a_whole_step_stop():
    from test_physics_cutting import hands, probe, soft_block, steer

    # Synthetic thresholds in MPa. With contact 1 each row represents (1 mm / 4)^2.
    area = .25**2
    threshold = 5e-5

    def press(policy, strength=threshold):
        scene = soft_block({'punctureStrengthMPa': strength}, tools=[probe()], tear=0.)
        w = native.World(scene, hands(right=('probe', (8., 8., 10.6))))
        w.contact.set_parameters({'regionHalfMm': (10., 10., 10.)})
        assert w.contact.parameters()['lawRevision'] == 1
        w.soft.set_parameters({'contactRounds': 1, 'maxIterations': 1, 'failureRevision': policy})
        steer(w, 'right', (0., 0., -3.))
        for _ in range(60):
            w.tick()
            r = w.soft.report('brain')
            damage = sum(bool(flags & 4) for flags in w.cutting.ledger()['lacerated'].values())
            if r['fallback']:
                assert r['solved'] and not r['converged']
                assert not np.any(w.soft.nodes('brain')['u'])
                return max(r['contactForces'], default=0.), damage
            assert not damage
        pytest.fail('probe never forced a whole-step stop')

    assert press(3) == (0., 0)
    force, cells = press(5)
    print('held pressure row N, punctured cells', force, cells)
    assert force/area > threshold and cells == 4
    # Raising just the threshold must suppress puncture without changing the held force.
    high_force, cells = press(5, 1e-3)
    assert high_force == force and high_force/area < 1e-3 and cells == 0


def test_s18_coupling_scene_declaration_and_archive_precedence(monkeypatch):
    monkeypatch.delenv('RESECTIONLAB_NATIVE_COUPLING', raising=False)
    labels = np.zeros((3, 3, 3), np.uint16)
    labels[1, 1, 1:3] = [1, 2]
    regions = [dict(name=name, labels=[i+1], youngPa=[1e3], poissonRatio=.4, cellsPerElement=1)
               for i, name in enumerate(S18_REGIONS)]

    def scene(**declaration):
        return native.Scene(labels, np.eye(4), [dict(id=i, material='soft_tissue') for i in (1, 2)], [],
                            COUPLE_MATERIAL, dict(regions=regions, **declaration), [0., 0., 0.])

    plain = scene()
    declared = scene(couplingRevision=3, couplingNormalNPerMm3=.0039, couplingTangentialNPerMm3=.0224)
    assert plain.digest != scene(couplingRevision=1).digest
    assert declared.digest != scene(couplingRevision=3).digest
    first = native.World(declared).soft.parameters
    assert first['couplingRevision'] == 3 and first['couplingNormalNPerMm3'] == .0039
    assert first['couplingTangentialNPerMm3'] == .0224
    with pytest.raises(ValueError, match='coupling'):
        scene(couplingRevision=4)
    for old in (1, 2):
        monkeypatch.setenv('RESECTIONLAB_NATIVE_COUPLING', str(old))
        snap = native.World(declared).snapshot()
        monkeypatch.setenv('RESECTIONLAB_NATIVE_COUPLING', '3')
        new = native.World(declared)
        new.restore(snap)
        assert new.soft.parameters['couplingRevision'] == old and new.snapshot() == snap
