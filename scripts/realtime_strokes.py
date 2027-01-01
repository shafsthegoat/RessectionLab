"""Check face-connected native removal on trusted local Hands recordings.

Run with python -m scripts.realtime_strokes. The clock comparison varies
delivery, never a law. Only the deliberately late run suspends its own
newly spawned test process. It never signals the desktop or a user process.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
import multiprocessing
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from types import SimpleNamespace

import numpy as np
from scipy import ndimage

from resectionlab import physics_world, simulation_profile
from resectionlab.physics_episode import NativeEpisodeRunner
from scripts import native_session_budget as budget
from scripts.native_tick_trace import replay_once
from scripts.realtime_report import scalp_budget
from scripts.sandbox_material_ledger import BITS, SUB, families, grid_inventory, read_recording


def inventory(snapshot):
    rows, counts, _ = grid_inventory(families(snapshot)['materialGrid'])
    return {int(r['cell']): int(r['mask']) for r in rows}, counts


def opening(before, after, shape, affine, origin, along, *, across=None, length=10., half=1.):
    """Score newly missing samples only. Bridges left between holes must fail."""
    old, n0 = before
    new, n1 = after
    if not old.keys() <= new.keys():
        raise ValueError('Material edits disappeared. Do not cross a reset.')
    prior = np.array([old.get(c, 2**64-1) for c in new], dtype=np.uint64)
    current = np.fromiter(new.values(), dtype=np.uint64)
    if np.any(current & ~prior):
        raise ValueError('Replaced material in the measured interval')
    indices, bits = np.nonzero((prior & ~current)[:, None] & BITS)
    changes = {k: v-n0.get(k, 0) for k, v in n1.items() if v != n0.get(k)}
    if len(indices) != sum(n1.values())-sum(n0.values()):
        raise ValueError('Sub-sample count does not match the native ledger')
    if not len(indices):
        placement = {} if across is None else dict(stripBins=[0]*20, onPath=False)
        return dict(removed=0, byLabel=changes, main=0, components=0, bins=[0]*20, connected=False, **placement)
    voxels = np.array(np.unravel_index(np.array(list(new))[indices], shape)).T + SUB[bits]
    ijk = np.rint(4*(voxels-voxels.min(axis=0))).astype(int)
    dims = ijk.max(axis=0)+1
    if math.prod(dims) > 64_000_000:
        raise ValueError('Unexpected extent for a local stroke')
    missing = np.zeros(dims, dtype=bool)
    missing[tuple(ijk.T)] = True
    components, n = ndimage.label(missing)
    ids = components[tuple(ijk.T)]
    largest = np.bincount(ids).argmax()
    ras = voxels @ np.asarray(affine)[:3, :3].T + np.asarray(affine)[:3, 3]
    along = np.asarray(along)
    if not math.isclose(float(np.linalg.norm(along)), 1., abs_tol=1e-6):
        raise ValueError('Expected a unit RAS vector')
    delta = ras[ids == largest]-origin
    x = delta @ along
    edges = np.linspace(0., length, max(2, round(2*length)+1))
    bins, _ = np.histogram(x, bins=edges)
    placement = {}
    if across is not None:
        # The lines are spaced 2 mm apart, and those of a second ten run
        # half-way between them. A parallel cut on a neighbouring line also
        # spans every longitudinal bin. Check the same component between
        # the two half-way planes.
        if (not math.isclose(float(np.linalg.norm(across)), 1., abs_tol=1e-6)
                or abs(float(along @ across)) > 1e-6):
            raise ValueError('Expected a perpendicular unit RAS vector')
        offset = np.abs(delta @ across)
        strip, _ = np.histogram(x[offset < half], bins=edges)
        placement = dict(stripBins=strip.tolist(), onPath=bool(strip.min() > 0))
    return dict(removed=len(indices), byLabel=changes, main=len(x), components=int(n), bins=bins.tolist(),
                firstMm=float(min(x)), lastMm=float(max(x)), connected=bool(bins.min() > 0), **placement)


def machine():
    load = os.getloadavg()[0] if hasattr(os, 'getloadavg') else None
    swap = None
    if sys.platform == 'darwin':
        text = subprocess.check_output(['/usr/sbin/sysctl', '-n', 'vm.swapusage'], text=True)
        hit = re.search(r'used\s*=\s*([\d.]+)M', text)
        if hit:
            swap = float(hit.group(1))
    return dict(load=load, swapMiB=swap, quiet=load is not None and load <= 4 and swap is not None and swap <= 2048)


def moves(meta):
    """Keep the recorded post-placement targets and intervals before scheduling, including gaps."""
    requests = [(r, row['goal']) for r, seq, row in meta['log']
                if seq > 0 and row.get('goal', {}).get('kind') == 'move']
    if not requests or any(g['slot'] != 'right' or g['parameters'].get('steeringRevision') != 2 for _, g in requests):
        raise ValueError('Expected a tracked Pen A draw with steering revision 2')
    at = requests[0][0]
    return at, [(r-at, g) for r, g in requests]


def expirations(log):
    """A later cancellation cannot undo motion already made by a sample."""
    posted = {seq: r for r, seq, c in log if seq > 0 and c.get('goal', {}).get('kind') == 'move'}
    ages = []
    for revision, seq, row in log:
        if row.get('reason') != 'POSE_SAMPLE_EXPIRED':
            continue
        # Runner uses -1-inputSeq for system-generated live expiry controls.
        if -1-seq not in posted or posted[-1-seq] > revision:
            raise ValueError('Expiry does not identify a recorded move')
        ages.append(revision-posted[-1-seq])
    return dict(moves=len(posted), beforeFirstTick=ages.count(0), afterStarting=len(ages)-ages.count(0))


def verify(snapshot, scene, meta, runner, final):
    """Reapply the actual mailbox decisions, including recorded expiration and cancellation."""
    log = defaultdict(list)
    for r, seq, item in runner.command_log():
        log[r].append((seq, item))
    world = physics_world.module().World(scene, meta['hands'], meta['rateHz'])
    world.restore(snapshot)
    for tick in range(runner.revision+1):
        for seq, item in log[tick]:
            if item['command'] == 'setGoal':
                world.set_goal(item['goal'], seq)
            elif item['command'] == 'cancelGoal':
                world.cancel_goal(item['slot'], seq, item.get('reason', ''))
            elif item['command'] != 'stop':
                raise ValueError('Unexpected control in stroke')
        if tick < runner.revision:
            world.tick()
    if final != world.snapshot():
        raise ValueError('Applied stroke did not replay to its exact final state')
    return world.digest()


def run_clock(path, mode, stall=None):
    folder, meta, inputs = read_recording(path / 'native')
    native = physics_world.module()
    scene = simulation_profile.replay_scene(native, inputs, meta)
    rate = meta['rateHz']
    stroke = json.loads((path / 'slice.json').read_text())
    first, requests = moves(meta)
    _, digest, _, snapshot = replay_once(folder, workers=6, detail=False, observe=lambda w, r, _: r == first)
    rt = mode != 'unpaced'
    start = machine()
    admission = meta['inputAdmissionRevision']
    profile = (simulation_profile.recorded(meta['simulationProfile']) if 'simulationProfile' in meta
               else simulation_profile.resolve(environ={'RESECTIONLAB_NATIVE_INPUT_ADMISSION': str(admission)}))
    owner = NativeEpisodeRunner('scalp-clocks', real_time=rt, profile=profile)
    runner = native.Runner(scene, meta['hands'], rate, real_time=rt, snapshot=snapshot, prime=False,
                           measure_latency=True, input_admission=admission)
    results = []
    try:
        if runner.input_admission_revision != meta['inputAdmissionRevision']:
            raise ValueError('Select the recorded admission revision')
        owner._runner = runner
        owner._publication = SimpleNamespace(frame=runner.frame(), scene=scene)
        owner._epoch_start = time.time()-runner.stats()['wallSeconds']
        epoch = time.perf_counter()-runner.stats()['wallSeconds']
        if not owner._publication.frame['hands'][1]['inserted']:
            raise ValueError('Expected a mounted scalpel')
        release = 4  # 100 ms in air before the first request on both clocks

        def advance(tick):
            if not rt:
                if tick > runner.revision:
                    runner.step(tick-runner.revision)
            else:
                due = epoch+tick/rate
                remaining = due-time.perf_counter()
                if remaining > 0:
                    time.sleep(remaining)

        for i, (r, goal) in enumerate(requests):
            boundary = r+release
            advance(boundary)
            if stall is not None and i == len(requests)//2:
                stall.send('suspending')
                signal.raise_signal(signal.SIGSTOP)
            wall = boundary/rate
            if rt:
                target = (owner._epoch_start+wall)*1000
                status = runner.input_status()
            else:
                target = None
                status = runner.input_status(wall)
            owner._publication.frame = runner.frame()
            seq = owner.post('setGoal', goal=goal, **({'inputEpochMs': target} if rt else {}))
            results.append(dict(seq=seq, targetTick=boundary, revision=owner._publication.frame['revision'],
                                debt=status['behindTicks'], blocked=status['blocked'],
                                lateMs=(time.perf_counter()-epoch-wall)*1000 if rt else None))
        advance(release+requests[-1][0]+12)
        owner.post('cancelGoal', slot='right')
        advance(release+requests[-1][0]+24)
    finally:
        runner.stop()
    end = machine()
    final = runner.snapshot()
    stats = runner.stats()
    stats.pop('recentTickMs', None)
    hand = runner.frame()['hands'][1]
    opening_report = opening(inventory(snapshot), inventory(final), inputs[0].shape, inputs[1],
                             stroke['before']['position'], stroke['right'])
    expiry = expirations(runner.command_log())
    return dict(mode=mode, start=start, end=end, source=meta['episodeId'], digestAtStart=digest,
                stimulusSHA256=hashlib.sha256(json.dumps(requests, sort_keys=True).encode()).hexdigest(),
                ticks=runner.revision, stats=stats, admission=owner._admission(), expirations=expiry,
                peakInputDebt=max(r['debt'] for r in results), opening=opening_report, finalReactionN=hand['tissueReactionN'],
                replayDigest=verify(snapshot, scene, meta, runner, final), requests=results)


def _stalled(path, pipe):
    try:
        pipe.send(run_clock(path, 'backlog', pipe))
    finally:
        pipe.close()


def backlog(path):
    """Suspend only this verifier's isolated child, midway through the draw.

    The simulation and mailbox resume on their real, unshifted monotonic
    clocks. Requests retain the original times. Do not move deadlines or
    compensate for refusal, expiry, tip load or the resulting material loss.
    """
    if not hasattr(signal, 'SIGSTOP'):
        raise RuntimeError('The isolated backlog check needs a POSIX host')
    ctx = multiprocessing.get_context('spawn')
    receive, send = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_stalled, args=(path, send))
    child.start()
    send.close()
    try:
        if not receive.poll(120) or receive.recv() != 'suspending':
            raise RuntimeError('The isolated runner did not reach the draw')
        time.sleep(1.5)
        os.kill(child.pid, signal.SIGCONT)
        if not receive.poll(120):
            raise RuntimeError('The isolated runner did not finish')
        result = receive.recv()
        child.join(15)
        if child.exitcode != 0 or result['peakInputDebt'] < 40:
            raise RuntimeError('The real-time admission threshold was not exercised')
        return result
    finally:
        receive.close()
        if child.is_alive():
            child.kill()
            child.join()


def clocks(path):
    rows = [run_clock(path, mode) for mode in ('unpaced', 'paced')]
    rows.append(backlog(path))
    if len({(x['digestAtStart'], x['stimulusSHA256']) for x in rows}) != 1:
        raise ValueError('Clock comparison used different starting states or requests')
    return rows


def series(path):
    """Prove the ten or twenty openings independently from the material grid at each lift."""
    folder, meta, inputs = read_recording(path / 'native')
    record = json.loads((path / 'incisions.json').read_text())
    ticks = json.loads((folder / 'hands-families.json').read_text())['ticks']
    if len(ticks) != meta['revision'] or any(t['revision'] != i for i, t in enumerate(ticks, 1)):
        raise ValueError('Incomplete series tick history')
    goals = Counter(c.get('goal', {}).get('kind', c['command']) for _, _, c in meta['log'])
    if goals['reset'] or goals['place'] != 1 or goals['withdraw'] != 1:
        raise ValueError('Expected one placement, no reset and one withdrawal')
    start = record['start']['tick']
    stop = record['settled']['tick']
    points = {start, stop}
    intervals = []
    previous = start
    for i, stroke in enumerate(record['strokes']):
        first, last = stroke['phases']['approach']['tick'], stroke['end']['tick']
        if stroke['stroke'] != i or not 0 < previous <= first < last <= stop <= len(ticks):
            raise ValueError('Invalid or out of order stroke boundaries')
        intervals.append((previous, first, last, stroke))
        points.update((first, last))
        previous = last
    if not intervals:
        raise ValueError('No strokes recorded')
    states = {}

    def observe(world, revision, _):
        if revision in points:
            states[revision] = inventory(world.snapshot())
        return False

    _, digest, expected, snapshot = replay_once(folder, workers=6, detail=False, observe=observe)
    if digest != expected or snapshot != (folder / 'final.bin').read_bytes() or states.keys() != points:
        raise ValueError('Series did not replay exactly through every checkpoint')
    results = []
    for prior, first, last, stroke in intervals:
        cut = opening(states[first], states[last], inputs[0].shape, inputs[1], stroke['origin'], record['along'],
                      across=record['top'], half=1. if stroke['stroke'] < 10 else .5)
        at_end = ticks[last-1]
        clear = (stroke['lifted'] and at_end['rightInserted'] and at_end['rightReactionN'] == 0)
        transit = ticks[prior:first]
        clean = (states[prior] == states[first] and not any(
            t['rightRemoved'] or t['rightReactionN'] or not t['rightInserted'] for t in transit))
        # A tool's per-tick effects and the net grid change have different
        # scopes. Separation can also clear masks, including loose crumbs.
        # Keep these counts separate from the submitted action receipts.
        measured = ticks[first:last]
        results.append(dict(stroke=stroke['stroke']+1, firstTick=first+1, lastTick=last, opening=cut,
                            lifted=bool(clear), crossoverClear=clean, endErrorMm=stroke['errorMm'],
                            toolSamples=int(sum(t['rightRemoved'] for t in measured)),
                            receiptSamples=stroke['end']['removed']-stroke['phases']['approach']['removed'],
                            tickP95Ms=budget.rank([t['tickMs'] for t in measured], .95),
                            peakReactionN=max(t['rightReactionN'] for t in measured)))
    # The renderer and the runner have different monotonic clock origins.
    # Each span is measured entirely on its own clock.
    end = record['strokes'][-1]['end']
    active = ticks[start:end['tick']]
    times = [t['endWall']*1000 for t in active]
    hz = budget.sliding_rates(times, [(times[0], times[-1])])
    fps = budget.sliding_rates(record['fences'], [(record['start']['at'], end['at'])])
    p95 = budget.rank([t['tickMs'] for t in active], .95)
    peak = max(t['behindTicks'] for t in active)
    checks = scalp_budget(hz, p95, fps, peak)
    ended = record.get('end', {}).get('status') == 'ended'
    success = (len(results) in (10, 20) and states[stop] == states[previous] and ended
               and all(s['lifted'] and s['crossoverClear'] and s['toolSamples'] > 0 and
                       s['opening']['connected'] and s['opening']['onPath'] for s in results))
    return dict(episodeId=meta['episodeId'], replayDigest=digest, strokes=results, expirations=expirations(meta['log']),
                machine=record.get('machine'), size=record.get('size'),
                inputs=Counter(i['reply']['status'] for i in record['input']),
                tickP95Ms=p95, peakDebt=peak, ticksPerSecond=hz, completedFps=fps,
                ended=ended, complete=success, scalpBudget=checks, withinBudget=all(checks.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recording', type=Path, help='trusted local verify-hands --freehand-cut directory')
    parser.add_argument('--series', action='store_true', help='score the additional --ten-cuts or --twenty-cuts exercise')
    args = parser.parse_args()
    result = series(args.recording) if args.series else clocks(args.recording)
    print(json.dumps(result, indent=2, allow_nan=False))
    if args.series and not (result['complete'] and result['withinBudget']):
        raise SystemExit(1)
