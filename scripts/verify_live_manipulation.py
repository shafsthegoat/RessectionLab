"""Re-execute desktop steering receipts from their saved checkpoint and verify each state.

The desktop records both input revisions and the revision sampled by each quantum.
Use the latter, including quanta that the renderer coalesced. A replay verifies the
recorded suffix. It does not authenticate the history before the supplied checkpoint.
Engine-step timings exclude the bridge, drawing, and the independent comparisons.
Steps selected with --profile-state include profiler overhead.
"""
from __future__ import annotations

import argparse
import cProfile
import hashlib
import json
import math
from pathlib import Path
import sys
from time import perf_counter

from engine_segment_bench import Mismatch, load_package, start_from_checkpoint

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from resectionlab import surgical_fluid_hydrostatic as fluid_law, surgical_removal_field
from resectionlab.surgical_live_loop import _clock_state, quantum_action, validate_intent
from resectionlab.surgical_verified_cache import implementation_fingerprint


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def check(actual, expected, where):
    if actual != expected:
        raise Mismatch(f'{where}: expected {expected}, got {actual}')


def check_display(engine, row, slot, where):
    check(engine.state_id, row['stateId'], where)
    hand = engine.state['slots'][slot]
    check({k: hand[k] for k in ('instrument', 'position', 'quaternion', 'inserted')}, row['tool'], where)
    observed = row['recorded']
    field = surgical_removal_field.state(engine)
    check(field['removedSubSamples'] if field else None, observed['subSamples'], where)
    check(len(engine.state['removed']), observed['cells'], where)
    law = engine.state.get(fluid_law.FIELD)
    if law is None:
        check(observed['liquid'], None, where)
        return
    bodies = law['bodies']
    check([b['id'] for b in bodies], [sample[0] for sample in observed['liquid']], where)
    for body, (_, level, volume) in zip(bodies, observed['liquid'], strict=True):
        # The renderer publishes level to 0.001 mm and volume to 0.01 mm³.
        if level is None or body.get('levelMm') is None:
            check(body.get('levelMm'), level, where)
        elif not math.isclose(body['levelMm'], level, abs_tol=0.000500001, rel_tol=0):
            raise Mismatch(f'{where}: displayed liquid level differs for body {body["id"]}')
        if not math.isclose(body['volumeQ'] / fluid_law.SCALE, volume, abs_tol=0.005000001, rel_tol=0):
            raise Mismatch(f'{where}: displayed liquid volume differs for body {body["id"]}')


def verify(receipt, source, profile_ids, profile_folder):
    run = json.loads(receipt.read_text())
    check(run['schema'], 'resectionlab.live-practice-measurement.v1', 'receipt schema')
    source = source or Path(run['source'])
    check(digest(source), run['sourceSha256'], 'checkpoint file')
    scene, record, branch = load_package(source)
    engine, position = start_from_checkpoint(scene, record, source, {})
    check((position, engine.state_id), (run['resume']['position'], run['resume']['stateId']), 'resume')
    fingerprint = implementation_fingerprint()
    if fingerprint is None:
        raise Mismatch('The running implementation could not be identified')
    steps = [(r['started'], 'step', r) for r in run['ipc'] if r['command'] == 'step']
    loops = [(r['started'], 'loop', r) for r in run['loops']]
    if not loops:
        raise Mismatch('Receipt contains no live loop')
    results = []
    profiled = set()
    displays = {}
    for gesture in run['manipulation']:
        for frame in gesture['shown']:
            if frame['fenceAt'] is None:
                continue
            key = (frame['loopId'], frame['quantum'])
            if key in displays:
                raise Mismatch(f'Duplicate displayed quantum {key}')
            displays[key] = frame
    if not displays:
        raise Mismatch('No fenced instrument display in this receipt')
    checked_frames = 0
    for _, kind, row in sorted(steps + loops, key=lambda entry: entry[0]):
        request_id = row['requestId']
        if kind == 'step':
            check(engine.state_id, row['expectedStateId'], f'{request_id} input')
            started = perf_counter()
            result = engine.step(row['action'])
            elapsed = perf_counter() - started
            check((engine.state_id, result['status']), (row['stateId'], row['status']), request_id)
            check(result.get('reason'), row.get('reason'), request_id)
            results.append({'request': request_id, 'operation': row['action']['operation'],
                            'stateId': engine.state_id, 'status': result['status'], 'engineStepMs': elapsed * 1000})
            continue
        request = row['request']
        check(engine.state_id, request['expectedStateId'], f'{request_id} input')
        revisions = {request['seq']: request['intent']}
        for rev in run['liveInputs']:
            if rev['loopId'] == request_id and rev.get('intent') is not None:
                revisions[rev['seq']] = rev['intent']
        initial_time, initial_ticks = _clock_state(engine)
        for quantum in row['quanta']:
            where = f"{request_id} quantum {quantum['quantum']}"
            intent = validate_intent(revisions[quantum['inputSeq']])
            check(intent['kind'], 'steer', where)
            slot = engine.state['slots'][intent['slot']]
            action = quantum_action(slot, intent, row['quantumSeconds'])
            if action is None:
                raise Mismatch(f'{where}: a recorded action resolves to an idle target')
            check(action['operation'], quantum['operation'], where)
            field = surgical_removal_field.state(engine)
            before = field['removedSubSamples'] if field else None
            state_id = quantum['stateId']
            profiler = None
            started = perf_counter()
            if state_id in profile_ids:
                profiler = cProfile.Profile()
                result = profiler.runcall(engine.step, action)
            else:
                result = engine.step(action)
            elapsed = perf_counter() - started
            check((engine.state_id, result['status']), (state_id, quantum['status']), where)
            simulated_time, ticks = _clock_state(engine)
            check((simulated_time - initial_time, ticks - initial_ticks),
                  (quantum['simulatedS'], quantum['worldTicks']), f'{where} clock')
            frame = displays.get((request_id, quantum['quantum']))
            if frame is not None:
                check((frame['inputSeq'], frame['operation']), (quantum['inputSeq'], action['operation']), where)
                check_display(engine, frame, intent['slot'], where)
                checked_frames += 1
            if profiler is not None:
                profiler.dump_stats(str(profile_folder / (engine.state_id.removeprefix('sha256:') + '.prof')))
                profiled.add(state_id)
            field = surgical_removal_field.state(engine)
            results.append({'request': request_id, 'quantum': quantum['quantum'], 'inputSeq': quantum['inputSeq'],
                            'operation': action['operation'], 'stateId': state_id, 'status': result['status'],
                            'engineStepMs': elapsed * 1000, 'profiled': profiler is not None,
                            'addedRemovedSubSamples': field['removedSubSamples'] - before if before is not None else None,
                            'aspiratedFluidMm3': sum(event.get('fluid', 0) for event in result['events']
                                                     if event['kind'] == 'aspiration')})
        check(engine.state_id, row['stateId'], f'{request_id} loop endpoint')
    check(profiled, profile_ids, 'requested profile states')
    check(checked_frames, len(displays), 'unmatched rendered quanta')
    check(implementation_fingerprint(), fingerprint, 'implementation changed during replay')
    return {'sourceSha256': run['sourceSha256'], 'receiptSha256': digest(receipt),
            'sceneId': scene.identity, 'branch': branch, 'startingPosition': position,
            'startingState': run['resume']['stateId'], 'terminalState': engine.state_id,
            'implementation': fingerprint, 'renderedFramesChecked': checked_frames,
            'ordinarySteps': len(steps), 'liveQuanta': len(results) - len(steps), 'actions': results}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('receipt', type=Path, help='live.json from verify-live-practice.cjs --continuous')
    parser.add_argument('--source', type=Path, help='An identical copy of the recorded source checkpoint')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--profile-state', action='append', default=[], help='Profile the quantum ending at this state')
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = verify(args.receipt, args.source, set(args.profile_state), args.output.parent)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(f"Matched {report['ordinarySteps']} ordinary actions and {report['liveQuanta']} live quanta.")
