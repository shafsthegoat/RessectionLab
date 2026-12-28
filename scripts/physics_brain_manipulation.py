"""Three synthetic native contact probes for the brain-law comparison, in mm, N and seconds.

Only the initial coupons and basal clamps are prescribed. Every tool moves through
the usual grip and contact goals. No patient data or operating policy is used.
Run with --out <fresh directory> [--case retract|twist|spread] [--scale .5|1|2].
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import physics_reference as ref

from test_physics_contact import DOWN, hands, pose
from test_physics_grasp import jaws, paddle

pw = ref.physics_world
LINEAR = 'linear-corotational'
MODES = ('retract', 'twist', 'spread')


def fixture(mode, law, scale, offset=0., solver=1, *, tongue_half_width=2):
    """24 × 20 × 14 cortex, cavity 8 × 12 × 8 or incision 2 × 10 × 8.
    Twist defaults to a 4 × 4 × 12 tongue on a 4 mm thick base. All have 2 mm elements.
    """
    native = ref.native()
    labels = np.zeros((28, 24, 24), np.uint16)
    tissue = labels[2:26, 2:22, 2:]
    tissue[:, :, :14] = 1
    y = 10. + offset
    if mode == 'twist':
        tissue[:, :, 4:] = 0
        tissue[10:14, 10-tongue_half_width:10+tongue_half_width, 4:16] = 1
        tool = jaws(gripForceCapN=1., gripStiffnessNPerMm=.1)
        tool['toolShape']['defaultAperture'] = 5.
        start = {'right': [12., y, 14.]}
        marks = [[11., 10., 15.75], [13., 10., 15.75]]
    else:
        tool = paddle(5.)
        if mode == 'retract':
            tissue[8:16, 4:16, 6:] = 0
            start = {'right': [15.46, y, 10.]}
            edges = [7.875, 16.125]
        else:
            tissue[10:12, 5:15, 6:] = 0
            for part in tool['toolShape']['parts']:
                part['radius'] = .375
            start = {'left': [10.375, y, 10.], 'right': [11.625, y, 10.]}
            edges = [9.875, 12.125]
        marks = [[x, 10., 12.] for x in edges]
    affine = np.eye(4)
    affine[:3, 3] = -1.5
    entries = [dict(id=1, name='Cerebral cortex', material='soft_tissue', gripFriction=.5, densityKgPerM3=1040.)]
    from resectionlab.surgical_tissue_mechanics_v4 import _LAW
    region = dict(name='brain', labels=[1], youngPa=[_LAW['youngsModulusPa']['grey']],
                  poissonRatio=_LAW['poissonRatio'], prony=_LAW['prony'], cellsPerElement=2,
                  tensileTearStrain=_LAW['tensileTearStrain'])
    if law != LINEAR:
        region = pw.ogden_brain(region, entries, brain_law=law)
    region['youngPa'] = [e * scale for e in region['youngPa']]
    scene = native.Scene(labels, affine, entries, [tool], ref.EMPTY_GRID, dict(regions=[region], solverRevision=solver))
    world = native.World(scene, hands(**{slot: (tool['id'], p) for slot, p in start.items()}), 40.)
    world.grasp.set_grip_revision(3)
    # Keep the fixed bed in the soft family after a split. The head-sized
    # default far field is larger than the entire coupon (64 samples/mm³).
    world.attach.set_parameters(dict(separationRevision=4, supportRevision=4, farSamples=20000))
    world.contact.set_parameters({'autoRegion': False})
    world.soft.declare('brain', [12., 10., 8.], [13., 11., 9.])
    world.soft.set_dirichlet('brain', 1, (12., 10., 0.), (13., 11., .001), (0., 0., 0.))
    return world, start, np.array(marks)


def probe(mode, law, scale=1., *, speed=5., offset=0., turn=45., travel=None, force_mn=None, solver=1):
    world, start, marks = fixture(mode, law, scale, offset, solver)
    twist = mode == 'twist'
    distance = (2. if mode == 'spread' else 5.) if travel is None else travel
    if force_mn is not None:
        # Limit a blade to the 8 mm wall or the 10/12 mm bank. Do not drive
        # the tool out the far side of the coupon to manufacture a reading.
        distance = 5. if twist else 7.
    rows = []
    split = False

    def tick(phase):
        nonlocal split
        step, ms = world.tick_timed()
        report = world.soft.report('brain')
        nodes = world.soft.nodes('brain')
        moving = nodes['rest'][np.linalg.norm(nodes['u'], axis=1) >= .5]
        reach = 0.
        if len(moving):
            reach = min_distances(moving, list(start.values())).max()
        u = world.soft.displacement_at('brain', marks)
        delta = marks[1] + u[1] - marks[0] - u[0]
        # The soft interpolator cannot follow a marker onto a detached body.
        # Measure tongue lift and rotation only up to the first parting tick.
        gone = split and twist
        row = dict(tick=len(rows)+1, phase=phase, softMs=ms['soft'], tickMs=ms['tickMs'],
                   converged=report['converged'], fallback=report['fallback'], residual=report['residual'],
                   elements=report['elements'], openingMm=None if gone else u[:, 2].mean() if twist else u[1, 0]-u[0, 0],
                   tissueRollDeg=np.degrees(np.arctan2(delta[1], delta[0])) if twist and not gone else None,
                   reachMm=reach, movingNodes=len(moving), maxUMm=report['maxDisplacementMm'],
                   gripTears=world.grasp.tears, parted=world.attach.report()['parted'],
                   solver={k: report[k] for k in ('coldRestarts', 'newtonResiduals', 'invalidTrials', 'backtracks',
                           'rotationIterations', 'activeContacts', 'heldNodes', 'fixedDofs',
                           'topologyChanged', 'totalIterations', 'splitElements')},
                   finalImbalanceN=(report['newtonResiduals'] or [None])[-1],
                   removed=world.grid.removed_sub_samples, ends=step['holdEnds'],
                   outcomes=[(r['status'], r.get('reasonCode')) for r in step['outcomes']])
        for slot, p in start.items():
            c, g = world.contact.hand(slot), world.grasp.hand(slot)
            diff = Rotation.from_quat(c['quaternion']) * Rotation.from_quat(DOWN).inv()
            row[slot] = dict(position=c['position'], rollDeg=np.degrees(diff.as_rotvec()[2]),
                             travelMm=(c['position'][2]-p[2] if twist else
                                       (c['position'][0]-p[0]) * (-1 if slot == 'left' else 1)),
                             softN=np.linalg.norm(c['softForceN']), gripN=np.linalg.norm(g['reactionN']),
                             momentNmm=np.linalg.norm(g['momentNmm']), strain=g['tensileStrain'],
                             samples=g['samples'], holding=g['holding'], body=g['body'], toolContact=c['tool'])
        split |= row['parted'] > 0
        rows.append(row)

    if twist:
        world.set_goal(dict(kind='grasp', slot='right', parameters={'jawOpeningMm': 0.}))
    for _ in range(12 if twist else 2):
        tick('settle')
    duration = max(.025, distance / speed)

    def move(slot, stroke):
        to = np.array(start[slot])
        to[2 if twist else 0] += (-stroke if slot == 'left' else stroke)
        q = DOWN
        if twist:
            q = (Rotation.from_euler('z', turn, degrees=True) * Rotation.from_quat(q)).as_quat()
        world.set_goal(dict(kind='move', slot=slot, pose=pose(to, q), speedMmPerSecond=speed,
                            angularDegPerSecond=abs(turn)/duration if twist and turn else 45.))

    if force_mn is None:
        for slot in start:
            move(slot, distance)
        for _ in range(round(40*duration)):
            tick('move')
        for _ in range(8):
            tick('hold')
    else:
        # External load controller, one per hand. Feedback is the resultant
        # reported by the instrument. Loss of the load path ends the probe.
        stroke = dict.fromkeys(start, 0.)
        for _ in range(96):
            for hand in world.hands():
                slot = hand['slot']
                if slot not in start:
                    continue
                load = (np.linalg.norm(hand['reactionN']) if twist else hand['softReactionN']) * 1000.
                fraction = np.clip((force_mn - load) / (.2 * force_mn), -1., 1.)
                stroke[slot] = np.clip(stroke[slot] + speed/40 * fraction, 0., distance)
                move(slot, stroke[slot])
            tick('servo')
            if split or not rows[-1]['converged']:
                break
    if twist:
        world.set_goal(dict(kind='release', slot='right'))
    else:
        for slot, p in start.items():
            world.set_goal(dict(kind='move', slot=slot, pose=pose(p), speedMmPerSecond=speed))
    for _ in range(round(40*duration)+8):
        tick('unload')
    return dict(mode=mode, law=law, solverRevision=solver, scale=scale, speed=speed, offset=offset, turn=turn, start=start,
                detachments=world.attach.detachments(), targetMm=distance, forceMn=force_mn, marks=marks.tolist(), digest=world.digest(), rows=rows)


def min_distances(points, starts):
    return np.linalg.norm(points[:, None, :]-np.array(starts)[None, :, :], axis=-1).min(axis=1)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--case', choices=MODES)
    p.add_argument('--scale', type=float, choices=(.5, 1., 2.))
    p.add_argument('--law', choices=(LINEAR, pw.OGDEN_ELASTIC))
    p.add_argument('--force-mn', type=int, choices=(50, 100, 200), help='close the loop on each hand reaction')
    p.add_argument('--solver', type=int, choices=(1, 5, 6), default=1)
    args = p.parse_args()
    if args.solver in (5, 6) and args.law != pw.OGDEN_ELASTIC:
        p.error(f'solver {args.solver} requires --law ogden-elastic-1')
    args.out.mkdir(parents=True, exist_ok=False)
    for mode in ([args.case] if args.case else MODES):
        for law in ([args.law] if args.law else [LINEAR, pw.OGDEN_ELASTIC]):
            for scale in ([args.scale] if args.scale else [.5, 1., 2.]):
                record = probe(mode, law, scale, force_mn=args.force_mn, solver=args.solver)
                path = args.out / f'{mode}-{law}-{scale:g}.json'
                path.write_text(json.dumps(record, default=float))
                print(path, record['digest'], flush=True)


if __name__ == '__main__':
    main()
