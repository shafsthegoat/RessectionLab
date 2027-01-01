"""Unit P2a of the resident native physics world: contact between instrument solids and anatomy, with the hand as a
force-limited driver (``Contact`` in ``physics/contact.hpp``).

Generated coupons: analytic indentation of a soft half-space by a flat-ended cylinder and a sphere-ended capsule
(solver-derived force from the contact rows, refinement and penalty sensitivity), loading and unloading on the
viscoelastic law, the stiff stop on bone at three speeds, sliding, a thin plate, the force cap on soft tissue, two tools
driven at each other, snapshot and restore mid-contact, and a source check that no rule names an instrument or a
material. On the real prepared start and the intact start (optional local data): the switched-off CUSA pressed past the
registered pial site deforms the cortex, a tool pushed at the intact skull stops, restore continues identically, the
tick thread runs no Python, and the tick's cost while indenting, resting and sliding (timings printed with the load).
Skipped when the extension is not built (``python -m resectionlab.build_physics_native``).
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab import physics_world
from resectionlab.surgical_state_stream import STOP_BODIES

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

from sandbox_start import SANDBOX_START  # noqa: E402

native = physics_world.module()
ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'testcases/outputs/physics-material-cache'
INTACT = ROOT / 'testcases/outputs/sandbox-20261213/world/ptnt9458-intact/intact-start.ressectionlab'
DOWN = [1., 0., 0., 0.]        # local +Z (toward tissue) along RAS -Z
E = 1000.                      # Pa
NU = .495
PRONY = ((1., .3), (.5, 20.))


# --- coupons ---------------------------------------------------------------------------------------------------------

def punch(a):
    """A flat-ended closed cylinder of radius ``a`` (the exact tube) behind a thinner shaft."""
    return dict(profileId='punch', parts=[dict(a0=[0, 0, -60], a1=[0, 0, 0], b0=[0, 0, -6], b1=[0, 0, 0], radius=.6 * a,
                                               role='shaft', form='shaft')],
                distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.,
                flatTube=dict(start=[0, 0, -6], end=[0, 0, 0], innerRadius=.25 * a, outerRadius=a, openBore=False))


def sphere(R):
    """A capsule whose distal end is a sphere of radius ``R`` touching the pose position."""
    return dict(profileId='sphere', parts=[dict(a0=[0, 0, -60], a1=[0, 0, 0], b0=[0, 0, -R], b1=[0, 0, 0], radius=R,
                                                role='working', form='probe-tip')],
                distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.)


def scene_of(size, *, spacing=1., cpe=2, young=E, prony=(), tools=(), margin=2, shape_labels=None, alpha=None, contact_revision=1,
             regions=None, fluid=None, drawn=False, extra_region=None):
    """Label 1 (soft, region 'brain') fills a block of ``size`` cells; RAS = (voxel + .5 - margin) * spacing, so the
    block spans [0, size * spacing] mm. ``shape_labels(labels, margin)`` may rewrite the labels (label 2 is bone)."""
    shape = tuple(int(n) + 2 * margin for n in size)
    labels = np.zeros(shape, np.uint16)
    labels[margin:margin + size[0], margin:margin + size[1], margin:margin + size[2]] = 1
    if shape_labels is not None:
        shape_labels(labels, margin)
    affine = np.eye(4) * spacing
    affine[3, 3] = 1.
    affine[:3, 3] = (.5 - margin) * spacing
    regions = regions or [{'id': 1, 'material': 'soft_tissue'}, {'id': 2, 'material': 'bone'}]
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
                'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
                'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [float(young)], 'poissonRatio': NU,
                         'prony': [list(p) for p in prony], 'cellsPerElement': cpe, 'slidingLabels': [2],
                         'tensileTearStrain': 0.}]}   # elastic coupons: no failure law (unit P2b tears above it)
    if contact_revision != 1:
        soft['contactRevision'] = contact_revision
    if extra_region is not None:
        soft['regions'].append(extra_region)
    if alpha is not None:
        soft['regions'][0].update(materialLaw='ogden-1', ogdenAlpha=[alpha])
    if drawn:
        soft['regions'][0]['drawnElements'] = True
    return native.Scene(labels, affine, regions, list(tools), material, soft, fluid=fluid)


def hands(right=None, left=None):
    out = {}
    for slot, spec in (('left', left), ('right', right)):
        if spec is None:
            out[slot] = {'instrument': '', 'position': [0., 0., 900.], 'quaternion': [0., 0., 0., 1.],
                         'inserted': False, 'active': False, 'parameters': {}}
        else:
            name, position = spec[:2]
            q = spec[2] if len(spec) > 2 else DOWN
            out[slot] = {'instrument': name, 'position': [float(v) for v in position],
                         'quaternion': [float(v) for v in q], 'inserted': True, 'active': False, 'parameters': {}}
    return out


def pose(p, q=DOWN):
    return {'position': [float(v) for v in p], 'quaternion': [float(v) for v in q]}


def move(world, slot, p, speed=15., q=DOWN):
    world.set_goal({'kind': 'move', 'slot': slot, 'pose': pose(p, q), 'speedMmPerSecond': float(speed)})


def place(world, slot, p, q=DOWN):
    world.set_goal({'kind': 'place', 'slot': slot, 'pose': pose(p, q)})


def stopped(world, slot='right'):
    """The anatomy the frame says the hand's tool meets: at the tip, along the shaft."""
    return tuple(STOP_BODIES[code] for code in next(h for h in world.hands() if h['slot'] == slot)['stopBodies'])[:2]


def instruments(world, slot='right'):
    """The other instrument it meets, at the same two ends."""
    return tuple(STOP_BODIES[code] for code in next(h for h in world.hands() if h['slot'] == slot)['stopBodies'])[2:]


def e_star(young=E):
    return young * 1e-6 / (1. - NU * NU)   # N/mm^2


# --- analytic indentation --------------------------------------------------------------------------------------------

def indentation(kind, d, *, cpe, coefficient=25., a=2., half=10., size=(48, 48, 32)):
    """The settled solver force (N) of a tool held at depth ``d`` below the free surface of a soft block whose active
    box (half widths ``half``, Robin far field on its faces) stands for a half-space; returns (force, analytic, ticks,
    elements)."""
    tool = dict(id='tool', toolShape=punch(a) if kind == 'flat' else sphere(a))
    scene = scene_of(size, cpe=cpe, tools=[tool])
    top = size[2] - .125                    # the outermost sub-sample centres
    centre = np.array([size[0] / 2., size[1] / 2., top])
    world = native.World(scene, hands(right=('tool', centre + [0., 0., 1.])))
    world.contact.set_parameters({'autoRegion': False, 'penaltyCoefficient': coefficient})
    world.soft.set_parameters({'maxElements': 20000})
    world.soft.declare('brain', centre, (half, half, half))
    place(world, 'right', centre - [0., 0., d])
    previous = None
    for n in range(1, 61):
        world.tick()
        force = world.contact.hand('right')['softForceN'][2]
        if previous is not None and abs(force - previous) < 1e-3 * abs(force):
            break
        previous = force
    report = world.soft.report('brain')
    assert report['converged']
    depth = top - world.contact.hand('right')['position'][2]
    analytic = (2. * a * e_star() * depth if kind == 'flat'
                else 4. / 3. * e_star() * math.sqrt(a) * depth ** 1.5)
    return force, analytic, n, report['elements']


@pytest.mark.parametrize('kind', ['flat', 'sphere'])
def test_indentation_of_a_half_space_against_the_analytic_force(kind):
    """Flat punch F = 2 a E d / (1 - nu^2), sphere (Hertz) F = 4/3 E* sqrt(R) d^1.5, radius 2 mm, at 0.25, 0.5 and
    1 mm, on 2 mm and 1 mm elements; the penalty doubled changes the force by less than 5 %. The 0.5 mm level is not
    run here: the soft solver does not converge on that box's five multigrid levels (reported with the unit)."""
    rows = {}
    for cpe in (2, 1):
        for d in (.25, .5, 1.):
            force, analytic, ticks, elements = indentation(kind, d, cpe=cpe)
            doubled = indentation(kind, d, cpe=cpe, coefficient=50.)[0]
            rows[cpe, d] = force / analytic - 1., doubled / force - 1.
            print(f'[P2a analytic] {kind} h {cpe} mm d {d} mm: F {force:.5f} N analytic {analytic:.5f} N error '
                  f'{rows[cpe, d][0]:+.3f}; penalty x2 {rows[cpe, d][1]:+.4f} ({ticks} ticks, {elements} elements)')
            assert abs(rows[cpe, d][1]) < .05
    # The Sandbox resolution (2 mm): within 25 % at every depth (measured +3 to +21 %).
    assert all(abs(rows[2, d][0]) < .25 for d in (.25, .5, 1.))
    # Refinement at the shallow depth moves toward the analytic value (at 1 mm depth the 1 mm mesh under-predicts:
    # inner nodes of the elements across the rim over-deflect; measured and reported, not corrected).
    assert abs(rows[1, .25][0]) < abs(rows[2, .25][0])


# --- the solver-derived force on the viscoelastic law ----------------------------------------------------------------

def soft_world(cap=10., *, prony=PRONY, a=2., size=(40, 40, 24)):
    tool = dict(id='probe', toolShape=sphere(a), couplingForceCapN=cap)
    scene = scene_of(size, prony=prony, tools=[tool])
    top = size[2] - .125
    centre = np.array([size[0] / 2., size[1] / 2., top])
    world = native.World(scene, hands(right=('probe', centre + [0., 0., 1.])))
    world.contact.set_parameters({'regionHalfMm': (10., 10., 10.)})
    return world, centre


def test_coordinate_batches_match_face_search_for_strides_and_element_boundaries(monkeypatch):
    world, centre = soft_world(size=(16, 16, 14))
    move(world, 'right', centre - [0., 0., 1.], speed=5.)
    for _ in range(12):
        world.tick()
    saved = world.snapshot()
    nodes = world.soft.nodes('brain')['rest']
    assert len(nodes) and world.soft.report('brain')['maxDisplacementMm'] > 0.
    rng = np.random.default_rng(824)
    points = np.concatenate([nodes, np.nextafter(nodes, -np.inf), np.nextafter(nodes, np.inf),
                             rng.uniform(-10., 32., (3500, 3))])
    results = []
    for flags in ('', 'soft-copy-points,soft-face-search,soft-repeat-ranges'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', flags)
        copy, _ = soft_world(size=(16, 16, 14))
        copy.restore(saved)
        rows = []
        for query in (copy.soft.displacement_at, copy.soft.deformed):
            for x in (points, points[::-3], points.astype(np.float32), points[:0]):
                values = query('brain', x)
                assert values.shape == x.shape and values.dtype == np.float64
                rows.append(values.tobytes())
            with pytest.raises(ValueError, match='points must be'):
                query('brain', points[:, :2])
        assert copy.snapshot() == saved
        results.append(rows)
    assert results[0] == results[1]


def test_way_query_batches_preserve_deformed_samples_labels_and_read_only_state(monkeypatch):
    tissue, centre = soft_world(size=(16, 16, 14))
    move(tissue, 'right', centre - [0., 0., 1.5], speed=5.)
    for _ in range(12):
        tissue.tick()
    assert tissue.soft.report('brain')['maxDisplacementMm'] > 0.
    bone, top = bone_world()

    for world, point in [(tissue, centre), (bone, np.array([10., 10., top]))]:
        saved = world.snapshot()
        for axis in [(0., 0., -1.), (.2, -.1, -1.)]:
            for deformed in (False, True):
                args = ('right', tuple(point + [0., 0., 8.]), axis, tuple(DOWN), 11.)

                def query(paths):
                    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
                    answer = world.way_query(*args, deformed=deformed)
                    assert answer['status'] == 'ok' and answer['samples'] > 0
                    if world is tissue:
                        assert answer['softSamples'] > 0
                    else:
                        assert answer['blockKind'] == 'stiff' and answer['label'] == 2
                    return {k: v for k, v in answer.items() if k not in ('ms', 'phaseMs')}

                assert query('') == query('way-cell-samples')
        assert world.snapshot() == saved


def test_contact_row_origins_identify_the_hand_and_material_sample():
    world, centre = soft_world()
    move(world, 'right', centre - [0., 0., 1.5], speed=5.)
    for _ in range(10):
        world.tick()
    origins = world.contact.row_origins(0)
    assert origins and len(origins) == len(world.soft.report('brain')['contactForces'])
    for slot, placed, cell, sub, interior in origins:
        assert slot == 1 and not placed and 0 <= sub < 64
        assert world.grid.occupied(cell, sub)


def test_force_comes_from_the_rows_and_unloading_shows_hysteresis():
    world, centre = soft_world()
    move(world, 'right', centre - [0., 0., 1.5], speed=5.)
    loading, unloading = [], []
    for _ in range(40):
        world.tick()
        hand = world.contact.hand('right')
        rows = world.soft.report('brain')['contactForces']
        normals = world.contact.row_sources(0)['normal']
        from_rows = -(np.asarray(rows)[:, None] * normals).sum(axis=0) if len(rows) else np.zeros(3)
        np.testing.assert_allclose(hand['softForceN'], from_rows, rtol=1e-12, atol=1e-15)
        loading.append((centre[2] - hand['position'][2], hand['softForceN'][2]))
    assert hand['soft'] and hand['contact'] and hand['rows'] > 0 and hand['softForceN'][2] > 0.
    assert stopped(world) == (None, None) and world.hands()[1]['stiffForceN'] == 0.     # tissue that yields stops nothing
    move(world, 'right', centre + [0., 0., 1.], speed=5.)
    for _ in range(40):
        world.tick()
        hand = world.contact.hand('right')
        unloading.append((centre[2] - hand['position'][2], hand['softForceN'][2]))
    # At the same depth on the way out the force is lower (relaxation of the Prony branches), and it returns to zero.
    depth_in, force_in = np.asarray(sorted(loading)).T
    pairs = [(f, float(np.interp(d, depth_in, force_in))) for d, f in unloading if .3 < d < 1.4]
    assert pairs and all(f_out < f_in for f_out, f_in in pairs)
    assert unloading[-1][1] == 0. and not world.contact.hand('right')['contact']
    print(f'[P2a hysteresis] peak {max(f for _, f in loading):.5f} N; load/unload at equal depth '
          + ', '.join(f'{fi:.5f}/{fo:.5f}' for fo, fi in pairs[:3]))


# --- stiff stop ------------------------------------------------------------------------------------------------------

def bone_world(*, plate=None, cap=10., rate=40.):
    """A bone block (label 2) with its top face at z = 10 mm, or a ``plate`` mm thick plate whose top is at
    z = 5 + plate, and no soft tissue in reach."""
    def labels(lab, m):
        lab[lab == 1] = 0
        if plate is None:
            lab[m:m + 20, m:m + 20, m:m + 10] = 2
        else:
            lab[m:m + 20, m:m + 20, m + 5:m + 5 + plate] = 2
    tool = dict(id='probe', toolShape=sphere(1.), couplingForceCapN=cap)
    scene = scene_of((20, 20, 12), tools=[tool], shape_labels=labels)
    top = 10. if plate is None else 5. + plate
    world = native.World(scene, hands(right=('probe', (10., 10., top + 2.))), rate)
    return world, top


@pytest.mark.parametrize('speed', [5., 15., 50.])
def test_a_tool_driven_into_bone_stops_at_the_cap_and_backs_out_at_once(speed):
    """Goals are capped at 15 mm/s, so 50 mm/s is the same travel per tick at 12 Hz (1.25 mm per tick)."""
    rate = 40. if speed <= 15. else 40. * 15. / speed
    world, top = bone_world(rate=rate)
    move(world, 'right', (10., 10., top - 8.), speed=min(speed, 15.))
    deepest, forces, codes = 0., [], set()
    for _ in range(int(rate * 12. / min(speed, 15.)) + 40):
        result = world.tick()
        hand = world.contact.hand('right')
        deepest = max(deepest, hand['deepestStiffMm'])
        forces.append(float(np.linalg.norm(hand['forceN'])))
        codes |= {o['reasonCode'] for o in result['outcomes'] if o['status'] == 'partial'}
    surface = top - .125                      # the outermost bone sub-sample centres
    tip = hand['position'][2]
    assert deepest <= .1 and surface - tip <= .1
    assert max(forces) <= 10. + 1e-9 and forces[-1] == pytest.approx(10.) and -hand['forceN'][2] > 9.9
    assert hand['limited'] and hand['stiff'] and codes == {'CONTACT_FORCE_LIMIT'}
    frame = {h['slot']: h for h in world.hands()}['right']
    assert frame['contact'] and frame['limited'] and np.linalg.norm(frame['contactForceN']) == pytest.approx(10.)
    assert stopped(world) == ('bone', None) and frame['stiffForceN'] == pytest.approx(10.)      # all of it bone's
    # Backing out: the held command is at the cap's offset, so the force drops on the next tick.
    move(world, 'right', (10., 10., top + 5.), speed=15.)
    world.tick()
    after = world.contact.hand('right')
    assert -after['forceN'][2] < 10. - .5 and not after['limited']
    print(f'[P2a stiff stop] {speed} mm/s: deepest {deepest:.4f} mm, tip {surface - tip:+.4f} mm below the surface, '
          f'force {forces[-1]:.3f} N, next tick after backing out {-after["forceN"][2]:.3f} N')


def test_a_moved_body_stops_a_tool_where_it_is_posed():
    """Contact 14 (movedBodyRevision 3): bone cells owned by an exposure body and posed 6 mm above their bed stop the tip there and the
    shaft from the side, block the straight way, and survive a snapshot. A shaft leaned on their edge turns away, along and about itself
    and slides, and stops when turned on into it; under revision 2 the lean held it. A world without the declaration keeps contact 12
    and passes."""
    world, top = bone_world()
    cells = world.grid.cells_with_material([0, 0, 0], [200, 200, 200])
    cells = cells[[round(world.grid.sample_centre(int(c), 0)[2] + .375, 6) == top - .5 for c in cells]]
    for c in cells:
        world.grid.set_owner(int(c), 1)
    lifted = np.array([np.add(world.grid.sample_centre(int(c), 0), .375) for c in cells]) + [0., 0., 6.]
    move(world, 'right', (10., 10., top + 10.))
    for _ in range(20):
        world.tick()
    before = world.snapshot()
    world.contact.set_moved_bodies(lifted, cells)
    assert world.contact.moved_body_revision == 3
    way = world.way_query('right', (10., 10., top + 10.), (0., 0., -1.), tuple(DOWN), 10.)
    assert not way['clear'] and way['blockKind'] == 'stiff' and way['label'] == 2
    for key in ('firstStiff', 'blockedAt'):
        assert way[key + 'Cell'] in cells
        assert top + 5 < way[key + 'Ras'][2] < top + 6
    move(world, 'right', (10., 10., top))
    for _ in range(60):
        world.tick()
    hand = world.contact.hand('right')
    assert hand['stiff'] and hand['deepestStiffMm'] <= .1 and top + 5.875 - .1 <= hand['position'][2] <= top + 6.
    again = bone_world()[0]
    again.restore(world.snapshot())
    for w in (world, again):
        move(w, 'right', (10., 30., top + 5.))      # pushed on and across: the slab's face still carries it
        for _ in range(30):
            w.tick()
    assert again.digest() == world.digest() and world.contact.hand('right')['deepestStiffMm'] <= .1

    def leaned(q, across, along):      # the shaft's slope over the slab's edge and along it changed by these
        shaft = Rotation.from_quat(q).apply([0., 0., -1.])
        want = shaft / shaft[2] + [across, along, 0.]
        turn, _ = Rotation.align_vectors([want / np.linalg.norm(want)], [shaft])
        return (turn * Rotation.from_quat(q)).as_quat()

    def asked(w, p, q, ticks=60):
        w.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose(p, q), 'speedMmPerSecond': 15., 'angularDegPerSecond': 30.,
                    'parameters': {'releasePush': 1.}})
        for _ in range(ticks):
            w.tick()
        hand = w.contact.hand('right')
        assert hand['deepestStiffMm'] <= .05 + 1e-9
        return hand, np.degrees((Rotation.from_quat(hand['quaternion']) * Rotation.from_quat(q).inv()).magnitude())

    for revision in (2, 3):
        edge = bone_world()[0]
        edge.restore(before)
        edge.contact.set_moved_bodies(lifted, cells, revision)
        beside = np.array([-2., 10., top])
        for p in ([-6., 10., top + 10.], [-6., 10., top], beside):
            asked(edge, p, DOWN)
        hand, short = asked(edge, beside, leaned(DOWN, .9, .05))
        assert hand['stiff'] and short > 20.        # the shaft stands on the edge, the hand's turn wound up against it
        assert stopped(edge) == (None, 'bone') and np.isnan(edge.hands()[1]['stiffForceN'])     # what a held turn presses with: UNKNOWN
        at, q, held = np.array(hand['position']), hand['quaternion'], edge.snapshot()
        about = (Rotation.from_quat(q) * Rotation.from_euler('z', 30., degrees=True)).as_quat()
        for goal in (leaned(q, 0., .4), leaned(q, 0., -.4), about):
            edge.restore(held)
            short = asked(edge, at, goal)[1]
            assert short < .1 or revision == 2
        assert (short > 29.) == (revision == 2)     # about itself, asked last: held under revision 2
        edge.restore(held)
        assert asked(edge, at, leaned(q, -.3, 0.))[1] < .1
        edge.restore(held)
        hand, short = asked(edge, at, leaned(q, .3, 0.))
        assert short > 13. and np.linalg.norm(np.subtract(hand['position'], at)) < .15
        if revision == 3:
            edge.restore(held)
            assert asked(edge, at + [0., 4., 0.], q)[0]['position'][1] == pytest.approx(at[1] + 4., abs=.1)
    free = bone_world()[0]
    free.restore(before)
    assert free.contact.moved_body_revision == 1
    move(free, 'right', (10., 10., top))
    for _ in range(60):
        free.tick()
    assert free.contact.hand('right')['position'][2] < top + 5.


def pushed_and_held():
    """A probe pushed 8 mm into bone, then let go for a second: the hand still leans on it at its 10 N cap."""
    world, top = bone_world()
    move(world, 'right', (10., 10., top - 8.))
    for _ in range(80):
        world.tick()
    world.cancel_goal('right')
    for _ in range(40):
        world.tick()
    assert np.linalg.norm(world.contact.hand('right')['forceN']) == pytest.approx(10.)
    return world


@pytest.mark.parametrize('projection', [3, 4, 5])
def test_a_shaft_leaned_on_bone_rolls_and_turns_along_the_edge(monkeypatch, projection):
    """Contact 15 (projectionRevision 4): a shaft wound up against a bone edge rolls about itself and turns along the edge, and still
    stops when turned on into it. Under revision 3 the lean holds it."""
    monkeypatch.setenv('RESECTIONLAB_NATIVE_PROJECTION', str(projection))
    world, top = bone_world()
    beside = [-2., 10., top - 6.]

    def shaft(across, along):           # the handle's slope over the edge and along it
        want = np.array([across, along, 1.])
        turn, _ = Rotation.align_vectors([want / np.linalg.norm(want)], [[0., 0., 1.]])
        return turn * Rotation.from_quat(DOWN)

    def asked(p, q, ticks=60):          # the hand and the degrees it stays short of what was asked
        world.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose(p, q.as_quat()), 'speedMmPerSecond': 15.,
                        'angularDegPerSecond': 30., 'parameters': {'releasePush': 1.}})
        for _ in range(ticks):
            world.tick()
            assert world.contact.hand('right')['deepestStiffMm'] <= .05 + 1e-9
        hand = world.contact.hand('right')
        return hand, np.degrees((Rotation.from_quat(hand['quaternion']) * q.inv()).magnitude())

    for p in ([-6., 10., top + 10.], [-6., 10., top - 6.], beside):
        asked(p, shaft(0., 0.))
    hand, short = asked(beside, shaft(1.2, .05), 120)
    assert hand['stiff'] and short > 20.
    at, q, held = hand['position'], Rotation.from_quat(hand['quaternion']), world.snapshot()
    handle = q.apply([0., 0., -1.])
    across, along = handle[:2] / handle[2]
    for goal, turn in ((q * Rotation.from_euler('z', 30., degrees=True), 29.), (shaft(across, along + .4), 20.)):
        world.restore(held)
        assert world.contact.parameters()['projectionRevision'] == projection
        short = asked(at, goal)[1]
        assert short < 1. if projection >= 4 else short > turn
    world.restore(held)
    hand, short = asked(at, shaft(across + .4, along))
    assert hand['stiff'] and short > 10. and np.linalg.norm(np.subtract(hand['position'], at)) < .15


@pytest.mark.parametrize('goal, waits', [
    (dict(kind='withdraw'), 14), (dict(kind='steer', velocityMmPerSecond=[0., 0., 5.]), 41),
    (dict(kind='move', pose=pose((10., 10., 20.)), speedMmPerSecond=5.), 41)])
def test_pulling_back_moves_a_leaning_tool_at_once(goal, waits):
    """The hand's lean is 5 mm of command beyond the tool. A goal that declares ``releasePush`` drops the part it pulls
    against, so the tool leaves in its first tick; without it (every earlier recording) the command walks back first."""
    for parameters, expected in ({}, waits), (dict(releasePush=1.), 1):
        world = pushed_and_held()
        start = world.contact.hand('right')['position'][2]
        world.set_goal(dict(goal, slot='right', parameters=parameters))
        ticks = 0
        while world.contact.hand('right')['position'][2] - start < .05:
            world.tick()
            ticks += 1
        assert ticks == expected
        step = world.contact.hand('right')['position'][2] - start
        assert step <= (.375 if goal['kind'] == 'withdraw' else .125) + 1e-9   # never faster than it was steered


@pytest.mark.parametrize('coalesced', [False, True])
def test_cancelled_velocity_releases_stored_push_without_moving_the_tip(coalesced):
    """A last direction change and key-up can arrive together before the next tick."""
    for revision in (1, 2, 3, 4):
        world = pushed_and_held()
        spec = dict(kind='steer', slot='right', velocityMmPerSecond=[0., 0., -5.],
                    parameters=dict(steerReleaseRevision=revision))
        world.set_goal(spec)
        world.tick()
        if coalesced:
            world.set_goal(dict(spec, velocityMmPerSecond=[0., 5., 0.]))
        start = world.hands()[1]['position']
        before = world.snapshot()
        for _ in range(2):
            assert world.cancel_goal('right')
            np.testing.assert_array_equal(world.hands()[1]['position'], start)
            world.tick()
            np.testing.assert_allclose(world.hands()[1]['position'], start, atol=1e-8)
            force = np.linalg.norm(world.contact.hand('right')['forceN'])
            assert force == pytest.approx(0. if revision >= 2 else 10., abs=1.e-8)
            world.restore(before)


@pytest.mark.parametrize('revision', [3, 4])
def test_cancel_free_position_approach_at_its_achieved_pose(revision):
    w = pushed_and_held()
    h = w.hands()[1]
    goal = dict(kind='move', slot='right', parameters={'steerReleaseRevision': revision},
                pose=pose(np.subtract(h['commandPosition'], [0., 0., 5.]), h['quaternion']))
    w.set_goal(goal)
    w.tick()
    assert w.cancel_goal('right')
    stopped = w.hands()[1]
    if revision == 4:
        assert stopped['position'] == stopped['commandPosition']
        assert stopped['quaternion'] == stopped['commandQuaternion']
    w.tick()
    assert np.linalg.norm(w.contact.hand('right')['forceN']) == pytest.approx(0. if revision == 4 else 10., abs=1e-8)


@pytest.mark.parametrize('redirect', [False, True])
def test_cancel_dissipates_only_the_first_recoil_and_yields_to_a_new_input(redirect):
    w, _ = soft_world(size=(16, 16, 16))
    steer = dict(kind='steer', slot='right', velocityMmPerSecond=[0., 0., -5.])
    w.set_goal(steer)
    for _ in range(10):
        w.tick()
    before = w.snapshot()
    answers = []
    for revision in (2, 3):
        w.restore(before)
        w.set_goal(dict(steer, parameters=dict(steerReleaseRevision=revision)))
        assert w.cancel_goal('right')
        if redirect:
            w.set_goal(dict(steer, velocityMmPerSecond=[2., 0., 0.]))
        pending = w.snapshot()
        for attempt in range(2):
            if attempt:
                w.restore(pending)
                assert w.snapshot() == pending
            w.tick()
            hand = w.contact.hand('right')
            assert np.linalg.norm(hand['softForceN']) > 0.
            if attempt:
                assert w.snapshot() == answers[-1][0]
            else:
                answers.append((w.snapshot(), hand))
        w.tick()
        assert np.linalg.norm(w.contact.hand('right')['forceN']) > 0.
    (_, a), (_, b) = answers
    np.testing.assert_array_equal(a['position'], b['position'])
    np.testing.assert_array_equal(a['softForceN'], b['softForceN'])
    assert np.linalg.norm(a['forceN']) > 0.
    np.testing.assert_array_equal(b['forceN'], a['forceN'] if redirect else np.zeros(3))


def test_releasing_a_push_keeps_what_the_new_goal_does_not_pull_against():
    for velocity in [0., 0., -5.], [5., 0., 0.]:      # pushing on, and along the bone
        worlds = pushed_and_held(), pushed_and_held()
        for world, parameters in zip(worlds, ({}, dict(releasePush=1.))):
            world.set_goal(dict(kind='steer', slot='right', velocityMmPerSecond=velocity, parameters=parameters))
            world.tick()
        a, b = (world.contact.hand('right') for world in worlds)
        np.testing.assert_array_equal(a['forceN'], b['forceN'])
        np.testing.assert_array_equal(a['position'], b['position'])


def _steps(world, slot, ticks):
    world.tick()
    last, out = np.array(world.contact.hand(slot)['position']), []
    for _ in range(ticks):
        world.tick()
        p = np.array(world.contact.hand(slot)['position'])
        out.append(p - last)
        last = p
    return np.array(out)


@pytest.mark.parametrize('revision', [1, 3])
def test_a_probe_steered_into_stiff_tissue_is_not_thrown_out_and_back(revision):
    """A first touch had no measured tangent, so the reaction of one tick threw the tool out of the tissue and the command
    brought it back in the next: a cutter beside a loaded retractor moved 2 mm every other tick and cut nothing."""
    tool = dict(id='probe', toolShape=sphere(1.), couplingForceCapN=10.)
    world = native.World(scene_of((8, 8, 8), tools=[tool], young=5e6), hands(right=('probe', [4., 4., 8.2])), 40.)
    world.contact.set_parameters({'autoRegion': False, 'projectionRevision': revision})
    world.soft.declare('brain', (4., 4., 4.), (5., 5., 5.))
    world.soft.set_dirichlet('brain', 1, (4., 4., 4.), (5., 5., 5.), (0., 0., 0.))
    world.set_goal(dict(kind='steer', slot='right', velocityMmPerSecond=[0., 0., -5.]))
    steps = _steps(world, 'right', 40)[:, 2]
    assert (steps.max() > .5) == (revision == 1)
    if revision == 3:
        assert np.abs(steps).max() <= .125 + 1e-9
        assert world.contact.hand('right')['contact']


def _tools(right, left, revision):
    scene = scene_of((20, 20, 12), tools=[dict(id='probe', toolShape=sphere(1.))],
                     shape_labels=lambda lab, m: lab.__setitem__(lab == 1, 0))
    world = native.World(scene, hands(left=('probe', *left), right=('probe', *right)))
    world.contact.set_parameters({'projectionRevision': revision})
    return world


@pytest.mark.parametrize('revision', [2, 3])
def test_a_tool_slides_down_the_other_hands_tool(revision):
    """The left shaft lies across the way and falls 45 degrees: the right probe slides down along it, 0.125 mm a tick at most
    besides the recovery; before, it stood where it touched until the other hand moved."""
    s, c = np.sin(np.radians(67.5)), np.cos(np.radians(67.5))      # the shaft's axis (0, 0, 1) turned about y: up and towards -x
    world = _tools(((6., 10., 22.),), ((16., 10., 8.), (0., s, 0., c)), revision)
    world.set_goal(dict(kind='steer', slot='right', velocityMmPerSecond=[0., 0., -5.]))
    steps = _steps(world, 'right', 160)
    assert world.tool_distance() > -.05 and np.linalg.norm(steps, axis=1).max() <= .175 + 1e-6
    assert (world.contact.hand('right')['position'][0] > 8.) == (revision == 3)


@pytest.mark.parametrize('revision', [2, 3])
def test_a_dropped_lean_is_not_caught_up_in_one_tick(revision):
    """Pulled back, a tool that leaned on the other one obliquely drops the opposed part of its lean at once; the sideways rest
    of it (1.5 mm of a cutter that had stood on a blade) followed in the same tick."""
    world = _tools(((4., 10., 20.),), ((8., 10., 20.),), revision)
    world.set_goal(dict(kind='steer', slot='right', velocityMmPerSecond=[10., 0., -5.]))
    for _ in range(40):
        world.tick()
    before = np.array(world.contact.hand('right')['position'])
    assert world.contact.hand('right')['tool']
    world.set_goal(dict(kind='steer', slot='right', velocityMmPerSecond=[-5., 0., 0.], parameters=dict(releasePush=1.)))
    world.tick()
    largest = np.linalg.norm(world.contact.hand('right')['position'] - before)
    assert (largest > .5) == (revision == 2)
    assert revision == 2 or largest <= .175 + 1e-6


@pytest.mark.parametrize('projection', [4, 5])
def test_a_turn_to_the_side_leaves_the_other_tool_at_once(projection):
    """A retractor leaned on the sucker's shaft to the force cap, then leaned to the side, stood still while the command walked around
    the old lean. Under ``turnReleaseRevision`` 2 it leaves in its first tick at the steered speed, and still stops when turned on into it."""
    down = Rotation.from_quat(DOWN)

    def press(world, across, along, ticks, **parameters):
        want = np.array([across, along, 1.])
        turn, _ = Rotation.align_vectors([want / np.linalg.norm(want)], [[0., 0., 1.]])
        turned = []
        for _ in range(ticks):         # a held key renews its goal every tick
            at = world.contact.hand('left')
            world.set_goal({'kind': 'move', 'slot': 'left', 'pose': pose(at['position'], (turn * down).as_quat()), 'speedMmPerSecond': 5.,
                            'angularDegPerSecond': 30., 'parameters': {'releasePush': 1., **parameters}})
            world.tick()
            hand = world.contact.hand('left')
            turned.append(np.degrees((Rotation.from_quat(hand['quaternion']) * Rotation.from_quat(at['quaternion']).inv()).magnitude()))
        return turned

    for parameters, free in (({}, False), (dict(turnReleaseRevision=1.), False), (dict(turnReleaseRevision=2.), True)):
        world = _tools(((10., 10., 8.),), ((7.8, 10., 8.),), projection)
        world.tick()                   # both tools are followed before one turns
        press(world, .5, 0., 30, **parameters)
        hand = world.contact.hand('left')
        assert hand['tool'] and hand['limited'] and not hand['stiff'] and hand['offsetRad'] == pytest.approx(.15)
        held = world.snapshot()
        turned = press(world, 0., .4, 20, **parameters)
        assert world.tool_distance() > -1e-6
        if free:                       # its first step includes what of the old lean pointed that way: none here
            assert .3 < turned[0] <= .75 + 1e-6 and np.allclose(turned[1:], .75, atol=1e-6)
        else:
            assert max(turned[:8]) < .05
        world.restore(held)
        assert max(press(world, .6, 0., 10, **parameters)) < .05
        hand = world.contact.hand('left')
        assert hand['tool'] and hand['offsetRad'] == pytest.approx(.15) and world.tool_distance() > -1e-6
    with pytest.raises(ValueError, match='turnReleaseRevision'):
        press(world, 0., .4, 1, turnReleaseRevision=3.)


def test_a_tool_slides_along_bone():
    world, top = bone_world()
    move(world, 'right', (10., 10., top + .5))
    for _ in range(20):
        world.tick()
    move(world, 'right', (16., 10., top - 2.), speed=10.)   # mostly into the bone, partly along it
    for _ in range(80):
        world.tick()
    hand = world.contact.hand('right')
    assert hand['position'][0] > 15.5 and hand['deepestStiffMm'] <= .1
    assert abs(hand['position'][2] - (top - .125)) < .2


@pytest.mark.parametrize('reference_path', ['contact-repeated-cover-cells', 'contact-all-cell-samples'])
def test_overlapping_contact_cover_matches_every_station_box(monkeypatch, reference_path):
    def labels(lab, margin):
        lab[lab == 1] = 0
        lab[margin:margin + 12, margin:margin + 10, margin:margin + 6] = 2
        lab[margin:margin + 12, margin + 10:margin + 12, margin:margin + 6] = 1
        lab[margin + 7:margin + 9, margin + 4:margin + 7, margin + 6] = 2

    tools = [dict(id='punch', toolShape=punch(1.25)), dict(id='probe', toolShape=sphere(.75))]
    scene = scene_of((12, 12, 8), tools=tools, shape_labels=labels, spacing=.75)
    commands = hands(left=('punch', (1., 4., 5.)), right=('probe', (8., 4.5, 5.)))
    monkeypatch.delenv('RESECTIONLAB_REFERENCE_PATHS', raising=False)
    optimized = native.World(scene, commands)
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', reference_path)
    reference = native.World(scene, commands)
    saw_stiff = saw_samples = saw_motion = False
    for tick in range(49):
        for world in (optimized, reference):
            if tick == 0:
                move(world, 'left', (8.6, 4., 3.5), q=[.9659258262890683, 0., .25881904510252074, 0.])
                move(world, 'right', (1., 4.5, 4.25))
            elif tick == 12:
                world.grid.clear((9 * 16 + 6) * 12 + 8, (1 << 64) - 1)
            elif tick == 24:
                move(world, 'right', (7., 7.5, 4.), q=[.8660254037844386, .5, 0., 0.])
            elif tick == 36:
                world.restore(world.snapshot())
                place(world, 'left', (-1., 5., 5.))
            world.tick()
        left = optimized.contact.hand('left')
        saw_stiff |= left['stiff']
        saw_motion |= left['movedMm'] > 0.
        saw_samples |= optimized.contact.timing()['stiffSamples'] > 0
        assert optimized.contact.timing()['stiffSamples'] == reference.contact.timing()['stiffSamples']
        assert optimized.contact.timing()['substeps'] == reference.contact.timing()['substeps']
        assert optimized.snapshot() == reference.snapshot(), tick
    assert saw_stiff and saw_samples and saw_motion


def test_a_thin_plate_is_not_tunnelled():
    world, top = bone_world(plate=1, rate=12.)     # 1.25 mm per tick against a 1 mm plate
    move(world, 'right', (10., 10., 0.))
    for _ in range(40):
        world.tick()
    hand = world.contact.hand('right')
    assert hand['position'][2] > top - .25 and hand['deepestStiffMm'] <= .1


# --- the force cap on soft tissue ------------------------------------------------------------------------------------

@pytest.mark.parametrize('prony, ticks', [
    ((), 160),
    pytest.param(PRONY, 160, marks=pytest.mark.xfail(
        strict=True, raises=AssertionError, reason='Viscous pushback on retry changes the 3 mN reaction by 4.650 mN in ticks 121–160')),
    ((), 260), (PRONY, 260),
], ids=['elastic-160', 'viscoelastic-160', 'elastic-260', 'viscoelastic-260'])
def test_a_low_cap_stops_the_tool_where_the_tissue_pushes_back_with_the_cap(prony, ticks):
    cap = .003
    world, centre = soft_world(cap, prony=prony)
    move(world, 'right', centre - [0., 0., 6.], speed=5.)
    forces = []
    for _ in range(ticks):
        world.tick()
        forces.append(world.contact.hand('right')['softForceN'][2])
    hand = world.contact.hand('right')
    forces = np.asarray(forces)
    assert abs(forces[-1] / cap - 1.) < .05
    assert hand['limited'] and centre[2] - hand['position'][2] < 6.
    if ticks == 160:
        assert np.abs(np.diff(forces[-40:])).max() < .01 * cap
        return
    # Every two seconds or so the stopped tool tries a further 0.125 mm and is pushed back. Failure revision 7's viscosity
    # doubles the tissue's push in that tick (6.3 mN measured; 4.0 before) and the push settles in 18 ticks (2 before).
    rest = np.abs(np.diff(forces, prepend=forces[0]))
    between = [k for k in range(100, 260) if forces[k - 20:k + 1].max() <= 1.05 * cap]
    assert forces.max() < 2.3 * cap
    assert len(between) >= 60 and rest[between].max() < .01 * cap
    print(f'[P2a soft cap] {len(prony) and "viscoelastic" or "elastic"}: reaction {forces[-1]:.6f} N for cap {cap} N, '
          f'peak {forces.max():.6f} N, tick-to-tick variation between tries {rest[between].max():.2e} N, depth {centre[2] - hand["position"][2]:.3f} mm')


# --- tool against tool -----------------------------------------------------------------------------------------------

def test_two_tools_driven_at_each_other_stop_apart():
    tools = [dict(id='probe', toolShape=sphere(1.))]
    scene = scene_of((20, 20, 12), tools=tools, shape_labels=lambda lab, m: lab.__setitem__(lab == 1, 0))
    world = native.World(scene, hands(left=('probe', (4., 10., 20.)), right=('probe', (16., 10., 20.))))
    move(world, 'left', (16., 10., 20.), speed=10.)
    move(world, 'right', (4., 10., 20.), speed=10.)
    for _ in range(80):
        world.tick()
        assert world.tool_distance() > -.05
    left, right = world.contact.hand('left'), world.contact.hand('right')
    assert left['tool'] or right['tool']
    assert 'otherInstrument' in instruments(world, 'left') and 'otherInstrument' in instruments(world, 'right')
    assert right['position'][0] - left['position'][0] > 1.9


def test_an_instrument_touched_without_load_is_named_and_a_restored_world_names_nothing_until_it_ticks():
    scene = scene_of((20, 20, 12), tools=[dict(id='probe', toolShape=sphere(1.))], shape_labels=lambda lab, m: lab.__setitem__(lab == 1, 0))
    world = native.World(scene, hands(left=('probe', (4., 10., 20.)), right=('probe', (8., 10., 20.))))
    move(world, 'right', (5., 10., 20.))
    for _ in range(60):
        world.tick()
    right = world.hands()[1]
    assert instruments(world) == ('otherInstrument', None) and right['stiffForceN'] == pytest.approx(np.linalg.norm(right['contactForceN'])) and right['stiffForceN'] > 1.
    world.restore(world.snapshot())
    assert stopped(world) == instruments(world) == (None, None) and np.isnan(world.hands()[1]['stiffForceN'])
    world.tick()
    assert stopped(world) == (None, None) and instruments(world) == ('otherInstrument', None)
    move(world, 'right', right['position'], speed=5.)
    for _ in range(120):
        world.tick()
    assert not world.contact.hand('right')['tool'] and world.tool_distance() < .05
    assert instruments(world) == instruments(world, 'left') == ('otherInstrument', None) and world.hands()[1]['stiffForceN'] == 0.


def vessel_scene(kind=2, bone=False):
    """A vessel (label 2) across y at x 14-16 mm, 8 mm above a tip at z 6, in air; with ``bone`` a bone bar 4 mm lower, flush with it."""
    def labels(lab, m):
        lab[lab == 1] = 0
        lab[m + 14:m + 16, :, m + 14:m + 16] = 2
        if bone:
            lab[m + 14:m + 16, :, m + 10:m + 12] = 3
    regions = [{'id': 1, 'material': 'soft_tissue'}, {'id': 2, 'material': 'vessel'}, {'id': 3, 'material': 'bone'}]
    return scene_of((20, 20, 18), tools=[dict(id='probe', toolShape=sphere(1.), holdingForceN=20.)], shape_labels=labels, regions=regions,
                    fluid={'segments': [], 'vesselLabels': {2: kind}, 'numbers': {}, 'provenanceJson': '{}'})


@pytest.mark.parametrize('kind, name', [(2, 'vein'), (1, 'artery'), (0, 'vessel')])
def test_the_frame_names_the_vessel_against_the_shaft(kind, name):
    """A shaft drawn sideways onto a vessel, then along it onto the other hand's: both are named, and share the hand's force."""
    world = native.World(vessel_scene(kind), hands(right=('probe', (10., 10., 6.)), left=('probe', (13., 15., 10.))))
    world.tick()
    assert stopped(world) == (None, None)
    move(world, 'right', (15., 10., 6.))
    for _ in range(40):
        world.tick()
    hand = world.hands()[1]
    assert stopped(world) == (None, name) and instruments(world) == (None, None) and hand['softReactionN'] == 0.
    assert hand['stiffForceN'] == pytest.approx(np.linalg.norm(hand['contactForceN'])) and hand['stiffForceN'] > 1.
    move(world, 'right', (15., 16., 6.))
    world.tick()
    assert stopped(world) == (None, name) and np.isnan(world.hands()[1]['stiffForceN'])    # sliding along it: not at rest, UNKNOWN
    for _ in range(80):
        world.tick()
    assert world.hands()[1]['stiffForceN'] > hand['stiffForceN']
    assert stopped(world) == (None, name) and instruments(world) == (None, 'otherInstrument')


@pytest.mark.parametrize('bone', [False, True])
@pytest.mark.parametrize('clear, name', [(.02, 'vein'), (.3, None)])
def test_a_shaft_at_rest_on_a_vein_without_load_is_named_through_a_hold(clear, name, bone):
    """Never pressed: ``clear`` mm from the vein's outermost sample centres (14.125 mm). A bone beside it, as near, does not hide the vein."""
    world = native.World(vessel_scene(bone=bone), hands(right=('probe', (10., 10., 6.))))
    move(world, 'right', (13.125 - clear, 10., 6.))
    for _ in range(40):
        world.tick()
    assert stopped(world) == (None, name) and world.hands()[1]['stiffForceN'] == 0. and not world.contact.hand('right')['limited']
    world.set_goal({'kind': 'hold', 'slot': 'right'})
    for _ in range(100):
        world.tick()
        hand = world.hands()[1]
        # Held, the arm shares what load there is: UNKNOWN on the vein, none clear of it.
        assert stopped(world) == (None, name) and (np.isnan(hand['stiffForceN']) if name else hand['stiffForceN'] == 0.)
    assert world.grasp.placed()[0]['attached']


def test_a_loose_piece_on_bone_is_named_and_is_no_stiff_contact():
    scene = scene_of((20, 20, 12), tools=[dict(id='probe', toolShape=sphere(1.))], shape_labels=lambda lab, m: lab.__setitem__(lab == 1, 0))
    world = native.World(scene, hands(right=('probe', (10., 10., 9.))))
    world.rigid.add(7, .02, np.eye(3) * (.4 * .02 * .25), [dict(kind='sphere', centre=[0, 0, 0], radius=.5)], position=[10., 10., 6.5])
    world.rigid.plane(8, [10., 10., 6.], [0., 0., 1.])
    move(world, 'right', (10., 10., 3.), speed=10.)
    for _ in range(50):
        world.tick()
    hand = world.hands()[1]
    assert stopped(world) == ('looseBody', None) and hand['stopForceN'] > 1. and hand['stiffForceN'] == 0.


@pytest.mark.parametrize('end, start, goal, centre, half', [
    (0, (10., 10., 14.), (10., 10., 6.), (10., 10., 10.9), (1.5, 1.5, 1.)),      # the tip comes down on it, bone 2 mm below
    (1, (-6., 10., 2.), (4., 10., 2.), (-1.6, 10., 8.), (1.5, 1.5, 1.5))],       # the shaft is drawn against it, bone behind it
    ids=['tip', 'shaft'])
def test_a_loose_piece_between_the_tool_and_bone_is_named_and_the_bone_is_not(end, start, goal, centre, half):
    """The hand's lean reaches bone behind the piece on every tick; the tool stands on the piece."""
    world, top = bone_world()
    world.rigid.add(7, .002, np.diag([1e-3] * 3), [dict(kind='box', centre=[0, 0, 0], half=list(half), axes=np.eye(3).tolist())],
                    position=list(centre), friction=.4)
    place(world, 'right', start)
    world.tick()
    move(world, 'right', goal, speed=10.)
    met = []
    for _ in range(80):
        world.tick()
        met.append(stopped(world))
    hand = world.hands()[1]
    assert {m[end] for m in met} == {None, 'looseBody'} and {m[1 - end] for m in met} == {None}
    assert met[-1][end] == 'looseBody' and hand['stopForceN'] > 1. and hand['stiffForceN'] == 0.
    assert world.contact.hand('right')['deepestStiffMm'] == 0.


def test_a_shaft_held_by_its_turn_reports_no_force_the_engine_does_not_resolve():
    """The tip stands 8 mm below the edge of a bone block, the shaft beside it: drawn straight against the bone the force is the hand's;
    turned into it, only a torque holds it there, and its force on the bone is UNKNOWN until the turn is taken back."""
    world, top = bone_world()
    beside = np.array([-1.2, 10., top - 8.])
    place(world, 'right', beside)
    world.tick()
    assert stopped(world) == (None, None)

    def asked(p, q=DOWN, ticks=80):
        world.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose(p, q), 'speedMmPerSecond': 15., 'angularDegPerSecond': 30.,
                        'parameters': {'releasePush': 1.}})
        for _ in range(ticks):
            world.tick()
        return world.hands()[1], world.contact.hand('right')

    turned = (Rotation.from_euler('y', 20., degrees=True) * Rotation.from_quat(DOWN)).as_quat()
    frame, hand = asked(beside, turned)
    assert stopped(world) == (None, 'bone') and np.linalg.norm(hand['torqueNmm']) > 0.
    assert np.isnan(frame['stiffForceN']) and frame['stopForceN'] < .5            # the spring's stretch: not the force on the bone
    frame, hand = asked(hand['position'], hand['quaternion'])                     # taken back to where the shaft stands
    assert frame['stiffForceN'] == pytest.approx(frame['stopForceN'], abs=1e-3)
    frame, hand = asked(np.array(hand['position']) + [3., 0., 0.], hand['quaternion'])
    assert stopped(world)[1] == 'bone' and frame['stiffForceN'] == pytest.approx(frame['stopForceN'], rel=1e-3) and frame['stiffForceN'] > 1.


# --- archive, rules ------------------------------------------------------------------------------------------------

def test_snapshot_and_restore_mid_contact_continue_identically():
    world, centre = soft_world()
    move(world, 'right', centre - [0., 0., 2.], speed=5.)
    for _ in range(14):
        world.tick()
    assert world.contact.hand('right')['contact']
    snap = world.snapshot()
    for _ in range(10):
        world.tick()
    expected = world.digest()
    world.restore(snap)
    for _ in range(10):
        world.tick()
    assert world.digest() == expected


def test_no_rule_names_an_instrument_or_a_material():
    from resectionlab import surgical_tool_profiles as profiles
    source = (ROOT / 'src/resectionlab/physics/contact.cpp').read_text()
    code = re.sub(r'//[^\n]*', '', source)
    strings = re.findall(r'"([^"\\]*)"', code)
    names = set(profiles.PROFILE_IDS) | {'cusa', 'scalpel', 'drill', 'bone', 'dura', 'brain', 'tumor', 'tumour', 'vessel',
                                         'membrane', 'soft_tissue', 'scalp', 'skull'}
    assert not [s for s in strings if s.lower() in names or any(n in s.lower() for n in ('bone', 'dura', 'vessel'))]
    assert 'material_classes' not in code and 'classes_mask' not in code


# --- the real starts (optional local data) ---------------------------------------------------------------------------

_opened = {}


def _engine(path):
    from resectionlab.desktop_bridge import BridgeSession, _Request
    session = BridgeSession(Path(tempfile.mkdtemp()))
    try:
        ident = session.execute('loadCase', {'path': str(Path(path).resolve())}, _Request('t'),
                                lambda *a, **k: None)['caseHash']
        session.execute('surgicalRehearsal', {'caseHash': ident, 'command': 'resumeSavedState',
                                              'practiceHistory': 'selected'}, _Request('t'), lambda *a, **k: None)
        return session.surgical_sessions[ident][1].fork()
    finally:
        session.close()


def _start(which):
    path = SANDBOX_START if which == 'prepared' else INTACT
    if not Path(path).exists():
        pytest.skip(f'local start absent: {path}')
    if which not in _opened:
        engine = _engine(path)
        _opened[which] = engine, physics_world.scene_from_engine(engine, cache=CACHE)
    return _opened[which]


def _world(engine, scene):
    world = native.World(scene, physics_world.hands_from_engine(engine))
    for body, cells in physics_world.moved_body_cells(engine).items():   # the opened dura and the parked bone flap
        for cell in cells:
            world.grid.set_owner(int(cell), body)
    return world


def _site():
    site = json.loads((Path(SANDBOX_START).parent / 'registered-site.json').read_text())
    point = np.asarray(site['posedPiaRasMm'], float)
    outward = np.asarray(site['cusaStandoffRasMm'], float) - point
    return point, outward / np.linalg.norm(outward)


def _press(world, point, outward, depth, ticks):
    """Move the (switched-off) CUSA of the right hand to ``depth`` mm past the pial site; tick times (ms)."""
    q = world.hands()[1]['quaternion']
    move(world, 'right', point - depth * outward, speed=5., q=q)
    out = []
    for _ in range(ticks):
        t = time.perf_counter()
        world.tick()
        out.append(((time.perf_counter() - t) * 1e3, world.contact.timing()['ms'], world.soft.report('brain')['iterations']))
    return out


def test_real_start_the_cusa_pressed_past_the_pial_site_deforms_the_cortex():
    engine, scene = _start('prepared')
    point, outward = _site()
    world = _world(engine, scene)
    assert world.hands()[1]['instrument'] == 'cusa' and not world.hands()[1]['active']
    times = _press(world, point, outward, 3., 64)
    hand = world.contact.hand('right')
    travel = float(np.dot(point - np.asarray(hand['position']), outward))
    under = -float(np.dot(world.soft.displacement_at('brain', (point - .2 * outward)[None])[0], outward))
    fields = {f['name']: f for f in world_fields(world)}
    print(f'[P2a real start] tip {travel:.3f} mm past the pial site: cortex under the tip moved {under:.3f} mm; '
          f'reaction {np.linalg.norm(hand["softForceN"]):.5f} N, rows {hand["rows"]}, '
          f'pial rows {len(fields.get("sourcePialBoundaryV1", {}).get("keys", []))}; load {os.getloadavg()[0]:.2f}')
    assert travel == pytest.approx(3., abs=.05)
    assert hand['soft'] and hand['contact'] and np.linalg.norm(hand['softForceN']) > 1e-4
    assert under > .6 * travel
    assert len(fields['sourcePialBoundaryV1']['keys']) > 0


def world_fields(world):
    pub = native.Publication()
    world.publish(pub, 1, True)
    return pub.take()


def test_real_start_restore_mid_contact_continues_identically():
    engine, scene = _start('prepared')
    point, outward = _site()
    world = _world(engine, scene)
    _press(world, point, outward, 3., 24)
    assert world.contact.hand('right')['contact']
    snap = world.snapshot()
    for _ in range(6):
        world.tick()
    expected = world.digest()
    world.restore(snap)
    for _ in range(6):
        world.tick()
    assert world.digest() == expected


def _arc(u, v):
    """The quaternion (xyzw) of the shortest rotation taking unit vector ``u`` to ``v``."""
    w = np.cross(u, v)
    q = np.r_[w, 1. + np.dot(u, v)]
    return q / np.linalg.norm(q)


def _skull_world():
    """The intact start with a scalp window cleared over the registered site (an incision stand-in: scalp is static
    anatomy without a soft region, so it is stiff in this unit) and the scalpel placed 4 mm above the exposed bone,
    pointing at it."""
    engine, scene = _start('intact')
    point, outward = _site()
    world = _world(engine, scene)
    assert not physics_world.moved_body_cells(engine)
    world.grid.clear_solid({'kind': 'capsule', 'a': [float(v) for v in point + 8.2 * outward],
                            'b': [float(v) for v in point + 30. * outward], 'radius': 5.},
                           ['soft_tissue'])
    q = _arc(np.array([0., 0., 1.]), -outward)
    place(world, 'right', point + 11. * outward, q)
    world.tick()
    return world, scene, point, outward, q


def test_intact_start_a_tool_pushed_at_the_skull_stops():
    world, scene, point, outward, q = _skull_world()
    assert world.contact.hand('right')['tracking']
    start = point + 11. * outward
    move(world, 'right', point - 4. * outward, speed=15., q=q)     # through the bone if nothing stopped it
    times, deepest = [], 0.
    for _ in range(120):
        t = time.perf_counter()
        world.tick()
        times.append((time.perf_counter() - t) * 1e3)
        deepest = max(deepest, world.contact.hand('right')['deepestStiffMm'])
    c = world.contact.hand('right')
    travel = float(np.dot(start - np.asarray(c['position']), outward))
    classes = [name for i, name in enumerate(world.grid.material_classes) if c['classes'] >> i & 1]
    print(f'[P2a intact skull] stopped after {travel:.2f} mm on {classes}; deepest {deepest:.4f} mm; force '
          f'{np.linalg.norm(c["forceN"]):.2f} N; tick p50 {np.median(times):.2f} ms p95 {np.percentile(times, 95):.2f} ms; '
          f'load {os.getloadavg()[0]:.2f}')
    assert deepest <= .1 and c['stiff'] and c['limited'] and classes == ['bone']
    assert 2. < travel < 4.5                   # the bone's outer face lies 3 to 4 mm below the placed tip


def test_real_start_tick_thread_runs_no_python_in_contact():
    engine, scene = _start('prepared')
    point, outward = _site()
    world = _world(engine, scene)
    snapshot = world.snapshot()
    main = threading.get_ident()
    calls = []

    def hook(frame, event, arg):
        if threading.get_ident() != main:
            calls.append(event)

    q = world.hands()[1]['quaternion']
    threading.setprofile_all_threads(hook)
    try:
        with native.Runner(scene, physics_world.hands_from_engine(engine), 40., True, snapshot) as runner:
            runner.post({'command': 'setGoal', 'goal': {'kind': 'move', 'slot': 'right', 'pose': pose(point - 2. * outward, q),
                                                        'speedMmPerSecond': 5.}})
            deadline = time.monotonic() + 2.5
            revision = 0
            frame = None
            while time.monotonic() < deadline:
                frame = runner.wait_frame(revision, .2)
                revision = frame['revision']
            stats = runner.stats()
            thread_id = runner.tick_thread_id
    finally:
        threading.setprofile_all_threads(None)
        sys.setprofile(None)
    assert calls == [] and stats['pythonEntries'] == 0
    assert thread_id not in {t.native_id for t in threading.enumerate()}
    right = {h['slot']: h for h in frame['hands']}['right']
    assert right['contact'] and np.linalg.norm(right['contactForceN']) > 0.


@pytest.mark.skipif(os.environ.get('RESECTIONLAB_CONTACT_PERF') != '1', reason='set RESECTIONLAB_CONTACT_PERF=1')
def test_real_start_tick_times_while_indenting_resting_and_sliding():
    engine, scene = _start('prepared')
    point, outward = _site()
    world = _world(engine, scene)
    indent = _press(world, point, outward, 3., 40)[16:40]
    rest = []
    for _ in range(40):
        t = time.perf_counter()
        world.tick()
        rest.append(((time.perf_counter() - t) * 1e3, world.contact.timing()['ms'], world.soft.report('brain')['iterations']))
    intact, _, point_i, outward_i, q = _skull_world()
    move(intact, 'right', point_i - 4. * outward_i, speed=15., q=q)
    for _ in range(60):
        intact.tick()
    side = np.cross(outward_i, [0., 0., 1.])
    side /= np.linalg.norm(side)
    move(intact, 'right', np.asarray(intact.contact.hand('right')['position']) + 4. * side - 2. * outward_i, speed=10., q=q)
    slide = []
    for _ in range(40):
        t = time.perf_counter()
        intact.tick()
        slide.append(((time.perf_counter() - t) * 1e3, intact.contact.timing()['ms'], 0))
    for name, rows in (('indenting', indent), ('resting', rest), ('sliding on bone', slide)):
        a = np.asarray(rows)
        print(f'[P2a timing] {name}: tick p50 {np.median(a[:, 0]):.2f} p95 {np.percentile(a[:, 0], 95):.2f} ms, contact '
              f'p50 {np.median(a[:, 1]):.2f} p95 {np.percentile(a[:, 1], 95):.2f} ms, PCG median {np.median(a[:, 2]):.0f}; '
              f'load {os.getloadavg()[0]:.2f}')


def test_native_pial_rows_reach_the_stream_as_the_dense_moved_vertex_list():
    """physics_episode.NativeFields: the world's keyed ``sourcePialBoundaryV1`` rows (vertex, f32 xyz bits) become the
    stream's dense PIAL_POSITIONS rows of every vertex away from rest, in vertex order; an erased vertex leaves them."""
    from resectionlab import surgical_state_stream as stream
    from resectionlab.physics_episode import NativeFields

    def rows(vertices, shift):
        out = np.zeros((len(vertices), 4), '<u4')
        out[:, 0] = vertices
        out[:, 1:] = np.asarray([[v + shift, v, -v] for v in vertices], '<f4').view('<u4')
        return out

    fields = NativeFields()
    first = {'name': 'sourcePialBoundaryV1', 'type': 'u32', 'width': 4, 'full': True, 'revision': 3,
             'keys': np.array([7, 2, 9]), 'rows': rows([7, 2, 9], .5), 'deleted': np.zeros(0, np.int64)}
    assert fields.take(first) == stream.PIAL_POSITIONS
    np.testing.assert_array_equal(fields.buffer(stream.PIAL_POSITIONS), rows([2, 7, 9], .5))
    later = {**first, 'full': False, 'revision': 4, 'keys': np.array([4, 9]), 'rows': rows([4, 9], 1.),
             'deleted': np.array([7])}
    fields.take(later)
    buffer = fields.buffer(stream.PIAL_POSITIONS)
    np.testing.assert_array_equal(buffer, np.concatenate((rows([2], .5), rows([4, 9], 1.))))
    assert not fields.unsupported


@pytest.mark.parametrize('contact_revision', [1, 4])
def test_contact_rounds_match_full_solves_and_are_worker_independent(monkeypatch, contact_revision):
    def run(path, workers, reverse):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        world, centre = soft_world()
        world.set_contact_revision(contact_revision)
        world.soft.set_parameters({'workers': workers, 'permuteTasks': reverse})
        move(world, 'right', centre - [0., 0., 1.5], speed=5.)
        steps, iterations = [], 0
        for _ in range(24):
            world.tick()
            r = world.soft.report('brain')
            assert r['converged'] and r['residual'] <= 1e-8
            assert len(r['roundIterations']) == r['rounds']
            iterations += sum(r['roundIterations'])
            steps.append(world.soft.nodes('brain')['u'])
        return world.snapshot(), steps, iterations

    _, full, baseline = run('soft-contact-rounds', 4, False)
    snapshot, steps, iterations = run('', 4, False)
    assert iterations < baseline
    for actual, expected in zip(steps, full):
        assert np.linalg.norm(actual - expected) <= 1e-6 * np.linalg.norm(expected)
    for workers, reverse, path in ((1, False, ''), (2, False, ''), (3, True, ''), (4, True, ''), (4, False, 'soft-full-rebuild')):
        assert run(path, workers, reverse)[0] == snapshot


def _deep_press(world, point, outward):
    assert world.hands()[1]['instrument'] == 'cusa' and not world.hands()[1]['active']
    move(world, 'right', point - 25. * outward, speed=15., q=world.hands()[1]['quaternion'])
    deepest, changes = 0., []
    for i in range(79):
        world.tick()
        hand = world.contact.hand('right')
        deepest = max(deepest, hand['deepestStiffMm'])
        report = world.soft.report('brain')
        assert not report['budgetDropped']
        if i and report['fringeAdded'] + report['fringeRemoved']:
            changes.append(report['ms']['fringe'])
    depth = np.dot(point - hand['position'], outward)
    print(f'[S1] travel {depth:.3f} mm, deepest stiff {deepest:.4f} mm, {len(changes)} changes, '
          f'median fringe {np.median(changes):.2f} ms, load {os.getloadavg()[0]:.2f}')
    assert changes and deepest <= .1
    # The hand is a spring. Verify it reached the command with only its measured elastic offset.
    assert depth > 24. and not hand['limited'] and not hand['stiff']
    assert depth - np.dot(hand['offsetMm'], outward) == pytest.approx(25., abs=1e-6)


def test_deep_cusa_on_prepared_start():
    world = _world(*_start('prepared'))
    _deep_press(world, *_site())


def test_deep_cusa_on_soft_block():
    from resectionlab import surgical_tool_profiles as profiles
    tool = dict(id='cusa', toolShape=physics_world.tool_shape_input(profiles.PROFILE_INDEX['cusa']))
    scene = scene_of((40, 40, 48), tools=[tool])
    point, outward = np.array([20., 20., 47.875]), np.array([0., 0., 1.])
    world = native.World(scene, hands(right=('cusa', point + 2. * outward)))
    _deep_press(world, point, outward)


def test_both_shafts_keep_the_nearest_elements_under_a_tight_budget():
    scene = scene_of((32, 16, 32), tools=[dict(id='probe', toolShape=sphere(1.))])
    world = native.World(scene, hands(left=('probe', (7., 7., 2.)), right=('probe', (25., 7., 2.))))
    world.soft.set_parameters({'maxElements': 30})
    world.tick()
    # Each vertical axis runs from z=3 through the top. The centres on each axis are the 30 nearest.
    expected = [(i * 10 + 4) * 18 + k for i in (4, 13) for k in range(2, 17)]
    np.testing.assert_array_equal(world.soft.active('brain'), expected)
    assert world.soft.report('brain')['budgetDropped'] > 0


@pytest.mark.parametrize('contact_revision', [1, 4])
def test_moving_region_matches_rebuild_and_restore(monkeypatch, contact_revision):
    scene = scene_of((24, 24, 28), tools=[dict(id='probe', toolShape=sphere(1.))], prony=PRONY)

    def make(path):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        world = native.World(scene, hands(right=('probe', (12., 12., 28.25))))
        world.set_contact_revision(contact_revision)
        world.contact.set_parameters({'regionHalfMm': (6., 6., 6.), 'recentreMm': 1.5})
        move(world, 'right', (12., 12., 18.25))
        return world

    world, reference = make(''), make('soft-full-rebuild')
    for i in range(27):
        if i == 13:
            snapshot = world.snapshot()
            world = make('')
            world.restore(snapshot)
        world.tick()
        reference.tick()
        assert world.snapshot() == reference.snapshot(), i


@pytest.mark.parametrize('revision,shape', [(1, sphere(1.5)), (3, punch(1.5)), (4, sphere(1.5))])
def test_moving_contact_scan_matches_fixed_scan_through_cut_and_restore(monkeypatch, revision, shape):
    scene = scene_of((16, 16, 14), tools=[dict(id='probe', toolShape=shape)], prony=PRONY)

    def make(path, workers):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        w = native.World(scene, hands(right=('probe', (8., 8., 14.25))))
        w.set_contact_revision(revision)
        w.soft.set_parameters({'workers': workers, 'permuteTasks': workers > 1})
        w.contact.set_parameters({'regionHalfMm': (6.,) * 3, 'recentreMm': 1.5})
        return w

    worlds = [make('', 6), make('contact-fixed-scan', 1), make('contact-full-scan', 2),
              make('grid-scan-samples,soft-repeat-ranges,contact-repeat-axes', 4),
              make('contact-repeat-axes,contact-scan-samples,soft-repeat-ranges,soft-cover-cells', 4)]
    loaded = edited = False
    for i in range(24):
        for w in worlds:
            if i == 0:
                move(w, 'right', (8., 8., 13.), speed=8.)
            if i == 8:
                w.grid.clear_solid({'kind': 'capsule', 'a': [8., 8., 12.], 'b': [8., 8., 14.], 'radius': .45}, None)
            if i == 10:
                move(w, 'right', (11., 8., 13.), speed=12.)
            if i in (11, 15):
                w.contact.set_parameters({'searchMarginMm': .5 if i == 11 else 6.})
            if i == 16:
                w.restore(w.snapshot())
            w.tick()
        report = worlds[0].soft.report('brain')
        loaded |= report['activeContacts'] > 0
        edited |= i == 8 and report['topologyChanged']
        assert len({w.digest() for w in worlds}) == 1, i
        assert worlds[0].contact.row_origins(0) == worlds[-1].contact.row_origins(0), i
        np.testing.assert_array_equal(report['contactForces'], worlds[-1].soft.report('brain')['contactForces'])
        assert worlds[0].contact.hand('right')['softCandidates'] == worlds[-1].contact.hand('right')['softCandidates']
    assert loaded and edited


def test_independent_tool_windows_follow_the_same_edits_and_installs(monkeypatch):
    def layers(lab, margin):
        lab[margin:-margin, margin:-margin, -margin-1] = 3

    scene = scene_of((28, 16, 12), tools=[dict(id='probe', toolShape=sphere(.75))], shape_labels=layers,
                     regions=[dict(id=1, material='soft_tissue'), dict(id=2, material='bone'),
                              dict(id=3, material='membrane')],
                     extra_region=dict(name='dura', labels=[3], youngPa=[10000.], poissonRatio=NU, cellsPerElement=1))
    worlds = []
    for path, workers, reverse in (('soft-serial-follow', 4, False), ('', 1, False), ('', 6, True)):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        w = native.World(scene, hands(right=('probe', (7., 8., 12.7))))
        w.soft.set_parameters(dict(workers=workers, permuteTasks=reverse, couplingRevision=1))
        w.contact.set_parameters(dict(regionHalfMm=(5., 5., 4.), recentreMm=1.))
        move(w, 'right', (21., 8., 12.7), speed=15.)
        worlds.append(w)
    installed = set()
    for tick in range(32):
        for w in worlds:
            if tick == 6:
                w.grid.clear_solid(dict(kind='capsule', a=[11., 8., 10.], b=[11., 8., 12.], radius=.7), None)
            if tick == 11:
                w.restore(w.snapshot())
            w.tick()
        for region in ('brain', 'dura'):
            if worlds[0].soft.report(region)['installed']:
                installed.add(region)
        assert worlds[0].snapshot() == worlds[1].snapshot() == worlds[2].snapshot(), tick
    assert installed == {'brain', 'dura'}


def test_sparse_tool_cover_crosses_multiple_label_words(monkeypatch):
    # Rows of 147 cells start on different bit offsets. Two separated tools
    # span complete and partial words, with thin disconnected layers in between.
    def labels(lab, margin):
        lab.fill(0)
        for z in (1, 2, 61, 62, 63, 64, 65, 123, 124, 126, 127, 128, 141, 142):
            lab[margin:-margin, margin:-margin, margin + z] = 1

    scene = scene_of((6, 7, 143), cpe=1, tools=[dict(id='probe', toolShape=sphere(.7))], shape_labels=labels)
    worlds = []
    for path in ('', 'soft-cover-cells'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        w = native.World(scene, hands(right=('probe', (3., 3., 3.1)), left=('probe', (3., 3., 129.1))))
        w.contact.set_parameters({'regionHalfMm': (4., 4., 5.), 'recentreMm': 1.})
        worlds.append(w)
    for i in range(12):
        for w in worlds:
            if i == 1:
                move(w, 'right', (3., 3., 2.5))
            if i == 4:
                w.grid.clear_solid({'kind': 'capsule', 'a': [3., 3., 1.], 'b': [3., 3., 3.], 'radius': .7}, None)
            if i == 6:
                place(w, 'right', (3., 3., 66.1))
            if i == 8:
                w.restore(w.snapshot())
            w.tick()
        assert worlds[0].soft.report('brain')['elements'] > 0
        assert worlds[0].snapshot() == worlds[1].snapshot(), i


@pytest.mark.parametrize('h,half,elements', [(1., 8., 2048), (1., 12., 6912), (.5, 6., 6912), (.5, 8., 16384)])
@pytest.mark.parametrize('kind', ['hold', 'flat'])
def test_fine_mesh_hold_and_flat_punch_converge(h, half, elements, kind):
    # The same RAS box at 1 and .5 mm and the two regular grids on which PCG used to break down.
    size = (48, 48, 32)
    centre = np.array([24., 24., 32. - .125]) * h
    scene = scene_of(size, spacing=h, cpe=1, tools=[dict(id='tool', toolShape=punch(2.))])
    hand = hands(right=('tool', centre + [0., 0., 1.])) if kind == 'flat' else hands()
    world = native.World(scene, hand)
    world.contact.set_parameters({'autoRegion': False})
    world.soft.set_parameters({'maxElements': 20000})
    world.soft.declare('brain', centre, (half,) * 3)
    target = centre - [0., 0., .25]
    if kind == 'hold':
        world.soft.set_hold('brain', 1, centre, target, .01)
    else:
        place(world, 'right', target)
    for _ in range(2):
        world.tick()
        r = world.soft.report('brain')
        assert r['elements'] == elements and r['maxDisplacementMm'] > .1
        assert r['converged'] and r['residual'] <= 1e-8 and r['iterations'] < 1000
        if kind == 'flat':
            assert r['activeContacts'] > 0 and sum(r['contactForces']) > 0.


@pytest.mark.parametrize('contact_revision', [1, 4])
def test_prepared_press_matches_full_solves_from_each_tick_state(monkeypatch, contact_revision):
    engine, scene = _start('prepared')
    point, outward = _site()
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'soft-contact-rounds,soft-power-bounds')
    reference = _world(engine, scene)
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', '')
    world = _world(engine, scene)
    world.set_contact_revision(contact_revision)
    reference.set_contact_revision(contact_revision)
    move(world, 'right', point - 3. * outward, speed=5., q=world.hands()[1]['quaternion'])
    for i in range(64):
        # Compare solves at the same pose, with the same prior tissue history and cut fragments.
        if i >= 16:
            reference.restore(world.snapshot())
        world.tick()
        if i < 16:
            continue
        reference.tick()
        for w in (world, reference):
            assert w.soft.report('brain')['converged'], i
        expected = reference.soft.nodes('brain')['u']
        actual = world.soft.nodes('brain')['u']
        assert np.linalg.norm(actual - expected) <= 1e-6 * np.linalg.norm(expected), i


def test_region_deadline_is_state_even_with_a_cut_and_a_delayed_worker(monkeypatch):
    scene = scene_of((24, 24, 28), tools=[dict(id='probe', toolShape=sphere(1.))], prony=PRONY)

    def make(workers=4, reverse=False, delay=0, path=''):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        monkeypatch.setenv('RESECTIONLAB_SOFT_PREPARE_DELAY_MS', str(delay))
        w = native.World(scene, hands(right=('probe', (12., 12., 28.25))))
        w.contact.set_parameters({'regionHalfMm': (6.,) * 3, 'recentreMm': 1.5})
        w.soft.set_parameters({'workers': workers, 'permuteTasks': reverse})
        move(w, 'right', (12., 12., 18.25), speed=15.)
        return w

    worlds = [make(), make(1), make(2), make(reverse=True), make(delay=500), make(path='soft-full-rebuild')]
    decision = due = 0
    for tick in range(1, 28):
        for w in worlds:
            if decision and tick == decision + 2:
                w.grid.clear_solid({'kind': 'capsule', 'a': [10., 10., 26.], 'b': [10., 10., 28.], 'radius': .6}, None)
            w.tick()
        ref = worlds[0]
        r = ref.soft.report('brain')
        assert all(w.digest() == ref.digest() for w in worlds[1:]), tick
        if not decision and r['installTick']:
            decision, due = tick, r['installTick']
            assert due == decision + 4
        if decision and tick < due:
            assert all(not w.soft.report('brain')['installed'] for w in worlds)
            if tick == decision + 2:
                assert r['topologyChanged']  # material edits have no delay
            restored = make()
            restored.restore(ref.snapshot())
            assert restored.snapshot() == ref.snapshot()
            worlds.append(restored)
        if tick == due:
            assert all(w.soft.report('brain')['installed'] for w in worlds)
            assert worlds[4].soft.report('brain')['lateInstall']
            assert worlds[4].soft.report('brain')['ms']['wait'] > 0.
            assert r['preparedGraph']
            worlds.pop(4)
        # With a 15 mm/s goal the shaft may cross an element boundary during preparation.
        # Its entire axis through the coupon must remain inside the installed domain.
        z = ref.contact.hand('right')['position'][2]
        active = set(ref.soft.active('brain'))
        for k in range(int(z / 2) + 1, 15):
            assert all((i * 14 + j) * 16 + k in active for i in (6, 7) for j in (6, 7))
    assert 0 < decision < due < tick


def test_who_reads_every_change_has_what_a_new_reader_gets_when_solved_tissue_comes_and_goes():
    # A tool sinks in and goes on sideways: tissue ahead is taken in, tissue behind is let go.
    scene = scene_of((48, 24, 20), tools=[dict(id='probe', toolShape=sphere(1.))], drawn=True)
    w = native.World(scene, hands(right=('probe', (12., 12., 20.25))))
    w.contact.set_parameters({'regionHalfMm': (6.,) * 3, 'recentreMm': 1.5})
    names, held, installs, left = ('softNodesV1', 'softPiecesV1', 'deformation'), {}, 0, 0

    def take(full):
        nonlocal left
        publication = native.Publication()
        w.publish(publication, w.ticks, full)
        out = {name: {} for name in names} if full else {name: dict(held.get(name, {})) for name in names}
        for d in publication.take():
            if d['name'] not in names:
                continue
            if d['full']:
                out[d['name']] = {}
            for key in d['deleted'].tolist():
                del out[d['name']][key]
                left += 1
            out[d['name']].update(zip(d['keys'].tolist(), (row.tobytes() for row in np.asarray(d['rows']).reshape(len(d['keys']), d['width']))))
        return out

    for step in range(240):
        if step in (0, 24, 110):
            move(w, 'right', {0: (12., 12., 18.75), 24: (34., 12., 18.75), 110: (34., 12., 40.)}[step], speed=15.)
        w.tick()
        installs += w.soft.report('brain')['installed']
        held = take(step == 0)
        assert held == take(True), step
    assert installs > 2 and left > 100


@pytest.mark.parametrize('contact_revision', [1, 4])
def test_immediate_and_prepared_graph_solve_the_same_loaded_region(monkeypatch, contact_revision):
    # Move above the block so the old region carries no intervening load. Apply a hold
    # only once both paths have installed the same set and have the same material history.
    scene = scene_of((32, 24, 20), tools=[dict(id='probe', toolShape=sphere(.5))])
    worlds = []
    for path in ('', 'soft-immediate-region'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        w = native.World(scene, hands(right=('probe', (10., 12., 23.))))
        w.set_contact_revision(contact_revision)
        w.contact.set_parameters({'regionHalfMm': (6.,) * 3, 'recentreMm': 1.5})
        move(w, 'right', (18., 12., 23.))
        worlds.append(w)
    different = False
    for _ in range(36):
        for w in worlds:
            w.tick()
        different |= not np.array_equal(*(w.soft.active('brain') for w in worlds))
    assert different
    np.testing.assert_array_equal(*(w.soft.active('brain') for w in worlds))
    for w in worlds:
        w.soft.set_hold('brain', 1, [18., 12., 19.], [18., 12., 19.5], .01)
        w.tick()
        r = w.soft.report('brain')
        assert r['converged'] and r['maxDisplacementMm'] > .1
    u, ref = (w.soft.nodes('brain')['u'] for w in worlds)
    assert np.linalg.norm(u - ref) <= 1e-6 * np.linalg.norm(ref)


def test_automatic_box_leads_a_capped_traverse_and_keeps_a_trailing_layer():
    scene = scene_of((56, 24, 20), tools=[dict(id='probe', toolShape=sphere(.5))])
    w = native.World(scene, hands(right=('probe', (14., 12., 23.))))
    move(w, 'right', (39., 12., 23.), speed=15.)
    changes = []
    for tick in range(1, 80):
        w.tick()
        r = w.soft.report('brain')
        if r['installed']:
            # The block begins one 2 mm element inside the grid. The snapped box is 24 mm
            # wide, biased 2 mm forward. Its trailing layer stays until the next change.
            x = (w.soft.active('brain') // (14 * 12)) * 2 - 1
            changes.append((int(x.min()), int(x.max())))
    assert changes == [(7, 31), (13, 37), (19, 43), (25, 49)]  # six changes without anticipation


def test_unloaded_fragment_follows_the_probe_by_rigid_translation():
    world, centre = soft_world(size=(8, 8, 8), prony=())
    place(world, 'right', centre - [0., 0., .25])
    world.tick()
    report = world.soft.report('brain')
    assert report['converged'] and report['residual'] <= 1e-8
    assert report['contactForces'] and not any(report['contactForces'])
    u = world.soft.nodes('brain')['u']
    assert report['heldNodes'] == len(u) and u[0, 2] <= -.24
    assert np.max(np.ptp(u, axis=0)) < 1e-12


@pytest.mark.skipif(os.environ.get('RESECTIONLAB_CONTACT_PERF') != '1', reason='set RESECTIONLAB_CONTACT_PERF=1')
def test_prepared_insertion_including_install_and_failure_ticks():
    world = _world(*_start('prepared'))
    point, outward = _site()
    move(world, 'right', point - 25. * outward, speed=15., q=world.hands()[1]['quaternion'])
    rows, installs = [], []
    for tick in range(1, 80):
        start = time.perf_counter()
        world.tick()
        wall = (time.perf_counter() - start) * 1e3
        r = world.soft.report('brain')
        assert r['converged'] and r['residual'] <= 1e-8, tick
        assert not r['budgetDropped']
        ms = r['ms']
        row = dict(wall=wall, soft=ms['fringe'] + ms['step'], **ms, rounds=r['rounds'], pcg=r['totalIterations'],
                   late=int(r['lateInstall']), prepared=int(r['preparedGraph']))
        rows.append(row)
        if r['installed']:
            installs.append(row)
    assert installs
    for name, sample in (('all', rows), ('install', installs)):
        print(f'[S2] {name} {len(sample)} ticks, load {os.getloadavg()[0]:.2f}, '
              f'late {sum(a["late"] for a in sample)}, prepared graphs {sum(a["prepared"] for a in sample)}')
        for key in ('wall', 'soft', 'fringe', 'prepare', 'wait', 'topology', 'setup', 'project', 'cg', 'rounds', 'pcg'):
            print(key, 'p50 p95 max', np.round(np.percentile([a[key] for a in sample], [50, 95, 100]), 3))


def test_instrument_numbers_include_numpy_float64():
    tool = dict(id='probe', couplingForceCapN=np.float64(.25), flag=True)
    scene = scene_of((2, 2, 2), tools=[tool])
    assert scene.instruments[0]['numbers'] == {'couplingForceCapN': .25}


def test_projected_face_rows_keep_the_flat_punch_rim_and_restore():
    scene = scene_of((24, 24, 16), cpe=1, tools=[dict(id='tool', toolShape=punch(2.))])
    world = native.World(scene, hands(right=('tool', (12., 12., 17.))))
    old = world.snapshot()
    world.contact.set_parameters({'autoRegion': False, 'lawRevision': 2})
    world.soft.set_parameters({'lawRevision': 2})
    world.soft.declare('brain', (12., 12., 16.), (6., 6., 6.))
    place(world, 'right', (12., 12., 15.))
    for _ in range(3):
        world.tick()
    assert world.soft.report('brain')['converged']
    assert world.soft.nodes('brain')['u'][:, 2].min() > -1.15
    reaction = world.contact.hand('right')['softForceN']
    assert np.linalg.norm(reaction[:2]) < 1e-9 and reaction[2] > 0.
    checkpoint = world.snapshot()
    world.tick()
    digest = world.digest()
    world.restore(old)
    assert world.contact.parameters()['lawRevision'] == 1 and world.snapshot() == old
    world.restore(checkpoint)
    assert world.contact.parameters()['lawRevision'] == 2
    world.tick()
    assert world.digest() == digest


def test_distal_projection_does_not_extrude_a_reversed_handle_through_tissue():
    # The handle points away from the field, like the proximal capsule of the
    # recorded instrument at tick 315. It shares the footprint of a free tip.
    tool = punch(2.)
    tool['parts'].append(dict(a0=[0, 0, -30], a1=[0, 0, 0], b0=[0, 0, -130], b1=[0, 0, 0],
                              radius=5., role='shaft', form='shaft'))
    scene = scene_of((8, 8, 2), cpe=1, tools=[dict(id='tool', toolShape=tool)])
    world = native.World(scene, hands(right=('tool', (4., 4., 2.25))))
    world.contact.set_parameters({'autoRegion': False, 'lawRevision': 3})
    world.soft.declare('brain', (4., 4., 1.), (5., 5., 2.))
    world.tick()
    assert world.soft.report('brain')['maxDisplacementMm'] == 0.
    assert not any(world.contact.hand('right')['softForceN'])
    checkpoint = world.snapshot()
    world.restore(checkpoint)
    assert world.contact.parameters()['lawRevision'] == 3
    assert world.snapshot() == checkpoint


@pytest.mark.parametrize('surface', [1, 3])
def test_mesh_contact_balances_force_and_moment_on_a_translating_coupon(surface):
    """Read every supporting nodal reaction independently of the solver's contact report."""
    tools = [dict(id='tool', toolShape=punch(1.4))]
    scene = scene_of((4, 4, 2), tools=tools, contact_revision=4)
    assert scene.digest != scene_of((4, 4, 2), tools=tools).digest
    w = native.World(scene, hands(right=('tool', (2., 2., 3.))))
    assert w.contact.parameters()['lawRevision'] == w.soft.parameters['contactRevision'] == 4
    w.set_contact_revision(4, surface)
    w.contact.set_parameters({'autoRegion': False})
    w.soft.declare('brain', (2., 2., 1.), (4., 4., 4.))
    shift = np.array([.03, -.02, 0.])
    nodes = np.array([[x, y, z] for x in (0., 2., 4.) for y in (0., 2., 4.) for z in (0., 2.)])
    for i, node in enumerate(nodes):
        w.soft.set_dirichlet('brain', i + 1, node, (1e-6,) * 3, shift)
    place(w, 'right', (1.75, 2.15, 1.83))
    w.tick()
    h = w.contact.hand('right')
    assert h['mergedRows'] > 0 and not h['budgetHit']
    assert h['softForceN'][2] > 0.
    support = w.soft.report('brain')['dirichlet']
    forces = np.array([support[i + 1] for i in range(len(nodes))])
    moments = np.cross(nodes + shift - h['position'], forces)
    np.testing.assert_allclose(forces.sum(axis=0), h['softForceN'], atol=1e-12, rtol=1e-12)
    np.testing.assert_allclose(moments.sum(axis=0), h['softTorqueNmm'], atol=1e-12, rtol=1e-12)
    snap = w.snapshot()
    assert 0. < w.soft_penetration_mm() <= .1
    assert w.snapshot() == snap
    w.set_contact_revision(1)
    w.restore(snap)
    assert w.contact.parameters()['surfaceRevision'] == surface
    assert w.soft.parameters['contactRevision'] == 4 and w.snapshot() == snap


def test_mesh_contact_rejects_undeclared_laws():
    with pytest.raises(ValueError, match='contact revision'):
        scene_of((4, 4, 2), contact_revision=5)
    w, _ = soft_world()
    before = w.snapshot()
    with pytest.raises(ValueError, match='law revision'):
        w.set_contact_revision(4, 2)
    assert w.snapshot() == before


@pytest.mark.parametrize('solver', [1, 3])
def test_sphere_force_moment_and_independent_point_edge_overlap(solver):
    """IPC Toolkit point-edge convention, closest endpoint or interior, squared distance.

    The prescribed translation lets us reconstruct every sample independently
    of the native displacement query and of the selected contact planes.
    """
    radius = 1.4
    scene = scene_of((4, 4, 2), tools=[dict(id='tool', toolShape=sphere(radius))])
    w = native.World(scene, hands(right=('tool', (2., 2., 3.))))
    w.set_solver_revision(solver)
    w.contact.set_parameters({'autoRegion': False})
    w.soft.declare('brain', (2., 2., 1.), (4., 4., 4.))
    shift = np.array([.03, -.02, 0.])
    nodes = np.array([[x, y, z] for x in (0., 2., 4.) for y in (0., 2., 4.) for z in (0., 2.)])
    for i, node in enumerate(nodes):
        w.soft.set_dirichlet('brain', i + 1, node, (1e-6,) * 3, shift)
    place(w, 'right', (1.75, 2.15, 1.81))
    for _ in range(6):
        w.tick()
    h = w.contact.hand('right')
    report = w.soft.report('brain')
    assert report['converged'] and h['softForceN'][2] > 0.
    if solver == 3:
        assert report['constraintSolves'] and report['complementarityMm'] == 0.
    forces = np.array([report['dirichlet'][i + 1] for i in range(len(nodes))])
    moments = np.cross(nodes + shift - h['position'], forces)
    np.testing.assert_allclose(forces.sum(axis=0), h['softForceN'], atol=1e-12, rtol=1e-12)
    np.testing.assert_allclose(moments.sum(axis=0), h['softTorqueNmm'], atol=1e-12, rtol=1e-12)
    samples = (np.indices((16, 16, 8)).reshape(3, -1).T + .5) / 4 + shift
    a = np.asarray(h['position']) + [0., 0., radius]
    edge = np.array([0., 0., 60. - radius])
    t = np.clip((samples - a) @ edge / (edge @ edge), 0., 1.)
    delta = samples - a - t[:, None] * edge
    expected = radius - np.sqrt((delta * delta).sum(axis=1).min())
    assert expected > 0.
    assert w.soft_penetration_mm() == pytest.approx(expected, abs=1e-12, rel=0.)


def test_unloading_an_edge_while_steering_reports_no_force_in_free_flight():
    """At 40 Hz, 10 mm/s steering adds 0.25 mm to a 0.05 mm recovery step. No lag or load in air."""
    def plate(lab, m):
        lab.fill(0)
        lab[m:m+10, m:m+10, m:m+4] = 2
    scene = scene_of((20, 12, 8), tools=[dict(id='probe', toolShape=sphere(1.))], shape_labels=plate)
    w = native.World(scene, hands(right=('probe', (9.5, 5., 5.))))
    w.tick()
    move(w, 'right', (9.5, 5., 1.), speed=10.)
    for _ in range(18):
        w.tick()
    c = w.contact.hand('right')
    assert c['stiff'] and np.linalg.norm(c['offsetMm']) > 2.
    last = np.array(c['position'])
    w.set_goal(dict(kind='steer', slot='right', velocityMmPerSecond=[10., 0., 0.]))
    free = 0
    for _ in range(120):
        w.tick()
        c = w.contact.hand('right')
        step = np.linalg.norm(c['position']-last)
        assert step <= .30+1e-8
        last = np.array(c['position'])
        if not c['contact']:
            np.testing.assert_array_equal(c['offsetMm'], 0.)
            np.testing.assert_array_equal(c['forceN'], 0.)
            if free:
                assert step == pytest.approx(.25, abs=1e-8)
            free += 1
            if free == 8:
                break
    assert free == 8


@pytest.mark.parametrize('opening, energy', [(6., .75), (4., .625)])
def test_bipolar_admits_closure_on_a_wound_then_seals_at_the_seated_gap(opening, energy):
    import test_physics_fluid as wet

    def bed(*, cap=1., z=7., law=2, opened=opening):
        tool = wet.bipolar(gap=0.)
        tool.update(apertureRevision=law, gripForceCapN=cap, gripStiffnessNPerMm=.1)
        shape = tool['toolShape']
        shape.update(maxAperture=6., defaultAperture=opened)
        for part, side in zip(shape['parts'], [-.5, .5]):
            part.update(a0=[0., 0., -3.], a1=[side, 0., 0.], b1=[side, 0., 0.])
        hand = wet.hands(right=('bipolar', (8., 8., z)),
                         parameters={'right': {'electrodePowerW': 0., 'jawOpeningMm': opened}})
        soft = {'regions': [dict(name='bed', labels=[1, 2], youngPa=[1000., 1000.],
                                 poissonRatio=.45, cellsPerElement=2)]}
        w, dims = wet.vessel_world(tools=[tool], hand=hand, soft=soft)
        # Clamp the bed to isolate the aperture from translation of the patch.
        w.contact.set_parameters(dict(autoRegion=False))
        w.soft.declare('bed', (8., 8., 7.), (6., 6., 5.))
        w.soft.set_dirichlet('bed', 1, (8., 8., 7.), (12., 12., 12.), (0., 0., 0.))
        wet.cut(w, dims, bits=1 << 63)
        w.fluid.set_vessel_pressure(0, 60.)
        return w

    def command(w, opening):
        wet.set_parameter(w, 'right', 'jawOpeningMm', opening)
        w.tick()
        return w.hands()[1]['jawOpeningMm']

    assert command(bed(z=10.), 0.) == 0.  # free flight
    assert command(bed(law=1), 0.) == 0.  # historical fixed-aperture sweep
    w = bed()
    gap = command(w, 0.)
    r = w.contact.hand('right')
    assert r['limited'] and 0. < r['apertureForceN'] <= 1. and 1.5 <= gap <= 3.
    assert command(bed(cap=.5), 0.) > gap
    assert w.fluid.wounds()[0]['flowMm3PerS'] > 0.
    before = w.snapshot()
    assert command(w, 0.) == gap   # repeated closes cannot ratchet through the patch
    after = w.snapshot()
    w.restore(before)
    assert command(w, 0.) == gap and after == w.snapshot()
    # Compare with the old fixed tip sweep held at this exact distance.
    # The narrower patch runs out of cells below the desiccation
    # threshold on the sixth tick in both worlds.
    held = bed(law=1, opened=gap)
    command(held, gap)
    command(held, gap)
    for world in (w, held):
        wet.set_parameter(world, 'right', 'electrodePowerW', 5.)
    for _ in range(6):
        w.tick()
        held.tick()
        assert w.hands()[1]['jawOpeningMm'] == gap
        assert w.fluid.ledger()['electricalJ'] == held.fluid.ledger()['electricalJ']
        assert w.fluid.wounds()[0]['sealShare'] == held.fluid.wounds()[0]['sealShare']
    dose = w.fluid.ledger()['electricalJ']
    wound = w.fluid.wounds()[0]
    print('aperture', gap, r['apertureForceN'], dose, wound['sealShare'])
    assert dose == pytest.approx(energy) and wound['sealed'] and wound['sealShare'] == pytest.approx(1.)
    assert w.fluid.hand('right')['electrodeCells'] == (2 if opening == 6. else 0)
    assert command(w, opening) == opening


def test_blunt_jaws_admit_a_grip_at_the_pressure_limited_opening():
    import test_physics_grasp as grasp

    tool = grasp.jaws(apertureRevision=2, gripForceCapN=1., gripStiffnessNPerMm=.1)
    w = grasp.block(grasp.coupon(tool), p=grasp.CENTRE-[0., 0., .5])
    grasp.goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    assert 2. > w.hands()[1]['jawOpeningMm'] > .7
    assert 0. < w.contact.hand('right')['apertureForceN'] <= 1.
    assert grasp.grasp(w)['samples'] > 0


@pytest.mark.parametrize('rate', [40., 80.])
@pytest.mark.parametrize('young, excess', [(22.5e6, True), (.25e6, False)])
def test_projection_does_not_eject_a_probe_after_the_first_reaction(monkeypatch, rate, young, excess):
    # The first reaction has no measured tangent. A half-mm placement
    # on a clamped 22.5 MPa sheet used to send the probe 64 mm away.
    tool = dict(id='probe', toolShape=sphere(1.), couplingForceCapN=10.)
    scene = scene_of((8, 8, 8), tools=[tool], young=young)
    initial = hands(right=('probe', [4., 4., 7.5]))
    monkeypatch.setenv('RESECTIONLAB_NATIVE_PROJECTION', '2')
    w = native.World(scene, initial, rate)
    w.contact.set_parameters({'autoRegion': False})
    w.soft.declare('brain', (4., 4., 4.), (5., 5., 5.))
    w.soft.set_dirichlet('brain', 1, (4., 4., 4.), (5., 5., 5.), (0., 0., 0.))
    w.tick()
    h = w.contact.hand('right')
    assert (np.linalg.norm(h['softForceN']) > 10.) == excess
    assert h['stiffnessEstimateNPerMm'] == 0.
    before = w.snapshot()
    monkeypatch.setenv('RESECTIONLAB_NATIVE_PROJECTION', '1')
    clone = native.World(scene, initial, rate)
    clone.restore(before)
    assert clone.contact.parameters()['projectionRevision'] == 2
    for world in (w, clone):
        world.tick()
        h = world.contact.hand('right')
        assert h['limited'] == excess
        assert h['movedMm'] == pytest.approx((2. if excess else 15.) / rate)
        assert h['position'][2] > 7.5
    assert clone.snapshot() == w.snapshot()

    # Clear the tissue as the tool recoils. The old load must neither
    # leave a force in free air nor send the instrument back on tick 3.
    w.restore(before)
    w.grid.clear_solid(dict(kind='capsule', a=[4., 4., 7.], b=[4., 4., 9.], radius=2.), None)
    w.tick()
    h = w.contact.hand('right')
    assert not h['contact'] and h['movedMm'] > 0.
    np.testing.assert_array_equal(h['forceN'], 0.)
    np.testing.assert_array_equal(h['offsetMm'], 0.)
    w.tick()
    assert w.contact.hand('right')['movedMm'] == pytest.approx(0.)

    clone.restore(before)
    clone.contact.set_parameters({'projectionRevision': 1})
    old = clone.snapshot()
    w.restore(old)
    assert w.snapshot() == old and w.contact.parameters()['projectionRevision'] == 1
    w.tick()
    assert w.contact.hand('right')['movedMm'] > (50. if excess else 3.)


def test_recovery_speed_is_bounded_and_archived():
    scene = scene_of((8, 8, 8), tools=[dict(id='probe', toolShape=sphere(1.))])
    w = native.World(scene)
    assert w.contact.parameters()['recoveryMmPerS'] == 2.
    contact = native.Runner(scene, {}, real_time=False, prime=False).contact_parameters
    assert contact['recoveryMmPerS'] == 2. and tuple(contact['recoveryRangeMmPerS']) == (0., 10.)
    assert contact['recoveryProvenance'].startswith('ASSUMED')
    start = w.snapshot()
    for speed in (-.1, 10.1, np.nan, np.inf):
        with pytest.raises(ValueError, match='recoveryMmPerS'):
            w.contact.set_parameters({'recoveryMmPerS': speed})
        assert w.snapshot() == start
    w.contact.set_parameters({'recoveryMmPerS': 0.})
    unloaded = w.snapshot()
    w.contact.set_parameters({'recoveryMmPerS': 10.})
    assert w.snapshot() != unloaded != start
    w.restore(unloaded)
    assert w.contact.parameters()['recoveryMmPerS'] == 0.
    w.restore(start)
    assert w.contact.parameters()['recoveryMmPerS'] == 2.


@pytest.mark.parametrize('aperture', [1, 2])
@pytest.mark.parametrize('projection', [1, 2, 3])
def test_a_new_world_under_an_earlier_projection_restores_what_it_saved(monkeypatch, projection, aperture):
    import struct
    import test_physics_grasp as grasp

    monkeypatch.setenv('RESECTIONLAB_NATIVE_PROJECTION', str(projection))
    tool = grasp.jaws(apertureRevision=aperture, gripForceCapN=1., gripStiffnessNPerMm=.1)
    scene = scene_of((8, 8, 8), tools=[tool])
    w = native.World(scene, hands(right=(tool['id'], [4., 4., 12.])), 40.)
    w.tick()
    saved = w.snapshot()
    name = struct.pack('<Q', 7) + b'contact'
    archive, = struct.unpack_from('<I', saved, saved.index(name) + len(name))
    assert archive == {1: 8 + aperture, 2: 11, 3: 12}[projection]   # each carries the recovery speed
    monkeypatch.delenv('RESECTIONLAB_NATIVE_PROJECTION')
    clone = native.World(scene, hands(right=(tool['id'], [4., 4., 12.])), 40.)
    clone.restore(saved)
    assert clone.snapshot() == saved and clone.contact.parameters() == w.contact.parameters()


def test_contact_archives_reject_invalid_law_and_surface():
    import struct
    w, _ = bone_world(rate=40)
    baseline = w.snapshot()
    offset = baseline.index(struct.pack('<Q', 7) + b'contact') + 8 + len(b'contact')
    for revision in (6, 7, 8):
        for law, surface in ((0, 1), (5, 1), (1, 3), (4, 2)):
            data = bytearray(baseline)
            struct.pack_into('<I', data, offset, revision)
            struct.pack_into('<II', data, offset+13, law, surface)
            with pytest.raises(ValueError, match='contact law revision'):
                w.restore(bytes(data))
            assert w.snapshot() == baseline



@pytest.mark.xfail(strict=True, reason=(
    'I1 (December 21): a still tool resting in contact keeps its region solving every tick: the contact rows come back '
    'with bitwise different poses (review finding 3), so the S5 rest under unchanged rows never applies; a CUSA pressed '
    '3 mm into the brain and left still for 60 s solved on every one of the last 1,200 ticks (1 round, 5 CG iterations)'))
def test_real_start_a_still_pressed_tool_lets_the_brain_rest():
    """Work counter: brain regional solves (rounds) over the last 400 of 2,400 still ticks after a 3 mm press. The slowest
    declared relaxation branch is 20 s (800 ticks); 2,000 ticks later the field must be at rest."""
    engine, scene = _start('prepared')
    point, outward = _site()
    world = _world(engine, scene)
    _press(world, point, outward, 3., 64)
    solving = 0
    for i in range(2400):
        world.tick()
        if i >= 2000:
            solving += bool(world.soft.report('brain')['rounds'])
    print(f'[I1 still press] brain solved on {solving} of the last 400 still ticks; load {os.getloadavg()[0]:.2f}')
    assert solving == 0



def test_oblique_vein_stop_reports_a_point_on_the_accepted_shaft():
    """The sample and the displayed shaft edge both meet x=14 at z=14..16, well above the tip."""
    q = (Rotation.from_rotvec([0., .16, 0.]) * Rotation.from_quat(DOWN)).as_quat()
    w = native.World(vessel_scene(), hands(right=('probe', (9., 10., 6.), q)))
    w.tick()
    move(w, 'right', (15., 10., 6.), q=q)
    for _ in range(48):
        w.tick()
    raw = w.snapshot()
    hand = w.hands()[1]
    assert stopped(w) == (None, 'vein')
    tip, shaft, other_tip, other_shaft = hand['stopPoints']
    assert tip is None and other_tip is None and other_shaft is None
    x, y, z, label, along = shaft
    assert (label, along) == (2, True)
    assert abs(x - 14.) <= .25 and 14 <= z <= 16.
    axis = Rotation.from_quat(hand['quaternion']).apply([0,0,1.])
    r = np.array([x,y,z]) - hand['position']
    assert np.linalg.norm(r - axis * (axis @ r)) == pytest.approx(1.)
    assert axis @ r < -3.
    assert raw == w.snapshot()
    move(w, 'right', (8., 10., 6.), q=q)
    for _ in range(64):
        w.tick()
    assert 'stopPoints' not in w.hands()[1]


def test_return_to_a_cavity_after_motion_and_restore_is_clear_for_the_solid_and_first_ray():
    from resectionlab.surface_agreement import RetainedGrid

    w, top = bone_world()
    labels = np.zeros((24, 24, 16), np.uint16)
    labels[2:22, 2:22, 2:12] = 2
    affine = np.eye(4)
    affine[:3, 3] = -1.5
    start = (10., 10., top + 2.)
    way = ('right', start, (0., 0., -1.), tuple(DOWN), 9.)
    assert w.way_query(*way)['blockKind'] == 'stiff'
    w.grid.clear_solid({'kind': 'capsule', 'a': [10., 10., -1.], 'b': list(start), 'radius': 2.5}, None)
    # Leave, look at intact material elsewhere, and come back with the same tip and shaft.
    move(w, 'right', (15., 10., top + 2.))
    for _ in range(20):
        w.tick()
    assert w.way_query('right', (15., 10., top+2), *way[2:])['blockKind'] == 'stiff'
    again = bone_world()[0]
    again.restore(w.snapshot())
    for world in (w, again):
        move(world, 'right', start)
        for _ in range(20):
            world.tick()
        before = world.snapshot()
        passage = world.way_query(*way)
        assert passage['clear'] and 'firstStiffCell' not in passage
        grid = RetainedGrid.read(world.grid, labels, affine, [dict(id=2, name='Skull', material='bone')], {}, None)
        empty, beside = grid.fronts([start, [15., 10., top+2.]], [way[2]]*2)
        assert empty['front'] == 'empty' and beside['front'] == 'bone' and beside['depth'] == 2.
        assert world.snapshot() == before
        move(world, 'right', (10., 10., 3.))
        for _ in range(30):
            world.tick()
        assert not world.contact.hand('right')['stiff']
        assert world.hands()[1]['position'][2] == pytest.approx(3.)
