"""Material boundary ``pia-clipped-v3``: the open CUSA tube against the drawn zero set.

Generated geometry only: analytic polytopes and the registered cortical coupon.
The checks are oracles for the declared research law (the collision primitive is
the drawn material, the tube's carve front clears its own drawn cut, the native
kernels repeat the reference), not tissue validation.
"""
import math

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_contact_native as native
from resectionlab import surgical_cusa_flat_tip as flat
from resectionlab import surgical_cusa_v4 as v4
from resectionlab import surgical_material_boundary as boundary
from resectionlab import surgical_removal_field as rf
from resectionlab.surgical_engine import SurgicalEngine

from registered_cortex_coupon import registered_cortex

Q = [1., 0., 0., 0.]
AXIS = flat.axis_of(Q)
V3 = {**rf.default_declaration(rf.REVISION_2), 'materialBoundary': 'pia-clipped-v3', 'cusaTipRevision': 3}


def box(lo, hi):
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    return np.array([[(lo, hi)[i][0], (lo, hi)[j][1], (lo, hi)[k][2]] for i in (0, 1) for j in (0, 1)
                     for k in (0, 1)])


def polys_of(*rows):
    width = max(len(r) for r in rows)
    vertices = np.stack([np.concatenate((r, np.repeat(r[:1], width - len(r), axis=0))) for r in rows])
    n = len(rows)
    return boundary.Polytopes(np.arange(n), np.zeros(n), np.zeros(n), vertices, [len(r) for r in rows])


def reference(monkeypatch):
    original = reference_paths.use_reference
    monkeypatch.setattr(reference_paths, 'use_reference',
                        lambda name: name == boundary.POLYTOPE_NATIVE or original(name))


def test_declaration_defines_v3_with_the_open_tube():
    assert rf.validate(V3)['materialBoundary'] == 'pia-clipped-v3'
    with pytest.raises(ValueError, match='pia-clipped-v3 is defined with cusaTipRevision 3'):
        rf.validate({**V3, 'cusaTipRevision': 2})
    assert rf.validate({**V3, 'suctionAcquisitionMaterial': 'material-boundary-v1'})
    with pytest.raises(ValueError, match='suctionAcquisitionMaterial'):
        rf.validate({**V3, 'materialBoundary': 'pia-clipped-v2', 'cusaTipRevision': 2,
                     'suctionAcquisitionMaterial': 'material-boundary-v1'})


@pytest.mark.parametrize('use_reference', [True, False])
def test_tube_touch_is_exact_on_boxes(monkeypatch, use_reference):
    if use_reference:
        reference(monkeypatch)
    face = np.zeros(3)
    axis = np.array([0., 0., 1.])
    ri, ro = .785, 1.
    cases = [  # (box, meets the metal annulus z in [-12, 0])
        (box([1.01, -.1, -1.], [1.5, .1, -.5]), False),     # 0.01 mm outside the outer wall
        (box([.99, -.1, -1.], [1.5, .1, -.5]), True),       # 0.01 mm into the wall
        (box([-.3, -.3, -1.], [.3, .3, -.5]), False),       # inside the open bore only
        (box([-.3, -.3, -1.], [.79, .3, -.5]), True),       # reaches the inner wall
        (box([.8, -.1, .01], [.9, .1, .5]), False),         # 0.01 mm ahead of the rim
        (box([.8, -.1, -.01], [.9, .1, .5]), True),
        (box([-2., -2., -.5], [2., 2., -.4]), True),        # a slab across the whole tube
    ]
    polys = polys_of(*(b for b, _ in cases))
    touched = boundary.tube_touch(polys, face, axis, -12., 0., ri, ro)
    assert touched.tolist() == [expected for _, expected in cases]
    # A diagonal box whose corner pokes 0.01 mm past the outer radius at 45 degrees.
    c = (1. - .01) / math.sqrt(2.)
    corner = polys_of(box([c, c, -1.], [c + .3, c + .3, -.5]))
    assert boundary.tube_touch(corner, face, axis, -12., 0., ri, ro).tolist() == [True]
    c = (1. + .01) / math.sqrt(2.)
    corner = polys_of(box([c, c, -1.], [c + .3, c + .3, -.5]))
    assert boundary.tube_touch(corner, face, axis, -12., 0., ri, ro).tolist() == [False]


def test_tube_touch_never_misses_a_sampled_point_inside(monkeypatch):
    reference(monkeypatch)
    rng = np.random.default_rng(3)
    rows = [rng.normal(size=(int(rng.integers(4, 11)), 3)) * .4 + rng.uniform(-1.2, 1.2, 3) for _ in range(300)]
    polys = polys_of(*rows)
    touched = boundary.tube_touch(polys, np.zeros(3), np.array([0., 0., 1.]), -1., 0., .785, 1.)
    for row, hit in zip(rows, touched, strict=True):
        weights = rng.dirichlet(np.ones(len(row)), size=400)
        p = weights @ row
        r = np.hypot(p[:, 0], p[:, 1])
        inside = (p[:, 2] >= -1.) & (p[:, 2] <= 0.) & (r >= .785) & (r <= 1.)
        if inside.any():
            assert hit


def test_swept_tube_stops_at_the_first_contact_and_capsule_meets_end_balls(monkeypatch):
    reference(monkeypatch)
    face, axis = np.zeros(3), np.array([0., 0., 1.])
    ahead = polys_of(box([.8, -.1, .4], [.9, .1, .6]))
    hit, t = boundary.tube_sweep(ahead, face, np.array([0., 0., .8]), axis, -12., 0., .785, 1., 30)
    assert hit and t * .8 == pytest.approx(.4, abs=1e-6) and t * .8 <= .4
    bore = polys_of(box([-.3, -.3, .4], [.3, .3, .6]))  # passes into the open bore
    assert boundary.tube_sweep(bore, face, np.array([0., 0., .8]), axis, -12., 0., .785, 1., 30) == (False, 1.)
    side = polys_of(box([1.2, -.1, -.5], [1.4, .1, -.3]))
    hit, t = boundary.tube_sweep(side, face, np.array([.4, 0., 0.]), axis, -12., 0., .785, 1., 30)
    assert hit and t * .4 == pytest.approx(.2, abs=1e-6)
    a, b = np.zeros(3), np.array([0., 0., 2.])
    off_end = polys_of(box([.3, .3, 2.2], [.5, .5, 2.4]))  # nearest corner sqrt(0.22) = 0.469 from b
    assert boundary.capsule_touch(off_end, a, b, .46).tolist() == [False]
    assert boundary.capsule_touch(off_end, a, b, .48).tolist() == [True]
    along = polys_of(box([.45, -.1, .5], [.6, .1, 1.]))
    assert boundary.capsule_touch(along, a, b, .44).tolist() == [False]
    assert boundary.capsule_touch(along, a, b, .46).tolist() == [True]


def engine_v3(top=84.2, **declared):
    scene, _ = registered_cortex(top)
    engine = SurgicalEngine(scene)
    for action in ({'operation': 'configure', 'removalField': {**V3, **declared}},
                   {'operation': 'exchange', 'instrument': 'cusa'},
                   {'operation': 'place', 'pose': {'position': [-8., 60., top + 2.2], 'quaternion': Q}},
                   {'operation': 'activate'}):
        assert engine.step({'slot': 'right', 'duration': .22, **action})['status'] == 'accepted'
    return engine


def plunge(engine, position, steps, quaternion=Q, stride=.05):
    axis = flat.axis_of(quaternion)
    position = np.asarray(position, float)
    for _ in range(steps):
        position, _ = flat.contact_limited_pose(engine, position, position + stride * axis, quaternion)
        v4.apply(engine, [], .025, {'amplitude': 1., 'aspiration': .5, 'irrigation': 0.}, position=position,
                 key='right', quaternion=quaternion)
    return position


@pytest.fixture(scope='module')
def plunged():
    engine = engine_v3()
    end = plunge(engine, [-8., 60., 84.8], 30)
    return engine, end


def test_open_tube_plunges_through_its_own_drawn_cut(plunged):
    engine, end = plunged
    # 30 strides of 0.05 mm from 84.8: no stall at the drawn wall of its own cut.
    assert end[2] == pytest.approx(84.8 - 30 * .05, abs=1e-9)
    totals = rf.check_conservation(engine)
    assert totals['removedSubSamples'] > 200 and totals['frontCells'] > 0
    boundary.check_front(engine)
    view = boundary.view(engine)
    assert view['materialBoundary'] == 'pia-clipped-v3' and view['contactPrimitive'] == boundary.POLYTOPE_PRIMITIVE
    # The metal touches no drawn material at its final pose (the cut clears the tube).
    radius, inner, length = flat.outer_radius(engine), flat.inner_radius(engine), flat.exact_length(engine)
    polys = boundary.polytopes(engine, end - length * AXIS, end, radius + .1)
    assert not boundary.tube_touch(polys, end, AXIS, -length, 0., inner, radius).any()


def test_polytope_vertices_are_the_drawn_surface_vertices(plunged):
    engine, end = plunged
    surfaces = boundary.material_surfaces(engine)
    polys = boundary.polytopes(engine, end - 3. * AXIS, end + AXIS, 2.5)
    live = np.concatenate([v[:c] for v, c in zip(polys.vertices, polys.counts, strict=True)])
    from scipy.spatial import cKDTree
    tree = cKDTree(live)
    for name in ('wall', 'pia'):
        vertices = surfaces[name]['verticesRas']
        near = np.linalg.norm(vertices[:, :2] - end[:2], axis=1) < 1.8
        distance, _ = tree.query(vertices[near])
        assert near.sum() > 50 and distance.max() < 1e-9


def test_front_only_stroke_keeps_bits_and_records_the_front():
    engine = engine_v3()
    end = plunge(engine, [-8., 60., 84.8], 14)
    before = rf.state(engine)['removedSubSamples']
    sweep, _ = flat.plan(engine, end, Q, 1., .5)
    assert sweep.zone['materialInStroke'] and sweep.zone['frontClearanceMm'][0] > 0.
    events = v4.apply(engine, [], .025, {'amplitude': 1., 'aspiration': .5, 'irrigation': 0.}, position=end,
                      key='right', quaternion=Q)
    assert events and rf.state(engine)['removedSubSamples'] >= before
    boundary.check_front(engine)
    rf.check_conservation(engine)


def test_frazier_acquisition_tests_the_drawn_polytopes_under_v3():
    from resectionlab import surgical_suction_traction as suction
    from resectionlab.surgical_scene import SurgicalScene
    from resectionlab.surgical_suction_acquisition import polytope_material, purchase
    from resectionlab.surgical_tool_profiles import frazier_suction_mouth
    scene, _ = registered_cortex(84.)
    properties = {**scene.properties, suction.PROPERTY: {'schema': suction.SCHEMA, 'acquisitionRevision': 1}}
    scene = SurgicalScene(scene.labels, scene.affine, scene.regions, scene.source, properties)
    engine = SurgicalEngine(scene)
    declaration = {**V3, 'suctionAcquisitionMaterial': 'material-boundary-v1'}
    assert engine.step({'slot': 'right', 'operation': 'configure', 'duration': .1,
                        'removalField': declaration})['status'] == 'accepted'
    assert engine.step({'slot': 'right', 'operation': 'exchange', 'instrument': suction.INSTRUMENT,
                        'duration': .1})['status'] == 'accepted'
    assert polytope_material(rf.state(engine))
    slot = engine.state['slots']['right']

    def mouth_at(z):
        return [-8., 60., z + frazier_suction_mouth().end[2]]
    held, footprint = purchase(engine, mouth_at(84.), Q, slot=slot)
    assert held and footprint['bore'] and footprint['rim']
    for clearance in (.02, .05, .5):
        assert not purchase(engine, mouth_at(84. + clearance), Q, slot=slot)[0]


def test_contact_parts_replace_the_bore_sphere_by_a_wall_ring():
    from resectionlab.surgical_motion import envelopes
    engine = engine_v3()
    slot = engine.state['slots']['right']
    parts = flat.contact_parts(engine, slot)
    assert [p[3] for p in parts].count('working') == flat.RING_CAPSULES
    assert all(p[3] != 'working' or p[2] == flat.ring_radius(engine) for p in parts)
    face = np.asarray(slot['position'])
    ends = np.array([p[1] for p in parts if p[3] == 'working']) - face
    assert np.allclose(np.linalg.norm(ends, axis=1), .5 * (flat.inner_radius(engine) + flat.outer_radius(engine)))
    # Every other slot and tip revision gets surgical_motion.envelopes unchanged.
    revision_2 = SurgicalEngine(engine.scene)
    for action in ({'operation': 'configure', 'removalField': rf.default_declaration(rf.REVISION_2)},
                   {'operation': 'exchange', 'instrument': 'cusa'}):
        assert revision_2.step({'slot': 'right', 'duration': .22, **action})['status'] == 'accepted'
    other = revision_2.state['slots']['right']
    expected = envelopes(revision_2.tools['cusa'], revision_2.parameters(other), other['position'], other['quaternion'])
    got = flat.contact_parts(revision_2, other)
    assert len(got) == len(expected) and all(
        np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1]) and a[2:] == b[2:] for a, b in zip(got, expected))


@pytest.mark.skipif(native._polytope_kernel('tube_touch') is None, reason='_contact_cpp without the v3 kernels')
def test_native_polytope_kernels_repeat_the_reference_bit_for_bit(monkeypatch):
    rng = np.random.default_rng(11)
    rows = [rng.normal(size=(int(rng.integers(3, 17)), 3)) * .35 + rng.uniform(-1.3, 1.3, 3) for _ in range(400)]
    rows += [np.repeat(rows[0][:1], 3, axis=0), box([.99, 0., -1.], [1.2, .1, 0.]), box([0., 0., 0.], [.5, .5, .5])]
    polys = polys_of(*rows)
    axis = rng.normal(size=3)
    axis /= np.linalg.norm(axis)
    face = rng.normal(size=3) * .1
    u, v = boundary.basis(axis)
    args = (polys.vertices, polys.counts, polys.centres, polys.radii)
    for z0, z1, rin, rout in ((-12., 0., .785, 1.), (-1., .3, 0., 1.), (0., 0., 0., .5), (-.5, .5, .9, .9)):
        got = native.tube_touch(*args, face, axis, u, v, z0, z1, rin, rout)
        want = boundary.tube_touch_reference(*args, face, axis, u, v, z0, z1, rin, rout)
        assert np.array_equal(np.asarray(got, bool), want)
    b = face + .9 * axis
    for radius in (.1, .4, .8):
        got = native.capsule_touch(*args, face, b, axis, u, v, .9, radius)
        want = boundary.capsule_touch_reference(*args, face, b, axis, u, v, .9, radius)
        assert np.array_equal(np.asarray(got, bool), want)
    for delta in (np.array([0., 0., 1.5]), rng.normal(size=3), np.zeros(3)):
        got = native.tube_sweep(*args, face, delta, axis, u, v, -12., 0., .785, 1., 24)
        want = boundary.tube_sweep_reference(*args, face, delta, axis, u, v, -12., 0., .785, 1., 24)
        assert got[0] == want[0] and got[1] == want[1]


def test_one_gather_per_substep_repeats_the_per_query_gathers(monkeypatch):
    """The substep gather (boundary.gather_tick) gives the same poses, contacts and field as a gather per query."""
    import json
    from scipy.spatial.transform import Rotation
    q = Rotation.from_euler('x', 25., degrees=True).as_quat().tolist()
    axis = flat.axis_of(q)
    runs = {}
    for reference in ((), (boundary.TICK_GATHER,), (boundary.MEMO,), (boundary.TICK_GATHER, boundary.MEMO)):
        original = reference_paths.use_reference
        monkeypatch.setattr(reference_paths, 'use_reference',
                            lambda name, ref=reference: name in ref or original(name))
        engine = engine_v3()
        pose, trace = np.array([-8., 60., 84.2]) - .6 * axis, []
        for _ in range(12):
            previous = pose
            pose, _ = flat.contact_limited_pose(engine, previous, previous + .1 * axis, q)
            contacts = sorted(flat.swept_contacts(engine, previous, q, pose, q))
            v4.apply(engine, [], .1, {'amplitude': 1., 'aspiration': .5, 'irrigation': 0.}, position=pose,
                     key='right', quaternion=q)
            trace.append((pose.tolist(), contacts))
        runs[reference] = (trace, json.dumps(rf.state(engine), sort_keys=True))
        monkeypatch.setattr(reference_paths, 'use_reference', original)
    assert all(run == runs[()] for run in runs.values())
    assert rf.state(engine)['removedSubSamples'] > 0


@pytest.mark.parametrize('tilt, azimuth, offset', [(45., 120., (.13, .07)), (45., 0., (0., 0.)), (60., 120., (.13, .07))])
def test_tube_advances_from_first_contact_without_stalling(tilt, azimuth, offset):
    """Anything the drawn tube touches in its stroke is removable: an oblique plunge from above the pia
    never spends a stride without advancing (these poses stalled for 2-10 strides when only sub-sample
    centres in the stroke were eligible)."""
    from scipy.spatial.transform import Rotation
    engine = engine_v3()
    q = (Rotation.from_euler('z', azimuth, degrees=True) * Rotation.from_euler('y', tilt, degrees=True)
         * Rotation.from_quat([1., 0., 0., 0.])).as_quat().tolist()
    axis = flat.axis_of(q)
    pose = np.array([-8. + offset[0], 60. + offset[1], 84.2]) - .6 * axis
    advance = []
    for _ in range(16):
        previous = pose
        pose, _ = flat.contact_limited_pose(engine, previous, previous + .1 * axis, q)
        advance.append(float((pose - previous) @ axis))
        v4.apply(engine, [], .1, {'amplitude': 1., 'aspiration': .5, 'irrigation': 0.}, position=pose,
                 key='right', quaternion=q)
    # Every stride after an application advances (the first may end at first contact); 1.6 mm requested.
    assert min(advance[1:]) > 1e-3 and sum(advance) > 1.4
    rf.check_conservation(engine)
    boundary.check_front(engine)
    assert rf.state(engine)['removedSubSamples'] > 300


def test_an_identical_capsule_under_the_same_material_returns_the_same_frozen_set():
    engine = engine_v3()
    end = plunge(engine, [-8., 60., 84.8], 6)
    a, b = end - 3. * AXIS, end
    first = boundary.polytopes(engine, a, b, 1.2)
    assert boundary.polytopes(engine, a.copy(), b.copy(), 1.2) is first
    with pytest.raises(ValueError):
        first.owners[0] = 0                                   # held sets are read-only
    inner = boundary.polytopes(engine, a, b, .8)              # inside the held capsule: its filtered subset
    assert set(zip(inner.owners.tolist(), inner.bits.tolist())) <= set(zip(first.owners.tolist(), first.bits.tolist()))
    plunge(engine, end, 1)                                    # a carve ends every held gather
    assert boundary.polytopes(engine, a, b, 1.2) is not first


def vacancy_engine(x, **declared):
    """The coupon with an unlabelled column (source vacancy) at x = -7, y = 60, z 79..84 inside the cortex."""
    import registered_cortex_coupon as coupon
    original = coupon.SurgicalScene

    class Vacancy(original):
        def __init__(self, labels, *args, **kwargs):
            labels = labels.copy()
            origin = np.asarray(args[0][:3, 3], dtype=int)
            for z in range(79, 85):
                labels[tuple(np.array([-7, 60, z]) - origin)] = 0
            super().__init__(labels, *args, **kwargs)
    coupon.SurgicalScene = Vacancy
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


@pytest.mark.parametrize('x', [-7.9, -8.3])
def test_the_tube_cuts_beside_an_unlabelled_cell_without_stalling(x):
    """An unlabelled cell holds no uncut material under v3 (phi_uncut = -127): a taken bit beside it leaves no
    drawn sliver the field cannot remove (with +127 these plunges stalled after 0.03 mm, 23 of 30 strides)."""
    engine = vacancy_engine(x)
    axis = flat.axis_of(Q)
    pose = np.array([x, 60., 84.2]) - .6 * axis
    advance = []
    for _ in range(30):
        previous = pose
        pose, _ = flat.contact_limited_pose(engine, previous, previous + .1 * axis, Q)
        advance.append(float((pose - previous) @ axis))
        v4.apply(engine, [], .1, {'amplitude': 1., 'aspiration': .5, 'irrigation': 0.}, position=pose,
                 key='right', quaternion=Q)
    assert min(advance[1:]) > 1e-3 and sum(advance) > 2.5
    rf.check_conservation(engine)
    boundary.check_front(engine)
    # The drawn zero set (lattice_fields) carries the same rule as the collision polytopes.
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    lo, hi = rf._region(engine, frame, 2)
    uncut, pia, owners = boundary.lattice_fields(engine, np.asarray(lo), np.asarray(hi))
    unlabelled = engine.scene.labels.ravel()[owners] == 0
    tab = boundary._table(engine, frame.n)
    assert unlabelled.any() and np.all(uncut[unlabelled] == -tab.clamp)
    # The native builder carries it too, bit for bit.
    from resectionlab import surgical_material_native as material_native
    if material_native.module() is None:
        return
    end = pose
    for a, b, r in ((end - 3. * axis, end + axis, 2.5), (end - axis, end, 1.1), (end, end, .6)):
        got = material_native.polytopes(engine, a, b, r)
        original = reference_paths.use_reference
        reference_paths.use_reference = lambda name: name == boundary.POLYTOPE_BUILDER or original(name)
        try:
            want = boundary.polytopes(engine, a, b, r)
        finally:
            reference_paths.use_reference = original
        assert len(want)
        for name in ('owners', 'bits', 'codes', 'vertices', 'counts', 'centres', 'radii'):
            x, y = getattr(got, name), getattr(want, name)
            assert x.dtype == y.dtype and x.shape == y.shape and np.array_equal(x, y), name


def test_v2_keeps_positive_uncut_on_unlabelled_cells():
    engine = vacancy_engine(-8.3, cusaTipRevision=2, materialBoundary='pia-clipped-v2')
    assert boundary.unlabelled_uncut(engine) == 127


class _ShearTransport:
    """A smooth owner map (the same displacement field for every owner it holds; one cell per element)."""

    def __init__(self, scene, owners):
        self.owner_ids = np.asarray(sorted(owners), dtype=np.int64)
        self.shape, self.affine = scene.shape, np.asarray(scene.affine, dtype=float)
        self.motion_bound_mm = .3

    @staticmethod
    def displacement(ras):
        return np.column_stack((.1 * np.sin(ras[:, 2]), .05 * ras[:, 0] - .05 * ras[:, 0].round(), .2 * np.cos(ras[:, 1])))

    def points_ras(self, owners, points):
        owners, points = np.asarray(owners, dtype=np.int64), np.asarray(points, dtype=float)
        ras = points @ self.affine[:3, :3].T + self.affine[:3, 3]
        rows = np.searchsorted(self.owner_ids, owners).clip(0, len(self.owner_ids) - 1)
        centre = np.column_stack(np.unravel_index(owners, self.shape))
        supported = (self.owner_ids[rows] == owners) & np.all(np.abs(points - centre) <= .5 + 1e-9, axis=1)
        ras[supported] += self.displacement(ras[supported])
        return ras, supported


def test_points_of_cells_outside_the_patch_follow_their_patch_neighbour_without_a_tear():
    """v3: a lattice point owned by a non-patch cell takes the nearest patch neighbour's map clamped at the shared
    face, so the mapped lattice is continuous across the patch edge (before: such points stayed at rest)."""
    engine = engine_v3()
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    n = frame.n
    origin = np.asarray(engine.scene.affine[:3, 3], dtype=int)
    inside, outside = np.array([-8, 60, 82]) - origin, np.array([-8, 60, 83]) - origin
    transport = _ShearTransport(engine.scene, [int(np.ravel_multi_index(tuple(inside), frame.shape))])
    patch = transport.owner_ids
    # Lattice points along z through the shared face of the patch cell and the cell above it.
    z = np.arange(inside[2] * n, (outside[2] + 1) * n, dtype=float)
    points = np.column_stack((np.full_like(z, inside[0] * n + 1), np.full_like(z, inside[1] * n + 2), z))
    world = boundary._map_lattice_points(engine, frame, points, transport, patch, None)
    rest = ((points + .5) / n - .5) @ frame.affine[:3, :3].T + frame.affine[:3, 3]
    moved = world - rest
    assert np.all(np.linalg.norm(moved, axis=1) > 1e-3)               # the outside cell's points move too
    steps = np.linalg.norm(np.diff(world, axis=0), axis=1)
    spacing = float(frame.spacing[2]) / n
    assert np.all(np.abs(steps - spacing) < .05)                        # no tear at the face (shear is small)
    # The same map in the native builder's mapping (bit for bit).
    from resectionlab import surgical_material_native as material_native
    if material_native.module() is not None:
        mirror_world = boundary._transport_points(engine, frame, np.ravel_multi_index(
            (np.rint(points).astype(np.int64) // n).T, frame.shape), (points + .5) / n - .5, rest.copy(), transport, patch)
        assert np.array_equal(mirror_world, world)


def test_taking_a_subset_slices_centres_and_radii_bit_for_bit():
    """Polytopes.take slices the bounds; they equal the bounds recomputed from the taken rows."""
    rng = np.random.default_rng(4)
    for count in (1, 3, 7, 64, 513):
        vertices = rng.normal(size=(count, 6, 3)) * 30.
        polys = boundary.Polytopes(np.arange(count), np.zeros(count), np.ones(count), vertices, np.full(count, 6))
        for _ in range(4):
            mask = rng.random(count) < .4
            taken = polys.take(mask)
            fresh = boundary.Polytopes(taken.owners, taken.bits, taken.codes, taken.vertices, taken.counts)
            assert np.array_equal(taken.centres, fresh.centres) and np.array_equal(taken.radii, fresh.radii)
            assert np.array_equal(taken.vertices, fresh.vertices) and np.array_equal(taken.counts, fresh.counts)


def test_the_transport_is_interpolated_once_per_distinct_point_with_the_same_bits():
    """_points_ras_once equals CutBoundaryTransport.points_ras bit for bit on repeated, unsupported and unmatched rows."""
    from resectionlab import surgical_tissue_mechanics_v3 as mechanics
    rng = np.random.default_rng(7)
    transport = mechanics.CutBoundaryTransport.__new__(mechanics.CutBoundaryTransport)
    affine = np.eye(4); affine[:3, :3] = rng.normal(size=(3, 3)) * .3 + np.eye(3); affine[:3, 3] = [-30., 12., 70.]
    transport.affine, transport.cells_per_element, transport._split = affine, 2, None
    transport.owner_ids = np.sort(rng.choice(5000, 300, replace=False)).astype(np.int64)
    transport.owner_elements = rng.integers(0, 40, 300).astype(np.int64)
    transport.element_low = rng.integers(0, 20, (40, 3)).astype(float) - .5
    transport.corners = rng.normal(size=(40, 8, 3)) * .2
    for count in (5, 37, 2001):
        rows = rng.integers(0, max(2, count // 3), count)            # repeated rows
        pick = rng.integers(0, 300, count)
        owners = np.where(rng.random(count) < .8, transport.owner_ids[pick], 9999)
        low = transport.element_low[transport.owner_elements[pick]]
        index = low + rng.random((count, 3)) * 2.2 - .1              # mostly inside the owner's element
        index[:2] = [[0., -0., 1.], [-0., 0., 1.]]                    # signed zeros stay distinct rows
        owners, index = owners[rows], index[rows]
        expected = transport.points_ras(owners, index)
        got = boundary._points_ras_once(transport, owners, index)
        assert np.array_equal(expected[1], got[1]) and np.array_equal(expected[0], got[0])
        assert count < 2001 or (expected[1].any() and not expected[1].all())


def _opened(engine):
    import math
    from resectionlab import surgical_operative_exposure as exposure
    bodies = engine.state[exposure.PROPERTY]['bodies']
    bone = engine.scene.properties[exposure.PROPERTY]['bodies']['bone']
    for name in ('scalp', 'dura'):
        bodies[name].update(angleRad=math.pi / 2, status='supported')
    bodies['bone'].update(status='parked', translationMm=np.subtract(bone['parkCenterMm'], bone['restCenterMm']).tolist())
    return engine


def _apply(engine, position, duration=.1):
    return engine.step({'slot': 'right', 'operation': 'apply', 'duration': duration,
                        'parameters': {'amplitude': 1., 'aspiration': .5, 'irrigation': 0.},
                        'pose': {'position': [float(x) for x in position], 'quaternion': Q}})


@pytest.mark.parametrize('law', ['pia-clipped-v3', 'pia-clipped-v1'])
def test_a_sideways_stop_on_the_tube_wall_is_a_side_contact_not_aspiration(law):
    """v3: the tube carves a corridor, then a lateral move at the same depth stops on the corridor wall with
    nothing eligible ahead of the face: TUBE_SIDE_CONTACT with the side and the distance behind the face, again
    on a repeat (no progress); a dwell with removal under way keeps TISSUE_ASPIRATION_IN_PROGRESS. v1 keeps it."""
    engine = _opened(engine_v3(materialBoundary=law))
    for z in np.arange(84.6, 82.9, -.2):
        _apply(engine, [-8., 60., z])
    for _ in range(2):
        result = _apply(engine, [-7.1, 60., 83.])
        side = [e for e in result['events'] if e['kind'] == 'tube_side_contact']
        if law == 'pia-clipped-v1':
            assert not side and result.get('reason') in (None, 'TISSUE_ASPIRATION_IN_PROGRESS')
            continue
        assert result['status'] == 'partial' and result['reason'] == flat.SIDE_CONTACT_REASON
        (event,) = side
        assert event['wall'] == 'outer' and event['behindFaceMm'] > 0. and event['remainingPathMm'] > .5
        assert abs(np.linalg.norm(event['sideRas']) - 1.) < 1e-9 and abs(event['sideRas'][2]) < 1e-9
        assert event['sources'] and not [e for e in result['events'] if e['kind'] == 'cusa_contact_dwell']
    _apply(engine, [-8., 60., 83.])
    plunge_result = _apply(engine, [-8., 60., 81.5], .05)          # a fast plunge: removal under way
    assert plunge_result['status'] == 'partial' and plunge_result['reason'] == 'TISSUE_ASPIRATION_IN_PROGRESS'
