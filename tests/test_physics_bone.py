"""P4a. Numerical checks use synthetic coupons. The held-out experiment requires explicit opt-in."""
import json
import math
import os
import re
import sys
import threading
import time
from pathlib import Path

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


@pytest.mark.parametrize('radius,feed,rpm', [(1.25, 3., 60000), (1.25, 6., 60000), (1.25, 3., 30000), (2., 3., 60000)])
def test_full_engagement_and_work(radius, feed, rpm):
    w, rows = plunge(feed, radius, spindleRpm=rpm)
    r = rows[-1]
    expected = 500 * radius * feed / (rpm/60)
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


def test_source_and_native_tick():
    source = (cut.ROOT / 'src/resectionlab/physics/rotary.cpp').read_text()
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


def test_calibration_reproduction():
    # Approximate centres read from Ein-Afshar Fig. 3, nearest 5 N except 138.
    from scipy.optimize import least_squares
    chip = np.tile(np.arange(.5, 3.1, .5) / 30, 2)
    radius = np.repeat([1.25, 1.6], 6)
    measured = np.array([190, 200, 230, 265, 275, 320, 55, 75, 138, 210, 215, 245])
    fit = least_squares(lambda x: 2*radius*.05*x[0]*(chip/.05)**x[1] - measured, [1000., .5])
    coeff = cut.params('bone')
    assert fit.x == pytest.approx([coeff['feedCoefficientMPa'], coeff['chipExponent']], rel=5e-6)
    energy = (2*PI*np.array([41.2, 24.2])/(110./np.array([1000, 1500])) + [20.07, 12.34])/(PI*1.25**2)
    assert energy.mean()/1000 == pytest.approx(coeff['specificCuttingEnergyJPerMm3'], rel=1e-5)
    print('D2 calibration RMS N', np.mean(fit.fun**2)**.5)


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


@pytest.mark.skipif(os.getenv('RESECTIONLAB_P4A_D1') != '1', reason='one frozen held-out evaluation')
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
