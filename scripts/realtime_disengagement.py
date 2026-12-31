"""Exercise the real admission and mailbox on a trusted local H1 hold.

The offline runner exposes an observation clock. Give that clock a fixed
debt, with no sleeps, load generator, edits to a snapshot, or delays in
production. Compare reaction on each tick with the untouched continuation.
"""
import argparse
import json
import math
from pathlib import Path
import pickle
from types import SimpleNamespace

import numpy as np

from resectionlab import physics_world, simulation_profile
from resectionlab.physics_episode import NativeEpisodeRunner
from scripts.native_tick_trace import replay_once


def loaded_boundary(directory):
    meter = directory / 'meter'
    record = json.loads((meter / 'hand-stream.json').read_text())
    phases = {p['name']: p['seq'] for p in record['phases']}
    folder, = [f for f in (meter / 'native').glob('*-surgical-*') if f.is_dir()]
    meta = json.loads((folder / 'recording.json').read_text())
    # Take a point one second after the last changed sample. No cancel,
    # pressure or other intervention may be in flight on that boundary.
    samples = [(r, c['goal']['parameters']['poseSampleSeq']) for r, _, c in meta['log']
               if 'poseSampleSeq' in c.get('goal', {}).get('parameters', {})]
    last = max((r for r, s in samples if s < phases['gap']), default=None)
    lift = min((r for r, s in samples if s >= phases['lift1']), default=None)
    if last is None or lift is None:
        raise ValueError('Missing H1 move or lift. Check the socket replies before testing disengagement.')
    boundary = last + int(meta['rateHz'])
    if boundary >= lift or any(boundary <= r < lift for r, _, _ in meta['log']):
        raise ValueError('No uninterrupted stationary hold in this H1 take')
    ticks = json.loads((folder / 'hands-families.json').read_text())['ticks'][last:lift]
    held = [t for t in ticks if t['rightReactionN'] > 0.]
    if not held or len(held) != len(ticks):
        raise ValueError('No sustained reaction during the stationary hold')
    _, digest, _, snapshot = replay_once(folder, workers=6, detail=False, observe=lambda w, r, t: r == boundary)
    with (folder / 'scene.pkl').open('rb') as stream:
        scene = simulation_profile.replay_scene(physics_world.module(), pickle.load(stream), meta)
    return (scene, meta['hands'], meta['rateHz'], snapshot), dict(
        episodeId=meta['episodeId'], boundary=boundary, digest=digest, startTick=last+1, endTick=lift,
        loadedTicks=len(held), loadedSeconds=len(held)/meta['rateHz'],
        minN=min(t['rightReactionN'] for t in held), maxN=max(t['rightReactionN'] for t in held),
        meanTickMs=math.fsum(t['tickMs'] for t in held)/len(held),
        tickP95Ms=sorted(t['tickMs'] for t in held)[math.ceil(.95*len(held))-1],
        peakDebt=max(t['behindTicks'] for t in held))


def trial(start, revision, debt, kind, control=None, pending=False):
    scene, hands, rate, snapshot = start
    profile = simulation_profile.resolve(environ={'RESECTIONLAB_NATIVE_INPUT_ADMISSION': str(revision)})
    runner = physics_world.module().Runner(scene, hands, rate, real_time=False, snapshot=snapshot, input_admission=revision)
    # A restored world needs one tick to republish transient forces.
    runner.step()
    frame = runner.frame()
    hand = frame['hands'][1]
    if hand['slot'] != 'right' or not hand['inserted'] or hand['tissueReactionN'] <= 0:
        raise ValueError('Expected the loaded right scalpel')
    wall = (runner.revision + debt) / rate
    owner = NativeEpisodeRunner('h1-hold', profile=profile)
    owner._epoch_start = 0.
    owner._runner = SimpleNamespace(input_status=lambda: runner.input_status(wall), rate_hz=rate,
                                    input_admission_revision=runner.input_admission_revision, post=runner.post)
    owner._publication = SimpleNamespace(frame=frame)
    status = owner._runner.input_status()
    if owner._admission()['inputAdmissionRevision'] != revision or status['behindTicks'] != debt:
        raise ValueError('Check admission and reference-path overrides')
    if pending:
        runner.post(dict(command='setGoal', goal=dict(kind='steer', slot='left',
                    velocityMmPerSecond=[0., .5, 0.])), input_wall=wall-1./rate)
    seq = None
    if kind == 'stop':
        seq = owner.post('stopEpisode')
    elif kind == 'cancel':
        seq = owner.post('cancelGoal', slot='right', inputEpochMs=wall*1000.)
    elif kind != 'control':
        goal = dict(kind=kind, slot='right')
        if kind in ('lift', 'lift10'):
            away = np.subtract(hand['reactionN'], hand['contactForceN'])
            away /= np.linalg.norm(away)
            # A single short tracked increment need not clear a deeply loaded
            # spring. Also measure a complete 10 mm move at the same speed
            # and along the same direction, without expiring it as a sample.
            distance = 1 if kind == 'lift' else 10
            goal.update(kind='move', pose=dict(position=(hand['commandPosition'] + distance*away).tolist(),
                        quaternion=hand['commandQuaternion']), speedMmPerSecond=15., angularDegPerSecond=30.)
            if kind == 'lift':
                goal.update(parameters=dict(poseSampleRevision=2, poseSampleAxes=1, poseSampleSeq=1))
        seq = owner.post('setGoal', goal=goal, inputEpochMs=wall*1000.)
    refused = [p['reason'] for i, op, p, _ in owner._pymail if op == 'refuse' and i == seq]
    issued = {n for n, s in owner._seqmap.items() if s == seq}
    start_revision = runner.revision
    forces = []
    outcomes = []
    for _ in range(debt+12):
        ran = runner.step()
        frame = runner.frame()
        for row in frame['outcomes']:
            if row['inputSeq'] in issued:
                outcomes.append({k: row.get(k) for k in ('status', 'reasonCode', 'operation')})
        if not ran:
            break
        forces.append(frame['hands'][1]['tissueReactionN'])
    if control is None:
        return forces
    log = [(r-start_revision, c['command']) for r, i, c in runner.command_log() if i in issued]
    last_loaded = max((i for i, f in enumerate(forces, 1) if f >= 1e-6), default=0)
    # An applied control and a force reduction are different facts. Stop
    # has no subsequent tick. An inactive blade has no powered state to end.
    return dict(kind=kind, revision=revision, debt=debt, oppositeQueued=pending, accepted=not refused,
                refused=refused, appliedAfterTicks=min((r for r, _ in log), default=None),
                observations=len(forces), initialN=hand['tissueReactionN'], firstN=forces[0] if forces else None,
                peakN=max(forces, default=None), finalN=forces[-1] if forces else None,
                firstLowerTick=next((i for i, (v, ref) in enumerate(zip(forces, control), 1) if v < ref-1e-6), None),
                firstClearTick=next((i for i, v in enumerate(forces, 1) if v < 1e-6), None),
                stayedClearTick=last_loaded+1 if last_loaded < len(forces) else None,
                outcomes=outcomes[:2], log=log)


def measure(path, revisions, debt):
    start, hold = loaded_boundary(path)
    control = {pending: trial(start, revisions[0], debt, 'control', pending=pending)
               for pending in (False, True)}
    rows = [trial(start, rev, debt, kind, control[pending], pending)
            for rev in revisions for pending in (False, True)
            for kind in ('lift', 'lift10', 'release', 'deactivate', 'withdraw', 'cancel', 'stop')]
    return dict(hold=hold, controlN=control, trials=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--debt', type=int, default=80)
    parser.add_argument('--revisions', type=int, nargs='+', default=[2, 5])
    args = parser.parse_args()
    if args.debt < 40:
        parser.error('Use at least 40 ticks of debt')
    print(json.dumps(measure(args.run, args.revisions, args.debt), indent=2, allow_nan=False))
