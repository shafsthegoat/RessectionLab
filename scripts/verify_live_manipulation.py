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
from resectionlab.surgical_exposure_geometry import local_deformation
from resectionlab.surgical_live_loop import _clock_state, _neutral_grip, quantum_action, validate_intent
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


def sampled_action(engine, quantum, revisions, owner, index, total, duration, where):
    operation, slot = quantum['operation'], owner['slot']
    if owner['kind'] == 'grip' and operation == 'deactivate':
        if index == 0 or index != total - 1:
            raise Mismatch(f'{where}: grip deactivation is only valid at the owned terminal')
        # Release may carry a new mailbox revision with no target. Closing the owned grip is pathless.
        return {'slot': slot, 'operation': operation, 'duration': duration}
    raw_intent = revisions.get(quantum['inputSeq'])
    if raw_intent is None:
        raise Mismatch(f'{where}: recorded action has no sampled intent')
    intent = validate_intent(raw_intent)
    check((intent['kind'], intent['slot']), (owner['kind'], slot), f'{where} sampled owner')
    if owner['kind'] == 'grip' and index == 0:
        check(operation, 'activate', where)
        return {'slot': slot, 'operation': 'activate', 'duration': duration, 'parameters': dict(intent['parameters'])}
    action = quantum_action(engine.state['slots'][slot], intent, duration)
    if action is None:
        raise Mismatch(f'{where}: a recorded action resolves to an idle target')
    check(action['operation'], operation, where)
    return action


def check_grip_display(engine, grip, slot, operation, last_cells, where):
    cells = engine.state['holds'].get(slot, {}).get('cells', [])
    displacement = local_deformation(engine) or {}
    check((grip['slot'], grip['active'], grip['cells']),
          (slot, engine.state['slots'][slot]['active'], cells), f'{where} grip custody')
    check(grip['deformationMm'], [displacement.get(str(cell)) for cell in cells], f'{where} held displacement')
    if operation == 'deactivate':
        check(grip['releasedCells'], last_cells, f'{where} released cells')
        check(grip['releasedDeformationMm'], [displacement.get(str(cell)) for cell in last_cells],
              f'{where} released displacement')
    return cells or last_cells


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
    results, grip_terminals = [], []
    profiled = set()
    displays, grip_displays = {}, {}
    for gesture in run['manipulation']:
        for frame in gesture['shown']:
            key = (frame['loopId'], frame['quantum'])
            if frame.get('grip') is not None:
                if key in grip_displays:
                    raise Mismatch(f'Duplicate grip view {key}')
                grip_displays[key] = frame['grip']
            if frame['fenceAt'] is None:
                continue
            if key in displays:
                raise Mismatch(f'Duplicate displayed quantum {key}')
            displays[key] = frame
    if not displays:
        raise Mismatch('No fenced instrument display in this receipt')
    checked_frames, checked_grip_views = 0, 0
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
        owner = validate_intent(request['intent'])
        if owner['kind'] not in ('steer', 'grip'):
            raise Mismatch(f'{request_id}: unknown operation owner {owner["kind"]}')
        is_grip, slot = owner['kind'] == 'grip', owner['slot']
        revisions = {request['seq']: request['intent']}
        for rev in run['liveInputs']:
            if rev['loopId'] == request_id and rev.get('intent') is not None:
                revisions[rev['seq']] = rev['intent']
        initial_time, initial_ticks = _clock_state(engine)
        last_cells = []
        for index, quantum in enumerate(row['quanta']):
            where = f"{request_id} quantum {quantum['quantum']}"
            action = sampled_action(engine, quantum, revisions, owner, index, len(row['quanta']), row['quantumSeconds'], where)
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
            key = (request_id, quantum['quantum'])
            frame = displays.get(key)
            if frame is not None:
                check((frame['inputSeq'], frame['operation']), (quantum['inputSeq'], action['operation']), where)
                check_display(engine, frame, slot, where)
                checked_frames += 1
            grip = grip_displays.get(key)
            if is_grip and grip is not None:
                last_cells = check_grip_display(engine, grip, slot, action['operation'], last_cells, where)
                checked_grip_views += 1
            elif is_grip and frame is not None:
                raise Mismatch(f'{where}: fenced grip view has no custody and deformation evidence')
            if profiler is not None:
                profiler.dump_stats(str(profile_folder / (engine.state_id.removeprefix('sha256:') + '.prof')))
                profiled.add(state_id)
            field = surgical_removal_field.state(engine)
            results.append({'request': request_id, 'quantum': quantum['quantum'], 'inputSeq': quantum['inputSeq'],
                            'operation': action['operation'], 'stateId': state_id, 'status': result['status'],
                            'engineStepMs': elapsed * 1000, 'profiled': profiler is not None,
                            'simulatedS': simulated_time - initial_time, 'worldTicks': ticks - initial_ticks,
                            **({'grip': grip} if is_grip and grip is not None else {}),
                            'addedRemovedSubSamples': field['removedSubSamples'] - before if before is not None else None,
                            'aspiratedFluidMm3': sum(event.get('fluid', 0) for event in result['events']
                                                     if event['kind'] == 'aspiration')})
        check(engine.state_id, row['stateId'], f'{request_id} loop endpoint')
        final_time, final_ticks = _clock_state(engine)
        check((final_time - initial_time, final_ticks - initial_ticks),
              (row['simulatedSeconds'], row['worldTicks']), f'{request_id} loop clock')
        if is_grip:
            neutral = _neutral_grip(engine, slot)
            check(neutral, row['gripNeutralized'], f'{request_id} terminal grip')
            grip_terminals.append({'request': request_id, 'slot': slot, 'stateId': engine.state_id, 'neutralized': neutral})
    check(profiled, profile_ids, 'requested profile states')
    check(checked_frames, len(displays), 'unmatched rendered quanta')
    check(checked_grip_views, len(grip_displays), 'unmatched grip views')
    check(implementation_fingerprint(), fingerprint, 'implementation changed during replay')
    return {'sourceSha256': run['sourceSha256'], 'receiptSha256': digest(receipt),
            'sceneId': scene.identity, 'branch': branch, 'startingPosition': position,
            'startingState': run['resume']['stateId'], 'terminalState': engine.state_id,
            'implementation': fingerprint, 'renderedFramesChecked': checked_frames, 'gripViewsChecked': checked_grip_views,
            'ordinarySteps': len(steps), 'liveQuanta': len(results) - len(steps), 'actions': results,
            'gripTerminals': grip_terminals}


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
