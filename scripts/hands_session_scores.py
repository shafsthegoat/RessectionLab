#!/usr/bin/env python3
"""Score one trusted local native Hands recording on the simulation clock.

    .venv/bin/python scripts/hands_session_scores.py TAKE_DIR --out scores.json

TAKE_DIR contains recording.json, scene.pkl, baseline.bin and final.bin. No camera,
page, or drawn frame data enter the measurements. A null measurement is unknown.
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sandbox_material_ledger as material
from sandbox_take_scores import LESION, MOVING_MM_PER_S, SLOTS, fluid_of
from resectionlab import physics_world


class HandScores:
    """Streaming counterpart of sandbox_take_scores.motion and force_measures."""

    def __init__(self, hands, rate, contact):
        self.previous = {h['slot']: h for h in hands}
        self.rate = rate
        self.ticks = 0
        self.distance = dict.fromkeys(SLOTS, 0.)
        self.idle = dict.fromkeys(SLOTS, 0)
        self.peak = dict.fromkeys(SLOTS, 0.)
        self.total = dict.fromkeys(SLOTS, 0.)
        self.has_force = dict.fromkeys(SLOTS, contact)

    def sample(self, hands):
        current = {h['slot']: h for h in hands}
        for slot in SLOTS:
            old, hand = self.previous[slot], current[slot]
            same = old['inserted'] and hand['inserted'] and old['instrument'] == hand['instrument']
            step = math.dist(old['position'], hand['position']) if same else 0.
            self.distance[slot] += step
            self.idle[slot] += step * self.rate <= MOVING_MM_PER_S
            # Native reactionN is the grip vector. The scalar POSE reaction is tissueReactionN.
            force = hand.get('tissueReactionN')
            if force is None or hand.get('contact') is None or not math.isfinite(force) or force < 0:
                self.has_force[slot] = False
            elif hand['contact']:
                self.peak[slot] = max(self.peak[slot], force)
                self.total[slot] += force
        self.previous = current
        self.ticks += 1

    def report(self):
        out = {}
        for slot in SLOTS:
            measured = self.has_force[slot] and self.ticks
            out[slot] = dict(tipPathMm=self.distance[slot], idleSeconds=self.idle[slot] / self.rate,
                             peakReactionN=self.peak[slot] if measured else None,
                             sumReactionN=self.total[slot] if measured else None,
                             reactionImpulseNs=self.total[slot] / self.rate if measured else None)
        return out


def blood_loss(first, last):
    """The vessel model has no diffuse bleeding. Keep a zero ledger change distinct from absent evidence."""
    if first['bledMm3'] is None or last['bledMm3'] is None:
        return dict(modelledBloodLossMm3=None, vesselLedgerDeltaMm3=None, reason='No fluid model')
    delta = last['bledMm3'] - first['bledMm3']
    if delta < 0:
        raise ValueError('cumulative vessel bleeding decreased')
    observed = delta > 0 or first['wounds'] or last['wounds']
    return dict(modelledBloodLossMm3=delta if observed else None, vesselLedgerDeltaMm3=delta,
                vesselSegments=last['segments'], woundsAtEnd=last['wounds'],
                reason='Vessel wounds only' if observed else 'No vessel wound opened. Tissue oozing is unmodelled.')


def inventory(world, inputs):
    if world.grid is None:
        return None
    labels, affine, table = inputs[:3]
    geometry = material.Geometry(labels, affine, [e['id'] for e in table if e['material'] == 'bone'])
    density = np.zeros(int(labels.max()) + 1)
    for entry in table:
        if entry['id'] < len(density):
            density[entry['id']] = entry.get('densityKgPerM3') or 0
    return material.Ledger(world, geometry, density, {})


def removal(first, last, original, table, unit):
    """Use the same net losses as the take ledger, retaining unobserved exits separately."""
    result = dict(tumourRemovedPercent=None, tumourRemovedMm3=None, unintendedRemovalProxyMm3=None)
    if first is None or last is None:
        return dict(result, reason='No material grid')
    if first['issues'] or last['issues']:
        return dict(result, reason='Material inventory did not reconcile', issues=first['issues'] + last['issues'])
    labels = {e['id']: e for e in table}
    present = set(map(int, np.flatnonzero(original))) - {0}
    if present - labels.keys():
        return dict(result, reason='Unidentified starting material')
    tumour = sorted(i for i in present if labels[i]['material'] == 'tumor' or
                    any(term in labels[i].get('name', '').lower() for term in LESION))
    gone, unseen = material.collateral_net_loss(first, last, unit, ())
    result.update(tumourLabels=tumour, byLabel=[
        dict(id=i, name=labels[i].get('name'), material=labels[i]['material'], removedMm3=gone[i],
             clearedWithoutObservedExitMm3=unseen[i],
             unresolvedAtStartMm3=first['rows'][material.UNRESOLVED, i] * unit,
             unresolvedAtEndMm3=last['rows'][material.UNRESOLVED, i] * unit)
        for i in sorted(present)])
    if not tumour:
        return dict(result, reason='No identified starting tumour')
    volume = float(original[tumour].sum() * unit)
    result['startingTumourMm3'] = volume
    if all(gone[i] is not None for i in tumour):
        lost = sum(gone[i] for i in tumour)
        result.update(tumourRemovedMm3=lost, tumourRemovedPercent=100. * lost / volume)
    other = present - set(tumour)
    if all(gone[i] is not None for i in other):
        result['unintendedRemovalProxyMm3'] = sum(gone[i] for i in other)
    return result


def controls(world, log, tick, end):
    for _, seq, command in log:
        name = command['command']
        if name == 'setGoal':
            world.set_goal(command['goal'], seq)
        elif name == 'cancelGoal':
            world.cancel_goal(command['slot'], seq, command.get('reason', ''))
        elif name == 'reset':
            raise ValueError('a reset requires separate takes for scoring')
        elif name == 'stop' and tick != end:
            raise ValueError('stop before the final revision')
        elif name not in ('start', 'stop', 'pause', 'resume'):
            raise ValueError(f'unsupported recorded control {name}')


def score(recording):
    folder, meta, inputs = material.read_recording(Path(recording))
    if meta['schema'] != 'resectionlab.native-recording.v1':
        raise ValueError('a completed native recording is required')
    native = physics_world.module()
    if native is None:
        raise ValueError(f'native world unavailable: {physics_world.unavailable_reason()}')
    scene = native.Scene(*inputs)
    if scene.digest != meta['sceneDigest']:
        raise ValueError('scene digest mismatch')
    rate, end = float(meta['rateHz']), meta['revision']
    world = native.World(scene, meta['hands'], rate)
    final = (folder / 'final.bin').read_bytes()
    rigid_version = material.families(final).get('rigid', (0,))[0]
    world.restore((folder / 'baseline.bin').read_bytes(),
                  omitted_rigid=rigid_version if rigid_version in (4, 5, 6, 7) else 0)
    if world.soft is not None:
        world.soft.set_parameters({'workers': 4})
    hands = world.hands()
    stats = HandScores(hands, rate, world.contact is not None)
    fluid = fluid_of(world)
    ledger = inventory(world, inputs)
    first = ledger.score(world, 0, hands) if ledger else None
    # Iterate the resident command log once, including commands at the final boundary.
    groups = itertools.groupby(meta['log'], key=lambda row: row[0])
    at, commands = next(groups, (None, ()))
    for tick in range(end + 1):
        if tick == at:
            controls(world, commands, tick, end)
            at, commands = next(groups, (None, ()))
        if tick == end:
            break
        result = world.tick()
        hands = world.hands()
        stats.sample(hands)
        if ledger:
            # Aspiration attribution needs each tick. Rigid body locations need only
            # the final full publication for the closing inventory.
            rows = ()
            if tick + 1 == end:
                publication = native.Publication()
                world.publish(publication, end, True)
                rows = publication.take()
            ledger.update(world, result, rows, hands)
    if at is not None:
        raise ValueError('recorded control out of order or beyond final revision')
    digest = world.digest()
    if digest != meta['finalDigest']:
        raise ValueError(f'final digest mismatch: replay {digest}, recording {meta["finalDigest"]}')
    last = ledger.score(world, end, hands) if ledger else None
    unit = abs(float(np.linalg.det(np.asarray(inputs[1])[:3, :3]))) / 64
    return dict(schema='resectionlab.hands-session-scores.v1', episodeId=meta['episodeId'],
                sceneDigest=scene.digest, recordedDigest=meta['finalDigest'], replayDigest=digest,
                digestMatches=True, finalBytesMatch=world.snapshot() == final,
                ticks=end, rateHz=rate, simulatedSeconds=end / rate, hands=stats.report(),
                blood=blood_loss(fluid, fluid_of(world)),
                removal=removal(first, last, ledger.original if ledger else None, inputs[2], unit),
                definitions=dict(
                    time='Native simulation time. Paused wall time is excluded.',
                    tipPathMm='Actual RAS+ tip steps with the same inserted tool at both ends.',
                    idleSeconds=f'Tip speed at most {MOVING_MM_PER_S:g} mm/s, including parked and stationary holds.',
                    reaction='Contact tissueReactionN after each tick. Sum of samples in N, impulse in N s.',
                    removal='Net volume extracted, aspirated or cleared since baseline, by starting scene label. '
                            'Unresolved volumes include cleared samples with no observed exit.',
                    unintendedRemovalProxyMm3='All non-tumour loss, including access tissue. Operator intent is unknown.',
                    missing='Null means unavailable. These are simulator measures.'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('recording', type=Path)
    parser.add_argument('--out', type=Path, required=True, help='output JSON file')
    args = parser.parse_args(argv)
    try:
        report = score(args.recording)
        data = json.dumps(report, indent=2, allow_nan=False, default=material.json_default)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(data + '\n')
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        parser.exit(1, f'{exc}\n')
    print(f'{args.out} ({report["ticks"]} ticks, final digest matched)')


if __name__ == '__main__':
    main()
