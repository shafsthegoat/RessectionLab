"""Tube-wall indentation (opt-in ``tubeContactRevision: 1`` of tissue mechanics revision 4).

Generated slab only (tests.test_surgical_suction_traction.scene, tissue at z >= 8) with a CUSA-v4
profile, a removal field and the cut transport. A channel is carved on the first Hex8 tick (a seam
standing in for the CUSA); the contact stop of the moving hand is replaced by a test seam that, at
each world tick, proposes the next scripted tube pose and admits it through
``surgical_passive_contact.admit_tube_pose`` (the function the stepping-revision-3 stop will call).
"""
import json
import time

import numpy as np
import pytest

from resectionlab import surgical_cusa_v4 as cusa
from resectionlab import surgical_passive_contact as passive
from resectionlab import surgical_removal_field as rf
from resectionlab import surgical_tissue_mechanics_v3 as v3
from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab import surgical_world_clock as clock
from resectionlab.surgical_engine import SurgicalEngine
from tests.test_surgical_suction_traction import scene
from tests.test_surgical_tissue_mechanics_v4 import _run

Q = [0., 0., 0., 1.]
START = [13.5, 12., 10.]
CHANNEL = [(i, j, k) for i in range(12, 16) for j in range(10, 15) for k in range(8, 13)]
WALL = (11, 12, 10)          # the wall cell the tube presses into (x = 11.5 is its cut face)


def configure(engine, tube=True, **options):
    extra = {'tubeContactRevision': 1} if tube else {}
    return engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2,
                        'worldClockHz': 20, 'removalField': rf.default_declaration(),
                        'tissueMechanics': hex4.default_declaration((13., 12., 8.), half_width_mm=6.,
                                                                    cells_per_element=1, cutBoundaryRevision=1,
                                                                    **extra, **options)})


_TICK = hex4.tick
_HELD = SurgicalEngine._shaft_held_cells


def seam(monkeypatch, plan, log):
    """Carve the channel on the first tick; once the tube rests at START (tick t0), admit the scripted
    pose of tick k - t0 at every tick. t0 is a function of the recorded actions, so replays agree."""
    tick = _TICK
    start = {}

    def seamed(engine, dt, *, active_hand=None):
        field = rf.state(engine)
        if field['removedSubSamples'] == 0:
            shape = engine.scene.shape
            ids = [int(np.ravel_multi_index(c, shape)) for c in CHANNEL]
            emptied, _ = rf.remove_sub_samples(engine, {c: np.ones(64, bool) for c in ids})
            engine.state['removed'] = sorted(set(engine.state['removed']) | set(emptied))
        slot = engine.state['slots']['right']
        if 't0' not in start and slot['inserted'] and np.allclose(slot['position'], START):
            start['t0'] = engine.state[clock.FIELD]['ticks']
        if 't0' in start:
            k = engine.state[clock.FIELD]['ticks'] - start['t0']
            target = plan(k) if k >= 0 else None
            if target is not None:
                result = passive.admit_tube_pose(engine, 'right', target, Q,
                                                 previous={'position': slot['position'], 'quaternion': slot['quaternion']})
                if result is not None:
                    slot['position'], slot['quaternion'] = result['position'], result['quaternion']
                    log.append((k, result))
        return tick(engine, dt, active_hand=active_hand)
    monkeypatch.setattr(hex4, 'tick', seamed)
    if not hasattr(clock, '_tube_admission'):
        # Before the admission hunk: the post-deformation shaft recheck admits the compliant contact as the hunk does.
        monkeypatch.setattr(SurgicalEngine, '_shaft_held_cells',
                            lambda self, key: set(_HELD(self, key)) | passive.tube_contact_cells(self, key))


def press_and_release(k):
    """Slide toward the -x wall (10 ticks), along it (10), hold (10), back to the start (6)."""
    if k < 10:
        return [13.5 - .15 * (k + 1), 12., 10.]
    if k < 20:
        return [12., 12. + .1 * (k - 9), 10.]
    if k < 30:
        return [12., 13., 10.]
    if k < 36:
        return [12. + .25 * (k - 29), 13., 10.]
    return None


ACTIONS = [{'slot': 'right', 'operation': 'exchange', 'instrument': 'cusa', 'duration': .1},
           {'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': {'position': START[:2] + [3.], 'quaternion': Q}},
           {'slot': 'right', 'operation': 'move', 'duration': .3, 'pose': {'position': START, 'quaternion': Q}}]


def wait(seconds):
    return {'slot': 'left', 'operation': 'inspect', 'duration': seconds}


def disp(engine, ijk):
    return np.asarray(engine.state['deformation'].get(str(int(np.ravel_multi_index(ijk, engine.scene.shape))),
                                                      [0., 0., 0.]))


def episode(monkeypatch, plan=press_and_release, tube=True):
    log = []
    seam(monkeypatch, plan, log)
    engine = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    assert configure(engine, tube)['status'] == 'accepted'
    _run(engine, ACTIONS)
    return engine, log


def test_declaration_is_opt_in_and_validated():
    engine = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    result = configure(engine, tube=False, tubeContactRevision=3)
    assert result['status'] == 'rejected' and result['reasonCode'] == 'INVALID_TUBE_CONTACT_REVISION'
    plain = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    assert configure(plain, tube=False)['status'] == 'accepted'
    _run(plain, ACTIONS[:2])
    assert 'tubeContact' not in plain.state[hex4.FIELD]
    assert passive.admit_tube_pose(plain, 'right', [12., 12., 10.], Q, previous=plain.state['slots']['right']) is None


def test_tube_slides_and_presses_into_the_wall_without_a_hard_stop(monkeypatch):
    engine, log = episode(monkeypatch)
    _run(engine, [wait(.5)] * 2)                 # 10 ticks of pressing, 10 of sliding along the wall
    statuses = [r['status'] for _, r in log]
    assert 'indenting' in statuses and 'stopped-at-limit' not in statuses and 'held-at-previous' not in statuses
    pressed = [r for k, r in log if 5 <= k < 20]
    assert all(r['depthMm'] > 0. and r['depthMm'] <= r['limitMm'] for r in pressed)
    assert engine.state['slots']['right']['position'] == pytest.approx([12., 13., 10.])
    tick = engine.state[hex4.FIELD]['lastTick']
    contact = tick['passiveContact']['right']
    assert contact['status'] == 'tube-supported' and contact['forceN'] > 0.
    assert contact['forceOnInstrumentRasN'][0] > 0.                       # the wall pushes the tube back (+x)
    assert disp(engine, (11, 13, 10))[0] < -1e-3                          # the wall gives way (-x)
    # The drawn cavity moves with the wall: the cut transport carries a wall point the same way.
    transport = v3.cut_transport(engine)
    owner = int(np.ravel_multi_index((11, 13, 10), engine.scene.shape))
    moved, supported = transport.points_ras([owner], [[11.375, 13., 10.]])
    assert supported[0] and moved[0][0] < 11.375 - 1e-3


def test_pressing_past_the_limit_stops_at_the_limit_and_books_it(monkeypatch):
    engine, log = episode(monkeypatch, plan=lambda k: [13.5 - .5 * (k + 1), 12., 10.] if k < 8 else None)
    _run(engine, [wait(.5)])
    stops = [r for _, r in log if r['status'] in ('stopped-at-limit', 'held-at-previous')]
    # A stop admits at most the limit; a tube held where the last solve left it, the resting tolerance beyond.
    tolerance = passive._TUBE_RESTING_TOLERANCE * .25
    assert stops and all(r['depthMm'] <= r['limitMm'] + (tolerance if r['status'] == 'held-at-previous' else 1e-6)
                         for r in stops)
    assert stops[0]['events'][0]['kind'] == 'tube_contact_limit'
    assert engine.state[hex4.FIELD]['tubeContact']['limitStops'] == len(stops)
    assert engine.state['slots']['right']['position'][0] > 13.5 - 4.


def test_released_wall_recovers_with_its_viscoelastic_history(monkeypatch):
    engine, log = episode(monkeypatch)
    _run(engine, [wait(.5), wait(.5), wait(.45)])     # press, slide, hold
    held = abs(disp(engine, (11, 13, 10))[0])
    _run(engine, [wait(.35)])                    # back to the channel centre: contact released
    assert engine.state[hex4.FIELD]['lastTick']['passiveContact']['right']['status'] == 'tube-clear'
    just = abs(disp(engine, (11, 13, 10))[0])
    _run(engine, [wait(1.)])
    later = abs(disp(engine, (11, 13, 10))[0])
    assert held > just > later > 0.              # recoil, then the Prony memory relaxes over time


def test_snapshot_restore_and_replay_reproduce_state_ids(monkeypatch):
    engine, _ = episode(monkeypatch)
    ids = [r['stateId'] for r in _run(engine, [wait(.5)] * 4)]
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == engine.state_id
    nxt = wait(.2)
    assert restored.step(nxt)['stateId'] == engine.clone().step(nxt)['stateId']
    again, _ = episode(monkeypatch)
    assert [r['stateId'] for r in _run(again, [wait(.5)] * 4)] == ids


def test_tick_cost_with_the_tube_in_sliding_contact(monkeypatch):
    engine, _ = episode(monkeypatch)
    _run(engine, [wait(.5)])                     # pressing
    times = []
    tick = hex4.tick

    def timed(engine, dt, *, active_hand=None):
        t0 = time.perf_counter()
        tick(engine, dt, active_hand=active_hand)
        times.append(time.perf_counter() - t0)
    monkeypatch.setattr(hex4, 'tick', timed)
    _run(engine, [wait(.5)])                     # sliding along the wall
    assert len(times) == 10 and engine.state[hex4.FIELD]['lastTick']['passiveContact']['right']['status'] == 'tube-supported'
    print('tube sliding contact: median hex tick %.1f ms' % (1e3 * float(np.median(times))))


def _carve_only(monkeypatch, channel=CHANNEL):
    def seamed(engine, dt, *, active_hand=None):
        if rf.state(engine)['removedSubSamples'] == 0:
            ids = [int(np.ravel_multi_index(c, engine.scene.shape)) for c in channel]
            emptied, _ = rf.remove_sub_samples(engine, {c: np.ones(64, bool) for c in ids})
            engine.state['removed'] = sorted(set(engine.state['removed']) | set(emptied))
        return _TICK(engine, dt, active_hand=active_hand)
    monkeypatch.setattr(hex4, 'tick', seamed)


def _move(x, y=12.):
    return {'slot': 'right', 'operation': 'move', 'duration': .2, 'pose': {'position': [x, y, 10.], 'quaternion': Q}}


@pytest.mark.skipif(not hasattr(clock, '_tube_admission'), reason='admission hunk (tube-contact-admission.diff) not applied')
def test_end_to_end_through_the_admission_hunk(monkeypatch):
    """Real moves through the contact stop of the moving hand, once the hunk is applied."""
    _carve_only(monkeypatch)
    plain = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    configure(plain, tube=False)
    _run(plain, ACTIONS[:2])
    refused = plain.step(_move(12.))
    assert refused['status'] in ('partial', 'rejected') and 'RETAINED_TISSUE_COLLISION' in (refused.get('reason') or '')
    engine = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    configure(engine)
    _run(engine, ACTIONS)
    ids = [r['stateId'] for r in _run(engine, [_move(12.), _move(11.5), _move(11.5, 13.)])]   # press, slide
    assert disp(engine, (11, 13, 10))[0] < -1e-3
    assert engine.state[hex4.FIELD]['lastTick']['passiveContact']['right']['status'] == 'tube-supported'
    stopped = engine.step(_move(9.5, 13.))                                                     # past the limit
    assert stopped['status'] == 'partial' and stopped['reason'] == 'TUBE_CONTACT_LIMIT'
    assert any(e['kind'] == 'tube_contact_limit' for e in stopped['events'])
    assert engine.state['slots']['right']['position'][0] > 10.
    _run(engine, [_move(13.5, 13.), wait(.5)])                                                 # release
    assert engine.state[hex4.FIELD]['lastTick']['passiveContact']['right']['status'] == 'tube-clear'
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == engine.state_id
    again = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    configure(again)
    _run(again, ACTIONS)
    assert [r['stateId'] for r in _run(again, [_move(12.), _move(11.5), _move(11.5, 13.)])] == ids


def test_offsets_memo_is_exactly_history_and_keeps_state_ids(monkeypatch):
    from resectionlab import reference_paths
    engine, _ = episode(monkeypatch)
    ids = [r['stateId'] for r in _run(engine, [wait(.5)] * 3)]
    state = engine.state[hex4.FIELD]
    model, data = hex4.build(engine)
    u, z = hex4.history_cached(state, model, data)          # seeded by the publication
    rebuilt = hex4.history(state, model, data)
    assert np.array_equal(u, rebuilt[0]) and np.array_equal(z, rebuilt[1])
    assert np.array_equal(np.signbit(u), np.signbit(rebuilt[0]))
    assert np.array_equal(passive._patch_offsets(state, model, data), rebuilt[0])
    # The same episode on every replaced path: history rebuilt at each ask, publication row by row,
    # batch strain certificate, transport and witnesses rebuilt at each ask.
    names = {'hex-history-rebuild', 'hex-publish-rows', 'hex-strain-batch-certificate', 'tube-witness-rebuild'}
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name in names)
    plain, _ = episode(monkeypatch)
    assert [r['stateId'] for r in _run(plain, [wait(.5)] * 3)] == ids


NARROW = [(i, j, k) for i in range(13, 15) for j in range(10, 15) for k in range(8, 13)]   # 2 mm wide, x 12.5-14.5


def test_both_walls_of_a_channel_narrower_than_the_tube_carry_it(monkeypatch):
    """A 3 mm tube centred in a 2 mm corridor indents both walls 0.5 mm: both give way, the forces balance."""
    _carve_only(monkeypatch, NARROW)
    engine = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    configure(engine)
    _run(engine, ACTIONS[:2])
    _run(engine, [{'slot': 'right', 'operation': 'move', 'duration': .3, 'pose': {'position': START, 'quaternion': Q}},
                  wait(.5)])
    contact = engine.state[hex4.FIELD]['lastTick']['passiveContact']['right']
    assert contact['status'] == 'tube-supported'
    minus, plus = disp(engine, (12, 12, 10))[0], disp(engine, (15, 12, 10))[0]
    assert minus < -1e-2 and plus > 1e-2                                  # each wall is pushed away from the axis
    assert min(-minus, plus) > .5 * max(-minus, plus)                     # symmetric corridor, symmetric give
    walls = [contact] + [contact['opposingWall']]
    assert all(w['forceN'] > 0. for w in walls)
    net = abs(contact['forceOnInstrumentRasN'][0])
    assert net < .5 * min(w['forceN'] for w in walls)                     # centred: the two reactions nearly cancel


def _flat_tube(tip):
    """The operative flat CUSA tip (removal field revision 2) around a tissue column on the registered-cortex coupon."""
    from registered_cortex_coupon import registered_cortex
    from test_surgical_cusa_tip_revision_3 import carve_groove, declaration
    axis = (-8., 60.)
    engine = SurgicalEngine(registered_cortex(84.2)[0])

    def op(name, z=None, **extra):
        action = {'slot': 'right', 'operation': name, 'duration': .22, **extra}
        if z is not None:
            action['pose'] = {'position': [*axis, z], 'quaternion': [1., 0., 0., 0.]}
        return action
    _run(engine, [op('configure', clockRevision=1, steppingRevision=2, worldClockHz=20),
                  op('configure', removalField=declaration(tip, materialBoundary='pia-clipped-v1')),
                  op('configure', tissueMechanics=hex4.default_declaration((*axis, 82.), half_width_mm=4., cells_per_element=1,
                                                                           cutBoundaryRevision=1, tubeContactRevision=1)),
                  op('exchange', instrument='cusa'), op('place', 86.4)])
    carve_groove(engine, axis, .55, 1.6, 82.)
    _run(engine, [op('move', 83.4)])
    return engine, engine.state['slots']['right'], axis


def test_the_flat_tip_is_its_exact_tube_not_its_cover_capsules():
    """The open tube's ring of cover capsules has a 0.14 mm radius; the law reads the tube (outer radius,
    open bore) so the limit is the tube's and tissue standing in the open bore is not wall contact."""
    from resectionlab import surgical_cusa_flat_tip as flat
    engine, slot, axis = _flat_tube(3)
    model, data = hex4.build(engine)
    transport = passive._tube_transport(engine, model, data, passive._patch_offsets(engine.state[hex4.FIELD], model, data))
    centred, why = passive.tube_witnesses(engine, slot, model, data, transport)
    assert centred is None and why == 'clear'                                # the column stands in the open bore
    aside = [axis[0] + .9, axis[1], slot['position'][2]]
    witness, _ = passive.tube_witnesses(engine, slot, model, data, transport, aside, slot['quaternion'])
    assert witness['radius'] == flat.outer_radius(engine)
    assert witness['limitMm'] == pytest.approx(flat.outer_radius(engine) - witness['subSampleMm'])
    assert 0. < witness['deepestMm'] < witness['limitMm']
    result = passive.admit_tube_pose(engine, 'right', aside, slot['quaternion'], previous=slot)
    assert result['status'] == 'indenting' and result['position'] == pytest.approx(aside)


def _pocket_tube(face=82.6):
    """The open flat tube with its face in a wide pocket (r <= 3 mm, z 81.0-83.2) under a 1.3 mm hole: the
    tube's side meets the hole's wall only behind its face band; nothing stands ahead of the face."""
    from registered_cortex_coupon import registered_cortex
    from test_surgical_cusa_tip_revision_3 import declaration
    from resectionlab import surgical_material_boundary as boundary
    axis = (-8., 60.)
    engine = SurgicalEngine(registered_cortex(84.2)[0])

    def op(name, z=None, **extra):
        action = {'slot': 'right', 'operation': name, 'duration': .22, **extra}
        if z is not None:
            action['pose'] = {'position': [*axis, z], 'quaternion': [1., 0., 0., 0.]}
        return action
    _run(engine, [op('configure', clockRevision=1, steppingRevision=2, worldClockHz=20),
                  op('configure', removalField=declaration(3, materialBoundary='pia-clipped-v1')),
                  op('configure', tissueMechanics=hex4.default_declaration((*axis, 82.), half_width_mm=4., cells_per_element=1,
                                                                           cutBoundaryRevision=1, tubeContactRevision=1)),
                  op('exchange', instrument='cusa'), op('place', 86.4)])
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    labels = engine.scene.labels.ravel()
    cells = np.flatnonzero(labels)
    ras = frame.to_ras(frame.samples(cells))
    r = np.hypot(ras[..., 0] - axis[0], ras[..., 1] - axis[1])
    take_all = ((r <= 1.3) & (ras[..., 2] >= 83.2)) | ((r <= 3.) & (ras[..., 2] >= 81.) & (ras[..., 2] < 83.2))
    sub = {}
    for c, take in zip(cells.tolist(), take_all):
        name = str(c)
        mask = rf._unpack(field['cells'][name], frame.count) if name in field['cells'] else boundary.initial_masks(engine, [c])[0]
        if (take & mask).any():
            sub[c] = take & mask
    emptied, _ = rf.remove_sub_samples(engine, sub)
    engine.state['removed'] = sorted(set(engine.state['removed']) | set(emptied))
    _run(engine, [op('move', face)])
    return engine, engine.state['slots']['right']


@pytest.mark.skipif(not hasattr(passive, 'tube_limited_pose') or 'stop_length' not in
                    __import__('inspect').signature(__import__('resectionlab.surgical_cusa_flat_tip', fromlist=['x']).contact_limited_pose).parameters,
                    reason='tip-stop hunk (tube-contact-tip-stop.diff) not applied')
def test_the_powered_tip_stops_on_its_face_band_and_lets_its_side_indent():
    from resectionlab import surgical_cusa_flat_tip as flat
    engine, slot = _pocket_tube()
    slot = {**slot, 'active': True}
    engine.state['slots']['right'] = slot
    start, q = np.asarray(slot['position'], float), slot['quaternion']
    for dx in (.3, .6, .8):
        requested = start + [dx, 0., 0.]
        full, _ = flat.contact_limited_pose(engine, start, requested, q)
        assert full[0] - start[0] < .3                                 # the whole tube stops at the wall (0.3 mm gap)
        pose, _ = passive.tube_limited_pose(engine, 'right', start, requested, q)
        assert pose == pytest.approx(requested)                        # its side indents the wall instead
    # Past the limit (the axis would reach the wall): the full stop of the tip law applies.
    assert passive.tube_limited_pose(engine, 'right', start, start + [1.6, 0., 0.], q) is None   # axis 0.3 mm into the wall
    # Without the declaration there is no tube stop at all.
    engine.state[hex4.FIELD]['declaration'].pop('tubeContactRevision')
    assert passive.tube_limited_pose(engine, 'right', start, start + [.6, 0., 0.], q) is None


def test_a_set_of_moving_hands_is_one_hand_when_it_holds_one():
    from resectionlab.surgical_tissue_mechanics_v4 import _responsible_hand
    assert passive.moving_hands(None) == frozenset() and passive.moving_hands('left') == {'left'}
    assert passive.moving_hands({'left', 'right'}) == {'left', 'right'}
    engine = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    assert _responsible_hand(engine, 'right', ()) == _responsible_hand(engine, {'right'}, ()) == 'right'
    assert _responsible_hand(engine, {'right', 'left'}, ()) == 'left'


# --- tubeContactRevision 2: blunt switched-off instruments (generated slab, tissue at z >= 8) ---------------------------
def vein_scene(extra):
    """The slab with a vein estimate (material vessel) lying on it at z 6-8 over x, y 8-12."""
    from resectionlab.surgical_scene import SurgicalScene
    base = scene(extra=extra)
    labels = np.array(base.labels, copy=True)
    labels[8:13, 8:13, 6:8] = 3
    regions = [*base.regions, {'id': 3, 'name': 'Vein', 'material': 'vessel'}]
    return SurgicalScene(labels, np.eye(4), regions, {}, dict(base.properties))


def blunt_engine(revision=2, *, injury=True, recentre=True, half_width=6., centre=(10., 10., 8.), stepping=2,
                 vein=False):
    """The slab in injury mode (``surgicalInjuryV1`` 'injury'), Hex8 revision 4 with the removal field and cut transport;
    ``revision`` None declares no tube law (the earlier behaviour: an inactive tip traverses tissue, booked as injury)."""
    from resectionlab import surgical_injury as injury_mode
    extra = {cusa.PROPERTY: {'schema': cusa.SCHEMA}}
    if injury:
        extra[injury_mode.PROPERTY] = injury_mode.default_profile()
    engine = SurgicalEngine(vein_scene(extra) if vein else scene(extra=extra))
    tube = {} if revision is None else {'tubeContactRevision': revision}
    if not recentre:
        tube['recentre'] = False
    result = engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': stepping,
                          'worldClockHz': 20, 'removalField': rf.default_declaration(),
                          'tissueMechanics': hex4.default_declaration(centre, half_width_mm=half_width,
                                                                      cells_per_element=1, cutBoundaryRevision=1, **tube)})
    assert result['status'] == 'accepted', result.get('reason')
    return engine


def push(engine, instrument, at=(10., 10.), depth=6., seconds=1.2):
    """Exchange ``instrument`` in, place it above the slab and push it ``depth`` mm into the tissue (z = 8)."""
    _run(engine, [{'slot': 'right', 'operation': 'exchange', 'instrument': instrument, 'duration': .1},
                  {'slot': 'right', 'operation': 'place', 'duration': .1,
                   'pose': {'position': [at[0], at[1], 2.], 'quaternion': Q}},
                  {'slot': 'right', 'operation': 'move', 'duration': .5,
                   'pose': {'position': [at[0], at[1], 5.], 'quaternion': Q}}])
    before = (len(engine.state['removed']), len(engine.state['injuryV1']['lacerated']) if 'injuryV1' in engine.state else 0)
    result = engine.step({'slot': 'right', 'operation': 'move', 'duration': seconds,
                          'pose': {'position': [at[0], at[1], 8. + depth], 'quaternion': Q}})
    return result, before


@pytest.mark.parametrize('instrument', ['bipolar_forceps', 'brain_retractor', 'cusa', 'frazier_suction', 'cortical_probe'])
def test_revision2_a_blunt_switched_off_tip_stops_at_contact_instead_of_traversing(instrument):
    engine = blunt_engine()
    assert engine.state[hex4.FIELD]['tubeContact']['schema'] == passive.TUBE_CONTACT_SCHEMA_2
    result, (removed, lacerated) = push(engine, instrument)
    assert result['status'] == 'partial' and result['reason'] == 'TUBE_CONTACT_LIMIT', (result['status'], result.get('reason'))
    assert any(e['kind'] == 'tube_contact_limit' for e in result['events'])
    assert len(engine.state['removed']) == removed and len(engine.state['injuryV1']['lacerated']) == lacerated == 0
    tip = engine.state['slots']['right']['position'][2]
    assert 6.5 < tip < 9.                                           # at the surface, not 6 mm inside
    # Without the declaration the same push traverses the slab, and every cell it tears is booked and removed.
    plain = blunt_engine(None)
    result, (removed, _) = push(plain, instrument)
    torn = plain.state['injuryV1']['lacerated']
    if instrument == 'cusa':     # revision 1 behaviour of the generated (capsule) CUSA is the same refusal-free traversal
        assert result['status'] in ('accepted', 'partial')
    assert torn and set(torn) <= set(plain.state['removed'])


def test_revision2_outside_the_patch_a_blunt_tip_is_refused_not_traversed():
    """A fixed box (recentre off) far from the push: the tissue there is not carried, so the guarded refusal applies."""
    engine = blunt_engine(recentre=False, half_width=3., centre=(16., 16., 8.))
    result, (removed, _) = push(engine, 'bipolar_forceps', at=(4., 4.))
    assert result['status'] == 'partial' and result['reason'].startswith('RETAINED_TISSUE_COLLISION'), result.get('reason')
    assert len(engine.state['removed']) == removed and not engine.state['injuryV1']['lacerated']
    assert engine.state['slots']['right']['position'][2] < 8.
    plain = blunt_engine(1, recentre=False, half_width=3., centre=(16., 16., 8.))
    result, _ = push(plain, 'bipolar_forceps', at=(4., 4.))
    assert result['status'] == 'accepted' and plain.state['injuryV1']['lacerated']     # revision 1: traversal


def test_revision2_a_vessel_estimate_is_compliant_dose_booking_contact_in_injury_mode():
    """A blunt switched-off tip passes a vein estimate lying on the cortex without tearing it (dose, no travel), rests
    on the cortex at the contact limit and backs out through it; guarded mode still refuses the vessel."""
    engine = blunt_engine(vein=True)
    vein = {int(c) for c in np.flatnonzero(engine.scene.labels.ravel() == 3)}
    result, (removed, _) = push(engine, 'bipolar_forceps', depth=3.)
    assert result['status'] == 'partial' and result['reason'] == 'TUBE_CONTACT_LIMIT', result.get('reason')
    assert 6.5 < engine.state['slots']['right']['position'][2] < 9.
    record = engine.state['injuryV1']
    dosed = {int(c) for c in record['contusionDoseNs']} & vein
    assert dosed and not record['lacerated'] and not record['vesselInjured'] and len(engine.state['removed']) == removed
    assert any(e['kind'] == 'contusion' and e['mechanism'] == 'load' for e in record['events'])
    assert 'vesselEstimates' in engine.state[hex4.FIELD]['tubeContact']['law']
    back = engine.step({'slot': 'right', 'operation': 'withdraw', 'duration': .5})
    assert back['status'] == 'accepted', back.get('reason')
    assert not engine.state['injuryV1']['lacerated'] and len(engine.state['removed']) == removed
    guarded = blunt_engine(vein=True, injury=False)
    _run(guarded, [{'slot': 'right', 'operation': 'exchange', 'instrument': 'bipolar_forceps', 'duration': .1},
                   {'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': {'position': [10., 10., 2.], 'quaternion': Q}}])
    result = guarded.step({'slot': 'right', 'operation': 'move', 'duration': 1.2,
                           'pose': {'position': [10., 10., 11.], 'quaternion': Q}})
    assert result['status'] == 'partial' and result['reason'].startswith('RETAINED_TISSUE_COLLISION'), result.get('reason')
    assert guarded.state['slots']['right']['position'][2] < 6.5


def test_revision2_a_sustained_push_books_contusion_dose_from_the_solved_load():
    engine = blunt_engine()
    result, _ = push(engine, 'brain_retractor', depth=3., seconds=3.)
    assert result['reason'] == 'TUBE_CONTACT_LIMIT'
    dose0 = dict(engine.state['injuryV1']['contusionDoseNs'])
    forces = []
    for _ in range(4):
        _run(engine, [wait(.5)])
        contact = engine.state[hex4.FIELD]['lastTick']['passiveContact']['right']
        assert contact['status'] == 'tube-supported'
        forces.append(contact['forceN'] + contact.get('opposingWall', {}).get('forceN', 0.))
    record = engine.state['injuryV1']
    dose = record['contusionDoseNs']
    grown = {c: dose[c] - dose0.get(c, 0.) for c in dose if dose[c] > dose0.get(c, 0.)}
    assert grown and all(f > 0. for f in forces)
    # Each witness cell takes dt x the solved reaction per tick: over 2 s at most 2 s x the largest reaction.
    assert max(grown.values()) <= 2. * max(forces) * (1. + 1e-6) + 1e-12 and max(grown.values()) > 0.
    assert not record['lacerated'] and not engine.state['removed']


def test_revision2_keeps_the_active_cusa_and_the_sharp_tools_laws():
    """An active CUSA removes the same material under revisions 1 and 2; a switched-off scalpel is not covered."""
    def cut(revision):
        engine = blunt_engine(revision)
        _run(engine, [{'slot': 'right', 'operation': 'exchange', 'instrument': 'cusa', 'duration': .1},
                      {'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': {'position': [10., 10., 2.], 'quaternion': Q}},
                      {'slot': 'right', 'operation': 'move', 'duration': .5, 'pose': {'position': [10., 10., 7.5], 'quaternion': Q}},
                      {'slot': 'right', 'operation': 'activate', 'duration': .1}])
        engine.step({'slot': 'right', 'operation': 'move', 'duration': 1., 'pose': {'position': [10., 10., 10.], 'quaternion': Q}})
        return sorted(engine.state['removed']), rf.state(engine)['removedSubSamples'], engine.state['slots']['right']['position']
    assert cut(1) == cut(2)
    engine = blunt_engine()
    _run(engine, [{'slot': 'right', 'operation': 'exchange', 'instrument': 'scalpel', 'duration': .1}])
    assert not passive.tube_slot(engine, {**engine.state['slots']['right'], 'inserted': True})
    assert passive.tube_slot(engine, {**engine.state['slots']['right'], 'inserted': True, 'instrument': 'bipolar_forceps'})
    assert not passive.tube_slot(engine, {**engine.state['slots']['right'], 'inserted': True, 'active': True,
                                          'instrument': 'bipolar_forceps'})


def test_revision2_a_hand_beyond_the_limit_may_back_out_but_not_press_deeper():
    """From a pose already beyond the limit (here placed there directly; in practice a released hold), a motion that
    does not deepen the indentation is admitted ('relieving'), a deeper one is held, and the hand withdraws."""
    engine = blunt_engine()
    result, _ = push(engine, 'brain_retractor', depth=3., seconds=3.)
    assert result['reason'] == 'TUBE_CONTACT_LIMIT'
    slot = engine.state['slots']['right']
    deeper = [slot['position'][0], slot['position'][1], slot['position'][2] + .6]
    slot['position'] = deeper
    resting = passive.admit_tube_pose(engine, 'right', deeper, Q, previous=dict(slot))
    assert resting['status'] == 'relieving' and resting['depthMm'] > resting['limitMm']      # staying is not deepening
    back = passive.admit_tube_pose(engine, 'right', [deeper[0], deeper[1], deeper[2] - .3], Q, previous=dict(slot))
    assert back['status'] == 'relieving' and back['position'][2] == pytest.approx(deeper[2] - .3)
    on = passive.admit_tube_pose(engine, 'right', [deeper[0], deeper[1], deeper[2] + .2], Q, previous=dict(slot))
    assert on['status'] == 'held-at-previous' and on['position'][2] == pytest.approx(deeper[2])
    assert passive.tube_compliant_cells(engine, 'right', [deeper[0], deeper[1], deeper[2] - .3], Q)
    assert not passive.tube_compliant_cells(engine, 'right', [deeper[0], deeper[1], deeper[2] + .2], Q)
    assert engine.step({'slot': 'right', 'operation': 'withdraw', 'duration': 1.})['status'] == 'accepted'


def test_revision2_tissue_already_touched_or_met_while_retracting_does_not_block_a_blunt_tip():
    """Outside the patch (a fixed box far away) a switched-off tip is refused on tissue it newly meets, but what it
    already rests against (here: placed 0.7 mm into it directly; in practice brain shift or a released hold) and what it
    meets backing out along its own axis never block it, and nothing is booked."""
    engine = blunt_engine(recentre=False, half_width=3., centre=(16., 16., 8.))
    result, (removed, _) = push(engine, 'bipolar_forceps', at=(4., 4.))
    assert result['reason'].startswith('RETAINED_TISSUE_COLLISION')
    slot = engine.state['slots']['right']
    slot['position'] = [4., 4., slot['position'][2] + .7]
    assert passive.standing_contacts(engine, slot)
    assert passive.retracting(slot, [4., 4., 2.], Q) and not passive.retracting(slot, [4., 4., 9.], Q)
    deeper = engine.step({'slot': 'right', 'operation': 'move', 'duration': .5, 'pose': {'position': [4., 4., 12.], 'quaternion': Q}})
    assert deeper['status'] == 'partial' and deeper['reason'].startswith('RETAINED_TISSUE_COLLISION')
    back = engine.step({'slot': 'right', 'operation': 'move', 'duration': .5, 'pose': {'position': [4., 4., 2.], 'quaternion': Q}})
    assert back['status'] == 'accepted', back.get('reason')
    assert len(engine.state['removed']) == removed and not engine.state['injuryV1']['lacerated']
