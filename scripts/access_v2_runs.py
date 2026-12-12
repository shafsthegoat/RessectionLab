#!/usr/bin/env python3
"""Access planning v2 (manifests/experiments/access-planning-v2.json): checkpoints and outcome evaluation.

  access_v2_runs.py checkpoint-at PACKAGE --position N --name NAME --output DIR
      Replay actions 1..N of PACKAGE's recorded branch from the intact scene, checking every recorded
      state id, and save the state at N as a checkpoint package with a receipt in the direct-driver format
      (rehearse_host_glioma.py run CHECKPOINT --resume --direct). Nothing is changed or re-planned.
  access_v2_runs.py evaluate PACKAGE --plan-landmarks LANDMARKS.json --output OUT.json [--seeds 1-8]
      Outcomes of one recorded arm: engine debrief ledgers (hidden truth, read afterwards), the static
      readiness-law wall visibility of the actual cavity, and the executed cavity scored under paired
      samples of the declared hidden-truth distribution (privileged, assumed-research).

The controller never reads anything this script computes; it is debrief and evidence only.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path
import sys
from time import perf_counter

import numpy as np
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]


def checkpoint_at(package, position, name, output):
    from engine_segment_bench import expected_ids, load_package, start_from_source
    from rehearse_glioma_walkthrough import dump, file_hash
    from resectionlab.imaging import load_case, read_case_artifacts, save_case
    from plan_host_access import _output
    output = _output(output)
    output.mkdir(parents=True, exist_ok=True)
    path = output / f'{name}.ressectionlab'
    if path.exists():
        raise SystemExit(f'{path} exists')
    began = perf_counter()
    scene, record, branch = load_package(package)
    witness = json.loads(Path(package).with_suffix('.json').read_text())
    expected = expected_ids(package, record)
    if position not in expected:
        raise SystemExit(f'No recorded state id at position {position}')

    def report(i):
        if i % 20 == 0:
            from dev_job import progress
            progress({'action': i, 'total': position})
    engine = start_from_source(scene, record, position, expected, progress=report)
    replay_seconds = perf_counter() - began
    artifacts = copy.copy(read_case_artifacts(Path(package)))
    toolbox = dict(artifacts['surgical_toolbox'])
    toolbox['branches'] = {**toolbox['branches'], branch: engine.snapshot()}
    toolbox['position'] = position
    toolbox.pop('timeline', None)
    artifacts['surgical_toolbox'] = toolbox
    pending = path.with_suffix('.partial.ressectionlab')
    save_case(load_case(Path(package)), pending, artifacts=artifacts)
    pending.replace(path)
    rows = [row for row in witness['actions'] if row['index'] <= position]
    if [row['index'] for row in rows] != list(range(1, position + 1)) or rows[-1]['stateAfter'] != engine.state_id:
        raise SystemExit('The receipt rows do not end at the replayed state')
    phases = {}
    for row in rows:
        phases.setdefault(row['phase'], {'first': row['index'], 'last': row['index']})['last'] = row['index']
    result = {'schema': 'resectionlab.glioma-walkthrough-history.v1', 'caseHash': witness['caseHash'],
              'branchId': branch, 'parent': witness['parent'], 'stage': rows[-1]['phase'], 'file': path.name,
              'sha256': file_hash(path), 'position': position, 'finalId': engine.state_id, 'actions': rows,
              'attempts': position, 'phaseBoundaries': phases,
              'driver': 'checkpoint-at: replayed from the intact scene, every recorded state id checked',
              'replayVerified': {'fromPackage': str(Path(package).resolve()), 'fromSha256': witness['sha256'],
                                 'actionsReplayed': position, 'idsChecked': sum(1 for k in expected if k <= position),
                                 'replaySeconds': round(replay_seconds, 1)}}
    dump(output / f'{name}.json', result)
    print(json.dumps({k: result[k] for k in ('file', 'position', 'finalId', 'replayVerified')}, indent=1))


# assumed-research tilt rings (degrees, directions) beyond the readiness law's 30 degrees: what angled optics
# (an angled endoscope or an exoscope tilted further) would add. Not admissible under the law; reported only.
ANGLED_OPTICS_SAMPLES = ((40., 20), (50., 24), (60., 28))


def _directions(anatomy, rings):
    from resectionlab.surgical_access_strategy import basis
    e1, e2, n = basis([0., 0., 1.])
    ras = np.asarray(anatomy.scene.affine, float)[:3, :3]
    out = []
    for tilt, count in rings:
        for k in range(count):
            az = 2 * math.pi * k / count
            t = math.radians(tilt)
            v = ras @ (math.cos(t) * n + math.sin(t) * (math.cos(az) * e1 + math.sin(az) * e2))
            out.append((tilt, v / np.linalg.norm(v)))
    return out


def readiness_needs(anatomy, cavity, opened):
    """What the readiness law's 2 percent unseeable cap would need for this cavity (geometry only, law unchanged).

    Unseeable wall under the law's admissible directions (tilt <= 30 degrees about the entry normal); under angled
    optics to 40, 50 and 60 degrees; and the retained tissue (by kind) whose removal would open a sightline for every
    unseeable wall cell along its cheapest admissible direction: the cost of a wider corticotomy or durotomy.
    """
    from types import SimpleNamespace
    from resectionlab import surgical_closure_readiness as readiness
    bone, scalp, dura = opened
    occupied = (anatomy.labels > 0) & ~cavity & ~bone & ~scalp & ~dura
    flat = occupied.ravel()
    cav = np.argwhere(cavity)
    found = []
    for ax in range(3):
        for off in (-1, 1):
            moved = cav.copy()
            moved[:, ax] += off
            ok = (moved[:, ax] >= 0) & (moved[:, ax] < anatomy.shape[ax])
            found.append(np.ravel_multi_index(tuple(moved[ok].T), anatomy.shape))
    near = np.unique(np.concatenate(found))
    wall = near[flat[near]]
    engine = SimpleNamespace(scene=anatomy.scene)
    owners, normals = readiness.exposed_faces(engine, flat, wall)
    starts = readiness.face_starts(engine, wall, owners, normals)
    inverse = np.asarray(anatomy.scene.inverse, float)[:3, :3]
    law = _directions(anatomy, readiness.ADMISSIBLE_SAMPLES)
    seen_at = {}
    for tilt, v in law + _directions(anatomy, ANGLED_OPTICS_SAMPLES):
        todo = np.flatnonzero(normals @ (inverse @ v) > 1e-9)
        seen = np.zeros(len(wall), dtype=bool)
        if len(todo):
            blocked, _, _ = readiness.march(engine, flat, starts[todo], v)
            seen[owners[todo[~blocked]]] = True
        seen_at.setdefault(tilt, np.zeros(len(wall), dtype=bool))
        seen_at[tilt] |= seen
    cumulative, by_tilt = np.zeros(len(wall), dtype=bool), {}
    for tilt in sorted(seen_at):
        cumulative |= seen_at[tilt]
        by_tilt[tilt] = float(1. - cumulative.mean())
    law_seen = np.zeros(len(wall), dtype=bool)
    for tilt, _ in readiness.ADMISSIBLE_SAMPLES:
        law_seen |= seen_at[tilt]
    hidden = np.flatnonzero(~law_seen)
    # Cheapest sightline per unseeable wall cell along the law's directions: the occupied cells it would cross.
    kinds = {'tumour': anatomy.tumour, 'cortex': anatomy.cortex, 'whiteMatter': anatomy.white & ~anatomy.tumour,
             'vessel': anatomy.vessel, 'retainedDuraOrBone': anatomy.dura | anatomy.bone}
    cost_weight = np.where(anatomy.tumour.ravel(), 0, 1).astype(np.int32)
    best_cost = np.full(len(hidden), np.iinfo(np.int32).max)
    best_dir = np.full(len(hidden), -1)
    ijk = np.column_stack(np.unravel_index(wall[hidden], anatomy.shape)).astype(float)
    steps = np.arange(1., 200., .5)
    for d_index, (_, v) in enumerate(law):
        step = inverse @ v
        points = ijk[:, None, :] + steps[None, :, None] * step[None, None, :]
        index = np.rint(points).astype(int)
        inside = np.all((index >= 0) & (index < anatomy.shape), axis=-1)
        np.clip(index, 0, np.asarray(anatomy.shape) - 1, out=index)
        cells = np.ravel_multi_index(tuple(index.transpose(2, 0, 1)), anatomy.shape)
        cost = np.where(inside & flat[cells], cost_weight[cells], 0).sum(axis=1)
        better = cost < best_cost
        best_cost[better], best_dir[better] = cost[better], d_index
    union = np.zeros(flat.size, dtype=bool)
    for d_index, (_, v) in enumerate(law):
        rows = np.flatnonzero(best_dir == d_index)
        if not len(rows):
            continue
        points = ijk[rows][:, None, :] + steps[None, :, None] * (inverse @ v)[None, None, :]
        index = np.rint(points).astype(int)
        inside = np.all((index >= 0) & (index < anatomy.shape), axis=-1)
        index = index[inside]
        cells = np.ravel_multi_index(tuple(index.T), anatomy.shape)
        union[cells[flat[cells]]] = True
    extra = {k: float(np.count_nonzero(union & m.ravel())) for k, m in kinds.items()}
    tract = np.zeros(flat.size, dtype=bool)
    for cells in anatomy.tract_cells.values():
        tract[cells] = True
    extra['tractEstimateUnion'] = float(np.count_nonzero(union & tract))
    return {'wallCells': int(len(wall)), 'unseeableUnderLawFraction': float(len(hidden) / max(len(wall), 1)),
            'capFraction': readiness.MAX_UNSEEABLE_WALL_FRACTION,
            'unseeableWithAngledOpticsFraction': {f'{t:g}deg': f for t, f in by_tilt.items() if t > 30.},
            'sightlineRemovalForEveryUnseeableCellMm3': extra,
            'meaning': 'retained tissue crossed by the cheapest law-admissible sightline to each unseeable wall cell; '
                       'removing it (a wider corticotomy, overhang resection or durotomy) would let the law see the '
                       'wall; tract figures are estimate membership, function UNKNOWN; retraction has no declared law'}


def _shift(mask, cells, axis):
    from resectionlab.surgical_access_strategy import _shift as shift
    return shift(mask, cells, axis)


def truth_draws(anatomy, cavity, seeds):
    """The executed cavity scored under draws of the declared hidden-truth distribution (privileged)."""
    from resectionlab.surgical_operator_env import TruthDistribution
    lesion_ids = sorted({int(v) for v in np.unique(anatomy.labels[anatomy.tumour])})
    truth = TruthDistribution(lesion_labels=tuple(lesion_ids), background_label=0)
    inverse = np.asarray(anatomy.scene.inverse, float)[:3, :3]
    families = {}
    for name, cells in anatomy.tract_cells.items():
        mask = families.setdefault(name.replace(' (tract)', ''), np.zeros(anatomy.labels.size, dtype=bool))
        mask[cells] = True
    rows = []
    for seed in seeds:
        draw = truth.sample(seed)
        lesion = _shift(anatomy.tumour, draw['lesionShiftCells'], 2)
        filled = ndimage.binary_fill_holes(lesion)
        offset = np.rint(inverse @ np.asarray(draw['registrationOffsetMm'])).astype(int)
        moved = cavity
        for axis, cells in enumerate(offset):
            if cells:
                moved = _shift(moved, -cells, axis)
        brain = anatomy.brain | anatomy.tumour
        row = {'seed': seed, 'lesionShiftCells': draw['lesionShiftCells'], 'tractShiftCells': draw['tractShiftCells'],
               'registrationMm': round(float(np.linalg.norm(draw['registrationOffsetMm'])), 2),
               'lesionRemovedMm3': float(np.count_nonzero(moved & lesion)),
               'lesionResidualMm3': float(np.count_nonzero(lesion & ~moved)),
               'nonTargetCortexMm3': float(np.count_nonzero(moved & anatomy.cortex & ~lesion)),
               'nonTargetWhiteMatterMm3': float(np.count_nonzero(moved & anatomy.white & ~lesion)),
               'nonTargetOtherBrainMm3': float(np.count_nonzero(moved & brain & ~anatomy.cortex & ~anatomy.white & ~lesion)),
               'vesselEstimateMm3': float(np.count_nonzero(moved & anatomy.vessel)), 'tract': {}}
        for family, mask in families.items():
            shifted = _shift(mask.reshape(anatomy.shape), draw['tractShiftCells'], 2)
            inside = float(np.count_nonzero(moved & shifted & filled))
            outside = float(np.count_nonzero(moved & shifted & ~filled))
            if inside or outside:
                row['tract'][family] = {'insideLesionMm3': inside, 'outsideLesionMm3': outside}
        row['tractOutsideUnionMm3'] = float(np.count_nonzero(
            moved & ~filled & _shift(np.any([m.reshape(anatomy.shape) for m in families.values()], axis=0),
                                     draw['tractShiftCells'], 2)))
        rows.append(row)
    keys = ('lesionRemovedMm3', 'lesionResidualMm3', 'nonTargetCortexMm3', 'nonTargetWhiteMatterMm3',
            'tractOutsideUnionMm3', 'vesselEstimateMm3')
    summary = {k: {'median': float(np.median([r[k] for r in rows])), 'min': float(min(r[k] for r in rows)),
                   'max': float(max(r[k] for r in rows))} for k in keys}
    return {'provenance': truth.provenance, 'privileged': True, 'seeds': list(seeds), 'summary': summary, 'rows': rows,
            'limit': 'the executed cavity is moved by each draw; the controller is not re-run under the draw'}


def evaluate(package, seeds_sets, *, receipt_note=None):
    """Debrief (hidden truth, after the run) of one recorded arm's endpoint package."""
    from engine_segment_bench import expected_ids, load_package, start_from_checkpoint
    from resectionlab.surgical_access_strategy import Anatomy
    from resectionlab import surgical_access_planning_v2 as v2
    from resectionlab.surgical_functional_mapping import membership_harm
    began = perf_counter()
    scene, record, branch = load_package(package)
    engine, position = start_from_checkpoint(scene, record, package, expected_ids(package, record))
    anatomy = Anatomy(scene)
    removed = np.zeros(anatomy.labels.size, dtype=bool)
    removed[np.asarray(engine.state['removed'], dtype=np.int64)] = True
    removed = removed.reshape(anatomy.shape)
    cavity = removed & (anatomy.brain | anatomy.tumour | anatomy.vessel)
    opened = v2.recorded_opening(anatomy)
    metrics = engine.metrics()
    harm = membership_harm(engine)
    up = np.array([0., 0., 1.])
    frazier = v2.frazier_reach(anatomy, cavity, opened, up, stride=1)
    witness = json.loads(Path(package).with_suffix('.json').read_text())
    state = next((row['resectionState'] for row in reversed(witness['actions']) if 'resectionState' in row), {})
    result = {'package': str(Path(package).resolve()), 'position': position, 'stateId': engine.state_id,
              'sceneId': scene.identity, 'tumourMm3': anatomy.tumour_mm3, 'plannedExtentMm3': anatomy.extent_mm3,
              'wholeCell': {'tumourRemovedMm3': float(np.count_nonzero(removed & anatomy.tumour)),
                            'plannedExtentRemovedMm3': float(np.count_nonzero(removed & anatomy.extent)),
                            'cortexMm3': float(np.count_nonzero(removed & anatomy.cortex & ~anatomy.tumour)),
                            'whiteMatterMm3': float(np.count_nonzero(removed & anatomy.white & ~anatomy.tumour)),
                            'vesselEstimateMm3': float(np.count_nonzero(removed & anatomy.vessel)),
                            'boneMm3': float(np.count_nonzero(removed & anatomy.bone)),
                            'duraMm3': float(np.count_nonzero(removed & anatomy.dura))},
              'metrics': {k: metrics.get(k) for k in ('targetRemovedMm3', 'nonTargetRemovedMm3', 'bloodLossMm3',
                                                      'vesselEncounters', 'elapsedSeconds', 'removedByLabelMm3')
                          if k in metrics},
              'injury': {k: v for k, v in metrics.items() if 'njury' in k},
              'tractMembershipRemoval': {'provenance': 'estimated', 'function': 'UNKNOWN',
                                         'tracts': {t['regionName']: {k: t[k] for k in ('family', 'insideTargetMm3',
                                                                                         'outsideTargetMm3')}
                                                    for t in harm['tracts'].values() if t['removedMm3'] > 0}},
              'readiness': readiness_needs(anatomy, cavity, opened),
              'liquid': v2.pool(anatomy, cavity, up, frazier),
              'stop': state.get('stop'), 'strategy': state.get('strategy', {}).get('operator', 'pivot-fan-v1'),
              'closedPatches': len(state.get('closedPatches', ())), 'closedSectors': len(state.get('closedSectors', ())),
              'linesAdmitted': len(state.get('lineAdmission', ())),
              'linesRefused': sum(len(r['lines']) for r in state.get('lineRefusals', ())),
              'truth': {name: truth_draws(anatomy, cavity, seeds) for name, seeds in seeds_sets.items()},
              'evaluationSeconds': None}
    result['evaluationSeconds'] = round(perf_counter() - began, 1)
    return result


def summarize(evaluation, labels):
    """Markdown tables of the evaluated arms (labels: one name per arm, in order)."""
    arms = evaluation['arms']
    lines = ['| Arm | Tumour removed mm³ (% lesion) | Planned extent removed (%) | Cortex / WM mm³ | Tract membership '
             'in / out of lesion mm³ (estimated) | Blood loss mm³ | Vessel encounters | Wall unseeable (law) | '
             'Pool reached | Stop |', '|' + ' --- |' * 10]
    for name, arm in zip(labels, arms):
        w = arm['wholeCell']
        tracts = arm['tractMembershipRemoval']['tracts'].values()
        inside = sum(t['insideTargetMm3'] for t in tracts)
        outside = sum(t['outsideTargetMm3'] for t in tracts)
        m = arm['metrics']
        stop = (arm.get('stop') or {}).get('reason', '–')
        lines.append(f"| {name} | {w['tumourRemovedMm3']:,.0f} ({100 * w['tumourRemovedMm3'] / arm['tumourMm3']:.1f}) | "
                     f"{w['plannedExtentRemovedMm3']:,.0f} ({100 * w['plannedExtentRemovedMm3'] / arm['plannedExtentMm3']:.1f}) | "
                     f"{w['cortexMm3']:,.0f} / {w['whiteMatterMm3']:,.0f} | {inside:,.0f} / {outside:,.0f} | "
                     f"{m.get('bloodLossMm3', 0):,.0f} | {m.get('vesselEncounters', '–')} | "
                     f"{arm['readiness']['unseeableUnderLawFraction']:.3f} | "
                     f"{arm['liquid'].get('poolReachedFraction') or 0:.2f} | {stop} |")
    lines += ['', '| Arm | Draws | Lesion removed mm³ median [min–max] | Lesion residual | Cortex | White matter | '
              'Tract outside lesion (union) |', '|' + ' --- |' * 7]
    for name, arm in zip(labels, arms):
        for key, block in arm['truth'].items():
            q = block['summary']
            cell = lambda k: f"{q[k]['median']:,.0f} [{q[k]['min']:,.0f}–{q[k]['max']:,.0f}]"  # noqa: E731
            lines.append(f"| {name} | {key} ({block['seeds'][0]}–{block['seeds'][-1]}) | {cell('lesionRemovedMm3')} | "
                         f"{cell('lesionResidualMm3')} | {cell('nonTargetCortexMm3')} | {cell('nonTargetWhiteMatterMm3')} | "
                         f"{cell('tractOutsideUnionMm3')} |")
    lines += ['', '| Arm | Wall cells | Unseeable: law (≤30°) | to 40° | to 50° | to 60° | Sightline removal for every '
              'unseeable cell: tumour / cortex / WM / tract union / retained dura or bone mm³ |', '|' + ' --- |' * 7]
    for name, arm in zip(labels, arms):
        r = arm['readiness']
        a = r['unseeableWithAngledOpticsFraction']
        x = r['sightlineRemovalForEveryUnseeableCellMm3']
        lines.append(f"| {name} | {r['wallCells']:,} | {r['unseeableUnderLawFraction']:.3f} | {a['40deg']:.3f} | "
                     f"{a['50deg']:.3f} | {a['60deg']:.3f} | {x['tumour']:,.0f} / {x['cortex']:,.0f} / "
                     f"{x['whiteMatter']:,.0f} / {x['tractEstimateUnion']:,.0f} / {x['retainedDuraOrBone']:,.0f} |")
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    at = commands.add_parser('checkpoint-at')
    at.add_argument('package', type=Path)
    at.add_argument('--position', type=int, required=True)
    at.add_argument('--name', required=True)
    at.add_argument('--output', required=True)
    ev = commands.add_parser('evaluate')
    ev.add_argument('packages', type=Path, nargs='+')
    ev.add_argument('--output', type=Path, required=True)
    sm = commands.add_parser('summarize')
    sm.add_argument('evaluation', type=Path)
    sm.add_argument('--labels', nargs='+', required=True)
    args = parser.parse_args()
    if args.command == 'checkpoint-at':
        checkpoint_at(args.package, args.position, args.name, args.output)
    elif args.command == 'summarize':
        print(summarize(json.loads(args.evaluation.read_text()), args.labels))
    elif args.command == 'evaluate':
        rows = []
        for package in args.packages:
            rows.append(evaluate(package, {'paired': range(1, 9), 'negativeControl': range(9, 17)}))
            print(json.dumps({k: rows[-1][k] for k in ('package', 'position', 'wholeCell', 'stop')}), flush=True)
        args.output.write_text(json.dumps({'schema': 'resectionlab.access-v2-evaluation.v1', 'arms': rows},
                                          indent=1, allow_nan=False, default=lambda o: list(o)) + '\n')


if __name__ == '__main__':
    main()
