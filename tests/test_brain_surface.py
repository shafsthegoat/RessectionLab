"""Surface revision 2: dura against the bone over the whole head, no pre-stripped plane, the brain raised to the scan's edge."""
import numpy as np
import pytest
from scipy import ndimage

from resectionlab import surgical_brain_surface as surfaces, surgical_host_rehearsal as host
from resectionlab.surgical_source_surfaces import _dural_sheet, cells_under_pia, fit_raised_pia, model_cortex, pia_left_out
from test_surgical_host_rehearsal import sphere_host

SHAPE = (30, 30, 24)


def record(points, host_case_hash='sha256:0', **changes):
    return {'schema': surfaces.SCHEMA, 'provenance': surfaces.PROVENANCE, 'readers': 1, 'reviewStatus': 'unreviewed',
            'hostCaseHash': host_case_hash, 'source': 'test', 'resolutionMm': 1.2, 'positionUncertaintyMm': 1.,
            'maximumRaiseMm': 5., 'columnsUnread': {}, 'pointsRasMm': np.asarray(points, float).tolist(), **changes}


def slab():
    """Brain to k 10 with a sulcus to k 3 at i 20 to 22, free space to k 15, bone from k 16."""
    i, _, k = np.ogrid[:SHAPE[0], :SHAPE[1], :SHAPE[2]]
    top = np.where((i >= 20) & (i <= 22), 3, 10)
    role = {'cortex': np.broadcast_to(k <= top, SHAPE).copy(), 'cortical_bone': np.broadcast_to(k >= 16, SHAPE).copy()}
    role['csf'] = ~(role['cortex'] | role['cortical_bone'])
    for name in ('cancellous_bone', 'white', 'deep', 'cerebellum', 'brainstem', 'vein'):
        role[name] = np.zeros(SHAPE, bool)
    return role


def grid_points(height, low=4, high=26):
    i, j = np.meshgrid(np.arange(low, high), np.arange(low, high), indexing='ij')
    return np.column_stack((i.ravel(), j.ravel(), np.full(i.size, float(height))))


def test_the_brain_rises_to_the_edge_and_a_sulcus_stays_open():
    role = slab()
    before = role['cortex'].copy()
    effect, raised = surfaces.raise_brain(record(grid_points(13.5)), role, SHAPE, np.eye(4))
    assert len(raised) == effect['columnsRaised'] and all(before == 10 and added == 3 for _, _, before, added in raised)
    top = SHAPE[2] - 1 - np.argmax(role['cortex'][:, :, ::-1], axis=2)
    assert (top[5:19, 5:25] == 13).all() and (top[20:23, 5:25] == 3).all() and (top[:3] == 10).all()
    assert effect['cortexCellsAdded'] == (role['cortex'] & ~before).sum() and not (before & ~role['cortex']).any()
    assert effect['columnsLeftAsSulcus'] == 3 * 22 and not (role['cortex'] & role['csf']).any()


def test_the_brain_never_takes_the_cell_the_dura_needs_and_is_never_lowered():
    role = slab()
    surfaces.raise_brain(record(grid_points(15.5)), role, SHAPE, np.eye(4))
    assert role['cortex'][:, :, 14].any() and not role['cortex'][:, :, 15].any()
    lowered = slab()
    assert surfaces.raise_brain(record(grid_points(3.)), lowered, SHAPE, np.eye(4))[0]['cortexCellsAdded'] == 0
    assert np.array_equal(lowered['cortex'], slab()['cortex'])


def test_loose_pieces_of_a_declared_vein_are_released_and_the_sinus_stays():
    role = slab()
    role['vein'][:2, :, 13:15] = True               # the sinus: the largest piece
    role['vein'][10:12, 15, 14] = True              # a loose piece on the traced vein
    role['vein'][10:12, 26, 14] = True              # a loose piece elsewhere
    role['csf'] &= ~role['vein']
    line = np.column_stack((np.linspace(6, 18, 13), np.full(13, 15.), np.full(13, 14.)))
    released = surfaces.release_superseded_vessels({'branches': [{'stationsRasMm': line.tolist()}]}, role, SHAPE, np.eye(4))
    assert released == {'vein': 2} and role['csf'][10:12, 15, 14].all()
    assert role['vein'][:2, :, 13:15].all() and role['vein'][10:12, 26, 14].all()


def sinus_slab(depths):
    """Bone from k 16 to 20 with a sinus along i whose depth under the bone is ``depths[i]`` cells, brain below."""
    role = slab()
    role['cortical_bone'][:, :, 21:] = False
    role['skin'] = np.zeros(SHAPE, bool)
    role['skin'][:, :, 21:] = True
    for i, depth in enumerate(depths):
        role['vein'][i, 10:15, 16 - depth:16] = True
    for name in ('cortex', 'csf'):
        role[name] &= ~role['vein']
    role['dura'] = np.zeros(SHAPE, bool)
    return role


def test_the_sinus_gets_a_dural_roof_and_stays_one_lumen():
    depths = np.r_[np.full(12, 4), np.full(6, 1), np.full(12, 4)]
    role = sinus_slab(depths)
    old, bone_before = role['vein'].copy(), role['cortical_bone'].copy()
    roof, receipt = surfaces.sinus_roof(role, np.eye(4))
    touch = ndimage.generate_binary_structure(3, 2)
    assert not (role['vein'] & ndimage.binary_dilation(role['cortical_bone'], touch)).any()
    assert (role['vein'] | roof)[old].all() and roof[role['dura']].all()
    assert role['vein'][13:17, 10:15, 15].all() and roof[13:17, 10:15, 16].all()      # one cell deep: roofed from the bone
    assert not role['vein'][2:9, 10:15, 15].any() and not roof[2:9, 10:15, 16].any()     # deep: roofed from the label
    assert receipt['lumenPiecesAfter'] == 1 and receipt['faceJoinedLumenAfter'] == role['vein'].sum() and receipt['lumenCellsStillOnBone'] == 0
    assert receipt['lumenCellsBefore'] - receipt['lumenCellsAfter'] == receipt['fromLumenCells'] == (roof & old).sum()
    assert receipt['fromBoneCells'] == (bone_before & roof).sum() > 0
    assert role['cortical_bone'][:, :, 20].all()                                         # bone remains over the roof


def test_a_roof_is_never_laid_bare_to_the_scalp():
    role = sinus_slab(np.ones(30, int))
    role['cortical_bone'][:, :, 17:] = False
    role['skin'][:, :, 17:] = True
    roof, receipt = surfaces.sinus_roof(role, np.eye(4))
    assert not roof.any() and receipt['boneCellsLeftSoNoneIsBare'] > 0 and receipt['lumenCellsStillOnBone'] > 0


def test_the_dura_is_closed_over_vessels_and_tumour_lying_on_bone():
    role = sinus_slab(np.zeros(30, int))
    absent = np.zeros(SHAPE, bool)
    role.update(tumour_rim=absent.copy(), angiography_vessel=absent.copy(), vein=absent.copy())
    role['tumour_rim'][5:8, 5:8, 12:16] = True
    role['angiography_vessel'][12:20, 8, 15] = True
    role['vein'][20:26, 20, 15] = True
    role['cortical_bone'][24:, :, 17:] = False               # one cell of bone under the scalp here
    role['skin'][24:, :, 17:] = True
    for name in ('cortex', 'csf'):
        role[name] &= ~(role['tumour_rim'] | role['angiography_vessel'] | role['vein'])
    surfaces.assumed_dura(role)
    owned = {name: role[name].copy() for name in ('tumour_rim', 'angiography_vessel', 'vein')}
    receipt = surfaces.close_dura(role, np.eye(4), floor=2)
    assert role['dura'][5:8, 5:8, 16].all() and role['dura'][12:20, 8, 16].all() and role['dura'][20:23, 20, 16].all()
    assert (role['tumour_rim'] == owned['tumour_rim']).all() and (role['angiography_vessel'] == owned['angiography_vessel']).all()
    assert role['cortical_bone'][24:, :, 16].all()           # the dura is never laid bare to the scalp
    # Under the thin bone the vein gives the cell at its end and no more: it is neither parted nor eaten along.
    assert ndimage.label(role['vein'], np.ones((3, 3, 3)))[1] == 1 and receipt['fromVesselCells'] == 1
    assert receipt['cellsOnBoneBefore'] == 9 + 8 + 6 and receipt['cellsOnBoneAfter'] == len(receipt['leftOnBone'])
    on_bone = ndimage.binary_dilation(role['cortical_bone'])
    left = (role['tumour_rim'] | role['angiography_vessel'] | role['vein']) & on_bone
    assert left.sum() == receipt['cellsOnBoneAfter'] == 2
    deep = surfaces.close_dura(sinus_slab(np.full(30, 1)), np.eye(4), floor=20)
    assert deep['cellsOnBoneBefore'] == 0                    # below the floor vessels pass the skull


@pytest.mark.parametrize('change', [{'provenance': 'patient'}, {'resolutionMm': 0}, {'pointsRasMm': []}, {'hostCaseHash': 'x'}])
def test_an_incomplete_or_foreign_reading_is_refused(change):
    with pytest.raises(ValueError, match='BRAIN_SURFACE'):
        surfaces.validate(record(grid_points(12.), **change), host_case_hash='sha256:0')


@pytest.fixture(scope='module')
def heads():
    """The synthetic head on the taller grid of a 24 mm flap, with revision 1 and 2."""
    case = sphere_host()
    options = dict(operative_scenario=True, intact_opening={'schema': 'test'}, above_mm=78.)
    return [host.build_host_rehearsal(case, **options, **extra) for extra in ({}, {'surface_revision': 2})]


def test_the_whole_head_has_its_dura_whatever_the_grid_height(heads):
    def dura(scene):
        return scene.labels == next(r['id'] for r in scene.regions if r['name'] == 'Dura (assumed)')
    one, two = (dura(scene) for _, scene, _ in heads)
    entry = np.rint((np.linalg.inv(heads[0][1].affine) @ [*heads[0][2]['entryCenterRasMm'], 1.])[:2])
    away = np.hypot(*np.moveaxis(np.argwhere(np.ones(one.shape[:2])) - entry, -1, 0)).reshape(one.shape[:2]) > 35
    assert not one[away].any()                       # revision 1: none beyond the craniotomy on this grid
    assert two[away].sum() > 5000
    bone = np.isin(heads[1][1].labels, [r['id'] for r in heads[1][1].regions if r['material'] == 'bone'])
    assert ndimage.binary_dilation(bone, ndimage.generate_binary_structure(3, 2))[two].all()    # nothing stripped
    assert heads[1][2]['epiduralPlaneCells'] == 0 < heads[0][2]['epiduralPlaneCells']


def test_revision_2_is_declared_and_revision_1_is_not(heads):
    assert heads[1][1].properties[surfaces.PROPERTY]['surfaceRevision'] == 2
    assert surfaces.PROPERTY not in heads[0][1].properties
    with pytest.raises(ValueError, match='SURFACE_REVISION_2_REQUIRED'):
        host.build_host_rehearsal(sphere_host(), operative_scenario=True, surface_revision=2)


def test_the_sheet_is_drawn_only_over_dura_cells():
    labels = np.zeros((60, 60, 20), np.uint16)
    labels[:, :, 9] = 1
    labels[25:35, 25:35, 9] = 2                       # a sinus against the bone: no dura there
    body = np.zeros(labels.shape, bool)
    body[10:50, 10:50, 9] = True
    x, y = np.meshgrid(np.arange(60.), np.arange(60.), indexing='ij')
    points = np.column_stack((x.ravel(), y.ravel(), np.full(3600, 9.5)))
    a = np.array([60 * i + j for i in range(59) for j in range(59)])
    faces = np.concatenate((np.column_stack((a, a + 60, a + 1)), np.column_stack((a + 1, a + 60, a + 61))))
    normals = np.tile([0., 0., 1.], (3600, 1))
    context = {'affine': np.eye(4), 'shape': labels.shape, 'labels': labels, 'roleIds': {'dura': [1], 'vein': [2]},
               'exposure': {}, 'bodies': {'dura': {'mask': body}, 'bone': {'mask': body}},
               'metadata': {'surgical_properties': {}}}
    over = lambda sheet: np.all(np.abs(sheet[:, :2] - 29.5) < 2.5, axis=1).any()
    old, _, receipt = _dural_sheet(context, points, faces, normals)
    assert over(old) and 'heldByCellsMm' not in receipt
    context['metadata']['surgical_properties'][surfaces.PROPERTY] = {'surfaceRevision': 2}
    new, new_faces, receipt = _dural_sheet(context, points, faces, normals)
    assert len(new_faces) and not over(new) and receipt['holesClosed'] == 0 and receipt['boundaryLoops'] == 2


def test_held_dura_is_drawn_where_the_source_table_lies_off_its_cells():
    """The grid's bone edge can lie 2 mm from the source table (a sinus roof): the sheet must still cover the dura there."""
    labels = np.zeros((60, 60, 24), np.uint16)
    labels[:, :, 12:16] = 3
    labels[:, :, 11] = 1
    labels[20:40, 20:40, 11:14] = 0                   # thinner bone over the sinus, its roof two cells higher
    labels[20:40, 20:40, 13] = 2
    body = np.zeros(labels.shape, bool)
    body[10:50, 10:50, 11] = True
    x, y = np.meshgrid(np.arange(60.), np.arange(60.), indexing='ij')
    points = np.column_stack((x.ravel(), y.ravel(), np.full(3600, 11.)))
    a = np.array([60 * i + j for i in range(59) for j in range(59)])
    faces = np.concatenate((np.column_stack((a, a + 60, a + 1)), np.column_stack((a + 1, a + 60, a + 61))))
    context = {'affine': np.eye(4), 'shape': labels.shape, 'labels': labels, 'roleIds': {'dura': [1, 2], 'cortical_bone': [3]},
               'exposure': {}, 'bodies': {'dura': {'mask': body}, 'bone': {'mask': body}},
               'metadata': {'surgical_properties': {surfaces.PROPERTY: {'surfaceRevision': 2}}}}
    sheet, _, receipt = _dural_sheet(context, points, faces, np.tile([0., 0., 1.], (3600, 1)))
    assert np.all(np.abs(sheet[:, :2] - 29.5) < 2.5, axis=1).any() and receipt['boundaryLoops'] == 1


def test_revision_3_lifts_the_pia_onto_the_raised_cells_and_leaves_a_sulcus_open():
    """The world holds brain only inside the pia. A pia lifted by the cells added kept what it was short before, and the
    smoothing took more off narrow crowns: a third of the raised columns still held no tissue at the top."""
    size = 60
    x, y = np.meshgrid(np.arange(0., size, .5), np.arange(0., size, .5), indexing='ij')
    groove, short = np.abs(x - 30) <= 2, np.where(y < 30, .4, 1.2)            # the 1 mm cells fill the groove to k 20
    pit = (np.abs(x - 54) <= 2) & (np.abs(y - 30) <= 4)                       # the head model's pia ran under tumour here
    pia = np.where(groove, 12., np.where(pit, 9., 20.5 - short))
    points = np.column_stack((x.ravel(), y.ravel(), pia.ravel()))
    n = len(x)
    a = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)).ravel()
    faces = np.vstack((np.column_stack((a, a + n, a + 1)), np.column_stack((a + n, a + n + 1, a + 1))))
    raised = np.zeros((size, size), int)
    raised[10:50, 10:50] = 3
    raised[20, 10:50] = 5                                                     # a crown one column wide
    labels = (np.arange(40) <= (20 + raised)[..., None]).astype(np.uint16)
    labels[52:57, 26:35, 5:21] = 2                                            # not raised
    rows = [[int(i), int(j), 20, int(raised[i, j])] for i, j in np.argwhere(raised)]
    context = lambda revision: {'affine': np.eye(4), 'shape': labels.shape, 'labels': labels, 'roleIds': {'cortex': [1], 'tumour_rim': [2]},
                                'metadata': {'surgical_properties': {surfaces.PROPERTY: {
                                    'surfaceRevision': revision, 'brainSurface': {'raisedColumns': {'columns': rows}}}}}}
    assert fit_raised_pia(context(2), points, faces) == (points, None)
    lifted, receipt = fit_raised_pia(context(3), points, faces)
    height = lifted[:, 2].reshape(n, n)[::2, ::2]
    crown = np.s_[12:27, 12:48]
    assert np.abs(height[crown] - (20.5 + raised[crown])).max() < .5
    assert (height[29:32, 14:46] < 16.).all() and receipt['sulcusColumns'] >= 3 * 40
    assert np.abs(height[52:57, 26:35] - 20.5).max() < .5 and receipt['tumourColumns'] == 45
    assert np.array_equal(height[:6], pia[::2, ::2][:6]) and np.array_equal(height[54:, :20], pia[::2, ::2][54:, :20])


def test_revision_4_leaves_no_step_the_head_model_did_not_have():
    """One reading 5 mm above its neighbours made a crest one cell wide, and slivers of cortex on it hung on nothing."""
    edge = lambda x, y: 15.5 if x == 14 else 10.5
    points = np.array([[x, y, edge(x, y)] for x in range(4, 26) for y in range(4, 26)])
    role = slab()
    effect, raised = surfaces.raise_brain(record(points), role, SHAPE, np.eye(4), step=surfaces.STEP_CELLS)
    top = SHAPE[2] - 1 - np.argmax(role['cortex'][:, :, ::-1], axis=2)
    assert top[14, 15] == 13 and effect['stepLimit']['cellsTakenBack'] > 0       # 10 beside it, and nothing to raise there
    assert np.abs(np.diff(top[4:19, 4:26], axis=0)).max() <= surfaces.STEP_CELLS and (top[20:23] == 3).all()
    assert effect['cortexCellsAdded'] == sum(n for *_, n in raised) == (role['cortex'] & ~slab()['cortex']).sum()
    # Where the lower columns' own edge allows it they rise instead.
    role, points[:, 2] = slab(), np.where(points[:, 0] == 14, 15.4, 12.4)
    surfaces.raise_brain(record(points, maximumRaiseMm=6.), role, SHAPE, np.eye(4), step=2)
    top = SHAPE[2] - 1 - np.argmax(role['cortex'][:, :, ::-1], axis=2)
    assert top[14, 15] == 14 and top[13, 15] == 12


def test_filled_cortex_lies_under_the_pia_and_never_feeds_its_extraction():
    size = 20
    labels = (np.arange(24) <= 10)[None, None] * np.ones((size, size, 1), np.uint16)
    labels = labels.astype(np.uint16)
    labels[5, 5, 11] = 3                                                      # dura directly over the brain
    labels[12:14, 12:14, 4:11] = 2                                            # tumour the source pia runs under
    base = {'affine': np.eye(4), 'shape': labels.shape, 'labels': labels, 'roleIds': {'cortex': [1], 'tumour_rim': [2], 'dura': [3]}}
    held = lambda **more: {**base, 'metadata': {'surgical_properties': {surfaces.PROPERTY: {
        'surfaceRevision': 4, 'brainSurface': {'raisedColumns': {'columns': [[2, 2, 8, 2], [8, 8, 9, 1]]}}, **more}}}}
    points = np.array([[-1., -1, 12.2], [size, -1, 12.2], [size, size, 12.2], [-1, size, 12.2]])
    cells = cells_under_pia(held(), points, np.array([[0, 1, 2], [0, 2, 3]]))
    assert len(cells) == 2 * (size * size - 1)                                # k 11 and 12, none past the dura
    pia = np.full((size, size), 9.5)
    pia[2, 2], pia[12:14, 12:14] = 4., 3.
    left_out, _, counts = pia_left_out(held(), pia)
    assert left_out[8, 8, 10] and not left_out[2, 2].any() and counts['sulcusColumnsLeftOut'] == [[2, 2]]
    assert left_out[12, 12, 4:11].all() and counts['tumourColumns'] == 4
    filled = held(cortexUnderPia={'cells': cells.tolist()})
    filled['labels'] = labels.copy()
    filled['labels'].flat[cells] = 1
    assert model_cortex(filled).sum() == len(cells) and np.array_equal(pia_left_out(filled, pia)[0], left_out)


def test_flecks_join_the_tissue_round_them_and_vessels_keep_theirs():
    regions = [{'id': i, 'name': n, 'material': m} for i, (n, m) in enumerate((
        ('Subcutaneous tissue and galea', 'soft_tissue'), ('Skull cortical bone', 'bone'), ('Dura (assumed)', 'membrane'),
        ('Cerebral cortex', 'soft_tissue'), ('Vein', 'vessel'), ('Loose areolar tissue', 'soft_tissue')), 1)]
    roles = {1: 'subcutaneous', 2: 'cortical_bone', 3: 'dura', 4: 'cortex', 5: 'vein', 6: 'areolar'}
    labels = np.zeros((20, 20, 20), np.uint16)
    labels[:, :, 14:], labels[:, :, 10:14], labels[:, :, 9], labels[:, :, :5] = 1, 2, 3, 4
    labels[5, 5, 17] = 2                               # bone in the galea
    labels[8:11, 8:11, 6:10] = 5
    labels[9, 9, 7] = 3                                # dura inside a vein, on nothing else
    labels[15, 15, 7] = 4                              # brain in free space
    labels[2, 2, 14] = 6                               # a thin layer joined to the galea is no fleck
    before = labels == 5
    record = surfaces.join_flecks(labels, regions, roles)
    assert labels[2, 2, 14] == 6
    with pytest.raises(ValueError, match='UNKNOWN_ROLE'):
        surfaces.join_flecks(labels, regions, {**roles, 6: 'unheard_of'})
    assert labels[5, 5, 17] == 1 and labels[9, 9, 7] == 0 and labels[15, 15, 7] == 0
    assert np.array_equal(labels == 5, before) and (labels[:8, :, 9] == 3).all()
    assert {k: v['pieces'] for k, v in record['joined'].items()} == {'Skull cortical bone': 1, 'Dura (assumed)': 1, 'Cerebral cortex': 1}
    assert surfaces.unheld_vessels(labels, regions)['piecesTouching'] == {'Skull cortical bone': 1, 'Dura (assumed)': 1}
