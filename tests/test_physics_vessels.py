"""Vessels that deform (``Vessels`` in ``physics/vessels.hpp``, ``vesselRevision`` 1): a cortical vein lying on soft brain and
entering a dural sinus. Each law has a control in which no effect is the right answer. Skipped when the extension is not built.

The coupon: a 1 mm grid; brain (label 1) to z = 12 mm; a vein (label 3, 2 x 2 cells, declared calibre 2.4 mm) on it along x at
y = 15, z = 13; a sinus (label 4, 5 x 5 cells, across the vein's end) held in bone (label 2); open field above.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

native = physics_world.module()
if not hasattr(native, 'Vessels'):
    pytest.skip('the native build is older than the vessels it tests', allow_module_level=True)

SHAPE = (48, 30, 34)
FULL = (1 << 64) - 1
DOWN = [1., 0., 0., 0.]
MMHG = 133.322387415
NUMBERS = {key: value for key, (value, _) in physics_world.VESSEL_PARAMETERS.items()}
MATERIAL = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none', 'declarationJson': '{}',
            'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8), 'startEmptied': np.zeros(0, np.int64),
            'startCells': np.zeros(0, np.int64), 'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}


def cell(i, j, k):
    return (i * SHAPE[1] + j) * SHAPE[2] + k


def tool(name, parts, **kw):
    return dict(id=name, **{k: v for k, v in kw.items() if k != 'shape'},
                toolShape=dict(profileId=name, parts=parts, distalCount=kw.get('shape', {}).get('distalCount', 1), minAperture=0.,
                               maxAperture=0., defaultAperture=0., **{k: v for k, v in kw.get('shape', {}).items() if k != 'distalCount'}))


def rod(name='rod', radius=.5):
    return tool(name, [dict(a0=[0, 0, -60], a1=[0, 0, 0], b0=[0, 0, -radius], b1=[0, 0, 0], radius=radius, role='working',
                            form='probe-tip')])


def bipolar(gap=1.5, radius=.3):
    return tool('bipolar', [dict(a0=[s * gap / 2, 0, -30], a1=[0, 0, 0], b0=[s * gap / 2, 0, 0], b1=[0, 0, 0], radius=radius,
                                 role='working', form='electrode') for s in (-1, 1)], shape=dict(distalCount=2))


def sucker(bore=1.5):
    r = bore / 2.
    return tool('sucker', [dict(a0=[0, 0, -30], a1=[0, 0, 0], b0=[0, 0, -.1], b1=[0, 0, 0], radius=r + .2, role='working',
                                form='suction-lumen')], maxVacuumKPa=40., suctionTubeLengthMm=100.,
                shape=dict(suctionMouth=dict(start=[0, 0, -10], end=[0, 0, 0], innerRadius=r, outerRadius=r + .2, openBore=True)))


def hands(right=None, left=None, parameters=None):
    out = {}
    for slot, spec in (('left', left), ('right', right)):
        name, position = spec or ('', (0., 0., 900.))
        out[slot] = {'instrument': name, 'position': [float(v) for v in position], 'quaternion': DOWN, 'inserted': bool(spec),
                     'active': bool(spec), 'parameters': dict((parameters or {}).get(slot, {})) if spec else {}}
    return out


def coupon(*, declared=True, calibre=2.4, mmhg=10., right=None, left=None, parameters=None, tools=None, numbers=None, sinus=True):
    """(world, vein cells). The vein runs from x = 3 to the sinus at x = 38..42."""
    labels = np.zeros(SHAPE, np.uint16)
    labels[:, :, :12] = 1
    labels[3:38, 14:16, 12:14] = 3
    if sinus:
        labels[37:, :, 10:] = 2
        labels[37:, :, 10:17][:, 13:17, 2:4] = 0
        labels[38:43, :, 11:16] = 4
        labels[37, 14:16, 12:14] = 3
    vein, dural = (np.flatnonzero(labels.reshape(-1) == n).astype(np.int64) for n in (3, 4))
    segments = [{'id': 'vein', 'kind': 2, 'calibreMm': calibre, 'lengthMm': 35., 'cells': vein}]
    if sinus:
        segments.append({'id': 'sinus', 'kind': 2, 'calibreMm': 1., 'lengthMm': 30., 'cells': dural})
    fluid = {'segments': segments, 'numbers': {'venousPressureMmHg': mmhg, **(NUMBERS if declared else {}), **(numbers or {})}}
    regions = [{'id': 1, 'material': 'brain'}, {'id': 2, 'material': 'bone'}, {'id': 3, 'material': 'vessel', 'vesselWall': 1.},
               {'id': 4, 'material': 'vessel', 'vesselWall': 1.}]
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [1000.], 'poissonRatio': .45, 'cellsPerElement': 2,
                         'tensileTearStrain': 0.}]}
    affine = np.eye(4)
    affine[:3, 3] = .5
    scene = native.Scene(labels, affine, regions, list(tools or [rod(), bipolar(), sucker()]), MATERIAL, soft, [0., 0., -9.80665], fluid=fluid)
    world = native.World(scene, hands(right, left, parameters))
    world.fluid.declare([0, SHAPE[0] - 1, 0, SHAPE[1] - 1, 0, SHAPE[2] - 1])
    return world, vein


def ticks(world, n):
    for _ in range(n):
        world.tick()


def move(world, p, slot='right', speed=15., n=None):
    start = next(h for h in world.hands() if h['slot'] == slot)['position']
    world.set_goal({'kind': 'move', 'slot': slot, 'pose': {'position': [float(v) for v in p], 'quaternion': DOWN}, 'speedMmPerSecond': speed})
    ticks(world, n or int(math.dist(start, p) / speed * 40) + 12)


def drive(world, slot='right', **parameters):
    world.set_goal({'kind': 'activate', 'slot': slot, 'parameters': {k: float(v) for k, v in parameters.items()}})


def transect(world, x=20):
    """The vein cut across at x (one cell)."""
    world.external_cut([cell(x, j, k) for j in (14, 15) for k in (12, 13)], [FULL] * 4)


def q_ref(d):   # mm^3/s
    return 232. * 1000. / 60. * (d / 6.2) ** 3.5


def chain(world):
    nodes, edges = world.vessels.nodes(), world.vessels.edges()
    return nodes, edges, [i for i, e in enumerate(edges) if e['entry']]


# --- declaration and graph ---------------------------------------------------------------------------------------------

def test_an_undeclared_world_has_no_vessel_family_and_an_unknown_revision_is_refused():
    world, _ = coupon(declared=False)
    assert world.vessels is None
    with pytest.raises(ValueError, match='vessel revision'):
        coupon(numbers={'vesselRevision': 2.})


def test_the_vein_is_one_chain_into_the_sinus_and_each_label_has_its_own_calibre():
    world, _ = coupon()
    nodes, edges, entries = chain(world)
    vein, sinus = [n for n in nodes if n['segment'] == 0], [n for n in nodes if n['segment'] == 1]
    assert len(entries) == 1 and edges[entries[0]]['limit'] == 1.25
    assert sum(not e['entry'] and nodes[e['a']]['segment'] == 0 for e in edges) == len(vein) - 1
    assert {n['calibreMm'] for n in vein} == {2.4} and not any(n['sinus'] for n in vein)
    assert all(n['sinus'] and 4.5 < n['calibreMm'] < 6.5 for n in sinus)          # 25 mm^2 of label: 5.6 mm
    assert all(n['anchors'] > 0 for n in vein[2:-2])


def test_an_intact_vein_carries_the_declared_through_flow():
    for calibre in (2.4, 2.0):
        world, _ = coupon(calibre=calibre)
        nodes, edges, entries = chain(world)
        flow = abs(world.vessels.flow_through(entries[0]))
        print(f'[through flow] {calibre} mm: {flow * .06:.2f} mL/min, declared {q_ref(calibre) * .06:.2f}')
        assert flow == pytest.approx(q_ref(calibre), rel=.25)                      # the sinus stands 2 mmHg above its outlet
    ticks(world, 5)
    assert world.fluid.wounds() == [] and world.vessels.timing()['active'] == 0


# --- the wall ------------------------------------------------------------------------------------------------------------

def test_touch_and_compression_move_and_flatten_the_vein_without_injury_and_it_recovers():
    world, vein = coupon(right=('rod', (20., 15., 18.)))
    ticks(world, 2)
    assert max(np.abs(world.vessels.shift(int(c))).max() for c in vein) == 0.
    free = min(e['lumen'] for e in world.vessels.edges())
    move(world, (20., 15., 12.9))
    pressed = min(e['lumen'] for e in world.vessels.edges())
    down = min(world.vessels.shift(int(c))[2] for c in vein)
    force = world.vessels.force('right')
    entry = chain(world)[2][0]
    held = abs(world.vessels.flow_through(entry))
    move(world, (20., 15., 18.))
    ticks(world, 40)
    after = max(np.abs(world.vessels.shift(int(c))).max() for c in vein)
    again = abs(world.vessels.flow_through(entry))
    print(f'[compression] lumen {free:.3f} -> {pressed:.4f}, moved {down:.2f} mm, force on the tool {force[2]:.3f} N, flow {again:.1f} -> '
          f'{held:.1f} mm^3/s; after release {after:.4f} mm')
    assert free == 1. and pressed < .5 and down < -.1 and force[2] > 0. and held < again
    assert after < .05 and world.fluid.wounds() == [] and world.fluid.ledger()['bled']['blood'] == 0.


def test_the_push_on_the_tool_is_what_the_bed_and_the_walls_bear():
    world, _ = coupon(right=('rod', (20., 15., 18.)), sinus=False)
    move(world, (20., 15., 13.4))
    ticks(world, 40)
    nodes = world.vessels.nodes()
    # Fixed bed: the brain here is not in an active box, so each node bears K u on its touching area.
    bed = 0.
    for n in nodes:
        faces = sum((c % SHAPE[2]) == 12 for c in n['cells'])
        bed += .0126 * faces * n['displacement'][2]
    force = world.vessels.force('right')[2]
    print(f'[balance] on the tool {force:.5f} N, borne by the bed {-bed:.5f} N')
    assert force > 0. and force == pytest.approx(-bed, rel=.02)


def pushed_aside(distance, x=33.):
    world, vein = coupon(right=('rod', (x, 12., 12.6)))
    ticks(world, 2)
    move(world, (x, 12. + distance, 12.6))
    return world, vein


def test_a_vein_drawn_past_its_limit_parts_at_the_sinus_and_a_smaller_draw_does_not():
    mild, _ = pushed_aside(3.)
    strain = max(e['stretch'] / e['limit'] for e in mild.vessels.edges())
    hard, _ = pushed_aside(12.)
    torn = [e for e in hard.vessels.edges() if e['torn']]
    stumps = hard.vessels.stumps()
    print(f'[avulsion] 3 mm: {strain:.3f} of the limit, wounds {len(mild.fluid.wounds())}; 12 mm: torn {[(e["entry"], e["limit"]) for e in torn]}, '
          f'stumps {[(s["node"], round(s["flowMm3PerS"], 1)) for s in stumps]}')
    assert 0. < strain < 1. and mild.fluid.wounds() == []
    assert len(torn) == 1 and torn[0]['entry'] and len(hard.fluid.wounds()) == 1
    assert len(stumps) == 2 and sum(s['flowMm3PerS'] for s in stumps) > 0.
    assert any(cause & 8 for cause in hard.cutting.ledger()['lacerated'].values()) or hard.fluid.wounds()


def test_the_vein_rides_on_the_brain_it_lies_on():
    world, vein = coupon()
    world.soft.declare('brain', (20., 15., 8.), (10., 8., 4.))
    world.soft.set_dirichlet('brain', 1, (20., 15., 10.), (4., 4., 2.), (0., 0., -2.))
    ticks(world, 10)
    middle = world.vessels.shift(cell(20, 14, 12))
    far = world.vessels.shift(cell(4, 14, 12))
    print(f'[bed] brain lowered 2 mm: the vein over it {middle}, 16 mm away {far}')
    assert -2.05 < middle[2] < -1. and abs(far[2]) < .2
    assert world.fluid.wounds() == []


# --- the blood -----------------------------------------------------------------------------------------------------------

def expected_stump(p_mmhg, conductance, area, back=0.):
    """Flow (mm^3/s) through an orifice behind a linear source: p - q/G = rho q^2 / (2 A^2)."""
    p, g, a = (p_mmhg - back) * MMHG, conductance, area * 1e-6
    if p <= 0.:
        return 0.
    k = 1060. / (2. * a * a)
    return (-1. / g + math.sqrt(1. / (g * g) + 4. * k * p)) / (2. * k) * 1e9


def test_both_ends_of_a_cut_vein_bleed_by_their_own_pressures():
    area = math.pi * 2.4 ** 2 / 4.
    for mmhg in (10., 1., -4., -12.):
        world, _ = coupon(mmhg=mmhg)
        transect(world)
        world.tick()
        nodes = world.vessels.nodes()
        cortical, dural = sorted(world.vessels.stumps(), key=lambda s: nodes[s['node']]['rest'][0])
        rise = expected_stump(mmhg + 9.5, q_ref(2.4) * 1e-9 / (9.5 * MMHG), area)
        print(f'[transection {mmhg:+.0f} mmHg] cortical stump {cortical["flowMm3PerS"] * .06:.2f} mL/min (source law {rise * .06:.2f}), '
              f'sinus stump {dural["flowMm3PerS"] * .06:.2f} mL/min, air may enter {cortical["airEntryPossible"], dural["airEntryPossible"]}')
        assert cortical['flowMm3PerS'] == pytest.approx(rise, rel=.05, abs=1e-9)
        assert (dural['flowMm3PerS'] > 0.) == (mmhg > 0.)
        assert dural['airEntryPossible'] == (mmhg < 0.) and cortical['airEntryPossible'] == (mmhg < -9.5)
        assert cortical['position'][0] < dural['position'][0]


def test_the_ledger_holds_every_drop_and_restoring_mid_bleed_continues_identically():
    world, vein = coupon(right=('rod', (28., 15., 18.)))
    transect(world)
    move(world, (28., 15., 13.2), n=20)
    archive = world.snapshot()
    ticks(world, 40)
    first = world.digest()
    led = world.fluid.ledger()
    flowed = sum(w['outflowMm3'] for w in world.fluid.wounds())
    world.restore(archive)
    ticks(world, 40)
    print(f'[ledger] bled {led["bled"]["blood"]:.2f} mm^3, held {led["heldMm3"]:.2f}, spilled {led["spilledMm3"]:.2f}, residual {led["residualQuanta"]}')
    assert led['residualQuanta'] == 0 and led['bled']['blood'] == pytest.approx(flowed, abs=1e-6) and flowed > 0.
    assert world.digest() == first


# --- treatment -----------------------------------------------------------------------------------------------------------

def test_pressing_the_vein_upstream_slows_its_stump_only_while_it_is_held():
    world, _ = coupon(right=('rod', (10., 15., 18.)))
    transect(world)
    flow = lambda: sorted(((s['node'], s['flowMm3PerS']) for s in world.vessels.stumps()))
    ticks(world, 4)
    free = flow()
    move(world, (10., 15., 12.4))
    held = flow()
    move(world, (10., 15., 18.))
    ticks(world, 40)
    after = flow()
    print(f'[compression upstream] free {free}, held {held}, released {after}')
    assert sum(q for _, q in held) < .6 * sum(q for _, q in free)
    assert sum(q for _, q in after) > .95 * sum(q for _, q in free) * .8


def test_a_seal_belongs_to_one_end_and_outlasts_suction_and_power():
    world, _ = coupon(right=('bipolar', (19., 15., 20.)), left=('sucker', (12., 20., 25.)),
                      parameters={'right': {'electrodePowerW': 0.}, 'left': {'aspiration': 0.}})
    transect(world)
    ticks(world, 4)
    open_flow = sum(s['flowMm3PerS'] for s in world.vessels.stumps())
    seals = []
    for x in (19., 22.):
        move(world, (x, 15., 13.2), speed=30.)
        drive(world, electrodePowerW=12.)
        for _ in range(400):
            world.tick()
            if sum(s['sealed'] for s in world.vessels.stumps()) > len(seals):
                break
        drive(world, electrodePowerW=0.)
        seals.append([s['sealed'] for s in world.vessels.stumps()])
        flows = [s['flowMm3PerS'] for s in world.vessels.stumps()]
        print(f'[bipolar at x = {x}] seals {seals[-1]}, flows {flows}, burst {[round(s["burstMmHg"]) for s in world.vessels.stumps()]}')
        move(world, (x, 15., 20.), speed=30.)
    assert sum(seals[0]) == 1 and sum(seals[1]) == 2 and open_flow > 0.
    bled = world.fluid.ledger()['bled']['blood']
    move(world, (20.5, 15., 12.6), slot='left', speed=30.)
    drive(world, slot='left', aspiration=1.)
    ticks(world, 40)
    drive(world, slot='left', aspiration=0.)
    ticks(world, 40)
    led = world.fluid.ledger()
    print(f'[after suction] aspirated {led["aspiratedMm3"]:.1f} mm^3, bled since {led["bled"]["blood"] - bled:.4f}')
    assert all(s['sealed'] for s in world.vessels.stumps()) and led['bled']['blood'] == bled
    assert led['aspiratedMm3'] > 0. and led['residualQuanta'] == 0


def test_suction_clears_the_field_and_does_not_treat():
    world, _ = coupon(left=('sucker', (20.5, 15., 12.8)), parameters={'left': {'aspiration': 0.}})
    transect(world)
    ticks(world, 40)
    before = world.vessels.stumps()
    held = world.fluid.ledger()['heldMm3']
    drive(world, slot='left', aspiration=1.)
    ticks(world, 60)
    after = world.vessels.stumps()
    led = world.fluid.ledger()
    print(f'[suction] held {held:.1f} -> {led["heldMm3"]:.1f} mm^3, flow {[round(s["flowMm3PerS"], 1) for s in before]} -> {[round(s["flowMm3PerS"], 1) for s in after]}')
    assert led['heldMm3'] < held and sum(s['flowMm3PerS'] for s in after) >= .95 * sum(s['flowMm3PerS'] for s in before)
    assert not any(s['sealed'] for s in after)


# --- the parts of other families ---------------------------------------------------------------------------------------------

def test_a_yielding_vessel_is_no_rigid_stop_and_an_undeclared_one_still_is():
    """contact.cpp: a tool pushed down on the vein. The rigid label stops it at the wall; the vein lets it sink into the bed."""
    reached = {}
    for declared in (False, True):
        world, _ = coupon(declared=declared, right=('rod', (20., 15., 18.)))
        move(world, (20., 15., 12.5))
        reached[declared] = next(h for h in world.hands() if h['slot'] == 'right')['position'][2]
    print(f'[rod aimed at z = 12.5] rigid vein stops it at {reached[False]:.2f}, a yielding one at {reached[True]:.2f}')
    assert reached[False] > 13.7 and reached[True] < 13.2


def test_a_rinsed_cutter_puts_its_irrigant_in_the_ledger_and_an_undeclared_one_none():
    """fluid_instruments.hpp: ``coaxialIrrigationMlPerMin``."""
    for rate in (0., 4.):
        cutter = sucker()
        cutter['id'] = cutter['toolShape']['profileId'] = 'cutter'
        if rate:
            cutter['coaxialIrrigationMlPerMin'] = rate
        world, _ = coupon(right=('cutter', (20., 22., 14.)), parameters={'right': {'aspiration': 0.}}, tools=[cutter])
        ticks(world, 40)
        led = world.fluid.ledger()
        assert led['irrigated']['irrigant'] == pytest.approx(rate * 1000. / 60., abs=.01) and led['residualQuanta'] == 0
