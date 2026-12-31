"""Reopen the two G19 fixtures or a saved practice locally, without replaying a plan.

The December 28 v3e2 field is an intact package plus the fixed opening used by
the December 29 check. Its recipe is evaluated only on that exact package.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from resectionlab import physics_episode, physics_world, simulation_profile, surgical_start_edits
from resectionlab.desktop_bridge import BridgeSession, _Request

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / 'testcases/outputs'
PACKAGES = {
    'dec13': OUTPUTS / 'sandbox-20261213/world/ptnt9458-corridor-1/cusa-standoff.ressectionlab',
    'v3e2': OUTPUTS / 'fullcase-20261228/A2/ctl/testcases/outputs/v3e2/start/intact-start.ressectionlab',
}
FINGERPRINTS = {
    'dec13': '1857d41384e7f53ccdff176b29a6359f32cb0c081a15d17302d86d8251e447d8',
    'v3e2': '565975666d94479deea4007b0c467df9dbff5d2ce7a1997d6646acbba1f69af2',
}
SURFACES = 'operative-source-surfaces.npz'


ELECTRON = ROOT / 'desktop/node_modules/.bin/electron'
DRIVER = ROOT / 'desktop/electron/verify-live-practice.cjs'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check_package(name, package):
    if not package.is_file():
        raise ValueError(f'Missing local {name} package at {package}. Supply the prepared .ressectionlab file with --package.')
    if name in FINGERPRINTS and digest(package) != FINGERPRINTS[name]:
        raise ValueError(f'Package fingerprint does not match the registered {name} start. Check the prepared package.')


def v3e2_opening(scene):
    """Rebuild A2/22-app-v3e2 edits-open, 217 scalp tiles, bone and membrane windows, RAS+ mm."""
    centre = np.array([18.187863167292257, 5.198580693630987, 105.91595209617267])
    basis = np.array([[.7507757793008091, .660557135466163, 2.7755575615628914e-17],
                      [-.6281502472637126, .7139427705592734, -.3093751561271291],
                      [-.20435996691573355, .23227137393765498, .9509400679176971]])
    labels, affine = np.asarray(scene.labels), np.asarray(scene.affine, float)
    soft = {int(r['id']): r['name'].lower() for r in scene.regions if r['material'] == 'soft_tissue'}
    cover = [k for k, name in soft.items() if any(word in name for word in
                                                ('scalp', 'subcut', 'areolar', 'pericran', 'other head'))]
    ijk = np.argwhere(np.isin(labels, list(soft)))
    points = (ijk @ affine[:3, :3].T + affine[:3, 3] - centre) @ basis.T
    field = (abs(points[:, 0]) < 32) & (points[:, 1] > -29) & (points[:, 1] < 45)
    x, y, z = points[field].T
    external = np.isin(labels[tuple(ijk[field].T)], cover)
    boxes = []

    def add(material, low, high):
        boxes.append(dict(kind='box', centre=(centre + (np.add(low, high) / 2) @ basis).tolist(),
                          axes=basis.tolist(), half=(np.subtract(high, low) / 2).tolist(), classes=[material]))

    def tile(u, v, width, height):
        # Leave a 1.5 mm guard above the highest internal cell even on a sloping tile.
        near = (x >= u - .9) & (x < u + width + .9) & (y >= v - .9) & (y < v + height + .9)
        scalp = z[near & external & (z > -30)]
        if not scalp.size:
            return
        floor = scalp.min() - 4.
        inside = z[near & ~external]
        if inside.size and floor < inside.max() + 1.5:
            floor = inside.max() + 1.5
            if scalp.min() < floor + .9 and width > 1.6:
                for i in (0, width / 2):
                    for j in (0, height / 2):
                        tile(u + i, v + j, width / 2, height / 2)
                return
        add('soft_tissue', (u - .05, v - .05, floor), (u + width + .05, v + height + .05, scalp.max() + 3))

    for u in range(-30, 30, 6):
        for v in range(-27, 43, 7):
            tile(u, v, 6., 7.)
    add('bone', (-20, -17, -25), (20, 33, 25))
    add('membrane', (-13, -13, -25), (13, 6, 25))
    if len(boxes) != 219:
        raise ValueError('The registered v3e2 exposure could not be reproduced')
    return boxes


def flags(name, scene):
    common = dict(GRIP=3, SEPARATION=4, INPUT_ADMISSION=5)
    if name == 'dec13':
        settings = dict(common, SUPPORT=5, MOVED_BODIES=3, PROJECTION=4)
    elif name == 'v3e2':
        # F10 as recorded. The original storage paths are deliberately omitted.
        settings = dict(common, APERTURE=2, BLADE=3, BLADE_HOLD=2, BLADE_STROKE=5, BONE_PUNCH=1,
                        BONE_SURFACE=2, BRING_PATH=2, BURR_FACE=2, CLOSING_EDGE=3, COUPLING=1,
                        CUP_RELEASE=2, CUP_SEAT=3, EDGE_BALANCE=2, EPIDURAL_PLANE=2, FAILURE=10,
                        HAND_ROLL=2, INDENTATION=2, PEEL=3, POINTER=2, PROJECTION=5, ROTARY=3,
                        ROTARY_CONTACT=2, ROTARY_PUNCTURE=2, ROTARY_UNLOAD=2, ROUTER_SHOE=2,
                        SCALP_LAW=3, SCRAPE=3, SHOE_LEAD=2, STAY=4, STEER_RELEASE=4, SUPPORT=6,
                        START_EDITS=json.dumps(v3e2_opening(scene), separators=(',', ':')))
    else:
        settings = {}
    result = {simulation_profile.NATIVE + k: str(v) for k, v in settings.items()}
    if name == 'v3e2':
        result['RESECTIONLAB_REFERENCE_PATHS'] = 'bring-first-contact-stop,bring-first-contact-skin'
    return result


def reopen(package):
    """Use the same saved branch and state as the hidden app, without writing to the package."""
    with TemporaryDirectory() as scratch:
        session = BridgeSession(Path(scratch))
        try:
            def call(method, **args):
                return session.execute(method, args, _Request('prepared'), lambda *a, **kw: None)
            identity = call('loadCase', path=str(package.resolve()))['caseHash']
            call('surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected')
            return identity, session.surgical_sessions[identity][1].fork()
        finally:
            session.close()


def open_field(name, package, instrument='cusa'):
    return prepared_start(name, package, instrument)[:5]


def prepared_start(name, package, instrument='cusa'):
    """Build a diagnostic copy with the requested solid on the right. No motion, ticks or writes."""
    check_package(name, package)
    identity, engine = reopen(package)
    options = flags(name, engine.scene)
    profile = simulation_profile.resolve('research', environ=options)
    native = physics_world.module()
    if native is None:
        raise ValueError('Build the native module first with python -m resectionlab.build_physics_native')
    with profile.activate():
        engine.tools = physics_world.instrument_table(engine)
        if instrument not in engine.tools:
            raise ValueError(f'Unknown instrument {instrument}')
        inputs = physics_world.scene_inputs(engine)
        scene = native.Scene(*inputs, profile.scene_input())
        hands = physics_world.hands_from_engine(engine)
        if hands['right']['instrument'] != instrument:
            hands['right'].update(instrument=instrument, parameters={}, active=False)
        owned = physics_world.moved_body_cells(engine)
        moved = physics_episode._moved_bodies(engine)
        declared = surgical_start_edits.declared(engine)
        ties = (engine.scene.properties.get('surfaceEstimateV1') or {}).get('vesselTies') if profile.native('SUPPORT') == '6' else None
        rate = float(engine.state['worldClockV2']['rateHz'])
        initial, count = physics_episode._edited_start(native, scene, hands, rate, owned, moved, ties,
                                                       declared and (engine.scene.regions, declared[1]))
        world = native.World(scene, hands, rate)
        if initial is not None:
            world.restore(initial)
    from resectionlab.surface_agreement import RetainedGrid
    grid = RetainedGrid.read(world.grid, *inputs[:3], owned, moved)
    info = dict(start=name, sha256=digest(package), caseHash=identity, stateId=engine.state_id,
                nativeEdits=count, instrument=instrument, scene=scene.digest, frame='RAS+ mm')
    return grid, scene, world, options, info, engine


def hidden_access(stage, package, assets, size, flags, path, options):
    """Run the actual desktop with isolated settings and scratch, without showing its window."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(('RESECTIONLAB_', 'RESSECTIONLAB_', 'ELECTRON_RUN_AS_NODE'))}
    env.update(flags, RESECTIONLAB_SANDBOX_START=str(package), RESSECTIONLAB_SOURCE_SURFACE_DIRS=str(assets),
               RESSECTIONLAB_REQUIRE_WARM_OPEN='1', RESSECTIONLAB_REHEARSAL_TIMING='1',
               RESSECTIONLAB_STATE_STREAM='1', RESSECTIONLAB_EPISODE_LATENCY='1')
    app = path / 'app'
    with TemporaryDirectory(prefix='rl-hidden-') as scratch, (path / 'hidden.log').open('x') as log:
        run = subprocess.run([ELECTRON, DRIVER, package, app, '--sandbox', '--stepping', 'r3-40', '--size', size,
                              '--scratch', scratch, '--field-display', 'assisted', '--access-check', stage,
                              '--access-options', '@' + str(options)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    if run.returncode:
        raise ValueError(f'Hidden app exited {run.returncode}. See {log.name}')
    return json.loads((app / 'live.json').read_text())
