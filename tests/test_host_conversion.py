"""Host conversion from a SuperSynth head model and source layers, on a generated layered head (no patient data)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import nibabel as nib
import numpy as np
import pytest

from resectionlab import host_conversion as conversion
from resectionlab import surgical_host_rehearsal as host
from resectionlab.imaging import save_case

# (code, FreeSurfer name, outer radius mm) of a layered generated head; white matter fills the rest.
SHELLS = ((911, 'Skin', 75.), (907, 'Other-Tissues', 72.), (915, 'Bone-Cortical', 68.), (916, 'Bone-Cancellous', 65.),
          (915, 'Bone-Cortical', 62.), (24, 'CSF', 60.), (3, 'Left-Cerebral-Cortex', 58.5), (2, 'Left-Cerebral-White-Matter', 55.))
LESION_CENTRE = np.array([0., 0., 44.])
SHIFT = np.array([3., -2., 1.])
MODEL_LABEL = 'Lesion candidate · glioma model · FLAIR MODEL ESTIMATE (unreviewed)'


def _save(path, data, affine):
    image = nib.Nifti1Image(data, affine)
    image.set_sform(affine, 1)
    image.set_qform(affine, 1)
    nib.save(image, str(path))
    return path


def _grid(spacing, size):
    affine = np.diag([spacing] * 3 + [1.])
    affine[:3, 3] = -spacing * (size - 1) / 2
    axis = np.arange(size) * spacing + affine[0, 3]
    return affine, np.meshgrid(axis, axis, axis, indexing='ij')


@pytest.fixture(scope='module')
def head(tmp_path_factory):
    folder = tmp_path_factory.mktemp('generated-head')
    # The layered sphere of test_surgical_host_rehearsal on its 1.5 mm grid, as a label volume.
    affine, (x, y, z) = _grid(1.5, 112)
    r = np.sqrt(x * x + y * y + z * z)
    labels = np.zeros(r.shape, np.int16)
    for code, _, radius in SHELLS:
        labels[r <= radius] = code
    t1 = (labels > 0).astype(np.float32) * 100.
    # The lesion lives on its own grid (as a FLAIR-space model output) displaced by SHIFT from the host frame.
    lesion_affine, (lx, ly, lz) = _grid(1.4, 120)
    lesion_affine[:3, 3] -= SHIFT  # source RAS = host RAS - SHIFT
    centre = LESION_CENTRE - SHIFT
    lesion = (np.sqrt((lx - SHIFT[0] - centre[0]) ** 2 + (ly - SHIFT[1] - centre[1]) ** 2
                      + (lz - SHIFT[2] - centre[2]) ** 2) <= 11.).astype(np.uint8)
    lut = folder / 'lut.txt'
    lut.write_text('\n'.join(f'{code} {name} 10 20 30 0' for code, name, _ in SHELLS) + '\n')
    to_host = np.eye(4)
    to_host[:3, 3] = SHIFT
    return {'t1': _save(folder / 't1.nii.gz', t1, affine), 'labels': _save(folder / 'labels.nii.gz', labels, affine),
            'lesion': _save(folder / 'lesion.nii.gz', lesion, lesion_affine), 'lut': lut, 'toHost': to_host,
            'folder': folder}


def _lesion(head, **changes):
    return {'name': 'lesion_model_estimate', 'path': head['lesion'], 'kind': 'tumor', 'label': MODEL_LABEL,
            'provenance': 'estimated · MODEL ESTIMATE (generated test model, unreviewed)',
            'sourceProvenance': 'estimated', 'toHost': head['toHost'], 'threshold': None, **changes}


def _convert(head, layers):
    return conversion.convert(head['t1'], head['labels'], head['lut'], case_id='generated-head', source_layers=layers,
                              spacing_mm=1.5, classification='generated test head', display_label='generated head')


def test_head_model_and_lesion_become_a_host_the_rehearsal_reads(head):
    case, receipt = _convert(head, [_lesion(head)])
    layers = case.metadata['anatomy_layers']
    assert layers['head_3']['label'] == 'Left-Cerebral-Cortex · T1 MODEL ESTIMATE'
    assert receipt['roles'] == {'head_911': 'skin', 'head_907': 'subcutaneous', 'head_915': 'cortical_bone',
                                'head_916': 'cancellous_bone', 'head_24': 'csf', 'head_3': 'cortex', 'head_2': 'white',
                                'lesion_model_estimate': 'tumour_rim'}
    # The rigid source-to-host matrix places the lesion at its host centre.
    ijk = np.argwhere(case.compartments['lesion_model_estimate'])
    centre = ijk.mean(axis=0) @ case.affine[:3, :3].T + case.affine[:3, 3]
    assert np.linalg.norm(centre - LESION_CENTRE) < .5
    # The lesion replaces brain tissue in the active masks; the healthy memberships keep it.
    lesion = case.compartments['lesion_model_estimate']
    assert not (case.compartments['head_2'] & lesion).any()
    assert (case.source_compartments['head_2'] & lesion).any() or (case.source_compartments['head_3'] & lesion).any()
    # Absent evidence stays absent and named.
    assert {'tracts_missing', 'acquired_vessels_missing', 'functional_mapping_missing'} <= set(case.unknowns)
    assert {'tracts', 'acquired_vessel_geometry', 'functional_mapping'} <= set(case.metadata['data_case']['missing_anatomy'])
    derived, scene, landmarks = host.build_host_rehearsal(case)
    rows = {row['name']: row for row in derived.metadata['surgical_properties'][host.PROPERTY]['layers']}
    assert 'MODEL ESTIMATE' in rows['Tumour rim']['provenance']
    assert 'MODEL ESTIMATE' in derived.metadata['anatomy_layers']['Tumour rim']['provenance']
    assert np.linalg.norm(np.asarray(landmarks['targetRasMm']) - LESION_CENTRE) < 1.5


def test_a_layer_without_a_rule_is_named_and_refused(head):
    with pytest.raises(ValueError, match='HOST_CONVERSION_UNCLASSIFIED_LAYER: perfusion_map'):
        _convert(head, [_lesion(head), _lesion(head, name='perfusion_map', kind='perfusion', label='CBV map')])


def test_eden_vesselfm_selection_preserves_the_raw_source(head, tmp_path):
    affine, (x, y, z) = _grid(1.5, 112)
    # One registered estimate includes intracranial, near-shell and extracranial voxels.
    voxels = (np.abs(x) < 1.) & (np.abs(y) < 1.) & (z >= 55.) & (z <= 74.)
    raw = _save(tmp_path / 'tof-mask.nii.gz', voxels.astype(np.uint8), affine)
    vessel = {'name': 'tof', 'path': raw, 'kind': 'vessels', 'label': 'TOF vesselFM · MODEL ESTIMATE',
              'provenance': 'estimated', 'threshold': None, 'selection': conversion.EDEN_INTRACRANIAL_VESSELS}
    case, receipt = _convert(head, [_lesion(head), vessel])
    row = receipt['sourceLayers'][-1]
    selected = case.compartments['tof']
    assert np.array_equal(selected, voxels & (z < 62.))
    assert row['selection']['excludedVoxels'] == int(voxels.sum() - selected.sum())
    assert row['selection']['reviewStatus'] == 'unreviewed'
    assert case.source_refs[-1].sha256 == conversion.sha256_file(raw)
    assert np.array_equal(np.asarray(nib.load(raw).dataobj), voxels)


def test_a_supplied_annotation_goes_through_the_same_path(head):
    supplied = _lesion(head, name='lesion_annotation', label='Tumour · supplied annotation',
                       provenance='observed · supplied expert annotation', sourceProvenance='observed')
    case, receipt = _convert(head, [supplied])
    assert receipt['roles']['lesion_annotation'] == 'tumour_rim'
    assert case.metadata['anatomy_layers']['lesion_annotation']['provenance'] == 'observed · supplied expert annotation'
    assert next(ref for ref in case.source_refs if ref.source_id == 'lesion_annotation').provenance == 'observed'


def test_host_sources_feed_the_surface_build_without_a_drive_layout(head, tmp_path):
    case, receipt = _convert(head, [_lesion(head)])
    path = conversion.host_sources(receipt, tmp_path / 'host.ressectionlab', tmp_path)
    record = json.loads(path.read_text())
    assert record['headLabels'] == str(head['labels']) and record['t1'] == str(head['t1'])
    assert 'tumourLabels' not in record and 'vesselMask' not in record
    script = Path(__file__).resolve().parents[1] / 'scripts' / 'build_operative_source_surfaces.py'
    spec = importlib.util.spec_from_file_location('build_operative_source_surfaces', script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with pytest.raises(ValueError, match='SOURCE_SURFACES_SOURCE_MISSING: hostStudy'):
        module.converted_host_paths(path)
    save_case(case, tmp_path / 'host.ressectionlab')
    paths = module.converted_host_paths(path)
    assert paths['headLabels'] == str(head['labels']) and paths['tracts'] == []


def test_measured_ct_skull_tracts_vessel_probability_and_non_t1_modality(head, tmp_path):
    affine, (x, y, z) = _grid(1.5, 112)
    r = np.sqrt(x * x + y * y + z * z)
    ct_bone = _save(tmp_path / 'ct_bone.nii.gz', ((r <= 68.) & (r > 62.)).astype(np.uint8), affine)
    vessel_mask = _save(tmp_path / 'vessels.nii.gz', ((np.abs(x) <= 2.) & (r <= 58.)).astype(np.uint8), affine)
    vessel_prob = _save(tmp_path / 'vessel_prob.nii.gz', np.clip(1. - np.abs(x) / 3., 0., 1.).astype(np.float32), affine)
    tract_mask = _save(tmp_path / 'cst_mask.nii.gz', (((x + 12.) ** 2 + y ** 2 <= 9.) & (r <= 55.)).astype(np.uint8), affine)
    tract_trk = tmp_path / 'cst.trk'
    tract_trk.write_bytes(b'trk-placeholder')

    layers = [
        _lesion(head),
        {'name': 'ct_skull', 'path': ct_bone, 'kind': 'skull', 'label': 'Skull cortical bone · CT',
         'provenance': 'observed · measured CT bone', 'sourceProvenance': 'observed', 'threshold': None},
        {'name': 'cta_vessels', 'path': vessel_mask, 'probabilityPath': vessel_prob, 'kind': 'vessels',
         'label': 'Artery · CTA', 'provenance': 'observed · CTA', 'sourceProvenance': 'observed', 'threshold': None},
        {'name': 'cst_tract', 'path': tract_mask, 'streamlinePath': tract_trk, 'bundle': 'CST_left',
         'kind': 'tract', 'label': 'CST_left · DTI tract', 'provenance': 'estimated · DTI',
         'sourceProvenance': 'estimated', 'threshold': None},
    ]
    case, receipt = conversion.convert(
        head['t1'], head['labels'], head['lut'], case_id='generated-multimodal', source_layers=layers,
        spacing_mm=1.5, classification='generated multimodal head', display_label='generated multimodal',
        modality='T1c',
    )
    assert case.metadata['selected_modality'] == 'T1c (resampled host grid)'
    assert 'head_915' not in case.compartments and 'head_916' not in case.compartments
    assert 'head_915' in case.source_compartments
    assert receipt['roles']['ct_skull'] == 'cortical_bone'
    assert 'MRI_bone_estimate_not_CT' not in case.unknowns
    assert 'measured_CT_bone' not in case.metadata['data_case']['missing_anatomy']
    assert 'tracts_missing' not in case.unknowns
    assert 'acquired_vessels_missing' not in case.unknowns
    derived, _scene, _landmarks = host.build_host_rehearsal(case)
    rows = {row['name']: row for row in derived.metadata['surgical_properties'][host.PROPERTY]['layers']}
    assert rows['Skull cortical bone']['provenance'] == 'observed · measured CT bone'

    save_case(case, tmp_path / 'host.ressectionlab')
    sources_path = conversion.host_sources(receipt, tmp_path / 'host.ressectionlab', tmp_path)
    record = json.loads(sources_path.read_text())
    assert record['vesselMask'] == str(vessel_mask)
    assert record['vesselProbability'] == str(vessel_prob)
    assert record['tracts'] == [{'bundle': 'CST_left', 'path': str(tract_trk), 'toHost': np.eye(4).tolist()}]

    script = Path(__file__).resolve().parents[1] / 'scripts' / 'build_operative_source_surfaces.py'
    spec = importlib.util.spec_from_file_location('build_operative_source_surfaces', script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.converted_host_paths(sources_path)['vesselProbability'] == str(vessel_prob)
    tract_trk.unlink()
    with pytest.raises(ValueError, match='SOURCE_SURFACES_SOURCE_MISSING: tracts:CST_left'):
        module.converted_host_paths(sources_path)


def test_build_host_from_head_model_cli_resolves_modality_probability_and_tracts(head, tmp_path, monkeypatch):
    affine, (x, y, z) = _grid(1.5, 112)
    r = np.sqrt(x * x + y * y + z * z)
    vessel_mask = _save(tmp_path / 'v.nii.gz', ((np.abs(x) <= 2.) & (r <= 58.)).astype(np.uint8), affine)
    vessel_prob = _save(tmp_path / 'vp.nii.gz', np.clip(1. - np.abs(x) / 3., 0., 1.).astype(np.float32), affine)
    tract_mask = _save(tmp_path / 'tm.nii.gz', (((x + 12.) ** 2 + y ** 2 <= 9.) & (r <= 55.)).astype(np.uint8), affine)
    tract_trk = tmp_path / 'cst.trk'
    tract_trk.write_bytes(b'trk')
    spec_path = tmp_path / 'spec.json'
    spec_path.write_text(json.dumps({
        'caseId': 'cli-multimodal', 'patientId': 'PAT-CLI', 'displayLabel': 'CLI multimodal',
        'classification': 'generated test', 'spacingMm': 1.5, 'modality': 'T1c',
        't1': str(head['t1']), 'headLabels': str(head['labels']), 'colourTable': str(head['lut']),
        'sourceLayers': [
            {'name': 'lesion', 'path': str(head['lesion']), 'kind': 'tumor', 'label': MODEL_LABEL,
             'provenance': 'estimated', 'sourceProvenance': 'estimated',
             'toHost': head['toHost'].tolist(), 'threshold': None},
            {'name': 'vessels', 'path': str(vessel_mask), 'probabilityPath': 'vp.nii.gz', 'kind': 'vessels',
             'label': 'Artery · CTA', 'provenance': 'observed', 'sourceProvenance': 'observed', 'threshold': None},
            {'name': 'cst', 'path': str(tract_mask), 'streamlinePath': 'cst.trk', 'bundle': 'CST',
             'kind': 'tract', 'label': 'CST · DTI', 'provenance': 'estimated', 'sourceProvenance': 'estimated',
             'threshold': None},
        ],
    }))
    script = Path(__file__).resolve().parents[1] / 'scripts' / 'build_host_from_head_model.py'
    cli_spec = importlib.util.spec_from_file_location('build_host_from_head_model', script)
    cli = importlib.util.module_from_spec(cli_spec)
    cli_spec.loader.exec_module(cli)
    out = tmp_path / 'out'
    monkeypatch.setattr('sys.argv', ['build_host_from_head_model.py', str(spec_path), str(out)])
    cli.main()
    sources = json.loads((out / 'host-sources.json').read_text())
    assert sources['vesselProbability'] == str(vessel_prob)
    assert sources['tracts'] == [{'bundle': 'CST', 'path': str(tract_trk), 'toHost': np.eye(4).tolist()}]
