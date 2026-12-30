"""Units P2b and P2b2 of the resident native physics world: material removal and separation from force, tool geometry
and material parameters (``Cutting`` in ``physics/cutting.hpp``).

The sharp edge is one energy balance on the swept cut area (P2b2): the hand's work equals the sum of (Gc + H t) dA, a
steady draw cuts to the depth where the force along the motion equals Gc x depth, an edge resting in an existing kerf
costs nothing, closing jaws obey the same balance on the grip. Generated coupons: the frozen B2 fixture under two
interpretations (the scalpel held as a scalpel and drawn along its plane at 30 and 45 degrees; the manifest's literal
wedge across the width) and two scalp toughness values (the blade-cutting default and the tearing-mode value), the
frozen B1 fixture (a retained bridge carries load, a severed one transmits nothing), the ultrasonic face's volume ledger,
puncture and tear thresholds, persistence and a source check that no rule names an instrument or a material. On the
real starts (optional local data): repeated off-plan scalp incisions on the intact start in three orientations, a
cortical incision and a CUSA apply on the prepared start, and the tick's cost while cutting. Gate statuses (PASS, FAIL,
NOT MEASURED) are printed per case. Expected values of B1 and B2 come from ``manifests/physics-reference-cases-v1.json``.
Skipped when the extension is not built.
"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
import threading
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
ACROSS = [math.sqrt(.5), math.sqrt(.5), 0., 0.]   # local X -> RAS +y, local Y -> RAS +x, local Z -> RAS -z (xyzw)
P = physics_world.CUTTING_PARAMETERS


def params(cls, **override):
    """The label numbers of a parameter class of the scene builder, with ``override`` replacing some."""
    out = {key: float(value) for key, (value, _) in P[cls].items()}
    out.update(override)
    return out


SCALP_TEARING = P['scalp']['cuttingToughnessNPerMm'][0], physics_world.CUTTING_MODE_ALTERNATIVES['scalp'][
    'cuttingToughnessNPerMm_tearingMode'][0]   # (blade-cutting default 2.79, tearing-mode 17) N/mm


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


def coupon_scene(numbers, *, size=(20, 10, 2), plate=2, margin=3, tools=(), soft=None, spacing=1., support=None, layers=False):
    """Label 1 (the coupon, ``numbers``) of ``size`` mm on label 2 (a rigid plate with no cutting parameters, ``plate``
    cells thick). RAS = (voxel + .5 - margin) * spacing: the coupon spans [0, size] mm, its top at z = size[2]. ``layers`` labels its lower
    half 3, the same material."""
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
    regions = [{'id': 1, 'material': 'soft_tissue', **numbers}, {'id': 2, 'material': 'bone', **(support or {})}]
    if layers:
        labels[margin:margin + n[0], margin:margin + n[1], margin + pz:margin + pz + n[2] // 2] = 3
        regions.append({**regions[0], 'id': 3})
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


def occupancy(world, shape, lo, hi, *, rest=False):
    """Retained sub-samples of the cell box [lo, hi) as a boolean array (4 per cell per axis, voxel axes i, j, k)."""
    i, j, k = np.meshgrid(*(np.arange(a, b) for a, b in zip(lo, hi)), indexing='ij')
    cells = ((i * shape[1] + j) * shape[2] + k).ravel()
    read = world.grid.rest_mask if rest else world.grid.mask
    masks = np.asarray(read(cells), np.uint64).reshape(i.shape)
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


# --- B2: a scalpel stroke on the bone coupon and the soft controls, two interpretations, two scalp toughness values --

K_DRIVE = 20.   # N/mm: the fixture driver's spring, stiff so that the stated normal force holds within a tick


def drive(world, slot, target):
    """Set the hand's command to ``target`` within this tick (a steer goal of the velocity that reaches it)."""
    h = world.hands()[0 if slot == 'left' else 1]
    v = (np.asarray(target, float) - np.asarray(h['commandPosition'])) * world.rate_hz
    n = float(np.linalg.norm(v))
    if n > 14.99:
        v *= 14.99 / n
    world.set_goal({'kind': 'steer', 'slot': slot, 'velocityMmPerSecond': [float(x) for x in v]})


def scalpel_entry(stiffness=K_DRIVE, cap=200., **numbers):
    from resectionlab import surgical_tool_profiles as profiles
    shape = physics_world.tool_shape_input(profiles.PROFILE_INDEX['scalpel'])
    return dict(id='scalpel', couplingStiffnessNPerMm=stiffness, couplingForceCapN=cap, toolShape=shape,
                edgeRadiusMm=.01, edgeIncludedAngleDeg=15., **numbers)   # B2's fixture wedge


def scalpel_pose(alpha, forward=(1., 0., 0.), outward=(0., 0., 1.)):
    """The scalpel's quaternion with its point bevel at ``alpha`` degrees to the surface (normal ``outward``), the
    belly leading along ``forward`` and the handle leaning forward (a drawn incision)."""
    from scipy.spatial.transform import Rotation as R
    forward, outward = np.asarray(forward, float), np.asarray(outward, float)
    base = R.from_matrix(np.column_stack([-forward, np.cross(-outward, -forward), -outward]))
    bevel = math.degrees(math.atan2(.55, 2.4))          # the point bevel's angle from the tool axis (T1 profile)
    tilt = R.from_rotvec(np.cross(outward, forward) * math.radians(90. - bevel - alpha))
    return (tilt * base).as_quat().tolist()


def b2_run(numbers, force, how, *, rate=1., length=20., contact_revision=1, solver_revision=1):
    """One B2 stroke: the normal force held constant (the command ``force / k`` below the tool each tick) while the
    command moves along the coupon at the declared slow rate. ``how``: 30 or 45 (the scalpel drawn along its plane at
    that angle to the surface) or 'wedge' (the manifest's literal 5 mm wedge across the width, its plane normal to the
    stroke)."""
    if how == 'wedge':
        tool, q = blade(edge=5., stiffness=K_DRIVE, cap=200.), ACROSS
        tool['id'] = 'scalpel'
    else:
        tool, q = scalpel_entry(), scalpel_pose(how)
    world = native.World(coupon_scene(numbers, tools=[tool]), hands(right=('scalpel', (1., 5., 2.6), q)))
    if solver_revision != 1 and world.soft is not None:
        world.set_solver_revision(solver_revision)
    if contact_revision == 4:
        world.set_contact_revision(4)
    x0, along, law = 1., [], 0.
    for i in range(int(length / rate * world.rate_hz)):
        p = np.asarray(world.contact.hand('right')['position'])
        drive(world, 'right', (x0 + rate * (i + 1) / world.rate_hz, 5., p[2] - force / K_DRIVE))
        world.tick()
        along.append(world.contact.hand('right')['forceN'][0])
    cut = world.cutting.hand('right')
    depth, through = column_depth(world, (20., 10., 2.))
    p = np.asarray(world.contact.hand('right')['position'])
    return dict(depth=depth, through=through, travel=float(p[0] - x0), along=float(np.median(along[len(along) // 2:])),
                work=cut['workTotalNmm'], area=cut['areaTotalMm2'], world=world)


B2_FORCES = (.1, .5, 1., 2., 5.)


def test_b2_two_interpretations_two_scalp_toughness_values(contact_revision=1, solver_revision=1):
    """B2 as frozen, read with the real instrument (a: the scalpel drawn along its plane at 30 and 45 degrees) and
    literally (b: the 5 mm wedge across the width). The bone coupon (Gc 3.4 N/mm, cranial hardness 413 MPa) is never
    cut through; the soft controls are reported per force for the blade-cutting (2.79) and tearing-mode (17 N/mm)
    scalp toughness, with the gate status of the 5 N control and, on a FAIL, the force the law would need."""
    case = CASES['B2']
    assert set(B2_FORCES) == {float(f) for f in re.findall(r'\d+\.?\d*', case['loading']['force'].split('force of')[1])}
    classes = [('bone', params('bone')), ('brain', params('brain'))] + [
        (f'scalp Gc {gc:g}', params('scalp', cuttingToughnessNPerMm=gc)) for gc in SCALP_TEARING]
    table = {}
    for how in (30, 45, 'wedge'):
        for name, numbers in classes:
            forces = B2_FORCES if name != 'brain' else (.1, 5.)
            for f in forces:
                r = b2_run(numbers, f, how, contact_revision=contact_revision, solver_revision=solver_revision)
                table[how, name, f] = r
                print(f'[P2b2 B2 {how}] {name:12s} {f:4.1f} N: kerf {r["depth"]:.2f} mm through {r["through"]}; '
                      f'travel {r["travel"]:.1f} mm, force along the stroke {r["along"]:.2f} N; law work '
                      f'{r["work"]:.2f} N mm over {r["area"]:.2f} mm^2')
            if name != 'bone' and name != 'brain':
                five = table[how, name, 5.]
                status = 'PASS' if five['through'] else 'FAIL'
                need = ''
                if not five['through']:
                    gc = numbers['cuttingToughnessNPerMm']
                    need = (f'; through needs about {gc * (5. + 2 * .25):.1f} N (Gc x the wedge outline across 5.5 mm)'
                            if how == 'wedge' else
                            f'; through needs about {5. * 2. / max(five["depth"], .25):.1f} N (depth scales with the '
                            f'normal force)')
                print(f'[P2b2 B2 gate] {how} {name}: soft control through at 5 N {status}{need}')
        bone = [table[how, 'bone', f]['through'] for f in B2_FORCES]
        print(f'[P2b2 B2 gate] {how} bone: no through-cut at any force {"PASS" if not any(bone) else "FAIL"}; '
              f'kerf {[table[how, "bone", f]["depth"] for f in B2_FORCES]} mm')
        assert not any(bone)
        if how != 'wedge':   # dragged across its own plane the literal wedge plows: the contact family lifts it out
            assert table[how, 'brain', 5.]['through']
        for name, _ in classes[2:]:   # the law's outcome is monotonic in the force
            depths = [table[how, name, f]['depth'] for f in B2_FORCES]
            assert depths == sorted(depths)


@pytest.mark.parametrize('force', B2_FORCES)
def test_b2_fixed_coupon_under_a_deformable_layer(force):
    """A second 20 x 10 x 2 block, tied A3 tissue, overlies the fixed B2 bone. The blade can spend
    the work of opening the layer only on that layer. As in the original draw, contact is frictionless."""
    soft = {'regions': [dict(name='scalp', labels=[1], youngPa=[22.5e6], poissonRatio=.45, prony=[],
                             cellsPerElement=2, tiedLabels=[2], tiedPenaltyRatio=100., tensileTearStrain=.183)]}
    scene = coupon_scene(params('scalp'), soft=soft, support=params('bone'), tools=[scalpel_entry()])
    world = native.World(scene, hands(right=('scalpel', (0., 5., 2.6), scalpel_pose(45))))
    for i in range(int(20 * world.rate_hz)):
        p = world.contact.hand('right')['position']
        drive(world, 'right', ((i + 1) / world.rate_hz, 5., p[2] - force / K_DRIVE))
        world.tick()
    retained = occupancy(world, (26, 16, 10), (3, 3, 3), (23, 13, 5))
    assert retained.any(axis=2).all()
    assert world.cutting.ledger()['removedByLabel'].get(2, 0) == 0
    if force == 5.:
        assert world.cutting.ledger()['removedByLabel'].get(1, 0) > 0


def test_draw_on_deformed_sheet_replays_every_tick_with_the_original_edge_search(monkeypatch):
    soft = {'regions': [dict(name='scalp', labels=[1], youngPa=[22.5e6], poissonRatio=.45, prony=[],
                             cellsPerElement=2, tiedLabels=[2], tiedPenaltyRatio=100., tensileTearStrain=.183)]}
    scene = coupon_scene(params('scalp'), soft=soft, support=params('bone'), tools=[scalpel_entry()])

    def run(paths, workers=1):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        world = native.World(scene, hands(right=('scalpel', (3., 5., 2.6), scalpel_pose(45))))
        world.soft.set_parameters({'workers': workers, 'permuteTasks': workers > 1})
        states = []
        for i in range(80):
            p = world.contact.hand('right')['position']
            drive(world, 'right', (3. + .05*i, 5., p[2] - 5. / K_DRIVE))
            world.tick()
            states.append(world.digest())
        assert world.cutting.ledger()['removedByLabel'].get(1, 0) > 0
        return states

    expected = run('cutting-serial-gather,soft-repeat-ranges,cutting-full-strain-views')
    assert run('', 4) == run('cutting-fine-buckets') == expected


def test_b2_outcome_flips_only_through_the_material_parameters():
    """The same geometry and stroke: the bone coupon with the brain's numbers cuts through, the brain coupon with the
    bone's does not."""
    assert b2_run(params('brain'), 1., 45)['through']
    assert not b2_run(params('bone'), 1., 45)['through']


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
    labels[o:o + n(14), o:o + n(2), o:o + n(2)] = 1
    labels[o:o + n(14), o + n(4):o + n(6), o:o + n(2)] = 1
    # Rigid grips. Only the two gauge lengths belong to the Hex8 region.
    labels[o:o + n(2), o:o + n(6), o:o + n(2)] = 2
    labels[o + n(12):o + n(14), o:o + n(6), o:o + n(2)] = 2
    affine = np.eye(4) * spacing
    affine[3, 3] = 1.
    affine[:3, 3] = (.5 - margin) * spacing
    regions = [{'id': 1, 'material': 'soft_tissue', 'cuttingToughnessNPerMm': .1, 'wedgeResistanceMPa': 0.},
               {'id': 2, 'material': 'bone'}]
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
                'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
                'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
    soft = {'regions': [{'name': 'strip', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': .495,
                         'prony': [], 'cellsPerElement': 1, 'slidingLabels': [],
                         'tensileTearStrain': 0.}]}
    tool = blade(edge=3., radius=.2, cap=10.)
    return native.Scene(labels, affine, regions, [tool], material, soft)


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


def test_b1_retained_bridge_carries_load_and_severed_attachment_transmits_nothing(contact_revision=1, solver_revision=1):
    case = CASES['B1']
    E = case['material']['E_Pa']
    ref = case['reference']['values']
    limit = case['tolerance']['severed_transmission_percent_max'] / 100.
    world = native.World(b1_scene(E), hands(right=('blade', (7., 1., 30.), ACROSS)))
    if solver_revision != 1 and world.soft is not None:
        world.set_solver_revision(solver_revision)
    if contact_revision == 4:
        world.set_contact_revision(4)
    world.contact.set_parameters({'autoRegion': False})
    world.soft.set_parameters({'maxElements': 20000})
    world.soft.declare('strip', (7., 3., 1.), (8., 4., 2.))
    # The blocks hold the bridges' end faces along the axis (free lateral contraction at the clamps), each face's
    # mid-plane line vertically (no sag, the contraction stays symmetric) and one point of it laterally.
    stretch = 10. * .02
    for row, x, u in ((1, 2., 0.), (2, 12., stretch)):
        world.soft.set_dirichlet('strip', row, (x, 3., 1.), (.01, 3.5, 1.5), (u, 0., 0.), 1)
        world.soft.set_dirichlet('strip', row + 2, (x, 3., 1.), (.01, 3.5, .01), (0., 0., 0.), 4)
        for offset, y in [(4, 1.), (6, 5.)]:
            world.soft.set_dirichlet('strip', row + offset, (x, y, 1.), (.01, .01, .01), (0., 0., 0.), 2)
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
    error = before / ref['F_pre_cut_two_bridges_N'] - 1
    print(f'[P2b2 B1 gate] analytic error of the pre-cut force {error:+.2%} (limit 1 %): '
          f'{"PASS" if abs(error) <= .01 else "FAIL"}; retained bridge {after_one / ref["F_after_bridge1_cut_N"] - 1:+.2%}; '
          f'severed transmission {abs(after_two) / before:.4%} (limit {limit:.0%}): '
          f'{"PASS" if abs(after_two) / before <= limit else "FAIL"}')
    assert one > 0 and two > 0
    allowed = case['tolerance']['retained_bridge_load_error_percent_max'] / 100.
    assert after_one == pytest.approx(ref['F_after_bridge1_cut_N'], rel=allowed)
    assert abs(after_two) / before <= limit
    assert abs(error) <= allowed
    assert world.soft.report('strip')['converged']


def _strip_pass(name, x=18., *, revision=1, thin=False, end=-1., cap=None, blunt=False, toughness=.1):
    """Straight transverse press on a supported strip. Keep B1's fracture cost and aperture."""
    from test_physics_gravity import _adhesive

    law = dict(name=name, labels=[1], youngPa=[physics_world.LAYER_PARAMETERS[name]['youngPa'][0]],
               poissonRatio=.45, cellsPerElement=1, tiedLabels=[2], **_adhesive(name))
    numbers = dict(cuttingToughnessNPerMm=toughness, wedgeResistanceMPa=0.)
    failure = {}
    tool = blade(edge=5.)
    if revision != 1:
        tool['bladeRevision'] = revision
    if thin:
        # The thin blade and backing surface declared by the scene builder.
        profile = physics_world.BLADE_2
        tool.update(boneSurfaceRevision=2, edgeIncludedAngleDeg=physics_world.BLADE_WEDGE['edgeIncludedAngleDeg'][0],
                    couplingStiffnessNPerMm=profile['couplingStiffnessNPerMm'][0],
                    couplingForceCapN=profile['couplingForceCapN'][0])
        tool['toolShape']['parts'][0]['radius'] = profile['radiusMm'][0]
        if name == 'scalp':
            layer = physics_world.SCALP_LAW_2
            law.update(youngPa=[layer['youngPa'][0]], tensileTearStrain=layer['tensileTearStrain'][0])
            failure = dict(failureRevision=8)
            numbers.update(necksTear=1., outsideBone=1.)
    if cap is not None:
        tool['couplingForceCapN'] = cap
    if blunt:
        tool['toolShape']['parts'][0]['form'] = 'probe-tip'
        tool.pop('bladeRevision', None)
        numbers['bluntRevision'] = 2.
    scene = coupon_scene(numbers, size=(22, 4, 1), tools=[tool], soft=dict(regions=[law], **failure))
    w = native.World(scene, hands(right=('blade', (x, 2., 3.), ACROSS)))
    w.contact.set_parameters({'autoRegion': False})
    w.soft.declare(name, (12., 2., .5), (9., 2., 1.))
    w.tick()
    shape = np.asarray(scene.labels).shape
    assert occupancy(w, shape, (3, 3, 5), (25, 7, 6)).all()
    for z, speed, ticks in ((end, 1., 180), (25., 15., 80)):
        move(w, 'right', (x, 2., z), speed=speed, q=ACROSS)
        for _ in range(ticks):
            w.tick()
    assert not w.contact.hand('right')['contact']
    return w, shape


def _strip_parts(w, shape):
    from scipy.ndimage import label

    parts, count = label(occupancy(w, shape, (3, 3, 5), (25, 7, 6)))
    return count, bool(parts[0, 8, 2] != parts[-1, 8, 2])


@pytest.mark.parametrize('name', ['scalp', 'dura'])
def test_fresh_cut_releases_only_the_cut_lip_for_peeling(name):
    """The original undeclared strip and three springs, without a tray clamp or slip limit."""
    w, shape = _strip_pass(name)
    cut = w.grid.removed_sub_samples
    assert cut > 0 and w.cutting.ledger()['removedByLabel'] == {1: cut}
    assert _strip_parts(w, shape) == (2, True)
    _peel_strip(w, shape, name, cut)


def _peel_strip(w, shape, name, cut):
    strip = np.arange(np.prod(shape)).reshape(shape)[3:25, 3:7, 5]
    # The uncut end of the strip remains continuous to the fixed bed. Pull only the near lip.
    lip = np.array([[17., y, .5] for y in (.5, 2., 3.5)])
    root = np.array([[3., 2., .5], [19., 2., .5]])
    peak = 0.
    for j in range(1, 113):
        a = np.deg2rad(min(110., j * 1.25))
        delta = 14. * np.array([np.cos(a) - 1., 0., np.sin(a)])
        for i, point in enumerate(lip):
            w.soft.set_hold(name, 800 + i, point, point + delta, .1)
        w.tick()
        r = w.soft.report(name)
        assert r['converged'] and not r['fallback']
        peak = max(peak, sum(np.linalg.norm(v) for v in r['holds'].values()))
    ref = w.soft.deformed(name, root)
    folded = w.soft.deformed(name, lip)[1] - ref[0]
    angle = np.rad2deg(np.arctan2(folded[2], folded[0]))
    assert np.linalg.norm(ref[0] - root[0]) < 1. and np.linalg.norm(ref[1] - root[1]) < 1.e-6
    assert angle > 90. and w.soft.tie_released(name, int(strip[15, 2]))
    assert not w.soft.tie_released(name, int(strip[19, 2]))
    for i in range(len(lip)):
        w.soft.remove(name, 800 + i)
    for _ in range(40):
        w.tick()
    error = np.linalg.norm(w.soft.deformed(name, lip)[1] - lip[1])
    print(f'{name} fresh lip, cut {cut}, {peak:.3f} N peak, angle {angle:.2f} degrees, released error {error:.4f} mm')
    assert error < .1 and w.soft.tie_released(name, int(strip[15, 2]))
    assert w.grid.removed_sub_samples == cut


def test_blade_3_is_a_recorded_opt_in(monkeypatch):
    from types import SimpleNamespace

    from resectionlab import surgical_tool_profiles as profiles

    profile = dict(operativeToolProfileV1=profiles.PROFILE_INDEX['scalpel'], jawOpeningMm=0.)
    engine = SimpleNamespace(_operative=True, parameters=lambda _: profile)
    states = []
    for revision in (None, 2, 3):
        if revision is None:
            monkeypatch.delenv('RESECTIONLAB_NATIVE_BLADE', raising=False)
        else:
            monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE', str(revision))
        tool = physics_world._instrument_input(engine, 'scalpel', {'effect': 'incise'})
        assert tool.get('bladeRevision') == revision
        w = native.World(coupon_scene(GC1, tools=[tool]), hands(left=('scalpel', (6., 4., 7.))))
        states.append(w.digest())
    assert len(set(states)) == 3
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BLADE', '4')
    with pytest.raises(ValueError, match='RESECTIONLAB_NATIVE_BLADE'):
        physics_world._instrument_input(engine, 'scalpel', {'effect': 'incise'})


@pytest.mark.parametrize('thin', [False, True])
@pytest.mark.parametrize('name', ['scalp', 'dura'])
@pytest.mark.parametrize('offset', [0., -.125, .125, -.25, .25, -.5, .5, -1., 1.])
def test_blade_3_separates_a_supported_strip_at_each_grid_phase(name, offset, thin):
    w, shape = _strip_pass(name, 18. + offset, revision=3, thin=thin)
    cut = w.grid.removed_sub_samples
    assert _strip_parts(w, shape) == (2, True)
    assert cut > 0 and w.cutting.ledger()['removedByFlag']['sharpEdge'] == cut
    assert w.cutting.ledger()['removedByLabel'] == {1: cut}
    if thin and not offset:
        _peel_strip(w, shape, name, cut)


@pytest.mark.parametrize('name', ['scalp', 'dura'])
@pytest.mark.parametrize('control', [dict(end=.75), dict(end=.45), dict(cap=.01), dict(cap=.39),
                                     dict(blunt=True), dict(toughness=50.)])
def test_blade_3_respects_depth_load_and_blunt_contact(name, control):
    # Ideal 4 mm engagement at 0.1 N/mm requires 0.4 N. Shallow entry can score the surface.
    w, shape = _strip_pass(name, revision=3, thin=True, **control)
    assert _strip_parts(w, shape) == (1, False)
    if 'end' in control:
        assert w.grid.removed_sub_samples > 0
        assert occupancy(w, shape, (3, 3, 5), (25, 7, 6))[:, :, 0].all()
    else:
        assert w.grid.removed_sub_samples == 0


@pytest.mark.parametrize('name', ['scalp', 'dura'])
def test_blade_3_parts_the_strip_just_above_the_required_load(name):
    w, shape = _strip_pass(name, revision=3, thin=True, cap=.41)
    assert _strip_parts(w, shape) == (2, True)


@pytest.mark.parametrize('stiffness, z, speed', [(20., 6.4, 15.), (20., 6.45, 15.), (2., 6.35, 12.)])
def test_blade_3_does_not_charge_the_same_cut_after_a_stop(stiffness, z, speed):
    tool = dict(blade(edge=4., stiffness=stiffness, cap=10. * stiffness), bladeRevision=3)
    w = native.World(coupon_scene(GC1, size=(20, 10, 6), tools=[tool]), hands(left=('blade', (6., 4., z))))
    move(w, 'left', (6., 4., z - 3.), speed)
    for _ in range(round(3. * w.rate_hz / speed)):
        w.tick()
    # Unit toughness, rounded edge. At equilibrium the spring holds about 4.5 N.
    assert abs(w.contact.hand('left')['forceN'][2]) == pytest.approx(4.5, rel=.1)
    paid = w.cutting.hand('left')['areaTotalMm2']
    cut = w.grid.removed_sub_samples
    assert paid > 0 and cut > 0
    for _ in range(8):
        w.tick()
    assert w.cutting.hand('left')['areaTotalMm2'] == pytest.approx(paid, abs=1.e-8)
    assert w.grid.removed_sub_samples == cut


# --- the sharp-edge law: energy bookkeeping, draw depth, an edge resting in a kerf, below the required load -----------

def inclined(alpha, *, length=6., radius=.25, stiffness=K_DRIVE, cap=200.):
    """A rigid straight edge from its point (the pose) rising toward local +X at ``alpha`` degrees to the local X axis,
    in the blade plane local X/Z, behind a thin shaft: drawn along +x with DOWN, its lower side leads."""
    a = math.radians(alpha)
    top = [length * math.cos(a), 0., -length * math.sin(a)]
    return dict(id='blade', couplingStiffnessNPerMm=stiffness, couplingForceCapN=cap, edgeRadiusMm=.01,
                toolShape=dict(profileId='blade', parts=[
                    dict(a0=[0, 0, 0], a1=[0, 0, 0], b0=top, b1=[0, 0, 0], radius=radius, role='working',
                         form='blade-point'),
                    dict(a0=[top[0], 0, -40], a1=[0, 0, 0], b0=[top[0], 0, top[2] - 1.], b1=[0, 0, 0], radius=.3,
                         role='shaft', form='shaft')], distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.))


GC1 = {'cuttingToughnessNPerMm': 1., 'wedgeResistanceMPa': 0.}


def driven(numbers, tool, path, ticks, *, top=6., start=(2., 5., 6.4), world=None, spacing=.5):
    """Drive the tool by ``path(i, position) -> command`` on a static coupon (30 x 10 x ``top`` mm); per tick the tool's
    position, the hand's force and the edge law's running work and area."""
    if world is None:
        scene = coupon_scene(numbers, size=(30., 10., top), tools=[tool], spacing=spacing)
        world = native.World(scene, hands(right=('blade', start)))
    rows = []
    for i in range(ticks):
        drive(world, 'right', path(i, np.asarray(world.contact.hand('right')['position'])))
        world.tick()
        c, cut = world.contact.hand('right'), world.cutting.hand('right')
        rows.append((np.asarray(c['position']), np.asarray(c['forceN']), cut['workTotalNmm'], cut['areaTotalMm2']))
    return world, rows


def hand_work(rows, i0, i1):
    """The hand's work on the tool from tick i0 to i1 (the spring force varies linearly over a tick: trapezoid)."""
    return float(sum(np.dot(.5 * (rows[i][1] + rows[i - 1][1]), rows[i][0] - rows[i - 1][0]) for i in range(i0 + 1, i1 + 1)))


def test_hand_work_equals_the_cut_areas_cost_for_push_draw_and_combined_moves():
    """The hand's work equals sum (Gc + H t) dA within 3 %: a push straight into the edge, a draw at 30 and 45 degrees
    under a constant normal force, a combined (diagonal) move, and a push into a material with a hardness."""
    cases = {
        'push': (GC1, blade(edge=4., stiffness=K_DRIVE, cap=200.), lambda i, p: (6., 4., 6.4 - (i + 1) / 40.), 160,
                 (6., 4., 6.4)),
        'draw 30': (GC1, inclined(30.), lambda i, p: (2. + (i + 1) / 40., 5., p[2] - 2. / K_DRIVE), 400, (2., 5., 6.4)),
        'draw 45': (GC1, inclined(45.), lambda i, p: (2. + (i + 1) / 40., 5., p[2] - 2. / K_DRIVE), 400, (2., 5., 6.4)),
        'combined': (GC1, inclined(30.), lambda i, p: (2. + (i + 1) / 40., 5., 6.4 - .5 * (i + 1) / 40.), 320,
                     (2., 5., 6.4)),
        'hardness': ({'cuttingToughnessNPerMm': .5, 'wedgeResistanceMPa': 20.}, blade(edge=4., stiffness=K_DRIVE,
                     cap=200.), lambda i, p: (6., 4., 6.4 - (i + 1) / 40.), 160, (6., 4., 6.4)),
    }
    for name, (numbers, tool, path, ticks, start) in cases.items():
        world, rows = driven(numbers, tool, path, ticks, start=start)
        i0 = next(i for i, r in enumerate(rows) if r[2] > 0.)
        i1 = len(rows) - 1
        hand, law = hand_work(rows, i0, i1), rows[i1][2] - rows[i0][2]
        print(f'[P2b2 work] {name}: hand {hand:.4f} N mm, sum (Gc + H t) dA {law:.4f} N mm ({hand / law - 1:+.2%}); '
              f'area {rows[i1][3] - rows[i0][3]:.3f} mm^2; wedge {world.cutting.hand("right")["wedgeMm"]:.4f} mm')
        assert law > 0. and hand == pytest.approx(law, rel=.03)


def test_a_steady_draw_cuts_to_the_depth_where_the_force_along_it_equals_gc_times_depth():
    """An inclined edge drawn at 1 mm/s under a constant normal force: the force along the stroke equals Gc x depth
    within 5 % (soft class, H = 0; depth from the edge's lowest point to the surface); the force is smooth."""
    for alpha in (30., 45.):
        for gc in (.5, 1.):
            world, rows = driven({'cuttingToughnessNPerMm': gc, 'wedgeResistanceMPa': 0.}, inclined(alpha),
                                 lambda i, p: (2. + (i + 1) / 40., 5., p[2] - 2. * gc / K_DRIVE), 480, spacing=.25)
            steady = rows[240:]
            depth = np.array([6. - (p[2] - .25) for p, *_ in steady])
            along = np.array([F[0] for _, F, *_ in steady])
            print(f'[P2b2 draw] {alpha:.0f} deg Gc {gc}: depth {depth.mean():.3f} mm (sd {depth.std():.3f}); force along '
                  f'{along.mean():.3f} N (peak to peak {np.ptp(along):.3f} N); F / (Gc depth) '
                  f'{along.mean() / (gc * depth.mean()):.3f}')
            assert along.mean() == pytest.approx(gc * depth.mean(), rel=.05)
            assert np.ptp(along) < .1 * along.mean()


def test_an_edge_resting_in_an_existing_kerf_costs_nothing():
    """Two passes along one line: the second, pressed harder, needs Gc x (its depth - the first pass's depth) along the
    stroke; the edge above the first kerf merely rests in it."""
    gc = 1.
    world, first = driven(GC1, inclined(45.), lambda i, p: (2. + (i + 1) / 40., 5., p[2] - .8 / K_DRIVE), 480,
                          spacing=.25)
    h1 = float(np.mean([6. - (p[2] - .25) for p, *_ in first[240:]]))
    for _ in range(200):   # back above the start, clear of the coupon
        drive(world, 'right', (2., 5., 9.))
        world.tick()
    assert world.contact.hand('right')['position'][2] > 8.
    world, second = driven(GC1, inclined(45.), lambda i, p: (2. + (i + 1) / 40., 5., p[2] - 1.6 / K_DRIVE), 480,
                           world=world)
    # While the second edge's whole leading outline lies behind the first pass's end (its tip below x = 11 mm).
    h2 = float(np.mean([6. - (p[2] - .25) for p, *_ in second[240:360]]))
    along = float(np.mean([F[0] for _, F, *_ in second[240:360]]))
    print(f'[P2b2 kerf] first pass {h1:.3f} mm, second {h2:.3f} mm; force along {along:.3f} N vs Gc (h2 - h1) '
          f'{gc * (h2 - h1):.3f} N (Gc h2 {gc * h2:.3f} N)')
    # The first kerf's floor stands up to a sub-sample plus the contact tolerance above its edge's lowest point.
    assert h2 > h1 + .2 and along < gc * (h2 - .5 * h1)
    assert along == pytest.approx(gc * (h2 - h1), rel=.1, abs=gc * (.0625 + .05))


def push_cut(numbers, *, edge=4., cap=20., depth=4., thickness=6., rate=1., stiffness=.4):
    """Press the blade straight down into a static coupon at ``rate`` mm/s (the command steered down); per tick the
    coupling force, the tool's position and the engaged edge length."""
    scene = coupon_scene(numbers, size=(12., 8., thickness), tools=[blade(edge=edge, cap=cap, stiffness=stiffness)])
    world = native.World(scene, hands(right=('blade', (6., 4., thickness + .5))))
    steer(world, 'right', (0., 0., -rate))
    rows = []
    lead = 15.
    for _ in range(int((depth + .5 + lead) / rate * world.rate_hz)):
        world.tick()
        c, cut = world.contact.hand('right'), world.cutting.hand('right')
        rows.append((np.asarray(c['position']), np.asarray(c['forceN']), cut['edgeLengthMm'], cut['removedSubSamples']))
    return world, rows


def test_a_cut_through_two_labels_reports_both_and_they_add_up_to_the_hands_total():
    scene = coupon_scene({'cuttingToughnessNPerMm': .1, 'wedgeResistanceMPa': 0.}, size=(12., 8., 2.), tools=[blade()], layers=True)
    world = native.World(scene, hands(right=('blade', (6., 4., 2.5))))
    steer(world, 'right', (0., 0., -1.))
    total, by_label = 0, {}
    for _ in range(100):
        for row in world.tick()['outcomes']:
            split = row.get('removedByLabel', {})
            assert sum(split.values()) == row['removedSubSamples'] == world.cutting.hand('right')['removedSubSamples']
            total += row['removedSubSamples']
            for label, n in split.items():
                by_label[label] = by_label.get(label, 0) + n
    assert set(by_label) == {1, 3} and min(by_label.values()) > 0
    assert sum(by_label.values()) == total == world.grid.removed_sub_samples


def test_a_push_needs_gc_times_the_edge_outline_and_doubling_gc_doubles_it():
    """A straight push: the force is Gc x the edge's leading outline (its length plus its two rounded ends, 2 r)."""
    results = {}
    for edge in (2., 4.):
        for gc in (.5, 1.):
            world, rows = push_cut({'cuttingToughnessNPerMm': gc, 'wedgeResistanceMPa': 0.}, edge=edge)
            z = np.array([p[2] for p, *_ in rows])
            f = np.array([-F[2] for _, F, *_ in rows])
            cutting = (z < 5.5) & (z > 2.5)
            force = float(np.median(f[cutting]))
            results[edge, gc] = force
            print(f'[P2b2 push] edge {edge} mm Gc {gc}: force {force:.3f} N vs Gc (L + 2 r) {gc * (edge + .5):.3f} N '
                  f'(peak to peak {np.ptp(f[cutting]):.3f} N)')
            assert force == pytest.approx(gc * (edge + .5), rel=.05)
    assert results[4., 1.] / results[4., .5] == pytest.approx(2., rel=.02)


def test_an_edge_below_the_required_load_stops_on_static_material_and_clears_nothing():
    numbers = {'cuttingToughnessNPerMm': 5., 'wedgeResistanceMPa': 0.}   # 5 N/mm over ~4.5 mm: above the 10 N cap
    world, rows = push_cut(numbers, cap=10., stiffness=2.)
    assert world.cutting.ledger()['removedByLabel'] == {}
    c = world.contact.hand('right')
    assert c['limited'] and c['deepestStiffMm'] <= .1 and c['position'][2] > 6. + .25 - .1
    assert world.cutting.hand('right')['reason'] == 'BELOW_CUTTING_LOAD'


def soft_block(numbers, young=1000., *, size=(16, 16, 10), tools=(), tear=.34):
    """Label 1, a soft region 'brain' of ``young`` Pa, ``size`` 1 mm cells on label 2 (a rigid plate)."""
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': .495,
                         'prony': [], 'cellsPerElement': 2, 'slidingLabels': [2], 'tensileTearStrain': float(tear)}]}
    return coupon_scene(numbers, size=size, tools=list(tools), soft=soft)


def test_oblique_cut_cache_survives_cover_changes_grid_edits_and_restore(monkeypatch):
    """Move a probe across a previously cut strip, then change masks beside the cut and double back."""
    def run(paths, workers):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        shape = dict(profileId='sphere', distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.,
                     parts=[dict(a0=[0., 0., -60.], a1=[0., 0., 0.], b0=[0., 0., -1.], b1=[0., 0., 0.],
                                 radius=1., role='working', form='probe-tip')])
        soft = {'regions': [{'name': 'scalp', 'labels': [1], 'youngPa': [4.4e6], 'poissonRatio': .45,
                             'prony': [], 'cellsPerElement': 2, 'slidingLabels': [], 'tensileTearStrain': .26}]}
        scene = coupon_scene(dict(cuttingToughnessNPerMm=2.79, wedgeResistanceMPa=0., necksTear=2.),
                             size=(36, 8, 4), margin=4, soft=soft, tools=[dict(id='probe', toolShape=shape)])
        w = native.World(scene, hands(('probe', (8., 4., 7.))))
        w.soft.set_parameters(dict(workers=workers, permuteTasks=workers > 1))
        w.contact.set_parameters(dict(regionHalfMm=(7., 7., 7.), recentreMm=1.5))
        cell = lambda i, j, k: int(np.ravel_multi_index((i+4, j+4, k+6), scene.labels.shape))
        row = [cell(12+j//2, j, k) for j in range(8) for k in range(4) if j != 4 or k != 2]
        w.external_cut(row, np.full(len(row), np.iinfo(np.uint64).max, np.uint64))
        w.soft.set_dirichlet('scalp', 1, (14., 4., 2.), (1., 6., 3.), (.025, 0., 0.))
        move(w, 'right', (25., 4., 7.))
        out, changes = [], 0
        for tick in range(76):
            if tick == 16:
                saved = w.snapshot()
            if tick == 22:
                w.external_cut([cell(14, 4, 2)], np.array([0x0FF00FF00FF00FF0], np.uint64))
            if tick == 30:
                w.grid.set_owner(cell(15, 4, 2), 17)
            if tick == 34:
                w.grid.set_journal_limit(1)
                w.grid.set_owner(cell(15, 4, 2), 0)
                w.external_cut([cell(11, 2, 3), cell(11, 3, 3)], np.array([1, 2], np.uint64))
            if tick == 40:
                w.restore(saved)
                move(w, 'right', (6., 4., 7.))
            w.tick()
            report = w.soft.report('scalp')
            changes += report['topologyChanged']
            assert report['converged']
            out.append((w.digest(), w.grid.removed_sub_samples, report['elements']))
        assert changes >= 3
        return out

    expected = run('soft-rebuild-necks', 1)
    assert run('soft-scalar-neck-faces', 2) == expected
    assert run('', 4) == expected


def pulled_bar(law, slant, thread, at=(8., 2., 2.)):
    """A 16 x 4 x 4 mm bar cut across at ``slant`` degrees but for a square thread ``thread`` mm wide in its middle, one end held and the
    other drawn off along the bar. The stretch (mm) at which nothing joins the ends any more, or None by 1.6 mm (a tenth)."""
    from scipy import ndimage
    size, margin = (16, 4, 4), 4
    soft = {'regions': [{'name': 'scalp', 'labels': [1], 'youngPa': [4.4e6], 'poissonRatio': .45, 'prony': [], 'cellsPerElement': 2,
                         'slidingLabels': [], 'tensileTearStrain': .26}]}
    scene = coupon_scene(dict(cuttingToughnessNPerMm=2.79, wedgeResistanceMPa=0., necksTear=law), size=size, margin=margin, soft=soft)
    w = native.World(scene, hands())
    w.soft.declare('scalp', (8., 2., 2.), (9., 3., 3.))
    shape = np.asarray(scene.labels).shape
    along = np.array([np.cos(np.deg2rad(slant)), np.sin(np.deg2rad(slant)), 0.])
    bits = {}
    for cell in np.ndindex(size):
        for sub in np.ndindex(4, 4, 4):
            x = np.array(cell) + (np.array(sub) + .5) / 4 - at
            across = abs(x[2]) < thread / 2 and abs(x[1] * along[0] - x[0] * along[1]) < thread / 2
            if abs(x @ along) < .3 and not across:
                index = int(np.ravel_multi_index(np.array(cell) + (margin, margin, margin + 2), shape))
                bits[index] = bits.get(index, 0) | 1 << (16 * sub[0] + 4 * sub[1] + sub[2])
    w.external_cut(list(bits), np.array(list(bits.values()), np.uint64))
    w.soft.set_dirichlet('scalp', 1, (.5, 2., 2.), (.6, 3., 3.), (0., 0., 0.))
    for step in range(1, 65):
        w.soft.set_dirichlet('scalp', 2, (15.5, 2., 2.), (.6, 3., 3.), (.025 * step, 0., 0.))
        w.tick()
        left = ndimage.label(occupancy(w, shape, (margin, margin, margin + 2), tuple(np.array(size) + (margin, margin, margin + 2))))[0]
        if not set(np.unique(left[0])) & set(np.unique(left[-1])) - {0}:
            return .025 * step
    return None


@pytest.mark.parametrize('at', [(7., 1., 1.), (7., 2., 1.), (7.5, 1.5, 1.5), (7.25, 2.5, 1.75)])
def test_the_thread_a_slanting_cut_leaves_parts_as_the_one_a_straight_cut_leaves(at):
    """Scalp law 3 (necksTear 2): the stretch that parts a thread does not grow with the slant of the cut to the lattice."""
    straight, *slanting = [pulled_bar(2., slant, .75, at) for slant in (0., 20., 30., 45., 60.)]
    print(f'[necks] a .75 mm thread at {at} parts at {straight} mm of stretch, at a slant at {slanting}')
    assert pulled_bar(1., 0., .75, at) == straight
    assert pulled_bar(1., 45., .75, at) is None          # what law 2 leaves joined
    assert None not in slanting and max(slanting) <= 1.25 * straight


def test_more_than_a_quarter_of_the_section_is_no_thread():
    assert [pulled_bar(2., slant, 3.) for slant in (0., 30., 45.)] == [None] * 3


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


@pytest.mark.parametrize('name', ['dissector', 'periosteal_elevator'])
def test_blunt_tray_tip_opens_only_the_tied_side(name):
    from types import SimpleNamespace
    from scipy.spatial.transform import Rotation
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX
    from resectionlab.surgical_tools import TOOLS
    params = dict(operativeToolProfileV1=PROFILE_INDEX[name], operativeToolAssemblyRevision=2, jawOpeningMm=0.)
    engine = SimpleNamespace(_operative=True, parameters=lambda slot: params)
    tool = physics_world._instrument_input(engine, name, TOOLS[name])
    scene = coupon_scene(dict(peelNPerMm2=.1), support=dict(interfaceClass=2.), tools=[tool])
    q = Rotation.from_euler('y', 90, degrees=True).as_quat()
    z = .6 if name == 'dissector' else 0.  # angled tip, not shaft centre, on the plane
    w = native.World(scene, hands(right=(name, (-.8, 5., z), q)))
    w.tick()
    steer(w, 'right', (5., 0., 0.))
    for _ in range(16):
        w.tick()
    assert set(w.cutting.ledger()['removedByLabel']) == {1}
    retained = occupancy(w, (26, 16, 10), (3, 3, 5), (23, 13, 7))
    assert retained[:, :, 1:].all() and not retained[:, :, 0].all()


def peel_coupon(cap, z=0., energy=.1):
    """One mm wide, one sample thick blunt rake, inserted from the free edge of the bonded plane."""
    tool = blade(cap=cap)
    tool['bluntSeparation'] = 1.
    shape = tool['toolShape']
    shape['parts'] = [dict(a0=[-1., y, 0.], b0=[0., y, 0.], a1=[0.]*3, b1=[0.]*3,
                           role='working', form='paddle-strip', radius=.125)
                      for y in (-.375, -.125, .125, .375)]
    shape['distalCount'] = len(shape['parts'])
    scene = coupon_scene(dict(peelNPerMm2=energy), support=dict(interfaceClass=2.), tools=[tool])
    w = native.World(scene, hands(right=('blade', (-.125, 5., z))))
    w.tick()
    steer(w, 'right', (5., 0., 0.))
    return w


@pytest.mark.parametrize('energy', [.025, .1])
def test_blunt_interface_work_threshold_and_restore(energy):
    predicted = energy * 1.  # G times the 1 mm deployed edge
    for cap, z in [(.98 * predicted, 0.), (1.02 * predicted, 1.)]:
        w = peel_coupon(cap, z, energy)
        for _ in range(20):
            w.tick()
        assert not w.grid.removed_sub_samples
        assert w.cutting.hand('right')['workTotalNmm'] == 0.
    w = peel_coupon(1.02 * predicted, energy=energy)
    rows = []
    for i in range(20):
        result = w.tick()
        c, cut = w.contact.hand('right'), w.cutting.hand('right')
        rows.append((np.array(c['position']), np.array(c['forceN']), cut['workTotalNmm'], cut['areaTotalMm2']))
        if i == 6:
            snapshot, mid = w.snapshot(), w.digest()
        if cut['removedSubSamples']:
            assert result['outcomes'][0]['effect'] == 'bluntSeparation'
    assert set(w.cutting.ledger()['removedByLabel']) == {1}
    assert rows[-1][1][0] == pytest.approx(predicted, rel=.05)
    area = rows[-1][3] - rows[1][3]
    assert area == pytest.approx(rows[-1][0][0] - rows[1][0][0], rel=.05)
    assert hand_work(rows, 1, 19) == pytest.approx(energy * area, rel=.05)
    end = w.digest()
    w.restore(snapshot)
    assert w.digest() == mid
    for _ in range(13):
        w.tick()
    assert w.digest() == end
    fresh = peel_coupon(1.02 * predicted, energy=energy)
    for _ in range(20):
        fresh.tick()
    assert fresh.digest() == end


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


def test_a_powered_stroke_asked_of_a_stopped_runner_raises_instead_of_hanging():
    scene = coupon_scene({'fragmentationRelativeRate': .5, 'fragmentationKind': 3.}, size=(12., 12., 16.), tools=[tube_tool()])
    runner = native.Runner(scene, hands(right=('tube', (6., 6., 16.), DOWN)), 40., real_time=True)
    hand = next(h for h in runner.wait_frame(0, 5.)['hands'] if h['slot'] == 'right')
    goal = {'kind': 'move', 'slot': 'right', 'apply': True, 'pose': {'position': [0., 0., 0.], 'quaternion': [0., 0., 0., 1.]}}

    def press():
        return runner.stroke_query('right', 'tube', list(hand['position']), list(hand['quaternion']), [0., 0., -1.], 1., 1.,
                                   np.array([[0., 0., -1.]]), np.array([hand['quaternion']]), np.zeros(1), goal, True)

    answer = press()
    assert answer['status'] == 'stroke' and answer['inputSeq'] > 0, answer
    runner.stop()
    hand = next(h for h in runner.frame()['hands'] if h['slot'] == 'right')
    outcome = []

    def late():
        try:
            outcome.append(press())
        except RuntimeError as error:
            outcome.append(str(error))
    thread = threading.Thread(target=late, daemon=True)
    thread.start()
    thread.join(10.)
    assert outcome == ['PHYSICS_RUNNER_STOPPED']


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


def press(numbers, tear, ticks=60, **tool):
    """Press the blunt probe down into the soft block; the reaction at the first rupture of each kind (N) and the
    cells lacerated by puncture and by tear."""
    world = native.World(soft_block(numbers, tools=[{**probe(), **tool}], tear=tear), hands(right=('probe', (8., 8., 10.6))))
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


def test_puncture_front_matches_serial_samples_after_restore(monkeypatch):
    scene = soft_block({'punctureStrengthMPa': 5e-5}, tools=[probe()], tear=0.)

    def run(paths, workers, permuted):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        world = native.World(scene, hands(right=('probe', (8., 8., 10.6))))
        world.contact.set_parameters({'regionHalfMm': (10., 10., 10.)})
        world.soft.set_parameters({'workers': workers, 'permuteTasks': permuted})
        steer(world, 'right', (0., 0., -3.))
        digests = []
        for i in range(60):
            if i == 30:
                world.restore(world.snapshot())
            world.tick()
            digests.append(world.digest())
        assert any(c & 4 for c in world.cutting.ledger()['lacerated'].values())
        return digests

    assert run('', 4, True) == run('cutting-serial-front,cutting-full-strain-views', 1, False)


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


@pytest.mark.parametrize('threshold', ['puncture', 'tear'])
def test_blunt_pressure_overloads_soft_tissue_without_clearing_it(threshold):
    """``bluntRevision`` 2 (every new soft label) and 1 (recorded brain): the press that used to clear cells records
    them as overloaded (256) and keeps them; without the declaration (older scenes) the same press still clears."""
    assert {P[c]['bluntRevision'][0] for c in ('brain', 'tumour', 'dura', 'membrane', 'vessel', 'scalp')} == {2.}
    numbers, tear = ({'punctureStrengthMPa': 5e-5}, 0.) if threshold == 'puncture' else ({}, .15)
    old, _, punctured, torn = press(numbers, tear)
    assert (punctured if threshold == 'puncture' else torn) and old.cutting.ledger()['removedByLabel']
    for revision in (1., 2.):
        new, first, _, _ = press({**numbers, 'bluntRevision': revision}, tear)
        ledger = new.cutting.ledger()
        assert first and set(ledger['lacerated'].values()) == {256} and not ledger['removedByLabel']
    with pytest.raises(ValueError, match='bluntRevision'):
        native.World(soft_block({'bluntRevision': 3.}, tools=[probe()]), hands(right=('probe', (8., 8., 10.6))))


def test_a_dissecting_tip_pressed_on_declared_tissue_bruises_it_and_opens_none():
    """An elevator parts tissue at its interfaces (``peelNPerMm``). Pressed on whole tissue it used to tear it, as it still does
    where the label does not declare ``tipOverloads``; the scalp of law 2 declares it. The tear strain is the same in both."""
    numbers = {'bluntRevision': 2.}
    old, _, _, torn = press(numbers, .15, bluntSeparation=1.)
    new, first, _, kept = press({**numbers, 'tipOverloads': 1.}, .15, bluntSeparation=1.)
    assert torn and old.cutting.ledger()['removedByLabel']
    assert first and not kept and not new.cutting.ledger()['removedByLabel']
    assert set(new.cutting.ledger()['lacerated'].values()) == {256}


@pytest.mark.parametrize('x', [8., 8.5])
def test_unloaded_candidate_is_not_an_indentation(x):
    """Stretch a block under a hovering probe. The clearance band supplies candidate
    rows but the solver exerts no force. A nearby probe must have the same effect as a distant one."""
    def hover(revision, z):
        material = dict(bluntRevision=2., tipOverloads=1.)
        if revision is not None:
            material['indentationRevision'] = revision
        tool = dict(probe(), bluntSeparation=1.)
        w = native.World(soft_block(material, tools=[tool], tear=.006), hands(right=('probe', (x, 8., z))))
        w.contact.set_parameters({'regionHalfMm': (10., 10., 10.)})
        w.soft.set_dirichlet('brain', 1, (0., 8., 5.), (1., 10., 6.), (0., 0., 0.))
        w.soft.set_dirichlet('brain', 2, (16., 8., 5.), (1., 10., 6.), (.32, 0., 0.))
        w.tick()
        report = w.soft.report('brain')
        assert report['solved'] and report['maxDisplacementMm'] == pytest.approx(.32)
        assert len(report['contactForces']) == len(w.contact.row_origins(0))
        assert bool(report['contactForces']) == (z < 11.) and not any(report['contactForces'])
        assert not w.cutting.ledger()['removedByLabel']
        return w.cutting.ledger()['lacerated']

    old = hover(None, 10.15)
    assert old == hover(1., 10.15) and set(old.values()) == {256}
    assert hover(None, 13.) == hover(2., 13.) == hover(2., 10.15) == {}
    with pytest.raises(ValueError, match='indentationRevision'):
        hover(3., 10.15)


@pytest.mark.parametrize('tool', [{}, {'bluntSeparation': 1.}])
def test_loaded_indentation_still_injures_without_clearing(tool):
    w, force, _, torn = press(dict(bluntRevision=2., tipOverloads=1., indentationRevision=2.), .15, **tool)
    assert force and force > 0. and not torn and not w.cutting.ledger()['removedByLabel']
    assert set(w.cutting.ledger()['lacerated'].values()) == {256}


def test_indentation_declaration_is_opt_in_for_soft_labels(monkeypatch):
    from types import SimpleNamespace
    regions = [dict(id=i, material=m) for i, m in enumerate(('soft_tissue', 'dura', 'vessel', 'bone'), 1)]
    engine = SimpleNamespace(scene=SimpleNamespace(regions=regions))
    monkeypatch.delenv('RESECTIONLAB_NATIVE_INDENTATION', raising=False)
    before = physics_world.cutting_properties(engine)
    assert not any('indentationRevision' in entry for entry in before.values())
    monkeypatch.setenv('RESECTIONLAB_NATIVE_INDENTATION', '2')
    after = physics_world.cutting_properties(engine)
    assert [after[i].pop('indentationRevision') for i in (1, 2, 3)] == [2.] * 3
    assert before == after


def test_blunt_pressure_is_the_force_over_the_tool_section():
    """The strength sits between the tool's pressure (force over its section) and what its most loaded sub-sample reads:
    revision 1 calls that an overload, revision 2 does not, and a lower strength is an overload under both."""
    world = native.World(soft_block({}, tools=[probe()], tear=0.), hands(right=('probe', (8., 8., 10.6))))
    world.contact.set_parameters({'regionHalfMm': (10., 10., 10.)})
    steer(world, 'right', (0., 0., -3.))
    peak = max(world.tick() is None or float(np.linalg.norm(world.contact.hand('right')['softForceN'])) for _ in range(60))
    section = peak / math.pi
    hit = {(revision, factor): bool(press({'punctureStrengthMPa': factor * section, 'bluntRevision': revision}, 0.)[1])
           for revision in (1., 2.) for factor in (.5, 1.2)}
    assert hit == {(1., .5): True, (1., 1.2): True, (2., .5): True, (2., 1.2): False}, (section, hit)


# --- closing jaws --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('cap', [1., physics_world.SHARP_CAPACITY['gripForceCapN'][0]])
@pytest.mark.parametrize('revision', [None, 3])
def test_closing_scissors_cut_what_lies_between_the_edges_under_the_grip(cap, revision):
    """The dural scissors lying flat with a 1 mm sheet between the open blades: closing the jaws (the aperture
    parameter) sweeps each edge through the sheet; a step is taken while its cost (Gc x the area swept) is at most the
    grip x the edges' travel: the grip cuts the Gc 0.1 sheet and stops on the Gc 5 one."""
    from resectionlab import surgical_tool_profiles as profiles
    shape = physics_world.tool_shape_input(profiles.PROFILE_INDEX['dural_scissors'], default_aperture=12.)
    tool = dict(id='scissors', gripForceCapN=cap, toolShape=shape)
    if revision:
        tool['closingEdgeRevision'] = revision
    q = [math.sqrt(.5), 0., math.sqrt(.5), 0.]   # local Z (tips) -> RAS +x, local X (opening) -> RAS +z, local Y -> RAS -y
    from scipy.spatial.transform import Rotation as R
    np.testing.assert_allclose(R.from_quat(q).as_matrix(), [[0, 0, 1], [0, -1, 0], [1, 0, 0]], atol=1e-12)
    out = {}
    dura = physics_world.CUTTING_PARAMETERS['dura']['cuttingToughnessNPerMm'][0]
    for gc in (.1, 5., dura):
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
        if revision == 3:
            assert world.hands()[1]['jawOpeningMm'] == pytest.approx(cut['jawAperture'])
            if gc == dura:
                assert cut['jawAperture'] > 0.
        out[gc] = cut, world.cutting.ledger()['removedByLabel'].get(1, 0)
        print(f'[P2b scissors] grip {cap} N, Gc {gc} N/mm: removed {out[gc][1]} sub-samples; engaged {cut["edgeLengthMm"]:.2f} mm, '
              f'line load {cut["lineLoadNPerMm"]:.3f} N/mm vs required {cut["requiredNPerMm"]:.3f}; law {cut["law"]}, '
              f'reason {cut["reason"]}')
    assert out[.1][1] > 0 and out[.1][0]['law'] == 'sharpEdge'
    # A correct closing stroke still cannot cut this coupon at the declared dural proxy.
    assert out[dura][1] == 0 and out[dura][0]['reason'] == 'BELOW_CUTTING_LOAD'
    if cap == 1.:
        assert out[5.][1] == 0 and out[5.][0]['reason'] == 'BELOW_CUTTING_LOAD'


def test_closing_edge_follows_a_displaced_sheet_and_leaves_the_old_site_empty(monkeypatch):
    """A prescribed translation isolates edge geometry. No change to work or grip capacity."""
    from resectionlab import surgical_tool_profiles as profiles
    shape = physics_world.tool_shape_input(profiles.PROFILE_INDEX['dural_scissors'], default_aperture=12.)
    soft = {'regions': [dict(name='dura', labels=[1], youngPa=[70.e6], poissonRatio=.45, cellsPerElement=1)]}

    def close(dy, y, revision=None, gc=.1):
        tool = dict(id='scissors', gripForceCapN=2., toolShape=shape)
        if revision is not None:
            tool['closingEdgeRevision'] = revision
        scene = coupon_scene(dict(cuttingToughnessNPerMm=gc, wedgeResistanceMPa=0.), size=(20., 10., 1.),
                             margin=12, plate=0, tools=[tool], soft=soft)
        q = [math.sqrt(.5), 0., math.sqrt(.5), 0.]
        start = hands(right=('scissors', (2., y, .5), q))
        start['right']['parameters'] = {'jawOpeningMm': 12.}
        w = native.World(scene, start)
        w.contact.set_parameters({'autoRegion': False})
        w.soft.declare('dura', (10., 5., .5), (12., 7., 2.))
        w.soft.set_dirichlet('dura', 10, (10., 5., .5), (12., 7., 2.), (0., dy, 0.))
        w.tick()
        np.testing.assert_allclose(w.soft.deformed('dura', [[4., 5., .5]]), [[4., 5. + dy, .5]])
        assert not w.grid.removed_sub_samples
        w.set_goal({'kind': 'apply', 'slot': 'right', 'parameters': {'jawOpeningMm': 0.}})
        w.tick()
        cut = w.cutting.hand('right')
        return w.grid.removed_sub_samples, cut['edgeLengthMm'], cut['law'], w.digest()

    stationary = close(0., 5.)
    assert stationary[0] > 0 and stationary[2] == 'sharpEdge'
    assert close(7., 12.)[:2] == (0, 0.) and close(7., 5.)[1] > 0.
    shifted = close(7., 12., 2)
    assert shifted[:3] == stationary[:3]
    assert close(7., 5., 2)[:2] == (0, 0.)
    assert close(7., 12., 2, physics_world.CUTTING_PARAMETERS['dura']['cuttingToughnessNPerMm'][0])[0] == 0
    assert close(7., 12., 3)[0] > 0 and close(7., 5., 3)[:2] == (0, 0.)
    with pytest.raises(ValueError, match='closingEdgeRevision'):
        close(7., 12., 4)
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'cutting-fine-buckets')
    assert close(7., 12., 2) == shifted


# --- the real starts (optional local data) -------------------------------------------------------------------------------

def _real(which):
    import test_physics_contact as tc
    engine, scene = tc._start(which)
    return tc, engine, scene


def _line_profile(scene, engine, centre, outward):
    """(scalp top, bone top) heights above ``centre`` along ``outward`` from the scene's labels (mm)."""
    classes = {int(r['id']): physics_world.cutting_class(r) for r in engine.scene.regions}
    inverse = np.linalg.inv(np.asarray(scene.affine))
    labels = np.asarray(scene.labels)
    top = bone = None
    for s in np.arange(25., -5., -.05):
        v = inverse @ np.append(centre + s * outward, 1.)
        ijk = np.floor(v[:3] + .5).astype(int)
        if np.any(ijk < 0) or np.any(ijk >= labels.shape):
            continue
        label = int(labels[tuple(ijk)])
        if label and top is None:
            top = s
        if label and classes.get(label) == 'bone':
            bone = s
            break
    return top, bone


def _crossed_slab(rest, live, scalp, bone, outside, slab):
    """A six-connected NEW path, within this slab alone. An original void may lie below the scalp."""
    from scipy.ndimage import binary_dilation, label

    near = binary_dilation(bone & live & slab)

    def paths(solid):
        cc, n = label(slab & ~solid)
        above = np.bincount(cc[outside], minlength=n + 1) > 0
        below = np.bincount(cc[near], minlength=n + 1) > 0
        return cc, (above & below & (np.arange(n + 1) > 0))

    if paths(rest)[1].any():
        return False
    cc, through = paths(live)
    return bool(through[cc[rest & ~live & scalp]].any())


def _scalp_line(scene, world, labels, start, tangent, outward, length, low, high):
    """One independent 1 mm interval at a time, 1 mm each side. A necessary rest-grid check.
    Does not prove an open deformed lumen, a freed flap or what a tool can enter."""
    affine = np.asarray(scene.affine)
    shape = np.asarray(scene.labels).shape
    across = np.cross(outward, tangent)
    across /= np.linalg.norm(across)
    normal = np.cross(tangent, across)
    bounds = [start + x * tangent + y * across + z * normal
              for x in (0., length) for y in (-1., 1.) for z in (low, high)]
    voxel = np.c_[bounds, np.ones(8)] @ np.linalg.inv(affine).T
    lo = np.floor(voxel[:, :3].min(axis=0)).astype(int) - 1
    hi = np.ceil(voxel[:, :3].max(axis=0)).astype(int) + 2
    assert (lo >= 0).all() and (hi <= shape).all()
    box = np.asarray(scene.labels)[tuple(slice(a, b) for a, b in zip(lo, hi))]

    def layer(name):
        out = np.isin(box, [i for i, cls in labels.items() if cls == name])
        for k in range(3):
            out = np.repeat(out, 4, axis=k)
        return out

    def project(axis):
        coef = affine[:3, :3].T @ axis
        ijk = np.ogrid[tuple(slice(s * 4) for s in box.shape)]
        return (affine[:3, 3] - start) @ axis + sum((g / 4 + a - .375) * z for g, a, z in zip(ijk, lo, coef))

    x, y, z = map(project, (tangent, across, normal))
    rest = occupancy(world, shape, lo, hi, rest=True)
    live = occupancy(world, shape, lo, hi)
    scalp, bone = layer('scalp'), layer('bone')
    region = (x >= 0.) & (x < length) & (np.abs(y) <= 1.) & (z >= low) & (z <= high)
    outside = z > high - 1.
    assert not np.any(region & outside & rest)
    return [_crossed_slab(rest, live, scalp, bone, outside, region & (x >= i) & (x < i + 1))
            for i in range(int(length))]


def test_scalp_line_detects_a_gap_below_the_layer_and_rejects_a_side_path():
    x, y, z = np.indices((8, 4, 12))
    scalp, bone = (z >= 5) & (z < 9), z < 2
    rest = scalp | bone
    live = rest & ~((x == 3) & (y == 2) & scalp)
    assert _crossed_slab(rest, live, scalp, bone, z == 11, x < 4)
    assert not _crossed_slab(rest, live, scalp, bone, z == 11, x >= 4)
    assert not _crossed_slab(live, live, scalp, bone, z == 11, x < 4)
    assert not _crossed_slab(rest, live | (z == 5), scalp, bone, z == 11, x < 4)


def _incision_passes(gc, angle, *, max_passes=8, alpha=45., press=4.):
    """Repeated passes of the scalpel (its point bevel at ``alpha`` degrees, belly leading) along one off-plan line on
    the intact start, each pressed and drawn 10 mm through goals with the instrument's own coupling: per pass the tip's
    lowest height above the site, the median hand force while drawing, and what was removed by class."""
    import test_physics_contact as tc
    saved = P['scalp']['cuttingToughnessNPerMm']
    P['scalp']['cuttingToughnessNPerMm'] = (gc, saved[1])
    try:
        engine, scene = tc._start('intact')
        if gc != saved[0]:
            scene = physics_world.scene_from_engine(engine, cache=tc.CACHE)
    finally:
        P['scalp']['cuttingToughnessNPerMm'] = saved
    point, outward = tc._site()
    labels = {int(r['id']): physics_world.cutting_class(r) for r in engine.scene.regions}
    base = np.cross(outward, [0., 0., 1.])
    base /= np.linalg.norm(base)
    t = math.cos(math.radians(angle)) * base + math.sin(math.radians(angle)) * np.cross(outward, base)
    q = scalpel_pose(alpha, t, outward)
    centre = point
    top, bone = _line_profile(scene, engine, centre, outward)
    start = centre - 5. * t
    world = tc._world(engine, scene)
    world.set_goal({'kind': 'place', 'slot': 'right', 'pose': pose(start + (top + 3.) * outward, q)})
    world.tick()
    rows, times = [], []
    for n in range(max_passes):
        lowest, forces = np.inf, []
        # Down the existing kerf onto the scalp at the start, then drawn 10 mm at 2 mm/s pressed with a constant
        # ``press`` N toward the bone (steer goals each tick with the instrument's own coupling and cap).
        move(world, 'right', start + (bone - 1.) * outward, speed=5., q=q)
        for _ in range(200):
            world.tick()
            if world.contact.hand('right')['stiff'] or world.contact.hand('right')['limited']:
                break
        k = 2.   # the scalpel's coupling stiffness (contact.hpp default, assumed-research)
        here = np.asarray(world.contact.hand('right')['position'])
        for i in range(int(10. / 2. * 40) + 20):
            p = np.asarray(world.contact.hand('right')['position'])
            along = min(10., 2. * (i + 1) / 40.)
            drive(world, 'right', here + along * t + (np.dot(p - here, outward) - press / k) * outward)
            t0 = time.perf_counter()
            world.tick()
            times.append((time.perf_counter() - t0) * 1e3)
            c = world.contact.hand('right')
            lowest = min(lowest, float(np.dot(np.asarray(c['position']) - centre, outward)))
            forces.append(float(np.linalg.norm(c['forceN'])))
        removed = {}
        for k, v in world.cutting.ledger()['removedByLabel'].items():
            removed[labels[k]] = removed.get(labels[k], 0) + v
        rows.append((n + 1, lowest, float(np.median(forces)), removed))
        # Out of the kerf along the tool's own axis, then back above the start.
        here = np.asarray(world.contact.hand('right')['position'])
        for target in (here + (top + 3. - float(np.dot(here - centre, outward))) * outward, start + (top + 3.) * outward):
            move(world, 'right', target, speed=15., q=q)
            for _ in range(int((top - bone + 14.) / 15. * 40) + 10):
                world.tick()
        if lowest <= bone + .6:   # the point's cover (0.42 mm) on the bone
            break
    pub = native.Publication()
    world.publish(pub, 1, True)
    walls = {f['name']: len(f['keys']) for f in pub.take()}.get('materialBoundaryV1', 0)
    crossed = _scalp_line(scene, world, labels, start, t, outward, 10., bone - 4., top + 5.)
    return dict(top=top, bone=bone, rows=rows, walls=walls, times=times, crossed=crossed)


@pytest.mark.parametrize('gc', SCALP_TEARING)
@pytest.mark.parametrize('angle', (0., 60., 120.))
def test_intact_start_off_plan_scalp_incisions_pass_by_pass(gc, angle):
    """Three off-plan scalp incisions (three orientations) on the intact start with the scalpel drawn through goals:
    depth reached per pass and passes to the bone for the blade-cutting (2.79) and the tearing-mode (17 N/mm) scalp
    toughness; the bone is never cut; the published wall rows are counted."""
    r = _incision_passes(gc, angle, max_passes=8 if gc == P['scalp']['cuttingToughnessNPerMm'][0] else 3)
    reached = r['rows'][-1][1] <= r['bone'] + .6
    for n, lowest, force, removed in r['rows']:
        print(f'[P2b2 incision Gc {gc:g}] {angle:.0f} deg pass {n}: tip {lowest:.2f} mm above the site (scalp top '
              f'{r["top"]:.2f}, bone top {r["bone"]:.2f}), depth {r["top"] - lowest:.2f} mm; hand force {force:.2f} N; '
              f'removed {removed}')
    a = np.asarray(r['times'])
    print(f'[P2b2 incision Gc {gc:g}] {angle:.0f} deg: passes to bone {len(r["rows"]) if reached else "not in "}'
          f'{"" if reached else str(len(r["rows"]))}; wall rows {r["walls"]}; tick p50 {np.median(a):.2f} p95 '
          f'{np.percentile(a, 95):.2f} ms; load {os.getloadavg()[0]:.2f}')
    print(f'Local paths from outside to bone in 1 mm intervals: {sum(r["crossed"])}/10 {r["crossed"]}')
    assert 'bone' not in r['rows'][-1][3]
    depths = [lowest for _, lowest, _, _ in r['rows']]
    assert all(b <= a + .05 for a, b in zip(depths, depths[1:]))   # no pass ends shallower than the last
    if gc == P['scalp']['cuttingToughnessNPerMm'][0]:   # the default (blade-cutting) value reaches the bone
        assert reached and r['rows'][-1][3].get('scalp', 0) > 0 and r['walls'] > 0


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
    q = scalpel_pose(45., t, outward)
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
    causes = list(ledger['lacerated'].values())
    edge, puncture = ledger['removedByFlag']['sharpEdge'], ledger['removedByFlag']['blunt']
    print(f'[P2b2 cortex] scalpel incision 3 mm deep, 8 mm long: removed {removed}; by the edge law {edge} sub-samples '
          f'({sum(1 for c in causes if c & 1)} cells), by puncture or tear {puncture} '
          f'({sum(1 for c in causes if c & 12)} cells); ticks by law {laws}')
    assert removed.get('brain', 0) > 0 and set(removed) <= {'brain', 'tumour'}
    assert edge > 0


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
    q2 = scalpel_pose(45., t, outward2)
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


# --- F6c: vessel wall cutting ------------------------------------------------------------------------------------------
# A vessel of calibre d is a thin-walled tube: severing it cuts the wall's cross-section pi d t (t its wall), not the solid
# voxel raster that represents it. Reference: the thin-walled tube's wall section pi d t times the wall's cutting toughness
# (Gc_wall, N/mm = kJ/m^2); units N mm for work, N for forces. The checks pass their own parameters in the scene.
GC_WALL, WALL_RATIO = 2.79, .1


def status(ok):
    return 'PASS' if ok else 'FAIL'


def vessel_scene(d, *, h=1., gc_wall=GC_WALL, ratio=WALL_RATIO, grip=2., revision=1, tools=None, fluid_numbers=None,
                 gravity=None):
    """A vessel of calibre ``d`` (label 3, class vessel) along RAS y at x = 6, z = 0, from one face of the grid to the other,
    in empty space; cells of spacing ``h`` whose centres lie within max(d/2, h/2) of the axis. Its one segment declares the
    calibre and the true axis length. The micro-scissors (gripForceCapN ``grip``) are the right hand's tool."""
    shape = (int(round(12 / h)), int(round(8 / h)), int(round(8 / h)))
    labels = np.zeros(shape, np.uint16)
    affine = np.eye(4) * h
    affine[3, 3] = 1.
    affine[2, 3] = -4.
    ijk = np.indices(shape).reshape(3, -1).T
    ras = ijk * h + affine[:3, 3]
    near = (np.hypot(ras[:, 0] - 6., ras[:, 2]) <= max(d, h) / 2 + 1e-9)
    for i, j, k in ijk[near]:
        labels[i, j, k] = 3
    cells = np.flatnonzero(labels.ravel() == 3).astype(np.int64)
    numbers = {k: v for k, v in params('vessel').items()
               if k not in ('vesselCutRevision', 'vesselWallCuttingToughnessNPerMm', 'wallThicknessRatio')}
    if revision:
        numbers.update(vesselCutRevision=1., vesselWallCuttingToughnessNPerMm=gc_wall, wallThicknessRatio=ratio)
    regions = [{'id': 3, 'material': 'vessel', **numbers}]
    from resectionlab import surgical_tool_profiles as profiles
    scissors = dict(id='scissors', gripForceCapN=grip,
                    toolShape=physics_world.tool_shape_input(profiles.PROFILE_INDEX['micro_scissors'], default_aperture=12.))
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
                'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
                'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
    fluid = {'segments': [{'id': 'v', 'kind': 1, 'calibreMm': float(d), 'lengthMm': float(shape[1] * h), 'cells': cells}],
             'numbers': dict(fluid_numbers or {})}
    scene = native.Scene(labels, affine, regions, [scissors] + list(tools or ()), material, None,
                         None if gravity is None else list(gravity), fluid=fluid)
    return scene, shape, cells


SCISSORS_ACROSS = [math.sqrt(.5), 0., math.sqrt(.5), 0.]   # tips -> RAS +x, opening -> RAS z, blade normal -> RAS -y


@pytest.mark.parametrize('vessel', [False, True])
def test_back_of_open_scissors_loads_a_sheet_or_vessel_without_cutting(vessel):
    """Keep the 2 mm aperture. Move the back of the lower blade into the material."""
    from resectionlab import surgical_tool_profiles as profiles
    shape = physics_world.tool_shape_input(profiles.PROFILE_INDEX['dural_scissors'], default_aperture=2.)

    def press(revision):
        tool = dict(id='back', gripForceCapN=2., closingEdgeRevision=revision, toolShape=shape)
        if vessel:
            scene = vessel_scene(1., tools=[tool])[0]
        else:
            scene = coupon_scene(dict(cuttingToughnessNPerMm=.1), size=(20., 10., 1.), plate=0, tools=[tool])
        world = native.World(scene, hands(right=('back', (7.5, 4., 3.), SCISSORS_ACROSS),
                                          parameters={'jawOpeningMm': 2.}))
        world.tick()
        assert not world.grid.removed_sub_samples
        steer(world, 'right', (0., 0., -4.))
        peak = 0.
        for _ in range(48):
            world.tick()
            assert world.hands()[1]['jawOpeningMm'] == 2.
            peak = max(peak, np.linalg.norm(world.contact.hand('right')['forceN']))
        print('open scissors', 'vessel' if vessel else 'sheet', revision, 'load', peak,
              'removed', world.grid.removed_sub_samples, 'vessels', len(world.cutting.ledger()['vesselCut']))
        return world, peak

    old, _ = press(2)
    assert old.grid.removed_sub_samples > 0
    new, force = press(3)
    assert force > 0. and not new.grid.removed_sub_samples
    assert not new.cutting.ledger()['vesselCut']


def close_scissors_on(d, *, h=1., grip=2., revision=1, ticks=4, **kw):
    """The open micro-scissors with the vessel 1.5 mm behind the tips, between the blades; the jaws are closed."""
    scene, shape, cells = vessel_scene(d, h=h, grip=grip, revision=revision, **kw)
    start = hands(right=('scissors', (7.5, 4., 0.), SCISSORS_ACROSS))
    start['right']['parameters'] = {'jawOpeningMm': 12.}
    world = native.World(scene, start)
    world.tick()
    assert world.cutting.ledger()['removedByLabel'] == {}
    world.set_goal({'kind': 'apply', 'slot': 'right', 'parameters': {'jawOpeningMm': 0.}})
    for _ in range(ticks):
        world.tick()
    return world, shape, cells


def raster_section(d, h):
    """The vessel raster's section across its axis (mm^2) and its widest extent along the jaws' travel (mm)."""
    n = int(round(12 / h))
    xs = np.arange(n) * h
    zs = np.arange(int(round(8 / h))) * h - 4.
    X, Z = np.meshgrid(xs, zs, indexing='ij')
    inside = np.hypot(X - 6., Z) <= max(d, h) / 2 + 1e-9
    return inside.sum() * h * h, inside.sum(axis=1).max() * h


def test_f6c_a_severing_a_vessel_costs_the_wall_section_not_the_voxel():
    """F6c check a. Closing the micro-scissors across a vessel of calibre 0.5, 1 and 2 mm (h = 1 mm) and 1 mm at h = 0.5 mm:
    the edge work to sever it equals Gc_wall pi d t (thin-walled tube, t = 0.1 d) within 15 %, and refining the grid to h/2
    changes it by at most 5 %. Reference: Gc_wall = 2.79 N/mm (the check's own number), so 0.219, 0.877 and 3.506 N mm.
    The 15 % is the edge law's own discretisation, not the vessel's: its rows are half a sub-sample apart and are probed
    one capsule radius plus half a sub-sample ahead of the edge, so the swept area of a raster exceeds its section. On a
    solid label (law unchanged) the same geometry sweeps 1.13 times the 1 mm cell section at h = 1 mm and 1.08 times
    at h/2 (measured December 20); a vessel law that is off by more than that discretisation fails."""
    rows, works = [], {}
    for d, h in ((.5, 1.), (1., 1.), (2., 1.), (1., .5)):
        world, shape, cells = close_scissors_on(d, h=h, grip=50.)
        cut = world.cutting.hand('right')
        ref = GC_WALL * math.pi * d * (WALL_RATIO * d)
        err = abs(cut['workTotalNmm'] - ref) / ref * 100.
        works[(d, h)] = cut['workTotalNmm']
        rows.append((d, h, cut['workTotalNmm'], ref, err, cut['areaTotalMm2'], len(world.cutting.ledger()['vesselCut'])))
    refine = abs(works[(1., .5)] - works[(1., 1.)]) / works[(1., 1.)] * 100.
    for d, h, w, ref, err, area, vc in rows:
        print(f'[F6c a] d {d} mm, h {h} mm: work {w:.4f} N mm against Gc pi d t {ref:.4f} ({err:.2f} %), swept {area:.3f} '
              f'mm^2, {vc} vessel cells cut: {status(err <= 15.)}')
    print(f'[F6c a] h -> h/2 at d 1 mm: {refine:.2f} %: {status(refine <= 5.)}')
    assert all(err <= 15. and vc > 0 for *_, err, area, vc in rows) and refine <= 5.


def test_f6c_b_the_force_to_sever_follows_from_the_work_and_lies_within_the_scissors_grip():
    """F6c check b. The closing jaws advance while the cost of a step (Gc_eff x the engaged edge length x its travel) is at
    most the grip x the travel, so the grip that severs a vessel is F = Gc_wall pi d t / A x L (A the raster section, L its
    widest extent along the edge). For a vessel one cell across (every vessel of the PTNT_9458 start, at the 1 mm floor) a
    grip 10 % above F severs it and 10 % below stalls on it; for 0.5 and 1 mm vessels F lies within the declared
    micro-scissors grip capacity (``physics_world.SHARP_CAPACITY``). A 2 mm vessel (five cells across) needs less than
    F (the two edges pay together, through narrower rows first): it is severed at 1.1 F and at the declared capacity."""
    cap = physics_world.SHARP_CAPACITY['gripForceCapN'][0]
    rows = []
    for d in (.5, 1., 2.):
        area, width = raster_section(d, 1.)
        force = GC_WALL * math.pi * d * (WALL_RATIO * d) / area * width
        above, _, _ = close_scissors_on(d, grip=1.1 * force)
        below, _, _ = close_scissors_on(d, grip=.9 * force)
        a, b = above.cutting.hand('right'), below.cutting.hand('right')
        at_cap, _, _ = close_scissors_on(d, grip=cap)
        rows.append((d, force, a['jawAperture'], b['jawAperture'], a['workTotalNmm'], b['workTotalNmm'],
                     at_cap.cutting.hand('right')['jawAperture']))
    for d, f, ja, jb, wa, wb, jc in rows:
        print(f'[F6c b] d {d} mm: F to sever {f:.3f} N (capacity {cap:.1f} N): +10 % closes to {ja:.2f} mm ({wa:.3f} N mm), '
              f'-10 % reaches {jb:.2f} mm ({wb:.3f} N mm); at the capacity the jaws reach {jc:.2f} mm')
    assert all(ja <= 1e-9 and jc <= 1e-9 for _, _, ja, _, _, _, jc in rows)
    assert all(jb > 0. for d, _, _, jb, *_ in rows if d <= 1.)
    assert all(f <= cap for d, f, *_ in rows if d <= 1.)


def test_f6c_c_a_blunt_tool_pressing_at_the_same_force_does_not_open_the_vessel():
    """F6c check c. A blunt probe (no sharp part) pressed onto the same 1 mm vessel at the force the scissors need (and at
    five times it) opens nothing: the edge law needs a sharp part, and the blunt-interface and tensile laws act only where
    they apply (no soft region here). No rule names a tool: the difference is the tool's geometry."""
    d = 1.
    area, width = raster_section(d, 1.)
    force = GC_WALL * math.pi * d * (WALL_RATIO * d) / area * width
    out = []
    for f in (force, 5. * force):
        probe_tool = dict(id='probe', couplingStiffnessNPerMm=2., couplingForceCapN=f,
                          toolShape=dict(profileId='probe', parts=[
                              dict(a0=[0, 0, -30], a1=[0, 0, 0], b0=[0, 0, 0], b1=[0, 0, 0], radius=.5, role='working',
                                   form='blunt-toe')], distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.))
        scene, shape, cells = vessel_scene(d, tools=[probe_tool])
        world = native.World(scene, hands(right=('probe', (6., 4., 3.))))
        world.tick()
        move(world, 'right', (6., 4., -1.), speed=5.)
        for _ in range(80):
            world.tick()
        out.append((f, world.cutting.ledger()['vesselCut'], world.cutting.ledger()['removedByLabel'].get(3, 0)))
    for f, vc, removed in out:
        print(f'[F6c c] blunt probe capped at {f:.3f} N on the 1 mm vessel: {len(vc)} vessel cells cut, {removed} sub-samples removed')
    assert all(not vc and removed == 0 for _, vc, removed in out)


def test_f6c_d_a_vessel_severed_by_the_scissors_bleeds_by_the_supply_law_from_both_stumps():
    """F6c check d. The 1 mm vessel runs from one face of the grid to the other (fed at both ends, bleedingSupplyRevision 1);
    closing the micro-scissors across it at y = 4 mm transects it: the wound bleeds by the supply law from both stumps
    (centreline paths 4 and 3 mm to the faces, each in series with the declared tree beyond the graph and the lumen
    orifice) within 1 %, at the cut cell's position (no soft region: rest = current)."""
    supply = {'bleedingSupplyRevision': 1., 'supplyReferenceFlowMlPerMin': 35., 'supplyReferenceCalibreMm': 1.8,
              'supplyReferencePressureMmHg': 90., 'supplyCalibreExponent': 3.}
    world, shape, cells = close_scissors_on(1., grip=2., fluid_numbers=supply, gravity=(0., 0., -9.80665), ticks=1)
    world.fluid.declare([0, shape[0] - 1, 0, shape[1] - 1, 0, shape[2] - 1])
    world.fluid.set_vessel_pressure(0, 70.)
    world.fluid.set_substeps(1)
    for _ in range(3):
        world.tick()
    wounds = world.fluid.wounds()
    assert wounds, 'the scissors must open the vessel'
    w = wounds[0]
    mu, rho, dmm = .0035, 1060., 1.
    lumen = math.pi * dmm ** 2 / 4.
    beyond = 90. * 133.322387415 / (35e-6 / 60.) * (1.8 / dmm) ** 3
    rk = rho / (2. * (lumen * 1e-6) ** 2)
    dp = (w['vesselMmHg'] - w['backMmHg']) * 133.322387415

    def series(rv):
        return 2. * dp / (rv + math.sqrt(rv * rv + 4. * rk * dp)) * 1e9

    ref = sum(series(128. * mu * L * 1e-3 / (math.pi * (dmm * 1e-3) ** 4) + beyond) for L in (4., 3.))
    err = abs(w['flowMm3PerS'] - ref) / ref * 100.
    cut_cells = sorted(w['cells'])
    centre = np.mean([[c // (shape[1] * shape[2]), (c // shape[2]) % shape[1], c % shape[2]] for c in cut_cells], axis=0)
    centre = centre * 1. + np.array([0., 0., -4.])
    print(f'[F6c d] scissor transection: opening {w["openingMm2"]:.4f} mm^2 (lumen {lumen:.4f}), cells {cut_cells}, flow '
          f'{w["flowMm3PerS"]:.4f} mm^3/s against both stumps {ref:.4f} ({err:.3f} %); at {np.round(w["position"], 3).tolist()}')
    assert err <= 1. and np.allclose(w['position'], centre, atol=1e-9)


def _press_world():
    """A blunt probe 3 mm above a 2 mm coupon that nothing cuts (no cutting parameters: a stiff wall)."""
    probe = dict(id='probe', couplingStiffnessNPerMm=2., couplingForceCapN=10.,
                 toolShape=dict(profileId='probe', parts=[dict(a0=[0, 0, -8], b0=[0, 0, 0], a1=[0] * 3, b1=[0] * 3,
                                                               radius=.5, form='shaft', role='working')],
                                distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.))
    scene = coupon_scene({}, tools=[probe])
    return native.World(scene, hands(right=('probe', (10., 5., 5.5))))


def _press(world, n, ticks, velocity=(0., 0., 0.), **direction):
    params = {'pressN': float(n), **{k: float(v) for k, v in direction.items()}} if n else {}
    world.set_goal({'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [float(v) for v in velocity], 'parameters': params})
    rows = []
    for _ in range(ticks):
        world.tick()
        c = world.contact.hand('right')
        rows.append((c['position'][2], -c['forceN'][2], c['contact']))
    return rows


def test_a_press_rests_the_hand_on_the_tissue_at_the_set_force():
    """PRESS (O1, contact.cpp): a steer goal with ``pressN`` holds the command pressN / k past the actual tool along the
    press direction (the goal's, else the shaft): the hand's own spring rests on the wall at the set force, the command
    follows the tool at no more than the steering cap (15 mm/s), and an over-set offset is released at once."""
    w = _press_world()
    hand = w.hands()[1]                                       # POSE reactionN (O1): 0 when the tool touches nothing
    assert hand['tissueReactionN'] == hand['softReactionN'] == hand['stopForceN'] == 0.
    rows = _press(w, 3., 60, pressDirZ=-1.)
    # A stiff wall stops the tool: what it pushes back is the hand's force that the stop balances, the set force.
    assert w.hands()[1]['tissueReactionN'] == pytest.approx(3., abs=.05)
    # Split (POSE revision 3): all of it is the stop's; the wall has no soft rows.
    assert w.hands()[1]['stopForceN'] == pytest.approx(3., abs=.05) and w.hands()[1]['softReactionN'] == 0.
    speeds = [(a[0] - b[0]) * w.rate_hz for a, b in zip(rows, rows[1:])]
    assert max(speeds) <= 15. + 1e-6                       # approach at most the steering cap
    assert rows[-1][2] and rows[-1][1] == pytest.approx(3., abs=.05)
    rows = _press(w, 6., 20, pressDirZ=-1.)               # W while R is held: the set force rises
    assert rows[-1][1] == pytest.approx(6., abs=.05)
    rows = _press(w, 1.5, 2, pressDirZ=-1.)               # S: released at once, not drawn down at 15 mm/s
    assert rows[-1][1] == pytest.approx(1.5, abs=.05)
    rows = _press(w, 1.5, 40, velocity=(5., 0., 0.), pressDirZ=-1.)   # drawn along the wall, still at the set force
    assert all(f == pytest.approx(1.5, abs=.05) for _, f, _ in rows[5:])
    # The shaft is the press direction when the goal gives none (the probe points down, -z).
    assert _press(w, 2., 20)[-1][1] == pytest.approx(2., abs=.05)


def test_a_steer_without_a_press_is_unchanged():
    """The parameter is the only switch: a plain steer goal loads the spring toward its cap as before."""
    w = _press_world()
    rows = _press(w, 0., 120, velocity=(0., 0., -5.))
    assert rows[-1][1] == pytest.approx(10., abs=.05)


def test_the_blade_driven_across_its_own_plane_is_told_so():
    """Cutting v10 (O1): a blade in the tissue driven mostly along its normal (the flat leading) cuts nothing, and the
    reason is the orientation (BLADE_FLAT_ACROSS_CUT: turn it with Q or E), not a load below the material's."""
    numbers = {'cuttingToughnessNPerMm': 1., 'wedgeResistanceMPa': 0.}
    scene = coupon_scene(numbers, size=(12., 8., 6.), tools=[blade(edge=4., cap=10., stiffness=2.)])
    world = native.World(scene, hands(right=('blade', (6., 4., 6.5))))
    steer(world, 'right', (0., 0., -2.))                  # in the blade's plane: the edge cuts down (Gc L ~ 4.5 N, the
    for _ in range(160):                                 # hand's 2 N/mm spring reaches it after about 2.3 mm of lead)
        world.tick()
    assert world.cutting.ledger()['removedByLabel']
    before = sum(world.cutting.ledger()['removedByLabel'].values())
    steer(world, 'right', (0., -3., 0.))                  # along the blade's normal (local Y is RAS -y here)
    reasons = []
    for _ in range(40):
        world.tick()
        reasons.append(world.cutting.hand('right')['reason'])
    assert sum(world.cutting.ledger()['removedByLabel'].values()) == before
    assert reasons[-1] == 'BLADE_FLAT_ACROSS_CUT'


@pytest.mark.parametrize('bonded', [False, True])
def test_a_blunt_tool_pressed_on_steps_of_bone_is_probed_only_where_it_reaches(monkeypatch, bonded):
    """An elevator pressed on stepped bone and drawn over it, lifted now and then, bare or under a bonded layer: probing only the samples that the
    sweep's own bound lets come near, and asking only cells at a parting layer, change no digest."""
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX
    shape = (40, 14, 22)
    labels = np.zeros(shape, np.uint16)
    for i in range(2, 38):
        top = 4 + i // 7
        labels[i, 2:-2, 1:top] = 2
        if bonded and i > 14:
            labels[i, 2:-2, top:top + 2] = 1
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none', 'declarationJson': '{}',
                'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8), 'startEmptied': np.zeros(0, np.int64),
                'startCells': np.zeros(0, np.int64), 'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
    regions = [{'id': 1, 'material': 'soft_tissue', **params('scalp', peelNPerMm2=.1)}, {'id': 2, 'material': 'bone', **params('bone', interfaceClass=2.)}]
    tool = dict(id='elevator', couplingStiffnessNPerMm=2., couplingForceCapN=10., bluntSeparation=1.,
                toolShape=physics_world.tool_shape_input(PROFILE_INDEX['periosteal_elevator']))
    scene = native.Scene(labels, np.eye(4), regions, [tool], material, None)
    worlds = []
    for paths in ('contact-full-admissible,cutting-whole-gather', ''):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        worlds.append(native.World(scene, hands(right=('elevator', (6., 7., 5.), [2 ** -.5, 2 ** -.5, 0., 0.]))))
    for step in range(220):
        for world in worlds:
            p = world.contact.hand('right')['position']
            at = world.hands()[1]['commandPosition'][0]
            drive(world, 'right', (min(at + .125, p[0] + 4.), 7., p[2] - (-.3 if step % 40 > 31 else 1.)))    # lifted over the steps
            world.tick()
        assert worlds[0].digest() == worlds[1].digest(), step
    hand = worlds[0].contact.hand('right')
    assert hand['position'][0] > 9. and hand['contact']
    assert bool(worlds[0].grid.removed_sub_samples) == bonded
