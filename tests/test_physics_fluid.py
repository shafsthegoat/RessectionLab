"""Unit P5a of the resident native physics world: the wet field (``Fluid`` in ``physics/fluid.hpp``).

Stage 1, liquid in open space: the frozen E1 conservation fixture (10 mL in, 3 mL aspirated, 2 mL spilled leaves
5 mL; residual <= 0.1 % of handled volume; no negative cell at any tick) and E1b (aspiration clipped to what is
present); a pool comes to a level surface perpendicular to the one gravity vector and re-levels when the posture is
rotated; a dam-break front against the long-time similarity solution of the same transport law; a carved cavity fills
to its rim and spills over its lowest point; a later cut drains it; snapshot, restore and command-log replay; substep
refinement. Stage 2, suction and irrigation: E3's analytic pressure-flow law, a pool emptied along the falling-level
time the law predicts, irrigation at its set flow. Stage 3, bleeding: E2's analytic law, flow against pressure,
opening and back-pressure, tamponade of a venous and an arterial wound, a wound that moves with the tissue, the blood
ledger. Stage 4, coagulation: electrical heat bookkeeping, a sealed wound, a burst seal, E4a calibration and the
held-out E4b. Gate statuses (PASS, FAIL, NOT MEASURED) are printed per case. Expected values come from
``manifests/physics-reference-cases-v1.json``. Skipped when the extension is not built.
"""
from __future__ import annotations

import json
import math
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
MANIFEST = json.loads((ROOT / 'manifests/physics-reference-cases-v1.json').read_text())
CASES = {case['id'].split('-')[0]: case for case in MANIFEST['cases']}
G = 9.80665
DOWN = [1., 0., 0., 0.]        # local +Z (toward tissue) along RAS -Z
MATERIAL = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
            'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
            'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
            'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
MMHG = 133.322387415


def status(ok):
    return 'PASS' if ok else 'FAIL'


# --- fixtures --------------------------------------------------------------------------------------------------------

def nozzle(name='irrigator'):
    """An irrigation nozzle: a thin tube whose distal end (local z = 0) is where irrigant leaves."""
    return dict(id=name, toolShape=dict(profileId=name, parts=[
        dict(a0=[0, 0, -30], a1=[0, 0, 0], b0=[0, 0, 0], b1=[0, 0, 0], radius=.4, role='working',
             form='irrigation-nozzle')], distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.))


def sucker(name='sucker', bore=1.5, length=100., vacuum_kpa=40.):
    """A suction cannula: an exact open mouth of ``bore`` mm at local z = 0 and a suction-lumen part behind it."""
    r = bore / 2.
    return dict(id=name, maxVacuumKPa=vacuum_kpa, suctionTubeLengthMm=length,
                toolShape=dict(profileId=name, parts=[
                    dict(a0=[0, 0, -30], a1=[0, 0, 0], b0=[0, 0, -.1], b1=[0, 0, 0], radius=r + .2, role='working',
                         form='suction-lumen')],
                    distalCount=1, minAperture=0., maxAperture=0., defaultAperture=0.,
                    suctionMouth=dict(start=[0, 0, -10], end=[0, 0, 0], innerRadius=r, outerRadius=r + .2,
                                      openBore=True)))


def box_scene(labels, *, gravity=(0., 0., -G), tools=(), fluid=None, regions=None, soft=None, spacing=1.):
    affine = np.eye(4) * spacing
    affine[3, 3] = 1.
    regions = regions or [{'id': 1, 'material': 'bone'}]
    return native.Scene(labels, affine, regions, list(tools), MATERIAL, soft,
                        None if gravity is None else list(gravity), fluid=fluid)


def hands(right=None, left=None, parameters=None, active=True):
    out = {}
    for slot, spec in (('left', left), ('right', right)):
        if spec is None:
            out[slot] = {'instrument': '', 'position': [0., 0., 900.], 'quaternion': [0., 0., 0., 1.],
                         'inserted': False, 'active': False, 'parameters': {}}
        else:
            name, position = spec[:2]
            out[slot] = {'instrument': name, 'position': [float(v) for v in position],
                         'quaternion': [float(v) for v in (spec[2] if len(spec) > 2 else DOWN)],
                         'inserted': True, 'active': active, 'parameters': dict((parameters or {}).get(slot, {}))}
    return out


def cell_of(shape, i, j, k):
    return (i * shape[1] + j) * shape[2] + k


def cavity_block(shape=(24, 24, 30), cavity=((4, 20), (4, 20), (4, 30)), **kw):
    """Label 1 everywhere except an open cavity (label 0); RAS = voxel index (1 mm cells)."""
    labels = np.ones(shape, np.uint16)
    (a, b), (c, d), (e, f) = cavity
    labels[a:b, c:d, e:f] = 0
    return labels, box_scene(labels, **kw)


def whole(shape):
    return [0, shape[0] - 1, 0, shape[1] - 1, 0, shape[2] - 1]


def no_negative(fluid):
    return fluid.min_quanta() >= 0


def surface_heads(world, fluid, lo=.02, hi=.98):
    """Heads of the partly filled cells (the free surface), excluding residues of a few quanta."""
    cells, mm3 = fluid.liquid()
    out = []
    for cell, v in zip(cells, mm3.sum(axis=1)):
        cap = fluid.capacity(world, int(cell))
        if cap and lo <= v / cap <= hi:
            out.append(fluid.head(world, int(cell)))
    return np.asarray(out)


def run_until_rest(world, limit=4000):
    for n in range(limit):
        world.tick()
        if world.fluid.at_rest:
            return n + 1
    return None


# --- stage 1: liquid in open space -------------------------------------------------------------------------------------

def e1_world(substeps=0):
    """The E1 cavity: 22 x 22 mm floor, 40 mm deep (capacity 19.4 mL > 10 mL), closed, an irrigation nozzle on the
    left hand and a 1.5 mm suction cannula on the right, both near the floor."""
    shape = (26, 26, 44)
    labels, scene = cavity_block(shape, ((2, 24), (2, 24), (2, 42)), tools=[nozzle(), sucker()])
    world = native.World(scene, hands(right=('sucker', (12., 12., 3.)), left=('irrigator', (6., 6., 20.)),
                                      parameters={'left': {'irrigationMlPerMin': 0.}, 'right': {'aspiration': 0.}}))
    world.fluid.declare(whole(shape))
    world.fluid.set_substeps(substeps)
    return world, shape


def set_parameter(world, slot, key, value):
    world.set_goal({'kind': 'activate', 'slot': slot, 'parameters': {key: float(value)}})


def vacuum_for(flow_mm3_s, bore, length, mu, rho, k=1.):
    """Inverse of the E2/E3 law: the pressure (Pa) that drives ``flow`` through the tube."""
    d, L, q = bore * 1e-3, length * 1e-3, flow_mm3_s * 1e-9
    rv = 128. * mu * L / (math.pi * d ** 4)
    rk = k * 8. * rho / (math.pi ** 2 * d ** 4)
    return rv * q + rk * q * q


def test_e1_conservation_fixture_exactly_as_frozen():
    case = CASES['E1']
    ref = case['reference']['values']
    results = []
    for substeps in (1, 2, 5):   # h = 25, 12.5 and 5 ms (the frozen dt sweep is 10, 5 and 1 ms; the tick is 25 ms)
        world, shape = e1_world(substeps)
        fluid = world.fluid
        q = fluid.quantum_mm3
        mu, rho = fluid.number('irrigantViscosityPaS'), fluid.number('irrigantDensityKgPerM3')
        set_parameter(world, 'left', 'irrigationMlPerMin', 60.)            # 1 mL/s for 10 s
        negatives = 0
        for _ in range(400):
            world.tick()
            negatives += not no_negative(fluid)
        set_parameter(world, 'left', 'irrigationMlPerMin', 0.)
        assert abs(fluid.ledger()['irrigated']['irrigant'] - 10000.) <= q
        # 0.5 mL/s for 6 s through the 1.5 mm, 100 mm cannula: the vacuum the E3 law needs for that flow.
        aspiration = vacuum_for(500., 1.5, 100., mu, rho) / 40000.
        set_parameter(world, 'right', 'aspiration', aspiration)
        for _ in range(240):
            world.tick()
            negatives += not no_negative(fluid)
        set_parameter(world, 'right', 'aspiration', 0.)
        # Spill 1 mL/s over a lip for 2 s (the fixture's lip, booked as spilled).
        for _ in range(80):
            fluid.withdraw(world, [12., 12., 30.], 80., 25., spill=True)
            world.tick()
            negatives += not no_negative(fluid)
        for _ in range(40):   # hold
            world.tick()
        led = fluid.ledger()
        v_in, v_asp, v_sp, v_fin = led['addedMm3'], led['aspiratedMm3'], led['spilledMm3'], led['heldMm3']
        handled = v_in + v_asp + v_sp
        residual = abs(v_fin - (v_in - v_asp - v_sp)) / handled * 100.
        results.append((substeps, v_in, v_asp, v_sp, v_fin, residual, negatives, led['residualQuanta']))
        assert led['residualQuanta'] == 0 and negatives == 0
        assert residual <= case['tolerance']['residual_percent_max']
        assert abs(v_in - ref['V_in_mL'] * 1000.) <= q
        assert abs(v_asp - ref['V_aspirated_mL'] * 1000.) <= 2 * q * 240 * substeps   # carried remainders
        assert abs(v_sp - ref['V_spilled_mL'] * 1000.) <= 1.
        assert abs(v_fin - ref['V_final_mL'] * 1000.) <= 2.
    for substeps, v_in, v_asp, v_sp, v_fin, residual, negatives, rq in results:
        print(f'[E1 h={25. / substeps:.1f} ms] in {v_in / 1e3:.6f} mL, aspirated {v_asp / 1e3:.6f} mL, spilled '
              f'{v_sp / 1e3:.6f} mL, final {v_fin / 1e3:.6f} mL, residual {residual:.2e} % ({rq} quanta), '
              f'negative ticks {negatives}: {status(residual <= .1 and negatives == 0)}')


def test_e1b_over_aspiration_is_clipped_to_what_is_present():
    world, shape = e1_world()
    fluid = world.fluid
    cells = [cell_of(shape, i, j, k) for k in range(2, 12) for i in range(2, 24) for j in range(2, 24)][:3000]
    fluid.add(world, cells, [1.] * len(cells), 'irrigant')
    got = fluid.withdraw(world, [12., 12., 2.], 80., 4000., spill=False)
    led = fluid.ledger()
    assert got == 3000. and led['heldQuanta'] == 0 and no_negative(fluid)
    assert led['residualQuanta'] == 0
    print(f'[E1b] requested 4 mL with {led["addedMm3"] / 1e3:.6f} mL present: aspirated {got / 1e3:.6f} mL, '
          f'held {led["heldMm3"]:.6f} mm^3: PASS')


def trough(gravity, shape=(44, 8, 24)):
    labels = np.ones(shape, np.uint16)
    labels[2:42, 2:6, 2:24] = 0
    return labels, box_scene(labels, gravity=gravity)


def test_a_pool_levels_perpendicular_to_gravity_and_relevels_when_the_posture_rotates():
    tilt = math.radians(30.)
    results = []
    for sign in (1., -1.):
        g = (-G * math.sin(tilt) * sign, 0., -G * math.cos(tilt))
        labels, scene = trough(g)
        world = native.World(scene)
        fluid = world.fluid
        fluid.declare(whole(labels.shape))
        if sign > 0:
            cells = [cell_of(labels.shape, i, j, k) for i in range(18, 26) for j in range(2, 6) for k in range(2, 12)]
            fluid.add(world, cells, [1.] * len(cells), 'irrigant')
        else:   # the same liquid, carried into the rotated posture
            fluid.add(world, carried[0], carried[1], 'irrigant')
        ticks = run_until_rest(world)
        heads = surface_heads(world, fluid)
        cells, mm3 = fluid.liquid()
        x = np.array([int(c) // (labels.shape[1] * labels.shape[2]) for c in cells])
        centroid = float((x * mm3.sum(axis=1)).sum() / mm3.sum())
        results.append((sign, ticks, heads.max() - heads.min(), centroid, len(heads)))
        assert ticks is not None and heads.size and heads.max() - heads.min() <= .25   # one sub-sample
        assert fluid.ledger()['residualQuanta'] == 0 and abs(fluid.ledger()['heldMm3'] - 320.) < 1e-6
        carried = (list(cells), list(mm3.sum(axis=1)))
    assert results[0][3] < 22. < results[1][3]   # the pool runs downhill both ways
    for sign, ticks, spread, centroid, n in results:
        print(f'[level gravity tilt {30 * sign:+.0f} deg] rest after {ticks} ticks, {n} surface cells level within '
              f'{spread:.2e} mm (gate 0.25), pool centroid x {centroid:.2f} mm: PASS')


def barenblatt_front(volume_per_width, kappa, t):
    """Front of the long-time similarity solution of h_t = kappa (h h_x)_x (the diffusion-wave law of a pool of
    stacked square ducts, kappa = rho g a^2 / (28.45 mu)) for ``volume_per_width`` mm^2 released against a wall
    (mirrored: total 2 x volume), at ``t`` s: x_f = sqrt(12 C) tau^(1/3), tau = kappa t / 2,
    C = (3 M / (4 sqrt 12))^(2/3)."""
    m = 2. * volume_per_width
    c = (3. * m / (4. * math.sqrt(12.))) ** (2. / 3.)
    return math.sqrt(12. * c) * (kappa * t / 2.) ** (1. / 3.)


def test_dam_break_front_follows_the_similarity_solution_of_the_transport_law():
    shape = (204, 6, 30)
    labels = np.ones(shape, np.uint16)
    labels[2:202, 2:4, 2:30] = 0          # a channel two cells wide, closed at x = 1.5 mm
    world = native.World(box_scene(labels))
    fluid = world.fluid
    fluid.declare(whole(shape))
    h0, l0 = 20, 10
    cells = [cell_of(shape, i, j, k) for i in range(2, 2 + l0) for j in range(2, 4) for k in range(2, 2 + h0)]
    fluid.add(world, cells, [1.] * len(cells), 'blood')
    rho, mu = fluid.number('bloodDensityKgPerM3'), fluid.number('bloodViscosityPaS')
    kappa = rho * G * 1e-6 / (28.45 * mu) * 1e3          # mm/s for a = 1 mm
    rows = []
    t = 0.
    for target in (1., 2., 4.):
        while t < target - 1e-9:
            world.tick()
            t += 1. / 40.
        c, mm3 = fluid.liquid()
        vol = mm3.sum(axis=1)
        x = np.array([int(v) // (shape[1] * shape[2]) for v in c]) - 1.5   # distance from the wall face
        front = float((x[vol >= .01]).max() + .5)
        ref = barenblatt_front(h0 * l0, kappa, t)
        rows.append((t, front, ref, abs(front - ref) / ref * 100., fluid.timing()['substeps']))
    for t, front, ref, err, sub in rows:
        print(f'[dam break, blood] t {t:.2f} s front {front:.1f} mm, similarity solution {ref:.1f} mm, error '
              f'{err:.1f} % (gate 20), substeps {sub}: {status(err <= 20.)}')
    assert all(err <= 20. for *_, err, _ in rows)
    assert fluid.ledger()['residualQuanta'] == 0


def bowl(notch_depth=4, shape=(30, 30, 30)):
    """A block with a 16 x 16 mm cavity 20 mm deep, open at the top (z = 24) into a region of open air, its rim
    notched ``notch_depth`` mm on the +x side (2 mm wide): the lowest point of the rim."""
    labels = np.zeros(shape, np.uint16)
    labels[2:28, 2:28, 2:24] = 1
    labels[7:23, 7:23, 4:24] = 0
    labels[23:28, 14:16, 24 - notch_depth:24] = 0      # the notch through the +x wall
    return labels


def test_a_carved_cavity_fills_to_its_rim_and_spills_over_its_lowest_point():
    labels = bowl()
    world = native.World(box_scene(labels, tools=[nozzle()]),
                         hands(left=('irrigator', (15., 15., 22.)),
                               parameters={'left': {'irrigationMlPerMin': 30.}}))   # 0.5 mL/s
    fluid = world.fluid
    fluid.declare([3, 26, 3, 26, 3, 29])    # the notch's outer mouth (x = 27) lies outside: it spills there
    first = None
    for n in range(1200):
        world.tick()
        led = fluid.ledger()
        if first is None and led['spilledMm3'] > 0:
            first = (n, led['heldMm3'])
        if first and n > first[0] + 160:
            break
    heads = surface_heads(world, fluid)
    notch_floor, rim = 20. - .5, 24. - .5
    led = fluid.ledger()
    to_notch = 16 * 16 * (notch_floor - 3.5)
    inflow = 500. / 40.
    print(f'[rim spill] spilling from tick {first[0]} with {first[1]:.0f} mm^3 held (the cavity holds {to_notch:.0f} '
          f'mm^3 to the notch floor); irrigating 0.5 mL/s the level holds at {heads.mean():.3f} mm (notch floor '
          f'{notch_floor} mm, rim {rim} mm) and spills {led["spilledMm3"] / (n - first[0]) / inflow * 100.:.1f} % of '
          f'the inflow; residual {led["residualQuanta"]} quanta')
    assert first is not None and first[1] >= to_notch * .99
    # Held above the lowest point of the rim by the head the notch needs to pass the inflow, below the rest of the rim.
    assert notch_floor <= heads.min() and heads.max() <= rim - 1.
    assert led['residualQuanta'] == 0


def drain_time(refinement):
    """Seconds until 90 % of a 2 mL pool has drained through a later 1 mm hole (linear interpolation in the tick)."""
    shape = (30, 30, 30)
    labels = bowl(notch_depth=0)
    labels[7:23, 7:23, 2:4] = 1
    world = native.World(box_scene(labels))
    fluid = world.fluid
    fluid.declare([3, 26, 3, 26, 3, 29])
    fluid.set_refinement(refinement)
    cells = [cell_of(shape, i, j, k) for i in range(7, 23) for j in range(7, 23) for k in range(4, 12)]
    fluid.add(world, cells, [1.] * len(cells), 'irrigant')
    run_until_rest(world)
    held0 = fluid.ledger()['heldMm3']
    world.grid.clear_solid({'kind': 'capsule', 'a': [15., 15., -1.], 'b': [15., 15., 4.4], 'radius': .5}, None)
    t, before, used = 0., held0, 0
    while t < 120.:
        world.tick()
        used = max(used, fluid.timing()['substeps'])
        held = fluid.ledger()['heldMm3']
        if held <= .1 * held0:
            led = fluid.ledger()
            assert led['residualQuanta'] == 0 and led['spilledMm3'] > .85 * held0
            return t + (before - .1 * held0) / (before - held) / 40., used
        before = held
        t += 1. / 40.
    raise AssertionError('not drained')


def test_a_later_cut_drains_the_cavity_and_substep_refinement_keeps_the_drain_time():
    rows = [(k, *drain_time(k)) for k in (1, 2, 4)]
    base = rows[0][1]
    for k, t, used in rows:
        change = abs(t - base) / base * 100.
        print(f'[drain through a later cut] substep x1/{k} (up to {used} per tick): 90 % drained in {t:.3f} s, change '
              f'{change:.2f} % (gate 5): {status(change <= 5.)}')
    assert all(abs(t - base) / base * 100. <= 5. for _, t, _ in rows)


def test_snapshot_restore_and_replay_mid_flow_give_equal_digests():
    world, shape = e1_world()
    fluid = world.fluid
    set_parameter(world, 'left', 'irrigationMlPerMin', 120.)
    for _ in range(30):
        world.tick()
    baseline = world.snapshot()
    for _ in range(30):
        world.tick()
    digest, held = world.digest(), fluid.ledger()['heldQuanta']
    world.restore(baseline)
    assert fluid.ledger()['heldQuanta'] < held
    for _ in range(30):
        world.tick()
    assert world.digest() == digest and fluid.ledger()['heldQuanta'] == held
    # A fresh world restored from the same bytes ticks to the same digest.
    other, _ = e1_world()
    other.restore(baseline)
    for _ in range(30):
        other.tick()
    assert other.digest() == digest


def test_command_log_replay_and_reset_on_the_runner():
    shape = (26, 26, 44)
    _, scene = cavity_block(shape, ((2, 24), (2, 24), (2, 42)), tools=[nozzle(), sucker()])
    h = hands(right=('sucker', (12., 12., 3.)), left=('irrigator', (6., 6., 20.)),
              parameters={'left': {'irrigationMlPerMin': 0.}, 'right': {'aspiration': 0.}})
    world = native.World(scene, h)
    world.fluid.declare(whole(shape))
    start = world.snapshot()
    runner = native.Runner(scene, h, 40., real_time=False, snapshot=start)
    runner.post({'command': 'setGoal', 'goal': {'kind': 'activate', 'slot': 'left',
                                                 'parameters': {'irrigationMlPerMin': 90.}}})
    runner.step(40)
    runner.post({'command': 'setGoal', 'goal': {'kind': 'activate', 'slot': 'right', 'parameters': {'aspiration': .1}}})
    runner.step(40)
    digest = runner.digest()
    log = runner.command_log()
    fields = {d['name'] for d in runner.take_fields()}
    assert {'fluid', 'fluidSpeciesV1', 'fluidLedgerV1'} <= fields
    again = native.Runner(scene, h, 40., real_time=False, snapshot=start)
    for revision, _, command in log:
        if command['command'] == 'stop':
            continue
        again.step(revision - again.revision)
        again.post(command)
    again.step(runner.revision - again.revision)
    assert again.digest() == digest
    again.post({'command': 'reset'})
    again.step(1)
    reset = native.World(scene, h)
    reset.restore(start)
    reset.tick()
    assert again.digest() == reset.digest()


# --- stage 2: suction and irrigation -----------------------------------------------------------------------------------

def deep_pool(species='blood', bore=1.5, length=100., layers=20):
    """The E1 cavity holding ``layers`` full layers (level from the start) and a cannula 1.5 mm above its floor."""
    shape = (26, 26, 44)
    _, scene = cavity_block(shape, ((2, 24), (2, 24), (2, 42)), tools=[nozzle(), sucker(bore=bore, length=length)])
    world = native.World(scene, hands(right=('sucker', (12., 12., 3.)), left=('irrigator', (6., 6., 30.)),
                                      parameters={'left': {'irrigationMlPerMin': 0.}, 'right': {'aspiration': 0.}}))
    fluid = world.fluid
    fluid.declare(whole(shape))
    cells = [cell_of(shape, i, j, k) for k in range(2, 2 + layers) for i in range(2, 24) for j in range(2, 24)]
    fluid.add(world, cells, [1.] * len(cells), species)
    return world, shape


def test_e3_suction_flow_reproduces_the_analytic_pressure_flow_law():
    case = CASES['E3']
    rows = []
    for point in case['reference']['points']:
        world, _ = deep_pool('blood', bore=point['bore_mm'], length=point['tubeLength_mm'])
        fluid = world.fluid
        set_parameter(world, 'right', 'aspiration', point['vacuum_mmHg'] * MMHG / 40000.)
        world.tick()
        before = fluid.ledger()['aspiratedMm3']
        world.tick()
        hand = fluid.hand('right')
        drawn = (fluid.ledger()['aspiratedMm3'] - before) * 40.
        ref = point['Q_mL_per_s'] * 1000.
        err = abs(hand['suctionFlowMm3PerS'] - ref) / ref * 100.
        drawn_err = abs(drawn - ref) / ref * 100.
        rows.append((point, hand['suctionFlowMm3PerS'], drawn, err, drawn_err, hand['submergedShare']))
        assert fluid.ledger()['residualQuanta'] == 0
    for point, q, drawn, err, drawn_err, share in rows:
        print(f'[E3 bore {point["bore_mm"]} mm, {point["vacuum_mmHg"]} mmHg] law {q / 1e3:.6f} mL/s, drawn '
              f'{drawn / 1e3:.6f} mL/s, reference {point["Q_mL_per_s"]:.6f} mL/s: error {err:.4f} % (drawn '
              f'{drawn_err:.3f} %), submerged share {share:.3f} (analytic; measured device response NOT MEASURED): '
              f'{status(err <= 1. and drawn_err <= 1.)}')
    assert all(err <= 1. and drawn_err <= 1. and share == 1. for *_, err, drawn_err, share in rows)


def suction_law(dp, mu, rho, bore, length, k=1.):
    d, L = bore * 1e-3, length * 1e-3
    rv = 128. * mu * L / (math.pi * d ** 4)
    rk = k * 8. * rho / (math.pi ** 2 * d ** 4)
    return 2. * dp / (rv + math.sqrt(rv * rv + 4. * rk * dp)) * 1e9


def test_a_pool_emptied_by_suction_follows_the_falling_level_the_law_predicts():
    shape = (14, 14, 14)
    _, scene = cavity_block(shape, ((2, 12), (2, 12), (2, 14)), tools=[sucker(bore=1., length=100.)])
    centre = 2.5
    world = native.World(scene, hands(right=('sucker', (7., 7., centre)), parameters={'right': {'aspiration': 0.}}))
    fluid = world.fluid
    fluid.declare(whole(shape))
    cells = [cell_of(shape, i, j, k) for k in range(2, 10) for i in range(2, 12) for j in range(2, 12)]
    fluid.add(world, cells, [1.] * len(cells), 'irrigant')
    vacuum = 5. * MMHG
    set_parameter(world, 'right', 'aspiration', vacuum / 40000.)
    mu, rho = fluid.number('irrigantViscosityPaS'), fluid.number('irrigantDensityKgPerM3')
    q0 = suction_law(vacuum, mu, rho, 1., 100.)
    # The law's prediction: a 10 x 10 mm pool from its floor at 1.5 mm; the mouth draws q0 times the submerged share
    # of a sphere of the mouth radius (0.5 mm) about its centre.
    area, floor, radius = 100., 1.5, .5
    marks = {'half': 400., 'mouth top': (centre + radius - floor) * area, 'mouth centre': (centre - floor) * area}
    predicted, v, t, dt = {}, 800., 0., 1e-5
    while v > marks['mouth centre'] - 1e-9:
        z = min(1., max(-1., (floor + v / area - centre) / radius))
        v -= q0 * (2. + 3. * z - z ** 3) / 4. * dt
        t += dt
        for name, mark in marks.items():
            if name not in predicted and v <= mark:
                predicted[name] = t
    measured, before, t = {}, 800., 0.
    world.tick()
    while len(measured) < len(marks) and t < 30.:
        world.tick()
        t += 1. / 40.
        held = fluid.ledger()['heldMm3']
        for name, mark in marks.items():
            if name not in measured and held <= mark:
                measured[name] = t + (before - mark) / (before - held) / 40.
        before = held
    rows = [(name, predicted[name], measured.get(name)) for name in marks]
    for name, p, m in rows:
        err = abs(m - p) / p * 100.
        print(f'[falling level, irrigant, 1.0 mm bore, 5 mmHg: {q0 / 1e3:.4f} mL/s] {name}: measured {m:.3f} s, law '
              f'{p:.3f} s, error {err:.2f} % (gate 5): {status(err <= 5.)}')
    assert all(abs(m - p) / p <= .05 for _, p, m in rows[:2])
    assert fluid.ledger()['residualQuanta'] == 0


def test_irrigation_fills_at_its_set_flow_exactly():
    world, shape = e1_world()
    fluid = world.fluid
    set_parameter(world, 'left', 'irrigationMlPerMin', 12.)
    for _ in range(120):
        world.tick()
    led = fluid.ledger()
    assert abs(led['irrigated']['irrigant'] - 12000. / 60. * 3.) <= fluid.quantum_mm3
    assert led['residualQuanta'] == 0 and led['heldMm3'] == led['addedMm3']
    print(f'[irrigation] 12 mL/min for 3 s: {led["irrigated"]["irrigant"]:.6f} mm^3 (set 600 mm^3), residual '
          f'{led["residualQuanta"]} quanta: PASS')
