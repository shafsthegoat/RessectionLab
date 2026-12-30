"""A traced cortical vein placed on the working grid: opt-in, under the dura, every displaced cell accounted for."""
import copy

import numpy as np
import pytest
from scipy import ndimage

from resectionlab import surgical_host_rehearsal as host, surgical_vein_estimate as veins
from resectionlab.surgical_source_surfaces import add_vein_estimate
from test_surgical_host_rehearsal import sphere_host

SHAPE = (40, 40, 30)
DURA, CORTEX = 18, 14


def record(branches, host_case_hash='sha256:0'):
    return {'schema': veins.SCHEMA, 'provenance': veins.PROVENANCE, 'readers': 1, 'reviewStatus': 'unreviewed',
            'hostCaseHash': host_case_hash, 'source': 'test', 'resolutionMm': .9, 'positionUncertaintyMm': 1.,
            'omitted': [], 'branches': branches}


def branch(identity, points, diameter=2., entry=(4., 20., 21.)):
    points = np.asarray(points, float)
    return {'id': identity, 'name': f'Cortical vein {identity} (estimated)', 'stationsRasMm': points.tolist(),
            'diameterMm': [diameter] * len(points), 'sinusEntryRasMm': list(entry)}


def line(a, b, count=20):
    return np.linspace(a, b, count)


@pytest.fixture
def slab():
    """A flat field: brain to k 14, free space, a one-cell dura at k 18, an epidural gap, bone from k 22, a sinus."""
    k = np.broadcast_to(np.arange(SHAPE[2]), SHAPE)
    role = {'cortex': (k <= CORTEX) & (k > 10), 'white': k <= 10, 'dura': k == DURA, 'csf': (k > CORTEX) & (k < DURA),
            'cortical_bone': k >= 22, 'vein': np.zeros(SHAPE, bool)}
    role['vein'][:4, :, 19:22] = True
    return {name: np.array(mask) for name, mask in role.items()}


def test_a_vein_read_above_the_dura_is_placed_under_it_and_joins_the_sinus(slab):
    before = {name: mask.copy() for name, mask in slab.items()}
    masks, receipt = veins.place(record([branch('1', line((6, 20, 20), (24, 20, 20)))]), slab, SHAPE, np.eye(4))
    cells, row = masks['1'], receipt['branches'][0]
    assert all(np.array_equal(slab[name], before[name]) for name in slab)   # the anatomy itself is not edited here
    assert ndimage.label(cells)[1] == 1 and row['cells'] == cells.sum()
    assert not (cells & (slab['cortical_bone'] | slab['vein'])).any()
    assert (ndimage.binary_dilation(cells) & slab['vein']).any() and row['joinsSinus'] and row['meets'] == ['sinus']
    # Away from the sinus the dura stays whole; it is crossed only between the first station and the sinus.
    assert not cells[8:, :, DURA:].any() and (cells & slab['dura']).any()
    assert row['displacedCells']['dura'] == (cells & slab['dura']).sum() <= row['sinusCrossingCells']
    named = sum(row['displacedCells'].values())
    assert named == row['cells']                                            # every displaced cell has a name
    # The free space is wider than the vein: it rests on the brain (top face at 14.5), one radius above it.
    assert np.allclose(np.array(row['placedRasMm'])[5:, 2], CORTEX + .5 + 1.) and min(row['inwardShiftMm']) > 0.


def test_a_second_branch_entering_at_the_same_point_joins_the_first(slab):
    masks, receipt = veins.place(record([branch('1', line((6, 20, 20), (24, 20, 20))),
                                         branch('2', line((5, 21, 20), (12, 34, 20)))]), slab, SHAPE, np.eye(4))
    assert not (masks['1'] & masks['2']).any()
    assert receipt['branches'][1]['meets'] and ndimage.label(masks['1'] | masks['2'] | slab['vein'])[1] == 1


def test_a_branch_far_from_any_sinus_stays_under_the_dura(slab):
    slab['vein'][:] = False
    masks, receipt = veins.place(record([branch('1', line((10, 20, 20), (24, 20, 20)), entry=(10, 20, 20))]),
                                 slab, SHAPE, np.eye(4))
    assert receipt['branches'][0]['joinsSinus'] is False and not (masks['1'] & slab['dura']).any()


@pytest.mark.parametrize('change, message', [
    (lambda r: r.update(provenance='patient'), 'VEIN_ESTIMATE_INVALID'),
    (lambda r: r.pop('resolutionMm'), 'VEIN_ESTIMATE_INVALID'),
    (lambda r: r.update(hostCaseHash='sha256:1'), 'VEIN_ESTIMATE_OTHER_HOST'),
    (lambda r: r['branches'][0].update(name='Artery'), 'VEIN_ESTIMATE_INVALID'),
    (lambda r: r['branches'][0]['stationsRasMm'].__setitem__(3, [30., 20., 20.]), 'untraced gap'),
])
def test_an_incomplete_or_foreign_estimate_is_refused(change, message):
    value = record([branch('1', line((6, 20, 20), (24, 20, 20)))])
    veins.validate(value, host_case_hash='sha256:0')
    change(value)
    with pytest.raises(ValueError, match=message):
        veins.validate(value, host_case_hash='sha256:0')


def test_the_scene_gains_one_vein_region_per_branch_and_nothing_else_changes():
    case = sphere_host()
    options = dict(operative_scenario=True, intact_opening={'schema': 'test'})
    _, plain, _ = host.build_host_rehearsal(case, **options)
    arc = np.radians(np.linspace(-9, 9, 20))
    value = record([branch('1', np.column_stack((60 * np.sin(arc), np.full(20, 3.), 60 * np.cos(arc))), entry=(-9., 3., 59.))],
                   case.semantic_hash)
    derived, scene, _ = host.build_host_rehearsal(case, vein_estimate=copy.deepcopy(value), **options)
    assert [r['name'] for r in scene.regions][:-1] == [r['name'] for r in plain.regions]
    region = scene.regions[-1]
    assert region['name'] == 'Cortical vein 1 (estimated)' and region['material'] == 'vessel'
    changed = scene.labels != plain.labels
    assert changed.any() and np.array_equal(changed, scene.labels == region['id'])
    assert derived.metadata['anatomy_layers'][region['name']]['provenance'] == veins.PROVENANCE
    declared = scene.properties[veins.PROPERTY]['branches'][0]
    assert sum(declared['placement']['displacedCells'].values()) == changed.sum()
    segment, = [s for s in scene.properties['vesselBleedingV1']['segments'] if s['name'] == region['name']]
    assert segment['kind'] == 'vein' and segment['cellCount'] == changed.sum()
    assert veins.PROPERTY not in plain.properties
    with pytest.raises(ValueError, match='REQUIRES_INTACT_OPENING'):
        host.build_host_rehearsal(case, operative_scenario=True, vein_estimate=value)


def test_the_drawn_wall_is_bound_to_the_declared_vein_cells(slab):
    value = record([branch('1', line((6, 20, 20), (24, 20, 20)))])
    masks, receipt = veins.place(value, slab, SHAPE, np.eye(4))
    declared = veins.declaration(value, receipt)

    class Case:
        compartments = {declared['branches'][0]['name']: masks['1']}
    context = {'affine': np.eye(4), 'shape': SHAPE, 'case': Case,
               'metadata': {'surgical_properties': {veins.PROPERTY: declared}}}
    old = {'centrelinePoints': np.zeros((2, 3), np.float32), 'centrelineRadii': np.ones(2, np.float32),
           'centrelineOffsets': np.array([0, 2], np.uint32), 'segmentKind': np.array([1], np.uint8),
           'segmentInsideBox': np.array([1], np.uint8), 'segmentSupport': np.array([0], np.uint8),
           'wallPositions': np.zeros((3, 3), np.float32), 'wallNormals': np.zeros((3, 3), np.float32),
           'wallTriangles': np.array([[0, 1, 2]], np.uint32), 'wallSegment': np.array([0, 0, 1], np.uint32),
           'wallCells': np.full(3, -1, np.int32)}
    header = {'coverage': {'segments': 1, 'centrelineMm': 0., 'centrelineInsideBoxMm': 0., 'centrelineMmByKind': {}},
              'wall': {'vertices': 3, 'triangles': 1}}
    header, arrays = add_vein_estimate(context, header, {'vessels.' + key: value for key, value in old.items()})
    segment = arrays['vessels.wallSegment']
    assert segment[:3].tolist() == [0, 0, 2] and set(segment[3:]) == {1}   # the junction index moves past the branch
    assert arrays['vessels.segmentKind'].tolist() == [1, 2]
    assert masks['1'].flat[arrays['vessels.wallCells'][3:]].all()
    assert arrays['vessels.wallTriangles'][1:].min() >= 3 and arrays['vessels.wallTriangles'].max() < len(segment)
    assert arrays['vessels.centrelineOffsets'][-1] == len(arrays['vessels.centrelineRadii'])
    assert header['veinEstimate']['branches'][0]['wallToHeldCellCentreMm']['maximum'] < 2.
