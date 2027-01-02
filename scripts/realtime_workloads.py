"""Fixed hidden Sandbox workloads. Pass the private paths explicitly. One invocation runs one job."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
H1_PACKAGE = 'c4a03d573f936f1d10e0c1de382d988001e4c9b1db6efdb48ea93105f56e1343'
# The Dec 29 upright run used the Dec 13 start and Dec 22 placements.
P1_PACKAGE = '1857d41384e7f53ccdff176b29a6359f32cb0c081a15d17302d86d8251e447d8'
P1_PLACES = '35d1374506e8a028fbd84e76b2c206b1266a8aecc8112fac2c1f096acc945cec'


def fingerprint(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def launch(workload, package, output, size, places=None, extra=(), recut=False, replay=None):
    if not package.is_file():
        raise ValueError(f'Missing {workload} start: {package}')
    flags = dict(RESSECTIONLAB_SOURCE_SURFACE_DIRS=str(package.parent),
                 RESSECTIONLAB_REQUIRE_WARM_OPEN='1', RESSECTIONLAB_REHEARSAL_TIMING='1',
                 RESSECTIONLAB_STATE_STREAM='1', RESSECTIONLAB_EPISODE_LATENCY='1',
                 RESECTIONLAB_SANDBOX_START=str(package), VECLIB_MAXIMUM_THREADS='1')
    if workload == 'P1':
        if fingerprint(package) != P1_PACKAGE:
            raise ValueError('P1 needs the original corridor-1 cusa-standoff start')
        if not places or not places.is_file() or fingerprint(places) != P1_PLACES:
            raise ValueError('P1 needs --places pointing to the original two-1050-upright1/live.json')
        flags.update(RESECTIONLAB_NATIVE_GRIP='3', RESECTIONLAB_NATIVE_SEPARATION='4',
                     RESECTIONLAB_NATIVE_SUPPORT='5', RESECTIONLAB_NATIVE_MOVED_BODIES='3',
                     RESECTIONLAB_NATIVE_PROJECTION='4', RESECTIONLAB_NATIVE_INPUT_ADMISSION='5')
        entry = 'verify-live-practice.cjs'
        args = ['--sandbox', '--stepping', 'r3-40', '--size', size, '--field-display', 'assisted',
                '--session', '--duration', '640' if recut else '510', '--operation', '--retractor', 'upright',
                '--places-from', str(places), '--target', '600,395', '--rest', '5', *(['--recut'] if recut else [])]
        if size == '1440x900':
            args.append('--map-working-view')
    elif workload == 'H1':
        if fingerprint(package) != H1_PACKAGE:
            raise ValueError('H1 needs the PTNT_9458 intact v3d start')
        entry = 'verify-hands.cjs'
        args = ['--hands', '--pen-follow', '--freehand-cut', '--measure', '--h1', '--size', size]
    else:
        raise ValueError('Unknown workload')
    flags.update({k: v for k, v in os.environ.items() if k.startswith(('RESECTIONLAB_NATIVE_', 'RESECTIONLAB_SANDBOX_POSE_LANE',
                  'RESECTIONLAB_REFERENCE_PATHS', 'RESECTIONLAB_SIMULATION_PROFILE', 'RESECTIONLAB_FLUID_REVISIONS')) and k != 'RESECTIONLAB_NATIVE_RECORD_DIR'})
    if replay:
        if not (replay / 'recording.json').is_file():
            raise ValueError(f'No recording.json in {replay}')
        flags['RESECTIONLAB_NATIVE_REPLAY_INPUTS'] = str(replay)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('ELECTRON_RUN_AS_NODE', 'RESECTIONLAB_', 'RESSECTIONLAB_'))}
    command = ['desktop/node_modules/.bin/electron', 'desktop/electron/' + entry, str(package), str(output), *args, *extra]
    if output.exists():
        raise ValueError(f'Use a new output directory: {output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    record = dict(workload=workload, flags=flags, command=command, start=time.time(), load=os.getloadavg(),
                  package=fingerprint(package), binary=fingerprint(next((ROOT / 'src/resectionlab').glob('_physics_cpp*.so'))),
                  publisher=fingerprint(ROOT / 'src/resectionlab/physics_episode.py'),
                  desktop=fingerprint(ROOT / 'desktop/dist/index.html'),
                  driver=fingerprint(ROOT / 'desktop/electron' / ('hands-workload.cjs' if workload == 'H1'
                                                                else 'live-sandbox-session.cjs')))
    print(json.dumps(record), flush=True)
    result = subprocess.run(command, env={**env, **flags}, cwd=ROOT)
    if output.is_dir():
        (output / 'workload.json').write_text(json.dumps(dict(record, end=time.time(), endLoad=os.getloadavg(),
                                                               result=result.returncode), indent=2) + '\n')
    return result.returncode


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workload', choices=['H1', 'P1'])
    parser.add_argument('package', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--places', type=Path)
    parser.add_argument('--recut', action='store_true',
                        help='P1 only. Carry the trough on above its last row after the holds, for at least 150 physical responses')
    parser.add_argument('--replay', type=Path, metavar='RECORDING', help='P1 only. The engine takes the hand commands of this native '
                        'recording, each at its tick, and the driver only sets the view')
    parser.add_argument('--switch', metavar='NAMES', help='with --replay: change these viewer paths every --switch-ticks ticks')
    parser.add_argument('--switch-phase', choices=['0', '1'], default='0')
    parser.add_argument('--switch-ticks', type=int, default=200)
    parser.add_argument('--check-switches', metavar='NAMES', help='with --replay: a still at the end for each of these paths and the current one')
    parser.add_argument('--profile', choices=['research', 'rehearse'])
    parser.add_argument('--size', choices=['1050x720', '1440x900'], default='1050x720')
    steering = parser.add_mutually_exclusive_group()
    steering.add_argument('--steering-1', action='store_true')
    steering.add_argument('--steering-2', action='store_true')
    parser.add_argument('--audit-hands', action='store_true', help='Record sidebar states and extra diagnostic captures')
    parser.add_argument('--pixel-ratio', choices=['1', '2'], default='1', help='2 draws the hidden window as a Retina screen does')
    parser.add_argument('--shown', action='store_true', help='P1 only, and only from a terminal: a visible, frontmost window on this display')
    parser.add_argument('--trace-page', action='store_true', help='P1 only. Trace the renderer scheduler and synchronous work')
    args = parser.parse_args()
    try:
        extras = [k for k in ('--steering-1', '--steering-2', '--audit-hands') if getattr(args, k[2:].replace('-', '_'))]
        if extras and args.workload == 'P1':
            parser.error('Pen options apply only to H1')
        if args.recut and args.workload != 'P1':
            parser.error('--recut requires P1')
        if args.trace_page:
            if args.workload != 'P1':
                parser.error('--trace-page requires P1')
            extras.append('--trace-page')
        if (args.replay or args.switch or args.check_switches) and (args.workload != 'P1' or not args.replay):
            parser.error('--replay requires P1, --switch and --check-switches require --replay')
        if args.switch:
            extras += ['--switch', args.switch, '--switch-phase', args.switch_phase, '--switch-ticks', str(args.switch_ticks)]
        if args.check_switches:
            extras += ['--check-switches', args.check_switches]
        if args.shown:
            if args.workload != 'P1':
                parser.error('--shown requires P1')
            extras.append('--shown')
        if args.pixel_ratio != '1':
            extras += ['--pixel-ratio', args.pixel_ratio]
        if args.profile:
            extras += ['--profile', args.profile]
        raise SystemExit(launch(args.workload, args.package.resolve(), args.output.resolve(), args.size,
                                args.places.resolve() if args.places else None, extras, args.recut,
                                args.replay.resolve() if args.replay else None))
    except (ValueError, OSError) as error:
        parser.error(str(error))
