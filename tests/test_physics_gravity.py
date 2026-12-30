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
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import physics_episode, physics_world
from resectionlab import surgical_state_stream as stream

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

native = physics_world.module()
ROOT = Path(__file__).resolve().parents[1]
G = 9.80665
RHO = 1040.
CSF = physics_world.CSF_DENSITY[0]
AXES = [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]
MATERIAL = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
            'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
            'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
            'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}


def block(size, *, gravity=(0., 0., -G), young=1e5, nu=.3, cells_per_element=1, density=RHO, immersion=0.,
          margin=2, outer=None, prony=(), region_name="brain"):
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
    soft = {'regions': [{'name': region_name, 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': nu,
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
    size = (6, 6, 6)   # 3 levels (8^3, four levels: test_a_four_level_box_on_far_field_support_alone_settles_and_converges)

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


def test_a_four_level_box_on_far_field_support_alone_settles_and_converges():
    # 8^3 one-millimetre elements: four multigrid levels. The six power steps underestimated the top of the spectrum
    # there and the Chebyshev V-cycle was indefinite: CG broke down at iteration 0 (residual 2.0). The eight-node bound
    # now holds from four levels up (soft_solver.cpp ``bound``); the reference path keeps the estimate.
    size = (8, 8, 8)
    world, soft = block(size, young=2e3, nu=.45, outer=8, immersion=CSF)
    soft.declare('brain', np.asarray(size) / 2., np.asarray(size) / 2.)
    soft.sync(world)
    soft.settle(world, 'brain')
    report = soft.report('brain')
    assert report['levels'] == 4
    assert report['converged'] and report['residual'] <= 1e-8 and report['unconvergedTicks'] == 0
    assert 0. < report['settleMaxMm'] < 1.
    world.tick()
    assert soft.report('brain')['totalIterations'] == 0          # settled: at rest on the next tick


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
    assert dry['converged']
    if dry['rejectedSettles'] > wet['rejectedSettles']:
        world.tick()
        assert soft.report('brain')['rounds'] > 0  # proximal guess is not a resting equilibrium


# --- stage 2: scalp and dura as deformable layers -----------------------------------------------------------------------

def test_layer_regions_carry_their_materials_and_provenance():
    for name, table in physics_world.LAYER_PARAMETERS.items():
        assert table['youngPa'][1].startswith('verified-from-source')
        for key, (_, text) in {**table, **physics_world.LAYER_COMMON}.items():
            assert text, (name, key)


def test_each_revision_of_the_scalp_law_declares_only_its_own_numbers(monkeypatch):
    from types import SimpleNamespace
    names = {1: 'Skin', 2: 'Subcutaneous tissue and galea', 3: 'Temporalis muscle', 18: 'Loose areolar tissue', 19: 'Pericranium', 4: 'Skull bone'}
    regions = [dict(id=i, name=name, material='bone' if i == 4 else 'soft_tissue') for i, name in names.items()]
    rows = {}
    for law in (1, 2, 3):
        monkeypatch.setenv('RESECTIONLAB_NATIVE_SCALP_LAW', str(law))
        rows[law] = physics_world.layer_regions(SimpleNamespace(scene=SimpleNamespace(regions=regions)))[0]
    assert set(rows[1]['youngPa']) == {22.5e6} and set(rows[2]['youngPa']) == {4.4e6}
    assert dict(zip(rows[3]['labels'], rows[3]['youngPa'])) == {1: 4.4e6, 2: .56e6, 3: 4.4e6, 18: .25e6}
    assert 'viscositySeconds' not in rows[1] | rows[2] and rows[3]['viscositySeconds'] == .1
    told = json.loads(rows[3]['provenanceJson'])
    assert {'youngPa.subcutaneous', 'youngPa.areolar', 'viscositySeconds'} <= set(told)
    assert not {'youngPa.subcutaneous', 'viscositySeconds'} & set(json.loads(rows[2]['provenanceJson']))


def tied_layer(tied=True, *, gravity=(0., 0., -G), size=(8, 8, 4)):
    """A soft layer (label 1, 4 cells thick, 22.5 MPa) on a bone slab (label 2) below it: tied, or resting on it with
    nothing attaching it."""
    margin = 2
    shape = (size[0] + 2 * margin, size[1] + 2 * margin, size[2] + 2 * margin + 2)
    labels = np.zeros(shape, np.uint16)
    labels[margin:margin + size[0], margin:margin + size[1], margin:margin + 2] = 2
    labels[margin:margin + size[0], margin:margin + size[1], margin + 2:margin + 2 + size[2]] = 1
    affine = np.eye(4)
    affine[:3, 3] = .5 - margin
    regions = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO},
               {'id': 2, 'material': 'bone', 'densityKgPerM3': 1920.}]
    soft = {'regions': [{'name': 'scalp', 'labels': [1], 'youngPa': [22.5e6], 'poissonRatio': .45,
                         'cellsPerElement': 2, 'tiedLabels': [2] if tied else []}]}
    world = native.World(native.Scene(labels, affine, regions, [], MATERIAL, soft, list(gravity)))
    centre = np.array([size[0] / 2., size[1] / 2., 2. + size[2] / 2.])
    world.soft.declare('scalp', centre, centre + 1.)
    return world, world.soft


def _peel_coupon(name, *, edge=1, adhesive=None, workers=1, gravity=(0., 0., 0.), hinge=False, probe=False):
    """A cut tongue, with its hinge continuous at x=4. Substrate inside the element for edge=2.
    This is a mechanics coupon. No user controls or real clamp are being tested here."""
    shape = (22, 10, 8)
    labels = np.zeros(shape, np.uint16)
    labels[1:21, 1:9, 1:3] = 2
    labels[1:5, 1:9, 3] = 1
    labels[5:19, 3:7, 3] = 1
    regions = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO},
               {'id': 2, 'material': 'bone', 'densityKgPerM3': 1920.}]
    law = {'name': name, 'labels': [1], 'youngPa': [physics_world.LAYER_PARAMETERS[name]['youngPa'][0]],
           'poissonRatio': .45, 'cellsPerElement': edge, 'tiedLabels': [2], **(adhesive or {})}
    tools = []
    if probe:
        import test_physics_contact as tc
        tools.append(dict(id='probe', toolShape=tc.sphere(.5)))
    scene = native.Scene(labels, np.eye(4), regions, tools, MATERIAL, {'regions': [law]}, list(gravity))
    if probe:
        world = native.World(scene, tc.hands(right=('probe', (18., 4., 5.5))))
        world.contact.set_parameters({'regionHalfMm': (5., 4., 4.), 'recentreMm': 1.5})
        tc.move(world, 'right', (3., 4., 5.5))
    else:
        world = native.World(scene)
    world.soft.set_parameters({'workers': workers, 'permuteTasks': workers > 1})
    # In bending, let the broad root continue out of the solved cover on the left.
    if not probe:
        world.soft.declare(name, (11., 5., 3.), (8.5 if hinge else 11., 5., 1.))
    world.tick()
    return world, np.arange(labels.size).reshape(shape)[:, :, 3]


def _adhesive(name):
    energy = physics_world.INTERFACE_ENERGY_N_PER_MM[name, 'bone'][0]
    return dict(peelRevision=2, peelEnergyNPerMm=energy, peelStiffnessNPerMm3=2. * energy)


@pytest.mark.parametrize('name,edge', [('scalp', 2), ('dura', 1)])
def test_peel_work_is_irreversible_excludes_compression_and_is_archived(name, edge):
    world, cell = _peel_coupon(name, edge=edge, adhesive=_adhesive(name))
    assert world.soft.region_input(name)['peelRevision'] == 2
    fixed, _ = _peel_coupon(name, edge=edge)
    assert world.digest() != fixed.digest()
    initial = world.snapshot()
    def drive(w, dz):
        # Uniform translation for a constitutive check only. Energy per area is exactly k dz²/2.
        w.soft.set_dirichlet(name, 10, (10., 5., 3.), (12., 6., 2.), (0., 0., dz))
        w.tick()
        return w.soft.tie_released(name, int(cell[18, 4]))
    assert not drive(world, -1.01)
    world.restore(initial)
    assert not drive(world, .99)
    assert drive(world, 1.01)
    assert not drive(fixed, 1.01)
    saved = world.snapshot()
    fresh, _ = _peel_coupon(name, edge=edge, adhesive=_adhesive(name), workers=4)
    fresh.restore(saved)
    assert fresh.soft.tie_released(name, int(cell[18, 4]))
    assert fresh.digest() == world.digest()
    for w in (world, fresh):
        w.soft.remove(name, 10)
        w.tick()
    assert fresh.digest() == world.digest()
    assert world.grid.removed_sub_samples == 0


@pytest.mark.parametrize('name', ['scalp', 'dura'])
def test_peel_survives_a_moving_probe_install(monkeypatch, name):
    """Pull past the work limit between worker launch and install. Do not edit the grid."""
    def make(path):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        return _peel_coupon(name, adhesive=_adhesive(name), probe=True)

    w, cells = make('')
    oracle, _ = make('soft-full-rebuild')
    stripe = cells[5:19, 3:7].ravel().tolist()
    due = 0
    previous = set()
    counts = []
    for step in range(1, 45):
        if not due:
            due = w.soft.report(name)['installTick']
        for current in (w, oracle):
            if due and current.ticks == due - 3:
                current.soft.set_dirichlet(name, 10, (10., 5., 3.), (12., 6., 2.), (0., 0., 1.01))
            if due and current.ticks == due - 2:
                current.soft.remove(name, 10)
            current.tick()
        now = {c for c in stripe if w.soft.tie_released(name, c)}
        counts.append(len(now))
        assert previous <= now, (w.ticks, due, counts)
        assert now == {c for c in stripe if oracle.soft.tie_released(name, c)}
        if w.ticks == due:
            assert w.soft.report(name)['installed'] and previous
        previous = now
    print(name, 'first install', due, 'released by step', counts)
    assert due and previous and w.grid.removed_sub_samples == 0


@pytest.mark.parametrize('name,edge', [('dura', 1), ('scalp', 2)])
@pytest.mark.parametrize('cut', [False, True])
def test_first_bone_edit_after_restore_wakes_the_tied_layer(name, edge, cut):
    args = dict(edge=edge, adhesive=_adhesive(name), gravity=(0., 0., -G))
    original, cells = _peel_coupon(name, **args)
    resumed, _ = _peel_coupon(name, **args)
    resumed.restore(original.snapshot())
    assert resumed.snapshot() == original.snapshot()
    for world in (original, resumed):
        if cut:
            world.grid.clear(int(cells[18, 4]) - 1, 0x8888888888888888)
        world.tick()
        assert world.soft.report(name)['topologyChanged'] == cut
    assert resumed.snapshot() == original.snapshot()
    for world in (original, resumed):
        world.tick()
    assert resumed.snapshot() == original.snapshot()


@pytest.mark.parametrize('name,edge', [('dura', 1), ('scalp', 2)])
@pytest.mark.parametrize('interrupt', ['none', 'substrate', 'cover', 'restore', 'law'])
def test_peel_refresh_matches_full_scan(monkeypatch, name, edge, interrupt):
    """Peel only part of the tongue, also with another edit before the next sync."""
    def run(paths, workers):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w, cells = _peel_coupon(name, edge=edge, adhesive=_adhesive(name), workers=workers)
        initial = w.snapshot()
        w.soft.trace_contacts(True)
        w.soft.set_dirichlet(name, 10, (16., 5., 3.), (4., 4., 2.), (0., 1.05, .35))
        w.tick()
        assert w.soft.tie_released(name, int(cells[18, 4]))
        assert not w.soft.tie_released(name, int(cells[3, 4]))
        w.soft.remove(name, 10)
        if interrupt == 'substrate':
            w.grid.clear(int(cells[5, 4]) - 1, 0x8888888888888888)
        elif interrupt == 'cover':
            w.soft.declare(name, (13., 5., 3.), (7., 5., 1.))
        elif interrupt == 'law':
            w.soft.set_parameters({'lawRevision': 4})
        elif interrupt == 'restore':
            w.restore(initial)
        result = []
        for _ in range(4):
            w.tick()
            if not result:
                expected = int(bool(paths) or interrupt != 'none')
                assert w.soft.contact_trace(name)['fullScans'] == expected
            result.append(w.snapshot())
        return result

    assert run('', 2) == run('soft-rescan-peel', 1)


@pytest.mark.parametrize('edge', [1, 2])
def test_peel_follows_the_contacting_face_inside_or_between_elements(edge):
    w, cells = _peel_coupon('scalp', edge=edge, adhesive=_adhesive('scalp'))
    lip, beside = int(cells[18, 4]), int(cells[18, 5])
    # Clear only the outermost quarter of bone under one cell. 48 of 64 samples remain.
    w.grid.clear(lip - 1, 0x8888888888888888)
    w.tick()
    assert w.soft.report('scalp')['topologyChanged']
    assert int(w.grid.mask(np.array([lip - 1]))[0]).bit_count() == 48
    w.soft.set_dirichlet('scalp', 10, (10., 5., 3.), (12., 6., 2.), (1.01, 0., 0.))
    w.tick()
    assert not w.soft.tie_released('scalp', lip)  # the cut had already eliminated that bond
    assert w.soft.tie_released('scalp', beside)  # adjacent retained bond fails in shear
    assert w.grid.removed_sub_samples == 16


@pytest.mark.parametrize('declaration', [{'peelRevision': 3}, {'peelRevision': 2}, {'peelEnergyNPerMm': .1},
                                         dict(_adhesive('scalp'), peelStiffnessNPerMm3=float('nan'))])
def test_peel_requires_explicit_positive_law(declaration):
    with pytest.raises(ValueError, match='peel'):
        _peel_coupon('scalp', adhesive=declaration)


@pytest.mark.parametrize('name', ['scalp', 'dura'])
def test_peel_a_cut_strip_with_a_clamp_stand_in_then_let_go(name):
    """A mechanical test only. Three springs have no slip limit and are not the forceps.
    The grip pulls the free lip of a nominal 1 mm coupon. No part of the tongue is posed."""
    w, cells = _peel_coupon(name, adhesive=_adhesive(name), gravity=(0., 0., -G), hinge=True)
    soft = w.soft
    rest = np.array([[18., y, 3.] for y in (3., 4.5, 6.)])
    hinge = np.array([[4., 4.5, 3.]])
    peak = 0.
    counts = []
    for j in range(1, 113):
        a = np.deg2rad(min(110., j * 1.25))
        delta = np.array([14. * (np.cos(a) - 1.), 0., 14. * np.sin(a)])
        for i, point in enumerate(rest):
            soft.set_hold(name, 800 + i, point, point + delta, .1)
        w.tick()
        r = soft.report(name)
        assert r['converged'] and not r['fallback']
        peak = max(peak, sum(np.linalg.norm(v) for v in r['holds'].values()))
        counts.append(sum(soft.tie_released(name, int(cell)) for cell in cells[5:19, 3:7].flat))
    root = soft.deformed(name, hinge)[0]
    folded = soft.deformed(name, rest)[1] - root
    angle = np.rad2deg(np.arctan2(folded[2], folded[0]))
    print(f'{name} stand-in, {peak:.3f} N peak, {counts[-1]} released cells, held at {angle:.2f} degrees')
    assert counts[0] == 0 and counts[-1] == 56 and counts == sorted(counts) and len(set(counts)) > 3
    assert angle > 90 and np.linalg.norm(root - hinge[0]) < 1.
    assert not soft.tie_released(name, int(cells[3, 4]))
    for i in range(len(rest)):
        soft.remove(name, 800 + i)
    for _ in range(40):
        w.tick()
    assert np.linalg.norm(soft.deformed(name, rest)[1] - rest[1]) < .1
    assert soft.tie_released(name, int(cells[18, 4]))
    assert w.grid.removed_sub_samples == 0


def test_a_tied_layer_hangs_from_the_bone_in_any_posture():
    for g in ((0., 0., -G), (0., 0., G), (G, 0., 0.)):
        world, soft = tied_layer(gravity=g)
        world.tick()
        r = soft.report('scalp')
        assert r['settlePasses'] >= 1 and r['converged'] and r['heldNodes'] == 0
        assert 0. < r['settleMaxMm'] < 1e-3      # a 22.5 MPa layer under its own weight barely moves
    # Untied, nothing attaches it: S4 (ENTRY, attach.hpp) makes it a fragment when its region activates, a rigid voxel
    # body of its 256 cells that rests on the bone within the penetration gate and sleeps (before S4 it rested on the
    # bone as soft tissue through the anatomy rows).
    free, soft = tied_layer(tied=False)
    free.tick()
    (d,) = free.attach.detachments()
    assert d['entered'] and d['cells'] == 256 and d['massKg'] == pytest.approx(RHO * 8 * 8 * 4 * 1e-9, rel=1e-12)
    assert soft.report('scalp')['elements'] == 0
    for _ in range(10):
        free.tick()
    s = free.rigid.state(d['body'])
    assert s['asleep'] and free.rigid.contacts()['deepestMm'] <= .1 and abs(s['position'][2] - 4.) <= .1


def _profile(scene, engine, centre, outward):
    classes = {int(r['id']): physics_world.cutting_class(r) for r in engine.scene.regions}
    inverse = np.linalg.inv(np.asarray(scene.affine))
    labels = np.asarray(scene.labels)
    top = bone = None
    for s in np.arange(30., -5., -.05):
        ijk = np.floor((inverse @ np.append(centre + s * outward, 1.))[:3] + .5).astype(int)
        if np.any(ijk < 0) or np.any(ijk >= labels.shape):
            continue
        label = int(labels[tuple(ijk)])
        if label and top is None:
            top = s
        if label and classes.get(label) == 'bone':
            bone = s
            break
    return top, bone


@pytest.mark.parametrize('package', _starts())
def test_real_start_scalp_and_dura_layers_settle_and_an_incision_opens_under_gravity(package):
    """On a real start: the scalp and dura regions around the registered site (element counts, settle, idle and
    post-cut tick cost); a 10 mm full-thickness scalp kerf (0.5 mm wide, cleared with a grid solid above the bone) and
    the gap that opens across it (no in-vivo prestress is represented: gravity and the cut's own release only)."""
    engine, scene, _ = _real(package)
    world = native.World(scene, physics_world.hands_from_engine(engine))
    for owner, cells in physics_world.moved_body_cells(engine).items():
        for cell in cells:
            world.grid.set_owner(int(cell), owner)
    world.contact.set_parameters({'autoRegion': False})
    soft = world.soft
    for name, labels in (('scalp', [1, 2, 3]), ('dura', [6])):
        assert soft.region_input(name)['labels'] == labels and soft.region_input(name)['tiedLabels'] == [4, 5]
    site = json.loads((Path(_starts()[0].values[0]).parent / 'registered-site.json').read_text())
    point = np.asarray(site['posedPiaRasMm'], float)
    outward = np.asarray(site['cusaStandoffRasMm'], float) - point
    outward /= np.linalg.norm(outward)
    top, bone = _profile(scene, engine, point, outward)
    # Off the craniotomy: 25 mm sideways along the scalp, where the intact layers are.
    side = np.cross(outward, [0., 0., 1.])
    side /= np.linalg.norm(side)
    centre = point + 25. * side
    top, bone = _profile(scene, engine, centre, outward)
    assert top is not None and bone is not None and top > bone
    mid = centre + .5 * (top + bone) * outward
    for name in ('scalp', 'dura', 'brain'):
        soft.declare(name, mid, (12., 12., 12.))
    load0 = os.getloadavg()[0]
    t = time.perf_counter()
    world.tick()
    first = (time.perf_counter() - t) * 1e3
    reports = {n: soft.report(n) for n in ('scalp', 'dura', 'brain')}
    idle = []
    for _ in range(20):
        t = time.perf_counter()
        world.tick()
        idle.append((time.perf_counter() - t) * 1e3)
    along = np.cross(outward, side)
    probe = np.array([mid - .75 * side, mid + .75 * side])
    before = soft.deformed('scalp', probe)
    kerf = {'kind': 'box', 'centre': list(centre + .5 * (top + bone + .6) * outward),
            'axes': [list(side), list(along), list(outward)], 'half': [.25, 5., .5 * (top - bone - .6) + 1.]}
    world.grid.clear_solid(kerf, ['soft_tissue'])
    cut = []
    for _ in range(80):
        t = time.perf_counter()
        world.tick()
        cut.append((time.perf_counter() - t) * 1e3)
    after = soft.deformed('scalp', probe)
    gap0 = float(np.dot(before[1] - before[0], side))
    gap1 = float(np.dot(after[1] - after[0], side))
    r = soft.report('scalp')
    print(f'[P3a layers {Path(package).name}] scalp {top - bone:.1f} mm thick at 25 mm from the site; elements scalp '
          f'{reports["scalp"]["elements"]} dura {reports["dura"]["elements"]} brain {reports["brain"]["elements"]}; '
          f'settle max scalp {reports["scalp"]["settleMaxMm"]:.2e} dura {reports["dura"]["settleMaxMm"]:.2e} brain '
          f'{reports["brain"]["settleMaxMm"]:.2e} mm; first tick {first:.1f} ms, idle p50 {np.median(idle):.3f} ms; '
          f'kerf gap across {gap0:.4f} -> {gap1:.4f} mm (opening {gap1 - gap0:+.2e} mm), post-cut tick p50/p95 '
          f'{np.median(cut):.2f}/{np.percentile(cut, 95):.2f} ms, scalp converged {r["converged"]}, pieces '
          f'{r["pieces"]}; load {load0:.2f} -> {os.getloadavg()[0]:.2f}')
    assert reports['scalp']['elements'] > 0 and reports['scalp']['settlePasses'] >= 1
    assert r['converged']


# --- stage 3: what is cut free falls ---------------------------------------------------------------------------------

def plate(*, below=None, gravity=(0., 0., -G), tools=(), hands_spec=None):
    """A bone plate 3 mm thick across the scene (label 2, cells k = 11..13) with, ``below``: nothing ('air') or a one-cell dura
    layer (label 3, tied to the bone) on a brain block (label 1, k = 2..9) ('dura'). RAS = voxel (1 mm cells)."""
    labels = np.zeros((24, 24, 24), np.uint16)
    labels[:, :, 11:14] = 2                  # the plate continues beyond the scene (far field)
    soft_regions = []
    if below == 'dura':
        labels[:, :, 2:10] = 1
        labels[:, :, 10] = 3
        soft_regions = [{'name': 'brain', 'labels': [1], 'youngPa': [2e3], 'poissonRatio': .45, 'cellsPerElement': 2,
                         'slidingLabels': [2, 3]},
                        {'name': 'dura', 'labels': [3], 'youngPa': [70e6], 'poissonRatio': .45, 'cellsPerElement': 1,
                         'tiedLabels': [2]}]
    regions = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO},
               {'id': 2, 'material': 'bone', 'densityKgPerM3': 1920.},
               {'id': 3, 'material': 'membrane', 'densityKgPerM3': RHO}]
    scene = native.Scene(labels, np.eye(4), regions, list(tools), MATERIAL,
                         {'regions': soft_regions} if soft_regions else None, list(gravity))
    return native.World(scene, hands_spec) if hands_spec else native.World(scene)


def ring(world, *, bridge=False, classes=('bone',)):
    """A closed 1 mm kerf around the 7 x 7 cell island i, j = 9..15 through the plate (or open by a 2 mm bridge)."""
    sides = [((8., 12., 12.), (.5, 4.5, 2.)), ((12., 8., 12.), (4.5, .5, 2.)), ((12., 16., 12.), (4.5, .5, 2.))]
    if bridge:
        sides += [((16., 9.5, 12.), (.5, 2., 2.)), ((16., 14.5, 12.), (.5, 2., 2.))]   # j = 11, 12 stay
    else:
        sides += [((16., 12., 12.), (.5, 4.5, 2.))]
    for centre, half in sides:
        world.grid.clear_solid({'kind': 'box', 'centre': list(centre), 'axes': AXES, 'half': list(half)}, list(classes))


ISLAND_KG = 1920. * 7 * 7 * 3 * 1e-9


def _detached(world):
    return world.attach.detachments()


def test_a_bone_island_cut_free_falls_in_free_flight():
    world = plate(below='air')
    world.tick()
    ring(world)
    world.tick()                         # the check at the end of this tick frees the island
    (d,) = _detached(world)
    assert not d['soft'] and d['cells'] == 147 and d['massKg'] == pytest.approx(ISLAND_KG, rel=1e-12)
    body = world.rigid.state(d['body'])
    z0 = body['position'][2]
    assert z0 == pytest.approx(12., abs=1e-9)
    for n in range(1, 5):
        world.tick()
    fall = z0 - world.rigid.state(d['body'])['position'][2]
    analytic = .5 * G * (4 / 40.) ** 2 * 1e3
    print(f'[P3a island] free fall after 0.1 s {fall:.6f} mm (analytic {analytic:.6f}); report {world.attach.report()}')
    assert fall == pytest.approx(analytic, rel=1e-2)
    pub = native.Publication()
    world.publish(pub, 1, True)
    fields = {f['name']: f for f in pub.take()}
    assert len(fields['detachedCells']['keys']) == 147 and d['body'] in list(fields['rigidBodies']['keys'])


def test_a_free_body_is_published_with_its_cells_and_its_place_is_published_empty():
    """What the page draws a piece from: its cells and masks once (``bodyCellsV1``), and from the same tick nothing where
    it was (``materialBoundaryV1``), nor over it, where the page draws the tissue's registered surface beside its cells. A
    prepared start's folded flap (a small owner id) is neither."""
    world = plate(below='air')
    world.tick()
    world.grid.set_owner(2 * 576 + 2 * 24 + 12, 3)
    start = world.snapshot()
    pub, fields = native.Publication(), physics_episode.NativeFields()

    def publish(revision, full=False):
        world.publish(pub, revision, full)
        return {delta['name']: delta for delta in pub.take() if fields.take(delta) is not None}

    def compare(world):
        full, held = native.Publication(), physics_episode.NativeFields()
        world.publish(full, 1, True)
        for delta in full.take():
            held.take(delta)
        for field in (stream.WALL, stream.BODY_CELLS):
            for have, want in zip(fields.rows[field], held.rows.get(field, fields.rows[field])):
                assert np.array_equal(have, want), stream.TYPED[field][0]

    assert 'bodyCellsV1' not in publish(1, True)
    # One corner sample of the island goes first: the piece takes a cut cell along.
    corner = 9 * 576 + 9 * 24 + 13
    world.grid.clear(corner, 1)
    ring(world)
    assert 'bodyCellsV1' not in publish(2)
    before = dict(zip(fields.rows[stream.WALL][0].tolist(), fields.rows[stream.WALL][1]))
    world.tick()
    (d,) = _detached(world)
    assert {'bodyCellsV1', 'materialBoundaryV1', 'rigidBodies'} <= set(publish(3))
    keys, rows = fields.rows[stream.BODY_CELLS]
    island = [(i * 24 + j) * 24 + k for i in range(9, 16) for j in range(9, 16) for k in range(11, 14)]
    assert keys.tolist() == island and set(rows[:, 0].tolist()) == {d['body']}
    masks = rows[:, 1].astype(np.uint64) | rows[:, 2].astype(np.uint64) << np.uint64(32)
    assert np.array_equal(masks, world.grid.mask(island)) and bin(int(masks[island.index(corner)])).count('1') == 63
    after = dict(zip(fields.rows[stream.WALL][0].tolist(), fields.rows[stream.WALL][1]))
    for cell in island:
        label, low, high = after[cell][:3]
        assert label & 0xffff == 2 and not label & 1 << 16 and low == high == 0
        assert label & 1 << 18 or (after[cell][19:].view(np.int8) <= 0).all()
    # Everything around it is published as before, and the grid still holds the piece's material.
    assert all(np.array_equal(row, after[cell]) for cell, row in before.items() if cell not in set(island))
    assert world.grid.removed_sub_samples == 1 + 64 * 32 * 3

    def opened(rows, i, j, k):
        cell = (i * 24 + j) * 24 + k
        return any(key < 0 and (-1 - key) % 24 ** 3 == cell and (row[19:].view(np.int8) < 0).all() for key, row in rows.items())
    for i in range(9, 16):
        for j in range(9, 16):
            assert opened(after, i, j, 10) and opened(after, i, j, 14) and opened(after, i, j, 16)
    assert not opened(before, 12, 12, 14) and not any(opened(after, 4, j, k) for j in range(24) for k in (10, 14))
    compare(world)
    again = plate(below='air')
    again.restore(world.snapshot())
    compare(again)
    world.tick()
    assert not {'bodyCellsV1', 'materialBoundaryV1'} & set(publish(4))
    # Reset: the piece is gone from the stream and its place is whole.
    world.restore(start)
    publish(5)
    assert not len(fields.rows[stream.BODY_CELLS][0]) and not set(island) & set(fields.rows[stream.WALL][0].tolist())
    assert not len(fields.rows[stream.WALL][0])


def test_the_page_is_told_the_densities_that_place_a_body():
    """The pose of a body is of its centre of mass, so the page needs the densities as well as the cells."""
    labels = np.zeros((24, 24, 24), np.uint16)
    labels[:12, :, 11:14], labels[12:, :, 11:14] = 2, 4
    densities = {2: 1000., 4: 2000.}
    scene = native.Scene(labels, np.eye(4), [{'id': i, 'material': 'bone', 'densityKgPerM3': rho} for i, rho in densities.items()],
                         [], MATERIAL, None, [0., 0., -G])
    assert dict(physics_episode._native_world_display(SimpleNamespace(state={}), scene)['labelDensitiesV1']) == densities
    world = native.World(scene)
    world.tick()
    ring(world)
    world.tick()
    (d,) = _detached(world)
    cells = np.array([(i, j, k) for i in range(9, 16) for j in range(9, 16) for k in range(11, 14)])
    weight = np.where(cells[:, 0] < 12, 1000., 2000.)
    centre = weight @ cells / weight.sum()
    assert np.allclose(world.rigid.state(d['body'])['position'], centre, atol=1e-9) and abs(centre[0] - 12.) > .5


def test_a_bridged_island_stays_until_the_bridge_is_cleared():
    world = plate(below='air')
    world.tick()
    ring(world, bridge=True)
    world.tick()
    assert _detached(world) == [] and world.attach.report()['floods'] >= 0
    world.grid.clear_solid({'kind': 'box', 'centre': [16., 12., 12.], 'axes': AXES, 'half': [.5, 1.5, 2.]}, ['bone'])
    world.tick()
    (d,) = _detached(world)
    assert d['cells'] == 147
    for _ in range(4):
        world.tick()
    assert world.rigid.state(d['body'])['position'][2] < 12. - 40.



@pytest.mark.parametrize('below', ['air', 'dura'])
def test_attachment_flood_rows_match_the_reference_path(monkeypatch, below):
    def sample(world, revision):
        publication = native.Publication()
        world.publish(publication, revision, True)
        rows = next((row for row in publication.take() if row['name'] == 'detachedCells'), None)
        detached = None if rows is None else (rows['keys'].tobytes(), rows['rows'].tobytes())
        report = {key: value for key, value in world.attach.report().items() if key not in {'ms', 'adoptMs'}}
        return world.snapshot(), world.digest(), _detached(world), report, detached

    def trace(reference):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', reference)
        world = plate(below=below)
        world.tick()
        if below == 'air':
            ring(world, bridge=True)
        else:
            # A closed kerf leaves the interior dura tied to the intact bone.
            for centre, half in (
                ([8., 12., 10.], [.5, 4.5, .6]), ([16., 12., 10.], [.5, 4.5, .6]),
                ([12., 8., 10.], [4.5, .5, .6]), ([12., 16., 10.], [4.5, .5, .6]),
            ):
                world.grid.clear_solid({'kind': 'box', 'centre': centre, 'axes': AXES, 'half': half}, ['membrane'])
        world.tick()
        assert world.grid.removed_sub_samples > 0
        assert not _detached(world)
        held = sample(world, 1)
        if below == 'dura':
            assert world.attach.report()['floods'] >= 2
            return [held]
        world.grid.clear_solid({'kind': 'box', 'centre': [16., 12., 12.], 'axes': AXES, 'half': [.5, 1.5, 2.]}, ['bone'])
        world.tick()
        assert world.attach.report()['floods'] >= 1
        (island,) = _detached(world)
        assert island['cells'] == 147
        torn = sample(world, 2)
        world.tick()
        return [held, torn, sample(world, 3)]

    expected = trace('attach-hash-window,attach-repeat-faces,attach-materialize-supported')
    assert trace('') == trace('attach-hash-window') == trace('attach-repeat-faces') == expected


def test_an_island_on_dura_rests_and_is_state():
    world = plate(below='dura')
    world.tick()
    ring(world)
    world.tick()
    (d,) = _detached(world)
    for _ in range(40):
        world.tick()
    s = world.rigid.state(d['body'])
    print(f'[P3a island on dura] after 1 s: z {s["position"][2]:.6f} (start 12), asleep {s["asleep"]}, deepest '
          f'{world.rigid.contacts()["deepestMm"]:.2e} mm')
    assert abs(s['position'][2] - 12.) <= .1 and world.rigid.contacts()['deepestMm'] <= .1
    snapshot = world.snapshot()
    fresh = plate(below='dura')
    fresh.restore(snapshot)
    assert fresh.snapshot() == snapshot
    for w in (world, fresh):
        w.tick()
    assert fresh.digest() == world.digest()


def test_a_small_island_on_dura_is_grasped_lifted_and_falls_back_when_released():
    import test_physics_grasp as tg
    import test_physics_contact as tc
    centre = np.array([12., 12., 12.])
    world = plate(below='dura', tools=[tg.jaws()], hands_spec=tc.hands(right=('pair', centre + [0., 0., 8.])))
    world.contact.set_parameters({'autoRegion': False})
    world.tick()
    # A 3 x 3 cell island (i, j = 11..13) in a 1 mm kerf (cells 10 and 14).
    for c, h in (((10., 12., 12.), (.5, 2.5, 2.)), ((14., 12., 12.), (.5, 2.5, 2.)),
                 ((12., 10., 12.), (2.5, .5, 2.)), ((12., 14., 12.), (2.5, .5, 2.))):
        world.grid.clear_solid({'kind': 'box', 'centre': list(c), 'axes': AXES, 'half': list(h)}, ['bone'])
    world.tick()
    (d,) = _detached(world)
    mass = 1920. * 27e-9
    assert d['massKg'] == pytest.approx(mass, rel=1e-12)
    tg.goal(world, 'activate', parameters={'jawOpeningMm': 4.})
    tc.place(world, 'right', centre + [0., 0., .5])
    for _ in range(4):
        world.tick()
    rest = world.rigid.state(d['body'])['position'][2]
    tg.goal(world, 'grasp')
    assert tg.grasp(world)['body'] == d['body'], tg.grasp(world)
    tc.move(world, 'right', centre + [0., 0., 5.5], speed=10.)
    for _ in range(40):
        world.tick()
    lifted = world.rigid.state(d['body'])['position'][2] - rest
    reaction = tg.grasp(world)['reactionN']
    print(f'[P3a island lift] lifted {lifted:.4f} mm; grip reaction {reaction} N (weight {mass * G:.3e} N)')
    assert lifted == pytest.approx(5., abs=.05)
    assert reaction[2] == pytest.approx(-mass * G, rel=.02)
    tg.goal(world, 'release')
    for _ in range(40):
        world.tick()
    back = world.rigid.state(d['body'])['position'][2]
    print(f'[P3a island release] back at z {back:.4f} (rest {rest:.4f}), deepest {world.rigid.contacts()["deepestMm"]:.2e}')
    assert back == pytest.approx(rest, abs=.1)


def test_detachment_is_state_mid_fall():
    def make():
        w = plate(below='air')
        w.tick()
        ring(w)
        w.tick()
        w.tick()
        return w

    world = make()
    snapshot = world.snapshot()
    for _ in range(3):
        world.tick()
    fresh = plate(below='air')
    fresh.restore(snapshot)
    for _ in range(3):
        fresh.tick()
    assert fresh.snapshot() == world.snapshot()
    world.restore(snapshot)
    for _ in range(3):
        world.tick()
    assert fresh.digest() == world.digest()


def test_a_soft_fragment_cut_free_falls_to_the_cavity_floor_and_rests():
    """A 6 mm brain cube cut free on all sides inside a block (grid solids: a 1 mm kerf all round) falls onto the
    kerf's floor as a rigid body carrying the soft region's velocity, and rests."""
    labels = np.zeros((24, 24, 24), np.uint16)
    labels[:, :, :20] = 1                   # the block continues beyond the scene (far field)
    regions = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO}]
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [2e3], 'poissonRatio': .45, 'cellsPerElement': 2}]}
    world = native.World(native.Scene(labels, np.eye(4), regions, [], MATERIAL, soft, [0., 0., -G]))
    world.soft.declare('brain', (12., 12., 12.), (9., 9., 8.))
    world.tick()
    # The cube i, j, k = 9..14 (cells), with a 1 mm kerf on all six sides (cells 8 and 15).
    outer = {'kind': 'box', 'centre': [11.5, 11.5, 11.5], 'axes': AXES, 'half': [4., 4., 4.]}
    world.grid.clear_solid(outer, None)
    world.tick()
    assert _detached(world) == []          # the kerf cleared the cube with it: nothing is left to fall
    # Again with the cube kept: clear only the shell.
    world = native.World(native.Scene(labels, np.eye(4), regions, [], MATERIAL, soft, [0., 0., -G]))
    world.soft.declare('brain', (12., 12., 12.), (9., 9., 8.))
    world.tick()
    for axis in range(3):
        for side in (8., 15.):
            centre = [11.5, 11.5, 11.5]
            half = [4., 4., 4.]
            centre[axis] = side
            half[axis] = .5
            world.grid.clear_solid({'kind': 'box', 'centre': centre, 'axes': AXES, 'half': half}, None)
    world.tick()
    (d,) = _detached(world)
    assert d['soft'] and d['cells'] == 216
    for _ in range(40):
        world.tick()
    s = world.rigid.state(d['body'])
    drop = 11.5 - s['position'][2]
    print(f'[P3a soft fragment] {d["massKg"] * 1e3:.4f} g, velocity at detachment {d["velocity"]} mm/s; dropped '
          f'{drop:.4f} mm onto the kerf floor (1 mm), asleep {s["asleep"]}, deepest {world.rigid.contacts()["deepestMm"]:.2e} mm')
    assert drop == pytest.approx(1., abs=.1) and world.rigid.contacts()['deepestMm'] <= .1


def _cube_world(island):
    """The 6 mm brain cube of the test above in its 1 mm kerf; ``island``: the kerf is already empty in the start's
    labels (an island the start left unsupported), else the cube is whole with the block. Region not yet declared."""
    labels = np.zeros((24, 24, 24), np.uint16)
    labels[:, :, :20] = 1
    if island:
        labels[8:16, 8:16, 8:16] = 0
        labels[9:15, 9:15, 9:15] = 1
    regions = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO}]
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [2e3], 'poissonRatio': .45, 'cellsPerElement': 2}]}
    return native.World(native.Scene(labels, np.eye(4), regions, [], MATERIAL, soft, [0., 0., -G]))


def _cut_shell(world):
    for axis in range(3):
        for side in (8., 15.):
            centre, half = [11.5, 11.5, 11.5], [4., 4., 4.]
            centre[axis], half[axis] = side, .5
            world.grid.clear_solid({'kind': 'box', 'centre': centre, 'axes': AXES, 'half': half}, None)


def _fall(world, d, ticks=40):
    zs, asleep = [], None
    for n in range(ticks):
        world.tick()
        s = world.rigid.state(d['body'])
        zs.append(s['position'][2])
        if asleep is None and s['asleep']:
            asleep = n
    return np.asarray(zs), asleep


def test_a_piece_the_start_left_free_becomes_a_fragment_when_its_region_activates_as_if_cut_free():
    """ENTRY (attach.hpp): the same cube, once an island of the start and once cut free by the kerf, becomes the same
    rigid body: on the region's activation tick for the island (it never enters the soft solve), after the cut for the
    other. Both fall the 1 mm to the kerf floor, rest and sleep."""
    island = _cube_world(True)
    island.soft.declare('brain', (12., 12., 12.), (9., 9., 8.))
    island.tick()
    (a,) = _detached(island)
    assert a['entered'] and a['soft'] and a['cells'] == 216 and a['samples'] == 216 * 64 and a['debris'] == 0
    assert island.attach.report()['adopted'] == 1
    # The island's elements are not among the region's pieces: it never entered the solve.
    gid = np.asarray(island.soft.pieces('brain')['gid'])
    a_, b_, c_ = gid // 144, gid // 12 % 12, gid % 12
    assert len(gid) and not np.any((a_ >= 4) & (a_ <= 7) & (b_ >= 4) & (b_ <= 7) & (c_ >= 4) & (c_ <= 7))
    assert island.grid.removed_sub_samples == 0
    cut = _cube_world(False)
    cut.soft.declare('brain', (12., 12., 12.), (9., 9., 8.))
    cut.tick()
    _cut_shell(cut)
    cut.tick()
    (b,) = _detached(cut)
    assert not b['entered'] and b['cells'] == 216 and b['massKg'] == pytest.approx(a['massKg'], rel=1e-12)
    za, sleep_a = _fall(island, a)
    zb, sleep_b = _fall(cut, b)
    print(f'[S4 entry] island: drop {11.5 - za[-1]:.6f} mm, asleep after {sleep_a} ticks; cut free: drop '
          f'{11.5 - zb[-1]:.6f} mm (from {b["velocity"]} mm/s), asleep after {sleep_b} ticks; deepest '
          f'{island.rigid.contacts()["deepestMm"]:.2e} / {cut.rigid.contacts()["deepestMm"]:.2e} mm')
    assert 11.5 - za[-1] == pytest.approx(1., abs=.01) and za[-1] == pytest.approx(zb[-1], abs=1e-3)
    assert sleep_a is not None and sleep_b is not None
    # Rest is state: a restored copy of the island world continues identically.
    snapshot = island.snapshot()
    fresh = _cube_world(True)
    fresh.restore(snapshot)
    for w in (island, fresh):
        w.tick()
    assert fresh.digest() == island.digest()


def test_a_one_cell_fleck_the_start_left_free_is_a_one_cell_body_never_debris():
    """No size threshold deletes material on entry: an unsupported one-cell fleck becomes a one-cell body that falls
    under the one gravity vector onto the floor, rests and sleeps; the soft region never solves it."""
    labels = np.zeros((16, 16, 16), np.uint16)
    labels[:, :, :6] = 1
    labels[7, 7, 9] = 1                     # one cell, 3 mm above the floor
    regions = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO}]
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [2e3], 'poissonRatio': .45, 'cellsPerElement': 1}]}
    world = native.World(native.Scene(labels, np.eye(4), regions, [], MATERIAL, soft, [0., 0., -G]))
    world.soft.declare('brain', (7., 7., 7.), (4., 4., 4.))
    world.tick()
    (d,) = _detached(world)
    assert d['entered'] and d['cells'] == 1 and d['samples'] == 64 and d['debris'] == 0
    assert d['massKg'] == pytest.approx(RHO * 1e-9, rel=1e-12) and world.grid.removed_sub_samples == 0
    assert world.soft.report('brain')['maxDisplacementMm'] < 1.
    z, asleep = _fall(world, d)
    print(f'[S4 fleck] one-cell body fell {9. - z[-1]:.6f} mm, asleep after {asleep} ticks, deepest '
          f'{world.rigid.contacts()["deepestMm"]:.2e} mm')
    assert 9. - z[-1] == pytest.approx(3., abs=.01) and asleep is not None


# --- stage 4: a flap hangs by its attachment ----------------------------------------------------------------------------

def _clamped_flap(gravity, young=22.5e6, size=(20, 10, 2), layer='brain'):
    """A thin plate spanning [0, 20] x [0, 10] x [0, 2] mm clamped node by node on its x = 0 face (one Dirichlet row
    per node, ids 100 + n)."""
    world, soft = block(size, gravity=gravity, young=young, nu=.45, region_name=layer)
    if layer == 'scalp':
        soft.set_parameters({'sheetRevision': 2})
    soft.declare(layer, np.asarray(size) / 2., np.asarray(size) / 2. + 1.)
    face_nodes = [(0., float(y), float(z)) for y in range(size[1] + 1) for z in range(size[2] + 1)]
    for n, x in enumerate(face_nodes):
        soft.set_dirichlet(layer, 100 + n, x, (1e-6, 1e-6, 1e-6), (0., 0., 0.))
    world.tick()
    return world, soft, face_nodes


@pytest.mark.parametrize('layer', ['brain', 'scalp'])
def test_hinge_torque_of_a_flap_held_horizontal_matches_r_x_m_g_through_the_soft_solve(layer):
    world, soft, nodes = _clamped_flap((0., 0., -G), layer=layer)
    reactions = soft.report(layer)['dirichlet']
    pivot = np.array([0., 5., 1.])
    torque = np.zeros(3)
    force = np.zeros(3)
    for n, x in enumerate(nodes):
        f = np.asarray(reactions[100 + n])
        force += f
        torque += np.cross(np.asarray(x) - pivot, f)
    m = RHO * 20 * 10 * 2 * 1e-9
    analytic = m * G * 10.   # N mm: r x m g with the centre of mass 10 mm from the hinge
    err = abs(-torque[1] - analytic) / analytic
    print(f'[P3a hinge] holding torque {-torque[1]:.6e} N mm vs r x m g {analytic:.6e} ({100 * err:.4f} %); vertical '
          f'reaction {force[2]:.6e} N vs m g {m * G:.6e}; tip sag {soft.report(layer)["maxDisplacementMm"]:.2e} mm')
    assert err < .05 and force[2] == pytest.approx(m * G, rel=1e-6)


@pytest.mark.parametrize('layer', ['brain', 'scalp'])
def test_the_flap_hangs_straight_when_gravity_lies_along_it(layer):
    world, soft, _ = _clamped_flap((G, 0., 0.), layer=layer)
    u = soft.nodes(layer)['u']
    assert np.abs(u[:, 0]).max() > 0.
    lateral = np.abs(u[:, 1:].mean(axis=0)).max()
    print(f'[P3a hang] along-flap stretch {np.abs(u[:, 0]).max():.3e} mm, mean lateral {lateral:.3e} mm')
    assert lateral <= 1e-6 * np.abs(u[:, 0]).max()   # roundoff of the solve (tolerance 1e-8)


def _floor_flap(gravity, young=2e5):
    """A 2 mm flap (label 1, x = 2..21, y = 2..11, z = 4..5) clamped on its x = 1.5 face, 1 mm above a bone floor
    (label 2, z = 2). RAS = voxel."""
    labels = np.zeros((24, 14, 8), np.uint16)
    labels[2:22, 2:12, 4:6] = 1
    labels[2:24, 2:12, 2] = 2                # the floor reaches past the flap's free end
    regions = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO},
               {'id': 2, 'material': 'bone', 'densityKgPerM3': 1920.}]
    soft = {'regions': [{'name': 'flap', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': .45,
                         'cellsPerElement': 1}]}
    world = native.World(native.Scene(labels, np.eye(4), regions, [], MATERIAL, soft, list(gravity)))
    world.soft.declare('flap', (11.5, 6.5, 4.5), (11., 6., 2.))
    world.soft.set_dirichlet('flap', 1, (1.5, 6.5, 4.5), (1e-6, 6., 2.), (0., 0., 0.))
    return world, world.soft


def test_rotating_the_posture_changes_where_the_flap_rests():
    tips = {}
    for name, g in (('down', (0., 0., -G)), ('up', (0., 0., G))):
        world, soft = _floor_flap(g)
        for _ in range(120):
            world.tick()
        r = soft.report('flap')
        tip = soft.deformed('flap', np.array([[21.5, 6.5, 4.5]]))[0]
        tips[name] = (tip, r)
        print(f'[P3a floor flap {name}] tip z {tip[2]:.4f} (rest 4.5, floor top 2.5), anatomy rows {r["anatomyRows"]} '
              f'active {r["anatomyActive"]}, force {r["anatomyForceN"]:.3e} N, penetration {r["anatomyPenetrationMm"]:.3e} mm, '
              f'converged {r["converged"]}')
    down, rd = tips['down']
    up, ru = tips['up']
    assert rd['anatomyActive'] > 0 and rd['anatomyPenetrationMm'] <= .1 and 2.5 < down[2] < 3.6
    assert ru['anatomyActive'] == 0 and up[2] > 5.5


_SCENES = {}


def scalp_plate(gravity, young=5e4, workers=4):
    """A scalp layer (label 1, 4 cells thick, k = 5..8) tied to a bone plate (label 2, k = 2..4); both continue beyond
    the scene. The flap: x = 6..17, y = 8..15 (cells), hinged on its x = 6 side, with a 2-cell tongue (y = 11, 12) out
    to x = 20; everything else of the scalp in x = 6..21, y = 7..16 is cleared (the kerf, full thickness)."""
    labels = np.zeros((26, 24, 12), np.uint16)
    labels[:, :, 2:5] = 2
    labels[:, :, 5:9] = 1
    regions = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO, 'gripFriction': .5},
               {'id': 2, 'material': 'bone', 'densityKgPerM3': 1920.}]
    soft = {'regions': [{'name': 'scalp', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': .45,
                         'cellsPerElement': 1, 'tiedLabels': [2], 'tensileTearStrain': 0.}]}
    import test_physics_grasp as tg
    import test_physics_contact as tc
    scene = native.Scene(labels, np.eye(4), regions, [tg.jaws()], MATERIAL, soft, list(gravity))
    _SCENES['scalp_plate'] = scene
    world = native.World(scene, tc.hands(right=('pair', (19.5, 11.5, 300.))))   # parked out of the way
    world.contact.set_parameters({'autoRegion': False})
    world.soft.set_parameters({'workers': workers, 'permuteTasks': workers == 4})
    world.soft.declare('scalp', (13., 12., 6.5), (11., 10., 2.5))
    world.tick()
    flap = np.zeros(labels.shape, bool)
    flap[6:18, 8:16, 5:9] = True
    flap[18:21, 11:13, 5:9] = True
    kerf = np.zeros(labels.shape, bool)
    kerf[6:22, 7:17, 5:9] = True
    kerf &= ~flap
    cells = np.flatnonzero(kerf.ravel())
    world.grid.clear_cells(cells, np.full(len(cells), np.iinfo(np.uint64).max, np.uint64))
    world.soft.release_ties('scalp', (12., 12., 6.5), (6.5, 4.5, 2.5))    # elevated off the bone under the flap
    world.soft.release_ties('scalp', (19.5, 11.5, 6.5), (1.5, 1., 2.5))
    return world, world.soft, flap


def test_a_three_sided_scalp_flap_lifted_by_forceps_folds_swings_back_and_rests_and_falls_when_cut_free():
    import test_physics_grasp as tg
    import test_physics_contact as tc
    world, soft, flap = scalp_plate((0., 0., -G))
    for _ in range(40):
        world.tick()
    r = soft.report('scalp')
    print(f'[P3a scalp flap] resting on the bone: anatomy active {r["anatomyActive"]}, force {r["anatomyForceN"]:.3e} N, '
          f'penetration {r["anatomyPenetrationMm"]:.3e} mm; pieces {r["pieces"]}; detached {_detached(world)}')
    assert r['anatomyPenetrationMm'] <= .1 and _detached(world) == []
    tip = np.array([[19.5, 11.5, 6.5]])
    rest_tip = soft.deformed('scalp', tip)[0]
    # Forceps (jaws closing across the tongue) at the tongue, closed, then lifted 6 mm.
    q = [2 ** -.5, 2 ** -.5, 0., 0.]
    tg.goal(world, 'activate', parameters={'jawOpeningMm': 4.})
    tc.place(world, 'right', (19.5, 11.5, 6.), q)
    world.tick()
    tg.goal(world, 'grasp')
    grip = tg.grasp(world)
    print(f'[P3a scalp flap] grasp {grip["holding"]} ({grip.get("reason")}), points {len(grip.get("points", []))}')
    assert grip['holding']
    tc.move(world, 'right', (19.5, 11.5, 12.), speed=10., q=q)
    for _ in range(40):
        world.tick()
    lifted = soft.deformed('scalp', tip)[0]
    hinge = soft.deformed('scalp', np.array([[7., 11.5, 8.]]))[0]
    print(f'[P3a scalp flap] lifted tip {lifted - rest_tip} mm; near the hinge {hinge - [7., 11.5, 8.]} mm; grip reaction '
          f'{tg.grasp(world)["reactionN"]} N')
    assert lifted[2] - rest_tip[2] > 3.
    snapshot = world.snapshot()
    tg.goal(world, 'release')
    peak, ticks = lifted[2], 0
    for ticks in range(1, 161):
        world.tick()
    back = soft.deformed('scalp', tip)[0]
    r = soft.report('scalp')
    print(f'[P3a scalp flap] released: tip back to z {back[2]:.4f} (rest {rest_tip[2]:.4f}) after {ticks} ticks; anatomy '
          f'active {r["anatomyActive"]}, penetration {r["anatomyPenetrationMm"]:.3e} mm; converged {r["converged"]}')
    assert abs(back[2] - rest_tip[2]) < .2 and r['anatomyPenetrationMm'] <= .1
    # Persistence mid-swing: restore the lifted state and swing again identically.
    fresh = scalp_plate((0., 0., -G))[0]
    fresh.restore(snapshot)
    world.restore(snapshot)
    for w in (world, fresh):
        tg.goal(w, 'release')
        for _ in range(10):
            w.tick()
    assert fresh.digest() == world.digest()
    # Cutting the fourth side: the flap is free and becomes a fragment resting on the bone.
    cells = np.flatnonzero(flap.ravel() & (np.indices(flap.shape).reshape(3, -1)[0] == 6))
    world.grid.clear_cells(cells, np.full(len(cells), np.iinfo(np.uint64).max, np.uint64))
    world.tick()
    (d,) = _detached(world)
    assert d['soft']
    for _ in range(40):
        world.tick()
    s = world.rigid.state(d['body'])
    print(f'[P3a scalp flap] cut free: fragment {d["cells"]} cells, {d["massKg"] * 1e3:.4f} g, at z {s["position"][2]:.4f}, '
          f'asleep {s["asleep"]}, deepest {world.rigid.contacts()["deepestMm"]:.2e} mm')
    assert world.rigid.contacts()['deepestMm'] <= .1


def test_in_a_prone_posture_the_released_flap_hangs_and_falls_when_cut_free():
    world, soft, flap = scalp_plate((0., 0., G))
    for _ in range(40):
        world.tick()
    tip = soft.deformed('scalp', np.array([[19.5, 11.5, 6.5]]))[0]
    print(f'[P3a prone flap] tip hangs {tip[2] - 6.5:+.4e} mm (gravity +z)')
    assert tip[2] > 6.5
    cells = np.flatnonzero(flap.ravel() & (np.indices(flap.shape).reshape(3, -1)[0] == 6))
    world.grid.clear_cells(cells, np.full(len(cells), np.iinfo(np.uint64).max, np.uint64))
    world.tick()
    (d,) = _detached(world)
    z0 = world.rigid.state(d['body'])['position'][2]
    v0 = d['velocity'][2]
    for _ in range(4):
        world.tick()
    fall = world.rigid.state(d['body'])['position'][2] - z0
    t = .1
    analytic = v0 * t + .5 * G * 1e3 * t * t
    print(f'[P3a prone flap] cut free: fell {fall:.4f} mm in 0.1 s (from v0 {v0:.3f} mm/s: {analytic:.4f})')
    assert fall == pytest.approx(analytic, rel=1e-2)


def _frame_quaternion(x_axis, z_axis):
    """The (x, y, z, w) quaternion of the frame whose local x and z are the given RAS directions."""
    from scipy.spatial.transform import Rotation
    x = np.asarray(x_axis, float) / np.linalg.norm(x_axis)
    z = np.asarray(z_axis, float) / np.linalg.norm(z_axis)
    y = np.cross(z, x)
    return Rotation.from_matrix(np.column_stack([x, y, z])).as_quat()


@pytest.mark.parametrize('projection', ['1', pytest.param(None, marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason='GRIP_TEAR on closing the forceps across a 9 mm flap of 22.5 MPa scalp under projection 3'))])
def test_real_intact_start_three_sided_scalp_flap_lifted_and_released_rests_on_the_skull(monkeypatch, projection):
    """On the intact start, 25 mm beside the registered site: a three-sided full-thickness scalp flap (8 x 12 mm, a
    2 mm tongue at its free end; kerf cleared with grid solids, ties under it released as an elevator would), lifted
    6 mm by the scene's forceps closing across the tongue and released: it swings back and rests on the skull. Reports
    the resting penetration (gate 0.1 mm on represented surfaces) and the whole tick cost. The forceps' grip (1 N cap,
    friction 0.5) slips on this 22.5 MPa, 9 mm layer: the lift is then made by a hold spring on the tongue. Under
    projection 1 the grip was no grip either: the forceps were thrown 4.99 mm out in the tick they closed."""
    import sys
    if projection:
        monkeypatch.setenv('RESECTIONLAB_NATIVE_PROJECTION', projection)
    sys.path.insert(0, str(ROOT / 'tests'))
    from test_physics_grid import INTACT
    import test_physics_contact as tc
    import test_physics_grasp as tg
    engine, scene, _ = _real(INTACT)
    world = native.World(scene, physics_world.hands_from_engine(engine))
    world.contact.set_parameters({'autoRegion': False})
    site = json.loads((Path(_starts()[0].values[0]).parent / 'registered-site.json').read_text())
    point = np.asarray(site['posedPiaRasMm'], float)
    outward = np.asarray(site['cusaStandoffRasMm'], float) - point
    outward /= np.linalg.norm(outward)
    side = np.cross(outward, [0., 0., 1.])
    side /= np.linalg.norm(side)
    along = np.cross(outward, side)
    centre = point + 25. * side
    top, bone = _profile(scene, engine, centre, outward)
    base = centre + bone * outward
    # Cells of the scalp labels around the flap, in the local frame (side s, along a, height h above the bone top).
    labels = np.asarray(scene.labels)
    affine = np.asarray(scene.affine)
    scalp_labels = soft_labels = world.soft.region_input('scalp')['labels']
    ijk0 = np.round(np.linalg.inv(affine) @ np.append(base, 1.))[:3].astype(int)
    lo, hi = np.maximum(ijk0 - 24, 0), np.minimum(ijk0 + 24, np.array(labels.shape) - 1)
    ii, jj, kk = np.meshgrid(*[np.arange(a, b + 1) for a, b in zip(lo, hi)], indexing='ij')
    ijk = np.stack([ii.ravel(), jj.ravel(), kk.ravel()], 1)
    ras = ijk @ affine[:3, :3].T + affine[:3, 3]
    rel = ras - base
    s, a, h = rel @ side, rel @ along, rel @ outward
    is_scalp = np.isin(labels[ijk[:, 0], ijk[:, 1], ijk[:, 2]], scalp_labels) & (h > -4.) & (h < 20.)
    flap = is_scalp & (np.abs(s) <= 4.) & (a >= 0.) & (a <= 12.)
    tongue = is_scalp & (np.abs(s) <= 1.) & (a > 12.) & (a <= 15.)
    kerf = is_scalp & (np.abs(s) <= 6.) & (a >= 0.) & (a <= 17.) & ~flap & ~tongue
    cells = np.ravel_multi_index(ijk[kerf].T, labels.shape)
    world.soft.declare('scalp', base + 7.5 * along + .5 * (top - bone) * outward, (14., 14., 10.))
    world.tick()
    world.grid.clear_cells(cells, np.full(len(cells), np.iinfo(np.uint64).max, np.uint64))
    axes = [list(side), list(along), list(outward)]
    world.soft.release_ties('scalp', base + 7.5 * along + .5 * (top - bone) * outward,
                            (4.6, 7.6, .5 * (top - bone) + 2.), axes)
    load0 = os.getloadavg()[0]
    times = []

    def run(n):
        for _ in range(n):
            t = time.perf_counter()
            world.tick()
            times.append((time.perf_counter() - t) * 1e3)

    run(40)
    tip = (base + 13.5 * along + .5 * (top - bone) * outward)[None]
    rest_tip = world.soft.deformed('scalp', tip)[0]
    r0 = world.soft.report('scalp')
    # The forceps: jaws closing across the tongue (local x along the side), pointing into the scalp.
    q = _frame_quaternion(side, -outward)
    tg.goal(world, 'exchange', instrument='tumor_forceps')
    tg.goal(world, 'activate', parameters={'jawOpeningMm': 4.})
    grip_at = base + 13.5 * along + .5 * (top - bone) * outward
    tc.place(world, 'right', grip_at, q)
    run(1)
    tg.goal(world, 'grasp')
    g = tg.grasp(world)
    print(f'[P3a real flap] flap {int(flap.sum())} + tongue {int(tongue.sum())} cells, kerf {len(cells)} cells; scalp '
          f'{top - bone:.1f} mm; elements {r0["elements"]}; resting before lift: penetration '
          f'{r0["anatomyPenetrationMm"]:.3e} mm, active {r0["anatomyActive"]}; grasp {g["holding"]} {g.get("reason")}')
    assert g['holding']
    tc.move(world, 'right', grip_at + 6. * outward, speed=10., q=q)
    run(40)
    g = tg.grasp(world)
    slip = g.get('reason')
    print(f'[P3a real flap] forceps after the 6 mm lift: holding {g["holding"]}, reason {slip}; the flap tip moved '
          f'{np.dot(world.soft.deformed("scalp", tip)[0] - rest_tip, outward):.4f} mm')
    if g['holding']:
        tg.goal(world, 'release')
    tc.move(world, 'right', grip_at + 30. * outward, speed=15., q=q)
    run(60)
    # The lift the forceps could not hold, by a hold spring on the tongue (200 N/mm) raised 6 mm over 1 s.
    rest_point = tip[0]
    n0 = len(times)
    for i in range(40):
        world.soft.set_hold('scalp', 9001, rest_point, rest_point + 6. * (i + 1) / 40. * outward, 200.)
        run(1)
    lift = times[n0:]
    lifted = world.soft.deformed('scalp', tip)[0]
    pull = np.asarray(world.soft.report('scalp')['holds'][9001])
    world.soft.remove('scalp', 9001)
    n1 = len(times)
    run(160)
    swing = times[n1:]
    back = world.soft.deformed('scalp', tip)[0]
    r = world.soft.report('scalp')
    print(f'[P3a real flap] lifted {np.dot(lifted - rest_tip, outward):.3f} mm by the hold ({np.linalg.norm(pull):.2f} N); '
          f'released: tip {np.dot(back - rest_tip, outward):+.4f} mm from its rest after 4 s; resting penetration '
          f'{r["anatomyPenetrationMm"]:.3e} mm (active {r["anatomyActive"]}, force {r["anatomyForceN"]:.3e} N); converged '
          f'{r["converged"]}; tick p50/p95 lift {np.median(lift):.2f}/{np.percentile(lift, 95):.2f} ms, swing '
          f'{np.median(swing):.2f}/{np.percentile(swing, 95):.2f} ms, idle-before {np.median(times[:40]):.2f} ms; load '
          f'{load0:.2f} -> {os.getloadavg()[0]:.2f}')
    assert np.dot(lifted - rest_tip, outward) > 2.
    assert abs(np.dot(back - rest_tip, outward)) < .2 and r['anatomyPenetrationMm'] <= .1


def test_mid_swing_and_mid_fall_states_are_identical_across_workers_and_replay_from_the_command_log():
    import test_physics_contact as tc

    def swing(workers):
        world, soft, flap = scalp_plate((0., 0., -G), workers=workers)
        for _ in range(20):
            world.tick()
        tip = np.array([19.5, 11.5, 6.5])
        for i in range(10):
            soft.set_hold('scalp', 9001, tip, tip + [0., 0., 3. * (i + 1) / 10.], 5.)
            world.tick()
        soft.remove('scalp', 9001)
        for _ in range(3):
            world.tick()                                     # mid-swing
        cells = np.flatnonzero(flap.ravel() & (np.indices(flap.shape).reshape(3, -1)[0] == 6))
        world.grid.clear_cells(cells, np.full(len(cells), np.iinfo(np.uint64).max, np.uint64))
        world.tick()
        world.tick()                                         # mid-fall of the freed flap
        return world

    worlds = [swing(w) for w in (1, 2, 4)]
    snapshot = worlds[0].snapshot()
    assert all(w.snapshot() == snapshot for w in worlds[1:])
    assert len(worlds[0].attach.detachments()) == 1
    scene = _SCENES['scalp_plate']
    hands = tc.hands(right=('pair', (19.5, 11.5, 300.)))
    runner = native.Runner(scene, hands, 40., real_time=False, snapshot=snapshot)
    runner.step(2)
    runner.post({'command': 'setGoal', 'goal': {'kind': 'move', 'slot': 'right',
                                                'pose': tc.pose((19.5, 11.5, 200.)), 'speedMmPerSecond': 10.}})
    runner.step(8)
    log, revision = runner.command_log(), runner.revision
    replay = native.Runner(scene, hands, 40., real_time=False, snapshot=snapshot)
    for rev, seq, command in log:
        if command['command'] == 'stop':
            continue
        replay.step(rev - replay.revision)
        replay.post(command)
    replay.step(revision - replay.revision)
    assert replay.digest() == runner.digest()


def test_a_runner_activates_and_settles_before_its_first_tick():
    """START-UP (S4): ``World.prime`` (run by a Runner before it takes its baseline) declares the soft region around an
    inserted tool and settles it without advancing the clock, so the first tick is an ordinary one; the state after
    that tick is the one the first tick reaches unprimed (the work moved, not the result)."""
    import test_physics_contact as tc
    labels = np.zeros((24, 24, 16), np.uint16)
    labels[:, :, :10] = 1
    regions = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO}]
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [2e3], 'poissonRatio': .45, 'cellsPerElement': 2,
                         'prony': [[.5, 20.]]}]}
    scene = native.Scene(labels, np.eye(4), regions, [dict(id='tool', toolShape=tc.sphere(2.))], MATERIAL, soft,
                         [0., 0., -G])
    h = tc.hands(right=('tool', (12., 12., 13.)))
    plain = native.World(scene, h)
    plain.tick()
    assert plain.soft.report('brain')['settlePasses'] > 0 and plain.soft.report('brain')['elements'] > 0
    primed = native.World(scene, h)
    primed.prime()
    assert primed.clock()['ticks'] == 0 if callable(getattr(primed, 'clock', None)) else True
    r = primed.soft.report('brain')
    assert r['settlePasses'] > 0 and r['elements'] == plain.soft.report('brain')['elements']
    pub = native.Publication()
    _, ms = primed.tick_timed(pub, 1, True)
    r = primed.soft.report('brain')
    assert r['rounds'] == 0 and not r['topologyChanged']
    assert primed.digest() == plain.digest()
    runner = native.Runner(scene, h, 40., real_time=False)
    unprimed = native.Runner(scene, h, 40., real_time=False, prime=False)
    print(f'[S4 start-up] prime {runner.prime_ms:.2f} ms; primed first tick soft {ms.get("soft", 0.):.3f} ms')
    assert runner.prime_ms > 0. and unprimed.prime_ms == 0. and runner.baseline() != unprimed.baseline()
    runner.step(1)
    unprimed.step(1)
    assert runner.digest() == unprimed.digest()


def _p3b_block(h, rate, *, gravity=0., slope=0., friction=0., revision=2):
    from test_physics_rigid import sphere
    labels = np.zeros((36, 36, 20), np.uint16)
    labels[2:-2, 2:-2, 2:18] = 1
    affine = np.eye(4)
    affine[:3, 3] = -1.5
    soft = dict(regions=[dict(name='brain', labels=[1], youngPa=[100000.], poissonRatio=.3,
                              prony=[], cellsPerElement=h, slidingLabels=[], tensileTearStrain=0.)])
    scene = native.Scene(labels, affine, [dict(id=1, material='soft_tissue')], [], MATERIAL, soft, [slope, 0., -gravity])
    w = native.World(scene, rate_hz=rate)
    w.rigid.set_body_soft_revision(revision)  # the coupled law under qualification
    w.contact.set_parameters(dict(autoRegion=False))
    w.soft.set_parameters(dict(maxElements=20000))
    w.soft.declare('brain', [16, 16, 15.875], [8]*3)
    sphere(w, mass=.002, radius=5., friction=friction, position=[16, 16, 20.875], velocity=[0., 0., 0. if gravity else -100.])
    return w


@pytest.mark.parametrize('revision', [2, 3])
def test_p3b_hertz(revision):
    """Inertia-free elastic half-space E*=E/(1−ν²). d=(15mv²/(16E*√R))^.4 m, T=2.94d/v s, both ±20%.
    Peak and duration change <=5% at dt/2 and h/2. Δp=−ΣF_tissue dt (N s), error <=1% of impulse.
    """
    d = (15*.002*.1**2/(16*(1e5/(1-.3**2))*np.sqrt(.005)))**.4
    reference = np.array([d, 2.94*d/.1])
    results = []
    for h, rate in ((2, 5000), (2, 10000), (1, 5000)):
        w = _p3b_block(h, rate, revision=revision)
        peak = impulse = 0.
        for tick in range(1, int(2*rate*reference[1])+1):
            w.tick()
            s = w.rigid.state(1)
            depth = .001*(20.875-s['position'][2])
            peak = max(peak, depth)
            impulse -= w.rigid.contacts()['softLoadN'][2]/rate
            if depth <= 0 and s['velocity'][2] > 0:
                break
        results.append([peak, tick/rate])
        print('P3b Hertz', h, rate, results[-1], reference, impulse, s['momentumKgMS'][2]+.0002)
        assert impulse > 0 and abs((s['momentumKgMS'][2]+.0002)/impulse-1) <= .01
    assert np.max(np.abs(np.array(results)/reference-1)) <= .20
    assert np.max(np.abs(np.array(results[1:])/results[0]-1)) <= .05


@pytest.mark.parametrize('revision', [2, 3])
def test_p3b_rest(revision):
    """Settled contact load = mg (N) within 1%, maximum represented soft overlap <=0.1 mm and velocity <1 mm/s."""
    w = _p3b_block(2, 200, gravity=G, revision=revision)
    for _ in range(200):
        w.tick()
    r = w.rigid.contacts()
    print('P3b rest', r['softLoadN'], r['softOverlapMm'], w.rigid.state(1)['velocity'])
    assert abs(r['softLoadN'][2]/(.002*G)+1) <= .01
    assert r['softOverlapMm'] <= .1 and np.linalg.norm(w.rigid.state(1)['velocity']) < 1


@pytest.mark.parametrize('revision', [2, 3])
def test_p3b_auto_region_and_impact_restore(revision):
    """A weight unsupported by any hand activates its own region. Restore during contact must reproduce every byte."""
    w = _p3b_block(2, 200, gravity=G, revision=revision)
    w.soft.clear_active('brain')
    w.contact.set_parameters(dict(autoRegion=True, regionHalfMm=[8., 8., 8.]))
    w.tick()
    assert w.soft.report('brain')['elements'] and w.rigid.contacts()['softLoadN'][2] < 0
    snapshot = w.snapshot()
    for _ in range(6):
        w.tick()
    digest = w.digest()
    w.restore(snapshot)
    for _ in range(6):
        w.tick()
    assert w.digest() == digest
    before = w.soft.displacement_at('brain', np.array([[16., 16., 15.875]]))[0, 2]
    assert before < 0
    w.rigid.load(1, forceN=[0., 0., .2])
    for _ in range(6):
        w.tick()
    assert w.rigid.state(1)['position'][2] > 21.
    assert w.soft.displacement_at('brain', np.array([[16., 16., 15.875]]))[0, 2] > before


@pytest.mark.parametrize('revision', [2, 3])
def test_p3b_downhill_motion_loads_tissue_tangentially(revision):
    """At 45 degrees gravity exceeds mu=0.4. Friction transfers downhill momentum while the sphere moves."""
    g = G/np.sqrt(2)
    w = _p3b_block(2, 500, gravity=g, slope=g, friction=.4, revision=revision)
    impulse = np.zeros(3)
    for _ in range(15):
        w.tick()
        impulse += np.array(w.rigid.contacts()['softLoadN'])/500
    b = w.rigid.state(1)
    assert b['position'][0] > 16. and impulse[0] > 0.
    np.testing.assert_allclose(b['momentumKgMS']+impulse, .002*.03*np.array([g, 0., -g]), atol=1e-9)


def test_guarded_impact_rejects_a_stale_pressure_set_before_commit():
    """Deliberately fail the contact iteration. Retain backing, apply no unmatched pressure or impulse."""
    w = _p3b_block(2, 200, gravity=G, revision=3)
    w.soft.set_parameters(dict(contactRounds=1))
    w.tick()
    r = w.rigid.contacts()
    assert r['rejectedImpacts'] == 1
    assert w.soft.report('brain')['converged']
    np.testing.assert_array_equal(r['softLoadN'], [0., 0., 0.])
    assert w.rigid.state(1)['position'][2] >= 21.-1e-7


def test_contact_history_is_per_tick_and_does_not_change_the_solve():
    """Read CG, pressure and active-set changes after each tick against an untraced world."""
    reference = _p3b_block(2, 200, gravity=G)
    w = _p3b_block(2, 200, gravity=G)
    w.soft.trace_contacts(True)
    for _ in range(3):
        w.tick()
        reference.tick()
        assert w.snapshot() == reference.snapshot()
        detail = w.soft.contact_trace('brain')
        report = w.soft.report('brain')
        rounds = detail['rounds']
        assert rounds and len(rounds) == report['rounds']
        assert [r['cg'] for r in rounds] == report['roundIterations']
        assert rounds[-1]['residual'] == report['residual']
        for r in rounds:
            assert len(set(r['activeRows'])) == r['active']
            assert len(r['cgSteps']) == r['cg']  # one component with body projection
            assert all(a > 0 and b >= 0 for _, a, b in r['cgSteps'])
            if r['cgSteps']:
                assert r['cgSteps'][0][2] == 0
        assert all(r['added']+r['removed'] == len(r['changedRows']) for r in rounds)
        impact = detail['bodies'][1]
        assert impact['rows'] >= impact['loaded'] > 0 and impact['projected']
        np.testing.assert_allclose(impact['tissueN'], w.rigid.contacts()['softLoadN'], atol=1e-12)
        np.testing.assert_allclose(impact['bodyN'], -np.array(impact['tissueN']), atol=1e-8)
    w.soft.trace_contacts(False)
    w.tick()
    assert not w.soft.contact_trace('brain')['rounds']
    w.soft.trace_contacts(True)
    w.tick()
    assert w.soft.contact_trace('brain')['rounds']
    w.restore(w.snapshot())
    assert not w.soft.contact_trace('brain')['rounds']


# Free deformable pieces (P3c). Tests deliberately opt in before constructing the world.
def p3c_world(monkeypatch, size=(4, 4, 4), *, floor=None, gap=0, gravity=(0., 0., -G), h=1, rate=40.,
              bridge=False, jaws=None, tear=0., workers=1, permute=False, spacing=1., attached=False, marker=False):
    """Block [0,size] mm. Bone floor, same-material pedestal or air. Optional neck to the scene boundary."""
    monkeypatch.setenv('RESECTIONLAB_NATIVE_FREE_SOFT', '2')
    x, y, z = size
    k = 8 + gap
    labels = np.zeros((x + 8, y + 8, k + z + 2), np.uint16)
    labels[4:x+4, 4:y+4, k:k+z] = 1
    if bridge:
        labels[4:x+4, 4:y+4, k+z:] = 1
    if marker:
        labels[0, 0, k+z-1] = 2  # exterior extends to the original top
    if floor == 'bone':
        labels[:, :, 7] = 2
    elif floor == 'soft':
        labels[4:x+4, 4:y+4, 4:8] = 1
    affine = np.eye(4)
    affine[:3, :3] *= spacing
    affine[:3, 3] = np.array([-3.5, -3.5, .5 - k]) * spacing
    regions = [dict(id=1, material='soft_tissue', densityKgPerM3=RHO, gripFriction=.5),
               dict(id=2, material='bone', densityKgPerM3=1920.)]
    soft = dict(regions=[dict(name='brain', labels=[1], youngPa=[1.e5], poissonRatio=.3,
                              cellsPerElement=h, tensileTearStrain=tear)])
    scene = native.Scene(labels, affine, regions, [jaws] if jaws else [], MATERIAL, soft, list(gravity))
    hands = {}
    if jaws:
        from test_physics_contact import hands as make_hands
        hands = make_hands(right=('pair', (x/2, y/2, z+10.)))
    w = native.World(scene, hands, rate)
    w.contact.set_parameters(dict(autoRegion=False))
    w.soft.set_parameters(dict(workers=workers, permuteTasks=permute))
    w.soft.declare('brain', (0., 0., 0.), (30., 30., 30.))
    if attached or floor == 'soft':
        w.soft.set_dirichlet('brain', 1, (x/2, y/2, -gap-4 if floor == 'soft' else 0.),
                             (x, y, 1e-6), (0., 0., 0.), 4)
    return w, scene


def _p3c_cut(w, z):
    w.grid.clear_solid(dict(kind='box', centre=[2., 2., z+1.], half=[5., 5., 1.], axes=AXES), None)


def _p3c_nodes(w):
    nodes = w.soft.nodes('brain')
    indices = w.soft.pieces('brain')['nodes'].ravel()
    assert indices.size and not any(d['body'] for d in w.attach.detachments())
    return tuple(nodes[key][indices] for key in ('rest', 'u', 'v'))  # equal lumped corner masses


@pytest.mark.parametrize('gravity', [(0., 0., -G), (G, 0., 0.)])
def test_p3c_ballistic(monkeypatch, gravity):
    """x=gt²/2 (49.03325 mm), p=mgt (0.980665 m/s), L=0 within 1% m|gt|Ledge. Strain <1e-6 at 100 ms."""
    w, _ = p3c_world(monkeypatch, bridge=True, gravity=gravity)
    _p3c_cut(w, 4.)
    for _ in range(4):
        w.tick()
    x, u, v = _p3c_nodes(w)
    assert len(x) == 64*8 and w.soft.report('brain')['unconvergedTicks'] == 0
    p = np.mean(v, axis=0)
    angular = np.cross(x + u - (x + u).mean(axis=0), v).mean(axis=0)
    strain = np.max(np.abs(w.soft.strains('brain')['strain']))
    print('P3c flight mm, mm/s, specific L, strain', u.mean(axis=0), p, angular, strain)
    assert np.linalg.norm(u.mean(axis=0) - 5*np.array(gravity)) <= .01 * 5*G
    assert np.linalg.norm(p - 100*np.array(gravity)) <= .01 * 100*G
    assert np.linalg.norm(angular) <= .01 * 100*G*4 and strain < 1e-6


@pytest.mark.parametrize('speed', [.1, 1., 5.])
def test_p3c_landing(monkeypatch, speed):
    """Drop from v²/(2g) m onto 1 cell of bone. Δp + mgΔt = ∫N dt (N s) ±1%, overlap ≤0.1 mm, rest by 2 s."""
    height = 500 * speed**2 / G
    gap = max(1, round(height))
    h = height/gap
    w, _ = p3c_world(monkeypatch, floor='bone', gap=gap, spacing=h)
    mass = RHO * (4*h*1e-3)**3
    impulse = worst = previous = error = 0.
    for _ in range(80):
        w.tick()
        x, u, v = _p3c_nodes(w)
        r = w.soft.report('brain')
        worst = max(worst, -(x+u)[:, 2].min()-height, r['anatomyPenetrationMm'])
        assert worst <= .1 and r['converged']
        p = mass * v[:, 2].mean() * 1e-3
        normal = r['anatomyForceN']/40
        error += abs(p - previous + mass*G/40 - normal)
        impulse += normal
        previous = p
        if not r['rounds']:
            break
    print('P3c landing m/s, overlap mm, impulse N s, imbalance N s', speed, worst, impulse, error)
    assert impulse > 0 and error <= .01*impulse
    assert r['rounds'] == 0 and not np.any(v)


def test_p3c_column(monkeypatch):
    """Free L=16 mm column. Shortening ρgL²/(2E) mm ±0.37%, floor reaction mg N ±1%."""
    w, _ = p3c_world(monkeypatch, (4, 4, 16), floor='bone')
    for _ in range(80):
        w.tick()
    x, u, _ = _p3c_nodes(w)
    shortening = u[x[:, 2] == 0, 2].mean() - u[x[:, 2] == 16, 2].mean()
    analytic = RHO * G * .016**2 / 2e5 * 1e3
    reaction = w.soft.report('brain')['anatomyForceN']
    print('P3c standing mm, reference mm, reaction N', shortening, analytic, reaction)
    assert shortening == pytest.approx(analytic, rel=.0037)
    assert reaction == pytest.approx(RHO * 256e-9 * G, rel=.01)


def test_p3c_bridge(monkeypatch):
    """Hung 4×4×6 mm column. T=mg N ±1%, T after severing the full neck ≤1% within one 25 ms tick."""
    w, _ = p3c_world(monkeypatch, bridge=True)
    w.soft.set_dirichlet('brain', 9, (2., 2., 6.), (3., 3., 1e-6), (0., 0., 0.))
    w.tick()
    before = w.soft.report('brain')['dirichlet'][9][2]
    _p3c_cut(w, 4.)
    w.tick()
    after = w.soft.report('brain')['dirichlet'][9][2]
    print('P3c bridge N', before, after)
    assert before == pytest.approx(RHO * 96e-9 * G, rel=.01)
    assert abs(after) <= .01*before and _p3c_nodes(w)[2][:, 2].mean() < 0.


@pytest.mark.parametrize('failure', [None, 'GRIP_SLIP', 'GRIP_TEAR'])
def test_p3c_grip(monkeypatch, failure):
    """2×2×16 mm lift. T=mg N ±1%, lower L=12 mm stretch ρgL²/(2E) mm ±0.34%.
    Slip at Ftan>μN, tear at ε>0.0001, exact hold-end reason within 80 ticks.
    """
    import test_physics_grasp as tg
    import test_physics_contact as tc
    jaws = tg.jaws(gripForceCapN=.0003 if failure == 'GRIP_SLIP' else 1.)
    w, _ = p3c_world(monkeypatch, (2, 2, 16), floor='bone', jaws=jaws,
                     tear=.0001 if failure == 'GRIP_TEAR' else 0.)
    for _ in range(20):
        w.tick()
    tg.goal(w, 'activate', parameters={'jawOpeningMm': 4.})
    tc.place(w, 'right', (1., 1., 15.5))
    w.tick()
    result = tg.goal(w, 'grasp')
    tc.move(w, 'right', (1., 1., 20.5), speed=5.)
    for _ in range(80):
        if not tg.grasp(w)['holding']:
            break
        result = w.tick()
    g = tg.grasp(w)
    if failure:
        assert not g['holding'] and result['holdEnds'][0]['reason'] == failure
        assert (g['tangentialN'] > .5*g['clampN'] if failure == 'GRIP_SLIP' else g['tensileStrain'] > .0001)
        return
    x, u, _ = _p3c_nodes(w)
    extension = u[x[:, 2] == 12, 2].mean() - u[x[:, 2] == 0, 2].mean()
    print('P3c lift mm, extension mm, force N', u[:, 2].mean(), extension, g['reactionN'])
    assert g['holding'] and u[:, 2].mean() > 4.
    assert -g['reactionN'][2] == pytest.approx(RHO * 64e-9 * G, rel=.01)
    assert extension == pytest.approx(RHO * G * .012**2 / 2e5 * 1e3, rel=.0034)


def test_p3c_soft_landing(monkeypatch):
    """4 mm free cube on 4 mm fixed-base pedestal. Extra base reaction mg N ±1%, overlap ≤0.1 mm, both shorten."""
    w, _ = p3c_world(monkeypatch, floor='soft', gap=1)
    worst = 0.
    for _ in range(40):
        w.tick()
        x, u, _ = _p3c_nodes(w)
        z = (x+u)[:, 2]
        top = z[x[:, 2] == -1]
        bottom = z[x[:, 2] == 0]
        worst = max(worst, top.max()-bottom.min())
        assert worst <= .1
    weight = RHO * 64e-9 * G
    extra = w.soft.report('brain')['dirichlet'][1][2] - weight
    print('P3c soft pair N, overlap mm', extra, worst)
    assert extra == pytest.approx(weight, rel=.01)
    assert top.mean() < -1 and z[x[:, 2] == 4].mean()-bottom.mean() < 4


def test_p3c_persistence(monkeypatch):
    """Identical bytes, 1/2/4/6 workers and reversed tasks, restore at 25 ms and rest. Pause +0, resume +25 ms."""
    worlds = []
    for workers in (1, 2, 4, 6):
        w, scene = p3c_world(monkeypatch, floor='bone', gap=20, workers=workers, permute=workers > 1)
        worlds.append(w)
    for i in range(40):
        for w in worlds:
            w.tick()
        assert all(w.snapshot() == worlds[0].snapshot() for w in worlds)
        if i in (0, 38):
            worlds[-1].restore(w.snapshot())
            assert worlds[-1].digest() == worlds[0].digest()
        if not i:
            falling = w.snapshot()
            assert _p3c_nodes(w)[1][:, 2].mean() < -1.
    assert w.soft.report('brain')['rounds'] == 0
    runner = native.Runner(scene, {}, 40., real_time=False, snapshot=falling)
    runner.post({'command': 'pause'})
    runner.step(40)
    frozen = runner.frame()
    runner.step(40)
    assert runner.frame()['worldTicks'] == frozen['worldTicks']
    runner.post({'command': 'resume'})
    runner.step(1)
    assert runner.frame()['worldTicks'] == frozen['worldTicks']+1
    runner.post({'command': 'reset'})
    runner.step(1)
    assert runner.frame()['worldTicks'] <= 2  # reset restores the supplied mid-flight baseline


@pytest.mark.parametrize('revision', [2, 3])
def test_p3c_second_half_failure_rolls_back_free_flight(monkeypatch, revision):
    # Free fall is 0.766 mm at dt/2, 3.065 mm at dt. The second interval
    # encounters bone. One CG iteration cannot solve the resulting compression.
    w, scene = p3c_world(monkeypatch, floor='bone', gap=1)
    assert w.soft.parameters['failureRevision'] == 7
    w.soft.set_parameters({'maxIterations': 1, 'failureRevision': revision})
    start = w.snapshot()
    w.tick()
    r = w.soft.report('brain')
    assert not r['converged'] and r['fallback'] and r['fallbackTicks'] == 1
    assert r['unconvergedTicks'] > 1 and w.sim_seconds == .025
    _, u, v = _p3c_nodes(w)
    assert not np.any(u) and not np.any(v)
    runner = native.Runner(scene, {}, 40., real_time=False, snapshot=start, prime=False, measure_latency=True)
    assert runner.failure_revision == revision and runner.step(1) == 1
    assert runner.stats()['softFallbackTicks'] == runner.stats()['softFallbacks'] == 1
    assert runner.take_timings()[0]['softFallbacks'] == 1
    assert runner.snapshot() == w.snapshot()
    w.restore(w.snapshot())
    w.soft.set_parameters({'maxIterations': 1000})
    w.tick()
    assert w.soft.report('brain')['converged'] and w.soft.report('brain')['fallbackTicks'] == 1
    assert _p3c_nodes(w)[1][:, 2].mean() < 0.


def test_rejected_static_initialization_leaves_the_region_awake():
    w, soft = block((4, 4, 8), young=200000., cells_per_element=1)
    soft.declare('brain', (2., 2., 4.), (3., 3., 5.))
    soft.set_dirichlet('brain', 1, (2., 2., 0.), (3., 3., .001), (0., 0., 0.))
    soft.set_parameters({'maxIterations': 1})
    soft.settle(w, 'brain')
    r = soft.report('brain')
    assert not r['converged'] and r['rejectedSettles'] == 1 and r['fallbackTicks'] == 0
    assert not np.any(soft.nodes('brain')['u']) and w.sim_seconds == 0.
    soft.set_parameters({'maxIterations': 1000})
    w.tick()
    assert soft.report('brain')['converged'] and soft.report('brain')['rejectedSettles'] == 1
    assert soft.nodes('brain')['u'][:, 2].mean() < 0.


def test_p3c_resolution_and_old_archive(monkeypatch):
    """At h=2 mm, 512 retained samples resolve 8 mm³, 448 do not. Revision 1 still rigidifies both, byte-exact."""
    w, scene = p3c_world(monkeypatch, (2, 2, 2), h=2)
    monkeypatch.delenv('RESECTIONLAB_NATIVE_FREE_SOFT')
    legacy = native.World(scene)
    legacy.soft.declare('brain', (0., 0., 0.), (30., 30., 30.))
    snapshot = legacy.snapshot()
    restored, _ = p3c_world(monkeypatch, (2, 2, 2), h=2)
    restored.restore(snapshot)
    for world in (w, legacy, restored):
        world.tick()
    assert _p3c_nodes(w)[0].shape == (8, 3)
    assert _detached(legacy)[0]['samples'] == 512 and restored.snapshot() == legacy.snapshot()
    small, _ = p3c_world(monkeypatch, (2, 2, 2), h=2)
    small.grid.clear_solid(dict(kind='box', centre=[.5]*3, half=[.5]*3, axes=AXES), None)
    small.tick()
    assert _detached(small)[0]['samples'] == 448 and small.grid.removed_sub_samples == 64


def test_p3c_cover_and_reset(monkeypatch):
    """Change cover by 200 mm. At 50 ms y=½gt² within 1%, reset to the pristine baseline with no falling mesh."""
    w, scene = p3c_world(monkeypatch)
    initial = w.snapshot()
    w.tick()
    w.soft.declare('brain', (200., 0., 0.), (1., 1., 1.))
    w.tick()
    assert _p3c_nodes(w)[1][:, 2].mean() == pytest.approx(-.5 * G * 1000 * .05**2, rel=.01)
    w.restore(w.snapshot())
    w.tick()
    assert _p3c_nodes(w)[1][:, 2].mean() == pytest.approx(-.5 * G * 1000 * .075**2, rel=.01)
    runner = native.Runner(scene, {}, 40., real_time=False, snapshot=initial, prime=False)
    runner.step(4)
    runner.post({'command': 'pause'})
    runner.post({'command': 'reset'})
    runner.step(1)
    assert runner.snapshot() == initial and runner.frame()['worldTicks'] == 0


def test_p3c_floor_friction(monkeypatch):
    """Horizontal 2 m/s² < μg (μ=0.5) arrests the centre within 0.01 mm, μ=0 gives v=at within 1% at 25 ms."""
    positions = []
    for mu in (0., .5):
        w, _ = p3c_world(monkeypatch, floor='bone', gravity=(2., 0., -G))
        w.attach.set_parameters(dict(friction=mu))
        w.tick()
        _, u, v = _p3c_nodes(w)
        positions.append(u[:, 0].mean())
        assert w.soft.report('brain')['converged']
        if not mu:
            assert v[:, 0].mean() == pytest.approx(50., rel=.01)
    assert positions[0] > 1. and abs(positions[1]) < .01


def test_p3c_carry_and_extract(monkeypatch):
    """2×2×16 mm. No removal until the bottom clears z=16 mm, then exactly 64 mm³ (4096 samples), once."""
    import test_physics_grasp as tg
    import test_physics_contact as tc

    w, _ = p3c_world(monkeypatch, (2, 2, 16), floor='bone', marker=True, jaws=tg.jaws())
    for _ in range(12):
        w.tick()
    tg.goal(w, 'activate', parameters={'jawOpeningMm': 4.})
    tc.place(w, 'right', (1., 1., 15.5))
    w.tick()
    tg.goal(w, 'grasp')
    assert tg.grasp(w)['holding'] and not tg.grasp(w)['body']
    assert tg.goal(w, 'extract')['outcomes'][0]['reasonCode'] == 'INSIDE_EXTERIOR'
    assert not w.grasp.extracted and w.grid.removed_sub_samples == 0
    tc.move(w, 'right', (1., 1., 36.), speed=12.)
    for _ in range(90):
        w.tick()
        assert tg.grasp(w)['holding'] and w.soft.report('brain')['converged']
    x, u, _ = _p3c_nodes(w)
    bottom = (x + u)[:, 2].min()
    assert bottom > 16.
    out = tg.goal(w, 'extract')['outcomes'][0]
    print('P3c carry bottom mm, extracted', bottom, w.grasp.extracted)
    assert out['status'] == 'accepted' and out['effect'] == 'extract' and not tg.grasp(w)['holding']
    assert (out['removedSubSamples'], out['removedCells']) == (4096, 64)
    assert w.grasp.extracted == {1: 4096} and w.soft.report('brain')['pieces'] == 0
    snap = w.snapshot()
    w.restore(snap)
    w.tick()
    assert w.grasp.extracted == {1: 4096} and w.grid.removed_sub_samples == 4096


def test_p3c_recut_in_flight(monkeypatch):
    """Two 32 mm³ children after a 2 mm kerf. Both inherit the parent's motion, gt and gt²/2 within 1% at 75 ms."""
    w, _ = p3c_world(monkeypatch, (6, 4, 4), bridge=True)
    _p3c_cut(w, 4.)
    w.tick()
    assert len(_p3c_nodes(w)[0]) == 96*8
    old = w.grid.removed_sub_samples
    # Journal a second cut in material coordinates while the parent is already 3 mm below its start.
    w.grid.clear_solid(dict(kind='box', centre=[3., 2., 2.], half=[1., 3., 3.], axes=AXES), None)
    for _ in range(2):
        w.tick()
    x, u, v = _p3c_nodes(w)
    assert w.grid.removed_sub_samples - old == 32*64
    assert w.soft.report('brain')['unconvergedTicks'] == 0
    for child in (x[:, 0] <= 2., x[:, 0] >= 4.):
        assert child.sum() == 32*8
        assert u[child, 2].mean() == pytest.approx(-500*G*.075**2, rel=.01)
        assert v[child, 2].mean() == pytest.approx(-75*G, rel=.01)


@pytest.mark.parametrize('projection, failure, speed, ticks', [
    ('1', '6', 4., 36), (None, None, 15., 10),
    pytest.param('1', None, 4., 36, marks=pytest.mark.xfail(
        strict=True, raises=AssertionError, reason='Free coupon escapes the blade at 4 mm/s with 1462 samples still connected')),
    pytest.param(None, None, 4., 36, marks=pytest.mark.xfail(
        strict=True, raises=AssertionError, reason='Free coupon moves off the blade at 4 mm/s leaving a 2-sample chip (minimum 64)')),
])
def test_p3c_blade_through_free_coupon(monkeypatch, projection, failure, speed, ticks):
    """4 mm blade through a free 6×2×2 mm coupon. Exactly two resolved components, volume balance to one sample."""
    from scipy.ndimage import label
    import test_physics_cutting as cut

    monkeypatch.setenv('RESECTIONLAB_NATIVE_FREE_SOFT', '2')
    if projection:
        monkeypatch.setenv('RESECTIONLAB_NATIVE_PROJECTION', projection)
    if failure:
        monkeypatch.setenv('RESECTIONLAB_NATIVE_FAILURE', failure)
    scene = cut.coupon_scene(dict(cuttingToughnessNPerMm=.01, wedgeResistanceMPa=0., densityKgPerM3=RHO),
                             size=(6, 2, 2), tools=[cut.blade(edge=4., radius=.2)],
                             soft=dict(regions=[dict(name='brain', labels=[1], youngPa=[1.e5],
                                                     poissonRatio=.3, cellsPerElement=1)]))
    w = native.World(scene, cut.hands(right=('blade', (3., 1., 2.6), cut.ACROSS)))
    w.contact.set_parameters(dict(autoRegion=False))
    w.soft.declare('brain', (3., 1., .5), (8., 8., 8.))
    w.tick()
    assert len(_p3c_nodes(w)[0]) == 24*8
    cut.move(w, 'right', (3., 1., -1.), speed=speed, q=cut.ACROSS)
    for _ in range(ticks):
        w.tick()
        assert w.soft.report('brain')['converged']
    occupied = cut.occupancy(w, (12, 8, 10), (3, 3, 5), (9, 5, 7))
    components, n = label(occupied)
    children = np.bincount(components.ravel())[1:]
    print('P3c blade retained, removed samples', children, w.grid.removed_sub_samples)
    assert sum(children) + w.grid.removed_sub_samples == 24*64
    assert not _detached(w) and len(_p3c_nodes(w)[0]) >= 2*8
    assert n == 2 and min(children) >= 64


@pytest.mark.parametrize('soft_floor', [False, True])
def test_sheet_pressure_survives_tangential_sliding_and_uses_both_declared_compliances(soft_floor):
    labels = np.zeros((8, 8, 8), np.uint16)
    labels[3:5, 3:5, 4] = 1
    labels[:, :, 3] = 2
    table = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': RHO},
             {'id': 2, 'material': 'soft_tissue' if soft_floor else 'bone'}]
    regions = [dict(name='dura', labels=[1], youngPa=[70e6], poissonRatio=.45, cellsPerElement=1)]
    if soft_floor:
        regions.append(dict(name='brain', labels=[2], youngPa=[1e3], poissonRatio=.45, cellsPerElement=1))
    w = native.World(native.Scene(labels, np.eye(4), table, [], MATERIAL, {'regions': regions}, [0., 0., -G]))
    w.soft.set_parameters({'sheetRevision': 2, 'couplingRevision': 1})
    centre, half = [3.5, 3.5, 4.], [1.5] * 3
    w.soft.declare('dura', centre, half)
    stiffness = 25 * .25 / (1./70 + (1./.001 if soft_floor else 0.))
    for slide in (0., .04, -.04):
        w.soft.set_dirichlet('dura', 1, centre, half, (slide, 0., -.01))
        w.tick()
        r = w.soft.report('dura')
        assert r['converged'] and r['anatomyActive'] == 16
        assert r['anatomyPenetrationMm'] == pytest.approx(.01)
        assert r['anatomyForceN'] == pytest.approx(16 * stiffness * .01)


# --- failure policy diagnostics (S16 item 0b) ---------------------------------------------------------------------------

@pytest.mark.parametrize('revision', [2, 3])
def test_a_stopped_step_reports_whether_a_cold_restart_tried_to_rescue_it(revision):
    # A converged press, then a deeper one that one CG iteration cannot solve: the step stops (whole-step fallback).
    w, soft = block((4, 4, 4), young=2e5, gravity=(0., 0., 0.), density=None)
    soft.set_parameters({'failureRevision': revision})
    soft.declare('brain', (2., 2., 2.), (3., 3., 3.))
    soft.set_dirichlet('brain', 1, (2., 2., 0.), (3., 3., .001), (0., 0., 0.))
    soft.set_contacts('brain', np.array([[2., 2., 4.]]), np.array([[0., 0., -1.]]), [-.05], [.05])
    w.tick()
    r = soft.report('brain')
    assert r['converged'] and r['coldRestarts'] == 0 and r['contactForces'][0] > 0.
    soft.set_parameters({'maxIterations': 1})
    soft.set_contacts('brain', np.array([[2., 2., 4.]]), np.array([[0., 0., -1.]]), [-.1], [.05])
    w.tick()
    r = soft.report('brain')
    assert not r['converged'] and r['fallback']
    # Revision 3 retries a failed ordinary linear solve once from zero; the attempt is now counted.
    assert (r['coldRestarts'] > 0) == (revision >= 3)


def test_a_rejected_settle_is_reported_until_the_region_rests():
    # An inner block with far-field support (no Dirichlet row, so it can rest); one CG iteration fails the settle.
    w, soft = block((4, 4, 4), young=2e5, outer=2)
    soft.declare('brain', (2., 2., 2.), (2., 2., 2.))
    soft.set_parameters({'maxIterations': 1})
    soft.settle(w, 'brain')
    assert soft.report('brain')['rejectedSettles'] == 1
    soft.set_parameters({'maxIterations': 1000})
    w.tick()
    r = soft.report('brain')
    assert r['converged'] and r['awakeAfterRejectedSettle'] and not r['settleRejected']
    for _ in range(400):
        w.tick()
        if soft.report('brain')['rounds'] == 0:
            break
    assert soft.report('brain')['rounds'] == 0 and not soft.report('brain')['awakeAfterRejectedSettle']





# --- failure revision 4 (S16 item 0c, 0d) ------------------------------------------------------

def _pressed_block(revision):
    w, soft = block((4, 4, 4), young=2e5, gravity=(0., 0., 0.), density=None)
    soft.set_parameters({'failureRevision': revision})
    soft.declare('brain', (2., 2., 2.), (3., 3., 3.))
    soft.set_dirichlet('brain', 1, (2., 2., 0.), (3., 3., .001), (0., 0., 0.))
    soft.set_contacts('brain', np.array([[2., 2., 4.]]), np.array([[0., 0., -1.]]), [-.05], [.05])
    w.tick()
    return w, soft


@pytest.mark.parametrize('revision', [3, 4, 5])
def test_revision_4_keeps_the_held_reaction_after_a_stopped_step(revision):
    # A converged press, then a deeper one that one CG iteration cannot solve: the step stops (whole-step fallback).
    w, soft = _pressed_block(revision)
    r = soft.report('brain')
    assert r['converged'] and r['coldRestarts'] == 0 and r['contactForces'][0] > 0.
    held = soft.nodes('brain')['u'].copy()
    soft.set_parameters({'maxIterations': 1})
    soft.set_contacts('brain', np.array([[2., 2., 4.]]), np.array([[0., 0., -1.]]), [-.1], [.05])
    w.tick()
    r = soft.report('brain')
    assert not r['converged'] and r['fallback'] and np.array_equal(soft.nodes('brain')['u'], held)
    # Revision 3 and 4 retry a failed ordinary linear solve once from zero; the rescue is now counted.
    assert (r['coldRestarts'] > 0) == (revision >= 3)
    if revision >= 4:
        # The row's reaction at the held field: stiffness x penetration, with the row active.
        uz = float(soft.displacement_at('brain', np.array([[2., 2., 4.]]))[0][2])
        assert r['activeContacts'] == 1 and r['contactForces'][0] == pytest.approx(.05 * (.1 + uz), rel=1e-9)
    else:
        assert r['activeContacts'] == 0 and r['contactForces'][0] == 0.


@pytest.mark.parametrize('package', _starts())
def test_failure_revision_4_rests_a_converged_flicker_settle_within_a_bounded_number_of_ticks(package, monkeypatch):
    """At the registered site, the three layers declared with nothing acting: under revision 4 every region with
    weight is at rest within 80 ticks and nothing unconverged is committed; revision 3 is reported beside it."""
    engine, scene, _ = _real(package)
    centre = _site()
    out = {}
    for revision in (3, 4):
        monkeypatch.setenv('RESECTIONLAB_NATIVE_FAILURE', str(revision))
        world = native.World(scene, physics_world.hands_from_engine(engine))
        for owner, cells in physics_world.moved_body_cells(engine).items():
            for cell in cells:
                world.grid.set_owner(int(cell), owner)
        world.contact.set_parameters({'autoRegion': False})
        soft = world.soft
        assert soft.parameters['failureRevision'] == revision
        for name in ('scalp', 'dura', 'brain'):
            soft.declare(name, centre, (12., 12., 12.))
        rested, rejected, stalls, accepted = None, 0, [], 0
        for tick in range(80):
            world.tick()
            reports = {n: soft.report(n) for n in ('scalp', 'dura', 'brain')}
            for r in reports.values():
                assert r['converged'] or r['fallback']   # nothing unconverged is ever committed
                rejected += r['settleRejected']
                accepted += r['settleStallAccepted']
                if r['settleStalledMm'] > 0.:
                    stalls.append(r['settleStalledMm'])
            awake = [n for n, r in reports.items() if r['rounds'] > 0 and r['elements']]
            if not awake and rested is None:
                rested = tick
            elif awake:
                rested = None
        out[revision] = (rested, rejected, accepted, max(stalls, default=0.))
    print(f'[S16 0d {Path(package).name}] revision: (first tick from which all rest, rejected settles, '
          f'accepted stalls, largest stalled change mm) {out}')
    assert out[4][0] is not None and out[4][1] <= out[3][1]


I1_BLEEDING = (ROOT / 'testcases/outputs/sandbox-20261220/i1/rec1440/rec/'
               '20261221T044710-surgical-d5eb65d8-30e1-414b-ae88-b8bf5d84abcd')


@pytest.mark.parametrize('revision', [4, 5])
def test_the_recorded_bleeding_step_does_not_fall_back_tick_after_tick_under_failure_revision_4(revision):
    """Twin of test_physics_soft's strict expected failure with failure revision 4 (frozen local recording, optional)."""
    import pickle
    if not I1_BLEEDING.exists():
        pytest.skip(f'frozen recording absent: {I1_BLEEDING}')
    meta = json.loads((I1_BLEEDING / 'recording.json').read_text())
    scene = native.Scene(*pickle.loads((I1_BLEEDING / 'scene.pkl').read_bytes()))
    world = native.World(scene, meta['hands'], float(meta['rateHz']))
    if scene.digest != meta['sceneDigest']:
        pytest.skip('scene digest differs')
    world.restore((I1_BLEEDING / 'baseline.bin').read_bytes())
    world.soft.set_parameters({'failureRevision': revision})
    log = {}
    for rev, seq, command in meta['log']:
        log.setdefault(int(rev), []).append((int(seq), command))
    fallbacks = solves = rounds = cold = 0
    for rev in range(1450):
        for seq, command in log.get(rev, ()):
            if command['command'] == 'setGoal':
                world.set_goal(command['goal'], seq)
            elif command['command'] == 'cancelGoal':
                world.cancel_goal(command['slot'], seq, command.get('reason', ''))
        world.tick()
        if rev + 1 >= 1380:
            report = world.soft.report('dura')
            solves += bool(report['rounds'])
            rounds += report['rounds']
            fallbacks += bool(report.get('fallback'))
            cold += report['coldRestarts']
    print(f'[S16 bleeding dura] failure revision {revision}: {solves} solves, {rounds / max(solves, 1):.1f} rounds each, '
          f'{fallbacks} fallbacks, {cold} cold restarts')
    assert solves > 30
    assert fallbacks <= 3


def _held_corner(revision, corner=True):
    """Equal pull toward two perpendicular rigid walls. The sheet's base is bonded to the third."""
    labels = np.zeros((8, 8, 8), np.uint16)
    labels[2:5, 2:5, 2:5] = 1
    labels[1, 2:5, 2:5] = 2
    if corner:
        labels[2:5, 1, 2:5] = 2
    labels[2:5, 2:5, 1] = 3
    regions = [dict(id=1, material='sheet', densityKgPerM3=RHO), dict(id=2, material='bone'), dict(id=3, material='root')]
    soft = dict(regions=[dict(name='layer', labels=[1], youngPa=[1e6], poissonRatio=.35, cellsPerElement=1, tiedLabels=[3])])
    scene = native.Scene(labels, np.eye(4), regions, [dict(id='line', stayStiffnessN=50.)], MATERIAL, soft, [0., 0., -G])
    w = native.World(scene)
    w.soft.set_parameters({'failureRevision': revision})
    w.soft.declare('layer', [3.] * 3, [4.] * 3)
    tip = np.array([1.625, 1.625, 4.375])
    w.tick()
    w.soft.set_hold('layer', 81, tip, tip - [.2, .2, 0.], 1.)
    return w, tip


def test_held_corner_has_two_reactions_sleeps_reopens_and_wakes():
    def displacement():
        return w.soft.displacement_at('layer', tip[None])[0]

    for revision in (7, 8, 9):
        w, tip = _held_corner(revision)
        for _ in range(16):
            w.tick()
            assert w.soft.report('layer')['converged']
        x, y, _ = displacement()
        if revision == 7:
            assert abs(x - y) > .1
            w.tick()
            assert abs(displacement()[0] - x) > .1
            continue
        assert x == pytest.approx(y, abs=1e-6) and -.05 < x < 0.
        assert w.soft.report('layer')['rounds'] == 0
        saved = w.snapshot()
        w.tick()
        end = w.digest()
        w.restore(saved)
        w.tick()
        assert w.digest() == end and w.soft.parameters['failureRevision'] == revision
        assert w.soft.report('layer')['rounds'] == 0
        w.soft.set_contacts('layer', tip[None], np.array([[0., 0., -1.]]), [-.1], [1.])
        w.tick()
        assert w.soft.report('layer')['rounds'] and displacement()[2] < -.01
        w.restore(saved)
        w.soft.remove('layer', 81)
        w.tick()
        assert w.soft.report('layer')['rounds'] and abs(displacement()[0]) < abs(x) / 2


def test_held_corner_does_not_invent_a_missing_wall():
    w, tip = _held_corner(8, corner=False)
    for _ in range(12):
        w.tick()
    x, y, _ = w.soft.displacement_at('layer', tip[None])[0]
    assert -.05 < x < 0. and y < -.1


@pytest.mark.parametrize('axis, sign', [(0, 1), (1, -1)])
@pytest.mark.parametrize('bed', [True, False])
def test_unheld_scalp_across_adjacent_bed_samples(axis, sign, bed, monkeypatch):
    """Slide a 2 × 2 × 1 mm block across two adjoining 0.25 mm samples and let gravity act alone."""
    monkeypatch.delenv('RESECTIONLAB_NATIVE_FAILURE', raising=False)
    labels = np.zeros((8, 8, 8), np.uint16)
    labels[3:5, 3:5, 4] = 1
    if bed:
        labels[:, :, 3] = 2
    table = [dict(id=1, material='soft_tissue', densityKgPerM3=RHO), dict(id=2, material='bone')]
    regions = [dict(name='scalp', labels=[1], youngPa=[4.4e6], poissonRatio=.45, cellsPerElement=1)]
    centre, half = [3.5, 3.5, 4.], [1.5] * 3
    for revision in (8, 9):
        soft = dict(regions=regions, failureRevision=revision)
        world = native.World(native.Scene(labels, np.eye(4), table, [], MATERIAL, soft, [0., 0., -G]))
        world.soft.declare('scalp', centre, half)
        for slide in (0., .115, .125, .135, .125, .125):
            d = np.array([0., 0., -.01])
            d[axis] = sign * slide
            world.soft.set_dirichlet('scalp', 1, centre, half, d)
            world.tick()
            r = world.soft.report('scalp')
            assert r['converged'] and not r['fallback']
            if not bed:
                assert r['anatomyForceN'] == 0.
            elif revision == 9 or slide == 0.:
                assert r['anatomyActive'] == 16
                assert r['anatomyPenetrationMm'] == pytest.approx(.01)
                assert r['anatomyForceN'] == pytest.approx(16 * .01 * 25 * .25 * 4.4)
            elif slide > .115:
                assert r['anatomyForceN'] == 0.  # Old radial tangents lose the entire bed reaction.
        if revision == 8 or not bed:
            continue
        world.soft.remove('scalp', 1)
        for _ in range(16):
            world.tick()
            r = world.soft.report('scalp')
            assert r['converged'] and not r['fallback']
        assert r['rounds'] == 0 and r['anatomyActive'] == 16
        assert r['anatomyForceN'] == pytest.approx(4e-9 * RHO * G, rel=.01)
        saved = world.snapshot()
        world.tick()
        end = world.snapshot()
        world.soft.set_parameters({'failureRevision': 8})
        world.restore(saved)
        assert world.soft.parameters['failureRevision'] == 9
        world.tick()
        assert world.snapshot() == end
        world.soft.set_contacts('scalp', np.array([centre]), np.array([[0., 0., -1.]]), [-.02], [1.])
        world.tick()
        assert world.soft.report('scalp')['rounds'] > 0
