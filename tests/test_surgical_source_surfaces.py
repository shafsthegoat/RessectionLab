"""Source-resolution display surfaces of an operative rehearsal, on a layered-sphere host.

The host is built here, so these checks run without the owner's drive: its
head model, T1, tumour mask, a vessel model on its own grid and a tract file
are written as NIfTI/TRK files beside a saved host study.
"""
from __future__ import annotations

import json
import zipfile

import nibabel as nib
import numpy as np
import pytest

from resectionlab import surgical_host_rehearsal as host
from resectionlab import surgical_source_surfaces as surfaces
from resectionlab.core import CaseData, SourceRef
from resectionlab.imaging import save_case

SPACING, SIZE = 1.5, 112
CODES = {'skin': 911, 'subcutaneous': 907, 'cortical': 915, 'cancellous': 916, 'csf': 24, 'cortex': 3, 'white': 2}
LAYERS = {
    'skin': {'kind': 'context', 'label': 'Skin · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'subcutaneous': {'kind': 'context', 'label': 'Other-Tissues · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'cortical': {'kind': 'skull', 'label': 'Bone-Cortical · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'cancellous': {'kind': 'skull', 'label': 'Bone-Cancellous · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'csf': {'kind': 'context', 'label': 'CSF · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'cortex': {'kind': 'brain', 'label': 'Left-Cerebral-Cortex · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'white': {'kind': 'brain', 'label': 'Left-Cerebral-White-Matter · T1 MODEL ESTIMATE', 'provenance': 'estimated'},
    'rim': {'kind': 'tumor', 'label': 'Synthetic Rim · GENERATED', 'provenance': 'simulated'},
    'core': {'kind': 'tumor', 'label': 'Synthetic Core · GENERATED', 'provenance': 'simulated'},
}
RADII = {'skin': 75., 'skullOuter': 68., 'skullInner': 60., 'pial': 58.5, 'white': 55.}


def _grid():
    affine = np.diag([SPACING, SPACING, SPACING, 1.])
    affine[:3, 3] = -SPACING * (SIZE - 1) / 2
    axis = np.arange(SIZE) * SPACING + affine[0, 3]
    x, y, z = np.meshgrid(axis, axis, axis, indexing='ij')
    return affine, x, y, z


def sphere_host():
    """A layered head of 75 mm radius with a tumour under its vertex (as in the host rehearsal tests)."""
    affine, x, y, z = _grid()
    r = np.sqrt(x * x + y * y + z * z)
    tumour = np.sqrt(x * x + y * y + (z - 44.) ** 2)
    masks = {
        'skin': (r <= 75.) & (r > 72.), 'subcutaneous': (r <= 72.) & (r > 68.),
        'cortical': ((r <= 68.) & (r > 65.)) | ((r <= 62.) & (r > 60.)), 'cancellous': (r <= 65.) & (r > 62.),
        'csf': (r <= 60.) & (r > 58.5), 'cortex': (r <= 58.5) & (r > 55.), 'white': r <= 55.,
        'rim': (tumour <= 11.) & (tumour > 6.), 'core': tumour <= 6.,
    }
    healthy = {name: masks[name].copy() for name in ('cortex', 'white')}
    for name in ('cortex', 'white'):
        masks[name] &= tumour > 11.
    metadata = {'anatomy_layers': {name: dict(LAYERS[name]) for name in masks}, 'is_synthetic': True,
                'display_label': 'layered sphere host', 'split': {'role': 'DEVELOPMENT'},
                'data_case': {'classification': 'synthetic_scenario_on_test_host'}}
    mri = np.zeros((SIZE,) * 3, dtype=np.float32)
    for value, name in enumerate(masks, 1):
        mri[masks[name]] = value / 10.
    case = CaseData(case_id='sphere-host', revision=1, affine=affine, mri=mri, compartments=masks,
                    source_refs=(SourceRef('layered-sphere', 'synthetic://test/layered-sphere', provenance='simulated'),),
                    metadata=metadata, source_compartments={**masks, **healthy})
    return case, masks, healthy


def _nifti(path, data, affine):
    image = nib.Nifti1Image(data, affine)
    image.header.set_xyzt_units('mm')
    image.set_sform(affine, 1)
    image.set_qform(affine, 1)
    nib.save(image, str(path))
    return str(path)


VESSEL_SHIFT = np.array([2., -1., 0.])


@pytest.fixture(scope='module')
def built(tmp_path_factory):
    directory = tmp_path_factory.mktemp('source-surfaces')
    case, masks, healthy = sphere_host()
    host_path = directory / 'host.ressectionlab'
    save_case(case, host_path)
    operative, scene, landmarks = host.build_host_rehearsal(case)
    affine = case.affine
    labels = np.zeros(case.mri.shape, np.int16)
    for name in ('skin', 'subcutaneous', 'cortical', 'cancellous', 'csf'):
        labels[masks[name]] = CODES[name]
    labels[healthy['cortex']] = CODES['cortex']
    labels[healthy['white']] = CODES['white']
    tumour = np.zeros(case.mri.shape, np.uint8)
    tumour[masks['core']] = 1
    tumour[masks['rim']] = 2
    _, x, y, z = _grid()
    t1 = np.clip(75.5 - np.sqrt(x * x + y * y + z * z), 0, 1).astype(np.float32) * 800.
    # A vessel model on its own 0.5 mm grid: a straight tube 1 mm in radius across the cortex at
    # z = 57 (vessel frame), placed in the host by a translation.
    vessel_affine = np.diag([.5, .5, .5, 1.])
    vessel_affine[:3, 3] = [-20., -6., 51.]
    vi, vj, vk = np.meshgrid(*(np.arange(n) for n in (80, 24, 24)), indexing='ij')
    vy = vj * .5 - 6.
    vz = vk * .5 + 51.
    vessel = (np.hypot(vy, vz - 57.) <= 1.).astype(np.uint8)
    to_host = np.eye(4)
    to_host[:3, 3] = VESSEL_SHIFT
    tract_path = directory / 'bundle.trk'
    streamline = np.column_stack([np.linspace(-10, 10, 41), np.zeros(41), np.full(41, 40.)]).astype(np.float32)
    tractogram = nib.streamlines.Tractogram([streamline], affine_to_rasmm=np.eye(4))
    nib.streamlines.save(tractogram, str(tract_path))
    paths = {
        'hostStudy': str(host_path),
        'headLabels': _nifti(directory / 'labels.nii.gz', labels, affine),
        't1': _nifti(directory / 't1.nii.gz', t1, affine),
        'tumourLabels': _nifti(directory / 'tumour.nii.gz', tumour, affine),
        'tumourCodes': {'tumour_core': 1, 'tumour_rim': 2},
        'vesselMask': _nifti(directory / 'vessel.nii.gz', vessel, vessel_affine),
        'vesselToHost': to_host.tolist(),
        'tracts': [{'bundle': 'Bundle', 'path': str(tract_path), 'toHost': np.eye(4).tolist()}],
    }
    asset = surfaces.build_assets(operative, paths)
    return {'directory': directory, 'operative': operative, 'landmarks': landmarks, 'paths': paths, 'asset': asset,
            'context': surfaces.operative_context(operative), 'scene': scene}


def _surface(asset, name):
    arrays = asset['arrays']
    key = 'surface.' + name
    return {field: arrays[key + '.' + field] for field in
            ('positions', 'normals', 'triangles', 'cells', 'ownerCells', 'body', 'bodyEdgeMm')
            if key + '.' + field in arrays}


def test_surfaces_are_smooth_and_follow_their_label_boundaries(built):
    header = built['asset']['header']
    assert header['schema'] == surfaces.SCHEMA and header['hostVerified'] is True
    rows = {row['name']: row for row in header['surfaces']}
    assert {'skin', 'skullOuter', 'skullInner', 'dura', 'pial', 'white', 'tumourRim', 'tumourCore'} <= set(rows)
    for name, radius in RADII.items():
        mesh = _surface(built['asset'], name)
        r = np.linalg.norm(mesh['positions'], axis=1)
        # Within half a source voxel of the layer boundary, on average and almost everywhere.
        assert abs(np.median(r) - radius) < .75, name
        assert rows[name]['labelDeviation']['meanAbsMm'] < .75, name
        # Smooth: neighbouring normals turn by a few degrees on a 60-75 mm sphere, not by label steps.
        assert rows[name]['quality']['normalStepMeanDeg'] < 4., name
        # Normals point outward (away from the sphere centre).
        assert np.mean(np.einsum('ij,ij->i', mesh['normals'], mesh['positions']) > 0) > .98, name
        assert mesh['positions'].dtype == np.float32 and mesh['triangles'].dtype == np.uint32
        assert .4 < rows[name]['quality']['meanEdgeMm'] < 1.1, name
    assert rows['skin']['provenance']['origin'] == 'acquired'
    assert rows['skullOuter']['provenance']['origin'] == 'estimated'
    assert 'not CT' in rows['skullOuter']['provenance']['estimate']
    assert rows['dura']['provenance']['origin'] == 'assumed'
    assert rows['tumourRim']['provenance']['origin'] == 'generated'
    for row in rows.values():
        assert row['provenance']['sha256'] and row['provenance']['resolutionMm']
    tumour = _surface(built['asset'], 'tumourRim')['positions']
    assert abs(np.median(np.linalg.norm(tumour - [0., 0., 44.], axis=1)) - 11.) < 1.


def test_vertices_map_back_to_their_cell_and_layer(built):
    context = built['context']
    affine, shape, labels = context['affine'], context['shape'], context['labels']
    names = context['names']
    rows = {row['name']: row for row in built['asset']['header']['surfaces']}
    inverse = np.linalg.inv(affine)
    for name in ('skin', 'skullOuter', 'pial', 'tumourRim'):
        mesh = _surface(built['asset'], name)
        cells, owners = mesh['cells'], mesh['ownerCells']
        ijk = np.rint(mesh['positions'].astype(float) @ inverse[:3, :3].T + inverse[:3, 3]).astype(int)
        inside = cells >= 0
        # The rest lies in the 10 mm margin around the grid (the skin covers the whole head).
        assert inside.mean() > (.5 if name == 'skin' else .8)
        assert np.all(cells[~inside] == -1) and np.all(owners[~inside] == -1)
        assert np.array_equal(np.ravel_multi_index(ijk[inside].T, shape), cells[inside])
        owned = owners >= 0
        assert owned[inside].mean() > .95, name
        layer_ids = {names.index(layer) + 1 for layer in rows[name]['layers']}
        assert set(np.unique(labels.flat[owners[owned]]).tolist()) <= layer_ids, name
        # The owner lies near its vertex.
        owner_ijk = np.column_stack(np.unravel_index(owners[owned], shape))
        assert np.percentile(np.linalg.norm((owner_ijk - ijk[owned]), axis=1), 99) <= 3.
    assert rows['pial']['layers'] == ['Cerebral cortex']
    assert rows['skin']['layers'] == ['Scalp skin']


def test_flap_patches_bind_to_their_bodies_with_smooth_outlines(built):
    context, landmarks = built['context'], built['landmarks']
    affine = context['affine']
    entry = np.asarray(landmarks['entryCenterRasMm'])
    outward = np.asarray(landmarks['outwardRasUnit'])
    for name, code, radius in (('skin', 1, None), ('skullOuter', 2, 22.), ('skullInner', 2, 22.), ('dura', 3, None)):
        mesh = _surface(built['asset'], name)
        positions = mesh['positions'].astype(float)
        lateral = np.linalg.norm((positions - entry) - np.outer((positions - entry) @ outward, outward), axis=1)
        # The near side only: the whole-head skin also passes behind the entry on the far side of the head.
        centre = (lateral < 5.) & ((positions - entry) @ outward > -30.)
        assert centre.any() and np.all(mesh['body'][centre] == code), name
        assert np.all(mesh['bodyEdgeMm'][centre] > 5.), name
        far = lateral > 60.
        assert not np.any(mesh['body'][far]), name
        if radius is not None:
            flagged = mesh['body'] == code
            # The bone flap is a 22 mm disc: flagged vertices stay inside it and fill it.
            assert lateral[flagged].max() < radius + 1.5 and np.mean(lateral[mesh['body'] == 0] > radius - 1.5) > .99
    outlines = built['asset']['header']['outlines']
    bone = built['asset']['arrays'][outlines['bone']['outer']['points']].astype(float)
    distance = np.linalg.norm((bone - entry) - np.outer((bone - entry) @ outward, outward), axis=1)
    assert abs(np.median(distance) - 22.) < 1.5 and distance.std() < 1.
    # Smooth: successive outline steps are 0.5 mm and turn gently.
    steps = np.diff(np.vstack([bone, bone[:1]]), axis=0)
    assert np.allclose(np.linalg.norm(steps, axis=1)[:-1], .5, atol=.05)
    turn = np.degrees(np.arccos(np.clip(np.einsum('ij,ij->i', steps[:-1], steps[1:]) /
                                        (np.linalg.norm(steps[:-1], axis=1) * np.linalg.norm(steps[1:], axis=1)), -1, 1)))
    assert turn.max() < 10.
    # The outline lies on the outer table (radius 68 mm on the sphere).
    assert abs(np.median(np.linalg.norm(bone, axis=1)) - 68.) < 1.
    scalp = built['asset']['arrays'][outlines['scalp']['outer']['points']]
    hinge = built['asset']['arrays'][outlines['scalp']['outer']['hinge']]
    assert hinge.any() and not hinge.all() and abs(np.median(np.linalg.norm(scalp, axis=1)) - 75.) < 1.


def test_vessels_and_tracts_are_mapped_into_host_ras(built):
    header, arrays = built['asset']['header'], built['asset']['arrays']
    vessels = header['vessels']
    assert vessels['origin'] == 'estimated' and vessels['complete'] is False
    points = arrays['vessels.centrelinePoints']
    # The tube runs along x at (y, z) = (0, 57) in its own frame; the host sees it shifted.
    assert np.allclose(np.median(points[:, 1:], axis=0), [0. + VESSEL_SHIFT[1], 57. + VESSEL_SHIFT[2]], atol=.3)
    assert np.allclose(np.median(arrays['vessels.centrelineRadii']), 1., atol=.25)
    assert vessels['coverage']['centrelineMm'] > 25. and vessels['coverage']['graphComponents'] == 1
    assert set(np.unique(arrays['vessels.segmentKind']).tolist()) <= {0}
    assert arrays['vessels.wallTriangles'].dtype == np.uint32 and len(arrays['vessels.wallPositions'])
    tract = header['tracts'][0]
    assert tract['bundle'] == 'Bundle' and tract['exported'] == 1
    line = arrays[tract['arrays']['points']]
    assert np.allclose(line[[0, -1]], [[-10., 0., 40.], [10., 0., 40.]], atol=1e-4)


def test_asset_round_trip_and_refusals(built, tmp_path):
    asset, operative = built['asset'], built['operative']
    path = tmp_path / surfaces.ASSET_NAME
    header = surfaces.write_asset(asset, path)
    loaded = surfaces.read_asset(path, case_hash=operative.semantic_hash, host_case_hash=header['hostCaseHash'])
    assert loaded['header'] == header and set(loaded['arrays']) == set(asset['arrays'])
    for key, value in asset['arrays'].items():
        assert np.array_equal(loaded['arrays'][key], value) and loaded['arrays'][key].dtype == value.dtype
    with pytest.raises(ValueError, match='SOURCE_SURFACES_CASE_MISMATCH'):
        surfaces.read_asset(path, case_hash='sha256:' + '0' * 64)
    with pytest.raises(ValueError, match='SOURCE_SURFACES_HOST_MISMATCH'):
        surfaces.read_asset(path, host_case_hash='sha256:' + '1' * 64)
    # A changed array under the same header is refused.
    with np.load(path) as data:
        contents = {key: data[key] for key in data.files}
    contents['surface.skin.positions'] = contents['surface.skin.positions'] + np.float32(1.)
    tampered = tmp_path / 'tampered.npz'
    np.savez_compressed(tampered, **contents)
    with pytest.raises(ValueError, match='SOURCE_SURFACES_INVALID'):
        surfaces.read_asset(tampered)
    # A host study that is not the rehearsal host is refused at build time.
    other = tmp_path / 'other.ressectionlab'
    with zipfile.ZipFile(other, 'w') as archive:
        archive.writestr('manifest.json', json.dumps({'case_semantic_hash': 'sha256:' + '2' * 64}))
    with pytest.raises(ValueError, match='SOURCE_SURFACES_HOST_MISMATCH'):
        surfaces.build_assets(operative, {**built['paths'], 'hostStudy': str(other)})


def test_bridge_operation_reports_unavailable_then_returns_the_asset(built, tmp_path):
    from resectionlab.desktop_bridge import BridgeSession, _Request, BridgeError
    operative = built['operative']
    case_path = tmp_path / 'case' / 'host-rehearsal.ressectionlab'
    case_path.parent.mkdir()
    save_case(operative, case_path)
    session = BridgeSession(tmp_path / 'transfers')
    try:
        def call(operation, args):
            return session.execute(operation, args, _Request(operation), lambda *_: None)
        opened = call('loadCase', {'path': str(case_path)})
        case_hash = opened['caseHash']
        assert case_hash == operative.semantic_hash
        missing = call('operativeSourceSurfaces', {'caseHash': case_hash, 'casePath': str(case_path)})
        assert missing['status'] == 'unavailable' and missing['code'] == 'ASSET_NOT_FOUND' and missing['reason']
        assert call('operativeSourceSurfaces', {'caseHash': case_hash})['code'] == 'ASSET_PATH_REQUIRED'
        with pytest.raises(BridgeError):
            call('operativeSourceSurfaces', {'caseHash': case_hash, 'casePath': 'relative/case.ressectionlab'})
        foreign = dict(built['asset'], header={**built['asset']['header'], 'operativeCaseHash': 'sha256:' + '3' * 64})
        surfaces.write_asset(foreign, tmp_path / 'foreign.npz')
        refused = call('operativeSourceSurfaces', {'caseHash': case_hash, 'assetPath': str(tmp_path / 'foreign.npz')})
        assert refused['status'] == 'unavailable' and refused['code'] == 'SOURCE_SURFACES_CASE_MISMATCH'
        surfaces.write_asset(built['asset'], case_path.parent / surfaces.ASSET_NAME)
        result = call('operativeSourceSurfaces', {'caseHash': case_hash, 'casePath': str(case_path)})
        assert result['status'] == 'available' and result['header']['schema'] == surfaces.SCHEMA
        assert set(result['arrays']) == set(built['asset']['arrays'])
        descriptor = result['arrays']['surface.pial.positions']
        assert descriptor['dtype'] == 'float32' and descriptor['shape'][1] == 3
        raw = np.fromfile(descriptor['path'], dtype='<f4').reshape(descriptor['shape'])
        assert np.array_equal(raw, built['asset']['arrays']['surface.pial.positions'])
        assert result['arrays']['surface.pial.triangles']['dtype'] == 'uint32'
        assert result['arrays']['surface.skin.cells']['dtype'] == 'int32'
        # The renderer reads the arrays after the reply: they outlive the request's pruning
        # and are released when the next case is installed.
        from pathlib import Path
        kept = [Path(row['path']) for row in result['arrays'].values()]
        session.prune_transfers()
        assert all(path.exists() for path in kept)
        call('loadCase', {'path': str(case_path)})
        session.prune_transfers()
        assert not any(path.exists() for path in kept)
    finally:
        session.close()


def test_dura_is_one_continuous_sheet_with_assumed_thickness(built):
    rows = {row['name']: row for row in built['asset']['header']['surfaces']}
    dura = rows['dura']['provenance']
    assert dura['origin'] == 'assumed' and .5 <= dura['thicknessMm'] <= .8
    assert dura['sheet']['boundaryLoops'] == 1
    mesh = _surface(built['asset'], 'dura')
    assert len(surfaces.boundary_loops(mesh['triangles'].astype(np.int64))) == 1
    # It lines the inner table (radius 60 mm on the sphere) just inside it.
    r = np.linalg.norm(mesh['positions'], axis=1)
    assert abs(np.median(r) - (60. - dura['sheet']['offsetMm'])) < .9


def test_interior_holes_are_closed_and_the_outer_rim_kept():
    n = 8
    points = np.array([[i, j, 0.] for i in range(n) for j in range(n)])
    faces = []
    for i in range(n - 1):
        for j in range(n - 1):
            if (i, j) in ((3, 3), (3, 4), (4, 3), (4, 4)):
                continue
            a, b = i * n + j, (i + 1) * n + j
            faces += [[a, b, a + 1], [a + 1, b, b + 1]]
    faces = np.array(faces)
    assert len(surfaces.boundary_loops(faces)) == 2
    filled, new_faces, closed = surfaces.fill_interior_holes(points, faces)
    assert closed == 1 and len(filled) == len(points) + 1
    assert len(surfaces.boundary_loops(new_faces)) == 1
    # The closure keeps the sheet's winding (all normals still +z).
    a, b, c = (filled[new_faces[:, k]] for k in range(3))
    assert np.all(np.cross(b - a, c - a)[:, 2] > 0)


def test_cortical_vessel_extension_adds_only_connected_supported_voxels():
    shape = (40, 20, 20)
    affine = np.eye(4)
    labels = np.zeros(shape, np.int32)
    labels[:, :, :10] = 3  # cortex below z = 10
    mask = np.zeros(shape, bool)
    mask[5:20, 10, 11] = True  # a vessel on the cortical surface
    probability = np.where(mask, .9, .05).astype(np.float32)
    probability[20:30, 10, 11] = .35  # its faint continuation: connected, supported
    probability[5:15, 3, 11] = .35  # a separate faint line: not connected
    probability[20:30, 15, 18] = .35  # isolated and 8 mm above the cortex
    crop = tuple(slice(0, n) for n in shape)
    margin = np.ones(shape, bool)

    def sample(cells, volume, fill):
        out = np.full(len(cells), fill, volume.dtype)
        out[:] = volume[tuple(np.asarray(cells).T)]
        return out

    extension = surfaces._cortical_extension(mask, probability, crop, labels, [1., 1., 1.], margin, sample)
    added = extension['mask']
    assert added[20:30, 10, 11].all()
    assert not added[5:15, 3, 11].any() and not added[20:30, 15, 18].any()
    assert extension['voxels'] == 10 and extension['threshold'] < .5


def test_registration_moves_a_misplaced_sheet_into_the_band_and_leaves_a_fitting_one():
    """A sphere 2 mm outside a ball's boundary is moved within the tolerance; one on it barely moves."""
    from scipy import ndimage as nd
    from skimage.measure import marching_cubes
    grid = np.indices((48, 48, 48)).astype(float) - 23.5
    ball = np.linalg.norm(grid, axis=0) <= 15.
    field = surfaces.label_distance(ball, (1., 1., 1.))
    smooth = nd.gaussian_filter(field, 1.)
    affine = np.eye(4)
    affine[:3, 3] = -23.5
    distance = lambda p: surfaces.sample_points(smooth, affine, p, cval=None)
    for radius, moved in ((17.2, True), (15.2, False)):
        verts, faces, _, _ = marching_cubes((np.linalg.norm(grid, axis=0) <= radius).astype(float), .5)
        points = verts - 23.5
        before = distance(points)
        out, receipt = surfaces.register_points(points, faces, distance, tolerance=.5)
        after = distance(out)
        assert np.abs(after).max() <= .55, radius
        if moved:
            assert np.median(before) > 1.5 and receipt['movedVertices'] > .9 * len(points)
            # It stays a smooth sphere: radii agree.
            assert np.std(np.linalg.norm(out, axis=1)) < .25
        else:
            # Only the binary isosurface's own corners leave the band; nothing moves far.
            assert receipt['movedVertices'] < .25 * len(points)
            assert np.linalg.norm(out - points, axis=1).max() < .5


def test_registered_asset_keeps_triangles_and_rebinds_to_the_working_grid(built):
    asset = surfaces.register_asset(built['asset'], built['operative'])
    header = asset['header']
    assert header['workingGridRegistration']['toleranceMm'] == surfaces.REGISTRATION_TOLERANCE_MM
    rows = {row['name']: row for row in header['surfaces']}
    context = built['context']
    for name in ('skin', 'skullOuter', 'skullInner', 'dura', 'pial', 'white'):
        receipt = rows[name]['workingGridRegistration']
        assert receipt['withinAfter'] >= .98, (name, receipt)
        assert receipt['withinAfter'] >= receipt['withinBefore'], name
        before, after = _surface(built['asset'], name), _surface(asset, name)
        assert np.array_equal(before['triangles'], after['triangles'])
        # Bindings follow the registered positions.
        cells, owners = surfaces.bind_cells(after['positions'].astype(float), context, dict((n, r) for n, r, _ in surfaces.SURFACES)[name])
        assert np.array_equal(cells, after['cells']) and np.array_equal(owners, after['ownerCells'])
        assert np.mean(np.einsum('ij,ij->i', after['normals'], after['positions']) > 0) > .98, name
    # White matter and the tumour stay inside the registered brain, under the pia.
    for name in surfaces.UNDER_PIA:
        if name in rows:
            assert rows[name]['workingGridRegistration']['insideBrain']['insetMm'] == surfaces.WHITE_INSET_MM
    brain = surfaces.working_grid_masks(context)['pial']
    field = surfaces.label_distance(brain, (float(np.linalg.norm(context['affine'][:3, 0])),) * 3)
    white = _surface(asset, 'white')['positions'].astype(float)
    assert np.percentile(surfaces.sample_points(field, context['affine'], white, cval=None), 99) < -.3
    # An arachnoid, when the brain has sulci the grid fills, is assumed and lies on the engine's envelope.
    if 'arachnoid' in rows:
        assert rows['arachnoid']['provenance']['origin'] == 'assumed'
        arachnoid = _surface(asset, 'arachnoid')['positions'].astype(float)
        assert np.abs(surfaces.sample_points(field, context['affine'], arachnoid, cval=None)).max() < 1.


def test_bind_pial_boundary_writes_landmarks_bound_to_the_new_case(built, tmp_path):
    """The bound case opens in the host rehearsal: its landmarks carry the new caseHash and sceneId."""
    import importlib.util
    from pathlib import Path
    from resectionlab.imaging import load_case, read_case_artifacts
    from resectionlab.surgical_engine import SurgicalEngine
    from resectionlab.surgical_environment import load_environment
    script = Path(__file__).resolve().parents[1] / 'scripts' / 'build_operative_source_surfaces.py'
    spec = importlib.util.spec_from_file_location('build_operative_source_surfaces', script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    operative, scene, landmarks = built['operative'], built['scene'], built['landmarks']
    source = tmp_path / 'source' / 'host-rehearsal.ressectionlab'
    source.parent.mkdir()
    record = {'mapping': scene.regions, 'branches': {'main': SurgicalEngine(scene).snapshot()}, 'branchId': 'main',
              'position': 0, 'parents': {'main': None}, 'timeline': {'main': []}}
    save_case(operative, source, artifacts={'surgical_toolbox': record})
    (source.parent / 'landmarks.json').write_text(json.dumps(landmarks))
    asset = tmp_path / surfaces.ASSET_NAME
    surfaces.write_asset(surfaces.register_asset(built['asset'], operative), asset)
    result = module.bind_pial_boundary(source, asset, tmp_path / 'bound', source.parent / 'landmarks.json')
    bound = Path(result['case'])
    rebound = json.loads(Path(result['landmarks']).read_text())
    assert rebound['caseHash'] == load_case(bound).semantic_hash != landmarks['caseHash']
    assert rebound['sceneId'] == load_environment(bound).identity != landmarks['sceneId']
    assert rebound['sourceCaseId'] == load_case(bound).case_id
    assert {k: v for k, v in rebound.items() if k not in ('caseHash', 'sceneId', 'sourceCaseId')} == \
        {k: v for k, v in landmarks.items() if k not in ('caseHash', 'sceneId', 'sourceCaseId')}
    assert read_case_artifacts(bound)['surgical_toolbox']['mapping'] == scene.regions
    assert 'sourcePialBoundaryV1' in load_environment(bound).properties
    # Landmarks of another case, or an existing output, are refused.
    with pytest.raises(ValueError, match='do not bind'):
        module.bind_pial_boundary(source, asset, tmp_path / 'other', Path(result['landmarks']))
    with pytest.raises(FileExistsError):
        module.bind_pial_boundary(source, asset, tmp_path / 'bound', source.parent / 'landmarks.json')


def test_subdivide_refines_only_long_edges_and_keeps_points():
    points = np.array([[0., 0, 0], [4, 0, 0], [0, 4, 0], [10, 10, 0], [10.5, 10, 0], [10, 10.5, 0]])
    faces = np.array([[0, 1, 2], [3, 4, 5]])
    refined, triangles = surfaces._subdivide(points, faces, max_edge_mm=1.5, levels=2)
    assert np.array_equal(refined[:6], points)
    assert [3, 4, 5] in triangles.tolist() and len(triangles) == 1 + 16
    lengths = np.linalg.norm(refined[triangles] - refined[np.roll(triangles, -1, axis=1)], axis=2)
    assert lengths.max() <= np.hypot(4, 4) / 4 + 1e-9


def test_under_pia_pushes_only_vertices_above_the_inset():
    grid = np.stack(np.meshgrid(np.arange(-4., 5), np.arange(-4., 5)), -1).reshape(-1, 2)
    pial = np.column_stack([grid, np.zeros(len(grid))])
    normals = np.tile([0., 0, 1], (len(pial), 1))
    points = np.array([[0., 0, .2], [1, 0, -1.], [0, 1, -.3]])
    faces = np.array([[0, 1, 2]])
    moved, receipt = surfaces._under_pia(points, faces, pial, normals, np.array([True, True, False]))
    assert moved[0, 2] <= -surfaces.UNDER_PIA_MM + .02
    assert np.allclose(moved[2], points[2])  # not movable
    # A neighbour already deep enough may be relaxed with the pushed vertex but stays under the inset.
    assert moved[1, 2] <= -surfaces.UNDER_PIA_MM and receipt['movedVertices'] == 1
