"""The label boundary of pia-clipped-v3 (surgical_label_boundary): generated scenes only."""
import base64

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
    assert view['schema'] == 'resectionlab.material-boundary-view.v3'
    assert all(row[2] for row in view['rows'] if row[0] in cells)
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


def _view_values(view):
    """Decode only the published wall rows, including carrier cell and bit."""
    n, shape = view['subSamplesPerAxis'], tuple(view['shape'])
    local = np.column_stack(np.unravel_index(np.arange(n ** 3), (n,) * 3))
    values = {}
    for cell, label, vacant, fb, gb, cb in view['rows']:
        f, g, carrier = [np.full(n ** 3, default, np.int64) if encoded is None else
                         np.frombuffer(base64.b64decode(encoded), dtype=np.int8).astype(np.int64)
                         for encoded, default in ((fb, 127), (gb, 127), (cb, -1))]
        owner, bit = np.full(n ** 3, cell, np.int64), np.arange(n ** 3)
        carried = carrier >= 0
        points = np.asarray(np.unravel_index(cell, shape)) * n + local[carried]
        points += label_boundary.STENCIL[carrier[carried]]
        owner[carried] = np.ravel_multi_index((points // n).T, shape)
        bit[carried] = np.ravel_multi_index((points % n).T, (n,) * 3)
        assert vacant or (carrier == -1).all()
        values[cell] = (f, g, owner, bit)
    assert len(values) == len(view['rows'])
    return values


@pytest.mark.parametrize('case', ['parked', 'held', 'sulcus', 'removed', 'cleared', 'transport'])
def test_drawing_equals_contact(case, monkeypatch):
    import test_surgical_material_v3 as v3

    point = np.array([-8., 60., 83.9])
    if case == 'sulcus':
        engine = sulcus_engine(-8., labelBoundary=LABEL, bandMm=4.)
        _stride(engine, -8., strides=10)
    elif case == 'transport':
        monkeypatch.setitem(v3.V3, 'labelBoundary', LABEL)
        monkeypatch.setitem(v3.V3, 'bandMm', 4.)
        engine, _ = v3._transported_v3()
        v3._apply(engine, [-8., 60., 84.])
        from resectionlab import surgical_tissue_mechanics_v3 as mechanics
        original = mechanics.cut_transport

        def moving(engine):
            from copy import copy
            transport = copy(original(engine))
            transport.corners = transport.corners + [.02, .03, -.08]
            transport.motion_bound_mm = float(np.linalg.norm(transport.corners, axis=-1).max())
            return transport

        monkeypatch.setattr(mechanics, 'cut_transport', moving)
    else:
        engine = engine_v3(labelBoundary=LABEL, bandMm=4.)
    frame = rf._frame(engine, N)
    cell = int(np.ravel_multi_index(np.rint((point - frame.affine[:3, 3])).astype(int), frame.shape))
    if case in ('parked', 'held'):
        engine.state['operativeExposureV1']['bodies']['bone']['status'] = case
    if case == 'removed':
        engine.state['removed'] = [cell]
    elif case == 'cleared':
        from resectionlab.surgical_occupancy import MaterialOccupancy
        occupancy = MaterialOccupancy(engine.scene.labels, [cell], {})
        monkeypatch.setattr(engine, 'occupancy', lambda: occupancy)
    if case != 'removed':
        seed = cell if engine.scene.labels.ravel()[cell] else cell + frame.shape[1] * frame.shape[2]
        mask = boundary.initial_masks(engine, [seed])[0]
        if mask.any() and seed not in rf.state(engine)['emptied']:
            take = np.zeros_like(mask)
            take[np.flatnonzero(mask)[0]] = True
            if str(seed) not in rf.state(engine)['cells']:
                rf.remove_sub_samples(engine, {seed: take})
    view = boundary.view(engine)
    assert view['schema'] == 'resectionlab.material-boundary-view.v3'
    serialized = _view_values(view)
    for displaced in label_boundary.displaced_cells(engine).tolist():
        assert displaced in serialized
    original_reference = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name in {
        boundary.POLYTOPE_BUILDER, 'material-polytope-memo', boundary.TRANSPORT_NATIVE} or original_reference(name))
    want = boundary.polytopes(engine, point, point, .65)
    assert len(want)

    def decoded_rows(engine, field, frame, tab, cells, present, owners=False):
        # The cover is inside the edited band. Outside it, queried unlabelled rows are outside the net.
        missing = [int(c) for c in cells if c not in serialized]
        assert not engine.scene.labels.ravel()[missing].any()
        assert all(row is None for row in tab.vacant(missing))
        outside = np.full(frame.count, -127, np.int64)
        entries = [serialized.get(c, (outside, outside, np.full(frame.count, c), np.arange(frame.count)))
                   for c in cells.tolist()]
        return tuple(np.stack(column) for column in zip(*entries))

    monkeypatch.setattr(boundary, '_cell_values', decoded_rows)
    drawn = boundary.polytopes(engine, point, point, .65)
    assert v3._same_polytopes(drawn, want)


def test_wall_journal_updates_to_the_full_wall_after_cuts_and_body_moves(monkeypatch):
    from resectionlab.surgical_occupancy import MaterialOccupancy

    engine = sulcus_engine(-7.6, labelBoundary=LABEL)
    rng = np.random.default_rng(812)
    frame = rf._frame(engine, N)
    inverse = np.asarray(frame.inverse)
    cell = np.rint(inverse[:3, :3] @ [-7., 60., 83.] + inverse[:3, 3]).astype(int)
    offsets = np.array([[i, j, k] for i in (0, 1) for j in (-1, 0, 1) for k in (-1, 0)])
    candidates = np.ravel_multi_index((cell + offsets).T, frame.shape)
    labels = engine.scene.labels.ravel()
    original_occupancy = engine.occupancy
    cleared = int(candidates[0])
    occupancy = MaterialOccupancy(engine.scene.labels, [cleared], {})
    bone = engine.state['operativeExposureV1']['bodies']['bone']

    def read(cells):
        return {int(cell): tuple(np.asarray(value).tobytes() for value in row)
                for cell, row in zip(cells, zip(*boundary.wall_rows(engine, cells)))}

    cursor = boundary.wall_cursor(engine)
    held = read(boundary.wall_cells(engine))
    first_id = engine.state_id
    empty, kinds, box, cursor = boundary.wall_changes(engine, cursor)
    assert empty.size == kinds.size == 0 and (box[:3] > box[3:]).all()
    assert engine.state_id == first_id
    assert boundary.wall_changes(engine.fork(), cursor) is None

    for i in range(18):
        if i == 2:
            _stride(engine, -7.6, strides=8)
        elif i == 5:
            monkeypatch.setattr(engine, 'occupancy', lambda: occupancy)
        elif i == 6:
            monkeypatch.setattr(engine, 'occupancy', original_occupancy)
        elif i == 10:
            source = int(candidates[-1])
            engine.state['removed'].append(source)
            rf.reconcile(engine, {source})
        elif i in (3, 8, 11, 15):
            bone['status'] = {3: 'parked', 8: 'held', 11: 'attached', 15: 'supported'}[i]
        else:
            source = int(rng.choice(candidates))
            if labels[source] and source not in engine.state['removed'] and source not in rf.state(engine)['emptied']:
                stored = rf.state(engine)['cells'].get(str(source))
                bits = (rf._unpack(stored, frame.count) if stored is not None else
                        boundary.initial_masks(engine, [source])[0])
                take = np.zeros_like(bits)
                take[rng.choice(np.flatnonzero(bits), min(i + 1, bits.sum()), replace=False)] = True
                if take.any():
                    rf.remove_sub_samples(engine, {source: take})
        cells, kinds, box, cursor = boundary.wall_changes(engine, cursor)
        assert cells.dtype == np.int64 and kinds.dtype == np.uint8 and box.dtype == np.int32
        assert np.array_equal(cells, np.unique(cells)) and kinds.all()
        if len(cells):
            coords = np.array(np.unravel_index(cells, frame.shape))
            assert np.array_equal(box, np.r_[coords.min(axis=1), coords.max(axis=1)])
        now = boundary.wall_cells(engine)
        published = set(now.tolist())
        for source in cells:
            if source not in published:
                held.pop(source, None)
        held.update(read(cells[np.isin(cells, now)]))
        assert held == read(now), i
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', {'material-journal'})
    assert boundary.wall_changes(engine, cursor) is None


def _labelled_clock_engine():
    from registered_cortex_coupon import registered_cortex
    engine = SurgicalEngine(registered_cortex(84.2)[0])
    outcome = engine.step({'slot': 'right', 'operation': 'configure', 'duration': .1, 'clockRevision': 1,
                           'steppingRevision': 3, 'worldClockHz': 40, 'removalField': {**V3, 'labelBoundary': LABEL}})
    assert outcome['status'] == 'accepted', outcome.get('reason')
    return engine


def _transition_hooks(monkeypatch, owner):
    """Exercise the two engine hook sites directly until the integration hunk is applied."""
    prepare = SurgicalEngine._prepare_step
    if 'begin_wall_transition' in prepare.__code__.co_names:
        return
    transition_clone = SurgicalEngine._transition_clone

    def tracked_prepare(engine, *args, **kwargs):
        def staged_clone(source):
            candidate = transition_clone(source)
            if source is engine:
                boundary.begin_wall_transition(source, candidate)
            return candidate

        with monkeypatch.context() as scope:
            scope.setattr(SurgicalEngine, '_transition_clone', staged_clone)
            result = prepare(engine, *args, **kwargs)
        if engine is owner and result[0] is not None:
            boundary.accept_wall_transition(engine, result[0])
        return result

    monkeypatch.setattr(SurgicalEngine, '_prepare_step', tracked_prepare)


def _wall_record(engine, cells=None):
    if cells is None:
        cells = boundary.wall_cells(engine)
    return {int(cell): tuple(np.asarray(v).tobytes() for v in row)
            for cell, row in zip(cells, zip(*boundary.wall_rows(engine, cells)))}


def test_wall_cursor_follows_carving_ticks_and_a_recorded_action(monkeypatch):
    from resectionlab.surgical_episode_loop import EpisodeLoop
    from test_surgical_stepping_revision_3 import CUT, open_access, pose
    engine = _labelled_clock_engine()
    open_access(engine)
    for action in ({'operation': 'exchange', 'instrument': 'cusa'},
                   {'operation': 'place', 'pose': pose([-8., 60., 86.4])},
                   {'operation': 'move', 'pose': pose([-8., 60., 84.8])},
                   {'operation': 'activate', 'parameters': CUT}):
        result = engine.step({'slot': 'right', 'duration': .2, **action})
        assert result['status'] == 'accepted', result.get('reason')

    cursor, rows = boundary.wall_cursor(engine), _wall_record(engine)
    _transition_hooks(monkeypatch, engine)
    initial = rf.state(engine)['removedSubSamples']
    seen = []

    def publish(revision, current, row):
        nonlocal cursor
        changes = boundary.wall_changes(current, cursor)
        assert changes is not None, revision
        cells, kinds, _, cursor = changes
        if (kinds & boundary.DROPPED).any():
            keep = np.isin(cells, boundary.wall_cells(current))
            for cell in cells[~keep]:
                rows.pop(cell, None)
            cells = cells[keep]
        rows.update(_wall_record(current, cells))
        assert rows == _wall_record(current), revision
        seen.append(len(cells))

    loop = EpisodeLoop(engine, publish=publish)
    loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose([-8., 60., 83.8]), 'apply': True,
                   'parameters': CUT, 'speedMmPerSecond': 2.})
    assert loop.run(ticks=24) == 'ticks'
    loop.close()
    assert any(seen) and rf.state(engine)['removedSubSamples'] > initial
    result = engine.step({'slot': 'left', 'operation': 'advance', 'duration': .025})
    assert result['status'] == 'accepted'
    publish('commit', engine, {})
    child = engine.fork()
    assert boundary.wall_changes(child, cursor) is None
    assert boundary.wall_changes(engine, cursor)[0].size == 0


@pytest.mark.parametrize('failure', ['discard', 'unrelated-state', 'unrelated-field'])
def test_wall_cursor_handles_a_failed_candidate_then_the_next_tick(monkeypatch, failure):
    from resectionlab.surgical_rollback_journal import Journal

    engine = _labelled_clock_engine()
    action = {'slot': 'left', 'operation': 'advance', 'duration': .025}
    frame = rf._frame(engine, N)
    voxel = boundary.affine_rows(np.array([[-8., 60., 83.]]), np.asarray(frame.inverse))[0]
    source = int(np.ravel_multi_index(np.rint(voxel).astype(int), frame.shape))
    take = boundary.initial_masks(engine, [source])[0]
    assert take.any()
    cursor = boundary.wall_cursor(engine)
    before = engine.state_id
    unrelated = _labelled_clock_engine().state
    _transition_hooks(monkeypatch, engine)
    execute = SurgicalEngine._execute

    def injected(candidate, action, duration, points, **options):
        rollback = Journal(candidate)
        rollback.before()
        rf.remove_sub_samples(candidate, {source: take})
        if failure == 'discard':
            raise ValueError('TEST_REFUSED_AFTER_WALL_WRITE')
        if failure == 'unrelated-state':
            rollback.base = unrelated, ()
        else:
            rollback.base[0]['cusaV4'][rf.PROPERTY] = unrelated['cusaV4'][rf.PROPERTY]
        rollback.rollback()
        return execute(candidate, action, duration, points, **options)

    with monkeypatch.context() as patch:
        patch.setattr(SurgicalEngine, '_execute', injected)
        result = engine.tick_uncommitted(action)
    if failure == 'discard':
        assert result['status'] == 'rejected' and engine.state_id == before
        assert boundary.wall_changes(engine, cursor)[0].size == 0
    else:
        assert result['status'] == 'accepted'
        assert boundary.wall_changes(engine, cursor) is None
        cursor = boundary.wall_cursor(engine)
    assert not rf.state(engine)['removedSubSamples']
    assert engine.tick_uncommitted(action)['status'] == 'accepted'
    assert boundary.wall_changes(engine, cursor)[0].size == 0


def test_wall_cursor_resyncs_after_save_and_restore(monkeypatch):
    engine = _labelled_clock_engine()
    cursor = boundary.wall_cursor(engine)
    _transition_hooks(monkeypatch, engine)
    assert engine.step({'slot': 'left', 'operation': 'advance', 'duration': .025})['status'] == 'accepted'
    assert boundary.wall_changes(engine, cursor) is not None
    restored = SurgicalEngine.restore(engine.scene, engine.snapshot())
    assert restored.state_id == engine.state_id
    assert boundary.wall_changes(restored, cursor) is None


@pytest.mark.parametrize('reference', [False, True], ids=['redo', 'copy'])
def test_wall_cursor_follows_repeated_contact_rollbacks_and_carves_afterward(monkeypatch, reference):
    from resectionlab.surgical_episode_loop import EpisodeLoop
    from test_surgical_episode_bridge import wall_coupon
    from test_surgical_stepping_revision_3 import CUT, pose

    engine = wall_coupon('pia-clipped-v3', label=True)
    cursor, rows = boundary.wall_cursor(engine), _wall_record(engine)
    if reference:
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', {'rollback-journal'})
    restore = boundary.restore_wall_checkpoint
    rebound = 0

    def track_restore(candidate, checkpoint):
        nonlocal rebound
        restore(candidate, checkpoint)
        pending = candidate.__dict__['_wall_transition']
        assert pending.field is rf.state(candidate)
        rebound += 1

    monkeypatch.setattr(boundary, 'restore_wall_checkpoint', track_restore)

    def publish(revision, engine, row):
        nonlocal cursor
        changes = boundary.wall_changes(engine, cursor)
        assert changes is not None, revision
        cells, kinds, _, cursor = changes
        if (kinds & boundary.DROPPED).any():
            keep = np.isin(cells, boundary.wall_cells(engine))
            for cell in cells[~keep]:
                rows.pop(cell, None)
            cells = cells[keep]
        rows.update(_wall_record(engine, cells))
        assert rows == _wall_record(engine), revision

    loop = EpisodeLoop(engine, publish=publish)

    def move(point, apply):
        loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': pose(point), 'speedMmPerSecond': 3.,
                       'apply': apply, 'parameters': {**CUT, 'irrigation': 0.}})
        assert loop.run(ticks=40, until=lambda: not loop.goals) == 'until'

    for _ in range(3):
        move([-8., 60., 82.8], True)
    assert rebound >= 2, [(goal.status, goal.reason) for goal in loop.ended]
    removed = rf.state(engine)['removedSubSamples']
    move([-8., 60., 85.], False)
    move([-9., 60., 85.], False)
    move([-9., 60., 82.8], True)
    assert rf.state(engine)['removedSubSamples'] > removed
    loop.close()
