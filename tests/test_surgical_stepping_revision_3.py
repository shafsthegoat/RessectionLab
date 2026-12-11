"""Stepping revision 3 (surgical_world_clock): only the moving hand's own contact on the motion clock, every other
effect on world ticks, free flight with the other hand active, two-slot quanta and idle advances with rest.

Generated scenes only (the registered cortex coupon and the world-clock fixture); no acquired anatomy.
"""
import json

import pytest

from resectionlab import surgical_removal_field as rf
from resectionlab import surgical_world_clock as world_clock
from resectionlab.surgical_engine import SurgicalEngine

DOWN = [1., 0., 0., 0.]
CUT = {'amplitude': 1., 'aspiration': .5}
HELPER = [12., 60., 90.]


def coupon(revision):
    from registered_cortex_coupon import registered_cortex
    from resectionlab import surgical_tissue_mechanics_v4 as hex4
    scene, _ = registered_cortex(84.2)
    engine = SurgicalEngine(scene)
    declaration = {**rf.default_declaration(rf.REVISION_2), 'materialBoundary': 'pia-clipped-v1'}
    declaration.pop('suctionAcquisitionMaterial', None)
    for action in ({'slot': 'right', 'operation': 'configure', 'duration': .1, 'removalField': declaration},
                   {'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': revision,
                    'worldClockHz': 40,
                    'tissueMechanics': hex4.default_declaration((-8., 60., 82.), half_width_mm=3., cells_per_element=2)}):
        result = engine.step(action)
        assert result['status'] == 'accepted', result.get('reason')
    return engine


def pose(position):
    return {'position': list(map(float, position)), 'quaternion': DOWN}


def op(name, z=None, slot='right', **extra):
    action = {'slot': slot, 'operation': name, 'duration': .1, **extra}
    if z is not None:
        action['pose'] = pose([-8., 60., z])
    return action


# The cutter (right) active and resting in tissue; the helper (left) placed in free space above the coupon.
SETUP = [op('exchange', instrument='cusa'), op('place', 86.4), op('move', 84.6), op('activate'),
         op('apply', 84.6, parameters=CUT), op('apply', 84.6, parameters=CUT),
         op('exchange', slot='left', instrument='irrigation'), op('place', slot='left', pose=pose(HELPER))]


def transit(substeps):
    """A 0.1 s helper transit ending where it starts: 2 short legs, or many 2 mm legs."""
    if substeps == 'few':
        path = [pose([12., 60.6, 90.]), pose(HELPER)]
    else:
        path = [pose([12., 62., 90.] if i % 2 == 0 else HELPER) for i in range(90)]
    return {'slot': 'left', 'operation': 'move', 'duration': .1, 'path': path}


def open_access(engine):
    """Reflected scalp and dura with the bone flap parked (as tests/test_surgical_brain_shift.py opens them)."""
    import math
    bodies = engine.state['operativeExposureV1']['bodies']
    bone = engine.scene.properties['operativeExposureV1']['bodies']['bone']
    bodies['scalp'].update(angleRad=math.pi / 2, status='supported')
    bodies['bone'].update(status='parked', translationMm=[b - a for a, b in zip(bone['restCenterMm'], bone['parkCenterMm'])])
    bodies['dura'].update(angleRad=math.pi / 2, status='supported')


# Deeper cuts in the opened field: the cutter rests in the cortex and keeps removing.
CUTTING = [*SETUP[:4], op('apply', 84.2, parameters=CUT), op('apply', 83.9, parameters=CUT), *SETUP[6:]]


def prepared(revision, opened=False):
    engine = coupon(revision)
    if opened:
        open_access(engine)
    for action in (CUTTING if opened else SETUP):
        result = engine.step(action)
        assert result['status'] != 'rejected', (action, result.get('reason'))
    return engine


def world(engine):
    """Everything but the helper's travel and the float sum of its substep durations (``elapsedSeconds`` and the
    time stamp the cutter's state takes from it, compared to 1e-12 s by ``times``)."""
    state = {k: v for k, v in engine.state.items() if k not in ('travelMm', 'elapsedSeconds')}
    if 'cusaV4' in state:
        state['cusaV4'] = {k: v for k, v in state['cusaV4'].items() if k != 'lastActiveSeconds'}
    return state


def times(engine):
    return engine.state['elapsedSeconds'], engine.state.get('cusaV4', {}).get('lastActiveSeconds') or 0.


@pytest.fixture
def narrow_only(monkeypatch):
    def force():
        monkeypatch.setattr(world_clock, '_flight_allowed', lambda *args: False)
    return force


@pytest.mark.parametrize('force_narrow', [False, True], ids=['flight', 'narrow'])
def test_the_stationary_cutter_does_not_depend_on_how_the_other_hand_is_subdivided(force_narrow, narrow_only):
    if force_narrow:
        narrow_only()
    states = {}
    for substeps in ('few', 'many'):
        engine = prepared(3, opened=True)
        world_clock.reset_counters()
        assert engine.step(transit(substeps))['status'] == 'accepted'
        counted = world_clock.counters()
        states[substeps] = (engine, counted['freeSubsteps'] + counted['narrowSubsteps'])
    (few, n_few), (many, n_many) = states['few'], states['many']
    assert n_few == 4 and n_many >= 500
    # Removal, removal field, fluid and every ledger are the same; only the helper's travel differs.
    a, b = world(few), world(many)
    assert a == b, {k: {n: (a[k].get(n), b[k].get(n)) for n in set(a[k]) | set(b[k]) if a[k].get(n) != b[k].get(n)}
                    if isinstance(a[k], dict) else (a[k], b[k]) for k in a if a[k] != b.get(k)}
    assert all(abs(x - y) < 1e-12 for x, y in zip(times(few), times(many)))
    assert few.state[world_clock.FIELD]['ticks'] == many.state[world_clock.FIELD]['ticks']
    # The cutter worked during the transit (its capacity, fragmentation and aspiration ledgers and the fluid moved),
    # so the comparison is not vacuous.
    before = world(prepared(3, opened=True))
    assert world(few)['cusaV4'] != before['cusaV4'] and world(few)['fluidRemovedMm3'] != before['fluidRemovedMm3']


def test_revision_2_integrates_the_stationary_cutter_per_substep_of_the_other_hand():
    """The defect revision 3 removes: under revision 2 the same transit changes the cutter's integration."""
    few, many = prepared(2, opened=True), prepared(2, opened=True)
    assert few.step(transit('few'))['status'] == 'accepted'
    assert many.step(transit('many'))['status'] == 'accepted'
    assert world(few) != world(many)


def test_free_flight_admits_the_transit_with_the_other_hand_active():
    engine = prepared(3)
    world_clock.reset_counters()
    assert engine.step(transit('many'))['status'] == 'accepted'
    counted = world_clock.counters()
    assert counted['freeSubsteps'] >= 500 and counted['narrowSubsteps'] == 0


def test_revision_3_declaration_continues_a_revision_2_episode_and_is_validated():
    engine = coupon(2)
    result = engine.step({'slot': 'left', 'operation': 'configure', 'duration': .1, 'steppingRevision': 3})
    assert result['status'] == 'accepted'
    assert engine.state[world_clock.FIELD]['revision'] == 3
    for bad in ({'steppingRevision': 3}, {'steppingRevision': 2}, {'steppingRevision': 4}):
        refused = engine.step({'slot': 'left', 'operation': 'configure', 'duration': .1, **bad})
        assert refused['status'] == 'rejected'
    legacy = coupon(2)
    for action in ({'slot': 'left', 'operation': 'advance', 'duration': .1},
                   {'slot': 'left', 'operation': 'quantum', 'controls': [op('inspect', slot='left')]}):
        assert legacy.step(action)['reason'] == 'ADVANCE_AND_QUANTUM_REQUIRE_STEPPING_REVISION_3'


def test_single_hand_episode_reproduces_revision_2_where_the_laws_coincide():
    """One hand only, the other never inserted: the same removal, fields and ledgers as revision 2."""
    actions = SETUP[:6] + [op('deactivate'), op('move', 86.4), op('withdraw', duration=.2)]
    two, three = coupon(2), coupon(3)
    for action in actions:
        a, b = two.step(action), three.step(action)
        assert (a['status'], a.get('reason')) == (b['status'], b.get('reason'))
    # Revision 3 derives the time from the integer tick count (revision 2 accumulates substep durations) and
    # records its rest law: equal to 1e-12 s, the rest exactly.
    clock = lambda engine: {k: v for k, v in engine.state[world_clock.FIELD].items() if k not in ('revision', 'restLaw')}
    assert world(two) == {**world(three), world_clock.FIELD: two.state[world_clock.FIELD]} and clock(two) == clock(three)
    assert two.state['travelMm'] == three.state['travelMm']
    assert all(abs(a - b) < 1e-12 for a, b in zip(times(two), times(three)))


def quantum(*controls):
    return {'slot': controls[0]['slot'], 'operation': 'quantum', 'controls': list(controls)}


def test_a_quantum_moves_both_hands_in_one_tick_and_an_advance_is_the_world_alone():
    engine = prepared(3)
    tick = 1. / engine.state[world_clock.FIELD]['rateHz']
    ticks = engine.state[world_clock.FIELD]['ticks']
    start = engine.state['elapsedSeconds']
    left = {'slot': 'left', 'operation': 'move', 'pose': pose([12., 61., 90.])}
    right = {'slot': 'right', 'operation': 'apply', 'pose': pose([-8., 60., 84.6]), 'parameters': CUT}
    result = engine.step(quantum(left, right))
    assert result['status'] in ('accepted', 'partial'), result.get('reason')
    assert engine.state[world_clock.FIELD]['ticks'] == ticks + 1
    assert abs(engine.state['elapsedSeconds'] - start - tick) < 1e-12
    assert engine.state['slots']['left']['position'] == [12., 61., 90.]
    summary = next(e for e in result['events'] if e['kind'] == 'quantum')
    assert [c['slot'] for c in summary['controls']] == ['left', 'right']
    # Order and atomicity.
    assert engine.step(quantum(right, left))['reason'] == 'QUANTUM_CONTROLS_IN_SLOT_ORDER'
    before = engine.state_id
    # The left control runs, then the right one is refused: nothing of the quantum is kept.
    bad = engine.step(quantum(left, {'slot': 'right', 'operation': 'activate', 'pose': pose([-8., 60., 84.6])}))
    assert bad['status'] == 'rejected' and engine.state_id == before
    advanced = engine.step({'slot': 'left', 'operation': 'advance', 'duration': 3 * tick})
    assert advanced['status'] == 'accepted'
    assert engine.state[world_clock.FIELD]['ticks'] == ticks + 4
    assert engine.step({'slot': 'left', 'operation': 'advance', 'duration': 1.5 * tick})['reason'] == \
        'ADVANCE_DURATION_MUST_BE_WHOLE_WORLD_TICKS'


def test_idle_spans_split_deterministically_and_rest_costs_one_count_per_tick():
    engine = prepared(3)
    assert world_clock.coalesce_idle(engine, 2500) == [30.] * 2 + [100 / 40]
    assert world_clock.coalesce_idle(engine, 0) == []
    # An open source (the active cutter) never sleeps.
    result = engine.step({'slot': 'left', 'operation': 'advance', 'duration': .5})
    receipt = next(e for e in result['events'] if e['kind'] == 'world_advance')
    assert receipt['restTicks'] == 0 and 'sources' in receipt['awake']
    # Everything closed and withdrawn: the world comes to rest, then advances cost one count per tick.
    for action in (op('deactivate'), op('withdraw', duration=.2), op('withdraw', slot='left', duration=.2)):
        assert engine.step(action)['status'] == 'accepted'
    receipts = []
    for _ in range(40):
        result = engine.step({'slot': 'left', 'operation': 'advance', 'duration': 1.})
        receipts.append(next(e for e in result['events'] if e['kind'] == 'world_advance'))
        if receipts[-1]['atRest'] and receipts[-1]['restTicks'] == 40:
            break
    assert receipts[-1]['atRest'] and receipts[-1]['restTicks'] == 40, receipts[-1]
    resting = engine.state_id
    # Any other action wakes it.
    engine.step(op('inspect', slot='left'))
    assert 'rest' not in engine.state[world_clock.FIELD] and engine.state_id != resting


def test_save_restore_replay_and_rollback_reproduce_revision_3_ids():
    engine = prepared(3)
    tick = 1. / engine.state[world_clock.FIELD]['rateHz']
    episode = [transit('many'),
               quantum({'slot': 'left', 'operation': 'move', 'pose': pose([12., 61., 90.])},
                       {'slot': 'right', 'operation': 'apply', 'pose': pose([-8., 60., 84.6]), 'parameters': CUT}),
               {'slot': 'left', 'operation': 'advance', 'duration': 4 * tick},
               # A transit toward the cutter stops at the tool collision: the refused substep is rolled back.
               {'slot': 'left', 'operation': 'move', 'duration': .5, 'pose': pose([-8., 60., 90.])},
               op('deactivate'), {'slot': 'left', 'operation': 'advance', 'duration': 2.}]
    statuses = [engine.step(action)['status'] for action in episode]
    assert 'rejected' not in statuses and 'partial' in statuses
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == engine.state_id
    assert engine.replay(engine.actions).state_id == engine.state_id
    for e in (engine, restored):
        e.step({'slot': 'left', 'operation': 'advance', 'duration': .5})
    assert restored.state_id == engine.state_id


def test_an_idle_span_reaches_the_same_state_however_it_is_split():
    """Ten one-tick advances and one ten-tick advance give the same world (the persistent loop may run idle ticks
    one by one for display and record them coalesced)."""
    one, ten = prepared(3), prepared(3)
    tick = 1. / one.state[world_clock.FIELD]['rateHz']
    for _ in range(10):
        assert one.step({'slot': 'left', 'operation': 'advance', 'duration': tick})['status'] == 'accepted'
    assert ten.step({'slot': 'left', 'operation': 'advance', 'duration': 10 * tick})['status'] == 'accepted'
    assert one.state == ten.state


# --- Review fixes (December 11): integer ticks, one tick per quantum, receipts, durations, rest law ---------------

def bleeding_world(rate):
    """The world-clock fixture with its open wall ooze (20 mm3/s) under revision 3 at ``rate``, both hands placed."""
    from test_surgical_world_clock import act, scene
    engine = SurgicalEngine(scene())
    assert act(engine, 'configure', clockRevision=1)['status'] == 'accepted'
    assert act(engine, 'position', position={'preset': 'prone'})['status'] == 'accepted'
    assert act(engine, 'configure', steppingRevision=3, worldClockHz=rate)['status'] == 'accepted'
    for hand, x in (('left', 2.), ('right', 27.)):
        assert act(engine, 'exchange', hand=hand, instrument='dissector')['status'] == 'accepted'
        assert act(engine, 'place', hand=hand, pose=(x, 2., 2.))['status'] == 'accepted'
    return engine


def in_step(engine):
    world = engine.state[world_clock.FIELD]
    return engine.state['elapsedSeconds'] == world['originSeconds'] + world['ticks'] / world['rateHz']


@pytest.mark.parametrize('rate', [40, 1000])
def test_an_open_bleed_never_rests_over_a_long_idle_and_time_is_counted_in_ticks(rate):
    """20,000 idle ticks: every advance runs exactly its ticks, elapsed is the derived time of the tick count, and the
    open source adds its rate times the time (a float clock drifted into a zero-tick pass and a false rest here)."""
    engine = bleeding_world(rate)
    world = engine.state[world_clock.FIELD]
    ticks, added = world['ticks'], engine.state['fluidAddedMm3']
    per = world_clock.ADVANCE_MAX_SECONDS * rate
    total = 20000
    for span in [per] * (total // per) + [total % per]:
        result = engine.step({'slot': 'left', 'operation': 'advance', 'duration': span / rate})
        receipt = next(e for e in result['events'] if e['kind'] == 'world_advance')
        assert receipt['ticks'] == span and receipt['restTicks'] == 0 and not receipt['atRest']
        assert in_step(engine)
    assert engine.state[world_clock.FIELD]['ticks'] == ticks + total
    rate_mm3 = engine.state['sources'][0]['rateMm3PerSecond']
    assert engine.state['fluidAddedMm3'] - added == pytest.approx(rate_mm3 * total / rate, rel=1e-9)


def test_a_settled_world_rests_without_drift_then_wakes():
    """After the cut the coupon settles: rest is recorded only after a tick that ran, the frozen world equals the same
    world kept awake to within the declared rates, 20,000 resting ticks cost a count each, and an action wakes it."""
    engine = prepared(3, opened=True)
    for action in (op('deactivate'), op('withdraw', duration=.2), op('withdraw', slot='left', duration=.2)):
        assert engine.step(action)['status'] == 'accepted'
    law = engine.state[world_clock.FIELD]['restLaw']
    assert law == world_clock.REST_LAW
    for _ in range(80):
        receipt = next(e for e in engine.step({'slot': 'left', 'operation': 'advance', 'duration': .5})['events']
                       if e['kind'] == 'world_advance')
        if receipt['atRest']:
            break
    assert receipt['atRest'] and receipt['restTicks'] < receipt['ticks']
    frozen = engine.state
    awake = engine._transition_clone()
    awake.state[world_clock.FIELD].pop('rest')
    original = world_clock._rest
    try:
        world_clock._rest = lambda engine, before: ['forced']
        for _ in range(10):
            awake.step({'slot': 'left', 'operation': 'advance', 'duration': 1.})
    finally:
        world_clock._rest = original
    for name, rate in law['tolerancePerSecond'].items():
        if name in frozen:
            change = world_clock._max_change(frozen[name], awake.state[name], tuple(law['modelClocks'].get(name, ())))
            assert change is not None and change <= rate * 10. + 1e-12, name
    ticks = engine.state[world_clock.FIELD]['ticks']
    for _ in range(20000 // 1200 + 1):
        receipt = next(e for e in engine.step({'slot': 'left', 'operation': 'advance', 'duration': 30.})['events']
                       if e['kind'] == 'world_advance')
        assert receipt['restTicks'] == receipt['ticks'] == 1200 and in_step(engine)
    assert engine.state[world_clock.FIELD]['ticks'] == ticks + 1200 * (20000 // 1200 + 1)
    assert engine.step(op('inspect', slot='left'))['status'] == 'accepted' and in_step(engine)
    receipt = next(e for e in engine.step({'slot': 'left', 'operation': 'advance', 'duration': 1 / 40})['events']
                   if e['kind'] == 'world_advance')
    assert receipt['restTicks'] == 0


def test_the_rest_law_is_declared_in_the_state_as_rates():
    engine = coupon(3)
    world = engine.state[world_clock.FIELD]
    assert world['restLaw'] == world_clock.REST_LAW
    assert world['restLaw']['modelClocks']['bipolarThermalV1'] == ['elapsedSeconds']
    # A model clock is ignored, nested paths included; a real change is not.
    clocks = ('elapsedSeconds', 'interval', 'pending.interval')
    old = {'elapsedSeconds': 1., 'interval': 3, 'pending': {'interval': 3, 'amountsMm3': {'a': 1.}}, 'storageMm3': 2.}
    new = {'elapsedSeconds': 1.1, 'interval': 4, 'pending': {'interval': 4, 'amountsMm3': {'a': 1.}}, 'storageMm3': 2.}
    assert world_clock._max_change(old, new, clocks) == 0.
    assert world_clock._max_change(old, {**new, 'storageMm3': 2.5}, clocks) == .5
    assert world_clock.descriptor(engine)['rest']['tolerancePerSecond'] == world['restLaw']['tolerancePerSecond']


@pytest.mark.parametrize('force_narrow', [False, True], ids=['flight', 'narrow'])
def test_flight_and_narrow_reach_the_same_state_with_the_other_hand_holding(force_narrow, narrow_only):
    if force_narrow:
        narrow_only()
    engine = coupon(3)
    open_access(engine)
    for action in (op('exchange', instrument='brain_retractor'), op('place', 86.4), op('move', 84.6), op('hold', 84.4),
                   op('exchange', slot='left', instrument='irrigation'), op('place', slot='left', pose=pose(HELPER))):
        assert engine.step(action)['status'] == 'accepted', action
    assert 'right' in engine.state['holds']
    world_clock.reset_counters()
    assert engine.step(transit('many'))['status'] == 'accepted'
    counted = world_clock.counters()
    assert (counted['narrowSubsteps'] if force_narrow else counted['freeSubsteps']) >= 500
    test_flight_and_narrow_reach_the_same_state_with_the_other_hand_holding.states[force_narrow] = engine
    states = test_flight_and_narrow_reach_the_same_state_with_the_other_hand_holding.states
    if len(states) == 2:
        assert world(states[False]) == world(states[True])
        assert all(abs(x - y) < 1e-12 for x, y in zip(times(states[False]), times(states[True])))


test_flight_and_narrow_reach_the_same_state_with_the_other_hand_holding.states = {}


def test_flight_and_narrow_reach_the_same_state_with_the_other_hand_active(narrow_only):
    flight = prepared(3, opened=True)
    assert flight.step(transit('many'))['status'] == 'accepted'
    narrow_only()
    narrow = prepared(3, opened=True)
    world_clock.reset_counters()
    assert narrow.step(transit('many'))['status'] == 'accepted'
    assert world_clock.counters()['freeSubsteps'] == 0
    assert world(flight) == world(narrow)


def test_a_quantum_is_one_tick_when_a_control_stops_at_contact_even_at_its_first_substep():
    for controls in ([{'slot': 'left', 'operation': 'move', 'pose': pose([-8., 60., 90.])}],
                     [{'slot': 'left', 'operation': 'move', 'pose': pose([-8., 60., 90.])},
                      {'slot': 'right', 'operation': 'move', 'pose': pose([-8., 60., 70.])}]):
        engine = prepared(3)
        ticks = engine.state[world_clock.FIELD]['ticks']
        right = list(engine.state['slots']['right']['position'])
        result = engine.step(quantum(*controls))
        # The helper stops at the cutter's shaft; the cutter, now blocked by the helper, at its first substep.
        assert result['status'] == 'partial' and result['reason'].startswith('TOOL_COLLISION'), result.get('reason')
        assert engine.state[world_clock.FIELD]['ticks'] == ticks + 1 and in_step(engine)
        summary = next(e for e in result['events'] if e['kind'] == 'quantum')['controls']
        assert summary[0]['status'] == 'partial' and 0. < summary[0]['completedFraction'] < 1.
        if len(controls) == 2:
            assert summary[1] == {**summary[1], 'status': 'partial', 'completedFraction': 0.}
            assert engine.state['slots']['right']['position'] == right
        replay = engine.replay(engine.actions)
        assert replay.state_id == engine.state_id


def test_quantum_receipts_carry_each_injury_event_once():
    from test_surgical_world_clock import Q, act, scene
    from resectionlab.surgical_engine import SurgicalEngine as Engine
    counts = {}
    for mode in ('single action', 'quantum'):
        engine = Engine(scene(injury_mode=True))
        for operation, fields in (('configure', {'clockRevision': 1}), ('position', {'position': {'preset': 'prone'}}),
                                  ('configure', {'steppingRevision': 3})):
            assert act(engine, operation, **fields)['status'] == 'accepted'
        for hand, x in (('left', 2.), ('right', 27.)):
            assert act(engine, 'exchange', hand=hand, instrument='dissector')['status'] == 'accepted'
            assert act(engine, 'place', hand=hand, pose=(x, 2., 2.))['status'] == 'accepted'
        assert act(engine, 'move', pose=(14., 14., 2.), duration=.3)['status'] == 'accepted'
        before = len(engine.state['injuryV1']['events'])
        control = {'slot': 'left', 'operation': 'move', 'pose': {'position': [14., 7., 30.], 'quaternion': Q}}
        result = engine.step({'slot': 'left', 'operation': 'quantum', 'controls': [control]} if mode == 'quantum'
                             else {**control, 'duration': .1})
        new = [json.dumps(e, sort_keys=True) for e in engine.state['injuryV1']['events'][before:]]
        receipt = [json.dumps(e, sort_keys=True) for e in result['events']]
        assert new and all(receipt.count(e) == new.count(e) for e in set(new)), mode
        counts[mode] = len(new)
    assert counts['quantum'] > 0


def test_bad_durations_are_refused_and_recordings_stay_strict_json():
    engine = prepared(3)
    tick = 1. / engine.state[world_clock.FIELD]['rateHz']
    inspect = {'slot': 'left', 'operation': 'inspect'}
    for bad in (float('nan'), float('inf'), -tick, 0, '0.025', True, None):
        for action in ({'slot': 'left', 'operation': 'advance', 'duration': bad},
                       {'slot': 'left', 'operation': 'quantum', 'duration': bad, 'controls': [inspect]},
                       {'slot': 'left', 'operation': 'quantum', 'controls': [{**inspect, 'duration': bad}]},
                       {'slot': 'left', 'operation': 'quanta', 'duration': bad, 'controls': [[inspect]]}):
            assert engine.step(action)['status'] == 'rejected', (action, bad)
    assert engine.step({'slot': 'left', 'operation': 'advance', 'duration': 2 * tick})['status'] == 'accepted'
    json.dumps(engine.snapshot(), allow_nan=False)


def test_a_revision_2_upgrade_requires_withdrawn_instruments_and_drops_the_phase():
    engine = coupon(2)
    assert engine.step(op('inspect', slot='left', duration=.113))['status'] == 'accepted'
    world = engine.state[world_clock.FIELD]
    assert not in_step(engine)
    result = engine.step({'slot': 'left', 'operation': 'configure', 'duration': .1, 'steppingRevision': 3})
    assert result['status'] == 'accepted', result.get('reason')
    event = next(e for e in result['events'] if e.get('kind') == 'stepping_revision_enabled')
    assert event['continuedFrom'] == 2 and 0. <= event['droppedPhaseSeconds'] < 1 / 40
    assert in_step(engine) and engine.state[world_clock.FIELD]['restLaw'] == world_clock.REST_LAW
    inserted = coupon(2)
    for action in SETUP[:3]:
        assert inserted.step(action)['status'] == 'accepted'
    refused = inserted.step({'slot': 'left', 'operation': 'configure', 'duration': .1, 'steppingRevision': 3})
    assert refused['status'] == 'rejected' and 'WITHDRAW' in refused['reason']


# --- Second review (December 11): the end of an ordinary action, first-substep stops, quanta validation ---------

def test_an_action_ending_inside_a_tick_integrates_its_hand_once_over_the_rest_of_that_tick():
    """A 0.13 s apply at 40 Hz ends 0.2 tick into its last tick: the cutter dwells only for the remaining 0.8 tick, so
    the result equals a 0.15 s apply (before the fix it acted again as a stationary hand over the whole tick)."""
    runs = {}
    for duration in (.13, .15):
        engine = prepared(3, opened=True)
        assert engine.step(op('apply', 83.9, parameters=CUT, duration=duration))['status'] != 'rejected'
        runs[duration] = engine
    a, b = runs[.13].state['cusaV4'], runs[.15].state['cusaV4']
    for name in ('effectiveActivationSeconds', 'fluidAspiratedMm3', 'irrigationAddedMm3', 'inputCapacityMm3'):
        assert a[name] == pytest.approx(b[name], rel=1e-9, abs=1e-12), name
    assert runs[.13].state['fluidAddedMm3'] == pytest.approx(runs[.15].state['fluidAddedMm3'], rel=1e-9)
    assert in_step(runs[.13]) and runs[.13].state[world_clock.FIELD]['ticks'] == runs[.15].state[world_clock.FIELD]['ticks']


def test_an_end_within_the_boundary_epsilon_gets_no_extra_stationary_tick():
    """Ends 1e-9 to 1e-6 tick short of a boundary: the boundary tick runs once, as the owed tick."""
    ticks = {}
    for duration in (.15 - 5e-7 / 40, .15 - 1e-9 / 40, .15):
        engine = prepared(3, opened=True)
        assert engine.step(op('apply', 83.9, parameters=CUT, duration=duration))['status'] != 'rejected'
        ticks[duration] = (engine.state[world_clock.FIELD]['ticks'], engine.state['cusaV4']['effectiveActivationSeconds'])
    values = list(ticks.values())
    assert all(t == values[-1][0] for t, _ in values)
    assert all(abs(s - values[-1][1]) < 1e-6 for _, s in values)


def ready_for_stop():
    engine = prepared(3)
    assert engine.step({'slot': 'left', 'operation': 'move', 'duration': .5, 'pose': pose([-8., 60., 90.])})['status'] == 'partial'
    return engine


@pytest.mark.parametrize('control', [
    {'slot': 'right', 'operation': 'move', 'pose': pose([-4., 60., 84.6]), 'parameters': {'aspiration': .9}},
    {'slot': 'right', 'operation': 'withdraw'}], ids=['move-with-parameters', 'withdraw'])
def test_a_control_stopped_at_its_first_substep_changes_nothing_for_its_hand(control):
    """The standalone action is rejected with nothing changed; in a quantum the control changes nothing for its hand
    (its parameters and activation stay), the hand is stationary for the tick exactly as with no control, and the
    quantum still advances one tick and records the attempt."""
    standalone = ready_for_stop()
    assert standalone.step({**control, 'duration': .025})['status'] == 'rejected'
    stopped, idle = ready_for_stop(), ready_for_stop()
    slot = dict(stopped.state['slots']['right'])
    ticks = stopped.state[world_clock.FIELD]['ticks']
    result = stopped.step(quantum(control))
    summary = next(e for e in result['events'] if e['kind'] == 'quantum')['controls'][0]
    assert result['status'] == 'partial' and summary['completedFraction'] == 0. and summary['unchanged']
    assert any(e['kind'] == 'quantum_control_stopped' for e in result['events'])
    assert stopped.state['slots']['right'] == slot and stopped.state[world_clock.FIELD]['ticks'] == ticks + 1
    # The same tick with no control for that hand (an idle tick) reaches the same state.
    assert idle.step({'slot': 'left', 'operation': 'advance', 'duration': 1 / 40})['status'] == 'accepted'
    strip = lambda e: {k: v for k, v in e.state.items() if k != world_clock.FIELD}
    assert strip(stopped) == strip(idle)
    assert stopped.replay(stopped.actions).state_id == stopped.state_id


def test_an_uncommitted_tick_is_admitted_exactly_as_step_admits_it(monkeypatch):
    """One admission for ``step`` and ``tick_uncommitted``: a tick ``step`` refuses (here the procedure refusal of
    the transition) is refused uncommitted, with the engine unchanged; checks that need committed transitions refuse
    uncommitted ticks outright."""
    import resectionlab.surgical_procedure_policy as policy
    engine = prepared(3)
    tick = {'slot': 'left', 'operation': 'quantum', 'controls': [{'slot': 'left', 'operation': 'move',
                                                                  'pose': pose([12., 61., 90.])}]}
    original = policy.procedure_action_rejection

    def refuse(engine, action, check=None):
        if action.get('operation') == 'quantum':
            return {'status': 'rejected', 'reason': 'GENERATED_REFUSAL', 'events': []}
        return original(engine, action, check=check)
    monkeypatch.setattr(policy, 'procedure_action_rejection', refuse)
    assert engine.step(tick)['reason'] == 'GENERATED_REFUSAL'
    before = engine.state_id
    assert engine.tick_uncommitted(tick)['reason'] == 'GENERATED_REFUSAL' and engine.state_id == before
    monkeypatch.setattr(policy, 'procedure_action_rejection', original)
    accepted = engine.tick_uncommitted(tick)
    assert accepted['status'] == 'accepted' and len(engine.actions) == len(engine.history)
    engine.state['closureReadinessV1'] = {}
    with pytest.raises(ValueError, match='UNCOMMITTED_TICKS_UNSUPPORTED_UNDER_CLOSURE_READINESS'):
        engine.tick_uncommitted(tick)


def test_quanta_validate_each_control_against_the_state_of_its_own_tick():
    """Scissors activated in the first tick of a run and moving through a vessel wall in the second: the second
    control carries the breach revision (valid only once the scissors are active), and the run replays."""
    from test_surgical_vessel_lumen import fixture, public_side_stroke
    from resectionlab.surgical_episode_loop import EpisodeLoop

    def build():
        engine, _, _ = fixture()
        for action in ({'operation': 'configure', 'clockRevision': 1},
                       {'operation': 'configure', 'steppingRevision': 3, 'worldClockHz': 20}):
            assert engine.step({'slot': 'left', 'duration': .1, **action})['status'] == 'accepted'
        stroke, _ = public_side_stroke(engine)   # scissors placed above, not active
        return engine, stroke
    engine, stroke = build()
    start = len(engine.actions)
    ticks = [[{'slot': 'right', 'operation': 'activate', 'parameters': stroke['parameters']}],
             [{'slot': 'right', 'operation': 'move', 'pose': stroke['pose'], 'parameters': stroke['parameters']}]]
    loop = EpisodeLoop(engine)
    for controls in ticks:
        loop._cut = False
        result = engine.tick_uncommitted({'slot': 'right', 'operation': 'quantum', 'controls': controls})
        assert result['status'] != 'rejected', result.get('reason')
        loop._run.append((result['action']['controls'], result))
        loop._run_kind = 'quanta'
    recorded = loop._run[1][0][0]
    assert recorded.get('vesselLumenBreachRevision') == 1
    loop.close()
    assert engine.actions[start]['operation'] == 'quanta'
    assert any(e['kind'] == 'vessel_lumen_lateral_breach' for e in engine.history[start]['events'])
    replay, _ = build()
    assert replay.step(engine.actions[start])['stateId'] == engine.history[start]['stateAfter']
