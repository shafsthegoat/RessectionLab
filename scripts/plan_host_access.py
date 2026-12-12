#!/usr/bin/env python3
"""Access planning before committing to an opening: host selection, candidate tables, failure reproduction.

  plan_host_access.py select-host --output DIR
      Apply the frozen rule of manifests/experiments/access-planning-v1.json to the EDEN2020 tumour-02 hosts
      in catalogue order after CTRL_1277 and build the first qualifying host's nominal scene.
  plan_host_access.py table CASE.ressectionlab --landmarks LANDMARKS.json --output DIR [--quick]
      [--operation-receipt RECEIPT.json]
      Enumerate and measure candidate access strategies on a working-grid case (planning only; no engine
      action). Writes DIR/candidates.json and DIR/TABLE.md (tradeoffs and the Pareto set, no scalar score).
  plan_host_access.py footplate CASE.ressectionlab [--radius-mm R] [--fit-height] [--screen-stock]
      Test the guarded-cutter footplate fit, with an optional full-tool check against declared stock.
  plan_host_access.py seating CASE.ressectionlab OLD-RECEIPT.json --output DIR
      Re-execute the old operator's pilot and preview the recorded guarded-foot seating attempt.
  plan_host_access.py build-plan CANDIDATES.json --pick ID --host HOST.ressectionlab --output DIR
      [--pilot-azimuth-deg ANGLE]
      Build the chosen strategy's scene (outward direction, craniotomy radius, dural margin) for execution.
  plan_host_access.py table-v2 CASE.ressectionlab --output DIR [--axes 6] [--refine 12] [--samples 16]
      Protocol v2 (manifests/experiments/access-planning-v2.json): axes from the head's outward directions, one
      exposure cost model for every row, projection and two-axis corticotomies, head position as gravity and tool
      cone, the swept-line cavity, and the recorded opening as calibration rows R1 (cone) and R2 (projection).
  plan_host_access.py build-plan-v2 TABLE.json --pick ID --landmarks LANDMARKS.json --output DIR [--host HOST]
      Write the operator plan (accessStrategyV2) of a v2 row. A recorded-opening row binds to the existing scene
      and its checkpoints; a synthetic opening on the recorded normal rebuilds the scene; any other axis refuses
      with the requirement the table records for it.
  plan_host_access.py compare-portals CHECKPOINT.ressectionlab --output DIR [--wall-seconds 60]
      Compare the recorded portal with a separately costed cortical portal inside the same dural opening.
      The geometry screen uses a disposable inspection preview and leaves the checkpoint unchanged.

Planning only. The planner reads the operator-visible estimates of the case (skull, scalp, cortex, white
matter, vessel and tract estimates and the lesion contour); the evaluation over the declared hidden-truth
distribution is reported separately as privileged and assumed-research. Function, vascular territory and the
true lesion boundary stay UNKNOWN.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

MANIFEST = ROOT / 'manifests/experiments/access-planning-v1.json'
MANIFEST_V2 = ROOT / 'manifests/experiments/access-planning-v2.json'
HOSTS = ('CTRL_0866', 'CTRL_0933', 'CTRL_1277', 'CTRL_1686', 'CTRL_2020', 'CTRL_2476', 'CTRL_3352', 'CTRL_4871',
         'CTRL_5069', 'CTRL_5361', 'CTRL_5900', 'CTRL_5960', 'CTRL_6685', 'CTRL_8275', 'CTRL_9647')
TUMOUR_INDEX = '02'


def host_path(host):
    from resectionlab.data_root import checked_root
    return checked_root() / 'cases/synthetic' / f'EDEN2020-{host}-SYNTHETIC-{TUMOUR_INDEX}-SEGMENTED-v2.ressectionlab'


def _output(path):
    from resectionlab.data_root import DataRootError, checked_root
    path = Path(path).resolve()
    if path.is_relative_to(ROOT / 'testcases' / 'outputs'):
        return path
    try:
        if path.is_relative_to(checked_root().resolve() / 'qc'):
            return path
    except DataRootError:
        pass
    raise SystemExit('Choose a directory under testcases/outputs or the configured data root’s qc directory')


def qualify(case):
    """The frozen rule's anatomical criteria on a prepared host study; returns (ok, record)."""
    from resectionlab.surgical_host_rehearsal import host_roles
    roles, tracts, provenance = host_roles(case, include_source_tracts=True)
    tumour = roles['tumour_rim'] | roles.get('tumour_core', False)
    tumour_cells = np.argwhere(tumour)
    if not len(tumour_cells):
        raise ValueError('HOST_ACCESS_EMPTY_TUMOUR')
    missing_infra = [name for name in ('cerebellum', 'brainstem') if name not in roles or not roles[name].any()]
    fraction = None
    if not missing_infra:
        infra = roles['cerebellum'] | roles['brainstem']
        fraction = float(np.count_nonzero(tumour & infra)) / len(tumour_cells)
    centroid = tumour_cells.mean(axis=0)
    linear = np.asarray(case.affine)[:3, :3]
    neighbours = []
    for name in ('cortex', 'white', 'deep', 'cerebellum', 'brainstem'):
        if name in roles and roles[name].any():
            delta = (np.argwhere(roles[name]) - centroid) @ linear.T
            neighbours.append((float(np.min(np.einsum('ij,ij->i', delta, delta))), name))
    centroid_role = min(neighbours)[1] if neighbours else None
    layers = {'skull': bool(roles.get('cortical_bone', np.zeros(1, bool)).any()),
              'vessel': any(roles.get(r, np.zeros(1, bool)).any() for r in ('artery', 'vein', 'angiography_vessel')),
              'tract': any(mask.any() for mask in tracts.values())}
    record = {'infratentorialFraction': fraction, 'centroidNearestBrainRole': centroid_role,
              'layers': layers, 'tumourCells': len(tumour_cells), 'tracts': sorted(tracts),
              'provenance': provenance}
    missing = missing_infra + [name for name, present in layers.items() if not present]
    if missing:
        record['unknownEvidence'] = missing
    ok = (fraction is not None and fraction <= .01 and centroid_role in ('cortex', 'white', 'deep')
          and all(layers.values()))
    return ok, record


def cmd_select_host(args):
    from resectionlab.imaging import load_case
    output = _output(args.output)
    output.mkdir(parents=True, exist_ok=True)
    order = HOSTS[HOSTS.index('CTRL_1277') + 1:] + HOSTS[:HOSTS.index('CTRL_1277')]
    ledger = []
    for host in order:
        path = host_path(host)
        began = time.perf_counter()
        try:
            ok, record = qualify(load_case(path))
        except (OSError, ValueError) as error:
            ok, record = False, {'error': str(error)}
        record.update(host=host, case=str(path), seconds=round(time.perf_counter() - began, 1))
        if ok:
            build = output / f'{host}-nominal'
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/build_host_glioma_rehearsal.py'), str(path),
                                     str(build), '--operative-scenario'], capture_output=True, text=True)
            record['build'] = {'returncode': result.returncode, 'stdout': result.stdout[-2000:],
                               'stderr': result.stderr[-2000:], 'directory': str(build)}
            ok = result.returncode == 0
        record['selected'] = ok
        ledger.append(record)
        print(json.dumps({k: v for k, v in record.items() if k != 'provenance'}), flush=True)
        if ok:
            break
    (output / 'selection.json').write_text(json.dumps({'manifest': str(MANIFEST.relative_to(ROOT)),
                                                       'rule': json.loads(MANIFEST.read_text())['hostSelectionRule'],
                                                       'ledger': ledger}, indent=2) + '\n')
    if not ledger[-1]['selected']:
        raise SystemExit('No qualifying nominal host was built. See selection.json.')


def cmd_footplate(args):
    from resectionlab.imaging import load_case, read_case_artifacts
    from resectionlab.surgical_scene import from_case
    from host_rehearsal_actions import kerf_course
    from resectionlab.surgical_access_strategy import footplate_diagnosis
    from host_rehearsal_frame import TableFrame, TableScene
    case = load_case(args.case)
    scene = from_case(case, read_case_artifacts(args.case)['surgical_toolbox']['mapping'])
    scene = TableScene(scene, TableFrame(scene))
    radius = args.radius_mm
    if radius is None:
        radius = scene.properties['operativeExposureV1']['accessDepthFootprintMm'] - .8
    try:
        course = kerf_course(scene, radius=radius, fit_height=args.fit_height)
        result = {'status': 'feasible', 'points': len(course)}
    except ValueError as error:
        result = {'status': 'refused', 'error': str(error)}
    if result['status'] == 'feasible' and args.screen_stock:
        from host_kerf_preflight import screen_guarded_course
        screen = screen_guarded_course(scene, course)
        result['stockScreen'] = screen
        if not screen['screenPass']:
            result['status'] = 'screened-out'
    print(json.dumps({**result, **footplate_diagnosis(scene, radius)}, indent=1, allow_nan=False))


def cmd_table(args):
    from dev_job import progress
    from resectionlab.surgical_access_strategy import plan_candidates, write_table
    output = _output(args.output)
    output.mkdir(parents=True, exist_ok=True)
    landmarks = json.loads(Path(args.landmarks).read_text())
    began = time.perf_counter()
    operation = json.loads(args.operation_receipt.read_text()) if args.operation_receipt is not None else None
    result = plan_candidates(args.case, landmarks, quick=args.quick, samples=args.samples, report=progress,
                             operation=operation)
    result['wallSeconds'] = round(time.perf_counter() - began, 1)
    (output / 'candidates.json').write_text(json.dumps(result, indent=1, allow_nan=False) + '\n')
    (output / 'TABLE.md').write_text(write_table(result))
    print((output / 'TABLE.md').read_text())


def cmd_seating(args):
    from engine_segment_bench import start_from_source
    from host_rehearsal_frame import TableFrame
    from resectionlab.surgical_environment import load_environment
    from resectionlab.surgical_motion import envelopes

    historic = json.loads(args.receipt.read_text())
    rows = historic['actions']
    if rows[-1]['label'] != 'Seat the guarded foot in the burr hole' or rows[-1]['reason'] != 'SHAFT_COLLISION':
        raise ValueError('Expected the recorded guarded-foot seating refusal')
    scene = load_environment(args.case)
    expected = {0: historic['parent']['stateId'], **{r['index']: r['stateAfter'] for r in rows}}
    record = {'actions': [r['action'] for r in rows], 'hardConstraintPolicy': 'atomic-protection-v1'}
    from dev_job import progress
    engine = start_from_source(scene, record, len(rows) - 1, expected,
                               progress=lambda i: progress({'action': i, 'total': len(rows)}))
    action = rows[-1]['action']
    outcome = engine.preview(action, include_view=False)
    if outcome['reasonCode'] != 'SHAFT_COLLISION' or not np.isclose(outcome['completedFraction'],
                                                                   rows[-1]['completedFraction']):
        raise ValueError(f'Seating preview differs from the recorded refusal: {outcome}')
    slot = engine.state['slots'][action['slot']]
    frame = TableFrame(scene)
    position, quaternion = action['pose']['position'], action['pose']['quaternion']
    stopped = next(event['position'] for event in outcome['events'] if event['kind'] == 'contact_stop')
    parts = envelopes(engine.tools[slot['instrument']], engine._sweep_parameters(action['slot'], slot),
                      position, quaternion)
    port = set(scene.properties['operativeExposureV1']['bodies']['bone']['portCells'])
    labels = scene.labels.ravel()
    contact = []
    for a, b, radius, role in parts:
        if role != 'shaft':
            continue
        cells = sorted(engine.touched(a, b, radius))
        for index, point in zip(cells, scene.points(cells), strict=True):
            contact.append({'cell': index, 'tableMm': frame.point(point), 'inDeclaredPort': index in port,
                            'region': engine.by_label[int(labels[index])]['name']})
    if outcome['stateId'] != rows[-1]['stateAfter']:
        raise ValueError('The preview endpoint differs from the archived partial state id')
    result = {'sceneId': scene.identity, 'verifiedPrefixActions': len(rows) - 1,
              'previewBaseStateId': engine.state_id, 'previewStateId': outcome['stateId'],
              'expectedHistoricalPartialStateId': rows[-1]['stateAfter'],
              'status': outcome['status'], 'reasonCode': outcome['reasonCode'],
              'completedFraction': outcome['completedFraction'], 'events': outcome['events'],
              'requestedTipTableMm': frame.point(position), 'contactStopTableMm': frame.point(stopped),
              'occupiedShaftContactsAtRequestedPose': contact}
    output = _output(args.output)
    output.mkdir(parents=True, exist_ok=True)
    (output / 'seating.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2), flush=True)


def opening_parameters(table, candidate_id, source_hash):
    from resectionlab.surgical_access_strategy import SCHEMA
    if table.get('schema') != SCHEMA or table.get('sourceCaseHash') != source_hash:
        raise ValueError('Candidate table does not bind to the proposed host source')
    rows = [row for row in table['candidates'] if row['id'] == candidate_id]
    if len(rows) != 1:
        raise ValueError(f'Expected exactly one candidate with id {candidate_id}')
    row = rows[0]
    if not row['executableOpening']:
        raise ValueError('Select an axial cone candidate supported by the staged operator')
    axis = np.asarray(row['axisRas'], dtype=float)
    bone = float(row['spec']['boneRadiusMm'])
    dura = float(row['spec']['duralMarginMm'])
    if axis.shape != (3,) or not np.isclose(np.linalg.norm(axis), 1.) or axis[2] < .15:
        raise ValueError('The opening requires a unit convexity direction in RAS')
    if not (math.isfinite(bone) and math.isfinite(dura) and 0. < dura < bone):
        raise ValueError('Invalid bone radius or dural margin')
    return row, axis, bone, dura


def cmd_build_plan(args):
    from resectionlab.imaging import load_case
    table = json.loads(args.candidates.read_text())
    output = _output(args.output)
    if output.exists():
        raise ValueError('Choose a new directory for this access strategy')
    row, axis, bone, dura = opening_parameters(table, args.pick, load_case(args.host).semantic_hash)
    subprocess.run([sys.executable, str(ROOT / 'scripts/build_host_glioma_rehearsal.py'), str(args.host),
                    str(output), '--operative-scenario', '--outward', *map(str, axis),
                    '--bone-radius-mm', str(bone), '--dural-margin-mm', str(dura),
                    '--pilot-azimuth-deg', str(args.pilot_azimuth_deg)], check=True)
    receipt = output / 'landmarks.json'
    landmarks = json.loads(receipt.read_text())
    proxy = next((r for r in table.get('refined', ()) if r['id'] == row['id']), row)
    landmarks['accessStrategyV1'] = {'candidateId': row['id'], 'planningSceneId': table['sceneId'],
                                     'sourceCaseHash': table['sourceCaseHash'],
                                     'boneRadiusMm': bone, 'duralMarginMm': dura,
                                     'position': 'axis-up', 'kerfPlanner': 'interpolated-window-v1',
                                     'proxyReachableExtentMm3': proxy['reachableExtentMm3']}
    receipt.write_text(json.dumps(landmarks, separators=(',', ':'), allow_nan=False) + '\n')


def cmd_table_v2(args):
    from dev_job import progress
    from resectionlab.imaging import load_case, read_case_artifacts
    from resectionlab.surgical_access_planning_v2 import plan_table, write_table
    from resectionlab.surgical_scene import from_case
    output = _output(args.output)
    output.mkdir(parents=True, exist_ok=True)
    began = time.perf_counter()
    case = load_case(args.case)
    scene = from_case(case, read_case_artifacts(args.case)['surgical_toolbox']['mapping'])
    result = plan_table(scene, axis_count=args.axes, refine=args.refine, samples=args.samples, report=progress)
    result.update(case=str(args.case), caseHash=case.semantic_hash, manifest=str(MANIFEST_V2.relative_to(ROOT)),
                  wallSeconds=round(time.perf_counter() - began, 1))
    (output / 'candidates.json').write_text(json.dumps(result, indent=1, allow_nan=False) + '\n')
    (output / 'TABLE.md').write_text(write_table(result))
    print((output / 'TABLE.md').read_text())


def plan_v2(table, candidate_id, landmarks):
    """The accessStrategyV2 landmarks of a v2 row, or the exact reason it cannot be executed on this scene."""
    from resectionlab.surgical_access_planning_v2 import SCHEMA, build_plan_record
    if table.get('schema') != SCHEMA:
        raise ValueError('Not a protocol v2 candidate table')
    if table['sceneId'] != landmarks['sceneId']:
        raise ValueError('The candidate table and the landmarks describe different scenes')
    record = build_plan_record(table, candidate_id)
    if record['openable'] not in ('recorded', 'recorded-grid'):
        raise ValueError('NOT_OPENABLE_ON_THIS_SCENE: ' + '; '.join(record['requires']))
    return {**landmarks, 'accessStrategyV2': record}


def cmd_build_plan_v2(args):
    table = json.loads(args.candidates.read_text())
    landmarks = json.loads(args.landmarks.read_text())
    plan = plan_v2(table, args.pick, landmarks)
    output = _output(args.output)
    record = plan['accessStrategyV2']
    if record['openingModel'] == 'recorded':
        output.mkdir(parents=True, exist_ok=True)
        (output / 'landmarks.json').write_text(json.dumps(plan, indent=1, allow_nan=False) + '\n')
        print(f"{args.pick}: {record['corticotomy']} on the recorded opening; landmarks bound to scene {plan['sceneId']}")
        return
    if args.host is None:
        raise ValueError('A synthetic opening rebuilds the scene: give --host')
    if output.exists():
        raise ValueError('Choose a new directory for this access strategy')
    subprocess.run([sys.executable, str(ROOT / 'scripts/build_host_glioma_rehearsal.py'), str(args.host),
                    str(output), '--operative-scenario', '--outward', *map(str, record['axisRas']),
                    '--bone-radius-mm', str(record['boneRadiusMm']), '--dural-margin-mm', str(record['duralMarginMm']),
                    '--pilot-azimuth-deg', str(args.pilot_azimuth_deg)], check=True)
    built = json.loads((output / 'landmarks.json').read_text())
    built['accessStrategyV2'] = record
    (output / 'landmarks.json').write_text(json.dumps(built, separators=(',', ':'), allow_nan=False) + '\n')


def cmd_compare_portals(args):
    from host_portal_comparison import compare_portals

    output = _output(args.output)
    if not math.isfinite(args.wall_seconds) or args.wall_seconds <= 0.:
        raise ValueError('Choose a positive, finite wall budget')
    receipt = compare_portals(args.checkpoint, output, wall_seconds=args.wall_seconds)
    output.mkdir(parents=True, exist_ok=True)
    with (output / 'portals.json').open('x') as stream:
        json.dump(receipt, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(f"Action {receipt['position']}: {receipt['decision']} ({receipt['wallSeconds']:.1f} s)")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    select = commands.add_parser('select-host')
    select.add_argument('--output', required=True)
    table = commands.add_parser('table')
    table.add_argument('case', type=Path)
    table.add_argument('--landmarks', type=Path, required=True)
    table.add_argument('--output', required=True)
    table.add_argument('--quick', action='store_true')
    table.add_argument('--samples', type=int, default=16)
    table.add_argument('--operation-receipt', type=Path)
    foot = commands.add_parser('footplate')
    foot.add_argument('case', type=Path)
    foot.add_argument('--radius-mm', type=float)
    foot.add_argument('--fit-height', action='store_true')
    foot.add_argument('--screen-stock', action='store_true',
                      help='Check full shaft and working sweeps before modelling each reachable kerf cut')
    seating = commands.add_parser('seating')
    seating.add_argument('case', type=Path)
    seating.add_argument('receipt', type=Path)
    seating.add_argument('--output', required=True)
    build = commands.add_parser('build-plan')
    build.add_argument('candidates', type=Path)
    build.add_argument('--pick', required=True)
    build.add_argument('--host', type=Path, required=True)
    build.add_argument('--pilot-azimuth-deg', type=float, default=0.)
    build.add_argument('--output', required=True)
    table2 = commands.add_parser('table-v2')
    table2.add_argument('case', type=Path)
    table2.add_argument('--output', required=True)
    table2.add_argument('--axes', type=int, default=6)
    table2.add_argument('--refine', type=int, default=12)
    table2.add_argument('--samples', type=int, default=16)
    build2 = commands.add_parser('build-plan-v2')
    build2.add_argument('candidates', type=Path)
    build2.add_argument('--pick', required=True)
    build2.add_argument('--landmarks', type=Path, required=True)
    build2.add_argument('--host', type=Path)
    build2.add_argument('--pilot-azimuth-deg', type=float, default=0.)
    build2.add_argument('--output', required=True)
    portals = commands.add_parser('compare-portals')
    portals.add_argument('checkpoint', type=Path)
    portals.add_argument('--output', required=True)
    portals.add_argument('--wall-seconds', type=float, default=60.)
    args = parser.parse_args()
    {'select-host': cmd_select_host, 'table': cmd_table, 'footplate': cmd_footplate, 'seating': cmd_seating,
     'build-plan': cmd_build_plan, 'compare-portals': cmd_compare_portals, 'table-v2': cmd_table_v2,
     'build-plan-v2': cmd_build_plan_v2}[args.command](args)


if __name__ == '__main__':
    main()
