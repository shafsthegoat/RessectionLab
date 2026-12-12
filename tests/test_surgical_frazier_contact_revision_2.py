"""Frazier contact revision 2: the exact open tube, stopped by tissue, capturing on its contact state.

Generated engineering geometry only: the registered cortical coupon of registered_cortex_coupon (1 mm cells
LO..HI, pial top at ``TOP``), optionally tilted (slope 0.3) or with a channel taken out of its top three layers
(2 mm for deforming lips, one wider channel under the rim, and 4 mm for seating on the floor). The
declarations are those of the one integrated configuration (desktop/src/integrated-configuration.json) with
``tubeContactRevision: 1`` and ``frazierContactRevision: 2``, on stepping revision 3.

The law under test (``frazierContactRevision: 2``, an opt-in value of the tissueMechanics declaration):
the Frazier tip is its exact open tube (mouth plane at the tool's ``frazier_suction_mouth().end``, outer radius
1.41 mm, bore 0.9588 mm) everywhere it is tested; active or not, it is stopped by retained material through the
tube law (``surgical_passive_contact``: Hertz near field in series with the patch, indentation limit = contacting
radius less one sub-sample); suction captures on the contact state of the aperture (rim seated within the
0.25 mm reach with positive area, bore facing eligible material, proximal bore open, no ineligible material in
the bore); every active aspiration step that grips nothing emits ``suction_no_purchase`` with a ``reasonClass``.
Hold force, aperture support and release are the existing traction law's. These tests are oracles for that
declared research law, not tissue validation. Revision 1 and recordings without revision 2 are unchanged.
"""
import json
from pathlib import Path

import numpy as np
import pytest

from registered_cortex_coupon import HI, LO, registered_cortex
from resectionlab import surgical_passive_contact as passive
from resectionlab import surgical_removal_field as rf
from resectionlab import surgical_suction_traction as st
from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene
from resectionlab.surgical_tool_profiles import frazier_suction_mouth

TOP = 84.2
DOWN = [1., 0., 0., 0.]            # tool +Z (the mouth's forward axis) points down, -z RAS
XY = (-8., 60.)
REACH = .25                        # surgical_frazier_contact.REACH_MM
MOUTH = frazier_suction_mouth()    # inner 0.9588 mm, outer 1.41 mm, start (0,0,-4), end (0,0,0)
CONFIG = json.loads((Path(__file__).resolve().parents[1] / 'desktop/src/integrated-configuration.json').read_text())
NARROW = [(x, y, z) for x in (-9, -8) for y in range(LO[1], HI[1] + 1) for z in (82, 83, 84)]          # x -9.5..-7.5
WIDE = [(x, y, z) for x in (-10, -9, -8, -7) for y in range(LO[1], HI[1] + 1) for z in (82, 83, 84)]   # x -10.5..-6.5


def channel_seam(monkeypatch, cells, *, half_width=None):
    """Take the retained material of ``cells`` on the first Hex8 tick (a stand-in for the CUSA, as in
    test_surgical_tube_contact), so the patch and the cut transport see the channel from the start."""
    from resectionlab import surgical_material_boundary as boundary
    tick = hex4.tick

    def seamed(engine, dt, *, active_hand=None):
        field = rf.state(engine)
        if field['removedSubSamples'] == 0:
            origin = np.asarray(engine.scene.affine[:3, 3], int)
            ids = [int(np.ravel_multi_index(np.subtract(c, origin), engine.scene.shape)) for c in cells]
            masks = {c: m for c, m in zip(ids, boundary.initial_masks(engine, ids), strict=True) if m.any()}
            if half_width is not None:
                frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
                for cell, xyz in zip(ids, cells, strict=True):
                    if cell in masks:
                        masks[cell] &= np.abs(xyz[0] + frame.offsets[:, 0] + 8.5) < half_width
            emptied, _ = rf.remove_sub_samples(engine, masks)
            engine.state['removed'] = sorted(set(engine.state['removed']) | set(emptied))
        return tick(engine, dt, active_hand=active_hand)
    monkeypatch.setattr(hex4, 'tick', seamed)


def build(*, slope=0., revision=2, tube=True, stepping=3, aspiration=None, removal=None, persistence=False):
    scene, _ = registered_cortex(TOP, slope=slope)
    properties = {**scene.properties, st.PROPERTY: {'schema': st.SCHEMA, 'acquisitionRevision': 1}}
    engine = SurgicalEngine(SurgicalScene(scene.labels, scene.affine, scene.regions, scene.source, properties))
    flags = {key: CONFIG['tissueMechanics'][key] for key in ('cutBoundaryRevision', 'passiveContactRevision')}
    flags['frazierContactRevision'] = revision
    if tube:
        flags['tubeContactRevision'] = 1
    if persistence:
        flags['persistenceRevision'] = 1
    actions = [{'slot': 'right', 'operation': 'configure', 'removalField': removal or CONFIG['removalField']},
               {'slot': 'right', 'operation': 'position',
                'position': {'preset': 'supine', 'headRotationRasDeg': [-90., 0., 0.]}},
               {'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': stepping,
                'worldClockHz': 40,
                'tissueMechanics': hex4.default_declaration((-8., 60., 82.), half_width_mm=3., cells_per_element=2,
                                                            **flags)},
               {'slot': 'right', 'operation': 'exchange', 'instrument': 'frazier_suction'},
               {'slot': 'right', 'operation': 'place', 'pose': pose(TOP + 3.)}]
    for action in actions:
        result = engine.step({'duration': .1, **action})
        assert result['status'] == 'accepted', (action['operation'], result.get('reason'))
    return engine


def pose(z, x=XY[0], y=XY[1]):
    """Slot pose whose aperture (mouth) plane lies at RAS height ``z``."""
    return {'position': [float(x), float(y), float(z) + MOUTH.end[2]], 'quaternion': DOWN}


def mouth_z(engine, hand='right'):
    return float(engine.state['slots'][hand]['position'][2]) - MOUTH.end[2]


def move(z, x=XY[0], y=XY[1], duration=.1):
    return {'slot': 'right', 'operation': 'move', 'duration': duration, 'pose': pose(z, x, y)}


def no_purchase(result):
    return [e for e in result.get('events', []) if e['kind'] == 'suction_no_purchase']


def limit_mm(engine):
    """The tube law's indentation limit at the rim: contacting radius less one sub-sample."""
    n = rf.state(engine)['declaration']['subSamplesPerAxis']
    return MOUTH.outer_radius_mm - float(np.min(engine.scene.spacing)) / n


def descend(engine, start, stop, step=.1, active=True, bounded=True):
    """Move the mouth down in ``step`` mm moves until a hold forms or a move is stopped; returns the results.
    ``bounded``: no accepted pose has the mouth deeper than the tube law's limit below the pia (revision 2)."""
    results = []
    if active:
        results.append(engine.step({'slot': 'right', 'operation': 'activate', 'duration': .1}))
    for z in np.arange(start, stop - 1e-9, -step):
        result = engine.step(move(z))
        results.append(result)
        assert result['status'] in ('accepted', 'partial'), result.get('reason')
        if bounded:
            assert mouth_z(engine) >= TOP - limit_mm(engine) - 1e-6 or 'right' in engine.state['holds']
        if 'right' in engine.state['holds'] or result['status'] == 'partial':
            break
    return results


def cell_z(engine, cells):
    origin = np.asarray(engine.scene.affine[:3, 3], int)
    return {int(np.unravel_index(int(c), engine.scene.shape)[2] + origin[2]) for c in cells}


def assert_rim_stop(engine, result):
    assert result['status'] == 'partial' and result['reason'] == 'TUBE_CONTACT_LIMIT'
    slot = engine.state['slots']['right']
    assert result['contactPosition'] == slot['position']
    stop, = [event for event in result['events'] if event['kind'] == 'tube_contact_limit']
    assert stop['depthMm'] <= stop['limitMm'] + 1e-6
    assert stop['limitMm'] == pytest.approx(limit_mm(engine))
    model, data = hex4.build(engine)
    state = engine.state[hex4.FIELD]
    transport = passive._tube_transport(engine, model, data, passive._patch_offsets(state, model, data))
    witness, _ = passive.tube_witnesses(engine, slot, model, data, transport)
    moving, _ = passive.tube_witnesses(engine, slot, model, data, transport,
                                      origin=slot['frazierTubeMotionV1']['from'])
    assert witness['deepestMm'] == moving['deepestMm']
    np.testing.assert_array_equal(witness['normals'], moving['normals'])
    tolerance = passive._TUBE_RESTING_TOLERANCE * witness['subSampleMm']
    assert witness['deepestMm'] <= witness['limitMm'] + tolerance + 1e-6

    parts, cylinder = passive._tube_geometry(engine, slot, slot['position'], slot['quaternion'])
    cells = passive._tube_cells(engine, data, parts, transport.motion_bound_mm, cylinder)
    owners, index, h = passive._retained_points(engine, cells)
    selected, world, _, _ = passive._transport_points(transport, owners, index)
    rest = index[selected, 2] + engine.scene.affine[2, 3]
    _, _, r, _ = passive._bore(world, cylinder)
    top_rim = (rest >= TOP - h) & (r >= MOUTH.inner_radius_mm) & (r < MOUTH.outer_radius_mm)
    assert top_rim.any()
    surface = world[top_rim, 2].max()  # Highest transported retained sub-sample under the rim.
    # The previous bound was mouth_z >= TOP - limit_mm. Patch deflection is in series with near-field depth.
    assert surface - mouth_z(engine) <= limit_mm(engine) + tolerance + 1e-6
    deflection = (rest[top_rim] - world[top_rim, 2]).max()
    assert 0. <= deflection < 2. * limit_mm(engine)
    pia_to_witness = TOP - surface
    assert 0. <= pia_to_witness < 2. * limit_mm(engine)
    print(f'rim stop z={mouth_z(engine):.5f} surface={surface:.5f} patch={deflection:.5f} mm '
          f'rest_pia_to_witness={pia_to_witness:.5f} mm '
          f'admission={stop["depthMm"]:.5f} resting={witness["deepestMm"]:.5f} mm '
          f'force={stop["nearFieldForceN"]:.6f} N')
    return witness


def assert_admitted_rim_depth(engine):
    report = (engine.state[hex4.FIELD]['lastTick'] or {}).get('passiveContact', {}).get('right', {})
    if 'limitMm' in report:
        assert not report['beyondRestingTolerance']


# --------------------------------------------------------------------------- declaration


def test_revision_2_is_opt_in_and_requires_the_tube_law():
    with pytest.raises(AssertionError, match='FRAZIER_CONTACT'):
        build(tube=False)
    with pytest.raises(AssertionError, match='FRAZIER_CONTACT'):
        build(revision=3)
    engine = build()
    assert engine.state[hex4.FIELD]['declaration']['frazierContactRevision'] == 2


def test_blocker_inside_the_slab_is_detected_even_when_it_misses_the_reach_plane():
    from resectionlab.surgical_suction_acquisition import classify

    result = classify(MOUTH, [0., 0., 0.], [0., 0., 0., 1.], np.eye(3) * (REACH / 4.),
                      [(7, [0., 0., REACH / 2.], False)], capture_mm=REACH, diagnose=True)
    assert result.contact and result.blocked_bore and not result.held


def test_object_refusal_precedes_regrip_and_neither_gathers_material(monkeypatch):
    from resectionlab import surgical_suction_acquisition as acquisition

    engine = build()
    current = pose(TOP + 2.)

    def unexpected_gather(*args, **kwargs):
        pytest.fail('refusal should occur before the material query')

    monkeypatch.setattr(rf, '_cut_transport', unexpected_gather)
    monkeypatch.setattr(acquisition, '_covered_by_objects', lambda *args: True)
    assert acquisition.purchase_with_reason(engine, current['position'], current['quaternion'],
                                            regrip_blocked=True)[2] == 'covered-by-object'
    monkeypatch.setattr(acquisition, '_covered_by_objects', lambda *args: False)
    assert acquisition.purchase_with_reason(engine, current['position'], current['quaternion'],
                                            regrip_blocked=True)[2] == 'regrip-blocked'


def test_revision_1_never_grips_intact_cortex_and_lets_the_tip_into_it():
    """The defect, kept as the unchanged behaviour of revision 1: the domed working capsule reports contact
    1.2 mm above the pia, intact cells are never eligible, and the suction tip is exempt from collision."""
    engine = build(revision=1, tube=False)
    results = descend(engine, TOP + 1.2, TOP - 1., bounded=False)
    assert 'right' not in engine.state['holds']
    assert all(r['status'] == 'accepted' for r in results)
    assert mouth_z(engine) < TOP - .9


# --------------------------------------------------------------------------- flat, sloped, channel


def test_on_flat_cortex_the_frazier_stops_at_contact_and_grips_the_top_layer():
    engine = build()
    level = st.aspiration(engine, engine.parameters(engine.state['slots']['right']))
    results = descend(engine, TOP + 1.2, TOP - 1.5)
    assert 'right' in engine.state['holds'], [no_purchase(r) for r in results[-3:]]
    # Before contact every aspiration step that grips nothing says why: the aperture touches nothing.
    early = [e for r in results[1:-1] for e in no_purchase(r)]
    assert early and {e['reasonClass'] for e in early} <= {'no-contact'}
    # The hold formed at contact: the mouth is within the reach of the pia, not inside the tissue.
    assert TOP - limit_mm(engine) - 1e-6 <= mouth_z(engine) <= TOP + REACH + 1e-6
    hold = engine.state['holds']['right']
    assert cell_z(engine, hold['cells']) == {int(HI[2])}
    row = engine.state[st.PROPERTY]['holds']['right']
    assert row['holdForceN'] == pytest.approx(st.hold_force_n(engine, level))
    assert row['apertureSupportV1']['bore'] and row['apertureSupportV1']['rim']
    assert any(e['kind'] == 'suction_hold_created' for e in results[-1]['events'])


def test_an_inactive_frazier_is_stopped_by_tissue_at_the_tube_limit():
    engine = build()
    result = engine.step(move(TOP - 2., duration=.5))
    assert_rim_stop(engine, result)
    assert 'right' not in engine.state['holds']


@pytest.mark.parametrize('stepping', [2, 3])
def test_apply_with_a_pose_reaches_tube_admission(stepping):
    engine = build(stepping=stepping)
    result = engine.step({**move(TOP - 2., duration=.5), 'operation': 'apply', 'parameters': {'aspiration': 0.}})
    assert_rim_stop(engine, result)
    assert 'right' not in engine.state['holds']


def test_rim_entry_is_axial_and_side_entry_is_radial():
    from resectionlab.surgical_frazier_contact import open_tube

    cylinder = open_tube([0., 0., 0.], [0., 0., 0., 1.])
    face, axis, outer, length, bore, depth = cylinder
    axial = face - axis, axis, outer, length, bore, depth
    lateral = face - [outer, 0., 0.], axis, outer, length, bore, depth
    point = np.array([[(bore + outer) / 2., 0., -.75]])
    axial_depth, axial_normal = passive._frazier_cylinder_depth(point, cylinder, axial)
    side_depth, side_normal = passive._frazier_cylinder_depth(point, cylinder, lateral)
    assert axial_depth == pytest.approx([.75])
    assert axial_normal[0] == pytest.approx(-axis)
    assert side_depth == pytest.approx([(outer - bore) / 2.])
    assert side_normal[0] == pytest.approx([-1., 0., 0.])


def test_on_a_slope_the_rim_seats_on_the_high_side_first():
    engine = build(slope=.3)
    results = descend(engine, TOP + 1.5, TOP - 1.5)
    assert 'right' in engine.state['holds']
    held = engine.state['holds']['right']['cells']
    origin = np.asarray(engine.scene.affine[:3, 3], int)
    x = [np.unravel_index(int(c), engine.scene.shape)[0] + origin[0] for c in held]
    assert np.mean(x) > XY[0] - .5          # the top rises with x: first contact is on the +x side
    classes = {e['reasonClass'] for r in results for e in no_purchase(r)}
    assert classes <= {'no-contact', 'rim-not-seated', 'bore-not-facing'}


def test_revision_2_seats_on_the_pia_clipped_v3_polytopes():
    declaration = {**CONFIG['removalField'], 'materialBoundary': 'pia-clipped-v3'}
    engine = build(removal=declaration)
    descend(engine, TOP + 1.2, TOP - 1.5)
    hold = engine.state['holds']['right']
    assert cell_z(engine, hold['cells']) == {int(HI[2])}
    assert all(engine.state[st.PROPERTY]['holds']['right']['apertureSupportV1'].values())


def test_over_a_channel_narrower_than_the_rim_the_tube_rests_on_the_lips_and_grips_nothing(monkeypatch):
    default = rf.default_declaration(revision=CONFIG['removalField']['revision'])
    sub_sample = 1. / CONFIG['removalField'].get('subSamplesPerAxis', default['subSamplesPerAxis'])
    # The total 0.4512 mm wall is narrower than two samples even before the lips bulge.
    # Keep at least one lateral row of sample centres under each rim (half a sample of
    # overlap) and choose the widest symmetric sample-aligned opening satisfying it.
    assert MOUTH.outer_radius_mm - MOUTH.inner_radius_mm < 2. * sub_sample
    half_width = np.floor((MOUTH.outer_radius_mm - .5 * sub_sample) / sub_sample) * sub_sample
    channel_seam(monkeypatch, WIDE, half_width=half_width)
    engine = build()
    engine.step({'slot': 'left', 'operation': 'inspect', 'duration': .1})       # the channel is taken
    x = -8.5
    engine.step({'slot': 'right', 'operation': 'activate', 'duration': .1})
    last = None
    for z in np.arange(TOP + 1., TOP - 2., -.1):
        last = engine.step(move(z, x=x))
        if last['status'] == 'partial':
            break
        assert last['status'] == 'accepted'
        assert_admitted_rim_depth(engine)
    witness = assert_rim_stop(engine, last)
    support_x = engine.scene.points(witness['cells'])[:, 0]
    assert support_x.min() < x < support_x.max()
    assert 'right' not in engine.state['holds']
    assert {e['reasonClass'] for e in no_purchase(last)} == {'bore-not-facing'}


def test_two_mm_channel_lips_bulge_into_the_bore_and_are_held(monkeypatch):
    channel_seam(monkeypatch, NARROW)
    engine = build()
    engine.step({'slot': 'left', 'operation': 'inspect', 'duration': .1})
    engine.step({'slot': 'right', 'operation': 'activate', 'duration': .1})
    misses = []
    for z in np.arange(TOP + 1., TOP - 2., -.1):
        step = engine.step(move(z, x=-8.5))
        assert step['status'] == 'accepted'
        assert_admitted_rim_depth(engine)
        misses.extend(no_purchase(step))
        if 'right' in engine.state['holds']:
            break
    assert sum(e['reasonClass'] == 'bore-not-facing' for e in misses) >= 2
    hold = engine.state['holds']['right']
    xyz = engine.scene.points(hold['cells'])
    assert set(xyz[:, 0]) == {-10., -7.}
    assert set(xyz[:, 2]) == {float(HI[2])}
    row = engine.state[st.PROPERTY]['holds']['right']
    support = row['apertureSupportV1']
    assert set(support['bore']) == set(map(str, hold['cells']))
    assert all(support['bore'].values()) and all(support['rim'].values())
    level = st.aspiration(engine, engine.parameters(engine.state['slots']['right']))
    assert row['holdForceN'] == pytest.approx(st.hold_force_n(engine, level))
    reopened = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert reopened.state_id == engine.state_id


def test_in_a_wide_channel_the_tube_enters_and_grips_the_floor(monkeypatch):
    channel_seam(monkeypatch, WIDE)
    engine = build()
    engine.step({'slot': 'left', 'operation': 'inspect', 'duration': .1})
    floor = 81.5
    engine.step({'slot': 'right', 'operation': 'activate', 'duration': .1})
    for z in np.arange(TOP + 1., floor - 1.5, -.1):
        result = engine.step(move(z, x=-8.5))
        if 'right' in engine.state['holds'] or result['status'] == 'partial':
            break
    assert 'right' in engine.state['holds']
    assert floor - limit_mm(engine) - 1e-6 <= mouth_z(engine) <= floor + REACH + 1e-6
    assert cell_z(engine, engine.state['holds']['right']['cells']) == {81}


# --------------------------------------------------------------------------- consequences of holding intact tissue


def begin_coupon_hold(level):
    engine = build(persistence=True)
    engine.step({'slot': 'right', 'operation': 'activate', 'duration': .1, 'parameters': {'aspiration': level}})
    for z in np.arange(TOP + 1.2, TOP - 1.5, -.1):
        result = engine.step(move(z))
        if 'right' in engine.state['holds'] or result['status'] == 'partial':
            break
    assert 'right' in engine.state['holds']
    cells = list(engine.state['holds']['right']['cells'])
    force = st.hold_force_n(engine, level)
    assert engine.state[st.PROPERTY]['holds']['right']['holdForceN'] == pytest.approx(force)
    return engine, cells, force


def displacement(engine, cells):
    return max(np.linalg.norm(engine.state['deformation'].get(str(c), [0., 0., 0.])) for c in cells)


def measured_dose(engine, cells):
    state = engine.state[hex4.FIELD]
    exposure = state['exposure']
    dose = max(exposure['doseStrainSeconds'].get(str(c), 0.) for c in cells)
    # The exposure law integrates compressive and shear dose. Near-field tensile strain can tear
    # the attachment independently, so a subthreshold compressive/shear history has zero dose.
    if max(exposure['peakCompressive'], exposure['peakShear']) <= state['material']['contusionStrain']:
        assert dose == 0.
    else:
        assert dose > 0.
    return dose, exposure


@pytest.mark.parametrize('level', [.2, .5, 1.])
def test_a_five_second_hold_accrues_dose_or_releases_explicitly_and_recovers(level):
    """The suction limit and the existing Hex8 tensile injury are both explicit release outcomes."""
    engine, cells, force = begin_coupon_hold(level)
    pull = .8
    pulled = engine.step(move(mouth_z(engine) + pull, duration=.5))
    displaced = displacement(engine, cells)
    held = [engine.step({'slot': 'left', 'operation': 'inspect', 'duration': 1.}) for _ in range(5)]
    events = [e for r in (pulled, *held) for e in r.get('events', [])]
    released = [e for e in events if e['kind'] == 'suction_hold_released']
    dose, exposure = measured_dose(engine, cells)
    law = engine.state[hex4.FIELD]['material']
    if released:
        reason = released[0]['reason']
        assert reason in ('hold-force-exceeded', 'tissue-tensile-limit')
        if reason == 'tissue-tensile-limit':
            assert any(row['slot'] == 'right' and row['tensileStrain'] > law['tensileTearStrain']
                       for row in exposure['tears'])
        else:
            assert released[0]['loadN'] > force
        assert 'right' not in engine.state['holds']
        assert displacement(engine, cells) < displaced
    else:
        row = engine.state[st.PROPERTY]['holds']['right']
        assert row['peakLoadN'] <= force * (1. + 1e-9)
        before = displacement(engine, cells)
        assert before > .1
        engine.step({'slot': 'right', 'operation': 'deactivate', 'duration': .1})
        assert 'right' not in engine.state['holds']
        engine.step({'slot': 'right', 'operation': 'move', 'duration': .5, 'pose': pose(TOP + 3.)})
        engine.step({'slot': 'left', 'operation': 'inspect', 'duration': 2.})
        assert displacement(engine, cells) < before
    print(f'aspiration={level:.1f} pull={pull:.5f} mm force={force:.6f} N '
          f'peak_held_tensile={exposure["peakHeldTensile"]:.6f} dose={dose:.6f} strain-s '
          f'peak_compression_or_shear={max(exposure["peakCompressive"], exposure["peakShear"]):.6f} '
          f'outcome={released[0]["reason"] if released else "persisted"}')


@pytest.mark.parametrize('level', [.2, .5, 1.])
def test_a_gentler_five_second_hold_persists_and_recovers_after_vacuum_off(level):
    engine, cells, force = begin_coupon_hold(level)
    start = mouth_z(engine)
    # Measure the small-pull near-field strain per mm on a fork. Aim halfway between the
    # declared contusion strain and tear threshold, so the proof does exercise a loaded hold.
    trial = engine.fork()
    sample_pull = min(engine.scene.spacing) / rf.state(engine)['declaration']['subSamplesPerAxis']
    trial.step(move(start + sample_pull, duration=.5))
    material = engine.state[hex4.FIELD]['material']
    peak_sample = trial.state[hex4.FIELD]['exposure']['peakHeldTensile']
    assert 0. < peak_sample < material['tensileTearStrain']
    target = (material['contusionStrain'] + material['tensileTearStrain']) / 2.
    pull = target / (peak_sample / sample_pull)
    engine.step(move(start + pull, duration=.5))
    for _ in range(5):
        engine.step({'slot': 'left', 'operation': 'inspect', 'duration': 1.})
    assert 'right' in engine.state['holds']
    assert st.PROPERTY in engine.state
    assert engine.state[st.PROPERTY]['holds']['right']['peakLoadN'] <= force * (1. + 1e-9)
    dose, exposure = measured_dose(engine, cells)
    before = displacement(engine, cells)
    assert before > .1
    result = engine.step({'slot': 'right', 'operation': 'deactivate', 'duration': .1})
    assert any(event['kind'] == 'suction_hold_released' and event['reason'] == 'vacuum-off'
               for event in result['events'])
    assert 'right' not in engine.state['holds']
    engine.step(move(TOP + 3., duration=.5))
    engine.step({'slot': 'left', 'operation': 'inspect', 'duration': 2.})
    assert displacement(engine, cells) < before
    print(f'aspiration={level:.1f} pull={pull:.5f} mm force={force:.6f} N '
          f'peak_held_tensile={exposure["peakHeldTensile"]:.6f} dose={dose:.6f} strain-s '
          f'peak_compression_or_shear={max(exposure["peakCompressive"], exposure["peakShear"]):.6f} '
          'outcome=persisted/vacuum-off')


# --------------------------------------------------------------------------- fluid


def _wet(engine, z):
    """Pool fluid in the open cells above the coupon top under the mouth (legacy fluid ledger)."""
    origin = np.asarray(engine.scene.affine[:3, 3], int)
    cell = int(np.ravel_multi_index((int(XY[0]) - origin[0], int(XY[1]) - origin[1], z - origin[2]), engine.scene.shape))
    assert int(engine.scene.labels.flat[cell]) == 0
    engine.state['fluid'][str(cell)] = .8
    return cell


def test_uptake_cover_contains_void_behind_the_mouth_and_excludes_the_distal_dome():
    from resectionlab.surgical_frazier_contact import uptake_cells

    engine = build()
    behind = _wet(engine, 89)
    beyond_reach = _wet(engine, 85)
    current = pose(86.)
    cells = uptake_cells(engine, current['position'], current['quaternion'])
    assert behind in cells and beyond_reach not in cells


def test_a_mouth_in_a_pool_with_no_tissue_seated_aspirates_fluid_as_today():
    engine = build()
    wet = _wet(engine, 86)
    engine.step({'slot': 'right', 'operation': 'activate', 'duration': .1})
    result = engine.step(move(86., duration=.5))
    assert 'right' not in engine.state['holds']
    assert engine.state['fluid'].get(str(wet), 0.) < .8 and engine.state['fluidRemovedMm3'] > 0.
    assert {e['reasonClass'] for e in no_purchase(result)} == {'no-contact'}


def test_a_seated_rim_with_blood_in_the_bore_grips_and_takes_the_blood_in_the_same_step():
    """Both, as the traction law orders them today: the grip is decided first, then the ordinary fluid uptake
    of the same step runs (surgical_suction_traction.apply). The blood above the seated tissue is in the bore."""
    engine = build()
    wet = _wet(engine, 85)
    descend(engine, TOP + 1.2, TOP - 1.5)
    assert 'right' in engine.state['holds']
    assert engine.state['fluid'].get(str(wet), 0.) < .8


# --------------------------------------------------------------------------- recording


def test_save_restore_and_replay_reproduce_ids_through_a_hold():
    """A mid-hold save restores (replay from the intact start) to the same id and continues equally; a replay of
    the recorded actions from a checkpoint taken after ``build`` reaches the same id."""
    engine = build()
    checkpoint = json.loads(json.dumps(engine.snapshot()))
    start = len(engine.actions)
    descend(engine, TOP + 1.2, TOP - 1.5)
    assert 'right' in engine.state['holds']
    tail = [move(mouth_z(engine) + .4, duration=.3), {'slot': 'left', 'operation': 'inspect', 'duration': .5}]
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == engine.state_id
    ids = [engine.step(dict(a))['stateId'] for a in tail]
    assert [restored.step(dict(a))['stateId'] for a in tail] == ids
    replay = SurgicalEngine.restore(engine.scene, checkpoint)
    for action in engine.actions[start:]:
        replay.step(json.loads(json.dumps(action)))
    assert replay.state_id == engine.state_id
