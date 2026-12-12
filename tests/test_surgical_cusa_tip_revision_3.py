"""Open annular CUSA tube (removal field revision 2, ``cusaTipRevision: 3``) on generated coupons.

Synthetic engineering geometry only. The checks are oracles for the declared
research law (metal, open aperture, fragmentation and aspiration regions of one
tube geometry; region reporting; bounded removal; revision 2 isolation), not
tissue or device validation.
"""
import math

import numpy as np
import pytest

from resectionlab import surgical_cusa_flat_tip as flat
from resectionlab import surgical_cusa_v4 as v4
from resectionlab import surgical_removal_field as rf
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene

from test_surgical_removal_field import Q, SETTINGS, block, carved_points, remaining_masks

H = .25
METAL = ('metalRim', 'metalInnerWall', 'metalOuterWall')
# Revision 2 episode (see revision_2_episode) captured at HEAD 1bc76835 before revision 3 existed.
REVISION_2_EPISODE_ID = 'sha256:68014959d6c3f2f9d33eee03559e16e4a08ea684445be0e9c7be1e168b3eab02'


def declaration(tip=3, **values):
    return {**rf.default_declaration(rf.REVISION_2), 'cusaTipRevision': tip, **values}


def at(z, x=12., y=12.):
    return np.array([x, y, z])


def pillar(tip=3, *, kind=('Tumour core', 'tumor')):
    """A floor z >= 16 (cell index) and a one-cell column at (12, 12) rising to the cell z = 10 (box top 9.5)."""
    labels = np.zeros((24, 24, 24), np.uint16)
    labels[:, :, 16:] = 1
    labels[12, 12, 10:16] = 1
    regions = [{'id': 1, 'name': kind[0], 'material': kind[1], 'target': kind[1] == 'tumor'}]
    properties = {v4.PROPERTY: {'schema': v4.SCHEMA}, rf.PROPERTY: declaration(tip)}
    scene = SurgicalScene(labels, np.eye(4), regions, {'kind': 'generated pillar coupon; no acquired anatomy'},
                          properties)
    return SurgicalEngine(scene)


def column_cells(engine):
    return {int(np.ravel_multi_index((12, 12, k), engine.scene.shape)) for k in range(10, 16)}


def test_declaration_admits_revision_3_and_keeps_revision_2_defaults():
    assert rf.default_declaration(rf.REVISION_2)['cusaTipRevision'] == 2
    assert 'suctionAcquisitionMaterial' not in rf.default_declaration(rf.REVISION_2)
    assert rf.validate(declaration())['cusaTipRevision'] == 3
    for bad in ({'cusaTipRevision': 4}, {'cusaTipRevision': 1}, {'materialBoundary': 'pia-clipped-v2'}):
        with pytest.raises(ValueError):
            rf.validate(declaration(**bad))
    engine = block(field=declaration())
    assert flat.open_bore(engine) and flat.tip_revision(engine) == 3
    assert not flat.open_bore(block(field=declaration(2)))


def test_descriptor_states_every_region_of_one_tube():
    engine = block(field=declaration())
    tip = flat.descriptor(engine, SETTINGS)
    ro, ri = tip['outerRadiusMm'], tip['innerRadiusMm']
    assert tip['revision'] == 3 and ro == 1. and ri == pytest.approx(.785)
    assert tip['wallThicknessMm'] == pytest.approx(ro - ri)
    assert tip['metal'] == {'kind': 'annular-tube', 'innerRadiusMm': ri, 'outerRadiusMm': ro,
                            'zFromMm': -tip['exactLengthMm'], 'zToMm': 0.}
    assert tip['shaft']['bLocal'] == [0., 0., -tip['exactLengthMm']] and tip['shaft']['radiusMm'] == ro
    assert tip['bore']['openDepthOnAxisMm'] == pytest.approx(tip['exactLengthMm'] - ro)
    s, d = flat.zone_depth(engine, SETTINGS['amplitude'], SETTINGS['aspiration'])
    assert tip['fragmentation']['rim'] == {'rMinMm': ri, 'rMaxMm': ro, 'zFromMm': 0., 'zToMm': s}
    assert tip['fragmentation']['aperture'] == {'rMaxMm': ri, 'zFromMm': 0., 'zToMm': s + d}
    assert tip['aspiration'] == {'rMaxMm': ri, 'zFromMm': 0., 'zToMm': s + d}
    assert tip['irrigationSleeve'] is None
    assert 'UNKNOWN' in tip['sources']['apertureWithoutAspiration']


def test_aperture_only_approach_is_not_metal_contact_but_the_rim_is():
    # The column (cell boxes 11.5..12.5 in x and y) fits inside the 1.57 mm bore on the axis.
    open_tube, solid = pillar(3), pillar(2)
    column = column_cells(open_tube)
    end = at(12.)  # the face 2.5 mm past the column top: the column is inside the bore
    regions = flat.swept_regions(open_tube, at(5.), Q, end, Q)
    assert not any(regions[name] for name in METAL)
    assert regions['aperture'] and regions['aperture'] <= column
    assert not flat.swept_contacts(open_tube, at(5.), Q, end, Q)
    # The solid revision 2 face meets the same column as hardware.
    assert flat.swept_contacts(solid, at(5.), Q, end, Q) & column
    # Offset so the annular rim lands on the column: metal rim contact, classified as such.
    offset = at(12., x=13.2)
    rim = flat.swept_regions(open_tube, at(5., x=13.2), Q, offset, Q)
    assert rim['metalRim'] & column
    assert flat.swept_contacts(open_tube, at(5., x=13.2), Q, offset, Q) == set().union(*(rim[n] for n in METAL))
    # The open tube descends over the column until its rim meets the floor (box top 15.5).
    pose, touching = flat.contact_limited_pose(open_tube, at(5.), at(20.), Q)
    assert pose[2] == pytest.approx(15.5, abs=1e-6) and touching
    solid_pose, _ = flat.contact_limited_pose(solid, at(5.), at(20.), Q)
    assert solid_pose[2] == pytest.approx(9.5, abs=1e-6)
    # Material inside the bore touches neither the walls nor the face.
    gap, _ = flat.face_gap(open_tube, at(12.), Q)
    assert gap > 0.


def test_aspiration_takes_fluid_only_through_the_aperture_disc():
    shape = (24, 24, 24)
    behind = int(np.ravel_multi_index((12, 12, 7), shape))   # box 6.5..7.5, wholly behind a face at 7.6
    mouth = int(np.ravel_multi_index((12, 12, 8), shape))    # contains the disc 7.6..8.1
    lateral = int(np.ravel_multi_index((14, 12, 8), shape))  # beside the tube
    drained = {}
    for tip in (2, 3):
        engine = block(field=declaration(tip))
        for cell in (behind, mouth, lateral):
            engine.state['fluid'][str(cell)] = 1.
        settings = {**SETTINGS, 'amplitude': 0., 'aspiration': 1., 'irrigation': 0.}
        events = v4.apply(engine, [], .1, settings, position=at(7.6), key='left', quaternion=Q)
        drained[tip] = {int(c) for c in (behind, mouth, lateral) if engine.state['fluid'].get(str(c), 0.) < 1.}
        if tip == 3:
            report = events[0]['cusaTip']['regions']
            assert set(report['aspiration']) == drained[3]
            assert not report['fragmentation']
    assert behind in drained[2] and drained[3] == {mouth}
    # Every revision 3 drained cell contains a point of the disc r <= Ri, 0 <= z <= depth, none behind the face.
    engine = block(field=declaration())
    cells = flat.mouth_cells(engine, at(7.6), Q, .5)
    points = flat.disc_points(at(7.6), np.array([0., 0., 1.]), flat.inner_radius(engine), .5)
    assert points[:, 2].min() >= 7.6 and np.hypot(points[:, 0] - 12., points[:, 1] - 12.).max() <= .785 + 1e-12
    planes = {int(np.unravel_index(c, shape)[2]) for c in cells}
    assert planes == {8} and mouth in cells and behind not in cells and lateral not in cells


def removed_distance_outside_region(points, pose, axis, ri, ro, s, depth):
    """Distance of each removed centre to the declared fragmentation region (rim stroke and aperture draw)."""
    d = points - pose
    z = d @ axis
    r = np.linalg.norm(d - z[:, None] * axis, axis=1)

    def cylinder(rmax, top):
        dz = np.maximum(z - top, 0.) + np.maximum(-z, 0.)
        dr = np.maximum(r - rmax, 0.)
        return np.hypot(dr, dz)
    return np.minimum(cylinder(ro, s), cylinder(ri, depth))


@pytest.mark.parametrize('tilt', [0., 25.])
def test_no_sub_sample_is_removed_outside_the_posed_fragmentation_region(tilt):
    from scipy.spatial.transform import Rotation
    quaternion = Rotation.from_euler('x', tilt, degrees=True).as_quat().tolist()
    axis = flat.axis_of(quaternion)
    engine = block(field=declaration())
    slot = engine.state['slots']['left']
    slot['position'] = (at(12.) - 6. * axis).tolist()
    worst, removed = 0., 0
    for index in range(16):
        settings = {**SETTINGS, 'aspiration': (index % 4) / 3., 'amplitude': .4 + .04 * index}
        previous = np.asarray(slot['position'])
        pose, _ = flat.contact_limited_pose(engine, previous, previous + 3. * axis, quaternion)
        v4.apply(engine, [], .1, settings, position=pose, key='left', quaternion=quaternion)
        last = engine.__dict__.get('_removal_field_last')
        points = np.empty((0, 3)) if last is None else last['frame'].to_ras(last['points'])
        if len(points):
            s, d = flat.zone_depth(engine, settings['amplitude'], settings['aspiration'])
            distance = removed_distance_outside_region(points, pose, axis, flat.inner_radius(engine), 1., s, s + d)
            worst = max(worst, float(distance.max()))
            removed += len(points)
        slot['position'] = pose.tolist()
        # The metal never penetrates retained material.
        assert flat.face_gap(engine, pose, quaternion)[0] >= -1e-6
    assert removed > 0
    # A sub-sample goes only when its material ball (radius <= h/2) meets the region.
    assert worst <= H / 2 + 1e-9
    rf.check_conservation(engine)


def test_swept_annulus_contact_matches_dense_sampling(monkeypatch):
    from resectionlab import reference_paths

    rng = np.random.default_rng(7)
    inner, outer, length = .785, 1., 12.

    def gap(points, face):
        return flat.annulus_gap(points, face, np.array([0., 0., 1.]), inner, outer, length)
    for _ in range(40):
        start = rng.uniform(-1., 1., 3)
        end = start + rng.uniform(-1.5, 1.5, 3)
        points = rng.uniform(-2.5, 2.5, (300, 3)) + start
        limit = np.full(len(points), .1)
        axis = np.array([0., 0., 1.])
        with monkeypatch.context() as mode:
            mode.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
            touch, when = flat.swept_annulus_touch(points, limit, start, end, axis, inner, outer, length)
            mode.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'cusa-sweep-endpoint-arrays'}))
            prior_touch, prior_when = flat.swept_annulus_touch(points, limit, start, end, axis, inner, outer, length)
        assert touch.tobytes() == prior_touch.tobytes() and when.tobytes() == prior_when.tobytes()
        ts = np.linspace(0., 1., 4001)
        dense = np.min([gap(points, start + t * (end - start)) for t in ts], axis=0)
        # Dense sampling can only over-estimate the minimum (by at most half its step).
        step = np.linalg.norm(end - start) / 4000
        assert np.all(touch[dense <= .1])
        assert np.all(dense[touch] <= .1 + step / 2 + 1e-6)
        found = gap(points[touch] - when[touch][:, None] * (end - start), start)
        assert np.all(found <= .1 + 2e-7)
    # Motion along the axis beside the wall (a flat gap just above the limit) is decided without subdivision blow-up.
    beside = np.array([[outer + .1 + 1e-5, 0., -3.], [inner - .1 - 1e-5, 0., -5.], [0., 0., 2.]])
    touch, _ = flat.swept_annulus_touch(beside, np.full(3, .1), np.zeros(3), np.array([0., 0., 8.]),
                                        np.array([0., 0., 1.]), inner, outer, length)
    assert not touch.any()
    assert flat.sweep_counters['capDecisions'] == 0


def test_events_report_the_region_of_every_outcome():
    engine = pillar(3)
    column = column_cells(engine)
    # Inactive approach over the column: aperture contact only, no hardware contact.
    pose, _ = flat.contact_limited_pose(engine, at(5.), at(11.), Q)
    regions = flat.swept_regions(engine, at(5.), Q, pose, Q, aspiration=1.)
    assert regions['aperture'] and not any(regions[n] for n in METAL)
    assert regions['apertureAcquisition'] >= regions['aperture']
    # Powered with vibration: fragmentation of the column ahead of the face is reported as such.
    engine.state['slots']['left']['position'] = at(9.3).tolist()
    events = v4.apply(engine, [], .1, SETTINGS, position=at(9.3), key='left', quaternion=Q)
    report = events[0]['cusaTip']['regions']
    assert set(report) == set(flat.REGIONS)
    assert report['fragmentation'] and set(report['fragmentation']) <= column
    assert not any(report[n] for n in METAL)
    assert events[0]['cusaTip']['revision'] == 3


def revision_2_episode():
    engine = block(field=rf.default_declaration(rf.REVISION_2))
    slot = engine.state['slots']['left']
    slot['position'] = [12., 12., 5.]
    engine.state['fluid'][str(int(np.ravel_multi_index((12, 12, 10), engine.scene.shape)))] = 3.
    engine.state['fluid'][str(int(np.ravel_multi_index((12, 12, 11), engine.scene.shape)))] = 2.
    contacts = []
    for index in range(12):
        previous = np.asarray(slot['position'])
        settings = {**SETTINGS, 'aspiration': .5 + .04 * index, 'amplitude': 1. - .03 * index}
        pose, _ = flat.contact_limited_pose(engine, previous, np.array([12., 12., 20.]), Q)
        contacts.append(sorted(flat.swept_contacts(engine, previous, Q, pose, Q)))
        v4.apply(engine, [], .1, settings, position=pose, key='left', quaternion=Q)
        slot['position'] = pose.tolist()
    return engine.state_id, contacts


def test_revision_2_episode_reproduces_its_head_state_id():
    state_id, contacts = revision_2_episode()
    assert state_id == REVISION_2_EPISODE_ID and sum(map(len, contacts)) == 100


def test_operative_engine_runs_revision_3_through_its_flat_tip_hooks():
    from registered_cortex_coupon import registered_cortex
    scene, label = registered_cortex(84.2)
    engine = SurgicalEngine(scene)
    down = [1., 0., 0., 0.]

    def op(name, z=None, **extra):
        action = {'slot': 'right', 'operation': name, 'duration': .22, **extra}
        if z is not None:
            action['pose'] = {'position': [-8., 60., z], 'quaternion': down}
        return action
    declared = declaration(materialBoundary='pia-clipped-v1')
    configured = engine.step(op('configure', removalField=declared))
    assert configured['status'] == 'accepted', configured
    for action in (op('exchange', instrument='cusa'), op('place', 86.4)):
        assert engine.step(action)['status'] == 'accepted'
    tip = engine.view()['slots']['right']['cusaTip']
    assert tip['revision'] == 3 and tip['metal']['kind'] == 'annular-tube'
    # Inactive: 0.05 mm above the pia is clear; 0.05 mm into it the rim is a hardware contact.
    assert not engine.step(op('move', 84.25)).get('passiveContact')
    assert 'tip' in engine.step(op('move', 84.15))['passiveContact']['parts']
    engine.step(op('move', 86.4))
    assert engine.step(op('activate'))['status'] == 'accepted'
    result = engine.step({**op('apply', 82.), 'duration': .1, 'parameters': {'amplitude': 1., 'aspiration': .5}})
    face = engine.state['slots']['right']['position'][2]
    assert 84.2 - 1e-6 <= face <= 84.2 + .05, result  # the rim stopped on the pia, not on the 84.5 box
    assert rf.state(engine)['removedSubSamples'] > 0
    assert set(rf.check_conservation(engine)['byLabel']) == {str(label)}


def basin_engine():
    """Fluid law revision 4 on a generated room (supine: up = +j): a basin i 4..7 (floor 3.5) beside a
    dry shelf i 8..11 (top 5.5), k 6..8, with tip revision 3 declared; no acquired anatomy."""
    from resectionlab import surgical_fluid_hydrostatic as hydrostatic
    from resectionlab.surgical_physics_v2 import default_profile
    labels = np.ones((16, 16, 16), np.uint16)
    labels[4:8, 4:12, 6:9] = 0
    labels[8:12, 6:12, 6:9] = 0
    properties = {'tissuePhysicsV2': default_profile(), v4.PROPERTY: {'schema': v4.SCHEMA},
                  rf.PROPERTY: declaration(3)}
    scene = SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'generated tissue', 'material': 'tumor',
                                               'target': True}], {'kind': 'generated basin; no acquired anatomy'},
                          properties)
    engine = SurgicalEngine(scene)
    for action in ({'operation': 'configure', 'clockRevision': 1},
                   {'operation': 'position', 'position': {'preset': 'supine'}},
                   {'operation': 'configure', 'steppingRevision': 2, 'worldClockHz': 20}):
        assert engine.step({'slot': 'left', 'duration': .1, **action})['status'] == 'accepted'
    declared = engine.step({'slot': 'left', 'operation': 'configure', 'fluidLawRevision': 4, 'duration': .1})
    if declared['status'] != 'accepted':
        hydrostatic.configure(engine, 4)
    for i in range(4, 8):
        for k in range(6, 9):
            c = int(np.ravel_multi_index((i, 4, k), labels.shape))
            engine.state['fluid'][str(c)] = engine.state['fluid'].get(str(c), 0.) + 1.5   # 18 mm^3: level 5.0
            hydrostatic.note_inflow(engine.state, c, 1.5, 'irrigant')
    for _ in range(80):
        hydrostatic.tick(engine, .05)
    return engine, hydrostatic


def test_fluid_law_4_cusa_aspiration_takes_pool_liquid_only_inside_the_aperture_disc():
    from scipy.spatial.transform import Rotation
    engine, hydrostatic = basin_engine()
    assert hydrostatic.container_law(engine.state)
    body, = engine.state[hydrostatic.FIELD]['bodies']
    assert body['levelMm'] == pytest.approx(5.0, abs=1e-9)
    down = Rotation.from_euler('x', 90, degrees=True).as_quat().tolist()      # tip axis toward -j (the floor)
    settings = {**SETTINGS, 'amplitude': 0., 'aspiration': 1., 'irrigation': 0.}

    def aspirate(position):
        held = math.fsum(engine.state['fluid'].values())
        events = v4.apply(engine, [], .1, settings, position=np.asarray(position, float), key='left',
                          quaternion=down)
        hydrostatic.tick(engine, .05)
        return held, events
    # Disc (r <= Ri, 0.5 mm draw) 0.1 mm above the surface: the raster cell j = 5 under it holds liquid
    # (the cell-loop law would drain it), but no point of the disc is in the liquid, so nothing is taken.
    held, events = aspirate([6., 5.6, 7.])
    assert math.fsum(engine.state['fluid'].values()) == pytest.approx(held, abs=1e-12)
    assert not events or events[0].get('fluidAspiratedMm3', 0.) == 0.
    # Over the dry shelf beside the pool (disc x 7.7..9.3, pool x <= 7.5): nothing.
    held, events = aspirate([8.5, 5.7, 7.])
    assert math.fsum(engine.state['fluid'].values()) == pytest.approx(held, abs=1e-12)
    # Disc reaching 0.4 mm into the pool: liquid is taken, the free surface falls level.
    held, events = aspirate([6., 5.1, 7.])
    taken = events[0]['fluidAspiratedMm3']
    assert taken > 0. and math.fsum(engine.state['fluid'].values()) == pytest.approx(held - taken, abs=1e-6)
    counter = engine.state['cusaV4']['fluidAspiratedMm3']
    ledger = hydrostatic.ledger_v4(engine)
    assert counter == pytest.approx(taken, abs=1e-12)
    assert ledger['outMm3']['cusaAspirationQ'] == pytest.approx(counter, abs=hydrostatic.SCALE ** -1)
    assert ledger['outMm3']['suctionQ'] == 0. and ledger['outMm3']['unattributedQ'] == 0.
    assert ledger['conservation']['violations'] == 0 and ledger['diagnosticCount'] == 0, ledger['diagnostics']
    assert events[0]['cusaTip']['regions']['aspiration']


def carve_groove(engine, axis_xy, inner, outer, bottom):
    """Take every retained sub-sample whose centre lies in the ring inner <= r <= outer about the vertical
    line ``axis_xy``, above ``bottom`` (RAS mm), with the field's own packing and label ledger."""
    from resectionlab import surgical_material_boundary as boundary
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    labels = engine.scene.labels.ravel()
    removed = set(engine.state['removed'])
    cells = np.asarray([c for c in np.flatnonzero(labels).tolist() if c not in removed])
    ras = frame.to_ras(frame.samples(cells))
    r = np.hypot(ras[..., 0] - axis_xy[0], ras[..., 1] - axis_xy[1])
    for c, take in zip(cells.tolist(), (r >= inner) & (r <= outer) & (ras[..., 2] >= bottom)):
        name = str(c)
        mask = (rf._unpack(field['cells'][name], frame.count) if name in field['cells']
                else boundary.initial_masks(engine, [c])[0].copy())
        take &= mask
        if not take.any():
            continue
        mask &= ~take
        key = str(int(labels[c]))
        field['removedSubSamples'] += int(take.sum())
        field['removedByLabel'][key] = field['removedByLabel'].get(key, 0) + int(take.sum())
        if mask.any():
            field['cells'][name] = rf._pack(mask, frame.words)
        else:
            field['cells'].pop(name, None)
            field['emptied'] = sorted(set(field['emptied']) | {c})
            removed.add(c)
    engine.state['removed'] = sorted(removed)
    rf.check_conservation(engine)


def test_stationary_open_tube_reports_no_phantom_contact_from_its_bore():
    """A resting revision 3 tube around a carved column: the column stands in the open bore and touches no
    metal, so the clock books no contact for that hand; the profile's sphere (which fills the bore) would."""
    from registered_cortex_coupon import registered_cortex
    from resectionlab import surgical_clock
    from resectionlab.surgical_motion import envelopes
    exposure = {}
    for tip in (2, 3):
        scene, label = registered_cortex(84.2)
        engine = SurgicalEngine(scene)

        def op(name, z=None, **extra):
            action = {'slot': 'right', 'operation': name, 'duration': .22, **extra}
            if z is not None:
                action['pose'] = {'position': [-8., 60., z], 'quaternion': [1., 0., 0., 0.]}
            return action
        declared = declaration(tip, materialBoundary='pia-clipped-v1')
        assert engine.step(op('configure', removalField=declared))['status'] == 'accepted'
        for action in (op('exchange', instrument='cusa'), op('place', 86.4)):
            assert engine.step(action)['status'] == 'accepted'
        # A column r < 0.55 mm (sub-sample balls reach 0.675 < Ri) inside a groove out to 1.6 mm (> Ro).
        carve_groove(engine, (-8., 60.), .55, 1.6, 82.)
        moved = engine.step(op('move', 83.4))                       # the face 0.8 mm below the pia
        assert moved['status'] == 'accepted'
        slot = engine.state['slots']['right']
        assert slot['position'][2] == 83.4
        params = engine.parameters(slot)
        sphere = set()
        for a, b, radius, part in envelopes(engine.tools['cusa'], params, slot['position'], slot['quaternion']):
            if part != 'shaft':
                sphere |= set(engine.touched(a, b, radius))
        assert sphere                                                # the profile sphere meets the column
        left = engine.state['slots']['left']

        def clock_exposure():
            before = dict(engine.state['materialExposure'])
            surgical_clock.advance_instruments(engine, 'left', 'inspect', np.asarray(left['position'], float),
                                               np.asarray(left['quaternion'], float), False, .1, set(), [])
            return {k: v - before.get(k, 0.) for k, v in engine.state['materialExposure'].items() if v != before.get(k)}
        exposure[tip] = clock_exposure()
        if tip == 3:
            assert not moved.get('passiveContact')
            assert not flat.pose_contacts(engine, slot['position'], slot['quaternion'])
            # The same hand through the profile sphere (what the clock did before) books a phantom contact.
            original = surgical_clock._open_flat_tube
            surgical_clock._open_flat_tube = lambda *_: None
            try:
                assert clock_exposure()
            finally:
                surgical_clock._open_flat_tube = original
    assert exposure[2] and exposure[3] == {}       # revision 2 keeps its closed-cylinder sphere unchanged


def test_sweep_decisions_counted_during_an_episode_leave_the_implementation_fingerprint_unchanged():
    """Run-time counters are lower-case module state: the verified-cache fingerprint hashes upper-case globals."""
    from resectionlab import surgical_verified_cache as cache
    before = cache._fingerprint()
    assert before is not None
    counted = dict(flat.sweep_counters)
    engine = pillar()
    pose, _ = flat.contact_limited_pose(engine, at(5., x=13.2), at(20., x=13.2), Q)
    for _ in range(3):
        v4.apply(engine, [], .1, SETTINGS, position=pose, key='left', quaternion=Q)
        pose, _ = flat.contact_limited_pose(engine, pose, pose + np.array([0., 0., .2]), Q)
    assert rf.state(engine)['removedSubSamples'] > 0
    # A point passing the outer wall 1e-9 mm beyond the contact limit is decided by the tolerance.
    inner, outer, length = flat.inner_radius(engine), flat.outer_radius(engine), flat.exact_length(engine)
    grazing = np.array([[1., outer + .1 + 1e-9, -3.]])
    touch, _ = flat.swept_annulus_touch(grazing, np.full(1, .1), np.zeros(3), np.array([2., 0., 0.]),
                                        np.array([0., 0., 1.]), inner, outer, length)
    assert touch.all() and flat.sweep_counters['toleranceDecisions'] > counted['toleranceDecisions']
    assert cache._fingerprint() == before


@pytest.mark.parametrize('active,aspiration,called', [(True, 1., True), (True, 0., False), (False, 1., False)])
def test_the_aperture_aspirates_free_fragments_after_removal(monkeypatch, active, aspiration, called):
    """Revision 3 with fracture revision 2: after the removal, an active tube with aspiration above zero hands its
    aperture (face centre, bore radius) to hex4.aspirate_fragments and books the fragment volumes as aspirated
    debris. Without fracture revision 2 nothing is called (every existing revision-3 id is unchanged)."""
    from resectionlab import surgical_tissue_mechanics_v4 as hex4
    calls = []

    def fake(engine, hand, point, reach):
        calls.append((hand, np.asarray(point, float).tolist(), reach, sorted(engine.state['removed'])))
        return [{'kind': 'fragment_aspirated', 'slot': hand, 'fragmentId': 'frag-0:1', 'fragmentKind': 'free-body',
                 'volumeMm3': 2.5}]

    def run(enabled):
        engine = pillar(3)
        monkeypatch.setattr(hex4, 'fragments_enabled', lambda e: enabled)
        monkeypatch.setattr(hex4, 'aspirate_fragments', fake)
        engine.state['slots']['left']['position'] = at(9.3).tolist()
        events = v4.apply(engine, [], .1, {**SETTINGS, 'aspiration': aspiration}, position=at(9.3), key='left',
                          quaternion=Q, active=active)
        return engine, events

    plain, plain_events = run(False)
    assert not calls
    engine, events = run(True)
    assert bool(calls) is called
    if not called:
        assert engine.state[v4.PROPERTY] == plain.state[v4.PROPERTY] and events == plain_events
        return
    (hand, point, reach, removed), = calls
    assert hand == 'left' and point == at(9.3).tolist() and reach == flat.inner_radius(engine)
    assert removed == sorted(engine.state['removed'])                         # after the removal of this interval
    assert engine.state[v4.PROPERTY]['debrisAspiratedMm3'] == plain.state[v4.PROPERTY]['debrisAspiratedMm3'] + 2.5
    contact = events[0]
    assert contact['fragmentsAspiratedMm3'] == 2.5
    assert contact['debrisAspiratedMm3'] == plain_events[0]['debrisAspiratedMm3'] + 2.5
    assert [e['kind'] for e in events].count('fragment_aspirated') == 1
