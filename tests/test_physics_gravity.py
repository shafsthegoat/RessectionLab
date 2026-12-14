"""Unit P3a of the resident native physics world: gravity on the real head.

Stage 1, the weight of tissue (``physics/soft.hpp`` WEIGHT): per-label densities from the scene's label table, one
gravity vector (the scene's posture, ``World::gravity()``), buoyancy of an immersed region and the static settle at
activation. Analytic checks: a column hung from its top face elongates, and a column standing on its foot shortens,
by rho g L^2 / (2 E); rotating the posture rotates the sag; the immersed settle is the dry settle scaled by the
effective density. Persistence: the settle is part of the state (snapshot, restore, digest, workers). On the real
starts (optional local data) the settle displacement of the brain at the registered site is reported submerged and
dry. Skipped when the extension is not built (``python -m resectionlab.build_physics_native``).
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

native = physics_world.module()
ROOT = Path(__file__).resolve().parents[1]
G = 9.80665
RHO = 1040.
CSF = physics_world.CSF_DENSITY[0]
MATERIAL = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
            'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
            'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
            'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}


def block(size, *, gravity=(0., 0., -G), young=1e5, nu=.3, cells_per_element=1, density=RHO, immersion=0.,
          margin=2, outer=None, prony=()):
    """A world whose label 1 fills a block of ``size`` cells; RAS = voxel + .5 - margin (1 mm cells), so the block
    spans [0, size] mm. ``outer``: a larger block of label 1 around it (cells beyond ``size`` on every side) so a box
    declared on the inner part has far-field support. Returns (world, soft)."""
    pad = 0 if outer is None else outer
    shape = tuple(int(n) + 2 * margin + 2 * pad for n in size)
    labels = np.zeros(shape, np.uint16)
    lo = margin
    labels[lo:lo + size[0] + 2 * pad, lo:lo + size[1] + 2 * pad, lo:lo + size[2] + 2 * pad] = 1
    affine = np.eye(4)
    affine[:3, 3] = .5 - margin - pad
    region = {'id': 1, 'material': 'soft_tissue'}
    if density is not None:
        region['densityKgPerM3'] = float(density)
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': nu,
                         'prony': [list(p) for p in prony], 'cellsPerElement': cells_per_element,
                         'immersionDensityKgPerM3': float(immersion)}]}
    scene = native.Scene(labels, affine, [region], [], MATERIAL, soft, None if gravity is None else list(gravity))
    world = native.World(scene)
    return world, world.soft


def face(size, axis, side, eps=1e-6):
    L = np.asarray(size, float)
    centre, half = L / 2., L / 2. + eps
    centre[axis] = side * L[axis]
    half[axis] = eps
    return centre, half


def column(hanging, n=16, *, cells_per_element=1, young=1e5):
    """A 4 x 4 x n column under gravity -z held by a roller (z only) on its top face (``hanging``) or on its foot,
    and in x and y at one node of that face: a free uniaxial stress state under its weight. Returns the axial
    displacement of the free end's centre (mm; negative: down) and the soft family."""
    size = (4, 4, n)
    world, soft = block(size, young=young, cells_per_element=cells_per_element)
    soft.declare('brain', np.asarray(size) / 2., np.asarray(size) / 2. + 1.)
    held = 1 if hanging else 0
    c, h = face(size, 2, held)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.), 4)
    soft.set_dirichlet('brain', 2, np.array([2., 2., held * n]), (1e-6, 1e-6, 1e-6), (0., 0., 0.), 3)
    # The twist about the axis: a node on the x = 0 edge held in y (its lateral contraction is along x).
    soft.set_dirichlet('brain', 3, np.array([0., 2., held * n]), (1e-6, 1e-6, 1e-6), (0., 0., 0.), 2)
    world.tick()
    report = soft.report('brain')
    assert report['settlePasses'] >= 1 and report['converged']
    weight = abs(report['dirichlet'][1][2])
    assert weight == pytest.approx(RHO * 16e-9 * n * G, rel=1e-6)
    return soft.displacement_at('brain', np.array([[2., 2., (1 - held) * n]]))[0, 2], soft


@pytest.mark.parametrize('cells_per_element', [1, 2])
def test_hanging_column_elongates_and_standing_column_shortens_by_rho_g_L2_over_2E(cells_per_element):
    n, E = 16, 1e5
    analytic = RHO * G * (n * 1e-3) ** 2 / (2 * E) * 1e3   # mm
    hang, soft = column(True, n, cells_per_element=cells_per_element, young=E)
    stand, _ = column(False, n, cells_per_element=cells_per_element, young=E)
    err_hang, err_stand = abs(-hang - analytic) / analytic, abs(-stand - analytic) / analytic
    print(f'[P3a column] h={cells_per_element} mm: analytic {analytic:.6e} mm, hanging {-hang:.6e} ({100 * err_hang:.3f} %), '
          f'standing {-stand:.6e} ({100 * err_stand:.3f} %), settle passes {soft.report("brain")["settlePasses"]}')
    assert hang < 0 and err_hang < .02          # the free foot moves down: the hung column elongates
    assert stand < 0 and err_stand < .02        # the free top moves down: the standing column shortens


def _settled_cube(gravity, size=(6, 6, 6)):
    world, soft = block(size, gravity=gravity, young=2e3, nu=.45)
    soft.declare('brain', np.asarray(size) / 2., np.asarray(size) / 2. + 1.)
    for i, (axis, side) in enumerate((a, s) for a in range(3) for s in (0, 1)):
        c, h = face(size, axis, side)
        soft.set_dirichlet('brain', 10 + i, c, h, (0., 0., 0.))
    world.tick()
    nodes = soft.nodes('brain')
    return nodes['rest'] - np.asarray(size) / 2., nodes['u'], soft


def test_rotating_the_posture_rotates_the_sag_and_the_camera_is_no_input():
    p1, u1, soft = _settled_cube((0., 0., -G))
    p2, u2, _ = _settled_cube((-G, 0., 0.))
    R = np.array([[0., 0., 1.], [0., 1., 0.], [-1., 0., 0.]])   # R g1 = g2
    assert np.allclose(R @ np.array([0., 0., -G]), [-G, 0., 0.])
    index = {tuple(np.round(p, 6)): i for i, p in enumerate(p2)}
    rotated = np.array([u2[index[tuple(np.round(R @ p, 6))]] for p in p1])
    scale = np.abs(u1).max()
    assert scale > 1e-3
    np.testing.assert_allclose(rotated, u1 @ R.T, atol=1e-6 * scale)
    # An arbitrary (semisitting-like) posture: the cube's mean sag lies along gravity.
    g = np.array([.3, -.5, -.8])
    g = G * g / np.linalg.norm(g)
    _, u3, _ = _settled_cube(tuple(g))
    mean = u3.mean(axis=0)
    angle = np.arccos(np.dot(mean, g) / np.linalg.norm(mean) / G)
    print(f'[P3a posture] 90-degree rotation max error {np.abs(rotated - u1 @ R.T).max() / scale:.2e} of {scale:.4f} mm; '
          f'tilted posture mean sag {np.linalg.norm(mean):.5f} mm at {angle:.2e} rad from gravity')
    assert angle < 1e-3
    # The camera is no input of any physics law, and the soft family holds no gravity of its own.
    for path in sorted((ROOT / 'src/resectionlab/physics').glob('*.[ch]pp')):
        code = re.sub(r'//[^\n]*', '', path.read_text())   # code, not the comments that say so
        assert not re.search(r'camera|view(point|Matrix)', code, re.I), path.name
    assert 'gravity' not in soft.parameters


def test_immersed_settle_is_the_dry_settle_scaled_by_the_effective_density_and_draining_shifts_it():
    size = (6, 6, 12)

    def settled(immersion):
        world, soft = block(size, young=2e4, nu=.45, immersion=immersion)
        soft.declare('brain', np.asarray(size) / 2., np.asarray(size) / 2. + 1.)
        c, h = face(size, 2, 0)
        soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
        world.tick()
        return world, soft

    dry_world, dry = settled(0.)
    wet_world, wet = settled(CSF)
    assert wet.submerged('brain') and not dry.submerged('brain')
    ratio = wet.report('brain')['settleMaxMm'] / dry.report('brain')['settleMaxMm']
    print(f'[P3a buoyancy] dry settle {dry.report("brain")["settleMaxMm"]:.6f} mm, immersed '
          f'{wet.report("brain")["settleMaxMm"]:.6f} mm, ratio {ratio:.6f} (analytic {(RHO - CSF) / RHO:.6f})')
    assert ratio == pytest.approx((RHO - CSF) / RHO, rel=1e-3)
    # Draining the field puts the full weight on the tissue at once (brain shift): the dynamics move it to the dry
    # equilibrium.
    wet.set_submerged('brain', False)
    for _ in range(400):
        wet_world.tick()
    a, b = wet.nodes('brain')['u'], dry.nodes('brain')['u']
    assert np.abs(a - b).max() < 1e-3 * np.abs(b).max()
    with pytest.raises(ValueError, match='immersion'):
        dry.set_submerged('brain', True)


def test_settle_is_state_and_a_settled_region_does_not_resolve_while_nothing_acts():
    size = (6, 6, 6)   # 3 levels: at 8^3 one-millimetre elements on far-field support alone the multigrid breaks down (known)

    def make(workers):
        world, soft = block(size, young=2e3, nu=.45, outer=8, immersion=CSF)
        soft.set_parameters({'workers': workers, 'permuteTasks': workers == 4})
        soft.declare('brain', np.asarray(size) / 2., np.asarray(size) / 2.)
        return world, soft

    world, soft = make(1)
    world.tick()
    report = soft.report('brain')
    assert report['settlePasses'] >= 1 and report['settleMaxMm'] > 0. and report['converged']
    baseline = world.snapshot()
    u = soft.nodes('brain')['u'].copy()
    world.tick()
    assert soft.report('brain')['totalIterations'] == 0          # at rest: no solve on an idle tick
    assert np.array_equal(soft.nodes('brain')['u'], u)
    for workers in (2, 4):
        other, _ = make(workers)
        other.tick()
        assert other.snapshot() == baseline, workers
    # Reset to the settled baseline: no re-settle, same bytes.
    fresh, fresh_soft = make(1)
    fresh.restore(baseline)
    assert fresh.snapshot() == baseline
    fresh.tick()
    assert fresh_soft.report('brain')['settlePasses'] == report['settlePasses']
    assert fresh_soft.report('brain')['totalIterations'] == 0
    world.restore(baseline)
    world.tick()
    assert world.snapshot() == fresh.snapshot()


def test_a_label_without_density_has_no_weight():
    size = (4, 4, 8)
    world, soft = block(size, density=None)
    soft.declare('brain', np.asarray(size) / 2., np.asarray(size) / 2. + 1.)
    c, h = face(size, 2, 1)
    soft.set_dirichlet('brain', 1, c, h, (0., 0., 0.))
    world.tick()
    assert soft.density('brain') == [0.] and soft.report('brain')['maxDisplacementMm'] == 0.


# --- the real starts (optional local data) ----------------------------------------------------------------------------

def _real(package):
    import sys
    sys.path.insert(0, str(ROOT / 'tests'))
    from test_physics_grid import _start
    return _start(package)


def _starts():
    import sys
    sys.path.insert(0, str(ROOT / 'tests'))
    from sandbox_start import SANDBOX_START
    from test_physics_grid import INTACT
    return [pytest.param(SANDBOX_START, id='prepared'), pytest.param(INTACT, id='intact')]


def _site():
    import sys
    sys.path.insert(0, str(ROOT / 'tests'))
    from sandbox_start import SANDBOX_START
    path = Path(SANDBOX_START).parent / 'registered-site.json'
    if not path.exists():
        pytest.skip('registered site absent')
    site = json.loads(path.read_text())
    return np.asarray(site['patchCentreRasMm'], float)


@pytest.mark.parametrize('package', _starts())
def test_real_start_brain_settle_submerged_and_dry(package):
    engine, scene, _ = _real(package)
    world = native.World(scene)
    for owner, cells in physics_world.moved_body_cells(engine).items():
        for cell in cells:
            world.grid.set_owner(cell, owner)
    soft = world.soft
    site = _site()
    load0 = os.getloadavg()[0]
    soft.declare('brain', site, (12., 12., 12.))
    t = time.perf_counter()
    world.tick()
    first_ms = (time.perf_counter() - t) * 1e3
    wet = soft.report('brain')
    assert soft.submerged('brain') and wet['settlePasses'] >= 1 and wet['converged']
    idle = []
    for _ in range(20):
        t = time.perf_counter()
        world.tick()
        idle.append((time.perf_counter() - t) * 1e3)
    soft.set_submerged('brain', False)
    soft.settle(world, 'brain')
    dry = soft.report('brain')
    print(f'[P3a real {Path(package).name}] gravity {scene.gravityRasMPerS2}, density {soft.density("brain")}, '
          f'elements {wet["elements"]}: settle submerged max {wet["settleMaxMm"]:.5f} mm in {wet["settlePasses"]} passes '
          f'({wet["settleMs"]:.1f} ms; first tick {first_ms:.1f} ms), dry max {dry["settleMaxMm"]:.5f} mm '
          f'({dry["settlePasses"]} passes, {dry["settleMs"]:.1f} ms); idle tick p50 {np.median(idle):.3f} ms; '
          f'load {load0:.2f} -> {os.getloadavg()[0]:.2f}')
    assert 0. < wet['settleMaxMm'] < 1. and dry['settleMaxMm'] > wet['settleMaxMm']
