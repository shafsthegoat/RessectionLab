"""Convert a SuperSynth head model and a case's own source layers into a host study for the host rehearsal.

The host rehearsal (``surgical_host_rehearsal.build_host_rehearsal``) reads layers by their declared kind and
label (``host_role``). EDEN2020 controls were written that way by ``scripts/build_eden2020_anatomy.py``. This
module applies the same rules to any case that has a T1-like structural image, a SuperSynth label volume in the
same physical frame, and optional source layers (a lesion, a vessel mask), each with its own grid and an optional
rigid source-to-host matrix:

* every SuperSynth code becomes one layer (bone codes ``skull``, vessel codes ``vessels``, brain codes ``brain``,
  the rest ``context``), labelled with its FreeSurfer name and ``T1 MODEL ESTIMATE``;
* each source layer keeps its declared kind, label and provenance (a model estimate stays a model estimate, a
  supplied annotation stays supplied); a fractional mask is thresholded at the declared value;
* a lesion replaces the brain layers it covers in the active masks; the healthy source memberships keep them;
* every layer is classified with ``host_role``; a layer no rule covers is reported by name and the conversion
  refuses (``HOST_CONVERSION_UNCLASSIFIED_LAYER``). Nothing is dropped silently.

Absent sources stay absent and are listed in the case's ``unknowns`` and ``data_case.missing_anatomy`` (for
example tracts and functional mapping); nothing is inferred as zero risk. ``host_sources`` writes the paths the
operative source-surface build needs, so the source lookup is not tied to a data-drive layout.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

SCHEMA = 'resectionlab.host-conversion.v1'
# The SuperSynth code sets of scripts/build_eden2020_anatomy.py (the EDEN2020 host rule).
BRAIN_IDS = frozenset({2, 3, 7, 8, 10, 11, 12, 13, 16, 17, 18, 26, 41, 42, 46, 47, 49, 50, 51, 52, 53, 54, 58, 77, 85, 99,
                       819, 820, 821, 822, 843, 844, 865, 866, 869, 870})
CSF_IDS = frozenset({4, 5, 14, 15, 24, 43, 44})
CEREBRAL_IDS = (2, 3, 41, 42)
SOURCE_KINDS = ('tumor', 'edema', 'vessels', 'tract', 'skull')
EDEN_INTRACRANIAL_VESSELS = 'eden2020-intracranial-v1'


def intracranial_vessel_selection(mask, labels, spacing_mm):
    """Apply the EDEN2020 CTRL host's vesselFM selection on the host grid."""
    from scipy.ndimage import distance_transform_edt

    intracranial = np.isin(labels, list(BRAIN_IDS | CSF_IDS))
    margin_mm = 2.
    extent = distance_transform_edt(~intracranial, sampling=(spacing_mm,) * 3) <= margin_mm
    selected = mask & extent
    return selected, {
        'rule': EDEN_INTRACRANIAL_VESSELS,
        'marginMm': margin_mm,
        'scope': 'Registered vesselFM positives within 2 mm of estimated intracranial tissue or CSF',
        'rawRegisteredVoxels': int(mask.sum()),
        'selectedVoxels': int(selected.sum()),
        'excludedVoxels': int((mask & ~extent).sum()),
        'reason': 'Outside the estimated intracranial envelope and its physical margin',
        'provenance': 'estimated',
        'reviewStatus': 'unreviewed',
        'vascularCompleteness': 'unknown',
    }


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def lut_names(path):
    """FreeSurfer colour table: code -> (name, '#rrggbb')."""
    result = {}
    for line in Path(path).read_text().splitlines():
        fields = line.split()
        if len(fields) > 5 and fields[0].isdigit():
            result[int(fields[0])] = (fields[1], '#' + ''.join(f'{int(v):02x}' for v in fields[2:5]))
    return result


def material(code):
    if code in CSF_IDS:
        return 'fluid'
    if code in (915, 916):
        return 'bone'
    if code in (902, 914):
        return 'vessel'
    if code in (901, 99):
        return 'unknown'
    return 'soft_tissue'


def head_layer(code, names):
    """The host layer of one SuperSynth code (the EDEN2020 rule)."""
    if code not in names:
        raise ValueError(f'HOST_CONVERSION_UNKNOWN_HEAD_CODE: {code} is not in the colour table')
    kind_material = material(code)
    kind = ('skull' if kind_material == 'bone' else 'vessels' if kind_material == 'vessel'
            else 'brain' if code in BRAIN_IDS else 'context')
    return {'kind': kind, 'label': names[code][0] + ' · T1 MODEL ESTIMATE', 'color': names[code][1],
            'provenance': 'estimated', 'review_status': 'unreviewed', 'protected': code in (16, 902, 914, 930),
            'model_label_id': int(code), 'material_basis': 'explicit engineering assignment; uncalibrated'}


def _resample(image, grid_shape, grid_affine, to_host=None, order=0):
    """Values of ``image`` (a nibabel image) on the host grid; ``to_host`` maps source RAS to host RAS."""
    from scipy.ndimage import map_coordinates
    source_affine = np.asarray(image.affine, float)
    if to_host is not None:
        source_affine = np.asarray(to_host, float) @ source_affine
    index = np.indices(grid_shape, dtype=np.float32).reshape(3, -1)
    ras = grid_affine[:3, :3] @ index + grid_affine[:3, 3:4]
    inverse = np.linalg.inv(source_affine)
    ijk = inverse[:3, :3] @ ras + inverse[:3, 3:4]
    data = np.asarray(image.dataobj, np.float32)
    values = map_coordinates(data, ijk, order=order, mode='constant', cval=0.)
    return values.reshape(grid_shape)


def host_grid(t1, spacing_mm):
    """An axis-aligned RAS grid over the T1's full field of view at ``spacing_mm``."""
    shape = np.asarray(t1.shape[:3])
    corners = np.array([[i, j, k] for i in (0, shape[0] - 1) for j in (0, shape[1] - 1) for k in (0, shape[2] - 1)], float)
    ras = corners @ np.asarray(t1.affine)[:3, :3].T + np.asarray(t1.affine)[:3, 3]
    low, high = ras.min(axis=0), ras.max(axis=0)
    grid_shape = tuple(int(np.ceil((h - l) / spacing_mm)) + 1 for l, h in zip(low, high))
    affine = np.diag([spacing_mm] * 3 + [1.])
    affine[:3, 3] = low
    return grid_shape, affine


def convert(t1_path, head_labels_path, lut_path, *, case_id, source_layers=(), spacing_mm=1.2, license=None,
            source_url=None, classification, display_label, limitations=(), missing_anatomy=(), patient_id=None,
            modality='T1', head_evidence=None):
    """A host CaseData and its conversion receipt.

    ``source_layers``: rows ``{'name', 'path', 'kind', 'label', 'provenance', 'sourceProvenance', 'toHost'
    (4x4 source RAS to host RAS, or None), 'threshold' (None for a categorical mask), 'reviewStatus', 'description'}``.
    A binary vesselFM estimate can opt into `selection: 'eden2020-intracranial-v1'`.
    """
    import nibabel as nib
    from .core import CaseData, SourceRef
    from .surgical_host_rehearsal import host_role

    t1 = nib.load(str(t1_path))
    grid_shape, grid_affine = host_grid(t1, spacing_mm)
    image = _resample(t1, grid_shape, grid_affine, order=1)
    labels_image = nib.load(str(head_labels_path))
    labels = np.rint(_resample(labels_image, grid_shape, grid_affine, order=0)).astype(np.int32)
    names = lut_path if isinstance(lut_path, dict) else lut_names(lut_path)
    present = sorted(int(c) for c in np.unique(np.asarray(labels_image.dataobj)) if int(c) != 0)
    compartments, layers, materials, lost = {}, {}, {'brain': 'soft_tissue'}, []
    for code in present:
        mask = labels == code
        if not mask.any():
            lost.append(code)
            continue
        name = f'head_{code}'
        compartments[name] = mask
        layers[name] = head_layer(code, names)
        if records := (head_evidence or {}).get(code):
            observed = all(record['provenance'] in {'observed_source_annotation', 'supplied_annotation'}
                           for record in records)
            layers[name].update(source_layers=records, provenance='observed' if observed else 'estimated',
                                label=names[code][0] + (' · SUPPLIED ANNOTATION' if observed else ' · MODEL ESTIMATE'),
                                review_status='reviewed' if all(record['reviewStatus'] == 'reviewed' for record in records)
                                else 'unreviewed')
        materials[name] = material(code)
    brain = np.isin(labels, list(BRAIN_IDS))
    if not np.isin(labels, CEREBRAL_IDS).any():
        raise ValueError('HOST_CONVERSION_NO_CEREBRAL_TISSUE: the head model has no cerebral cortex or white matter')
    sources, refs, lesion = [], [], np.zeros(grid_shape, bool)
    for row in source_layers:
        if row.get('kind') not in SOURCE_KINDS:
            raise ValueError(f"HOST_CONVERSION_UNCLASSIFIED_LAYER: {row.get('name')} (kind {row.get('kind')!r}) has no rule")
        values = _resample(nib.load(str(row['path'])), grid_shape, grid_affine, row.get('toHost'),
                           order=0 if row.get('threshold') is None else 1)
        mask = values >= row['threshold'] if row.get('threshold') is not None else values > 0
        selection = None
        if row.get('selection') is not None:
            if (row['selection'] != EDEN_INTRACRANIAL_VESSELS or row['kind'] != 'vessels'
                    or row.get('threshold') is not None or row.get('sourceProvenance', 'estimated') != 'estimated'
                    or not row['provenance'].startswith('estimated')
                    or row.get('reviewStatus', 'unreviewed') != 'unreviewed'):
                raise ValueError(f"HOST_CONVERSION_INVALID_VESSEL_SELECTION: {row['name']}")
            mask, selection = intracranial_vessel_selection(mask, labels, spacing_mm)
        if not mask.any():
            if row['kind'] == 'vessels' and row.get('optional'):
                continue
            raise ValueError(f"HOST_CONVERSION_EMPTY_SOURCE_LAYER: {row['name']} is empty on the host grid")
        name = row['name']
        compartments[name] = mask
        layers[name] = {'kind': row['kind'], 'label': row['label'], 'color': row.get('color', '#c56df1'),
                        'provenance': row['provenance'], 'review_status': row.get('reviewStatus', 'unreviewed'),
                        'protected': row['kind'] in ('vessels', 'tract'), 'description': row.get('description')}
        if row.get('sourceModality'):
            layers[name]['source_modality'] = row['sourceModality']
        materials[name] = {'tumor': 'tumor', 'vessels': 'vessel', 'tract': 'functional_region',
                           'skull': 'bone'}.get(row['kind'], 'soft_tissue')
        if row['kind'] == 'tumor':
            lesion |= mask
        entry = {'name': name, 'path': str(row['path']), 'sha256': sha256_file(row['path']), 'kind': row['kind'],
                 'label': row['label'], 'provenance': row['provenance'], 'threshold': row.get('threshold'),
                 'toHost': None if row.get('toHost') is None else np.asarray(row['toHost'], float).tolist(),
                 'hostVoxels': int(mask.sum()),
                 'hostVolumeMm3': float(mask.sum() * spacing_mm ** 3), 'description': row.get('description')}
        for key in ('nativeLayerId', 'nativeLayerSha256', 'alignmentStatus', 'sourceModality'):
            if key in row:
                entry[key] = row[key]
        if row.get('probabilityPath') is not None:
            entry['probabilityPath'] = str(row['probabilityPath'])
        if selection is not None:
            layers[name]['selection'] = selection
            entry['selection'] = selection
        if row.get('streamlinePath') is not None:
            entry['streamlinePath'] = str(row['streamlinePath'])
            entry['bundle'] = row.get('bundle') or name
        sources.append(entry)
        refs.append(SourceRef(name, Path(row['path']).absolute().as_uri(), sha256_file(row['path']), license, 'RAS+',
                              row.get('sourceProvenance', 'estimated')))
    layers['brain'] = {'kind': 'brain', 'label': 'Brain overview · MODEL ESTIMATE', 'color': '#9eb8cd',
                       'provenance': 'estimated'}
    unclassified = sorted(name for name, layer in layers.items() if name != 'brain' and host_role(name, layer) is None)
    if unclassified:
        raise ValueError('HOST_CONVERSION_UNCLASSIFIED_LAYER: ' + ', '.join(unclassified))
    kinds = {row['kind'] for row in sources}
    # A lesion replaces the brain tissue it covers in the active masks; supplied CT skull replaces T1 bone estimates.
    healthy = dict(compartments)
    active = {name: (mask & ~lesion if name.startswith('head_') and int(name[5:]) in BRAIN_IDS else mask)
              for name, mask in compartments.items()
              if not ('skull' in kinds and name in ('head_915', 'head_916'))}
    if 'skull' in kinds:
        for bone_name in ('head_915', 'head_916'):
            layers.pop(bone_name, None)
            materials.pop(bone_name, None)
    unknowns = ['segmentation_unreviewed', 'functional_mapping_missing',
                'mass_effect_not_simulated', 'registration_unreviewed']
    if 'skull' not in kinds:
        unknowns.append('MRI_bone_estimate_not_CT')
    if 'tract' not in kinds:
        unknowns.append('tracts_missing')
    if 'vessels' not in kinds:
        unknowns.append('acquired_vessels_missing')
    missing = sorted({*missing_anatomy, 'dura', 'functional_mapping',
                      *(() if 'skull' in kinds else ('measured_CT_bone',)),
                      *(() if 'tract' in kinds else ('tracts',)),
                      *(() if 'vessels' in kinds else ('acquired_vessel_geometry',))})
    receipt = {'schema': SCHEMA, 'caseId': case_id,
               't1': {'path': str(t1_path), 'sha256': sha256_file(t1_path)},
               'headModel': {'path': str(head_labels_path), 'sha256': sha256_file(head_labels_path),
                             'codesPresent': present, 'codesLostOnHostGrid': lost},
               'grid': {'spacingMm': spacing_mm, 'shape': list(grid_shape), 'affine': grid_affine.tolist(),
                        'imageInterpolation': 'linear', 'labelInterpolation': 'nearest'},
               'sourceLayers': sources, 'unclassifiedLayers': [], 'missingAnatomy': missing,
               'roles': {name: host_role(name, layer) for name, layer in layers.items() if name != 'brain'}}
    if head_evidence:
        receipt['headModel']['sourceLayers'] = {str(code): records for code, records in head_evidence.items()}
    lesions = [row for row in sources if row['kind'] == 'tumor']
    active_names = [name for name in compartments if name in active]
    metadata = {
        'patient_group': patient_id, 'patient_id': patient_id, 'split': {'role': 'DEVELOPMENT'}, 'training_admitted': False,
        'is_synthetic': False, 'selected_modality': f'{modality} (resampled host grid)', 'display_label': display_label,
        'anatomy_layers': layers,
        'surgical_adapter': {'ownershipPrecedence': ['brain', *active_names], 'materialByRegion': materials},
        'data_case': {'source_url': source_url, 'source_license': license, 'role': 'DEVELOPMENT',
                      'clinical_validation': False, 'classification': classification,
                      'limitations': list(limitations), 'missing_anatomy': missing,
                      'host_conversion': {k: receipt[k] for k in ('schema', 't1', 'headModel', 'grid', 'sourceLayers')},
                      'components': {'brain_and_head': 'SuperSynth estimates from the structural image',
                                     'tumor': '; '.join(f"{row['label']} ({row['provenance']})" for row in lesions)
                                     or 'absent', 'tracts': 'absent' if 'tract' not in kinds else 'source layer',
                                     'vessels': ('SuperSynth T1 estimates only' if 'vessels' not in kinds
                                                 else 'source layer')}},
    }
    refs = (SourceRef('structural', Path(t1_path).absolute().as_uri(), sha256_file(t1_path), license, 'RAS+', 'observed'),
            SourceRef('head_model', Path(head_labels_path).absolute().as_uri(), sha256_file(head_labels_path),
                      'FreeSurfer model; research estimates', 'RAS+', 'estimated'), *refs)
    case = CaseData(case_id, image.astype(np.float32), active, grid_affine, refs, brain_mask=brain,
                    source_compartments=healthy, metadata=metadata, unknowns=tuple(unknowns))
    return case, receipt


def save_host(output, t1, head_labels, colour_table, **options):
    """Publish the converted host and the source paths used to build its surfaces."""
    import time
    from .imaging import save_case

    started = time.perf_counter()
    case, receipt = convert(t1, head_labels, colour_table, **options)
    output.mkdir(parents=True, exist_ok=True)
    host = save_case(case, output / 'host.ressectionlab')
    receipt.update(caseHash=case.semantic_hash, seconds=round(time.perf_counter() - started, 1))
    (output / 'host-conversion.json').write_text(json.dumps(receipt, indent=1))
    return host, receipt, host_sources(receipt, host, output)


def host_sources(receipt, host_path, directory):
    """The source paths the operative source-surface build reads (``build_operative_source_surfaces.py --sources``).

    The lesion's source mesh is not included: the surface builder labels any tumour mesh as generated, which a
    model estimate or a supplied annotation is not. The engine's own lesion layer is displayed instead.
    """
    tracts = [{'bundle': row.get('bundle') or row['name'], 'path': row['streamlinePath'],
               'toHost': row['toHost'] or np.eye(4).tolist()}
              for row in receipt['sourceLayers'] if row['kind'] == 'tract' and row.get('streamlinePath')]
    rows = {'schema': 'resectionlab.host-sources.v1', 'hostStudy': str(Path(host_path).resolve()),
            'headLabels': receipt['headModel']['path'], 't1': receipt['t1']['path'], 'tracts': tracts,
            'omitted': {'tumourLabels': 'the surface builder labels a tumour mesh as generated'}}
    vessel = next((row for row in receipt['sourceLayers'] if row['kind'] == 'vessels'), None)
    if vessel is not None:
        rows['vesselMask'] = vessel['path']
        rows['vesselToHost'] = vessel['toHost'] or np.eye(4).tolist()
        if vessel.get('probabilityPath'):
            rows['vesselProbability'] = vessel['probabilityPath']
    path = Path(directory) / 'host-sources.json'
    path.write_text(json.dumps(rows, indent=1))
    return path
