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
           extra_labels=None, sliding=()):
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
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': nu,
                         'prony': [list(p) for p in prony], 'cellsPerElement': cells_per_element,
                         'slidingLabels': list(sliding)}]}
    scene = native.Scene(labels, affine, regions, [], material, soft)
    world = native.World(scene)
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


def test_a_cleared_plane_separates_the_block_into_pieces_that_move_independently():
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
    # The left half is unloaded: at rest up to the one-tick lag of the element rotations (second order in the rotation
    # it had while loaded), and exactly at rest a tick later; the right half carries the load alone.
    lagged = np.abs(soft.displacement_at('brain', left)).max()
    assert lagged < 1e-2 * abs(before[2])
    tick(world)
    report = soft.report('brain')
    assert np.abs(soft.displacement_at('brain', left)).max() < 1e-12
    assert soft.displacement_at('brain', np.array([[6., 4., 4.]]))[0, 2] < -1e-4
    reactions = report['dirichlet']
    assert np.abs(reactions[1]).max() < 1e-12
    assert abs(reactions[2][2] - 1e-4) < 1e-9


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


def test_same_inputs_give_the_same_bytes():
    digests = []
    for _ in range(2):
        world, soft = _loaded_world()
        tick(world, 6)
        _slab(world, 3.)
        tick(world, 6)
        digests.append(world.digest())
    assert digests[0] == digests[1]


def test_mass_and_gravity_are_parameters_off_by_default():
    size = (8, 8, 8)
    world, soft = coupon(size, nu=.495)
    declare_all(soft, size)
    c, h = face_box(size, 2, 0)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    assert soft.parameters['gravity'] == (0., 0., 0.) and soft.density('brain') == [0.]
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
