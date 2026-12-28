#!/usr/bin/env python3
"""Bind estimated source centrelines to a new intact host rehearsal package."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from resectionlab.core import array_digest, thaw_json
from resectionlab.imaging import load_case, read_case_artifacts, save_case
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import from_case
from resectionlab.surgical_source_surfaces import ASSET_NAME, read_asset, sha256_file, write_asset
from resectionlab import surgical_vascular_graph as graph, surgical_vessel_lumen as lumen

PREFIX = 'vessels.'
RESEARCH_GRADIENT = 'local-assumed-pressure-gradient-v1'
EQUAL_PRESSURE = 'local-assumed-equal-pressure-control-v1'
SOURCE_KIND_ESTIMATES = {0: 'unknown', 1: 'artery proximity estimate', 2: 'vein proximity estimate'}


def write(path, content):
    path.write_text(json.dumps(content, indent=2, allow_nan=False)+'\n')


def declare_geometry(scene, asset, asset_sha):
    arrays = asset['arrays']
    points = arrays[PREFIX+'centrelinePoints']
    radii = arrays[PREFIX+'centrelineRadii']
    offsets = arrays[PREFIX+'centrelineOffsets']
    support = arrays[PREFIX+'segmentSupport']
    wall_cells = arrays[PREFIX+'wallCells']
    wall_paths = arrays[PREFIX+'wallSegment']
    vessel_ids = [r['id'] for r in scene.regions if r['material'] == 'vessel']
    available = np.isin(scene.labels.ravel(), vessel_ids)
    valid = (wall_cells >= 0) & (wall_cells < scene.labels.size)
    pairs = np.unique(np.column_stack((wall_cells[valid], wall_paths[valid])), axis=0)
    pairs = pairs[available[pairs[:, 0]]]
    claims = Counter(pairs[:, 0].tolist())
    result = []
    for index, (first, end) in enumerate(zip(offsets, offsets[1:])):
        samples = points[first:end].astype(float)
        values = radii[first:end].astype(float)
        ijk = samples @ scene.inverse[:3, :3].T + scene.inverse[:3, 3]
        if (support[index] or len(samples) < 2 or len(samples) > 512
                or np.any((ijk < -.5) | (ijk >= np.array(scene.shape)-.5))
                or np.any(np.linalg.norm(np.diff(samples, axis=0), axis=1) <= 1e-5)):
            continue
        ids = sorted(int(cell) for cell, _ in pairs[pairs[:, 1] == index] if claims[cell] == 1)
        if not ids:
            continue
        distance, closest = cKDTree(scene.points(ids)).query(samples)
        owners = [ids[i] if d <= r+float(np.linalg.norm(scene.spacing)/2) else None
                  for d, i, r in zip(distance, closest, values)]
        if not any(c is not None for c in owners):
            continue
        result.append({'id': f'path-{index}', 'sourcePathIndex': index, 'pointsRasMm': samples.tolist(),
                       'lumenRadiiMm': values.tolist(), 'wallThicknessMm': lumen.WALL_THICKNESS_MM,
                       'wallOwnerCells': ids, 'sourceCells': owners, 'kind': 'unknown',
                       'flowEdgeId': None, 'hydraulicArcMm': None})
    return {'schema': lumen.SCHEMA, 'source': {
            'assetSha256': asset_sha,
            'centrelineSha256': asset['header']['arrays'][PREFIX+'centrelinePoints']['sha256'],
            'calibreBasis': ('Nominal lumen estimated from the registered source vessel model fits; '
                             'segmentation and calibre are unreviewed.'),
            'wallBasis': 'Assumed uniform 0.15 mm wall for engineering controls; patient wall thickness is unknown.'},
            'coverage': {'sourcePaths': len(support), 'boundPaths': len(result), 'excludedPaths': len(support)-len(result)},
            'segments': result}


def assumed_hydraulics(scene, path, face, arc, scenario):
    points, radii = np.asarray(path['pointsRasMm']), np.asarray(path['lumenRadiiMm'])
    stations = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    start, end = arc
    if not 0. <= start < end <= stations[-1]:
        raise ValueError('The assumed hydraulic interval must lie along the fitted source path.')
    if (len(face) != 2 or any(c not in path['wallOwnerCells'] for c in face)
            or int(np.abs(np.diff(np.array(np.unravel_index(face, scene.shape)).T, axis=0)).sum()) != 1):
        raise ValueError('The declared cut face must join neighboring direct wall owners of the selected path.')
    mid = scene.points(face).mean(axis=0)
    spans = np.diff(points, axis=0)
    fractions = np.clip(np.einsum('ij,ij->i', mid-points[:-1], spans)/np.sum(spans*spans, axis=1), 0., 1.)
    i = int(np.argmin(np.linalg.norm(points[:-1]+spans*fractions[:, None]-mid, axis=1)))
    cut_at = stations[i]+fractions[i]*(stations[i+1]-stations[i])
    if not start < cut_at < end:
        raise ValueError('The assumed hydraulic interval must contain the projected cut face.')
    # A declared laminar resistance with positive radii and separately assumed
    # terminal resistors. The isolated branch is not a patient flow estimate.
    source = 'Assumed research local pressure boundaries, viscosity and terminal resistance; no patient flow calibration.'
    before = lumen.axial_resistance(points, radii, start, cut_at)
    after = lumen.axial_resistance(points, radii, cut_at, end)
    conduit = 1./(before+after)
    terminal = .004  # mm³/(Pa·s); unresolved continuation modeled by an explicit resistor.
    inlet, outlet = (1100., 900.) if scenario == RESEARCH_GRADIENT else (1000., 1000.)
    signed = (inlet-outlet)/(2./terminal+1./conduit)
    compliance = .02
    path['flowEdgeId'] = path['id']
    path['hydraulicArcMm'] = [start, end]
    return {'schema': graph.SCHEMA, 'provenance': {'kind': 'assumed-research', 'description': scenario+': '+source},
        'coverage': {'sourceCaseId': scene.source['caseId'], 'status': 'partial-acquired',
                     'missing': ['Patient pressure, blood flow, vessel type, connected branches, collateral supply and territories']},
        'fieldPressurePa': 0., 'compressionForceN': 1., 'coagulationDose': 2., 'clotRatePerSecond': 0.,
        'nodes': [{'id': 'upstream', 'complianceMm3PerPa': compliance,
                   'initialStorageMm3': compliance*(inlet-signed/terminal), 'source': source},
                  {'id': 'downstream', 'complianceMm3PerPa': compliance,
                   'initialStorageMm3': compliance*(outlet+signed/terminal), 'source': source}],
        'edges': [{'id': path['id'], 'from': 'upstream', 'to': 'downstream', 'kind': 'uncertain',
                   'conductanceMm3PerPaS': conduit, 'sourceCells': face[:], 'sourceFace': face,
                   'woundConductanceMm3PerPaS': [1./before, 1./after], 'source': source}],
        'boundaries': [{'id': key, 'node': node, 'pressurePa': pressure, 'conductanceMm3PerPaS': terminal,
                        'source': source} for key, node, pressure in
                       (('inlet', 'upstream', inlet), ('outlet', 'downstream', outlet))], 'regions': []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('asset', type=Path)
    parser.add_argument('landmarks', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--assumed-perfusion-path', type=int)
    parser.add_argument('--perfusion-face', type=int, nargs=6, metavar='IJK')
    parser.add_argument('--perfusion-arc-mm', type=float, nargs=2, metavar='MM')
    parser.add_argument('--scenario', choices=(RESEARCH_GRADIENT, EQUAL_PRESSURE), default=RESEARCH_GRADIENT)
    parser.add_argument('--local-wall-support', action=argparse.BooleanOptionalAction, default=True,
                        help='Require local source ownership by default. Opt out only to reproduce a historical V1 control.')
    parser.add_argument('--localize-end-clipping', action='store_true',
                        help='Limit a fitted end plane to the adjacent run of the vessel where it was measured.')
    parser.add_argument('--require-instrument-purchase', action='store_true',
                        help='Require tissue at the suction mouth and retained flap bone at both holder jaws.')
    parser.add_argument('--bone-holder-route', type=Path,
                        help='Attach a planned stock-holder pose explicitly bound to the prepared case and scene.')
    parser.add_argument('--track-field-composition', action='store_true',
                        help='Track whether the entire free liquid inventory has a known modeled blood source.')
    args = parser.parse_args()
    if args.bone_holder_route and not args.require_instrument_purchase:
        parser.error('A planned opposed holder route requires --require-instrument-purchase.')
    if args.localize_end_clipping and not args.local_wall_support:
        parser.error('Local end clipping requires local wall support.')
    if ((args.assumed_perfusion_path is None) != (args.perfusion_face is None)
            or (args.assumed_perfusion_path is None) != (args.perfusion_arc_mm is None)):
        parser.error('Assumed perfusion requires a path, two source IJK cut-face cells and an axial interval.')
    output = args.output.resolve()
    if not output.is_relative_to(ROOT/'testcases/outputs'):
        parser.error('Choose a new local testcases/outputs directory.')
    proof = bind_vessel_lumens(args.source, args.asset, args.landmarks, output,
                              local_wall_support=args.local_wall_support, localize_end_clipping=args.localize_end_clipping,
                              require_instrument_purchase=args.require_instrument_purchase, bone_holder_route=args.bone_holder_route,
                              track_field_composition=args.track_field_composition, assumed_perfusion_path=args.assumed_perfusion_path,
                              perfusion_face=args.perfusion_face, perfusion_arc_mm=args.perfusion_arc_mm, scenario=args.scenario)
    print(json.dumps(proof, indent=2), flush=True)


def bind_vessel_lumens(source, asset_path, landmarks_path, output, *, local_wall_support=True,
                      localize_end_clipping=False, require_instrument_purchase=False, bone_holder_route=None,
                      track_field_composition=False, assumed_perfusion_path=None, perfusion_face=None,
                      perfusion_arc_mm=None, scenario=RESEARCH_GRADIENT, check=lambda: None):
    case = load_case(source)
    check()
    toolbox = read_case_artifacts(source)['surgical_toolbox']
    if toolbox['position'] != 0 or any(b['actions'] for b in toolbox['branches'].values()):
        raise ValueError('Start with an intact host source, preserving the historical workspace and its replay.')
    original = from_case(case, toolbox['mapping'])
    properties = thaw_json(case.metadata)['surgical_properties']
    host = properties['hostRehearsalV1']
    exposure = properties['operativeExposureV1']
    if require_instrument_purchase:
        from resectionlab import surgical_bone_holder_contact as holder, surgical_suction_traction as traction
        suction = properties.get(traction.PROPERTY, {})
        if exposure.get('instrumentGeometryRevision') != 3 or suction.get('schema') != traction.SCHEMA:
            parser.error('Instrument purchase requires a revision 3 operative assembly and a v2 suction profile.')
        exposure[holder.REVISION] = 1
        suction['acquisitionRevision'] = traction.ACQUISITION_REVISION
    if track_field_composition:
        from resectionlab import surgical_field_composition
        if 'vesselBleedingV1' not in properties:
            parser.error('Field composition requires a declared bleeding model.')
        exposure['fieldCompositionRevision'] = surgical_field_composition.REVISION
    asset = read_asset(asset_path, case_hash=case.semantic_hash, host_case_hash=host['hostCaseHash'])
    check()
    header = asset['header']
    if header['workingGrid']['shape'] != list(original.shape) or not np.array_equal(header['workingGrid']['affine'], original.affine):
        raise ValueError('The source centreline asset and intact case do not share the exact working grid.')
    marks = json.loads(landmarks_path.read_bytes())
    if marks['caseHash'] != case.semantic_hash or marks['sceneId'] != original.identity:
        raise ValueError('The landmarks do not bind to this intact source.')
    original_asset_sha = sha256_file(asset_path)
    properties[lumen.PROPERTY] = declare_geometry(original, asset, original_asset_sha)
    check()
    if local_wall_support:
        properties[lumen.PROPERTY][lumen.LOCAL_SUPPORT_REVISION] = 1
    if localize_end_clipping:
        properties[lumen.PROPERTY]['localizedEndClippingRevision'] = 1
    if assumed_perfusion_path is not None:
        selected = [r for r in properties[lumen.PROPERTY]['segments'] if r['sourcePathIndex'] == assumed_perfusion_path]
        if not selected:
            raise ValueError('The intended research perfusion path did not qualify for the source binding.')
        face = [int(np.ravel_multi_index(x, original.shape)) for x in np.reshape(perfusion_face, (2, 3))]
        properties[graph.PROPERTY] = assumed_hydraulics(original, selected[0], face, perfusion_arc_mm, scenario)
    metadata = {**thaw_json(case.metadata), 'surgical_properties': properties}
    suffix = '-VESSEL-LUMEN-LOCAL-SUPPORT' if local_wall_support else '-VESSEL-LUMEN'
    if require_instrument_purchase:
        suffix += '-TOOL-PURCHASE'
    if track_field_composition:
        suffix += '-FIELD-SOURCE'
    if localize_end_clipping:
        suffix += '-LOCAL-ENDS'
    updated = replace(case, case_id=case.case_id+suffix, revision=case.revision+1, metadata=metadata)
    scene = from_case(updated, toolbox['mapping'])
    old_labels, new_labels = map(array_digest, (original.labels, scene.labels))
    if old_labels != new_labels or not np.array_equal(original.affine, scene.affine):
        raise ValueError('The derivative must preserve the source material labels and physical frame.')
    engine = SurgicalEngine(scene)
    record = {'mapping': scene.regions, 'branches': {'main': engine.snapshot()}, 'branchId': 'main', 'position': 0,
              'parents': {'main': None}, 'timeline': {'main': []}}
    # A previous plan can belong to different geometry or contact mechanics.
    # Attach only a plan explicitly bound to the new derivative.
    marks.pop('boneHolderPurchaseV1', None)
    if bone_holder_route:
        from host_rehearsal_frame import validate_bone_holder_plan
        marks['boneHolderPurchaseV1'] = validate_bone_holder_plan(
            json.loads(bone_holder_route.read_bytes()), updated.semantic_hash, scene.identity,
            scene.properties['operativeExposureV1']['bodies']['bone']['cells'])
    output.mkdir(parents=True, exist_ok=False)
    package = save_case(updated, output/'host-rehearsal.ressectionlab', artifacts={'surgical_toolbox': record})
    check()
    write(output/'landmarks.json', {**marks, 'caseHash': updated.semantic_hash,
                                    'sceneId': scene.identity, 'sourceCaseId': updated.case_id})
    rebound = {**header, 'operativeCaseId': updated.case_id, 'operativeCaseHash': updated.semantic_hash}
    derivative = output/ASSET_NAME
    write_asset({'header': rebound, 'arrays': asset['arrays']}, derivative)
    check()
    verified = read_asset(derivative, case_hash=updated.semantic_hash, host_case_hash=host['hostCaseHash'])
    if verified['header']['arrays'] != header['arrays']:
        raise ValueError('Source surface array digests changed during derivative binding.')
    write(derivative.with_suffix('.header.json'), verified['header'])
    codes = asset['arrays'][PREFIX+'segmentKind']
    path_estimates = [{'sourcePathIndex': row['sourcePathIndex'], 'sourceCode': int(codes[row['sourcePathIndex']]),
                       'sourceIdentityEstimate': SOURCE_KIND_ESTIMATES[int(codes[row['sourcePathIndex']])],
                       'modeledVesselKind': row['kind']}
                      for row in properties[lumen.PROPERTY]['segments'] if codes[row['sourcePathIndex']] != 0]
    proof = {'sourcePackageSha256': sha256_file(source), 'derivativePackageSha256': sha256_file(package),
             'sourceCaseHash': case.semantic_hash, 'caseHash': updated.semantic_hash, 'sceneId': scene.identity,
             'sourceAssetSha256': original_asset_sha, 'derivativeAssetSha256': sha256_file(derivative),
             'unchangedCategoricalLabelsDigest': new_labels, 'coverage': properties[lumen.PROPERTY]['coverage'],
             'sourceKindEstimates': path_estimates,
             'localWallSupportRevision': 1 if local_wall_support else None,
             'contactSupportPolicy': 'local-source-ownership' if local_wall_support else 'historical-v1-control',
             'assumedPerfusionPath': assumed_perfusion_path,
             'scenario': scenario if assumed_perfusion_path is not None else None}
    if require_instrument_purchase:
        proof['instrumentPurchase'] = {'boneHolderContactRevision': 1, 'suctionAcquisitionRevision': 1}
    if track_field_composition:
        proof['fieldCompositionRevision'] = 1
    if localize_end_clipping:
        proof['localizedEndClippingRevision'] = 1
    if bone_holder_route:
        proof['boneHolderRouteSha256'] = sha256_file(bone_holder_route)
    write(output/'vessel-lumen-preparation.json', proof)
    return proof


if __name__ == '__main__':
    main()
