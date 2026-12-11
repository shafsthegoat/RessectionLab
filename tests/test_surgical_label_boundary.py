"""The label boundary of pia-clipped-v3 (surgical_label_boundary): generated scenes only."""
import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_cusa_flat_tip as flat
from resectionlab import surgical_cusa_v4 as v4
from resectionlab import surgical_label_boundary as label_boundary
from resectionlab import surgical_material_boundary as boundary
from resectionlab import surgical_removal_field as rf
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_label_boundary import LabelNet

from test_surgical_material_v3 import Q, V3, engine_v3, vacancy_engine

N = 4
OFFSETS = np.stack(np.meshgrid(*[(np.arange(N) + .5) / N - .5] * 3, indexing='ij'), -1).reshape(-1, 3)
CLAMP = .5
QUANTUM = CLAMP / 127.
LABEL = {'law': label_boundary.LAW}


def phi(net, cells):
    return net.values(cells, OFFSETS, np.eye(4), CLAMP, QUANTUM).astype(np.int64)


def test_the_net_reproduces_an_oblique_plane():
    normal = np.array([1., .37, .21])
    normal /= np.linalg.norm(normal)
    grid = np.stack(np.meshgrid(*[np.arange(20)] * 3, indexing='ij'), -1)
    indicator = grid @ normal < 10.3
    near = (np.abs(grid @ normal - 10.3) < 1.5) & np.all((grid > 3) & (grid < 16), -1)
    cells = np.flatnonzero(near.ravel())
    got = phi(LabelNet(indicator), cells) * QUANTUM
    points = np.column_stack(np.unravel_index(cells, indicator.shape))[:, None, :] + OFFSETS[None]
    true = 10.3 - points @ normal
    close = np.abs(true) < .4
    # The labels' own terrace is 0.71 mm; the relaxed net follows the plane to the quantum's order.
    assert np.percentile(np.abs(got[close] - true[close]), 99) < .06


@pytest.mark.parametrize('oblique', [False, True])
def test_tissue_and_gap_are_treated_alike_and_one_voxel_features_survive(oblique):
    grid = np.stack(np.meshgrid(*[np.arange(14)] * 3, indexing='ij'), -1)
    if oblique:
        gap = np.abs(grid[..., 0] - grid[..., 1]) == 0  # a one-voxel (1, -1, 0) sulcus
    else:
        gap = grid[..., 0] == 6
    indicator = ~gap
    cells = np.arange(indicator.size)
    tissue, inverse = phi(LabelNet(indicator), cells), phi(LabelNet(~indicator), cells)
    # Symmetry: the sign flips exactly when tissue and gap swap.
    assert np.array_equal(tissue, -inverse)
    # Every one-voxel gap cell keeps open points and every tissue cell keeps material points.
    assert np.all((tissue[gap.ravel()] < 0).any(axis=1))
    assert np.all((tissue[~gap.ravel()] > 0).any(axis=1))
    # The cell centre side of a one-voxel feature stays at least 0.5 - THIN_BAND from the net.
    centre = np.flatnonzero(np.all(np.abs(OFFSETS) < .2, axis=1))
    assert np.all(tissue[gap.ravel()][:, centre] < 0)


def test_one_voxel_channel_and_bridge_stay():
    channel = np.ones((12, 12, 12), bool)
    channel[6, 6, :] = False
    bridge = ~channel
    for indicator, feature in ((channel, ~channel), (bridge, bridge)):
        values = phi(LabelNet(indicator), np.flatnonzero(feature.ravel()))
        sign = 1 if indicator is bridge else -1
        assert np.all((sign * values > 0).any(axis=1))


def test_the_declaration_is_v3_only_and_recorded_as_a_model_estimate():
    declared = {**rf.default_declaration(rf.REVISION_2), 'materialBoundary': 'pia-clipped-v2', 'cusaTipRevision': 2,
                'labelBoundary': LABEL}
    with pytest.raises(ValueError, match='labelBoundary requires materialBoundary pia-clipped-v3'):
        rf.validate(declared)
    with pytest.raises(ValueError, match='groups must include brain'):
        label_boundary.validate({'law': label_boundary.LAW, 'groups': ['bone']})
    engine = engine_v3(labelBoundary=LABEL)
    record = rf.state(engine)['materialBoundaryV1']['labelBoundary']
    assert record['law'] == label_boundary.LAW and record['groups'] == ['brain']
    assert record['provenance']['kind'] == 'model-estimate'
    assert record['band'] == {'thinVoxels': .125, 'thickVoxels': .5, 'thinRunVoxels': 2}


def sulcus_engine(x, **declared):
    """The coupon split by a one-voxel unlabelled sulcus at x = -8 (y 57..63, z 80..84), bridged by the pia top."""
    import registered_cortex_coupon as coupon
    original = coupon.SurgicalScene

    class Sulcus(original):
        def __init__(self, labels, *args, **kwargs):
            labels = labels.copy()
            origin = np.asarray(args[0][:3, 3], dtype=int)
            for y in range(57, 64):
                for z in range(80, 85):
                    labels[tuple(np.array([-8, y, z]) - origin)] = 0
            super().__init__(labels, *args, **kwargs)
    coupon.SurgicalScene = Sulcus
    try:
        scene, _ = coupon.registered_cortex(84.2)
    finally:
        coupon.SurgicalScene = original
    engine = SurgicalEngine(scene)
    for action in ({'operation': 'configure', 'removalField': {**V3, **declared}},
                   {'operation': 'exchange', 'instrument': 'cusa'},
                   {'operation': 'place', 'pose': {'position': [x, 60., 86.4], 'quaternion': Q}},
                   {'operation': 'activate'}):
        assert engine.step({'slot': 'right', 'duration': .22, **action})['status'] == 'accepted'
    return engine


def _same_as_reference(engine, end, axis):
    from resectionlab import surgical_material_native as material_native
    if material_native.module() is None:
        return
    sizes = []
    for a, b, r in ((end - 3. * axis, end + axis, 2.5), (end - axis, end, 1.1), (end, end, .6)):
        got = material_native.polytopes(engine, a, b, r)
        original = reference_paths.use_reference
        reference_paths.use_reference = lambda name: name == boundary.POLYTOPE_BUILDER or original(name)
        try:
            want = boundary.polytopes(engine, a, b, r)
        finally:
            reference_paths.use_reference = original
        sizes.append(len(want))
        assert got is not None
        for name in ('owners', 'bits', 'codes', 'vertices', 'counts', 'centres', 'radii'):
            x, y = getattr(got, name), getattr(want, name)
            assert x.dtype == y.dtype and x.shape == y.shape and np.array_equal(x, y), name
    assert max(sizes) > 0


def _stride(engine, x, strides=30, stride=.1):
    axis = flat.axis_of(Q)
    pose = np.array([x, 60., 84.2]) - .6 * axis
    advance = []
    for _ in range(strides):
        previous = pose
        pose, _ = flat.contact_limited_pose(engine, previous, previous + stride * axis, Q)
        advance.append(float((pose - previous) @ axis))
        v4.apply(engine, [], .1, {'amplitude': 1., 'aspiration': .5, 'irrigation': 0.}, position=pose,
                 key='right', quaternion=Q)
    return pose, axis, advance


def test_the_sulcus_stays_open_at_rest_and_no_labelled_cell_is_lost():
    engine = sulcus_engine(-8., labelBoundary=LABEL)
    labels = engine.scene.labels.ravel()
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    lo, hi = np.array([-11, 57, 80]), np.array([-5, 63, 84])
    origin = np.asarray(engine.scene.affine[:3, 3], dtype=int)
    box = np.stack(np.meshgrid(*[np.arange(a, b + 1) for a, b in zip(lo - origin, hi - origin)], indexing='ij'), -1)
    cells = np.ravel_multi_index(box.reshape(-1, 3).T, engine.scene.shape)
    f, g = boundary.material_rows(engine, cells)
    material = (f > 0) & (g > 0)
    sulcus = labels[cells] == 0
    # Labelled cells lost: none; the sulcus mid-plane holds no material (not closed).
    assert np.all(material[~sulcus].any(axis=1))
    mid = np.flatnonzero(np.abs(OFFSETS[:, 0]) < .2)
    assert sulcus.sum() == 35 and not material[sulcus][:, mid].any()


@pytest.mark.parametrize('x', [-8., -7.6, -8.4])
def test_the_tube_opens_the_sulcus_wall_without_stalling(x):
    """Labelled-corner ownership: every drawn polytope is owned by a retained sub-sample (no uncarvable sliver)."""
    engine = sulcus_engine(x, labelBoundary=LABEL)
    end, axis, advance = _stride(engine, x)
    assert min(advance[1:]) > 1e-3 and sum(advance) > 2.5
    rf.check_conservation(engine)
    boundary.check_front(engine)
    _same_as_reference(engine, end, axis)


@pytest.mark.parametrize('x', [-7.9, -8.3])
def test_the_tube_cuts_beside_an_unlabelled_column_under_the_label_boundary(x):
    engine = vacancy_engine(x, labelBoundary=LABEL)
    end, axis, advance = _stride(engine, x)
    assert min(advance[1:]) > 1e-3 and sum(advance) > 2.5
    rf.check_conservation(engine)
    boundary.check_front(engine)
    _same_as_reference(engine, end, axis)


def test_a_parked_body_is_not_material_at_its_rest_location():
    engine = engine_v3(labelBoundary=LABEL)
    cells = np.asarray(engine.scene.properties['operativeExposureV1']['bodies']['bone']['cells'], dtype=np.int64)
    cells = cells[:60]
    f, g = boundary.material_rows(engine, cells)
    assert ((f > 0) & (g > 0)).any()
    engine.state['operativeExposureV1']['bodies']['bone']['status'] = 'parked'
    assert label_boundary.displaced_key(engine) == ('bone',)
    f, g = boundary.material_rows(engine, cells)
    assert not ((f > 0) & (g > 0)).any()
    # Every flap parked: a displaced body's labelled cells are vacant and never carriers (the view, whose skin rows
    # border them, and the gathers must find every carrier).
    for name in ('scalp', 'dura'):
        engine.state['operativeExposureV1']['bodies'][name]['status'] = 'parked'
    view = boundary.view(engine)
    assert 'vacantRows' in view['labelBoundary']
    _same_as_reference(engine, np.array([-8., 60., 84.4]), flat.axis_of(Q))


def test_held_gathers_repeat_direct_gathers_under_the_label_boundary(monkeypatch):
    import test_surgical_material_v3 as v3
    monkeypatch.setitem(v3.V3, 'labelBoundary', LABEL)
    v3.test_held_gathers_repeat_direct_gathers_over_real_edits_with_transport(monkeypatch)


def test_native_repeats_the_reference_under_the_label_boundary_with_transport(monkeypatch):
    import test_surgical_material_v3 as v3
    monkeypatch.setitem(v3.V3, 'labelBoundary', LABEL)
    engine, axis = v3._transported_v3()
    for z in (85.0, 84.4, 84.0, 83.6):
        result = engine.step({'slot': 'right', 'operation': 'apply', 'duration': .15,
                              'pose': {'position': [axis[0] + .2, axis[1], z], 'quaternion': Q},
                              'parameters': {'amplitude': 1., 'aspiration': .5}})
        assert result['status'] in ('accepted', 'partial'), result
    rf.check_conservation(engine)
    boundary.check_front(engine)
    _same_as_reference(engine, np.asarray(engine.state['slots']['right']['position'], float), flat.axis_of(Q))
