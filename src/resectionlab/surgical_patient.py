"""Memory-bounded research derivative of explicitly selected patient annotations.

The source collection is read-only. Unreviewed registration requires an explicit
opt-in; its status and evidence are copied verbatim, never promoted to reviewed.
"""
from __future__ import annotations

import copy
import hashlib
import itertools
import json
from pathlib import Path
from urllib.parse import quote
import nibabel as nib
import numpy as np
from scipy.ndimage import affine_transform
from .core import CaseData, SourceRef, array_digest
from .imaging import save_case
from .patient_anatomy import PatientImagingCollection, file_hash

ORDER = ('brain', 'tumor', 'bone', 'vessels')
MATERIAL = {'brain': 'soft_tissue', 'tumor': 'tumor', 'bone': 'bone', 'vessels': 'vessel'}
COLORS = {'brain': '#c799b0', 'tumor': '#db6b95', 'bone': '#e5d6b8', 'vessels': '#e7645c'}
ANATOMY_KINDS = {'brain': 'brain', 'bone': 'skull', 'tumor': 'tumor', 'vessels': 'vessels'}
COVERAGE = {
    'brain': 'Brain extraction estimate; boundary and tumor-distorted regions unreviewed.',
    'bone': 'CT bone-density estimate includes teeth and other bone; skull boundary and registration unreviewed.',
    'tumor': 'Tumor proposal without supplied ground-truth annotation; extent and boundaries unreviewed.',
    'vessels': 'Experimental structural-MRI vessel estimate; vascular completeness and small branches unvalidated.',
}


_OBSERVED_REHEARSAL_EVIDENCE = {'observed_source_annotation', 'supplied_annotation'}
_REHEARSAL_EVIDENCE = _OBSERVED_REHEARSAL_EVIDENCE | {'image_derived_estimate'}
_ANGIOGRAPHY = {'TOF', 'MRA', 'CTA'}
_HEAD_ROLE_CODES = {
    'skin': (911, 'Skin'), 'cortical_bone': (915, 'Bone-Cortical'), 'cancellous_bone': (916, 'Bone-Cancellous'),
    'cortex': (3, 'Cerebral-Cortex'), 'white': (2, 'Cerebral-White-Matter'), 'deep': (10, 'Deep-Gray-Matter'),
    'cerebellum': (8, 'Cerebellum-Cortex'), 'brainstem': (16, 'Brain-Stem'), 'csf': (24, 'CSF'),
    'subcutaneous': (907, 'Other-Tissues'), 'extracranial': (908, 'Extracranial-Tissue'), 'air': (901, 'Air-Internal'),
}


def _evidence(row):
    return row.get('provenance', {}).get('kind')


def _head_role(row):
    provenance = row.get('provenance', {})
    ontology = provenance.get('label_ontology', {})
    if not isinstance(ontology, dict):
        ontology = {}
    role = provenance.get('anatomical_role') or ontology.get('role')
    if isinstance(role, str) and role in _HEAD_ROLE_CODES:
        return role
    kind = row['kind']
    if kind in {'artery', 'vein', 'vessels', 'tumor', 'edema', 'tract', 'dura'}:
        return None
    label = str(ontology.get('name') or ontology.get('meaning') or row['label']).lower().replace('-', ' ')
    if kind in ('scalp', 'skin') or label == 'skin':
        return 'skin'
    if kind == 'skull' or (kind == 'bone' and ('skull' in label or 'calvarial' in label)):
        return 'cancellous_bone' if 'cancellous' in label else 'cortical_bone'
    if kind == 'csf' or 'csf' in label or 'ventricle' in label or ' vent' in label:
        return 'csf'
    if kind == 'brainstem':
        return 'brainstem'
    if kind.startswith('cerebellar') or 'cerebellum' in label:
        return 'cerebellum'
    if kind in ('cortex', 'cerebral-cortex') or 'cerebral cortex' in label:
        return 'cortex'
    if kind in ('white-matter', 'cerebral-white-matter') or 'cerebral white matter' in label or 'wm hypointensities' in label:
        return 'white'
    if kind == 'brain-region':
        return 'deep'
    if isinstance(ontology.get('name'), str) and kind == 'context':
        portable = ontology['name'].replace(' ', '-')
        from .surgical_host_rehearsal import host_role
        return host_role('label', {'kind': 'context', 'label': portable})
    return None


def _rehearsal_head(collection, reference_id, layers):
    from .host_conversion import head_layer
    from .surgical_host_rehearsal import host_role

    groups = {}
    for row in layers:
        role = _head_role(row)
        if role and _evidence(row) in _REHEARSAL_EVIDENCE:
            key = (row['source_series'], row['data']['sha256'])
            groups.setdefault(key, []).append((row, role))
    required = {'skin', 'cortical_bone', 'cortex', 'white'}
    ordered = sorted(groups.values(), key=lambda rows: (
        -len(required & {role for _, role in rows}), rows[0][0]['source_series'] != reference_id,
        -len(rows), rows[0][0]['id'],
    ))
    selected, used = [], set()
    for group in ordered:
        sid = group[0][0]['source_series']
        try:
            matrix = collection.registration_matrix(sid, require_geometry=True)
            collection.require_native_geometry(group[0][0])
        except (ValueError, OSError):
            continue
        selected.extend((row, role, matrix) for row, role in group if role not in used)
        used.update(role for _, role in group)
    if not reference_id or not {'skin', 'cortical_bone'} <= used:
        raise ValueError('A full-head reconstruction with scalp and skull is needed for this opening. '
                         'A defaced or brain-only scan cannot supply it. Rehearsal without a skull opening is unavailable.')
    if not required <= used:
        raise ValueError('Rehearsal needs labeled cerebral cortex and white matter. Prepare those brain tissues in Anatomy '
                         'and align their source scan in Scans before preparing rehearsal.')
    names, members, origins = {}, [], {}
    for row, role, matrix in selected:
        code = row['label_value']
        ontology = row['provenance'].get('label_ontology', {})
        name = ontology.get('name') if isinstance(ontology, dict) else None
        declared = {code: (name.replace(' ', '-'), row['color'])} if isinstance(name, str) else {}
        if code in declared and code not in names and host_role(f'head_{code}', head_layer(code, declared)) == role:
            names.update(declared)
        else:
            code, label = _HEAD_ROLE_CODES[role]
            if code in origins and origins[code] != _evidence(row):
                continue
            names.setdefault(code, (label, row['color']))
        origins[code] = _evidence(row)
        members.append((row, code, matrix))
    head = {**selected[0][0], 'rehearsal_members': members, 'rehearsal_roles': used}
    return head, names


def rehearsal_inputs(collection, target_layer_id=None, *, vessel_layer_id=None):
    """Resolve patient-owned evidence in the native reference frame."""
    document = collection.document
    reference_id = document.get('reference_series')
    layers = [row for row in document['layers'] if row.get('availability', 'available') == 'available']
    head, names = _rehearsal_head(collection, reference_id, layers)
    tumors = [row for row in layers if row['kind'] == 'tumor'
              and _evidence(row) in _REHEARSAL_EVIDENCE]
    if target_layer_id is None:
        supplied = [row for row in tumors if _evidence(row) in _OBSERVED_REHEARSAL_EVIDENCE]
        targets = supplied or tumors
    else:
        targets = [row for row in tumors if row['id'] == target_layer_id]
    if len(targets) != 1:
        if len(targets) > 1:
            raise ValueError('Select one lesion in Plan to prepare an opening around it.')
        raise ValueError('A lesion annotation or model estimate is needed to locate the working field.')

    vessels = [row for row in layers if row['kind'] in {'vessels', 'artery', 'vein'}
               and _evidence(row) in _REHEARSAL_EVIDENCE
               and collection.series(row['source_series'])['modality'] in _ANGIOGRAPHY
               and (vessel_layer_id is None or row['id'] == vessel_layer_id)]
    reference = collection.series(reference_id)
    try:
        collection.require_native_geometry(reference)
    except (ValueError, OSError) as error:
        raise ValueError('The full-head scan needs usable geometry in millimeters.') from error
    selected = []
    for row in [targets[0], *(vessels if len(vessels) == 1 else ())]:
        try:
            collection.require_native_geometry(row)
            matrix = collection.registration_matrix(row['source_series'], require_geometry=True)
        except (ValueError, OSError) as error:
            if row is not targets[0] and vessel_layer_id is None:
                continue
            raise ValueError(f'Align {row["label"]} to the full-head scan in Scans before preparing rehearsal.') from error
        selected.append((row, matrix, 'observed' if _evidence(row) in _OBSERVED_REHEARSAL_EVIDENCE else 'estimated'))
    if vessel_layer_id not in (None, '') and len(selected) == 1:
        raise ValueError('The selected vessel layer has no usable angiography evidence. Select another vessel layer or continue with vessels unknown.')
    return reference, head, names, selected


def prepare_rehearsal_host(collection, inputs, output, *, check):
    """Materialize the already-admitted native arrays for the existing host converter."""
    import re
    from .host_conversion import EDEN_INTRACRANIAL_VESSELS, save_host

    reference, head, names, selected = inputs
    output.mkdir(parents=True, exist_ok=True)

    def volume(name, data, affine):
        check()
        path = output / f'{name}.nii.gz'
        image = nib.Nifti1Image(data, affine)
        image.header.set_xyzt_units('mm')
        nib.save(image, path)
        return path

    original = collection.path(reference['original']['path'])
    if original.name.lower().endswith(('.nii', '.nii.gz')):
        if file_hash(original, check=check) != reference['original']['sha256']:
            raise ValueError('The full-head scan has changed since it was added to the study.')
        structural = original
    else:
        structural = volume('reference', collection.array(reference['data'], check=check), reference['affine'])
    from collections import defaultdict

    members = head['rehearsal_members']
    groups = defaultdict(list)
    for layer, code, matrix in members:
        groups[(layer['source_series'], layer['data']['sha256'])].append((layer, code, matrix))
    grid_affine = members[0][2] @ np.asarray(head['affine'])
    shape = tuple(head['data']['shape'])
    labels = np.zeros(shape, dtype=np.int32)
    head_evidence = defaultdict(list)
    for group in groups.values():
        first, _, matrix = group[0]
        data = collection.array(first['data'], check=check)
        on_grid = matrix @ np.asarray(first['affine'])
        if data.shape != shape or not np.array_equal(on_grid, grid_affine):
            transform = np.linalg.inv(on_grid) @ grid_affine
            data = affine_transform(data, transform[:3, :3], transform[:3, 3], output_shape=shape, order=0)
        for layer, code, _ in group:
            check()
            labels[(data == layer['label_value']) & (labels == 0)] = code
            head_evidence[code].append({'layerId': layer['id'], 'provenance': _evidence(layer),
                                        'stage': layer['provenance'].get('model') or layer['label'],
                                        'reviewStatus': layer.get('review_status') or 'unreviewed'})
    head_volume = volume('head-labels', labels, grid_affine)
    layers = []
    for row, matrix, provenance in selected:
        model = row['provenance'].get('model')
        if not isinstance(model, str):
            model = None
        modality = collection.series(row['source_series'])['modality']
        status = row.get('review_status') or 'unreviewed'
        registration = collection.document['transforms'][row['source_series']]
        name = ('lesion_' + model.replace('-', '_') if row['kind'] == 'tumor' and model else
                'lesion' if row['kind'] == 'tumor' else f'vessels_{modality.lower()}_{model}')
        try:
            path = volume(name, collection.mask(row, check=check).astype(np.uint8), row['affine'])
        except InterruptedError:
            raise
        except (ValueError, OSError):
            if row['kind'] == 'tumor':
                raise
            continue
        layer = {'name': name, 'path': path, 'kind': 'tumor' if row['kind'] == 'tumor' else 'vessels', 'label': row['label'],
                 'provenance': provenance, 'sourceProvenance': provenance, 'reviewStatus': status,
                 'toHost': matrix, 'description': f'{modality} evidence; {registration["status"]} alignment.',
                 'nativeLayerId': row['id'], 'nativeLayerSha256': row['data']['sha256'],
                 'alignmentStatus': registration['status'], 'sourceModality': modality}
        if layer['kind'] == 'vessels':
            layer['optional'] = True
            if isinstance(row.get('probability'), dict):
                try:
                    layer['probabilityPath'] = volume('vessel-scores', collection.array(row['probability'], check=check), row['affine'])
                except InterruptedError:
                    raise
                except (ValueError, OSError):
                    pass
            if model == 'vesselfm' and provenance == 'estimated' and status == 'unreviewed':
                layer['selection'] = EDEN_INTRACRANIAL_VESSELS
        layers.append(layer)
    patient = collection.document
    case_id = re.sub(r'[^\w.-]', '-', patient['patient_id'])
    return save_host(output, structural, head_volume, names, case_id=case_id, patient_id=patient['patient_id'],
                     display_label=patient['label'], classification='acquired_glioma_research_study',
                     source_url=patient.get('source_url'), license=reference.get('license'),
                     modality=reference['modality'], source_layers=layers, head_evidence=dict(head_evidence),
                     missing_anatomy=('CSF',) if 'csf' not in head['rehearsal_roles'] else (),
                     limitations=('Dura, opening and mechanical properties are assumed. Vessel completeness is unknown.',))


def _anatomy_metadata(name, row):
    provenance = row.get('provenance', {})
    inference = provenance.get('inference', {})
    model = inference.get('model', {})
    model_name = model.get('name') if isinstance(model, dict) else model
    if not model_name:
        declared = provenance.get('model')
        model_name = declared.get('name') if isinstance(declared, dict) else declared
    if not model_name:
        model_name = provenance.get('method') or 'Unreviewed source segmentation estimate'
    source_annotation = provenance.get('kind') == 'observed_source_annotation'
    coverage = COVERAGE[name]
    if name == 'vessels' and provenance.get('source_modality') in {'MRA', 'TOF', 'TOF-MRA', 'CTA'}:
        coverage = 'Angiography-derived vessel annotation or estimate; vascular completeness and small branches unvalidated.'
    return {'kind': ANATOMY_KINDS[name], 'color': COLORS[name],
            'provenance': 'observed' if source_annotation else 'estimated',
            'review_status': row.get('review_status', 'unreviewed'), 'model': {'name': model_name},
            'coverage': (row.get('coverage') or 'Source annotation; completeness unassessed.') if source_annotation
                        else coverage + ' ' + row.get('coverage', ''),
            'source_provenance': copy.deepcopy(provenance)}

DEFAULT_PHYSICS = {'schema': 'resectionlab.tissue-physics.v1',
    'provenance': {'kind': 'assumed-research', 'description': 'Explicit research wound-aperture assumptions; radius is NOT inferred vessel diameter. No calibrated patient mechanics.'},
    'bone': {'model': 'rigid-cell-removal-v1'},
    'vessel': {'model': 'local-poiseuille-v1', 'radiusMm': .15, 'pressurePa': 1000,
               'viscosityPaS': .0035, 'pathLengthMm': 5, 'maxFlowMm3PerSecond': 50, 'coagulationExposure': 2}}


def _sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def _resample(array, source_affine, target_affine, shape, *, label=None, conservative=False):
    """Chunked linear intensities or categorical sampling at <=0.5 mm spacing."""
    matrix = np.linalg.inv(source_affine) @ target_affine
    result = np.zeros(shape, np.float32 if label is None else bool)
    # 2 samples per mm per axis; finer requested grids use a single center.
    subdivisions = np.maximum(1, np.ceil(np.linalg.norm(target_affine[:3, :3], axis=0) / .5).astype(int)) if conservative else np.ones(3, int)
    offsets = list(itertools.product(*[(np.arange(n) + .5) / n - .5 for n in subdivisions]))
    for z in range(0, shape[2], 8):
        block_shape = (shape[0], shape[1], min(8, shape[2] - z))
        target = result[:, :, z:z + block_shape[2]]
        for offset in offsets:
            origin = matrix[:3, 3] + matrix[:3, :3] @ (np.array([0, 0, z]) + offset)
            sampled = affine_transform(array, matrix[:3, :3], origin, output_shape=block_shape,
                                       output=np.float32 if label is None else array.dtype,
                                       order=1 if label is None else 0, mode='constant', cval=0, prefilter=False)
            if label is None:
                target[:] = sampled
            else:
                target |= sampled == label
    return result


ENVIRONMENT_KINDS = {
    'brain': {'brain'}, 'tumor': {'tumor'}, 'bone': {'bone', 'skull'},
    'vessels': {'vessel', 'vessels', 'artery', 'vein'},
}
REVIEWED_REGISTRATION = {'reference', 'reviewed', 'source-provided'}


def _check_layer_export(collection, role, row):
    from .anatomy_evidence import vascular_evidence_supported

    provenance = row.get('provenance', {})
    if (row['kind'] == 'dura' or provenance.get('model') == 'dural-envelope'
            or not vascular_evidence_supported(collection, row)):
        raise ValueError(f"{row['label']} supplies display context only")
    if role == 'bone':
        if row['kind'] not in ENVIRONMENT_KINDS['bone']:
            raise ValueError("Bone material requires a source-associated bone or skull layer")
        modality = collection.series(row['source_series'])['modality']
        if modality not in {'CT', 'CTA'} and (
                provenance.get('model') or provenance.get('evidence_use') == 'context_only'
                or row['id'] in {'cortical-bone', 'cancellous-bone'}):
            raise ValueError("MRI skull estimates cannot supply measured bone")
    if row.get('units_status', 'mm') != 'mm':
        raise ValueError('Selected anatomy layer requires declared millimeter units: ' + role)
    collection.require_native_geometry(row, allow_legacy_annotation_grid=True)
    if row.get('availability') == 'empty_output':
        raise ValueError('Selected anatomy layer is empty')


def _wall_layer_issue(role, row):
    provenance = row.get('provenance', {})
    if row['kind'] not in ENVIRONMENT_KINDS[role]:
        return f"Local native-wall rehearsal cannot use {row['label']} for the {role} material"
    if (provenance.get('kind') in {'synthetic', 'simulated', 'generated'}
            or provenance.get('evidence_use') not in (None, 'positive_labels_only')):
        return f"Local native-wall rehearsal cannot use {row['label']} as mechanical anatomy"
    if role == 'vessels' and (not row.get('probability') or row.get('edits') or row.get('revision') != 0):
        return 'Local native-wall rehearsal requires an intact native angiography score layer'
    return None


def _new_wall_layer_issue(collection, role, row, *, check):
    """Check new mechanical tissue inputs without changing saved source receipts."""
    issue = _wall_layer_issue(role, row)
    if issue or role != 'brain':
        return issue

    provenance = row.get('provenance', {})
    original = provenance.get('source')
    source = collection.series(row['source_series'])
    label = row['label_value']
    if (provenance.get('kind') not in {'observed_source_annotation', 'supplied_annotation'}
            or provenance.get('evidence_use') != 'positive_labels_only'
            or provenance.get('source_scan_sha256') != source['original']['sha256']
            or type(label) is not int or not 0 < label <= 65535 or provenance.get('source_label_value') != label
            or provenance.get('model') or provenance.get('inference')
            or row.get('edits') or row.get('revision') != 0
            or not isinstance(original, dict) or not isinstance(original.get('path'), str)):
        return 'Local native-wall rehearsal requires a source-bound positive brain tissue annotation'
    if (row['data']['shape'] != source['data']['shape']
            or not np.allclose(row['affine'], source['affine'], rtol=0, atol=1e-5)):
        return 'Local native-wall brain tissue annotation must use the acquired source grid'

    try:
        collection.require_native_geometry(row)
        annotation = collection.path(original['path'])
        if file_hash(annotation, check=check) != original.get('sha256'):
            return 'The source brain tissue annotation checksum differs'
        supplied = np.asanyarray(nib.load(annotation).dataobj)
        retained = collection.array(row['data'], check=check)
    except (OSError, ValueError, nib.filebasedimages.ImageFileError) as error:
        return f'Cannot verify the source brain tissue annotation: {error}'
    slab = max(1, 262_144 // max(1, np.prod(retained.shape[1:])))
    for offset in range(0, len(retained), slab):
        check()
        block = slice(offset, offset + slab)
        if not np.array_equal(supplied[block] == label, retained[block] == label):
            return 'The selected brain tissue labels differ from their source annotation'
    return None


def _source_registration(collection, series):
    sid = series['id']
    if series.get('units_status') != 'mm':
        raise ValueError('Every source series must declare millimeter units')
    transforms = collection.document['transforms']
    if sid not in transforms:
        raise ValueError('Missing registration for ' + sid)
    matrix = collection.registration_matrix(sid, require_geometry=True)
    unreviewed, current = [], sid
    while current:
        record = transforms[current]
        if record['status'] not in REVIEWED_REGISTRATION:
            unreviewed.append(current)
        current = record.get('parent_series')
    return matrix, unreviewed


def _research_grid(collection, reference, resolution_mm):
    reference_affine = collection.patient_affine(reference)
    spacing = np.linalg.norm(reference_affine[:3, :3], axis=0)
    # Preserve original voxel axes, including handedness and obliquity.
    target_affine = reference_affine.copy()
    target_affine[:3, :3] = reference_affine[:3, :3] / spacing * resolution_mm
    ratio = resolution_mm / spacing
    target_affine[:3, 3] = (reference_affine @ np.r_[((ratio - 1) / 2), 1])[:3]
    shape = tuple(np.ceil(np.asarray(reference['data']['shape']) / ratio).astype(int))
    if np.prod(shape) > 80_000_000:
        raise ValueError('Requested derivative exceeds 80 million cells')
    return reference_affine, target_affine, shape


def surgical_environment_options(collection, *, check=lambda: None):
    """Source and role preflight for the separate limited rehearsal derivative."""
    from .anatomy_local_wall_review import PROPERTY, native_wall_alignment_review
    from .surgical_patient_wall import native_wall_lattice
    from .surgical_selected_decision import selected_route_forecast
    native_wall = {'referenceIssue': None, 'pairs': []}
    result = {'referenceIssue': None, 'layers': [], 'selectedRouteForecast': selected_route_forecast(),
              'nativeWall': native_wall}
    try:
        reference = collection.series(collection.document['reference_series'])
        reference_registration = _source_registration(collection, reference)
    except (ValueError, StopIteration) as error:
        issue = str(error) or 'An acquired reference scan is required'
        result['referenceIssue'] = native_wall['referenceIssue'] = issue
        return result
    if reference_registration[1]:
        native_wall['referenceIssue'] = 'Local native-wall rehearsal requires reviewed source alignment: ' + ', '.join(reference_registration[1])
    try:
        _research_grid(collection, reference, 1.)
    except ValueError as error:
        result['referenceIssue'] = str(error)
    registration = {reference['id']: reference_registration}
    native_brains, native_vessels = {}, []
    for role, kinds in ENVIRONMENT_KINDS.items():
        for row in collection.document['layers']:
            if row['kind'] not in kinds:
                continue
            check()
            option = {'role': role, 'layerId': row['id'], 'status': 'unavailable', 'reason': None}
            try:
                native_issue = _new_wall_layer_issue(collection, role, row, check=check)
                if native_issue:
                    option['nativeWallIssue'] = native_issue
                _check_layer_export(collection, role, row)
                sid = row['source_series']
                if sid not in registration:
                    registration[sid] = _source_registration(collection, collection.series(sid))
                matrix, unreviewed = registration[sid]
                data = collection.array(row['data'])
                slab = max(1, 262_144 // max(1, np.prod(data.shape[1:])))
                for offset in range(0, len(data), slab):
                    check()
                    if np.any(data[offset:offset + slab] == row['label_value']):
                        break
                else:
                    raise ValueError('Selected anatomy layer is empty')
                option.update(status='estimated_alignment' if unreviewed else 'ready')
                if unreviewed:
                    option['reason'] = 'Estimated source alignment requires an explicit research choice'
                if not native_issue and role == 'brain' and not unreviewed:
                    native_brains[row['id']] = row
                if not native_issue and role == 'vessels':
                    try:
                        native_wall_lattice(collection.series(sid), row, matrix)
                    except ValueError as error:
                        option['nativeWallIssue'] = str(error)
                    else:
                        native_vessels.append((row, option, unreviewed))
            except (ValueError, OSError, StopIteration) as error:
                option['reason'] = str(error) or 'Source series unavailable'
            result['layers'].append(option)

    if native_wall['referenceIssue']:
        return result
    for vessel, option, unreviewed in native_vessels:
        check()
        if not unreviewed:
            native_wall['pairs'].extend({'brainLayerId': brain_id, 'vesselLayerId': vessel['id'], 'scope': 'cursor'}
                                        for brain_id in native_brains)
            continue
        transform = collection.document['transforms'][vessel['source_series']]
        local = transform.get(PROPERTY)
        binding = local.get('binding') if isinstance(local, dict) else None
        brain_id = binding.get('brainLayerId') if isinstance(binding, dict) else None
        brain = native_brains.get(brain_id) if isinstance(brain_id, str) else None
        if brain is not None and (review := native_wall_alignment_review(collection, brain, vessel)):
            alignment = {'brainLayerId': brain['id'], 'centerRasMm': review['centerRasMm']}
            option['nativeWallAlignment'] = alignment
            native_wall['pairs'].append({**alignment, 'vesselLayerId': vessel['id'], 'scope': 'reviewed-crop'})
    return result


def prepare_surgical_patient(collection_path, output_dir, *, layer_ids,
                             resolution_mm=1., allow_unreviewed_registration=False,
                             tissue_physics=None, require_complete=True, approach=None,
                             native_wall_center=None, vessel_geometry=None, check=lambda: None):
    """Save patient.ressectionlab and report.json; return the auditable report.

    layer_ids maps exactly brain/tumor/bone/vessels to existing collection IDs.
    MRI uses linear interpolation; brain/tumor use nearest-neighbor centers.
    Bone/vessels use any-hit samples spaced at most 0.5 mm within each output
    cell. This deliberately expands coarse-cell occupancy; it neither fills
    holes nor guarantees capture of structures below the sampling spacing.
    All overlapping sampled masks remain annotations; ownership priority is
    brain < tumor < bone < vessels. No attachments are fabricated.
    """
    if require_complete and (set(layer_ids) != set(ORDER) or len(set(layer_ids.values())) != 4):
        raise ValueError('Select exactly four distinct brain/tumor/bone/vessels layers')
    if not layer_ids or not set(layer_ids) <= set(ORDER) or len(set(layer_ids.values())) != len(layer_ids):
        raise ValueError('Select distinct existing anatomy layers for the declared roles')
    selected_order = tuple(name for name in ORDER if name in layer_ids)
    if native_wall_center is not None and (approach is not None or not {'brain', 'vessels'} <= layer_ids.keys()):
        raise ValueError('Local native-wall rehearsal requires a brain layer and a vascular layer, with no selected procedure')
    if not np.isfinite(resolution_mm) or not .5 <= resolution_mm <= 2:
        raise ValueError('Research derivative resolution must be between 0.5 and 2 mm')
    root = Path(collection_path)
    if root.is_file(): root = root.parent
    collection = PatientImagingCollection(root)
    manifest_path = root / 'patient-anatomy.json'
    def selected_approach():
        from .anatomy_operative_field import _saved_route
        required = {'approachId', 'parameterHash', 'targetLayerId', 'snapshotId'}
        if type(approach) is not dict or not required <= set(approach) <= required | {'measurementHash'}:
            raise ValueError('Select a current saved approach and target')
        if layer_ids.get('tumor') != approach['targetLayerId']:
            raise ValueError('Environment tumor differs from the selected approach target')
        route, binding, revision = _saved_route(collection, approach)
        if 'measurementHash' in approach and approach['measurementHash'] != route['measurementHash']:
            raise ValueError('The selected route measurements changed; review the forecast again')
        from .surgical_selected_decision import selected_route_forecast
        measured = route['measurements']
        geometry = {'lengthMm': measured['lengthMm'],
                    'traversedNonTargetMm3': measured['normalTraversal'].get('supportedNonTargetVoxelCenterVolumeMm3'),
                    'unknowns': list(measured['unknowns'])}
        return {'schema': 'resectionlab.native-environment-approach.v1', 'planRevision': revision,
            'geometry': geometry, 'forecast': selected_route_forecast(),
            'targetBinding': binding, **{key: copy.deepcopy(route[key]) for key in
                ('id', 'name', 'sourceSnapshotId', 'targetLayerId', 'parameterHash', 'measurementHash',
                 'entry', 'target', 'radiusMm', 'direction')}}
    if vessel_geometry is not None:
        from .surgical_vessel_surface import TUBE_GEOMETRY

        if vessel_geometry != TUBE_GEOMETRY or native_wall_center is None:
            raise ValueError('A vessel geometry option requires a local native wall and the current tube model id')
    planned = selected_approach() if approach is not None else None
    manifest_hash = _sha(manifest_path)
    manifest = copy.deepcopy(collection.document)
    reference = collection.series(manifest['reference_series'])
    if native_wall_center is None:
        reference_affine, target_affine, shape = _research_grid(collection, reference, resolution_mm)
    else:
        reference_affine = collection.patient_affine(reference)
    rows = {name: collection.layer(layer_ids[name]) for name in selected_order}
    for name, row in rows.items():
        _check_layer_export(collection, name, row)
        if native_wall_center is not None:
            native_issue = _new_wall_layer_issue(collection, name, row, check=check)
            if native_issue:
                raise ValueError(native_issue)
    warnings = ['Research derivative of source annotations and segmentation estimates; provenance and review status are retained, not independently validated.',
                'Bone/vessel any-hit coarse occupancy can enlarge boundaries and still miss structures smaller than 0.5 mm.',
                'Wound aperture and flow parameters are explicit assumptions, not measured vessel diameter or patient physiology.']
    affines = {}
    source_refs = []
    native_alignment = None
    used_series = {reference['id'], *(r['source_series'] for r in rows.values())}
    for sid in sorted(used_series):
        check()
        series = collection.series(sid)
        # Validate source hashes, transform digest and parent graph regardless of status.
        matrix, unreviewed = _source_registration(collection, series)
        transform = manifest['transforms'][sid]
        if unreviewed:
            if native_wall_center is not None:
                from .anatomy_local_wall_review import native_wall_alignment_review

                if sid == rows['vessels']['source_series']:
                    native_alignment = native_wall_alignment_review(collection, rows['brain'], rows['vessels'])
                if sid != rows['vessels']['source_series'] or native_alignment is None:
                    raise ValueError('Local native-wall rehearsal requires reviewed source alignment: ' + ', '.join(unreviewed))
                warnings.append('The vascular alignment has a landmark review for this local native-wall crop. '
                                'The source transform retains its general review status.')
            else:
                if not allow_unreviewed_registration:
                    raise ValueError('Unreviewed registration requires explicit research opt-in: ' + ', '.join(unreviewed))
                warnings.append('Research opt-in uses unreviewed registration: ' + ', '.join(unreviewed) + '; source review status unchanged.')
        warnings.extend(transform.get('quality', {}).get('warnings', []))
        affines[sid] = matrix
        original = series['original']
        original_path = collection.path(original['path'])
        if _sha(original_path) != original['sha256']:
            raise ValueError('Source original checksum differs')
        # The native package may be extracted under a new directory on each open.
        # Relative references resolve within the hash-bound source manifest.
        uri = quote(original['path']) if planned else original_path.as_uri()
        source_refs.append(SourceRef(sid, uri, original['sha256'], native_frame='RAS+'))
    manifest_uri = 'patient-anatomy.json' if planned else manifest_path.resolve().as_uri()
    source_refs.append(SourceRef('source-manifest', manifest_uri, manifest_hash, native_frame='RAS+'))
    local_wall = None
    if native_wall_center is not None:
        from .anatomy_sampling import sample_layer
        from .surgical_patient_wall import native_wall_grid

        local_wall = native_wall_grid(collection, rows['vessels'], affines[rows['vessels']['source_series']], native_wall_center)
        if native_alignment is not None:
            native_wall_alignment_review(collection, rows['brain'], rows['vessels'], local_wall)
        target_affine, shape = local_wall.affine, local_wall.mask.shape
        warnings[1] = 'Vessel score fields and masks retain native samples. The local domain clips coverage; field edges and wall caps mark unassessed continuation.'
        warnings[2] = 'Tissue attachments and vessel mechanics are assigned research assumptions. There is no measured patient wall material, attachment map, or circulation model.'
    mri = _resample(collection.array(reference['data']), reference_affine, target_affine, shape)
    masks, layer_report = {}, {}
    sampling_cache = {}
    for name in selected_order:
        check()
        row = rows[name]
        raw = collection.array(row['data'])
        registered = affines[row['source_series']] @ np.asarray(row['affine'])
        support_cells = None
        if local_wall is not None and name == 'vessels':
            sampled = local_wall.mask
            sampling = 'exact native crop'
            support_cells = sampled.size
        elif local_wall is not None:
            source = collection.series(row['source_series'])
            frames = (registered, affines[row['source_series']] @ np.asarray(source['affine']))
            sampled, covered = sample_layer(collection, row, target_affine, shape, check, sampling_cache, frames=frames)
            sampling = 'nearest-neighbor center inside acquired and declared label coverage'
            support_cells = int(covered.sum())
            if support_cells < sampled.size:
                warnings.append(f'{name.capitalize()} source coverage is partial in the local domain. '
                                'Uncovered cells supply no mechanical material.')
        else:
            conservative = name in ('bone', 'vessels')
            sampled = _resample(raw, registered, target_affine, shape, label=row['label_value'], conservative=conservative)
            sampling = 'any-hit <=0.5mm samples' if conservative else 'nearest-neighbor center'
        if not sampled.any():
            if local_wall is not None and name not in ('brain', 'vessels'):
                warnings.append(f'The selected {name} layer has no occupied samples in the local domain.')
                continue
            raise ValueError('Selected layer has no occupied cells in the derivative: ' + name)
        masks[name] = sampled
        original_count = sum(int(np.count_nonzero(raw[:, :, z] == row['label_value'])) for z in range(raw.shape[2]))
        layer_report[name] = {'layerId': row['id'], 'sourceOccupiedCells': original_count,
            'sampledOccupiedCells': int(sampled.sum()), 'sampledMaskHash': array_digest(sampled),
            'sourceArray': copy.deepcopy(row['data']), 'sourceAffine': row['affine'],
            'revision': row.get('revision', 0), 'originalData': copy.deepcopy(row.get('original_data')),
            'edits': copy.deepcopy(row.get('edits', [])),
            'registeredAffine': registered.tolist(), 'provenance': copy.deepcopy(row.get('provenance', {})),
            'reviewStatus': row.get('review_status'),
            'uncertainty': copy.deepcopy(row.get('uncertainty')), 'scoreMeaning': row.get('score_meaning'),
            'probability': copy.deepcopy(row.get('probability')),
            'sampling': sampling}
        if support_cells is not None:
            layer_report[name]['sampledCoverageCells'] = support_cells
    selected_order = tuple(masks)
    overlaps = {a + ':' + b: int(np.count_nonzero(masks[a] & masks[b])) for a, b in itertools.combinations(selected_order, 2)}
    ownership = np.zeros(shape, np.uint8)
    for i, name in enumerate(selected_order, 1): ownership[masks[name]] = i
    ownership_counts = {name: int(np.count_nonzero(ownership == i)) for i, name in enumerate(selected_order, 1)}
    if not all(ownership_counts.values()):
        raise ValueError('Ownership precedence eliminated an entire requested material')
    if local_wall is not None and tissue_physics is None:
        from .surgical_physics_v2 import default_profile
        tissue_physics = default_profile()
    physics = copy.deepcopy(DEFAULT_PHYSICS if tissue_physics is None else tissue_physics)
    adapter = {'type': 'native-patient-research-derivative', 'warnings': list(dict.fromkeys(warnings)),
        'representations': {'acquiredImages': 'immutable source original checksums and source reference array',
            'anatomicalEstimates': 'selected revisioned segmentation masks; review status and uncertainty retained',
            'displaySurfaces': 'excluded; display smoothing never changes these simulation masks'},
        'sourcePatient': manifest['patient_id'], 'sourceCollectionHash': collection.identity(),
        'sourceManifestSha256': manifest_hash, 'sourceManifest': manifest,
        'resolutionMm': resolution_mm, 'targetAffine': target_affine.tolist(),
        'intensityResampling': 'linear interpolation of original reference image; outside-source samples zero; no modeled intensity changes',
        'sourceLayers': layer_report, 'overlapCells': overlaps, 'ownershipPrecedence': list(selected_order),
        'ownershipCells': ownership_counts, 'allowUnreviewedRegistration': bool(allow_unreviewed_registration)}
    physics_key = 'tissuePhysicsV2' if physics.get('schema') == 'resectionlab.tissue-physics.v2' else 'tissuePhysics'
    properties = {physics_key: physics}
    wall_metadata = {}
    if local_wall is not None:
        from .surgical_motion import AXIAL_SWEEP_PROPERTY, AXIAL_SWEEP_POLICY
        from .surgical_patient_wall import qualifying_properties
        from .surgical_vessel_rods import STEP_SECONDS, TOOL_CONTACT_CLOCK_PROPERTY, TOOL_CONTACT_CLOCK_POLICY
        from .surgical_vessel_surface import GEOMETRY_PROPERTY, TUBE_GEOMETRY, TUBE_MODELS

        check()
        brain_profile = physics.get('brain')
        reciprocal = physics_key == 'tissuePhysicsV2' and (
            brain_profile is None or isinstance(brain_profile, dict) and brain_profile.get('fixedStepSeconds') == STEP_SECONDS)
        if vessel_geometry == TUBE_GEOMETRY and (planned or physics_key != 'tissuePhysicsV2'):
            raise ValueError('The tube vessel geometry requires V2 tissue physics and the working-axis constraint '
                             '(an unplanned local native wall), which carry its shell contact')
        wall_properties, binding, tube_models = qualifying_properties(
            local_wall, masks, rows['vessels'], manifest['patient_id'], reciprocal_attachments=reciprocal,
            working_axis_constraint=not planned and physics_key == 'tissuePhysicsV2',
            tube_geometry=vessel_geometry == TUBE_GEOMETRY)
        if tube_models is not None:
            wall_metadata[TUBE_MODELS] = tube_models
        adapter['nativeWall'] = binding
        if native_alignment is not None:
            adapter['nativeWallAlignmentReview'] = copy.deepcopy(native_alignment)
        wall_metadata[GEOMETRY_PROPERTY] = binding['geometryPolicy']
        adapter['resolutionMm'] = np.linalg.norm(target_affine[:3, :3], axis=0).tolist()
        adapter['representations']['nativeVesselWall'] = (
            'centerline tubes fitted to the 0.5 score crossings; one stored model gives the contact and rendering wall, rod sites and tags'
            if tube_models is not None else
            'bounded conditioning of 0.5 score crossings on the unchanged native crop; accepted vertices shared by contact and rendering')
        properties.update(wall_properties)
        if not planned:
            properties[AXIAL_SWEEP_PROPERTY] = AXIAL_SWEEP_POLICY
            properties[TOOL_CONTACT_CLOCK_PROPERTY] = binding[TOOL_CONTACT_CLOCK_PROPERTY] = TOOL_CONTACT_CLOCK_POLICY
    anatomy_layers = {name: _anatomy_metadata(name, rows[name]) for name in selected_order}
    if local_wall is not None:
        anatomy_layers['vessels'].update(kind=rows['vessels']['kind'], color=rows['vessels']['color'])
    if planned:
        # The selected route is provenance: it binds source snapshot, target,
        # approach and plan revision. The derivative is an ordinary operable
        # scene (owner decision 2026-11-27); no inspection-only marker is written.
        adapter['selectedApproach'] = planned
    case = CaseData(case_id=manifest['patient_id'] + '-surgical-research', mri=mri,
        compartments=masks, affine=target_affine, frame='RAS+', source_refs=tuple(source_refs),
        vascular_probabilities={} if local_wall is None else {'vessels': local_wall.scores},
        metadata={'surgical_adapter': adapter, 'surgical_properties': properties, **wall_metadata,
            'anatomy_layers': anatomy_layers,
            'missing_anatomy': [name for name in ORDER if name not in masks],
            'description': 'Acquired reference image with explicitly selected source annotations and research estimates; missing anatomy remains unknown.'})
    if local_wall is not None:
        from .surgical_engine import SurgicalEngine
        from .surgical_rl_protection import GuardConfig
        from .surgical_scene import from_case

        # The native sweep certifies the intact wall before any report or case is written.
        check()
        SurgicalEngine(from_case(case), guard_config=GuardConfig(require_critical_coverage=False))
        if _sha(manifest_path) != manifest_hash:
            raise ValueError('Source manifest changed during export')
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    path = save_case(case, output / 'patient.ressectionlab')
    if planned is not None and selected_approach() != planned:
        raise ValueError('Selected approach changed during environment export')
    if _sha(manifest_path) != manifest_hash:
        raise ValueError('Source manifest changed during export')
    report = {'schema': 'resectionlab.surgical-patient-export.v1', 'casePath': str(path.resolve()),
              'caseHash': case.semantic_hash, 'shape': list(map(int, shape)), 'voxelMm3': abs(float(np.linalg.det(target_affine[:3, :3]))),
              'ownershipVolumesMm3': {k: v * abs(float(np.linalg.det(target_affine[:3, :3]))) for k, v in ownership_counts.items()},
              'tissuePhysics': physics, **adapter}
    (output / 'report.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    return report


def prepare_surgical_environment(collection_path, output_dir, *, layer_ids,
                                 resolution_mm=1., allow_unreviewed_registration=False, approach=None,
                                 native_wall_center=None, vessel_geometry=None, check=lambda: None):
    """One interoperable export path for desktop preparation, CLI, and RL.

    Missing roles are explicit. Source manifests are never rewritten. The saved
    scene archive pins the complete physics profile, mapping, and source identity.
    """
    from .imaging import load_case
    from .surgical_scene import from_case
    from .surgical_engine import SurgicalEngine
    from .surgical_environment import SCHEMA, standardize
    from .surgical_physics_v2 import default_profile
    report = prepare_surgical_patient(collection_path, output_dir, layer_ids=layer_ids,
        resolution_mm=resolution_mm, allow_unreviewed_registration=allow_unreviewed_registration,
        tissue_physics=default_profile(), require_complete=False, approach=approach,
        native_wall_center=native_wall_center, vessel_geometry=vessel_geometry, check=check)
    case = load_case(report['casePath'])
    scene = standardize(from_case(case))
    from .surgical_rl_protection import GuardConfig
    engine = (SurgicalEngine(scene) if approach is not None else
              SurgicalEngine(scene, guard_config=GuardConfig(require_critical_coverage=False)))
    record = {'environmentSchema': SCHEMA, 'physicsProfile': copy.deepcopy(scene.properties['tissuePhysicsV2']),
              'mapping': scene.regions, 'branches': {'main': engine.snapshot()}, 'branchId': 'main',
              'position': 0, 'parents': {'main': None}, 'timeline': {'main': []}}
    save_case(case, report['casePath'], artifacts={'surgical_toolbox': record})
    environment = {**scene.descriptor()['environment'], 'caseHash': case.semantic_hash,
                   'sceneId': scene.identity, 'regions': scene.regions,
                   'physicsProfile': record['physicsProfile'],
                   'provenanceReport': 'report.json'}
    destination = Path(output_dir) / 'environment.json'
    destination.write_text(json.dumps(environment, indent=2, allow_nan=False) + '\n')
    return {**report, 'environmentPath': str(destination.resolve()), 'environment': environment}
