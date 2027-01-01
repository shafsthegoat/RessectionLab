#!/usr/bin/env python3
"""One real pen session that can be replayed: launch it, check its camera frames, and score it.

    .venv/bin/python -m scripts.pen_session start [--blade 1] [--trial]
    .venv/bin/python -m scripts.pen_session delay [--camera NAME]
    .venv/bin/python -m scripts.pen_session score RUN

Private paths come from testcases/pen-session.json (ignored): store, package, model, calibration.
``start`` opens the visible app on the intact start with the Rehearse profile and the declared blade
balance. Camera frames and the native recording go to the store. The tracker's small files stay on
this machine until it has stopped, because a stalled disk must never delay the pen.
"""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / 'testcases/pen-session.json'
GREY_MB_PER_S = 70          # a noisy 1080p60 picture, with its colour film and the native recording
REST_TICKS = 20             # half a second without load ends a contact
RISE_MM = 9                 # desk mm above where the contact began: the pen is clear, 3 mm on the patient at 3:1
LIFT_S = 1.


def settings(file=SETTINGS):
    if not file.is_file():
        raise SystemExit(f'Write {file} with store, package, model and calibration')
    found = {k: Path(v).expanduser() for k, v in json.loads(file.read_text()).items()}
    for name in ('package', 'model', 'calibration'):
        if not found[name].exists():
            raise SystemExit(f'Missing {name}: {found[name]}')
    return found


def room(store, minutes):
    """The real drive, not a folder left behind by one that is not connected."""
    mount = next(p for p in (store, *store.parents) if p.is_mount())
    if mount == Path('/'):
        raise SystemExit(f'The recording drive is not connected: {store}')
    free, need = shutil.disk_usage(mount).free / 1e9, minutes * 60 * GREY_MB_PER_S / 1e3
    if free < need:
        raise SystemExit(f'{minutes} minutes need up to {need:.0f} GB and {mount} has {free:.0f} GB free')
    return free, need


def commands(found, run, local, blade, sockets):
    tracker = [str(ROOT / 'tracker/.venv/bin/rl-tracker'), '--sockets', str(sockets), '--output', str(local),
               '--model', str(found['model']), '--steering-revision', '2', '--measurements', str(local / 'camera.jsonl'),
               '--record-frames', str(run / 'frames'), '--record-at-start']
    desktop = [str(ROOT / 'desktop/node_modules/.bin/electron'), str(ROOT / 'desktop/electron/measure-hands.cjs'),
               '--case', str(found['package']), '--hands', '--profile', 'rehearse', '--steering-2',
               '--hand-sources', str(sockets), '--measure-dir', str(run / 'live')]
    env = {k: v for k, v in os.environ.items() if not k.startswith(('ELECTRON_RUN_AS_NODE', 'RESECTIONLAB_', 'RESSECTIONLAB_'))}
    env.update(RESECTIONLAB_NATIVE_EDGE_BALANCE=str(blade), RESSECTIONLAB_SOURCE_SURFACE_DIRS=str(found['package'].parent),
               RESSECTIONLAB_REQUIRE_WARM_OPEN='1', VECLIB_MAXIMUM_THREADS='1')
    return tracker, desktop, env


def start(args, launch=commands):
    found = settings()
    minutes = 2 if args.trial else args.minutes
    free, need = room(found['store'], minutes)
    print(f'Recording up to {minutes} minutes: {need:.0f} GB needed, {free:.0f} GB free.', flush=True)
    name = time.strftime('%Y%m%dT%H%M%S') + f'-blade{args.blade}' + ('-trial' if args.trial else '')
    run, local = found['store'] / name, ROOT / 'testcases/outputs/pen-sessions' / name
    run.mkdir(parents=True)
    (run / 'frames').mkdir()
    local.mkdir(parents=True)
    shutil.copytree(found['calibration'], local / 'calibration', ignore=shutil.ignore_patterns('._*'))
    # A UNIX socket path holds about 100 characters.
    sockets = Path('/tmp') / f'rl-pen-{os.getpid()}'
    tracker, desktop, env = launch(found, run, local, args.blade, sockets)
    git = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    (run / 'session.json').write_text(json.dumps(dict(
        schema='resectionlab.pen-session.v1', bladeBalance=args.blade, trial=args.trial, startedAt=time.time(),
        commit=git, tracker=tracker, desktop=desktop), indent=2) + '\n')
    with (local / 'tracker.log').open('w') as log:
        writer = subprocess.Popen(tracker, stdout=log, stderr=log, cwd=ROOT)
        try:
            code = subprocess.run(desktop, env=env, cwd=ROOT).returncode
        finally:
            writer.terminate()
            try:
                writer.wait(60)     # it still empties up to two seconds of frames
            except subprocess.TimeoutExpired:
                writer.kill()
    # New fits found at the desk are worth keeping for the next session.
    shutil.copytree(local / 'calibration', found['calibration'], dirs_exist_ok=True)
    shutil.copytree(local, run / 'tracker', dirs_exist_ok=True)
    shutil.rmtree(local)
    print(f'\nSaved in {run}\nYou can leave the desk.', flush=True)
    if code:
        print(f'The app ended with code {code}.')
    if args.trial:
        return 0 if frames(run) else 1
    return code


def delay(camera):
    """The tracking camera looks at this screen: see resectionlab_tracker.delay for what the number holds."""
    found = settings()
    room(found['store'], .1)
    if camera is None:
        listed = subprocess.run([ROOT / 'tracker/.venv/bin/rl-tracker', '--list-cameras'], capture_output=True, text=True, cwd=ROOT)
        names = [n for n in listed.stdout.splitlines() if n.strip()]
        others = [n for n in names if 'FaceTime' not in n]
        if len(others) != 1:
            raise SystemExit(f'Name the tracking camera with --camera. Connected: {names}')
        camera, = others
    out = found['store'] / (time.strftime('%Y%m%dT%H%M%S') + '-delay')
    return subprocess.run([ROOT / 'tracker/.venv/bin/python', '-m', 'resectionlab_tracker.delay', out, '--camera', camera],
                          cwd=ROOT).returncode


def frames(run):
    """Every row that the tracker sent, decided again from the recorded pictures."""
    same = True
    takes = [f.parent for f in sorted((run / 'frames').glob('*/events.jsonl'))]
    for take in takes:
        done = subprocess.run([ROOT / 'tracker/.venv/bin/python', '-m', 'resectionlab_tracker.frames', take],
                              capture_output=True, text=True, cwd=ROOT)
        (run / f'frames-{take.name}.json').write_text(done.stdout)
        same &= done.returncode == 0
        if not done.stdout:
            print(done.stderr[-800:])
            continue
        report = json.loads(done.stdout)
        gigabytes = sum(f.stat().st_size for f in take.iterdir()) / 1e9
        print(f"{take.name}: {report['frames']} frames, {gigabytes:.1f} GB, {report['lostFrames']} lost. "
              + ('The recorded pictures give exactly the same pen.' if report['identical'] else
                 f"NOT reproduced: {report['difference'] or 'the recording did not finish'}"), flush=True)
    if not takes:
        print('No camera recording was made. The pen was not verified, or Hands was off.')
    return same and bool(takes)


def spans(flags, rest=1):
    """Half-open runs of true values, joined across gaps shorter than ``rest``."""
    out = []
    for i in np.flatnonzero(flags):
        if out and i - out[-1][1] < rest:
            out[-1][1] = int(i) + 1
        else:
            out.append([int(i), int(i) + 1])
    return out


def contacts(ticks, slot):
    return spans([t[slot + 'ReactionN'] > 0 or t[slot + 'Removed'] > 0 for t in ticks], REST_TICKS)


def rise(samples, first, last):
    """When the pen came clear of a contact: back above the height at which the contact began, or None."""
    heights = [(tick, z) for tick, z in samples if first - 1 <= tick < last]
    if not heights:
        return None
    return next((tick for tick, z in heights if z >= heights[0][1] + RISE_MM), None)


def cuts(ticks, tools, samples, slot):
    """First and last tick in which the scalpel took tissue, for each contact, without its way out."""
    out = []
    for first, last in contacts(ticks, slot):
        lowest = min(((z, tick) for tick, z in samples if first <= tick < last), default=None)
        # Going down and along is the cut. From the last low point on, the blade is on its way out.
        end = last
        if lowest is not None:
            low = [tick for tick, z in samples if first <= tick < last and z < lowest[0] + RISE_MM / 3]
            end = min(last, low[-1] + 1)
        taken = [i for i in range(first, end) if ticks[i][slot + 'Removed'] > 0 and tools[i] == 'scalpel']
        if taken:
            out.append((taken[0], taken[-1] + 1))
    return out


def lifts(samples, ticks, slot, rate):
    """Each contact that the pen rose out of. It failed if the tool still bore load a second later."""
    out = []
    for first, last in contacts(ticks, slot):
        raised = rise(samples, first, last)
        if raised is not None:
            held = (last - raised) / rate
            out.append(dict(tick=int(raised), heldSeconds=held, failed=bool(held > LIFT_S)))
        elif last < len(ticks):
            out.append(dict(tick=int(last), heldSeconds=0., failed=False))
    return out


def joined(rows, log, ticks):
    """Tracker rows on the tick clock: (slot, tick, desk height).

    The engine log holds each accepted row's sequence, so it gives the offset of the two clocks (the fastest
    delivery). The offset also places the rows that the engine refused, which a blocked lift consists of.
    """
    applied = {(c['goal']['slot'], int(c['goal']['parameters']['poseSampleSeq'])): r for r, _, c in log
               if 'poseSampleSeq' in c.get('goal', {}).get('parameters', {})}
    ends = np.array([t['endWall'] * 1000. for t in ticks])
    delays = [ends[min(applied[key], len(ends) - 1)] - row['epochMs'] for row in rows
              if (key := (row['slot'], row['seq'])) in applied]
    if not delays:
        return []
    offset = min(delays)
    return [(row['slot'], int(np.searchsorted(ends, row['epochMs'] + offset)), row['position'][2])
            for row in rows if row['kind'] != 'end']


def disagreement(state, tick, ticks, hand, before, removed, slot):
    """Why the word on the pen card was wrong for this engine tick, or None."""
    row = ticks[tick - 1]
    behind = row['behindTicks'] >= 4
    if state == 'Withdrawn':
        return 'shown withdrawn, tool inserted' if hand['inserted'] else None
    if not hand['inserted']:
        return 'tool withdrawn, not shown' if state != 'Waiting' else None
    if (state == 'Delayed') != behind:
        return 'delay not shown' if behind else 'shown delayed, engine on time'
    if state == 'Cutting' and not removed[max(0, tick - 8):tick].any():
        return 'shown cutting, nothing removed'
    if state not in ('Cutting', 'Delayed', 'Tracking lost') and removed[tick - 1]:
        return 'removal not shown'
    if state == 'Held by tissue' and not (hand.get('contact') or row[slot + 'ReactionN'] > 0):
        return 'shown held, no contact'
    moved = math.dist(hand['position'], before['position']) > 1e-5
    if state == 'Still' and moved or state in ('Following', 'Moving') and not moved:
        return 'motion shown wrongly'
    return None


def words(display, episode, ticks, poses, removed):
    """Compare the card beside every completed frame with the engine tick that the frame drew."""
    total, wrong, longest, run = 0, Counter(), 0., {}
    for line in display:
        for row in line.get('frames', ()):
            if row[0] != episode or len(row) < 6 or not row[5] or not 1 <= row[1] <= len(ticks):
                continue
            for slot, state in row[5].items():
                total += 1
                hand, before = poses[row[1]][slot], poses[row[1] - 1][slot]
                reason = disagreement(state, row[1], ticks, hand, before, removed[slot], slot)
                if reason is None:
                    run.pop(slot, None)
                    continue
                wrong[reason] += 1
                longest = max(longest, row[3] - run.setdefault(slot, row[3]))
    return dict(frames=total, disagreed=sum(wrong.values()), byReason=dict(wrong), longestMs=longest) if total else None


def worst(ticks, rate, seconds=10):
    from scripts import native_session_budget as budget
    from scripts.realtime_report import costs
    size = min(len(ticks), int(seconds * rate))
    total = np.convolve([t['tickMs'] for t in ticks], np.ones(size), 'valid')
    at = int(total.argmax())
    rows = ticks[at:at + size]
    return dict(firstTick=at + 1, lastTick=at + size, tickP50Ms=budget.rank([t['tickMs'] for t in rows], .5),
                tickP95Ms=budget.rank([t['tickMs'] for t in rows], .95), worstTickMs=max(t['tickMs'] for t in rows),
                peakBehind=int(max(t['behindTicks'] for t in rows)), families=costs(rows)['meanMs'])


def score(folder, rows, display, inputs):
    """One finished native recording. Replays it exactly, and states nothing if the replay differs."""
    from scripts import native_session_budget as budget
    from scripts.native_tick_trace import replay_once
    from scripts.realtime_strokes import inventory, opening
    from scripts.sandbox_material_ledger import read_recording
    folder, meta, scene = read_recording(folder)
    ticks = json.loads((folder / 'hands-families.json').read_text())['ticks']
    rate = meta['rateHz']
    if len(ticks) != meta['revision'] or any(t['revision'] != i for i, t in enumerate(ticks, 1)):
        raise ValueError('Incomplete tick history')
    poses = []

    def watch(world, revision, _):
        poses.append({h['slot']: {k: h.get(k) for k in ('position', 'inserted', 'instrument', 'contact')} for h in world.hands()})
        return False

    _, digest, expected, _ = replay_once(folder, workers=6, detail=False, observe=watch)
    if digest != expected or len(poses) != len(ticks) + 1:
        raise ValueError('The session did not replay to its recorded digest')
    samples = joined(rows, meta['log'], ticks)
    pen = {slot: [s[1:] for s in samples if s[0] == slot] for slot in ('left', 'right')}
    found = [(slot, *c) for slot in pen for c in cuts(ticks, [p[slot]['instrument'] for p in poses[1:]], pen[slot], slot)]
    edges = {e for _, a, b in found for e in (a, b)}
    states = {}
    if edges:
        def keep(world, revision, _):
            if revision in edges:
                states[revision] = inventory(world.snapshot())
            return revision >= max(edges)
        replay_once(folder, workers=6, detail=False, observe=keep)
    lines = []
    for slot, a, b in sorted(found, key=lambda c: c[1]):
        path = np.array([p[slot]['position'] for p in poses[a:b + 1]])
        along = path[np.linalg.norm(path - path[0], axis=1).argmax()] - path[0]
        length = float(np.linalg.norm(along))
        line = dict(slot=slot, firstTick=a + 1, lastTick=b, lengthMm=length, seconds=(b - a) / rate,
                    removedSamples=int(sum(t[slot + 'Removed'] for t in ticks[a:b])),
                    tickP95Ms=budget.rank([t['tickMs'] for t in ticks[a:b]], .95),
                    peakBehind=int(max(t['behindTicks'] for t in ticks[a:b])))
        if length >= 3:
            unit = along / length
            aside = path - path[0] - np.outer((path - path[0]) @ unit, unit)
            cut = opening(states[a], states[b], scene[0].shape, scene[1], path[0], unit, length=length)
            line.update(connected=cut['connected'], pieces=cut['components'],
                        bentMm=float(np.linalg.norm(aside, axis=1).max()))
        lines.append(line)
    rises = [dict(r, slot=slot) for slot in pen for r in lifts(pen[slot], ticks, slot, rate)]
    stuck = spans([t['behindTicks'] >= 4 and (t['leftReactionN'] > 0 or t['rightReactionN'] > 0) for t in ticks])
    removed = {s: np.array([t[s + 'Removed'] > 0 for t in ticks]) for s in ('left', 'right')}
    refused = Counter(i.get('evidence') or 'no reason given' for i in inputs
                      if i['episode'] == meta['episodeId'] and i['classification'] == 'refused')
    measured = [c for c in lines if 'connected' in c]
    cutting = sum(c['seconds'] for c in lines)
    peak = int(max(t['behindTicks'] for t in ticks))
    blocked = spans([t['admissionBlocked'] > 0 for t in ticks])
    return dict(
        episodeId=meta['episodeId'], replayDigest=digest, seconds=len(ticks) / rate, cuttingSeconds=cutting,
        cuts=lines, connectedCuts=sum(c['connected'] for c in measured), measuredCuts=len(measured),
        lifts=rises, failedLifts=sum(r['failed'] for r in rises) if samples else None,
        refusedBehind=meta['inputAdmission']['refusedBehind'], refusals=dict(refused),
        lockouts=[dict(firstTick=a + 1, seconds=(b - a) / rate) for a, b in blocked],
        longestLoadedBehindSeconds=max(((b - a) / rate for a, b in stuck), default=0.), peakBehind=peak,
        peakReactionN=max(max(t['leftReactionN'], t['rightReactionN']) for t in ticks),
        tickP95Ms=budget.rank([t['tickMs'] for t in ticks], .95), worstTenSeconds=worst(ticks, rate),
        shownState=words(display, meta['episodeId'], ticks, poses, removed),
        gate=dict(noLockout=not blocked, noFailedLift=bool(samples) and not any(r['failed'] for r in rises),
                  backlogAtMostFour=peak <= 4, fiveMinutes=len(ticks) / rate >= 300))


def read_lines(files):
    return [json.loads(line) for f in files for line in f.open(encoding='utf8') if line.strip()]


def report(run):
    live = run / 'live'
    rows = read_lines(f for f in sorted((run / 'tracker/recordings').glob('*.wire')) if not f.name.startswith('._'))
    trace = live / 'session-trace.json'
    inputs = json.loads(trace.read_text()).get('inputs', []) if trace.is_file() else []
    display = read_lines([live / 'display.jsonl'])
    same = frames(run)
    results = [score(f.parent, rows, display, inputs) for f in sorted((live / 'native').glob('*/recording.json'))]
    out = dict(schema='resectionlab.pen-session-score.v1', session=json.loads((run / 'session.json').read_text()),
               framesReproduced=same, episodes=results)
    (run / 'score.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    for r in results:
        show(r)
    print(run / 'score.json')
    return 0 if results else 1


def show(r):
    shown = r['shownState']
    print(f"""
{r['seconds']:.0f} s in the head, {r['cuttingSeconds']:.0f} s of it cutting
  cuts connected along their line   {r['connectedCuts']} of {r['measuredCuts']}
  failed lifts                      {'unknown, no pen recording' if r['failedLifts'] is None else f"{r['failedLifts']} of {len(r['lifts'])}"}
  lockouts                          {len(r['lockouts'])}
  refusals                          {r['refusals'] or 'none'}
  loaded with the engine behind     {r['longestLoadedBehindSeconds']:.2f} s at most
  most ticks behind                 {r['peakBehind']}
  tick p95                          {r['tickP95Ms']:.1f} ms, worst ten seconds {r['worstTenSeconds']['tickP95Ms']:.1f} ms
  card disagreed with the engine    {f"{shown['disagreed']} of {shown['frames']} frames, {shown['longestMs']:.0f} ms at most: {shown['byReason']}" if shown else 'not recorded'}""")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    jobs = parser.add_subparsers(dest='job', required=True)
    one = jobs.add_parser('start', help='open the tracker and the app, and record everything')
    one.add_argument('--blade', type=int, choices=(1, 2), default=2, help='blade balance: 2 as Rehearse uses it, 1 the original')
    one.add_argument('--trial', action='store_true', help='a short take, checked at once')
    one.add_argument('--minutes', type=float, default=15, help='length to reserve space for')
    lag = jobs.add_parser('delay', help='three 20 s trials of screen to camera delay')
    lag.add_argument('--camera')
    two = jobs.add_parser('score', help='score a finished session folder')
    two.add_argument('run', type=Path)
    args = parser.parse_args()
    sys.exit(start(args) if args.job == 'start' else delay(args.camera) if args.job == 'delay' else report(args.run.resolve()))
