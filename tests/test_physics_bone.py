"""P4a and Q3 (rotary revision 2). Numerical checks use synthetic coupons. The held-out experiment requires explicit
opt-in. Q3 changed the expectations of ``test_full_engagement_and_work`` and ``test_last_lamina_failure`` (a ball end's
thrust is now the feed component of the edge's normal force, pi/4 of revision 1's on a full plunge; revision 1 stays
checked) and replaced the revision-1 fit in ``test_calibration_reproduction``."""
import math
import os
import re
import struct
import sys
import threading
import time

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab import physics_world as pw

if not pw.available():
    pytest.skip(pw.unavailable_reason(), allow_module_level=True)

import test_physics_cutting as cut

native = pw.module()
OUT = cut.ROOT / 'testcases/outputs/sandbox-20261214/p4a'
PI = math.pi
SYNTH = dict(specificCuttingEnergyJPerMm3=.25, feedCoefficientMPa=500., chipExponent=1.)


def tool(radius=1.25, *, side=False, **overrides):
    form = 'side-cutter' if side else 'fluted-burr'
    drive = {k: v for k, (v, _) in pw.ROTARY_DRIVES[form].items()}
    drive.update(couplingForceCapN=1000., couplingStiffnessNPerMm=1e7)
    drive.update(overrides)
    part = dict(a0=[0, 0, -8 if side else 0], b0=[0, 0, 0], a1=[0]*3, b1=[0]*3,
                radius=radius, form=form, role='working')
    return dict(id='cutter', toolShape=dict(profileId='cutter', parts=[part], distalCount=1,
                minAperture=0., maxAperture=0., defaultAperture=0.), **drive)


def specimen(bit, layers, *, spacing=.5, extent=(10, 10)):
    counts = [round(t / spacing) for t, _ in layers]
    labels = np.zeros((*(round(x / spacing) for x in extent), sum(counts)), np.uint16)
    regions = []
    k = 0
    for i, ((_, numbers), n) in enumerate(zip(layers, counts), 1):
        labels[:, :, k:k+n] = i
        regions.append(dict(id=i, material='coupon', **numbers))
        k += n
    affine = np.diag([spacing, spacing, -spacing, 1.])
    affine[:3, 3] = [*(.5 * spacing - np.asarray(extent) / 2), -.5 * spacing]
    grid = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}',
                piaCells=np.zeros(0, np.int64), piaValues=np.zeros((0, 64), np.int8),
                startEmptied=np.zeros(0, np.int64), startCells=np.zeros(0, np.int64),
                startMasks=np.zeros(0, np.uint64), startRemovedByLabel={})
    return native.Scene(labels, affine, regions, [bit], grid)


def start(scene, xyz, q=cut.DOWN, *, hz=40, on=True, wet=0.):
    hands = cut.hands(right=('cutter', xyz, q), parameters={'irrigation': wet})
    hands['right']['active'] = on
    return native.World(scene, hands, rate_hz=hz)


def advance(w, v, ticks):
    cut.steer(w, 'right', v)
    trace = []
    for _ in range(ticks):
        w.tick()
        row = w.cutting.hand('right')
        row['z'] = w.contact.hand('right')['position'][2]
        trace.append(row)
    return trace


def plunge(v=3., radius=1.25, material=SYNTH, on=True, **drive):
    w = start(specimen(tool(radius, **drive), [(6., material)]), [0, 0, radius], on=on)
    return w, advance(w, (0., 0., -v), int(4. * w.rate_hz / v))


@pytest.mark.parametrize('radius,feed,rpm,revision', [(1.25, 3., 60000, 2), (1.25, 6., 60000, 2), (1.25, 3., 30000, 2),
                                                      (2., 3., 60000, 2), (1.25, 3., 60000, 1)])
def test_full_engagement_and_work(radius, feed, rpm, revision):
    w, rows = plunge(feed, radius, spindleRpm=rpm, rotaryRevision=revision)
    r = rows[-1]
    # Revision 2 projects the normal edge force on the feed: integral of R cos^2 over the ball's quarter arc, pi R / 4.
    expected = 500 * radius * feed / (rpm/60) * (PI/4 if revision == 2 else 1.)
    assert r['thrustN'] == pytest.approx(expected, rel=.03)
    assert r['chipMm'] == pytest.approx(feed / (2 * rpm/60), rel=.001)
    assert r['torqueNmm'] == pytest.approx((250 * PI * radius**2 - expected)*feed / (2*PI*rpm/60), rel=.03)
    work = .25 * sum(w.cutting.ledger()['removedByLabel'].values()) * (.5/4)**3
    delivered = sum(row['handJ'] + row['spindleJ'] for row in rows)
    integral = sum(row['thrustN']*row['feedMmPerSecond'] + row['torqueNmm']*2*PI*rpm/60
                   for row in rows) / (1000 * w.rate_hz)
    print('J', delivered, integral, work)
    assert delivered == pytest.approx(work, rel=.03)
    assert integral == pytest.approx(work, rel=.03)


def test_stall_cap_and_deactivation():
    for options in (dict(motorPowerW=0.), dict(stallTorqueNmm=0.), dict(on=False)):
        w, rows = plunge(**options)
        assert not w.cutting.ledger()['removedByLabel'] and rows[-1]['z'] > 1.
    w, rows = plunge(couplingForceCapN=.25, couplingStiffnessNPerMm=2.)
    assert max(r['thrustN'] for r in rows) <= .25 + 1e-8
    assert rows[-1]['z'] > -1.


def test_soft_laceration_and_restore():
    w = start(specimen(tool(), [(6., cut.params('scalp'))]), [0., 0., 1.25])
    advance(w, (0., 0., -3.), 20)
    snapshot = w.snapshot()
    advance(w, (0., 0., -3.), 20)
    digest = w.digest()
    assert 16 in w.cutting.ledger()['lacerated'].values()
    w.restore(snapshot)
    advance(w, (0., 0., -3.), 20)
    assert w.digest() == digest


def test_breakthrough_unloads_at_the_declared_speed_and_a_plunge_still_cuts():
    # Let the spring load against a plate and keep steering into free space.
    peaks = []
    for revision in (2, 3):
        bit = tool(2., rotaryRevision=revision, couplingStiffnessNPerMm=2., couplingForceCapN=10.)
        w = start(specimen(bit, [(4., SYNTH)]), [0., 0., 2.])
        rows = advance(w, (0., 0., -5.), 90)
        assert rows[-1]['z'] < -5.
        peaks.append(max(-40*np.diff([r['z'] for r in rows])))
    print('breakthrough mm/s', peaks)
    assert peaks[0] > 7. and 5. < peaks[1] <= 7. + 1.e-7
    # No material exemption. Driving a little further can still injure the second layer.
    w = start(specimen(tool(rotaryRevision=3), [(2., SYNTH), (2., cut.params('scalp'))]), [0., 0., 1.25])
    advance(w, (0., 0., -3.), 22)
    assert set(w.cutting.ledger()['removedByLabel']) == {1}
    advance(w, (0., 0., -3.), 16)
    assert w.cutting.ledger()['removedByLabel'][2] > 0


@pytest.mark.parametrize('revision', [1, 2])
def test_power_off_after_breakthrough_in_air(revision):
    bit = tool(2., rotaryRevision=3, rotaryUnloadRevision=revision,
               couplingStiffnessNPerMm=2., couplingForceCapN=10.)
    w = start(specimen(bit, [(4., SYNTH)]), [0., 0., 2.])
    advance(w, (0., 0., -5.), 60)
    before = w.contact.hand('right')
    lag = np.linalg.norm(before['offsetMm'])
    assert lag > 1. and not before['contact']
    snap = w.snapshot()
    for _ in range(2):
        w.set_goal(dict(kind='deactivate', slot='right'))
        w.tick()
        assert w.cutting.hand('right')['removedSubSamples'] == 0
        release = w.contact.hand('right')
        recovery = w.contact.parameters()['recoveryMmPerS'] / w.rate_hz
        assert release['movedMm'] == pytest.approx(lag if revision == 1 else recovery)
        assert np.linalg.norm(release['offsetMm']) < 1.e-8
        w.tick()
        assert w.contact.hand('right')['movedMm'] < 1.e-8
        w.restore(snap)


@pytest.mark.parametrize('revision', [2, 3])
def test_side_edge_ends_at_the_flank(revision):
    # Meet the edge of two stacked coupons from air. Both have the very same cutting energy.
    bit = tool(.75, side=True, rotaryRevision=revision)
    w = start(specimen(bit, [(2., SYNTH), (2., SYNTH)]), [-5.8, 0., -2.])
    advance(w, (5., 0., 0.), 4)
    removed = w.cutting.ledger()['removedByLabel']
    assert removed[1] and (2 in removed) == (revision == 2)


def test_source_and_native_tick():
    root = cut.ROOT / 'src/resectionlab/physics'
    source = '\n'.join((root / f).read_text() for f in ['rotary.cpp', 'bridge.cpp', 'thermal.cpp'])
    assert not re.findall(r'"(?:bone|dura|scalp|skull|brain|drill|craniotome|cranial_drill)"', source)
    calls = []
    def trace(frame, event, arg):
        if event == 'call':
            calls.append(threading.get_native_id())
    scene = specimen(tool(), [(6., SYNTH)])
    hands = cut.hands(right=('cutter', (0., 0., 1.25)))
    hands['right']['active'] = True
    threading.setprofile_all_threads(trace)
    try:
        with native.Runner(scene, hands, 40., True) as runner:
            runner.post(dict(command='setGoal', goal=dict(kind='steer', slot='right', velocityMmPerSecond=[0., 0., -3.])))
            removed = rev = 0
            deadline = time.monotonic() + 3.
            while time.monotonic() < deadline and not removed:
                frame = runner.wait_frame(rev, .2)
                rev = frame['revision']
                removed += frame['hands'][1]['removedSubSamples']
            tid = runner.tick_thread_id
            assert runner.stats()['pythonEntries'] == 0
    finally:
        threading.setprofile_all_threads(None)
        sys.setprofile(None)
    assert removed > 0 and tid not in calls


@pytest.mark.parametrize('angle,tilt', [(0., 0.), (31., 0.), (52., 25.), (125., 20.)])
def test_side_kerf_width_and_cost(angle, tilt):
    bit = tool(radius=.75, side=True)
    scene = specimen(bit, [(3., SYNTH)], spacing=.5, extent=(12, 12))
    rot = Rotation.from_euler('ZY', [angle, tilt], degrees=True)
    direction = Rotation.from_euler('Z', angle, degrees=True).apply([1., 0., 0.])
    axis = rot.apply([0., 0., -1.])
    q = (rot * Rotation.from_quat(cut.DOWN)).as_quat()
    w = start(scene, np.array([0., 0., -1.5]) - 11*direction + axis*4, q)
    rows = advance(w, 5*direction, 112)
    # Cross-section swept during a 6 mm translation in the interior of the block.
    a, b = rows[63], rows[-1]
    volume = sum(r['removedSubSamples'] for r in rows[64:]) * (.5/4)**3
    width = volume / (3*6)
    print(angle, tilt, 'width', width, 'work density', (b['rotaryWorkJ']-a['rotaryWorkJ']) / volume)
    assert width == pytest.approx(1.5, rel=.05)
    assert b['rotaryWorkJ'] - a['rotaryWorkJ'] == pytest.approx(.25*volume, rel=.05)


# D2, Ein-Afshar 2020 (manifest amendment of P4a): approximate centres read from Fig. 3, nearest 5 N except 138; 900 rpm,
# two-flute bits. Methods: "The point and helix angles were 80 and 35 degrees as well as 70 and 25 degrees,
# respectively" for the 3.2 and 2.5 mm bits (point 80 deg for 3.2 mm, 70 deg for 2.5 mm).
D2_FEEDS = np.arange(.5, 3.1, .5)
D2_READINGS = {2.5: np.array([190, 200, 230, 265, 275, 320.]), 3.2: np.array([55, 75, 138, 210, 215, 245.])}
D2_POINT_DEG = {2.5: 70., 3.2: 80.}
# The one reading the frozen law cannot meet within 20 %: the 3.2 mm bit at 1 mm/s (75 N, +20.7 %).
D2_MISSES = {(3.2, 1.)}


def d2_fit():
    """Revision 2 on D2 only: F = A_bit + Kf f_rev R sin(kappa), p = 1, least squares of the relative errors."""
    from scipy.optimize import least_squares
    frev = np.tile(D2_FEEDS, 2) / 15.
    radius = np.repeat([1.25, 1.6], 6)
    sk = np.repeat([math.sin(math.radians(D2_POINT_DEG[d] / 2)) for d in (2.5, 3.2)], 6)
    bit = np.repeat([0, 1], 6)
    measured = np.concatenate([D2_READINGS[2.5], D2_READINGS[3.2]])
    law = lambda x: np.where(bit == 0, x[0], x[1]) + x[2] * frev * radius * sk
    fit = least_squares(lambda x: law(x) / measured - 1, [150., 20., 1000.], xtol=1e-14, ftol=1e-14, gtol=1e-14)
    return fit.x, (law(fit.x) / measured - 1) * 100


def d2_bit(diameter):
    """The D2 bit as a rotary instrument of revision 2: conical point, chisel area A_bit / H, two flutes, 900 rpm. The
    machine imposed the feed, so the drive limits are lifted (power and stall torque are not in the source)."""
    x, _ = d2_fit()
    # a plain float: the scene binding takes only Python numbers in an instrument entry (numpy scalars are dropped)
    area = float(x[0 if diameter == 2.5 else 1] / cut.params("bone")["indentationHardnessMPa"])
    return tool(diameter / 2, spindleRpm=900., pointAngleDeg=D2_POINT_DEG[diameter], pointAreaMm2=area,
                motorPowerW=1e4, stallTorqueNmm=1e6)


def d2_world(diameter, feed, rate=40, spacing=.5):
    """Maximum thrust of the D2 bit plunged at ``feed`` into a cortical block with the bone class's numbers."""
    w = start(specimen(d2_bit(diameter), [(8., cut.params('bone'))], spacing=spacing), [0., 0., diameter / 2], hz=rate)
    rows = advance(w, (0., 0., -feed), int((diameter / 2 + 1.5) / feed * rate))
    return max(r['thrustN'] for r in rows)


def test_calibration_reproduction():
    x, errors = d2_fit()
    coeff = cut.params('bone')
    assert coeff['chipExponent'] == 1.
    assert x[2] == pytest.approx(coeff['feedCoefficientMPa'], rel=5e-6)
    print('D2 fit: point thrust 2.5 / 3.2 mm', x[:2], 'N, Kf', x[2], 'MPa; errors by reading %', np.round(errors, 1))
    readings = [(d, f) for d in (2.5, 3.2) for f in D2_FEEDS]
    assert {r for r, e in zip(readings, errors) if abs(e) > 20.} == D2_MISSES
    energy = (2*PI*np.array([41.2, 24.2])/(110./np.array([1000, 1500])) + [20.07, 12.34])/(PI*1.25**2)
    assert energy.mean()/1000 == pytest.approx(coeff['specificCuttingEnergyJPerMm3'], rel=1e-5)


@pytest.mark.parametrize('diameter', [2.5, 3.2])
def test_d2_through_the_world(diameter):
    """The world's law, with the bit's geometry numbers only, gives the closed form at each D2 feed."""
    x, _ = d2_fit()
    a = x[0 if diameter == 2.5 else 1]
    for feed, measured in zip(D2_FEEDS, D2_READINGS[diameter]):
        closed = a + x[2] * feed / 15. * diameter / 2 * math.sin(math.radians(D2_POINT_DEG[diameter] / 2))
        sim = d2_world(diameter, feed)
        print(f'[D2 world] {diameter} mm at {feed} mm/s: {sim:.2f} N (closed form {closed:.2f}, reading {measured:.0f}, '
              f'error {(sim / measured - 1) * 100:+.1f} %)')
        assert sim == pytest.approx(closed, rel=.02)


def test_point_term_holds_a_weak_push_and_is_absent_on_a_burr():
    material = cut.params('bone')
    drill = tool(1., spindleRpm=900., pointAngleDeg=90., pointAreaMm2=.05, motorPowerW=1e4, stallTorqueNmm=1e6,
                 couplingForceCapN=.8 * .05 * material['indentationHardnessMPa'])
    w = start(specimen(drill, [(4., material)]), [0., 0., 1.])
    rows = advance(w, (0., 0., -1.), 40)
    # The tip rests on the surface: the hand's cap is below the chisel's indentation force, so nothing is removed.
    assert not w.cutting.ledger()['removedByLabel'] and rows[-1]['z'] > .95   # contact tolerance only
    burr = tool(1., spindleRpm=900., motorPowerW=1e4, stallTorqueNmm=1e6, couplingForceCapN=.8 * .05 * 413.3)
    w = start(specimen(burr, [(4., material)]), [0., 0., 1.])
    advance(w, (0., 0., -1.), 40)
    assert w.cutting.ledger()['removedByLabel']


# D3 (fresh, frozen 2026-12-20 before the law was run on it; B1). Tsiagadigui et al. 2022, Heliyon 8:e08927
# (doi:10.1016/j.heliyon.2022.e08927, PMC8861400, open access; Table 1, Table 2 and section 2.3 read in the full text):
# one-year bovine tibial cortex 5-9 mm thick, de-periosted, saline; a new 3.2 mm 316L stainless steel twist drill
# ("cutting angle 118 deg, helix angle 30 deg, 2 flutes") on a CNC machine at an imposed feed, no irrigation; thrust on a
# six-axis sensor. The readings are the first drilling with each new bit (trial E1, "Mean Forces" of Table 2, N), mean of 3
# bits. The law sees the bit's geometry only: radius 1.6 mm, point angle 118 deg, two flutes, the rpm, and a chisel
# (web) area that the source does not give: ASSUMED 0.025 mm^2, the value identified for D2's 3.2 mm bit, a small term
# (10.3 N at the indentation hardness). Bone numbers are the bone class's (no fit to D3). Tolerance: every reading within
# 20 %, and the peak thrust changes at most 5 % under dt/2 and under h/2 (0.25 mm lattice).
D3_READINGS = {(100, 30): 262.48, (100, 60): 547.34, (200, 30): 154.64, (200, 60): 226.25,
               (300, 30): 94.66, (300, 60): 170.73, (500, 30): 60.57, (500, 60): 81.53}
D3_CHISEL_MM2 = .025


def d3_world(rpm, feed_mm_min, rate=40, spacing=.5):
    """Peak thrust of the D3 bit plunged at the imposed feed into an 8 mm cortical block with the bone class's numbers."""
    bit = tool(1.6, spindleRpm=float(rpm), pointAngleDeg=118., pointAreaMm2=D3_CHISEL_MM2, motorPowerW=1e4, stallTorqueNmm=1e6)
    feed = feed_mm_min / 60.
    w = start(specimen(bit, [(8., cut.params('bone'))], spacing=spacing), [0., 0., 1.6], hz=rate)
    rows = advance(w, (0., 0., -feed), int((1.6 + 1.5) / feed * rate))
    return max(r['thrustN'] for r in rows)


@pytest.mark.skipif(os.getenv('RESECTIONLAB_B1_D3') != '1', reason='fresh reference D3: evaluated once on 2026-12-20 (rotary revision 2); run only on purpose')
def test_d3_frozen_reference():
    rows = []
    for (rpm, feed), measured in D3_READINGS.items():
        sim = d3_world(rpm, feed)
        rows.append((rpm, feed, measured, sim, (sim / measured - 1) * 100))
        print(f'[D3] {rpm} rpm, {feed} mm/min: {sim:.1f} N against {measured:.1f} N ({rows[-1][-1]:+.1f} %)', flush=True)
    base = d3_world(200, 30)
    half_dt, half_h = d3_world(200, 30, rate=80), d3_world(200, 30, spacing=.25)
    resolution = [abs(half_dt / base - 1) * 100, abs(half_h / base - 1) * 100]
    within = sum(abs(r[-1]) <= 20. for r in rows)
    print('[D3]', within, 'of', len(rows), 'within 20 %; dt/2, h/2 change %', np.round(resolution, 2),
          'PASS' if within == len(rows) and max(resolution) <= 5. else 'FAIL', flush=True)
    assert within == len(rows) and max(resolution) <= 5.


# D3T (fresh, frozen 2026-12-20 before its run; B1): the same source's temperature (Tsiagadigui 2022, Table 2, first use
# E1): maximum temperature rise "TMM - TMI" of a T thermocouple in a 0.5 mm hole 2 mm deep, 0.5 mm from the 3.2 mm hole's
# wall, no irrigation. The model: the D3 bit and block, the bone class's numbers, the rotary law's heat (heatFraction of
# the cutting work into the wall cells) and the assumed thermal medium; the probe is the cell whose centre is nearest
# (2.1, 0, -2) mm, its published temperature's maximum over the plunge (to 6 mm). Tolerance: each of 8 readings within
# 20 %; maximum change 5 % under dt/2 and h/2.
D3T_READINGS = {(100, 30): 18.82, (100, 60): 17.28, (200, 30): 20.89, (200, 60): 22.27,
                (300, 30): 35.24, (300, 60): 31.28, (500, 30): 49.08, (500, 60): 47.71}


def d3t_world(rpm, feed_mm_min, rate=40, spacing=.5):
    bit = tool(1.6, spindleRpm=float(rpm), pointAngleDeg=118., pointAreaMm2=D3_CHISEL_MM2, motorPowerW=1e4, stallTorqueNmm=1e6)
    feed = feed_mm_min / 60.
    scene = specimen(bit, [(8., cut.params('bone'))], spacing=spacing)
    w = start(scene, [0., 0., 1.6], hz=rate)
    n = [round(10. / spacing), round(10. / spacing), round(8. / spacing)]
    ijk = [round((2.1 - (.5 * spacing - 5.)) / spacing), round((0. - (.5 * spacing - 5.)) / spacing), round((2. - .5 * spacing) / spacing)]
    probe = (ijk[0] * n[1] + ijk[1]) * n[2] + ijk[2]
    pub, peak = native.Publication(), 37.
    cut.steer(w, 'right', (0., 0., -feed))
    for revision in range(1, int((6. + 1.6) / feed * rate) + 1):
        w.tick()
        w.publish(pub, revision, False)
        field = next((f for f in pub.take() if f['name'] == 'temperatureV1'), None)
        if field is not None and len(field['keys']):
            hit = np.nonzero(np.asarray(field['keys']) == probe)[0]
            if len(hit): peak = max(peak, float(field['rows'][hit[0], 0]))
    return peak - 37.


@pytest.mark.skipif(os.getenv('RESECTIONLAB_B1_D3T') != '1', reason='fresh reference D3T: evaluated once on 2026-12-20; run only on purpose')
def test_d3t_frozen_reference():
    rows = []
    for (rpm, feed), measured in D3T_READINGS.items():
        sim = d3t_world(rpm, feed)
        rows.append((rpm, feed, measured, sim, (sim / measured - 1) * 100))
        print(f'[D3T] {rpm} rpm, {feed} mm/min: rise {sim:.2f} K against {measured:.2f} K ({rows[-1][-1]:+.1f} %)', flush=True)
    base = d3t_world(200, 30)
    half_dt, half_h = d3t_world(200, 30, rate=80), d3t_world(200, 30, spacing=.25)
    resolution = [abs(half_dt / base - 1) * 100, abs(half_h / base - 1) * 100]
    within = sum(abs(r[-1]) <= 20. for r in rows)
    print('[D3T]', within, 'of', len(rows), 'within 20 %; dt/2, h/2 change %', np.round(resolution, 2),
          'PASS' if within == len(rows) and max(resolution) <= 5. else 'FAIL', flush=True)
    assert within == len(rows) and max(resolution) <= 5.


def d1(spacing, rate, thickness):
    # Clamp represented by fixed labels. The layer means sum to 5.30, independently of the
    # reported 5.31 total. Preserve their ratios for the thickness sensitivity runs.
    case = cut.CASES['D1']
    assert case['split']['role'] == 'held-out'
    assert '2 mm drill head' in case['geometry']['tool'] and '40,000 rpm' in case['loading']['rate']
    assert '1 mm/s' in case['loading']['rate'] and '10 mm' in case['loading']['program']
    bit = tool(1., spindleRpm=40000.)
    layers = [(t*thickness/5.30, cut.params(cls))
              for t, cls in [(1.26, 'bone'), (3.28, 'diploe'), (.76, 'bone')]]
    scene = specimen(bit, layers, spacing=spacing, extent=(20, 80))
    w = start(scene, [0., 0., 1.], hz=rate)
    rows = advance(w, (0., 0., -1.), 10*rate)
    trace = np.array([[1.-r['z'], r['thrustN'], r['torqueNmm'], r['rotaryWorkJ'], r['fractured']] for r in rows])
    assert trace[-1, 0] == pytest.approx(10., abs=.001)
    return trace


@pytest.mark.skipif(os.getenv('RESECTIONLAB_P4A_D1') != '1', reason='held out: evaluated twice (P4a revision 1, Q3 revision 2); run only on purpose')
def test_d1_frozen_reference():
    OUT.mkdir(parents=True, exist_ok=True)
    metrics = []
    for mm, hz, t in [(.25, 40, 5.30), (.25, 80, 5.30), (.125, 40, 5.30), (.125, 80, 5.30),
                      (.25, 40, 4.07), (.25, 40, 6.55)]:
        trace = d1(mm, hz, t)
        np.savetxt(OUT / f'd1-{mm}-{hz}-{t}.csv', trace, delimiter=',',
                   header='depth_mm,thrust_N,torque_Nmm,work_J,fractured_samples')
        peaks = trace[:, 1:4].max(axis=0)
        print(mm, hz, t, peaks, 'breaks', trace[trace[:, 4]>0, 0], flush=True)
        metrics.append(peaks)
    lo, hi = cut.CASES['D1']['tolerance']['mean_peak_axial_force_N']
    print('D1', 'PASS' if lo <= metrics[0][0] <= hi else 'FAIL')
    delta = np.abs(np.array(metrics[1:4])/metrics[0]-1)
    gate = cut.CASES['D1']['tolerance']['resolution_change_percent_max']/100
    print('Resolution', delta, 'PASS' if delta.max() <= gate else 'FAIL')
    assert lo <= metrics[0][0] <= hi and delta.max() <= gate


def fields(w):
    pub = native.Publication()
    w.publish(pub, 1, True)
    return {d['name']: d for d in pub.take()}


def balance(w):
    ledger = w.cutting.heat()
    actual = sum(ledger[k] for k in ('chipsJ', 'storedJ', 'cooledJ', 'conductedOutJ'))
    assert ledger['workJ'] > 0. and actual == pytest.approx(ledger['workJ'], rel=.01)
    return ledger


def test_conducting_faces_follow_cut_ownership_journal_overflow_and_restore(monkeypatch):
    n = 13
    scene = specimen(tool(), [(n * .5, SYNTH)], spacing=.5, extent=(n * .5, n * .5))
    centre = n**3 // 2

    def run(paths):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w = native.World(scene, rate_hz=10.)
        w.heat_pulse(centre, .1)
        w.heat_pulse(0, .01)  # a boundary with three insulated faces
        history = []
        for i in range(16):
            if i == 5:
                w.grid.set_owner(centre + 1, 7)
            if i == 6:
                w.grid.set_owner(centre + 1, 0)
                w.grid.clear(centre - 1, 2**64 - 1)
            if i == 8:
                w.grid.set_journal_limit(1)
                for cell in (centre - n, centre + n, centre + n*n):
                    w.grid.clear(cell, 2**64 - 1)
            if i == 10:
                snap = w.snapshot()
                w.tick()
                w.restore(snap)
            w.tick()
            data = fields(w)
            history.append((w.digest(), {name: (data[name]['keys'].tobytes(), data[name]['rows'].tobytes())
                                         for name in ('temperatureV1', 'coagulationV1') if name in data}))
        return history

    cached = run('')
    assert cached == run('cutting-scan-heat,fluid-damage-lookup')
    assert cached == run('cutting-map-heat,fluid-damage-lookup')


def test_point_source_against_infinite_medium():
    # Place boundaries nearly four standard deviations away. Include the same exponential sink.
    n, h, t, joules = 25, .5, 5., .1
    scene = specimen(tool(), [(n*h, SYNTH)], spacing=h, extent=(n*h, n*h))
    w = native.World(scene, rate_hz=10.)
    w.heat_pulse(n**3//2, joules)
    for _ in range(round(t*w.rate_hz)):
        w.tick()
    field = fields(w)['temperatureV1']
    centres = np.array(np.unravel_index(field['keys'], (n,)*3)).T
    r2 = np.sum(((centres - n//2) * h)**2, axis=1)
    ref = joules * np.exp(-r2/(4*.238*t) - .02*t) / (.002268 * (4*PI*.238*t)**1.5)
    error = np.max(np.abs(field['rows'][:, 0] - 37. - ref))/ref.max()
    print('point source max error/peak', error, balance(w))
    assert error < .05


def test_temperature_dose_irrigation_and_checkpoint():
    metrics = []
    scene = specimen(tool(), [(6., SYNTH)], spacing=1.)
    for wet in (0., 1.):
        w = start(scene, [0., 0., 1.25], wet=wet)
        advance(w, (0., 0., -2.), 40)
        snap = w.snapshot()
        advance(w, (0., 0., -2.), 40)
        metrics.append(balance(w))
        assert metrics[-1]['workJ'] == pytest.approx(w.cutting.hand('right')['rotaryWorkJ'])
        temp = fields(w)['temperatureV1']['rows']
        assert np.all(temp[:, 0] > 37.) and temp[:, 1].max() > 0.
        digest = w.digest()
        w.restore(snap)
        advance(w, (0., 0., -2.), 40)
        assert w.digest() == digest
    print('dry and irrigated', metrics)
    dry, wet = metrics
    assert dry['peakC'] > wet['peakC'] > 37.
    assert dry['peakDegreeSeconds'] > wet['peakDegreeSeconds'] > 0.
    assert dry['peakSeconds47'] > 0.


def test_bridge_search_matches_full_flood_with_and_without_a_second_path(monkeypatch):
    import test_physics_gravity as tg

    labels = np.zeros((32, 32, 24), np.uint16)
    labels[:, :, 11:14] = 2
    material = dict(id=2, material='bone', densityKgPerM3=1920., **cut.params('bone'))
    scene = native.Scene(labels, np.eye(4), [material], [], tg.MATERIAL, None, [0., 0., -9.80665])

    def run(paths):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w = native.World(scene)
        # The two slots leave a narrow neck, yet there are paths round either end.
        for y in (11., 13.):
            w.grid.clear_solid(dict(kind='box', centre=[16., y, 12.], axes=tg.AXES, half=[.5, .5, 2.]), ['bone'])
            w.tick()
            assert not w.attach.detachments()
            yield w.snapshot()
        for bridge in (True, False):
            tg.ring(w, bridge=bridge)
            w.tick()
            assert len(w.attach.detachments()) == int(not bridge)
            yield w.snapshot()

    assert list(run('bridge-full-flood')) == list(run(''))


@pytest.mark.parametrize('ratio', [.95, 1.05])
def test_weight_breaks_a_retained_section(ratio):
    import test_physics_gravity as tg
    labels = np.zeros((24, 24, 24), np.uint16)
    labels[:, :, 11:14] = 2
    density = 1920.
    material = dict(id=2, material='bone', densityKgPerM3=density, **cut.params('bone'))
    # The box cuts in ring leave j=12 only, a 1 x 3 mm ligament. Force arm from island centroid to the outermost section plane.
    critical = 98.*(1*3**2/6)/(4.+.375)
    g = critical*ratio/tg.ISLAND_KG
    scene = native.Scene(labels, np.eye(4), [material], [], tg.MATERIAL, None, [0., 0., -g])
    w = native.World(scene)
    tg.ring(w, bridge=True)
    masks = w.grid.mask([(16*24+j)*24+12 for j in range(8, 17)])
    assert np.count_nonzero(masks) == 1 and int(masks[4]) == 2**64-1
    w.tick()
    print('section load N', critical*ratio, w.attach.detachments())
    assert bool(w.attach.detachments()) == (ratio > 1.)
    assert bool(w.cutting.ledger()['lacerated']) == (ratio > 1.)


@pytest.mark.parametrize('ratio', [.95, 1.05])
def test_last_lamina_failure(ratio):
    # Full engagement at a single 0.125 mm layer. Compare the 2/3 sigma t^2 threshold
    # to thrust on the next step. A pre-cut spherical pocket leaves the apex on that layer.
    thickness = .125
    # The axis is between four samples. The first represented ligament includes the spherical sag
    # at the closest sample, radius h/sqrt(2), in addition to the thickness at the axis.
    sag = 1.25 - math.sqrt(1.25**2 - thickness**2/2)
    critical = 2./3.*98.*(thickness+sag)**2
    v = critical*ratio*1000/(500*1.25*PI/4)   # revision 2: full ball engagement carries pi/4 of K f R
    scene = specimen(tool(), [(3., {**SYNTH, 'bendingStrengthMPa': 98.})])
    w = start(scene, [0, 0, -3.+thickness+1.25], hz=400)
    p = [0, 0, -3.+thickness+1.25]
    w.grid.clear_solid(dict(kind='capsule', a=p, b=[0., 0., 2.], radius=1.25))
    w.tick()
    row, = advance(w, [0, 0, -v], 1)
    print('lamina', critical, row['thrustN'], row['fractured'])
    assert row['thrustN'] == pytest.approx(critical*ratio, rel=.03)
    assert bool(row['fractured']) == (ratio > 1.)


@pytest.mark.parametrize('wet,closed', [(False, True), (True, True), (False, False)])
def test_intact_head_off_plan_opening(wet, closed):
    """Off-plan circle on the intact source grid. Contact, motion and removal stay in RAS mm.
    Use the grid for exposure only. None of the three tools edits the grid from Python."""
    import test_physics_contact as tc
    engine, scene = tc._start('intact')
    world = tc._world(engine, scene)
    frame = np.asarray(engine.scene.affine)[:3, :3]
    origin = np.asarray(engine.scene.affine)[:3, 3] + frame @ [68., 100., 99.8]
    bone_labels = [int(r['id']) for r in engine.scene.regions if r['material'] == 'bone']
    labels = engine.scene.labels.ravel()
    bone_peaks = np.zeros(3)
    pub = native.Publication()
    revision = 0

    def pos(x, y, z):
        return origin + frame @ [x, y, z]

    def here():
        return frame.T @ (world.contact.hand('right')['position'] - origin)

    def orient(angle):
        x = frame @ [math.cos(angle), math.sin(angle), 0.]
        z = -frame[:, 2]
        return Rotation.from_matrix(np.column_stack((x, np.cross(z, x), z))).as_quat()

    def goal(kind, **kw):
        world.set_goal(dict(kind=kind, slot='right', **kw))
        return world.tick()

    def select(name, p, q):
        goal('exchange', instrument=name)
        goal('place', pose=cut.pose(p, q))
        goal('activate', parameters={'irrigation': float(wet)})

    def record(rows):
        nonlocal revision
        t0 = time.perf_counter()
        world.tick()
        dt = (time.perf_counter()-t0)*1e3
        r = world.cutting.hand('right')
        rows.append((dt, r['thrustN'], r['torqueNmm'], r['removedSubSamples']))
        # Publish outside the tick timer. Conduction also warms other labels.
        revision += 1
        world.publish(pub, revision, False)
        temperature = next((f for f in pub.take() if f['name'] == 'temperatureV1'), None)
        if temperature is None or not len(temperature['keys']):
            return
        hot = temperature['rows'][np.isin(labels[temperature['keys']], bone_labels)]
        if len(hot):
            np.maximum(bone_peaks, hot.max(axis=0), out=bone_peaks)

    def summary(rows):
        data = np.array(rows)
        return dict(seconds=len(rows)/40, p50p95=np.percentile(data[:, 0], [50, 95]).tolist(),
                    peakN=data[:, 1].max().item(), peakNmm=data[:, 2].max().item(),
                    removed=int(data[:, 3].sum()), load=os.getloadavg()[0],
                    bonePeaks=bone_peaks.tolist(), heat=balance(world))

    R = 3.5
    world.grid.clear_solid(dict(kind='box', centre=pos(0, 0, 11).tolist(), axes=frame.T.tolist(),
                                half=[9., 9., 12.]), ['soft_tissue'])
    # A stationary local active region beneath the opening keeps the 40 Hz probe bounded.
    world.contact.set_parameters({'autoRegion': False})
    world.soft.declare('dura', pos(0, 0, -2.), (7., 7., 5.))
    select('cranial_drill', pos(R, 0, 10.), orient(0.))
    drill = []
    cut.steer(world, 'right', -5.*frame[:, 2])
    for _ in range(3600):
        record(drill)
        if here()[2] <= -.15:
            break
    print('drill', here(), summary(drill), flush=True)
    assert here()[2] < .1
    goal('deactivate')
    cut.move(world, 'right', pos(R, 0, 12.), q=orient(0.))
    for _ in range(55):
        world.tick()
    # The guard post trails the tip along the chord back to the already open track.
    trail = PI/2 + math.asin(1.55/(2*R))
    select('craniotome', pos(R, 0, 0), orient(-trail))
    kerf = []
    angle = 0.
    for _ in range(4800):
        x, y, z = here()
        current = math.atan2(y, x)
        angle += (current-angle+PI) % (2*PI) - PI
        if angle >= (2*PI-.15 if closed else 1.5*PI):
            break
        # Lead the hand along the circle itself, 0.06 rad ahead. Revision 1's thrust held the tool back against a goal
        # 4.8 mm out along the tangent; revision 2's small chip-load thrust at 60,000 rpm does not, and that goal
        # carried the guard off the circle (Q3), so the goal now stays on the planned circle.
        a = angle + .06
        target = pos(R*math.cos(a), R*math.sin(a), 0.)
        cut.move(world, 'right', target, speed=10., q=orient(angle-trail))
        record(kerf)
        if any(not d['soft'] and d['samples'] > 512 for d in world.attach.detachments()):
            break
    print('kerf', here(), angle, summary(kerf), flush=True)
    bodies = [d for d in world.attach.detachments() if not d['soft']]
    counts = {name: len(d['keys']) for name, d in fields(world).items()}
    print('bodies', bodies, 'rows', counts, 'removed', world.cutting.ledger()['removedByLabel'], flush=True)
    assert counts['temperatureV1'] and counts['materialBoundaryV1'] and counts['injuryV1']
    assert bone_peaks[0] > 37. and bone_peaks[1] > 0.
    assert max(row[1] for row in drill + kerf) <= 10. + 1e-6
    assert sum(row[3] for row in drill) and sum(row[3] for row in kerf)
    if not closed:
        assert not bodies and angle >= 1.5*PI
        return
    assert bodies and angle >= 1.5*PI and counts['detachedCells'] and counts['rigidBodies']
    body = max(bodies, key=lambda d: d['massKg'])['body']
    t0 = time.perf_counter()
    goal('exchange', instrument='bone_flap_holder')
    print('exchange seconds', time.perf_counter()-t0, flush=True)
    for step in range(5):
        t0 = time.perf_counter()
        world.tick()
        print('settling', step, time.perf_counter()-t0, world.rigid.state(body)['position'], flush=True)
    rest = np.array(world.rigid.state(body)['position'])
    print('rest', frame.T @ (rest-origin), world.rigid.contacts(), flush=True)
    assert abs((frame.T @ (rest-origin))[2]) < 4.
    assert world.rigid.contacts()['deepestMm'] <= .1
    q = orient(0.)
    goal('place', pose=cut.pose(rest, q), parameters={'jawOpeningMm': 6.})
    goal('grasp', parameters={'jawOpeningMm': 0.})
    print('grip', world.grasp.hand('right'), flush=True)
    assert world.grasp.hand('right')['body'] == body
    cut.move(world, 'right', rest + 12.*frame[:, 2], speed=10., q=q)
    for _ in range(52):
        world.tick()
    lift = np.dot(world.rigid.state(body)['position']-rest, frame[:, 2])
    print('lift', lift, flush=True)
    assert lift > 10.


# --- B1 fracture checks (December 20). Bone class bending strength (physics_world: 98 MPa, the model's value; the
# quasi-static human calvarial tables are 92 MPa outer and 90 MPa inner, composite 67 MPa, Zwirner 2021 PMC7881109). The
# model's bone label is one homogeneous cortical layer (an explicit diploe label is one fifth as strong): the three-layer
# calvarium enters only where the source labels diploe. A bridge is a cantilever root: a 7 x 7 x 3 mm island held by a
# 2 mm wide, 3 mm thick bridge across a 1 mm kerf, pressed by a blunt unpowered tool at lever arm L from the section.
# Beam theory: F = sigma b t^2 / (6 L). Frozen tolerance: within 20 %; change under h/2 at most 5 % (FAIL above).
def _lever_world(h):
    n = round(24 / h)
    labels = np.zeros((n, n, n), np.uint16)
    labels[:, :, round(11 / h):round(14 / h)] = 2
    affine = np.diag([h, h, h, 1.])
    affine[:3, 3] = .5 * h
    bit = tool(1., motorPowerW=0., couplingForceCapN=1000., couplingStiffnessNPerMm=20.)
    regions = [{'id': 2, 'material': 'bone', 'densityKgPerM3': 1920., **cut.params('bone')}]
    import test_physics_gravity as tg
    scene = native.Scene(labels, affine, regions, [bit], tg.MATERIAL, None, [0., 0., -9.80665])
    hands = cut.hands(right=('cutter', [10.5, 12., 14. + 1. + .05]))
    hands['right']['active'] = False
    w = native.World(scene, hands)
    for centre, half in [((8.5, 12.5, 12.5), (.5, 4.5, 2.)), ((12.5, 8.5, 12.5), (4.5, .5, 2.)), ((12.5, 16.5, 12.5), (4.5, .5, 2.)),
                         ((16.5, 9.5, 12.5), (.5, 1.5, 2.)), ((16.5, 15., 12.5), (.5, 2., 2.))]:
        w.grid.clear_solid({'kind': 'box', 'centre': list(centre), 'axes': AXES3, 'half': list(half)}, ['bone'])
    return w


AXES3 = [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]


def _lever_break(h):
    w = _lever_world(h)
    w.tick()
    assert not w.attach.detachments()
    cut.steer(w, 'right', (0., 0., -.25))
    for _ in range(4000):
        w.tick()
        force = -w.contact.hand('right')['forceN'][2]
        if w.attach.detachments():
            return force, w.contact.hand('right')['position']
        last = force
    return None, last


def test_lever_breaks_a_bridge_at_the_beam_load():
    sigma, b, t = cut.params('bone')['bendingStrengthMPa'], 2., 3.
    out = {}
    for h in (1., .5):
        force, tip = _lever_break(h)
        assert force is not None, f'no break up to {tip} N at h = {h}'
        arm = 16.5 - tip[0]          # the section plane through the middle of the 1 mm long bridge (x 16..17 mm)
        beam = sigma * b * t * t / (6. * arm)
        out[h] = force
        print(f'[B1 lever] h {h} mm: break at {force:.2f} N, arm {arm:.2f} mm, beam theory {beam:.2f} N ({(force / beam - 1) * 100:+.1f} %)')
        assert force == pytest.approx(beam, rel=.2)
    change = abs(out[.5] / out[1.] - 1) * 100
    print(f'[B1 lever] change under h/2 {change:.2f} %', 'PASS' if change <= 5. else 'FAIL')
    assert change <= 5.


def test_a_dropped_instrument_at_one_metre_per_second_does_not_fracture_intact_bone():
    """A 30 g blunt body (a released instrument's order of mass) striking an intact 3 mm plate at 1 m/s carries 15 mJ;
    no bone is edited and nothing detaches (the bridge law acts only on a section whose loss isolates an island). The hands
    cannot throw at 1 m/s (steering is capped at 15 mm/s), so the body is set moving directly."""
    n = 24
    labels = np.zeros((n, n, n), np.uint16)
    labels[:, :, 11:14] = 2
    import test_physics_gravity as tg
    scene = native.Scene(labels, np.diag([1., 1., 1., 1.]), [{'id': 2, 'material': 'bone', 'densityKgPerM3': 1920., **cut.params('bone')}],
                         [], tg.MATERIAL, None, [0., 0., -9.80665])
    w = native.World(scene)
    mass, r = .03, 3.
    inertia = [[.4 * mass * r * r, 0, 0], [0, .4 * mass * r * r, 0], [0, 0, .4 * mass * r * r]]
    w.rigid.add(7, mass, inertia, [{'kind': 'sphere', 'centre': [0., 0., 0.], 'radius': r}], position=[12., 12., 14. + r + 2.],
                velocity=[0., 0., -1000.], omega=[0., 0., 0.], restitution=0., friction=.4, motion='dynamic')
    for _ in range(40):
        w.tick()
    energy_j = .5 * mass * 1.0 ** 2
    print(f'[B1 impact] {energy_j * 1e3:.1f} mJ at 1 m/s; edits {w.cutting.ledger()["removedByLabel"]}, detachments {len(w.attach.detachments())}, '
          f'body at {np.round(w.rigid.state(7)["position"], 3)}')
    assert not w.cutting.ledger()['removedByLabel'] and not w.cutting.ledger().get('lacerated') and not w.attach.detachments()
    assert w.rigid.state(7)['position'][2] > 13.5 + r - .2    # resting on the plate's top face (z 13.5)


def test_liquid_in_contact_cools_a_declared_label_only():
    """LIQUID COOLING (thermal.hpp, B1): a heated cortical cell beside a pocket of irrigant loses heat faster when its label
    declares ``liquidCoolingPerS``; the same pocket dry, or an undeclared label, keeps the earlier law exactly."""
    out = {}
    for declared in (False, True):
        for liquid in (False, True):
            material = {**SYNTH, **({'liquidCoolingPerS': 2.} if declared else {})}
            scene = specimen(tool(), [(6., material)], spacing=1.)
            w = start(scene, [0., 0., 30.], on=False)
            w.grid.clear_solid(dict(kind='capsule', a=[0., 0., -1.], b=[0., 0., 1.], radius=1.6))
            shape = (10, 10, 6)
            # z = -0.5 - k: the capsule opens cells k = 0, 1 under x, y = 0 (i, j = 4, 5); the wall cell below is k = 2.
            pocket = [(i * shape[1] + j) * shape[2] + k for i in (4, 5) for j in (4, 5) for k in (0, 1)]
            wall = (5 * shape[1] + 5) * shape[2] + 2
            w.fluid.declare([0, shape[0] - 1, 0, shape[1] - 1, 0, shape[2] - 1])
            w.heat_pulse(wall, .02)
            if liquid:
                w.fluid.add(w, pocket, [.5] * len(pocket), 'irrigant')
            for _ in range(40):
                w.tick()
            out[declared, liquid] = w.cutting.heat()
    for key, h in out.items():
        print('[B1 liquid cooling] declared, liquid', key, {k: round(h[k], 6) for k in ('storedJ', 'cooledJ', 'peakC')})
    assert out[False, True]['storedJ'] == out[False, False]['storedJ'] == out[True, False]['storedJ']
    assert out[True, True]['storedJ'] < .9 * out[True, False]['storedJ']


def test_a_stopped_flood_cannot_sever_a_second_path(monkeypatch):
    """An interior plate with two lobes joined by two bridges. A flood reaches half the source volume
    before it reaches the smaller lobe. Neither side can detach until both bridges are gone."""
    import test_physics_gravity as tg

    labels = np.zeros((26, 26, 10), np.uint16)
    labels[1:14, 1:24, 4:7] = 2
    labels[15:23, 4:16, 4:7] = 2
    labels[14, [4, 12], 4:7] = 2
    regions = [dict(id=2, material='bone', densityKgPerM3=1920., **cut.params('bone'))]
    scene = native.Scene(labels, np.eye(4), regions, [], tg.MATERIAL, None, [0., 0., 0.])
    from resectionlab.physics_episode import _edited_start
    monkeypatch.delenv('RESECTIONLAB_NATIVE_START_EDITS', raising=False)
    for revision in (2, 3):
        w = native.World(scene)
        monkeypatch.setenv('RESECTIONLAB_NATIVE_SUPPORT', str(revision))
        initial, _ = _edited_start(native, scene, cut.hands(), 40.)
        if initial is not None:
            w.restore(initial)
        w.tick()
        saved = w.snapshot()
        w = native.World(scene)
        w.restore(saved)
        assert w.attach.parameters['supportRevision'] == revision
        for y in (12., 4.):
            w.grid.clear_solid(dict(kind='box', centre=[14., y, 5.], axes=tg.AXES, half=[.5, .5, 2.]), ['bone'])
            w.tick()
            print(revision, y, w.attach.detachments())
            if y == 12.:
                if revision == 2:
                    assert w.attach.detachments()
                    break
                assert not w.attach.detachments()
            else:
                flap, = w.attach.detachments()
                assert flap['samples'] == 8*12*3*64 and not flap['debris']


def _wide_plate(revision, radius=35.):
    """A 3 mm bone plate across a 110 x 110 mm scene (it continues beyond the scene: supported) with a disc of ``radius``
    cut all the way round by a 1 mm kerf; the world's attach support revision set before the cut."""
    import test_physics_gravity as tg
    n = 110
    labels = np.zeros((n, n, 12), np.uint16)
    labels[:, :, 5:8] = 2
    regions = [{'id': 2, 'material': 'bone', 'densityKgPerM3': 1920., **cut.params('bone')}]
    scene = native.Scene(labels, np.eye(4), regions, [], tg.MATERIAL, None, [0., 0., -9.80665])
    w = native.World(scene)
    w.attach.set_parameters({'supportRevision': revision})
    w.tick()
    for deg in np.arange(0., 360., 1.5):
        t = math.radians(deg)
        p = [55. + radius * math.cos(t), 55. + radius * math.sin(t)]
        w.grid.clear_solid({'kind': 'capsule', 'a': [*p, 3.], 'b': [*p, 9.], 'radius': .9}, ['bone'])
    w.tick()
    return w


def test_a_flap_cut_all_the_way_round_is_free_however_wide_it_is():
    """Attach support revision 2 (O1, new worlds): a bone component is supported when its flood passes half of its start
    component or reaches the scene's boundary, not when a sample lies 60 mm from the seed. A 70 mm disc cut all the way
    round comes free as one rigid body with its mass; under revision 1 (archives before attach v4) the same cut leaves it
    in place (its flood reaches 60 mm)."""
    t0 = time.perf_counter()
    w = _wide_plate(2)
    ms = (time.perf_counter() - t0) * 1e3
    flaps = [d for d in w.attach.detachments() if not d['soft']]
    assert len(flaps) == 1
    expected = 1920. * 1e-9 * flaps[0]['samples'] / 64.
    print(f'[O1 wide flap] revision 2: {flaps[0]["cells"]} cells, {flaps[0]["massKg"] * 1e3:.2f} g (density x volume '
          f'{expected * 1e3:.2f} g); world build, cut and checks {ms:.0f} ms; report {w.attach.report()}')
    assert flaps[0]['massKg'] == pytest.approx(expected, rel=1e-9) and flaps[0]['cells'] > math.pi * 33 ** 2 * 3 * .9
    assert not [d for d in _wide_plate(1).attach.detachments() if not d['soft']]
    assert w.attach.parameters['supportRevision'] == 2


@pytest.mark.parametrize('x,y,floor', [(72, 100, 99.8), (68, 80, 100.8)])
def test_guard_enters_a_drilled_hole_from_air_on_the_intact_start(x, y, floor):
    """Development exposure only. Keep the automatic soft region, the hole floor and every released fragment."""
    import test_physics_contact as tc

    engine, scene = tc._start('intact')
    w = tc._world(engine, scene)
    labels = engine.scene.labels
    affine = np.asarray(engine.scene.affine)
    frame = affine[:3, :3]
    # Only skin and subcutaneous tissue above bone in the source grid, before the first tick.
    i, j, k = np.ogrid[tuple(slice(n) for n in labels.shape)]
    top = np.max(k*np.isin(labels, [4, 5]), axis=2)
    expose = np.isin(labels, [1, 2]) & (abs(i-x) <= 8) & (abs(j-y) <= 8) & (k > top[..., None])
    ids = np.flatnonzero(expose)
    w.grid.clear_cells(ids, np.full(ids.size, 2**64 - 1, np.uint64))
    w.tick()
    origin = affine[:3, 3] + frame @ [x, y, floor]
    air = origin + (114.-floor)*frame[:, 2]

    def goal(kind, **kw):
        w.set_goal(dict(kind=kind, slot='right', **kw))
        w.tick()

    def bring(tool, sign):
        goal('exchange', instrument=tool)
        u, v = sign*frame[:, 0], -frame[:, 2]
        q = Rotation.from_matrix(np.column_stack((u, np.cross(v, u), v))).as_quat()
        goal('place', pose=cut.pose(air, q))
        assert math.dist(w.contact.hand('right')['position'], air) < .01

    def feed(phase, velocity, n, reached=None):
        cut.steer(w, 'right', frame @ velocity)
        times = []
        for _ in range(n):
            _, ms = w.tick_timed()
            times.append(ms['tickMs'])
            hand = w.contact.hand('right')
            assert hand['movedMm'] < 1.   # bounded travel at 40 Hz, including the first reaction
            p = frame.T @ (hand['position'] - origin)
            if reached and reached(p):
                break
        print(phase, p, 'ticks', len(times), 'ms', np.percentile(times, [50, 95, 100]))
        assert not reached or reached(p)
        return p

    bring('cranial_drill', 1.)
    goal('activate')
    feed('drill', [0., 0., -4.], 200, lambda p: p[2] <= 0.)
    goal('deactivate')
    feed('withdraw', [0., 0., 10.], 80, lambda p: p[2] >= 114.-floor)
    drilled = w.cutting.ledger()['removedByLabel'][4]
    assert drilled > 0
    bring('craniotome', -1.)
    feed('entry', [0., 0., -5.], 140, lambda p: p[2] <= 0.)
    goal('activate')
    end = feed('side feed', [5., 0., 0.], 55)
    print('removed', w.cutting.ledger()['removedByLabel'], 'pieces', w.attach.detachments())
    assert end[0] > 1. and w.cutting.ledger()['removedByLabel'][4] > drilled


def _long_router():
    from types import SimpleNamespace
    from resectionlab.surgical_tools import OPERATIVE_TOOLS, operative_tool_parameters

    params = operative_tool_parameters('craniotome', dict(jawOpeningMm=2.), 3)
    engine = SimpleNamespace(_operative=True, parameters=lambda slot: params)
    return pw._instrument_input(engine, 'craniotome', OPERATIVE_TOOLS['craniotome'])


def test_footplate_is_an_opt_in_router_shape(monkeypatch):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROUTER_SHOE', '2')
    monkeypatch.delenv('RESECTIONLAB_NATIVE_SHOE_LEAD', raising=False)
    monkeypatch.delenv('RESECTIONLAB_NATIVE_FOOTPLATE', raising=False)
    original = _long_router()
    monkeypatch.setenv('RESECTIONLAB_NATIVE_FOOTPLATE', '2')
    guarded = _long_router()
    assert 'footplateRevision' not in original
    assert original['toolShape']['profileId'] == 'craniotome_router'
    assert guarded['footplateRevision'] == 2
    assert guarded['toolShape']['profileId'] == 'craniotome_dura_guard'
    assert guarded['toolShape']['flatTube']['openBore'] is False
    feet = [part for part in guarded['toolShape']['parts'] if part['form'] == 'guard-foot']
    assert len(feet) == 6
    assert len({tuple(part['b0']) for part in feet}) == 6
    monkeypatch.setenv('RESECTIONLAB_NATIVE_SHOE_LEAD', '2')
    with pytest.raises(ValueError, match='single router shoe'):
        _long_router()


def _backed_table(monkeypatch, tool_id, *, compliant=True, strength=7., contact=2, shoe=2):
    """4 mm plate with no empty cells above its 1 mm bed. The edge at x=9.5 is open to air."""
    from types import SimpleNamespace
    from test_physics_grasp import device, goal
    from test_physics_gravity import MATERIAL

    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY', '3')
    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY_UNLOAD', '2')
    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY_CONTACT', str(contact))
    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROUTER_SHOE', str(shoe))
    monkeypatch.setenv('RESECTIONLAB_NATIVE_PEEL', '2')
    bit = _long_router() if tool_id == 'craniotome' else device(tool_id)
    assert bit.get('rotaryContactRevision', 1) == contact
    labels = np.zeros((30, 22, 24), np.uint16)
    labels[10:, :, 10:14] = 1
    labels[:, :, 9] = 2
    regions = [dict(id=1, material='bone', densityKgPerM3=1920., **cut.params('bone')),
               dict(id=2, material='dura', densityKgPerM3=1050., **cut.params('dura', punctureStrengthMPa=strength))]
    if compliant:
        soft = dict(regions=pw.layer_regions(SimpleNamespace(scene=SimpleNamespace(regions=regions))))
    else:
        regions[1] = dict(id=2, material='support')
        soft = None
    w = native.World(native.Scene(labels, np.eye(4), regions, [bit], MATERIAL, soft, [0., 0., 0.]))
    goal(w, 'exchange', instrument=tool_id)
    return w, labels, bit


def _shoe_above_table(monkeypatch, x=15., shoe=2):
    from test_physics_grasp import goal
    w, _, _ = _backed_table(monkeypatch, 'craniotome', shoe=shoe)
    q = Rotation.from_matrix(np.diag([-1., 1., -1.])).as_quat()
    goal(w, 'place', pose=cut.pose([x, 10.5, 16.], q))
    cut.move(w, 'right', [x, 10.5, 12.], speed=5., q=q)
    for _ in range(44):
        w.tick()
    return w


def test_contact_keeps_the_winning_solid_for_this_tick_only(monkeypatch):
    # The exact flute replaces the working capsule. The contact solids
    # begin with shaft, guard post and foot, in that order.
    w = _shoe_above_table(monkeypatch)
    assert w.contact.tissue_solids('right') == (2, -1)
    assert w.contact.tissue_solids('left') == (-1, -1)
    snapshot, digest = w.snapshot(), w.digest()
    w.restore(snapshot)
    assert w.contact.tissue_solids('right') == (-1, -1)
    assert w.digest() == digest
    w.tick()
    assert w.contact.tissue_solids('right') == (2, -1)


@pytest.mark.parametrize('part,named', [('FOOT', 'ROUTER_FOOT'), ('POST', 'ROUTER_POST'),
                                       ('FLUTE', 'ROUTER_FLUTE'), ('HEAD', 'BURR')])
def test_contact_reason_uses_the_stopped_hands_own_layer(part, named):
    from resectionlab.physics_episode import _contact_reason
    from resectionlab.surgical_state_stream import STOP_BODIES

    reason = f'{part}_ON_STIFF'
    bone, vein = (STOP_BODIES.index(name) for name in ('bone', 'vein'))
    for bodies in ((bone, 0, 0, 0), (0, bone, 0, 0), (bone, bone, 0, 0)):
        assert _contact_reason(reason, {'stopBodies': bodies}) == f'{named}_ON_BONE'
    for bodies in ((), (0, 0, 0, 0), (vein, 0, 0, 0), (bone, vein, 0, 0)):
        assert _contact_reason(reason, {'stopBodies': bodies}) == reason
    assert _contact_reason('NO_CUTTER_FEED', {'stopBodies': (bone, 0, 0, 0)}) == 'NO_CUTTER_FEED'


@pytest.mark.parametrize('x,shoe', [(15., 2), (6., 2), (15., 1)])
def test_router_reports_a_bone_contact_only_where_the_shoe_meets_it(monkeypatch, x, shoe):
    from test_physics_grasp import goal

    w = _shoe_above_table(monkeypatch, x, shoe)
    result, = goal(w, 'apply')['outcomes']
    assert result['removedSubSamples'] == 0
    if x == 15. and shoe == 2:
        assert result['effectReason'] == 'FOOT_ON_STIFF'
    else:
        assert not result['effectReason'].startswith('ROUTER_')
        assert not result['effectReason'].endswith('_ON_STIFF')
        if x == 6.:
            assert result['effectReason'] == 'NO_CUTTER_FEED'


def _face_bit(flat):
    bit = tool(2., rotaryRevision=3)
    if flat:
        bit.update(burrFaceRevision=2, rotaryContactRevision=2, rotaryUnloadRevision=2)
        shape = bit['toolShape']
        part, = shape['parts']
        part.update(a0=[0., 0., -2.], b0=[0., 0., 2.])
        shape['flatTube'] = dict(start=part['a0'], end=part['b0'], outerRadius=2., innerRadius=.1, openBore=False)
    return bit


def test_rotary_readout_sends_the_thrust_of_an_advance_without_a_chip():
    import threading
    from types import SimpleNamespace
    from resectionlab.physics_episode import _Publication

    pub = _Publication.__new__(_Publication)
    pub.owner = SimpleNamespace(episode_id='e', _measure_latency=False, _lock=threading.Lock(),
                                _pending_cancels={}, _seqmap={})
    pub.sampled = set()
    events = []
    pub.emit = events.append
    hand = dict(slot='right', inserted=True, instrument='cutter', position=[1., 2., 3.], quaternion=cut.DOWN,
                thrustN=.12, feedMmPerSecond=6.)
    outcome = dict(slot='right', operation='apply', status='accepted', inputSeq=2, reasonCode=None,
                   effectReason='BELOW_CUTTING_LOAD', movedMm=.15, removedSubSamples=0)
    frame = dict(hands=[hand], outcomes=[outcome], control=False, revision=5, goalEvents=[], lastAppliedInputSeq=2)
    pub._report(frame)
    row, = events[-1]['effects']
    assert (row['thrustN'], row['feedMmPerSecond']) == (.12, 6.)
    assert not row['removedSubSamples']
    hand['feedMmPerSecond'] = 0.
    pub._report(frame)
    row, = events[-1]['effects']
    assert 'thrustN' not in row and 'feedMmPerSecond' not in row


@pytest.mark.parametrize('on', [False, True])
def test_last_chip_feed_and_thrust_come_from_the_same_solve(on):
    w = start(specimen(_face_bit(True), [(6., SYNTH)]), [0, 0, 2.], on=on)
    cut.steer(w, 'right', (0., 0., -4.))
    chips = 0
    for _ in range(20):
        w.tick()
        hand, row = w.hands()[1], w.cutting.hand('right')
        assert hand['thrustN'] == row['thrustN']
        assert hand['feedMmPerSecond'] == row['feedMmPerSecond']
        if row['removedSubSamples']:
            chips += 1
            assert hand['thrustN'] > 0. and hand['feedMmPerSecond'] > 0.
        elif not on:
            assert hand['thrustN'] == hand['feedMmPerSecond'] == 0.
    assert (chips > 0) == on


@pytest.mark.parametrize('flat,on', [(False, True), (True, False), (True, True)])
def test_flat_burr_cuts_the_cylinder_and_pays_for_the_face(flat, on):
    bit = _face_bit(flat)
    w = start(specimen(bit, [(6., SYNTH)]), [0, 0, 2.], on=on)
    rows = advance(w, (0., 0., -4.), 25)
    occ = cut.occupancy(w, (20, 20, 12), [6, 6, 0], [14, 14, 12])
    if not on:
        assert occ.all()
        return
    # The last paid plane is 2.5 mm down. A ball nose still leaves a rim at this depth.
    axis = (np.arange(32) - 15.5) / 8
    disk = np.hypot(axis[:, None], axis[None, :]) < 2.
    assert occ[:, :, 20:].all()
    if flat:
        np.testing.assert_array_equal(~occ[:, :, 19], disk)
        assert rows[-1]['thrustN'] == pytest.approx(500. * 2. * 4. / 1000., rel=.03)
        assert sum(r['handJ'] + r['spindleJ'] for r in rows) == pytest.approx(.25 * (~occ).sum() / 8**3)
    else:
        assert 0 < (~occ[:, :, 19]).sum() < disk.sum() / 4


@pytest.mark.parametrize('contact,strength', [(1, 7.), (2, 7.), (2, 1.e-6)])
def test_rotary_contact_loads_a_compliant_floor_before_puncture(monkeypatch, contact, strength):
    from test_physics_grasp import goal

    w, labels, _ = _backed_table(monkeypatch, 'cranial_drill', contact=contact, strength=strength)
    goal(w, 'place', pose=cut.pose([16.5, 10.5, 16.], cut.DOWN))
    goal(w, 'activate')
    advance(w, (0., 0., -4.), 74)
    assert w.cutting.ledger()['removedByLabel'][1] > 0
    assert 2 not in w.cutting.ledger()['removedByLabel']
    snapshot = w.snapshot()

    def touch():
        peak = 0.
        for _ in range(4):
            w.tick()
            peak = max(peak, np.linalg.norm(w.contact.hand('right')['softForceN']))
        return peak, w.digest()

    load, digest = touch()
    ledger = w.cutting.ledger()
    causes = [v for cell, v in ledger['lacerated'].items() if labels.flat[cell] == 2]
    if contact == 1:
        assert any(v & 16 for v in causes)  # legacy swept-volume cut
    else:
        assert load > 0.
        assert not any(v & 16 for v in causes)
        if strength < 1.:
            assert any(v & 4 for v in causes)  # exceeded the declared pressure
        else:
            assert 2 not in ledger['removedByLabel']
    w.restore(snapshot)
    assert touch() == (load, digest)


@pytest.mark.parametrize('compliant,shoe,depth', [(True, 1, 1.), (True, 2, 0.), (True, 2, 1.), (False, 2, 1.)])
def test_router_shoe_passes_above_a_yielding_floor_and_stops_at_rigid_backing(monkeypatch, compliant, shoe, depth):
    from test_physics_grasp import goal

    w, labels, bit = _backed_table(monkeypatch, 'craniotome', compliant=compliant, shoe=shoe)
    assert bit.get('routerShoeRevision', 1) == shoe
    # Approach from outside the edge, power off. The post trails the flute.
    # The command may lean on the spring. The full depth is never prescribed
    # to the actual tool. Check what reached the far side on the grid.
    q = Rotation.from_matrix(np.diag([-1., 1., -1.])).as_quat()
    goal(w, 'place', pose=cut.pose([6., 10.5, 16.], q))
    z = 9.5 - depth
    cut.move(w, 'right', [6., 10.5, z], speed=5., q=q)
    for _ in range(78):
        w.tick()
    assert not w.cutting.ledger()['removedByLabel']
    goal(w, 'activate')
    load = 0.
    for _ in range(270):
        x = w.contact.hand('right')['position'][0]
        cut.move(w, 'right', [min(x + 1.25, 20.), 10.5, z], speed=5., q=q)
        w.tick()
        load = max(load, np.linalg.norm(w.contact.hand('right')['softForceN']))
    hand = w.contact.hand('right')
    assert 2 not in w.cutting.ledger()['removedByLabel']
    # Both central quarter-mm columns must be clear through all four layers.
    left = cut.occupancy(w, labels.shape, [10, 10, 10], [17, 12, 14])[:, 3:5, :]
    if compliant and shoe == 2 and depth:
        assert load > 0. and hand['position'][0] > 18.
        assert not left.any()
    else:
        # A rigid bed blocks the shoe. On a yielding bed the old guard or
        # insufficient spring load leaves a bridge at the inner table.
        assert hand['stiff'] and hand['position'][0] < (11. if compliant else 9.5)
        assert left.any()


@pytest.mark.parametrize('revision', [2, 3])
def test_a_powered_guard_can_overload_without_puncturing(revision):
    # Keep the flute well above the block. Only the blunt foot loads the soft surface.
    bit = tool(.75, side=True, rotaryRevision=revision, couplingForceCapN=.05, couplingStiffnessNPerMm=2.)
    bit['toolShape']['parts'].append(dict(a0=[1., 0., 2.], b0=[0., 0., 2.], a1=[0]*3, b1=[0]*3,
                                           radius=1., role='shaft', form='guard-foot'))
    scene = cut.soft_block(dict(punctureStrengthMPa=5.e-5, bluntRevision=2.), tools=[bit], tear=0.)
    w = start(scene, [8., 8., 13.6])
    w.contact.set_parameters({'regionHalfMm': (10., 10., 10.)})
    advance(w, (0., 0., -3.), 40)
    ledger = w.cutting.ledger()
    assert bool(ledger['removedByLabel']) == (revision == 2)
    if revision == 3:
        assert set(ledger['lacerated'].values()) == {256}


@pytest.mark.parametrize('volume', [1, 5])
def test_router_foot_pushes_a_free_fleck_but_stops_at_a_backed_one(volume):
    """Isolate the guard's contact with a 1 or 5 mm³ piece in zero gravity. No anatomical edits or disposal."""
    from test_physics_grasp import device
    from test_physics_gravity import MATERIAL
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX

    labels = np.zeros((20, 20, 16), np.uint16)
    labels[8, 10-volume//2:11+volume//2, 8] = 1
    regions = [dict(id=1, material='soft_tissue', densityKgPerM3=1000.)]
    tool = device('craniotome', toolShape=pw.tool_shape_input(PROFILE_INDEX['craniotome_router']))
    scene = native.Scene(labels, np.eye(4), regions, [tool], MATERIAL, None, [0., 0., 0.])
    for backed in (False, True):
        w = native.World(scene, cut.hands(right=('craniotome', [11., 10., 8.7])))
        w.rigid.make_body_from_cells(7, np.flatnonzero(labels).tolist(), {1: 1000.})
        if backed:
            w.rigid.plane(8, [7.5, 10., 8.], [1., 0., 0.])
        w.tick()
        cut.move(w, 'right', [7., 10., 8.7], speed=5.)
        for _ in range(48):
            w.tick()
        x = w.contact.hand('right')['position'][0]
        piece = w.rigid.state(7)
        print('guard', volume, backed, x, piece['position'])
        assert piece['mass'] == pytest.approx(volume*1.e-6)
        if backed:
            assert x >= 8.5 + .55 + .36 - .001
        else:
            assert x == pytest.approx(7., abs=.01)
            assert piece['position'][0] < 7.


def _open_tray_plate(monkeypatch, rotary, cups, *, guarded=False):
    """RAS mm, no start edits. A 4 mm table over a rigid bed with 2 mm of free space for the guard.
    Two shallow drill seats leave a ridge the cups can straddle. Four separate through holes take the router."""
    from test_physics_grasp import device
    from test_physics_gravity import MATERIAL
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX

    monkeypatch.setenv('RESECTIONLAB_NATIVE_CUP_SEAT', str(cups))
    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY', str(rotary))
    tools = [device(name) for name in ('cranial_drill', 'craniotome', 'bone_flap_holder')]
    assert [t['rotaryRevision'] for t in tools[:2]] == [rotary, rotary]
    assert tools[2]['cupSeatRevision'] == cups
    if guarded:
        tools[1] = _long_router()
        assert tools[1]['routerShoeRevision'] == tools[0]['rotaryContactRevision'] == tools[2]['cupReleaseRevision'] == 2
    else:
        tools[1]['toolShape'] = pw.tool_shape_input(PROFILE_INDEX['craniotome_router'])
    labels = np.zeros((104, 64, 22), np.uint16)
    labels[:, :, 7:11] = 1
    labels[:, :, 3:5] = 2
    regions = [dict(id=1, material='bone', densityKgPerM3=1920., **cut.params('bone')),
               dict(id=2, material='support')]
    scene = native.Scene(labels, np.eye(4), regions, tools, MATERIAL, None, [0., 0., -9.80665])
    w = native.World(scene)
    w.attach.set_parameters({'supportRevision': 3})
    times = {}

    def tick(phase):
        result, ms = w.tick_timed()
        times.setdefault(phase, []).append(ms['tickMs'])
        return result

    def goal(kind, **kw):
        w.set_goal(dict(kind=kind, slot='right', **kw))
        return tick(kind)

    def select(name, xy, q=cut.DOWN, **params):
        if w.hands()[1]['inserted']:
            goal('withdraw', distanceMm=.75, speedMmPerSecond=15.)
            for _ in range(2):
                tick('withdraw')
            assert not w.hands()[1]['inserted']
        goal('exchange', instrument=name)
        goal('place', pose=cut.pose([*xy, 16.], q), parameters=params)

    def move(phase, xy, z, q=cut.DOWN, speed=10.):
        p = [*xy, z]
        cut.move(w, 'right', p, speed=speed, q=q)
        for i in range(480):
            tick(phase)
            if math.dist(w.contact.hand('right')['position'], p) < .04:
                return
        pytest.fail(f'{phase} to {p}: {w.contact.hand("right")}, {w.cutting.hand("right")}')

    def flaps():
        return [d for d in w.attach.detachments() if d['cells'] > 100]

    holes = [(12, 15), (48, 15), (48, 45), (12, 45)]
    for xy in [(27, 30), (33, 30), *holes]:
        select('cranial_drill', xy)
        goal('activate')
        move('drill', xy, 6.75 if xy in holes else 10., speed=4.)
        goal('deactivate')
        move('withdraw', xy, 16.)
    # The active flank must cross the plate's inner face at 6.5 mm.
    depth = 6.45 if rotary == 3 else 6.75
    for i, (a, b) in enumerate(zip(holes, holes[1:] + holes[:1])):
        q = (Rotation.from_euler('Z', 180 + 90*i, degrees=True) * Rotation.from_quat(cut.DOWN)).as_quat()
        select('craniotome', a, q)
        move('entry', a, depth, q)
        goal('activate')
        if i == 3:
            move('kerf', (12, 20), depth, q)
        assert not flaps()
        move('kerf', b, depth, q)
        goal('deactivate')
        move('withdraw', b, 16., q)
    flap, = flaps()
    print('free', flap, flush=True)
    assert flap['massKg'] == pytest.approx((flap['samples'] - flap['debris']) * 1920.e-9 / 64)
    return w, flap, times, tick, goal, select, move


@pytest.mark.parametrize('rotary,cups', [(2, 2), (3, 2), (3, 3)])
def test_tray_opens_and_moves_a_plate(monkeypatch, rotary, cups):
    w, flap, times, tick, goal, select, move = _open_tray_plate(monkeypatch, rotary, cups)
    body = flap['body']
    rest = np.array(w.rigid.state(body)['position'])
    checkpoint = w.snapshot()
    select('bone_flap_holder', (30, 22), jawOpeningMm=6.)
    move('flat', (30, 22), rest[2]+2.7)
    goal('grasp', pose=cut.pose([30, 22, rest[2]-1.3]), speedMmPerSecond=2., parameters={'jawOpeningMm': 0.})
    for _ in range(24):
        tick('flat')
    print('flat', w.grasp.hand('right'), flush=True)
    assert not w.grasp.hand('right')['holding']

    def close_at(height):
        w.restore(checkpoint)
        select('bone_flap_holder', rest[:2], jawOpeningMm=6.)
        z = rest[2] + height
        move('seat', rest[:2], z)
        goal('grasp', pose=cut.pose([*rest[:2], z-4.]), speedMmPerSecond=2., parameters={'jawOpeningMm': 0.})
        for _ in range(90):
            if not w.hands()[1]['goal']:
                return
            tick('close')
        pytest.fail('unfinished grasp stroke')

    # The first 0.05 mm of the stroke brings the cups against the sloping
    # shoulder. The older seat could close through it and push the plate into
    # its bed. Keep the miss, then approach the opposed faces higher up.
    close_at(1.4)
    if cups == 3:
        assert not w.grasp.hand('right')['holding']
        assert w.hands()[1]['jawOpeningMm'] > 3.
        assert math.dist(w.rigid.state(body)['position'], rest) < .02
        close_at(1.65)
        assert w.rigid.contacts()['deepestMm'] < .01
        assert math.dist(w.rigid.state(body)['position'], rest) < .02
    grip = w.grasp.hand('right')
    print('seat', grip, flush=True)
    assert grip['body'] == body
    assert grip['reactionN'][2] == pytest.approx(-9.80665*flap['massKg'])
    assert 1.08 < w.hands()[1]['jawOpeningMm'] < 6.
    move('lift', rest[:2], 20.)
    assert w.rigid.state(body)['position'][2] > rest[2] + 8.
    move('carry', (75, 30), 20.)
    move('lower', (75, 30), 14.)
    goal('release')
    move('withdraw', (75, 30), 20.)
    for _ in range(8):
        tick('settle')
    parked = w.rigid.state(body)
    print('parked', parked['position'], 'asleep', parked['asleep'],
          {k: np.round(np.percentile(t, [50, 95, 100]), 3) for k, t in times.items()})
    assert not w.grasp.hand('right')['holding'] and parked['asleep']
    np.testing.assert_allclose(parked['position'], [75., 30., 12.5], atol=.2)


@pytest.mark.parametrize('guarded', [False, True])
def test_reopen_and_retry_at_the_crest_without_restoring_the_plate(monkeypatch, guarded):
    """A continuous retry. No body pose, offset or stored state is used to aim the instrument."""
    if guarded:
        for name in ('CUP_RELEASE', 'ROTARY_CONTACT', 'ROUTER_SHOE'):
            monkeypatch.setenv('RESECTIONLAB_NATIVE_' + name, '2')
    w, flap, _, tick, goal, select, move = _open_tray_plate(monkeypatch, 3, 3, guarded=guarded)
    # Fixed aim between the visible seats, rounded to a half millimetre on this fixture.
    xy = (30.5, 30.)
    select('bone_flap_holder', xy, jawOpeningMm=6.)

    def take(z):
        move('approach', xy, z)
        goal('grasp', pose=cut.pose([*xy, z-4.]), speedMmPerSecond=2., parameters={'jawOpeningMm': 0.})
        for _ in range(90):
            if not w.hands()[1]['goal']:
                return w.grasp.hand('right')['body']
            tick('close')
        pytest.fail('unfinished grasp')

    assert not take(7.9)
    # A move carries the unloaded tray opening. Back away before trying again at the crest.
    w.set_goal(dict(kind='move', slot='right', pose=cut.pose([*xy, 11.]), speedMmPerSecond=5.,
                    parameters={'jawOpeningMm': 6.}))
    for _ in range(80):
        tick('reopen')
        if math.dist(w.contact.hand('right')['position'], [*xy, 11.]) < .01:
            break
    else:
        pytest.fail('could not withdraw the open holder after a miss')
    assert w.hands()[1]['jawOpeningMm'] == pytest.approx(6.)
    assert take(8.5) == flap['body']
    assert w.rigid.contacts()['deepestMm'] < .01
    before = w.rigid.state(flap['body'])['position'][2]
    move('lift', xy, 20.)
    assert w.grasp.hand('right')['body'] == flap['body']
    assert w.rigid.state(flap['body'])['position'][2] > before + 11.
    if guarded:
        move('carry', (75., 30.), 20.)
        move('lower', (75., 30.), 14.)
        goal('release')
        move('withdraw', (75., 30.), 20.)
        for _ in range(8):
            tick('settle')
        parked = w.rigid.state(flap['body'])
        assert not w.grasp.hand('right')['holding'] and parked['asleep']
        assert parked['position'][0] > 70. and abs(parked['position'][2] - 12.5) < .2


@pytest.mark.parametrize('release', [1, 2])
def test_opposed_cups_seat_on_the_piece_and_do_not_close_through_it(monkeypatch, release):
    """Two parallel faces 2 mm apart. The reported aperture is tip centre distance (two 0.54 mm radii)."""
    from test_physics_grasp import device
    from test_physics_gravity import MATERIAL

    labels = np.zeros((20, 20, 16), np.uint16)
    labels[9:11, 7:12, 8:10] = 1
    regions = [dict(id=1, material='bone', densityKgPerM3=1920., **cut.params('bone'))]
    monkeypatch.setenv('RESECTIONLAB_NATIVE_CUP_RELEASE', str(release))
    for revision, offset in [(1, 0.), (2, .5), (2, 0.), (3, 0.)]:
        monkeypatch.setenv('RESECTIONLAB_NATIVE_CUP_SEAT', str(revision))
        holder = device('bone_flap_holder')
        assert holder.get('cupSeatRevision', 1) == revision
        assert holder.get('cupReleaseRevision', 1) == release
        scene = native.Scene(labels, np.eye(4), regions, [holder], MATERIAL, None, [0., 0., 0.])
        hands = cut.hands(right=(holder['id'], [9.5+offset, 9., 8.5]), parameters={'jawOpeningMm': 6.})
        w = native.World(scene, hands)
        w.rigid.make_body_from_cells(7, np.flatnonzero(labels).tolist(), {1: 1920.})
        w.tick()
        w.set_goal(dict(kind='grasp', slot='right', parameters={'jawOpeningMm': 0.}))
        w.tick()
        grip = w.grasp.hand('right')
        if offset:
            assert not grip['holding']   # only one jaw reached its face
            continue
        assert grip['body'] == 7
        if revision == 1:
            assert w.hands()[1]['jawOpeningMm'] == 0.
            continue
        assert w.hands()[1]['jawOpeningMm'] == pytest.approx(2. + 2*.54)
        saved = w.snapshot()
        w.tick()
        digest = w.digest()
        w.restore(saved)
        w.tick()
        assert w.digest() == digest
        assert w.grasp.hand('right')['body'] == 7
        assert w.hands()[1]['jawOpeningMm'] == pytest.approx(3.08)
        w.set_goal(dict(kind='release', slot='right'))
        w.tick()
        assert not w.grasp.hand('right')['holding']
        assert w.hands()[1]['jawOpeningMm'] == pytest.approx(3.08 if release == 2 else 2.)
        w.tick()
        if release == 2:
            assert w.rigid.contacts()['deepestMm'] < 1e-6
        w.restore(saved)
        w.set_goal(dict(kind='release', slot='right', parameters={'jawOpeningMm': 4.}))
        w.tick()
        assert w.hands()[1]['jawOpeningMm'] == 4.


def _plate_with_free_edge(monkeypatch, revision):
    from test_physics_grasp import device
    from test_physics_gravity import MATERIAL
    monkeypatch.setenv('RESECTIONLAB_NATIVE_CUP_SEAT', str(revision))
    tools = [device(name) for name in ('bone_flap_holder', 'periosteal_elevator', 'dissector')]
    assert tools[0]['cupSeatRevision'] == revision
    labels = np.zeros((52, 40, 28), np.uint16)
    labels[14:38, 10:30, 10:14] = 1
    labels[20:, 1:39, 5:10] = 2
    regions = [dict(id=1, material='bone', densityKgPerM3=1920., **cut.params('bone')),
               dict(id=2, material='bed')]
    scene = native.Scene(labels, np.eye(4), regions, tools, MATERIAL, None, [0., 0., -9.80665])
    w = native.World(scene)
    w.rigid.make_body_from_cells(7, np.flatnonzero(labels == 1).tolist(), {1: 1920.}, friction=.5)
    for _ in range(5):
        w.tick()
    return w


def _to_edge(w, slot, p, q):
    cut.move(w, slot, p, speed=8., q=q)
    for _ in range(130):
        w.tick()
        if math.dist(w.contact.hand(slot)['position'], p) < .01:
            return
    pytest.fail(f'blocked on approach to {p}')


@pytest.mark.parametrize('revision,height', [(2, 1.), (3, .1), (3, 1.), (3, 2.)])
def test_lower_cup_can_raise_an_exposed_edge_into_the_other_cup(monkeypatch, revision, height):
    """The 4 mm plate overhangs its bed by 6 mm. Approach from air, one cup above and one below."""
    from test_physics_grasp import goal
    w = _plate_with_free_edge(monkeypatch, revision)
    q = Rotation.from_matrix([[0, 0, 1], [0, -1, 0], [1, 0, 0]]).as_quat()
    z = 11.5 + height
    goal(w, 'exchange', instrument='bone_flap_holder')
    goal(w, 'place', pose=cut.pose([8., 19.5, z], q), parameters={'jawOpeningMm': 10.})
    _to_edge(w, 'right', [14.1, 19.5, z], q)
    goal(w, 'grasp', pose=cut.pose([18.1, 19.5, z], q), speedMmPerSecond=2., parameters={'jawOpeningMm': 0.})
    assert not w.grasp.hand('right')['holding']
    if revision == 3:
        assert w.hands()[1]['jawOpeningMm'] > 5.08
    checkpoint = w.snapshot()

    def close():
        for _ in range(80):
            if not w.hands()[1]['goal']:
                break
            w.tick()
        return w.digest()

    digest = close()
    w.restore(checkpoint)
    assert close() == digest
    grip = w.grasp.hand('right')
    if revision == 2:
        assert not grip['holding']
        return
    assert grip['body'] == 7 and 5. <= w.hands()[1]['jawOpeningMm'] < 5.3
    _to_edge(w, 'right', [14.1, 19.5, z+8.], q)
    assert w.grasp.hand('right')['body'] == 7
    assert w.rigid.state(7)['position'][2] > 18.5


@pytest.mark.parametrize('tilt', [-10., 0., 10.])
def test_cups_straddle_an_exposed_edge_at_an_inclined_approach(monkeypatch, tilt):
    """Centred on the visible mid-plane of a 4 mm lip. A tilted grip must still bear on both faces."""
    from test_physics_grasp import goal

    w = _plate_with_free_edge(monkeypatch, 3)
    turn = Rotation.from_euler('y', tilt, degrees=True)
    q = (turn * Rotation.from_matrix([[0, 0, 1], [0, -1, 0], [1, 0, 0]])).as_quat()
    p = np.array([14.1, 19.5, 11.5])
    goal(w, 'exchange', instrument='bone_flap_holder')
    goal(w, 'place', pose=cut.pose(p - [6., 0., 0.], q), parameters={'jawOpeningMm': 12.})
    _to_edge(w, 'right', p, q)
    goal(w, 'grasp', pose=cut.pose(p + turn.apply([4., 0., 0.]), q),
         speedMmPerSecond=2., parameters={'jawOpeningMm': 0.})
    assert w.grasp.hand('right')['body'] == 7
    # Centre distance between the cups along the tilted closing direction.
    assert w.hands()[1]['jawOpeningMm'] == pytest.approx((4. + 2*.54) / math.cos(math.radians(tilt)), abs=.04)
    _to_edge(w, 'right', p + [0., 0., 10.], q)
    assert w.grasp.hand('right')['body'] == 7
    assert w.rigid.state(7)['position'][2] > 19.5


def test_dissector_levers_plate_up_from_below_without_a_grasp(monkeypatch):
    from test_physics_grasp import goal
    w = _plate_with_free_edge(monkeypatch, 3)
    q = Rotation.from_matrix([[0, 0, 1], [0, -1, 0], [1, 0, 0]]).as_quat()
    goal(w, 'exchange', slot='left', instrument='dissector')
    goal(w, 'place', slot='left', pose=cut.pose([9., 19.5, 8.65], q))
    for z in (8.65, 9., 9.5, 10.5, 11.5, 12.5):
        _to_edge(w, 'left', [15., 19.5, z], q)
    b = w.rigid.state(7)
    arm = Rotation.from_quat(b['quaternion']).apply([-12., 0., 0.])
    assert b['position'][2] + arm[2] > 15.
    assert arm[2] > 1.   # the edge rose farther than the centre
    assert not w.grasp.hand('left')['holding'] and not w.cutting.ledger()['removedByLabel']


def test_a_carried_piece_meets_a_free_chip_as_under_the_full_pair_scan(monkeypatch):
    from test_physics_grasp import device
    from test_physics_gravity import MATERIAL

    monkeypatch.setenv('RESECTIONLAB_NATIVE_CUP_SEAT', '2')
    holder = device('bone_flap_holder')
    labels = np.zeros((20, 24, 16), np.uint16)
    labels[9:11, 7:12, 8:10] = 1
    labels[9, 14, 8] = 2
    regions = [dict(id=i, material='bone', densityKgPerM3=1920., **cut.params('bone')) for i in (1, 2)]
    scene = native.Scene(labels, np.eye(4), regions, [holder], MATERIAL, None, [0., 0., 0.])
    hands = cut.hands(right=(holder['id'], [9.5, 9., 8.5]), parameters={'jawOpeningMm': 6.})

    def run(paths):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        w = native.World(scene, hands)
        for i in (1, 2):
            w.rigid.make_body_from_cells(6+i, np.flatnonzero(labels == i).tolist(), {i: 1920.})
        w.tick()
        w.set_goal(dict(kind='grasp', slot='right', parameters={'jawOpeningMm': 0.}))
        w.tick()
        assert w.grasp.hand('right')['body'] == 7
        q = (Rotation.from_euler('z', 12., degrees=True) * Rotation.from_quat(cut.DOWN)).as_quat()
        cut.move(w, 'right', [9.5, 14., 8.5], speed=5., q=q)
        history = []
        for tick in range(40):
            if tick == 12:
                w.restore(w.snapshot())
            w.tick()
            history.append(w.digest())
        assert w.rigid.state(8)['position'][1] > 14.
        return history

    assert run('') == run('rigid-moving-pairs')


def _families(archive):
    """The family sections of a physics world archive (world.hpp): [(name, version, start, stop)], plus the families
    section's own (body start, stop)."""
    u64 = lambda at: struct.unpack_from('<Q', archive, at)[0]

    def section(at):
        n = u64(at)
        tag = archive[at + 8:at + 8 + n].decode()
        version = struct.unpack_from('<I', archive, at + 8 + n)[0]
        return tag, version, at, at + 8 + n + 12, at + 8 + n + 12 + u64(at + 8 + n + 4)

    pos = 12   # magic, archive format
    for _ in range(3):   # world, clock, hands
        pos = section(pos)[4]
    tag, _, head, body, end = section(pos)
    assert tag == 'families' and end == len(archive)
    out, at = [], body + 8
    for _ in range(u64(body)):
        name, version, start, inner, stop = section(at)
        out.append((name, version, start, inner, stop))
        at = stop
    return out, head, body


def _without(archive, name):
    """``archive`` as a build before the family's v4 wrote it: the family's section left out (count and length fixed)."""
    families, head, body = _families(archive)
    _, _, start, _, stop = next(f for f in families if f[0] == name)
    out = bytearray(archive[:start] + archive[stop:])
    struct.pack_into('<Q', out, body, len(families) - 1)
    struct.pack_into('<Q', out, body - 8, len(out) - body)
    return bytes(out)


def test_an_archive_without_an_attach_section_replays_support_revision_1_with_its_old_bytes():
    """O1 fix of attach v4: a world always archives its attach declaration from v4 on; an archive without the section
    (written before v4, when the empty family was left out) restores as the catalogue's old version (2 here, 3 with
    closure devices) with support revision 1, leaves the section out again while it is empty, and after its first
    detachment writes the pre-v4 layout (no support revision, no bonds without closure devices). A new world keeps v4 and
    support revision 2 through its own archive."""
    import test_physics_gravity as tg
    labels = np.zeros((110, 110, 12), np.uint16)   # as _wide_plate: the plate beyond the kerf is supported under both
    labels[:, :, 5:8] = 2
    regions = [{'id': 2, 'material': 'bone', 'densityKgPerM3': 1920., **cut.params('bone')}]
    scene = native.Scene(labels, np.eye(4), regions, [], tg.MATERIAL, None, [0., 0., -9.80665])

    def disc(w):
        for deg in np.arange(0., 360., 5.):
            t = math.radians(deg)
            p = [55. + 6. * math.cos(t), 55. + 6. * math.sin(t)]
            w.grid.clear_solid({'kind': 'capsule', 'a': [*p, 3.], 'b': [*p, 9.], 'radius': .9}, ['bone'])
        w.tick()
        assert [d for d in w.attach.detachments() if not d['soft']]
        return {f[0]: f for f in _families(w.snapshot())[0]}

    new = native.World(scene)
    baseline = new.snapshot()
    assert {f[0]: f[1] for f in _families(baseline)[0]}['attach'] == 4   # declared even while empty
    old = native.World(scene)
    old.restore(_without(baseline, 'attach'))
    assert old.attach.parameters['supportRevision'] == 1
    assert old.snapshot() == _without(baseline, 'attach')   # still left out while empty, as before v4
    new.restore(baseline)
    assert new.attach.parameters['supportRevision'] == 2
    a, b = disc(old)['attach'], disc(new)['attach']
    assert a[1] == 2 and b[1] == 4
    old_body, new_body = old.snapshot()[a[3]:a[4]], new.snapshot()[b[3]:b[4]]
    # v4 = the v2 body, then the support revision (u32) and the bond section (u32 next id, u64 count 0).
    assert new_body[:len(old_body)] == old_body and len(new_body) == len(old_body) + 4 + 12


def test_flat_burr_requires_a_matching_closed_cylinder():
    bit = tool(2., rotaryRevision=3, rotaryContactRevision=2, burrFaceRevision=2)
    with pytest.raises((ValueError, RuntimeError), match='burrFaceRevision'):
        start(specimen(bit, [(6., SYNTH)]), [0., 0., 2.])


@pytest.mark.parametrize('face', [1, 2])
def test_flat_burr_records_the_shape_without_driving_ultrasound(monkeypatch, face):
    from test_physics_grasp import device
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BURR_FACE', str(face))
    drill = device('cranial_drill')
    assert drill.get('burrFaceRevision', 1) == face
    assert ('flatTube' in drill['toolShape']) == (face == 2)
    assert 'ultrasonicBaseRateMm3PerSecond' not in drill
    assert 'burrFaceRevision' not in device('craniotome')


@pytest.mark.parametrize('face,tilt', [(1, 0), (2, 0), (2, 20)])
def test_flat_burr_exposes_the_floor_but_can_leave_a_shelf_at_an_angle(monkeypatch, face, tilt):
    from test_physics_grasp import goal
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BURR_FACE', str(face))
    w, labels, _ = _backed_table(monkeypatch, 'cranial_drill')
    q = Rotation.from_euler('y', tilt, degrees=True) * Rotation.from_quat(cut.DOWN)
    axis = q.apply([0., 0., 1.])
    p = np.array([17.5, 10.5, 9.5]) - axis * (2 + 6.8 / abs(axis[2]))
    goal(w, 'place', pose=cut.pose(p, q.as_quat()))
    goal(w, 'activate')
    cut.steer(w, 'right', axis * 4.)
    for _ in range(160):
        w.tick()
        if np.linalg.norm(w.contact.hand('right')['softForceN']) > .001:
            break
    else:
        pytest.fail('no reaction at the membrane')
    assert 2 not in w.grid.removed_by_label()
    bone = cut.occupancy(w, labels.shape, [12, 5, 10], [23, 16, 14])
    through = (~bone.any(axis=2)).sum() / 16.
    if face == 2 and tilt == 0:
        assert through >= 12.
    else:
        assert 0. < through < 6.
    # No clutch. Continued feed can damage the same membrane.
    for _ in range(10):
        w.tick()
    assert w.grid.removed_by_label()[2] > 0


def test_flat_burr_front_measures_depth_from_the_paid_plane():
    bit = _face_bit(True)
    w = start(specimen(bit, [(6., SYNTH)]), [0., 0., 2.])
    rows = advance(w, (0., 0., -4.), 25)
    # The two cell centres nearest the axis straddle the paid plane at 2.5 mm.
    cells = np.ravel_multi_index(([10, 10], [10, 10], [4, 5]), (20, 20, 12))
    _, raw = w.grid.wall_rows(cells)
    q = w.grid.uncut_quantum
    front = raw[:, 19:].copy().view(np.int8).reshape(2, 16, 4) * q
    depth = 2. + (np.arange(8).reshape(2, 1, 4) + .5) / 8
    expected = np.clip(depth - (2. - rows[-1]['z']), -127*q, 127*q)
    assert np.abs(front - expected).max() <= q


def test_rotary_puncture_flag_preserves_cause_and_receipt(monkeypatch):
    """The tool flag names the nearest active surface. Puncture remains the injury mechanism."""
    from test_physics_grasp import goal

    states = []
    for revision in (1, 2):
        if revision == 1:
            monkeypatch.delenv('RESECTIONLAB_NATIVE_ROTARY_PUNCTURE', raising=False)
        else:
            monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY_PUNCTURE', '2')
        w, labels, bit = _backed_table(monkeypatch, 'cranial_drill', strength=1.e-6)
        goal(w, 'place', pose=cut.pose([16.5, 10.5, 16.], cut.DOWN))
        goal(w, 'activate')
        advance(w, (0., 0., -4.), 74)
        before = w.snapshot()
        for _ in range(4):
            w.tick()
        ledger = w.cutting.ledger()
        cut_bone, punctured = (ledger['removedByLabel'][i] for i in (1, 2))
        assert cut_bone > 0 and punctured > 0
        assert any(v & 4 for c, v in ledger['lacerated'].items() if labels.flat[c] == 2)
        blunt = punctured if revision == 1 else 0
        assert ledger['removedByFlag']['blunt'] == blunt
        assert ledger['removedByFlag']['rotaryCutter'] == cut_bone + punctured - blunt
        assert bit.get('rotaryPunctureRevision', 1) == revision
        assert 'rotaryPunctureRevision' not in bit or revision == 2
        saved = w.digest()
        states.append((ledger['removedByLabel'], ledger['lacerated'], w.grid.removed_by_label()))
        w.restore(before)
        for _ in range(4):
            w.tick()
        assert w.digest() == saved and w.cutting.ledger() == ledger
    assert states[0] == states[1]


@pytest.mark.parametrize('revision', [0, 3])
def test_invalid_rotary_puncture_revision_is_rejected(revision):
    bit = tool(1., rotaryRevision=3, rotaryPunctureRevision=revision)
    with pytest.raises((ValueError, RuntimeError), match='rotaryPunctureRevision'):
        start(specimen(bit, [(6., SYNTH)]), [0., 0., 2.])


def _epidural_edge(monkeypatch, revision, *, instrument='periosteal_elevator', slot='right', cap=3., inward=0., backing=False, covered=False, tools=(),
                   peel=2, air=False):
    """A straight exposed edge in a four mm plate, its 1 mm compliant layer bonded underneath."""
    from test_physics_grasp import device
    from test_physics_gravity import MATERIAL
    from types import SimpleNamespace

    monkeypatch.setenv('RESECTIONLAB_NATIVE_PEEL', str(peel))
    monkeypatch.setenv('RESECTIONLAB_NATIVE_EPIDURAL_PLANE', str(revision))
    bit = device(instrument, couplingForceCapN=cap, couplingStiffnessNPerMm=2.)
    labels = np.zeros((30, 22, 24), np.uint16)
    labels[10:, :, 10:14] = 1
    if covered:
        labels[:, :, 10:14] = 1
    labels[:, :, 9] = 2
    if backing:
        labels[10:, :, 8] = 3
    regions = [dict(id=1, material='bone', densityKgPerM3=1920., **cut.params('bone', interfaceClass=2.)),
               dict(id=2, material='dura', densityKgPerM3=1050.,
                    **cut.params('dura', interfaceClass=3., peelNPerMm2=.05))]
    if backing:
        regions.append(dict(id=3, material='support'))
    soft = dict(regions=pw.layer_regions(SimpleNamespace(scene=SimpleNamespace(regions=regions))))
    # Local Z points along +X, across the lip. The paddle width runs along Y.
    q = Rotation.from_matrix([[0., 0., 1.], [1., 0., 0.], [0., 1., 0.]]).as_quat()
    hands = cut.hands(**{slot: (instrument, [7., 10., 11. if air else 9.5 - inward], q)})
    scene = native.Scene(labels, np.eye(4), regions, [bit, *tools], MATERIAL, soft, [0., 0., 0.])
    w = native.World(scene, hands)
    w.tick()
    cut.steer(w, slot, [4., 0., 0.])
    return w, labels, slot, bit


def _edge_rows(w, labels, slot, steps):
    rows = []
    for _ in range(steps):
        w.tick()
        h = w.cutting.hand(slot)
        c = w.contact.hand(slot)
        released = sum(w.soft.tie_released('dura', int(np.ravel_multi_index((i,j,9), labels.shape)))
                       for i in range(10, 20) for j in range(6, 15))
        rows.append((c['position'][0], np.linalg.norm(c['forceN']), np.linalg.norm(c['softForceN']),
                     h['workTotalNmm'], h['areaTotalMm2'], released, h['removedSubSamples']))
    return np.array(rows)


@pytest.mark.parametrize('slot', ['left', 'right'])
def test_bonded_margin_opens_by_work_without_soft_sample_loss(monkeypatch, slot):
    w, labels, slot, device = _epidural_edge(monkeypatch, 2, slot=slot)
    a = _edge_rows(w, labels, slot, 25)
    saved = w.snapshot()
    b = _edge_rows(w, labels, slot, 30)
    rows = np.concatenate([a,b])
    assert not w.grid.removed_by_label() and not w.cutting.ledger()['removedByLabel']
    assert device['bondReleaseRevision'] == 2
    assert rows[:, 2].max() > 0. and rows[-1, 5] > 0
    assert rows[-1, 3] == pytest.approx(.05 * rows[-1, 4])
    assert rows[-1, 4] + 1.e-8 >= rows[-1, 5]
    end = w.digest()
    w.restore(saved)
    np.testing.assert_array_equal(_edge_rows(w, labels, slot, 30), b)
    assert w.digest() == end


@pytest.mark.parametrize('params', [dict(covered=True), dict(cap=.01)])
def test_bond_release_needs_an_open_edge_and_enough_force(monkeypatch, params):
    w, labels, slot, _ = _epidural_edge(monkeypatch, 2, **params)
    rows = _edge_rows(w, labels, slot, 55)
    # A paddle inserted in the layer under an intact plate can still tear
    # tissue and break ties by strain. It earns no edge work for doing so.
    assert rows[-1, 3] == rows[-1, 4] == 0.
    if 'cap' in params:
        assert not rows[:, 5].any() and not w.grid.removed_by_label()


def test_bond_release_does_not_protect_the_membrane_from_excessive_load(monkeypatch):
    w, labels, slot, _ = _epidural_edge(monkeypatch, 2, inward=.35)
    rows = _edge_rows(w, labels, slot, 55)
    assert rows[:, 2].max() > 0.
    assert w.grid.removed_by_label().get(2, 0) > 0
    assert any(v & 8 for c, v in w.cutting.ledger()['lacerated'].items() if labels.flat[c] == 2)


def test_original_blunt_edge_keeps_the_sample_opening(monkeypatch):
    w, labels, slot, tool = _epidural_edge(monkeypatch, 1)
    assert 'bondReleaseRevision' not in tool
    _edge_rows(w, labels, slot, 55)
    assert w.grid.removed_by_label().get(2, 0) > 0


def _margin_pass(monkeypatch, tool, preparation, observe=None):
    """Native pose commands in a straight, initially gapless edge fixture. X increases under the plate."""
    import json
    from test_physics_grasp import goal

    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY', '3')
    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROTARY_CONTACT', '2')
    monkeypatch.setenv('RESECTIONLAB_NATIVE_ROUTER_SHOE', '2')
    monkeypatch.setenv('RESECTIONLAB_NATIVE_SHOE_LEAD', '2')
    if tool == 'craniotome':
        guard = _long_router()
        assert guard['shoeLeadRevision'] == 2
    else:
        guard = pw.bone_punch_input()
        assert guard['fk948bCatalogueWidthMm'] == 1. and guard['fk948bCatalogueOpeningMm'] == 8.
    w, labels, slot, _ = _epidural_edge(monkeypatch, 2, tools=[guard], peel=3, air=True,
                                        cap=10. if preparation == 'wide' else 3.)
    region = w.soft.region_input('dura')
    assert region['peelStiffnessNPerMm3'] == pytest.approx(6.4)
    assert region['peelEnergyNPerMm'] == pytest.approx(.05)
    assert json.loads(region['provenanceJson'])['peelOpeningRevision'] == 3
    if preparation in ('control-2', 'control-4'):
        # Explicit release-only controls. No removed material and no initial gap.
        width = int(preparation[-1])
        w.soft.release_ties('dura', (9.5 + width / 2, 10., 9.), (width / 2, 3.25, .125))
    elif preparation in ('short', 'wide'):
        wide = preparation == 'wide'
        q = Rotation.from_matrix([[0., 0., 1.], [1., 0., 0.], [0., 1., 0.]]).as_quat()
        cut.move(w, slot, [7., 10., 9.5 if wide else 9.75], speed=2.5, q=q)
        for _ in range(37):
            w.tick()
        cut.steer(w, slot, [4., 0., -1.5 if wide else 0.])
        rows = _edge_rows(w, labels, slot, 50 if wide else 70)
        assert rows[-1, 5] >= (25 if wide else 3)
        if not wide:
            assert rows[-1, 3] == pytest.approx(.15) and rows[-1, 4] == pytest.approx(3.)
        cut.steer(w, slot, [-8., 0., 0.])
        for _ in range(55 if wide else 40):
            w.tick()
    else:
        assert preparation == 'intact'
    assert not w.grid.removed_by_label() and not w.cutting.ledger()['lacerated']

    goal(w, 'withdraw', distanceMm=1.)
    for _ in range(12):
        if not w.hands()[1]['inserted']:
            break
        w.tick()
    assert not w.hands()[1]['inserted']
    goal(w, 'exchange', instrument=tool)
    q = Rotation.from_matrix(np.diag([-1., 1., -1.])).as_quat() if tool == 'craniotome' else cut.DOWN
    goal(w, 'place', pose=cut.pose([6., 10., 12.], q))
    assert w.hands()[1]['instrument'] == tool and w.hands()[1]['inserted']
    cut.move(w, slot, [6., 10., 9.5], speed=3., q=q)
    for _ in range(50):
        w.tick()
    assert not w.cutting.ledger()['lacerated']
    cut.steer(w, slot, [3., 0., 0.])
    rows = _edge_rows(w, labels, slot, 66)
    # Measure the admitted pose, including any change in angle. Only the
    # part of the round nose below the physical inner face can project.
    hand = w.contact.hand(slot)
    # This same assembly is sent as assembliesV1 and drives the viewer's guard-foot.
    parts = w.tool_shape(slot)['parts']
    foot = next(p for p in parts if p['form'] == 'guard-foot')
    if tool == 'craniotome':
        flute = next(p for p in parts if p['form'] == 'side-cutter')
        assert foot['radius'] - foot['b0'][0] - flute['radius'] == pytest.approx(.25)
    toe = hand['position'] + Rotation.from_quat(hand['quaternion']).apply(foot['b0'])
    radius = foot['radius']
    offset = max(0., toe[2] - 9.5)
    under = 0. if offset >= radius else max(0., toe[0] - 9.5 + np.sqrt(radius**2 - offset**2))
    assert not w.grid.removed_by_label()
    injuries = w.cutting.ledger()['lacerated']
    assert all(labels.flat[cell] == 2 and cause == 256 for cell, cause in injuries.items())
    if observe:
        observe(w)
    return rows[:, 2].max(), under, len(injuries), rows[-1, 5] - rows[0, 5]


@pytest.mark.parametrize('preparation,peak,overloads', [
    ('intact', 4.396, 2), ('short', 3.183, 2), ('control-2', 1.617, 1), ('control-4', 1.085, 0),
    ('wide', .666, 0),
])
def test_projecting_shoe_load_on_a_bonded_margin(monkeypatch, preparation, peak, overloads):
    load, under, injured, released = _margin_pass(monkeypatch, 'craniotome', preparation)
    assert load == pytest.approx(peak, abs=.02)
    assert under > .25 and injured == overloads
    if preparation == 'intact':
        assert released > 0  # a loaded foot can itself break a tie


@pytest.mark.parametrize('preparation,overlap', [
    ('intact', .144), ('short', .356), ('control-2', 1.197), ('control-4', 1.197), ('wide', 1.198),
])
def test_punch_on_a_bonded_margin(monkeypatch, preparation, overlap):
    _, under, injured, _ = _margin_pass(monkeypatch, 'bone_punch', preparation)
    assert under == pytest.approx(overlap, abs=.02)
    assert injured == 0


def test_peel_opening_revision_leaves_the_other_layer_unchanged(monkeypatch):
    from types import SimpleNamespace

    engine = SimpleNamespace(scene=SimpleNamespace(regions=[
        dict(id=1, material='bone'), dict(id=2, material='dura'), dict(id=3, material='soft_tissue')]))
    monkeypatch.setenv('RESECTIONLAB_NATIVE_PEEL', '2')
    before = {r['name']: r for r in pw.layer_regions(engine)}
    monkeypatch.setenv('RESECTIONLAB_NATIVE_PEEL', '3')
    after = {r['name']: r for r in pw.layer_regions(engine)}
    assert before['scalp'] == after['scalp']
    assert before['dura']['peelStiffnessNPerMm3'] * 64 == after['dura']['peelStiffnessNPerMm3']
