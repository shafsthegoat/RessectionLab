"""Unit P2b of the resident native physics world: material removal and separation from force, tool geometry and
material parameters (``Cutting`` in ``physics/cutting.hpp``).

Generated coupons: the frozen B2 fixture (a scalpel stroke at 0.1 to 5 N on a 2 mm cortical-bone coupon and on scalp,
dura and brain coupons of the same geometry; the outcome follows the material parameters alone), the frozen B1
fixture (two bridges under a held tension cut one after the other), the sharp-edge law's force, work and indentation,
the ultrasonic face's volume ledger against its rate law, puncture and tear thresholds, persistence, and a source check
that no rule names an instrument or a material. On the real starts (optional local data): off-plan scalp incisions on
the intact start, a CUSA apply at the registered site and the tick's cost while cutting. Expected values and tolerances
of B1 and B2 are read from ``manifests/physics-reference-cases-v1.json``. Skipped when the extension is not built.
"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
import time
from pathlib import Path

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

from sandbox_start import SANDBOX_START  # noqa: E402

native = physics_world.module()
ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'testcases/outputs/physics-material-cache'
INTACT = ROOT / 'testcases/outputs/sandbox-20261213/world/ptnt9458-intact/intact-start.ressectionlab'
MANIFEST = json.loads((ROOT / 'manifests/physics-reference-cases-v1.json').read_text())
CASES = {case['id'].split('-')[0]: case for case in MANIFEST['cases']}
DOWN = [1., 0., 0., 0.]        # local +Z (toward tissue) along RAS -Z, local X along RAS +X, local Y along RAS -Y
P = physics_world.CUTTING_PARAMETERS


def params(cls, young_mpa=None):
    """The label numbers of a parameter class of the scene builder (the brain's wedge resistance is its modulus)."""
    out = {}
    for key, (value, _) in P[cls].items():
        out[key] = float(young_mpa if value is None else value)
    return out


# --- coupons ---------------------------------------------------------------------------------------------------------

def blade(edge=4.5, radius=.25, edge_radius=.01, stiffness=2., cap=10.):
    """A rigid straight edge of ``edge`` mm along local X at local z = 0 (its contact cover a capsule of ``radius``),
    blade plane local X/Z, behind a thin shaft: the B2 wedge's engaged edge as one sharp part."""
    return dict(id='blade', couplingStiffnessNPerMm=stiffness, couplingForceCapN=cap, edgeRadiusMm=edge_radius,
                toolShape=dict(profileId='blade', parts=[
                    dict(a0=[-edge / 2, 0, 0], a1=[0, 0, 0], b0=[edge / 2, 0, 0], b1=[0, 0, 0], radius=radius,
                         role='working', form='blade-point'),
                    dict(a0=[0, 0, -40], a1=[0, 0, 0], b0=[0, 0, -6], b1=[0, 0, 0], radius=.3, role='shaft',
                         form='shaft')],
                    distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.))


def coupon_scene(numbers, *, size=(20, 10, 2), plate=2, margin=3, tools=(), soft=None, spacing=1.):
    """Label 1 (the coupon, ``numbers``) of ``size`` mm on label 2 (a rigid plate with no cutting parameters, ``plate``
    cells thick). RAS = (voxel + .5 - margin) * spacing: the coupon spans [0, size] mm, its top at z = size[2]."""
    n = [int(round(s / spacing)) for s in size]
    pz = int(round(plate / spacing))
    shape = (n[0] + 2 * margin, n[1] + 2 * margin, n[2] + pz + 2 * margin)
    labels = np.zeros(shape, np.uint16)
    labels[margin:margin + n[0], margin:margin + n[1], margin:margin + pz] = 2
    labels[margin:margin + n[0], margin:margin + n[1], margin + pz:margin + pz + n[2]] = 1
    affine = np.eye(4) * spacing
    affine[3, 3] = 1.
    affine[:3, 3] = (.5 - margin) * spacing
    affine[2, 3] -= pz * spacing
    regions = [{'id': 1, 'material': 'soft_tissue', **numbers}, {'id': 2, 'material': 'bone'}]
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
                'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
                'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
    return native.Scene(labels, affine, regions, list(tools), material, soft)


def hands(right=None, left=None, parameters=None):
    out = {}
    for slot, spec in (('left', left), ('right', right)):
        if spec is None:
            out[slot] = {'instrument': '', 'position': [0., 0., 900.], 'quaternion': [0., 0., 0., 1.],
                         'inserted': False, 'active': False, 'parameters': {}}
        else:
            name, position = spec[:2]
            q = spec[2] if len(spec) > 2 else DOWN
            out[slot] = {'instrument': name, 'position': [float(v) for v in position],
                         'quaternion': [float(v) for v in q], 'inserted': True, 'active': False,
                         'parameters': dict(parameters or {})}
    return out


def pose(p, q=DOWN):
    return {'position': [float(v) for v in p], 'quaternion': [float(v) for v in q]}


def steer(world, slot, velocity, apply=False):
    world.set_goal({'kind': 'steer', 'slot': slot, 'velocityMmPerSecond': [float(v) for v in velocity],
                    'apply': apply})


def move(world, slot, p, speed=15., q=DOWN, apply=False):
    world.set_goal({'kind': 'move', 'slot': slot, 'pose': pose(p, q), 'speedMmPerSecond': float(speed),
                    'apply': apply})


def occupancy(world, shape, lo, hi):
    """Retained sub-samples of the cell box [lo, hi) as a boolean array (4 per cell per axis, voxel axes i, j, k)."""
    i, j, k = np.meshgrid(*(np.arange(a, b) for a, b in zip(lo, hi)), indexing='ij')
    cells = ((i * shape[1] + j) * shape[2] + k).ravel()
    masks = np.asarray(world.grid.mask(cells), np.uint64).reshape(i.shape)
    bits = ((masks[..., None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1)).astype(bool)
    n = i.shape
    bits = bits.reshape(*n, 4, 4, 4)                    # (ci, cj, ck, a, b, c)
    return bits.transpose(0, 3, 1, 4, 2, 5).reshape(n[0] * 4, n[1] * 4, n[2] * 4)


def column_depth(world, size, *, margin=3, plate=2, spacing=1.):
    """(deepest kerf below the coupon's top in mm, through-cut) from the grid: per (x, y) sub-sample column of the
    coupon, the contiguous cleared run from the top; a through-cut clears a whole column."""
    n = [int(round(s / spacing)) for s in size]
    shape = (n[0] + 2 * margin, n[1] + 2 * margin, n[2] + plate + 2 * margin)
    lo = (margin, margin, margin + plate)
    occ = occupancy(world, shape, lo, (lo[0] + n[0], lo[1] + n[1], lo[2] + n[2]))
    top_down = occ[:, :, ::-1]
    run = np.where(top_down.any(axis=2), top_down.argmax(axis=2), top_down.shape[2])
    return float(run.max()) * spacing / 4, bool((run == top_down.shape[2]).any())


def b2_stroke(numbers, force, *, edge=4.5, ticks=None):
    """The B2 stroke: the blade's edge along the stroke (+x), pressed with a constant normal force (the coupling cap
    with the command held below the tool) while the command moves along the coupon at the declared slow rate."""
    rate = 1.   # mm/s (B2 loading.rate)
    size = (20., 10., 2.)
    scene = coupon_scene(numbers, tools=[blade(edge=edge, cap=force)])
    world = native.World(scene, hands(right=('blade', (0., 5., 2.6))))
    steer(world, 'right', (rate, 0., -rate))
    work, travel, last = 0., 0., None
    n = ticks or int(20. / rate * world.rate_hz)
    lengths, loads = [], []
    for _ in range(n):
        world.tick()
        c = world.contact.hand('right')
        cut = world.cutting.hand('right')
        if cut['edgeLengthMm']:
            lengths.append(cut['edgeLengthMm'])
            loads.append(cut['lineLoadNPerMm'])
        p = np.asarray(c['position'])
        if last is not None:
            work += float(np.dot(np.asarray(c['forceN']), p - last))
            travel += float(np.linalg.norm(p - last))
        last = p
    depth, through = column_depth(world, size)
    return dict(depth=depth, through=through, edge=float(np.median(lengths)) if lengths else 0.,
                load=float(np.median(loads)) if loads else 0., world=world, x=float(last[0]))


def test_b2_scalpel_stroke_on_bone_and_soft_coupons():
    """B2 as frozen: no through-cut of the cortical-bone coupon at any listed normal force; the matched soft coupons
    are reported per force. The outcome is the law's: a coupon is cut through exactly where F / L >= Gc + sigma_w t."""
    case = CASES['B2']
    forces = [0.1, 1., 5.]
    assert set(forces) <= set(float(f) for f in re.findall(r'[\d.]+', case['loading']['force']) if f.strip('.'))
    t = 2 * .01 + 2 * .25 * math.tan(math.radians(7.5))   # the wedge one sub-sample behind the edge
    table = {}
    for cls in ('bone', 'scalp', 'dura', 'brain'):
        numbers = params(cls, young_mpa=866e-6)
        need = numbers['cuttingToughnessNPerMm'] + numbers['wedgeResistanceMPa'] * t
        for f in forces:
            r = b2_stroke(numbers, f)
            table[cls, f] = r
            print(f'[P2b B2] {cls:5s} {f:4.1f} N: kerf {r["depth"]:.2f} mm through {r["through"]}; engaged edge '
                  f'{r["edge"]:.2f} mm, line load {r["load"]:.3f} N/mm vs required {need:.3f} N/mm; tip x {r["x"]:.1f}')
            assert r['through'] == (f / r['edge'] >= need) if r['edge'] else not r['through']
    # The frozen expectation for bone: no through-cut at any force.
    assert not any(table['bone', f]['through'] for f in forces)
    # Brain (Gc and sigma_w far below 0.1 N over 5 mm) cuts through at every force.
    assert all(table['brain', f]['through'] for f in forces)


@pytest.mark.xfail(strict=True, reason='B2 control: with the manifest-grounded scalp toughness (17 kJ/m^2 dermis '
                                       'trouser tear) the 5 N push stroke over 5 mm of edge (1 N/mm) cannot reach '
                                       'q_req = 17.45 N/mm; the law has no slice term (reported, not tuned)')
def test_b2_matched_scalp_control_cuts_through_at_5_n():
    r = b2_stroke(params('scalp'), 5.)
    assert r['through']


def test_b2_outcome_flips_only_through_the_material_parameters():
    """The same bone geometry with the brain's parameters cuts through; the brain coupon with bone's does not."""
    assert b2_stroke(params('brain', young_mpa=866e-6), 1.)['through']
    assert not b2_stroke(params('bone'), 1.)['through']
    swapped_bone = b2_stroke(params('brain', young_mpa=866e-6), 1.)
    swapped_brain = b2_stroke(params('bone'), 1.)
    assert swapped_bone['through'] and not swapped_brain['through']


# --- B1: a retained bridge carries load; a severed attachment transmits nothing ------------------------------------

def b1_scene(young, *, spacing=.5):
    """Two blocks joined by two parallel bridges (B1 geometry, mm): lower block x in [0, 2], bridges x in [2, 12] at
    y in [0, 2] and [4, 6], upper block x in [12, 14]; z in [0, 2]. One soft region of modulus ``young`` (Pa). B1
    declares only E and an instantaneous cut: the strip's cutting resistance is idealized (Gc 0.1 N/mm, no wedge)."""
    margin = 3
    n = lambda mm: int(round(mm / spacing))   # noqa: E731
    shape = (n(14) + 2 * margin, n(6) + 2 * margin, n(2) + 2 * margin)
    labels = np.zeros(shape, np.uint16)
    o = margin
    labels[o:o + n(2), o:o + n(6), o:o + n(2)] = 1
    labels[o + n(12):o + n(14), o:o + n(6), o:o + n(2)] = 1
    labels[o:o + n(14), o:o + n(2), o:o + n(2)] = 1
    labels[o:o + n(14), o + n(4):o + n(6), o:o + n(2)] = 1
    affine = np.eye(4) * spacing
    affine[3, 3] = 1.
    affine[:3, 3] = (.5 - margin) * spacing
    regions = [{'id': 1, 'material': 'soft_tissue', 'cuttingToughnessNPerMm': .1, 'wedgeResistanceMPa': 0.}]
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
                'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
                'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
    soft = {'regions': [{'name': 'strip', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': .495,
                         'prony': [], 'cellsPerElement': 1, 'slidingLabels': [],
                         'tensileTearStrain': 0.}]}
    tool = blade(edge=3., radius=.2, cap=10.)
    return native.Scene(labels, affine, regions, [tool], material, soft)


ACROSS = [math.sqrt(.5), math.sqrt(.5), 0., 0.]   # local X -> RAS +y, local Y -> RAS +x, local Z -> RAS -z (xyzw)


def b1_force(world, ticks=3):
    for _ in range(ticks):
        world.tick()
    return world.soft.report('strip')['dirichlet'][2][0]   # the upper block's constraint force on the bridges


def b1_cut(world, y):
    """One stroke down through the bridge at y (blade across it at x = 7), then the blade withdrawn clear."""
    world.set_goal({'kind': 'place', 'slot': 'right', 'pose': pose((7., y, 3.), ACROSS)})
    move(world, 'right', (7., y, -1.5), speed=1., q=ACROSS)
    removed = 0
    for _ in range(200):
        world.tick()
        removed += world.cutting.hand('right')['removedSubSamples']
    move(world, 'right', (7., y, 6.), speed=15., q=ACROSS)
    for _ in range(40):
        world.tick()
    assert not world.contact.hand('right')['contact']
    return removed


def test_b1_retained_bridge_carries_load_and_severed_attachment_transmits_nothing():
    case = CASES['B1']
    E = case['material']['E_Pa']
    ref = case['reference']['values']
    limit = case['tolerance']['severed_transmission_percent_max'] / 100.
    world = native.World(b1_scene(E), hands(right=('blade', (7., 1., 30.), ACROSS)))
    world.contact.set_parameters({'autoRegion': False})
    world.soft.set_parameters({'maxElements': 20000})
    world.soft.declare('strip', (7., 3., 1.), (8., 4., 2.))
    world.soft.set_dirichlet('strip', 1, (1., 3., 1.), (1.05, 3.5, 1.5), (0., 0., 0.))
    stretch = 10. * .02
    world.soft.set_dirichlet('strip', 2, (13., 3., 1.), (1.05, 3.5, 1.5), (stretch, 0., 0.))
    before = b1_force(world)
    one = b1_cut(world, 1.)
    after_one = b1_force(world)
    two = b1_cut(world, 5.)
    after_two = b1_force(world)
    print(f'[P2b B1] pre-cut {before:.4f} N (analytic {ref["F_pre_cut_two_bridges_N"]} N, error '
          f'{before / ref["F_pre_cut_two_bridges_N"] - 1:+.3%}); after bridge 1 cut {after_one:.4f} N (analytic '
          f'{ref["F_after_bridge1_cut_N"]} N, ratio {after_one / before:.4f}); after both {after_two:.6f} N '
          f'(ratio {after_two / before:.6f}, limit {limit}); sub-samples cut {one}, {two}; '
          f'converged {world.soft.report("strip")["converged"]}')
    assert one > 0 and two > 0
    assert after_one / before == pytest.approx(ref['ratio_after_one_cut'], rel=.05)   # the retained bridge
    assert abs(after_two) / before <= limit


# --- the sharp-edge law: force, work, below the required load ---------------------------------------------------------

def push_cut(numbers, *, edge=4., cap=20., depth=4., thickness=6., rate=1., stiffness=.4):
    """Press the blade straight down into a static coupon at ``rate`` mm/s; per tick the coupling force, the tool's
    position and the engaged edge length while the edge advances. The edge advances one sub-sample layer (h_s) at a
    time, so the driver's force saws between q_req L and q_req L - k h_s: the fixture's coupling (0.4 N/mm) keeps that
    ripple under 5 % of q_req L."""
    scene = coupon_scene(numbers, size=(12., 8., thickness), tools=[blade(edge=edge, cap=cap, stiffness=stiffness)])
    world = native.World(scene, hands(right=('blade', (6., 4., thickness + .5))))
    steer(world, 'right', (0., 0., -rate))
    rows = []
    lead = 15.  # mm the command runs ahead of the tool at most (q_req L / k)
    for _ in range(int((depth + .5 + lead) / rate * world.rate_hz)):
        world.tick()
        c, cut = world.contact.hand('right'), world.cutting.hand('right')
        rows.append((np.asarray(c['position']), np.asarray(c['forceN']), cut['edgeLengthMm'], cut['removedSubSamples']))
    return world, rows


def test_sharp_edge_force_scales_with_edge_length_and_toughness_and_work_is_gc_times_area():
    results = {}
    for edge in (2., 4.):
        for gc in (.5, 1.):
            numbers = {'cuttingToughnessNPerMm': gc, 'wedgeResistanceMPa': 0.}
            world, rows = push_cut(numbers, edge=edge)
            top = 6.
            z = np.array([p[2] for p, *_ in rows])
            f = np.array([-F[2] for _, F, *_ in rows])
            L = np.array([l for *_, l, _ in rows])
            cutting = (z < top - .5) & (z > top - 3.5) & (np.arange(len(z)) > 0)
            force = float(np.median(f[cutting]))
            length = float(np.median(L[cutting & (L > 0)]))
            # Work by the hand on the tool over the cut, against Gc x (engaged length x depth advanced).
            i0, i1 = np.flatnonzero(cutting)[[0, -1]]
            # (the spring force varies linearly over a tick's motion: trapezoid of the force before and after)
            work = float(sum(np.dot(.5 * (rows[i][1] + rows[i - 1][1]), rows[i][0] - rows[i - 1][0])
                             for i in range(i0 + 1, i1 + 1)))
            area = length * (z[i0] - z[i1])
            results[edge, gc] = force, length, work, gc * area
            print(f'[P2b edge] edge {edge} mm Gc {gc} N/mm: force {force:.3f} N, engaged {length:.2f} mm, q_req L '
                  f'{gc * length:.3f} N; work {work:.4f} N mm vs Gc A {gc * area:.4f} ({work / (gc * area) - 1:+.2%})')
            assert force == pytest.approx(gc * length, rel=.1)
            assert work == pytest.approx(gc * area, rel=.05)
    # Doubling Gc doubles the force; a longer engaged edge needs more force.
    assert results[4., 1.][0] / results[4., .5][0] == pytest.approx(2., rel=.1)
    assert results[4., 1.][0] > 1.5 * results[2., 1.][0]


def test_an_edge_below_the_required_load_stops_on_static_material_and_clears_nothing():
    numbers = {'cuttingToughnessNPerMm': 5., 'wedgeResistanceMPa': 0.}   # 5 N/mm over ~4.75 mm: above the 10 N cap
    world, rows = push_cut(numbers, cap=10., stiffness=2.)
    assert world.cutting.ledger()['removedByLabel'] == {}
    c = world.contact.hand('right')
    assert c['limited'] and c['stiff'] and c['deepestStiffMm'] <= .1
    assert world.cutting.hand('right')['reason'] == 'BELOW_CUTTING_LOAD'


def soft_block(numbers, young=1000., *, size=(16, 16, 10), tools=(), tear=.34):
    """Label 1, a soft region 'brain' of ``young`` Pa, ``size`` 1 mm cells on label 2 (a rigid plate)."""
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': .495,
                         'prony': [], 'cellsPerElement': 2, 'slidingLabels': [2], 'tensileTearStrain': float(tear)}]}
    return coupon_scene(numbers, size=size, tools=list(tools), soft=soft)


def test_an_edge_below_the_required_load_indents_soft_tissue_and_clears_nothing():
    numbers = {'cuttingToughnessNPerMm': 50., 'wedgeResistanceMPa': 0.}
    scene = soft_block(numbers, tools=[blade(cap=.02)], tear=0.)
    world = native.World(scene, hands(right=('blade', (8., 8., 10.4))))
    world.contact.set_parameters({'regionHalfMm': (10., 10., 10.)})
    steer(world, 'right', (0., 0., -2.))
    for _ in range(80):
        world.tick()
    c = world.contact.hand('right')
    depth = 10. - (c['position'][2] - .25)
    print(f'[P2b soft below] indentation {depth:.3f} mm, reaction {np.linalg.norm(c["softForceN"]):.4f} N, line load '
          f'{world.cutting.hand("right")["lineLoadNPerMm"]:.4f} N/mm < 50')
    assert c['soft'] and depth > .2
    assert world.cutting.ledger()['removedByLabel'] == {}


def test_restore_mid_cut_continues_identically():
    numbers = params('brain', young_mpa=866e-6)
    scene = coupon_scene(numbers, tools=[blade(cap=1.)])
    world = native.World(scene, hands(right=('blade', (0., 5., 2.6))))
    steer(world, 'right', (1., 0., -1.))
    for _ in range(140):
        world.tick()
    assert world.cutting.ledger()['removedByLabel']
    snap = world.snapshot()
    for _ in range(60):
        world.tick()
    expected, ledger = world.digest(), world.cutting.ledger()
    world.restore(snap)
    for _ in range(60):
        world.tick()
    assert world.digest() == expected and world.cutting.ledger() == ledger
    fresh = native.World(scene, hands(right=('blade', (0., 5., 2.6))))
    fresh.restore(snap)
    assert fresh.digest() != expected
    for _ in range(60):
        fresh.tick()
    assert fresh.digest() == expected


def test_a_recorded_command_log_of_a_cut_replays_to_the_same_digest():
    numbers = params('brain', young_mpa=866e-6)
    scene = coupon_scene(numbers, tools=[blade(cap=1.)])
    start = hands(right=('blade', (0., 5., 2.6)))
    runner = native.Runner(scene, start, 40., real_time=False)
    runner.step(5)
    runner.post({'command': 'setGoal', 'goal': {'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [1., 0., -1.]}})
    runner.step(120)
    runner.post({'command': 'setGoal', 'goal': {'kind': 'move', 'slot': 'right', 'pose': pose((6., 5., 8.)),
                                                'speedMmPerSecond': 10.}})
    runner.step(40)
    log, revision = runner.command_log(), runner.revision
    again = native.Runner(scene, start, 40., real_time=False)
    for at, seq, command in log:
        if command['command'] == 'stop':
            continue
        again.step(at - again.revision)
        assert again.post(command) == seq
    again.step(revision - again.revision)
    assert again.digest() == runner.digest()


def test_no_rule_names_an_instrument_or_a_material():
    from resectionlab import surgical_tool_profiles as profiles
    source = (ROOT / 'src/resectionlab/physics/cutting.cpp').read_text()
    code = re.sub(r'//[^\n]*', '', source)
    strings = re.findall(r'"([^"\\]*)"', code)
    names = set(profiles.PROFILE_IDS) | {'cusa', 'scalpel', 'scissors', 'drill', 'bone', 'dura', 'brain', 'tumor',
                                         'tumour', 'vessel', 'membrane', 'soft_tissue', 'scalp', 'skull', 'skin'}
    assert not [s for s in strings if s.lower() in names or any(n in s.lower() for n in ('bone', 'dura', 'scalp'))]
    assert 'material_classes' not in code and 'classes_mask' not in code and '.material' not in code
    assert not re.search(r'(instrument|\.id|\.name)\s*==', code)   # no rule compares an instrument's identity


# --- ultrasonic fragmentation ------------------------------------------------------------------------------------------

ULTRASONIC = dict(ultrasonicBaseRateMm3PerSecond=40., aspirationCapacityMm3PerSecond=150., ultrasonicStrokeMm=.355,
                  suctionDrawMm=.5, defaultAmplitude=.5, defaultAspiration=.5)


def tube_tool(outer=1., inner=.785):
    """The exact flat tube (face at the pose, axis local +Z) behind a shaft, with the ultrasonic face's numbers."""
    return dict(id='tube', **ULTRASONIC, toolShape=dict(
        profileId='tube', parts=[dict(a0=[0, 0, -40], a1=[0, 0, 0], b0=[0, 0, -12], b1=[0, 0, 0], radius=outer,
                                      role='shaft', form='shaft')],
        distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.,
        flatTube=dict(start=[0, 0, -12], end=[0, 0, 0], innerRadius=inner, outerRadius=outer, openBore=True)))


def ultrasonic_run(rate=.5, *, amplitude=.5, seconds=2., apply=True, kind=3, second=None, height=.0):
    """A static block (16 mm deep) of relative rate ``rate``; the tube placed on its top (``height`` above) and held
    pressing down with ``apply``. ``second`` = (rate, depth mm): a layer of another label that deep."""
    numbers = {'fragmentationRelativeRate': rate, 'fragmentationKind': float(kind)}
    scene = coupon_scene(numbers, size=(12., 12., 16.), tools=[tube_tool()])
    if second is not None:
        r2, depth = second
        labels = None   # build again with a second label in the block
        n = (12, 12, 16)
        margin, plate = 3, 2
        shape = (n[0] + 6, n[1] + 6, n[2] + plate + 6)
        labels = np.zeros(shape, np.uint16)
        labels[3:3 + n[0], 3:3 + n[1], 3:3 + plate] = 2
        labels[3:3 + n[0], 3:3 + n[1], 3 + plate:3 + plate + n[2]] = 1
        top = 3 + plate + n[2]
        labels[3:3 + n[0], 3:3 + n[1], top - n[2]:top - int(depth)] = 3
        affine = np.eye(4)
        affine[:3, 3] = .5 - margin
        affine[2, 3] -= plate
        regions = [{'id': 1, 'material': 'soft_tissue', **numbers}, {'id': 2, 'material': 'bone'},
                   {'id': 3, 'material': 'vessel', 'fragmentationRelativeRate': r2, 'fragmentationKind': 7.}]
        material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                    'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64),
                    'piaValues': np.zeros((0, 64), np.int8), 'startEmptied': np.zeros(0, np.int64),
                    'startCells': np.zeros(0, np.int64), 'startMasks': np.zeros(0, np.uint64),
                    'startRemovedByLabel': {}}
        scene = native.Scene(labels, affine, regions, [tube_tool()], material, None)
    world = native.World(scene, hands(right=('tube', (6., 6., 16. + height)), parameters={'amplitude': amplitude}))
    steer(world, 'right', (0., 0., -5.), apply=apply)   # the command runs ahead: removal sets the advance
    removed, depth = [], []
    for _ in range(int(seconds * world.rate_hz)):
        world.tick()
        removed.append(world.cutting.hand('right')['removedSubSamples'])
        depth.append(16. - world.contact.hand('right')['position'][2])
    return world, np.array(removed), np.array(depth)


def test_ultrasonic_removal_follows_the_rate_law_per_kind_and_amplitude():
    voxel = 1. / 64
    for rate, amplitude in ((.5, .5), (1., .5), (.5, .25), (.3, .5), (.3, 1.)):
        world, removed, depth = ultrasonic_run(rate, amplitude=amplitude)
        expected = ULTRASONIC['ultrasonicBaseRateMm3PerSecond'] * amplitude * rate * 2.   # mm^3 over 2 s
        volume = removed.sum() * voxel
        ledger = world.cutting.ledger()
        print(f'[P2b CUSA] rate {rate} amplitude {amplitude}: removed {volume:.4f} mm^3 vs law {expected:.4f} '
              f'({removed.sum()} sub-samples, {len(removed)} ticks); tip advanced {depth[-1]:.3f} mm '
              f'(volume / face area {volume / (math.pi * 1.):.3f} mm)')
        # Never faster than the law; within one sub-sample per tick of it while the face's zone holds more than one
        # tick's capacity (above about 0.25 mm^3 per tick the 2 mm face's zone, not the rate, limits the removal).
        assert volume <= expected + voxel
        if expected / len(removed) <= .25:
            assert abs(volume - expected) <= len(removed) * voxel
        assert ledger['removedByKind'] == {3: removed.sum()} and ledger['removedByFlag']['suction'] == removed.sum()
        assert depth[-1] > .5 * volume / math.pi          # the tube advanced into the space it made
    # Halving the amplitude halves the removal.
    full = ultrasonic_run(.5, amplitude=.5)[1].sum()
    half = ultrasonic_run(.5, amplitude=.25)[1].sum()
    assert half / full == pytest.approx(.5, abs=2. / full * 40)


def test_ultrasonic_face_removes_nothing_without_drive_or_contact():
    assert ultrasonic_run(.5, apply=False)[1].sum() == 0
    world, removed, _ = ultrasonic_run(.5, height=3., seconds=.25)   # 3 mm above: no contact for 0.25 s
    assert removed.sum() == 0 and world.cutting.hand('right')['reason'] == 'NO_TISSUE_IN_CUTTING_REGION'


def test_a_rate_zero_kind_in_the_path_stops_the_tube():
    world, removed, depth = ultrasonic_run(1., seconds=4., second=(0., 1.))   # a spared layer 1 mm down
    ledger = world.cutting.ledger()
    print(f'[P2b CUSA spared] tip stopped at {depth[-1]:.3f} mm; removed by label {ledger["removedByLabel"]}')
    assert 3 not in ledger['removedByLabel'] and depth[-1] < 1.125 + .1   # the spared layer's first samples
    assert removed[-20:].sum() == 0 and world.cutting.hand('right')['reason'] == 'BELOW_CUTTING_LOAD'


# --- failure under a blunt tool ---------------------------------------------------------------------------------------

def probe(radius=1.):
    """A sphere-ended blunt probe touching the pose position."""
    return dict(id='probe', couplingForceCapN=.05, toolShape=dict(
        profileId='probe', parts=[dict(a0=[0, 0, -60], a1=[0, 0, 0], b0=[0, 0, -radius], b1=[0, 0, 0], radius=radius,
                                       role='working', form='probe-tip')],
        distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.))


def press(numbers, tear, ticks=60):
    """Press the blunt probe down into the soft block; the reaction at the first rupture of each kind (N) and the
    cells lacerated by puncture and by tear."""
    world = native.World(soft_block(numbers, tools=[probe()], tear=tear), hands(right=('probe', (8., 8., 10.6))))
    world.contact.set_parameters({'regionHalfMm': (10., 10., 10.)})
    steer(world, 'right', (0., 0., -3.))
    peak, first = 0., None
    for _ in range(ticks):
        world.tick()
        if first is None:
            peak = max(peak, float(np.linalg.norm(world.contact.hand('right')['softForceN'])))
            if world.cutting.ledger()['lacerated']:
                first = peak
    causes = list(world.cutting.ledger()['lacerated'].values())
    return world, first, sum(1 for c in causes if c & 4), sum(1 for c in causes if c & 8)


def test_puncture_and_tear_exist_and_are_monotonic_in_their_thresholds():
    """A blunt probe pressed into a 1 kPa block: the reaction at the first rupture rises with the puncture strength
    (and with the tear strain), and a lower threshold never fails less."""
    first, punctured = [], []
    for strength in (5e-5, 1e-4, 2e-4):
        world, f, p, _ = press({'punctureStrengthMPa': strength}, tear=0.)
        first.append(f)
        punctured.append(p)
        print(f'[P2b puncture] strength {strength * 1e3:.3f} kPa: first rupture at {f} N; {p} cells punctured')
    assert all(f is not None for f in first) and first == sorted(first) and first[0] < first[-1]
    first, torn = [], []
    for strain in (.15, .3, .6):
        world, f, _, t = press({}, tear=strain)
        first.append(f)
        torn.append(t)
        print(f'[P2b tear] tear strain {strain}: first rupture at {f} N; {t} cells torn; converged '
              f'{world.soft.report("brain")["converged"]}')
    assert all(f is not None for f in first) and first == sorted(first) and torn == sorted(torn, reverse=True)


# --- closing jaws --------------------------------------------------------------------------------------------------------

def test_closing_scissors_cut_what_lies_between_the_edges_under_the_grip():
    """The dural scissors lying flat with a 1 mm sheet between the open blades: closing the jaws (the aperture
    parameter) sweeps each edge through the sheet; the grip over the engaged edge cuts a sheet whose q_req it meets
    and leaves one it does not."""
    from resectionlab import surgical_tool_profiles as profiles
    shape = physics_world.tool_shape_input(profiles.PROFILE_INDEX['dural_scissors'], default_aperture=12.)
    tool = dict(id='scissors', gripForceCapN=1., toolShape=shape)
    q = [math.sqrt(.5), 0., math.sqrt(.5), 0.]   # local Z (tips) -> RAS +x, local X (opening) -> RAS +z, local Y -> RAS -y
    from scipy.spatial.transform import Rotation as R
    np.testing.assert_allclose(R.from_quat(q).as_matrix(), [[0, 0, 1], [0, -1, 0], [1, 0, 0]], atol=1e-12)
    out = {}
    for gc in (.1, 5.):
        scene = coupon_scene({'cuttingToughnessNPerMm': gc, 'wedgeResistanceMPa': 0.}, size=(20., 10., 1.), plate=0,
                             tools=[tool])
        start = hands(right=('scissors', (2., 5., .5), q))
        start['right']['parameters'] = {'jawOpeningMm': 12.}
        world = native.World(scene, start)
        world.tick()
        assert world.cutting.ledger()['removedByLabel'] == {}
        world.set_goal({'kind': 'apply', 'slot': 'right', 'parameters': {'jawOpeningMm': 0.}})
        world.tick()
        cut = world.cutting.hand('right')
        out[gc] = cut, world.cutting.ledger()['removedByLabel'].get(1, 0)
        print(f'[P2b scissors] Gc {gc} N/mm: removed {out[gc][1]} sub-samples; engaged {cut["edgeLengthMm"]:.2f} mm, '
              f'line load {cut["lineLoadNPerMm"]:.3f} N/mm vs required {cut["requiredNPerMm"]:.3f}; law {cut["law"]}, '
              f'reason {cut["reason"]}')
    assert out[.1][1] > 0 and out[.1][0]['law'] == 'sharpEdge'
    assert out[5.][1] == 0 and out[5.][0]['reason'] == 'BELOW_CUTTING_LOAD'


# --- the real starts (optional local data) -------------------------------------------------------------------------------

def _real(which):
    import test_physics_contact as tc
    engine, scene = tc._start(which)
    return tc, engine, scene


def _blade_pose(outward, t):
    """The scalpel's quaternion with its point toward -outward and its belly (local -X) leading along ``t``."""
    from scipy.spatial.transform import Rotation as R
    ex, ez = -t, -outward
    return R.from_matrix(np.column_stack([ex, np.cross(ez, ex), ez])).as_quat().tolist()


def _intact_strokes():
    tc, engine, scene = _real('intact')
    point, outward = tc._site()
    labels = {int(r['id']): physics_world.cutting_class(r) for r in engine.scene.regions}
    base = np.cross(outward, [0., 0., 1.])
    base /= np.linalg.norm(base)
    other = np.cross(outward, base)
    out = []
    for angle in (0., 60., 120.):
        world = tc._world(engine, scene)
        t = math.cos(math.radians(angle)) * base + math.sin(math.radians(angle)) * other
        q = _blade_pose(outward, t)
        world.set_goal({'kind': 'place', 'slot': 'right', 'pose': pose(point + 15. * outward, q)})
        world.tick()
        move(world, 'right', point + 6. * outward, speed=5., q=q)      # 1 mm into the bone if nothing stopped it
        loads = []
        for _ in range(100):
            world.tick()
            cut = world.cutting.hand('right')
            loads.append((cut['lineLoadNPerMm'], cut['requiredNPerMm'], cut['removedSubSamples']))
        p = np.asarray(world.contact.hand('right')['position'])
        depth = float(np.dot(p - point, outward))
        move(world, 'right', p + 10. * t, speed=2., q=q)
        for _ in range(200):
            world.tick()
            cut = world.cutting.hand('right')
            loads.append((cut['lineLoadNPerMm'], cut['requiredNPerMm'], cut['removedSubSamples']))
        removed = {labels[k]: v for k, v in world.cutting.ledger()['removedByLabel'].items()}
        pub = native.Publication()
        world.publish(pub, 1, True)
        walls = {f['name']: len(f['keys']) for f in pub.take()}.get('materialBoundaryV1', 0)
        out.append((angle, depth, removed, loads, walls))
    return out


def test_intact_start_off_plan_scalpel_strokes_never_touch_bone_and_follow_the_law():
    """Three scalp strokes away from the planned line on the intact start: the bone is never cut, and an edge removes
    material only where its line load reaches the material's q_req (the published wall rows are counted)."""
    for angle, depth, removed, loads, walls in _intact_strokes():
        q = max(l for l, _, _ in loads)
        need = max(r for _, r, _ in loads)
        print(f'[P2b intact] stroke at {angle:.0f} deg: point stopped {depth:.2f} mm above the site (scalp top ~13, '
              f'bone top ~7.2); max line load {q:.2f} N/mm vs scalp q_req {need:.2f}; removed {removed}; wall rows '
              f'{walls}; load {os.getloadavg()[0]:.2f}')
        assert 'bone' not in removed
        assert all(r == 0 or l >= n for l, n, r in loads)


@pytest.mark.xfail(strict=True, reason='scalp q_req 18.9 N/mm (dermis trouser-tear Gc 17 + 22.5 MPa x 0.086 mm) exceeds '
                                       'the scalpel point\'s 10 N cap over its ~1.3 mm engaged edge (7.3-8.0 N/mm)')
def test_intact_start_off_plan_scalp_incisions_cut_to_bone():
    for angle, depth, removed, loads, walls in _intact_strokes():
        assert removed.get('scalp', 0) > 0 and depth < 8.


def test_prepared_start_cusa_apply_follows_the_rate_law_and_publishes_the_cavity():
    tc, engine, scene = _real('prepared')
    point, outward = tc._site()
    world = tc._world(engine, scene)
    q = world.hands()[1]['quaternion']
    move(world, 'right', point + .3 * outward, speed=5., q=q)
    for _ in range(40):
        world.tick()
    entry = next(i for i in scene.instruments if i['id'] == 'cusa')
    numbers = entry['numbers']
    rates = {int(v['fragmentationKind']): v['fragmentationRelativeRate']
             for v in physics_world.cutting_properties(engine).values() if 'fragmentationKind' in v}
    world.set_goal({'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [float(v) for v in -4. * outward],
                    'apply': True})
    ticks, unconverged, pieces0 = 80, 0, world.soft.report('brain')['pieces']
    for _ in range(ticks):
        world.tick()
        unconverged += not world.soft.report('brain')['converged']
    ledger = world.cutting.ledger()
    voxel = 1. / 64
    used = sum(n * voxel / rates[k] for k, n in ledger['removedByKind'].items())
    capacity = numbers['ultrasonicBaseRateMm3PerSecond'] * numbers['defaultAmplitude'] * ticks / world.rate_hz
    pub = native.Publication()
    world.publish(pub, 1, False)
    fields = {f['name']: len(f['keys']) for f in pub.take()}
    tip = float(np.dot(np.asarray(world.contact.hand('right')['position']) - point, outward))
    print(f'[P2b CUSA real] capacity used {used:.3f} mm^3 vs base x amplitude x 2 s {capacity:.3f} mm^3 (kinds '
          f'{ledger["removedByKind"]}); fragmented {ledger["removedByFlag"]["suction"]} sub-samples, failure '
          f'{ledger["removedByFlag"]["blunt"]}; tip {tip:.2f} mm from the site; pieces {pieces0} -> '
          f'{world.soft.report("brain")["pieces"]}; unconverged ticks {unconverged}; fields {fields}')
    smallest = voxel / max(rates[k] for k in ledger['removedByKind'])
    assert abs(used - capacity) <= ticks * voxel / min(rates[k] for k in ledger['removedByKind'])
    assert used <= capacity + smallest
    assert fields.get('materialBoundaryV1', 0) > 0 and fields.get('removed', 0) > 0 and fields.get('injuryV1', 0) > 0
    assert world.soft.report('brain')['pieces'] != pieces0


def test_prepared_start_a_scalpel_separates_the_cortex():
    tc, engine, scene = _real('prepared')
    point, outward = tc._site()
    start = physics_world.hands_from_engine(engine)
    start['left'] = dict(start['left'], instrument='scalpel', inserted=False, active=False, parameters={})
    world = native.World(scene, start)
    for body, cells in physics_world.moved_body_cells(engine).items():
        for cell in cells:
            world.grid.set_owner(int(cell), body)
    t = np.cross(outward, [0., 0., 1.])
    t /= np.linalg.norm(t)
    q = _blade_pose(outward, t)
    world.set_goal({'kind': 'place', 'slot': 'left', 'pose': pose(point + 6. * outward, q)})
    world.tick()
    move(world, 'left', point - 3. * outward, speed=4., q=q)
    laws = {}
    for _ in range(100):
        world.tick()
        laws[world.cutting.hand('left')['law']] = laws.get(world.cutting.hand('left')['law'], 0) + 1
    move(world, 'left', np.asarray(world.contact.hand('left')['position']) + 8. * t, speed=2., q=q)
    for _ in range(160):
        world.tick()
        laws[world.cutting.hand('left')['law']] = laws.get(world.cutting.hand('left')['law'], 0) + 1
    ledger = world.cutting.ledger()
    classes = {int(r['id']): physics_world.cutting_class(r, set(physics_world.soft_input(engine)['regions'][0]['labels']))
               for r in engine.scene.regions}
    removed = {}
    for k, v in ledger['removedByLabel'].items():
        removed[classes[k]] = removed.get(classes[k], 0) + v
    print(f'[P2b cortex] scalpel incision 3 mm deep, 8 mm long: removed {removed}, by flag {ledger["removedByFlag"]}; '
          f'ticks by law {laws}')
    assert removed.get('brain', 0) > 0 and set(removed) <= {'brain', 'tumour'}


def test_real_start_tick_thread_runs_no_python_while_cutting():
    import threading
    tc, engine, scene = _real('prepared')
    point, outward = tc._site()
    world = tc._world(engine, scene)
    snapshot = world.snapshot()
    main = threading.get_ident()
    calls = []

    def hook(frame, event, arg):
        if threading.get_ident() != main:
            calls.append(event)

    threading.setprofile_all_threads(hook)
    try:
        with native.Runner(scene, physics_world.hands_from_engine(engine), 40., True, snapshot) as runner:
            runner.post({'command': 'setGoal', 'goal': {'kind': 'steer', 'slot': 'right', 'apply': True,
                                                        'velocityMmPerSecond': [float(v) for v in -4. * outward]}})
            deadline, revision, removed = time.monotonic() + 3., 0, 0
            while time.monotonic() < deadline:
                frame = runner.wait_frame(revision, .2)
                revision = frame['revision']
                removed += {h['slot']: h for h in frame['hands']}['right']['removedSubSamples']
            stats = runner.stats()
            thread_id = runner.tick_thread_id
    finally:
        threading.setprofile_all_threads(None)
        import sys
        sys.setprofile(None)
    assert calls == [] and stats['pythonEntries'] == 0
    assert thread_id not in {t.native_id for t in threading.enumerate()}
    assert removed > 0


@pytest.mark.skipif(os.environ.get('RESECTIONLAB_CUTTING_PERF') != '1', reason='set RESECTIONLAB_CUTTING_PERF=1')
def test_real_start_tick_times_while_cutting():
    tc, engine, scene = _real('prepared')
    point, outward = tc._site()
    world = tc._world(engine, scene)
    q = world.hands()[1]['quaternion']
    move(world, 'right', point + .3 * outward, speed=5., q=q)
    for _ in range(40):
        world.tick()
    world.set_goal({'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [float(v) for v in -2. * outward],
                    'apply': True})
    rows = {'CUSA cutting cortex (prepared start)': []}
    for _ in range(120):
        t0 = time.perf_counter()
        world.tick()
        rows['CUSA cutting cortex (prepared start)'].append(((time.perf_counter() - t0) * 1e3,
                                                             world.cutting.timing()['ms'], world.contact.timing()['ms']))
    tc2, engine2, scene2 = _real('intact')
    point2, outward2 = tc2._site()
    intact = tc2._world(engine2, scene2)
    t = np.cross(outward2, [0., 0., 1.])
    t /= np.linalg.norm(t)
    q2 = _blade_pose(outward2, t)
    intact.set_goal({'kind': 'place', 'slot': 'right', 'pose': pose(point2 + 15. * outward2, q2)})
    intact.tick()
    move(intact, 'right', point2 + 6. * outward2, speed=5., q=q2)
    rows['scalpel on scalp (intact start)'] = []
    for n in range(200):
        if n == 100:
            move(intact, 'right', np.asarray(intact.contact.hand('right')['position']) + 10. * t, speed=2., q=q2)
        t0 = time.perf_counter()
        intact.tick()
        rows['scalpel on scalp (intact start)'].append(((time.perf_counter() - t0) * 1e3,
                                                        intact.cutting.timing()['ms'], intact.contact.timing()['ms']))
    for name, values in rows.items():
        a = np.asarray(values[20:])
        print(f'[P2b timing] {name}: tick p50 {np.median(a[:, 0]):.2f} p95 {np.percentile(a[:, 0], 95):.2f} ms; cutting '
              f'p50 {np.median(a[:, 1]):.3f} p95 {np.percentile(a[:, 1], 95):.3f} ms; contact p50 {np.median(a[:, 2]):.2f} '
              f'ms; {len(a)} ticks; load {os.getloadavg()[0]:.2f}')
