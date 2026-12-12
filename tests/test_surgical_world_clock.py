"""Stepping revision 2 (surgical_world_clock): two clocks and broad-phase free flight.

Generated fixtures only; no acquired anatomy. The revision is opt-in: without
the declaration nothing changes (the recorded-id benchmarks cover that on the
real operation).
"""
import json

import numpy as np
import pytest

from resectionlab import surgical_injury as injury
from resectionlab import surgical_world_clock as world_clock
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile
from resectionlab.surgical_scene import SurgicalScene

SHAPE = (30, 30, 40)
Q = [0., 0., 0., 1.]


def cell(i, j, k):
    return int(np.ravel_multi_index((i, j, k), SHAPE))


BLOCKED = [cell(14, 20, k) for k in range(10, 14)]


def scene(*, injury_mode=False, rate=20., blocked=False):
    labels = np.zeros(SHAPE, np.uint16)
    labels[5:25, 5:25, 20:34] = 1
    labels[10:20, 10:20, 20:27] = 0  # an open cavity facing -z
    if blocked:
        labels.ravel()[BLOCKED] = 1
    properties = {'tissuePhysicsV2': default_profile(),
                  'bleedingSources': [{'id': 'generated-wall-ooze', 'cell': cell(14, 14, 26), 'rateMm3PerSecond': rate}]}
    if injury_mode:
        properties[injury.PROPERTY] = injury.default_profile(shared_clock=True)
    return SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'generated tissue', 'material': 'soft_tissue'}],
                         {'kind': 'generated world-clock fixture; no acquired anatomy'}, properties)


def act(engine, operation, *, hand='left', pose=None, path=None, duration=.1, **fields):
    action = {'slot': hand, 'operation': operation, 'duration': duration, **fields}
    if pose is not None:
        action['pose'] = {'position': list(map(float, pose)), 'quaternion': Q}
    if path is not None:
        action['path'] = [{'position': list(map(float, point)), 'quaternion': Q} for point in path]
    return engine.step(action)


def prepared(*, revision=2, rate=None, injury_mode=False, blocked=False):
    engine = SurgicalEngine(scene(injury_mode=injury_mode, blocked=blocked))
    assert act(engine, 'configure', clockRevision=1)['status'] == 'accepted'
    assert act(engine, 'position', position={'preset': 'prone'})['status'] == 'accepted'
    if revision == 2:
        if rate is None:
            assert act(engine, 'configure', steppingRevision=2)['status'] == 'accepted'
        else:
            world_clock.configure(engine, rate)
    for hand, x in (('left', 2.), ('right', 27.)):
        assert act(engine, 'exchange', hand=hand, instrument='dissector')['status'] == 'accepted'
        assert act(engine, 'place', hand=hand, pose=(x, 2., 2.))['status'] == 'accepted'
    # Let the source fill the cavity floor a little before the comparisons.
    assert act(engine, 'inspect', duration=1.)['status'] == 'accepted'
    return engine


@pytest.fixture
def narrow_only(monkeypatch):
    def force():
        monkeypatch.setattr(world_clock, '_flight_allowed', lambda *args: False)
    return force


def fields(engine):
    s = engine.state
    return {'fluid': s['fluid'], 'debris': s['debris'], 'sources': s['sources'], 'deformation': s.get('deformation'),
            'ticks': s[world_clock.FIELD]['ticks'] if world_clock.FIELD in s else None,
            'added': s['fluidAddedMm3'], 'escaped': s['fluidEscapedMm3']}


def conserved(engine):
    s = engine.state
    held = sum(s['fluid'].values()) + s['fluidEscapedMm3'] + s['fluidRemovedMm3']
    held += sum(source.get('reservoirMm3', 0.) for source in s['sources'])
    return held, s['fluidAddedMm3']


def test_declaration_is_validated_and_opt_in():
    legacy = prepared(revision=1)
    assert world_clock.FIELD not in legacy.state
    engine = SurgicalEngine(scene())

    def refused(code, operation='configure', **fields):
        result = act(engine, operation, **fields)
        assert result['status'] == 'rejected' and result['reason'] == code
    refused('STEPPING_REVISION_2_REQUIRES_SHARED_PHYSICAL_CLOCK', steppingRevision=2)
    assert act(engine, 'configure', clockRevision=1)['status'] == 'accepted'
    for bad in (1, 4, '2', 2., 3.):
        refused('INVALID_STEPPING_REVISION', steppingRevision=bad)
    refused('INVALID_STEPPING_REVISION', 'inspect', steppingRevision=2)
    result = act(engine, 'configure', steppingRevision=2)
    assert result['events'][-1] == {'kind': 'stepping_revision_enabled', 'revision': 2, 'worldRateHz': world_clock.RATE_HZ}
    refused('STEPPING_REVISION_ALREADY_DECLARED', steppingRevision=2)
    # The declaration is ordinary replayed state: snapshot, restore and continue.
    act(engine, 'place', pose=(2., 2., 2.))
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    for e in (engine, restored):
        act(e, 'move', pose=(2., 28., 2.), duration=.7)
    assert restored.state_id == engine.state_id


def deliver(engine, substeps):
    """The same 0.4 simulated seconds through 4, 40 or 1,200 free-space substeps."""
    if substeps == 4:
        result = act(engine, 'inspect', duration=.4)
    elif substeps == 40:
        result = act(engine, 'move', pose=(2., 15.33, 2.), duration=.4)
    else:
        result = act(engine, 'move', path=[(2., 102., 2.), (2., 2., 2.), (2., 102., 2.), (2., 2., 2.)], duration=.4)
    assert result['status'] == 'accepted'
    return result


@pytest.mark.parametrize('force_narrow', [False, True])
def test_world_evolution_depends_on_simulated_time_not_substep_count(force_narrow, narrow_only):
    if force_narrow:
        narrow_only()
    base = prepared()
    states = []
    for substeps in (4, 40, 1200):
        engine = base.clone()
        before = engine.state['elapsedSeconds']
        deliver(engine, substeps)
        assert engine.state['elapsedSeconds'] - before == pytest.approx(.4, abs=1e-12)
        held, added = conserved(engine)
        assert held == pytest.approx(added, abs=1e-9)
        states.append(fields(engine))
    assert states[0]['ticks'] - base.state[world_clock.FIELD]['ticks'] == 4
    assert states[0] == states[1] == states[2]


def test_revision_1_field_state_depends_on_the_substep_count():
    """The reason for revision 2: the same 0.4 s evolves the fields differently."""
    base = prepared(revision=1)
    states = []
    for substeps in (4, 1200):
        engine = base.clone()
        deliver(engine, substeps)
        states.append(engine.state['fluid'])
    assert states[0] != states[1]


def test_free_flight_counts_and_is_deterministic():
    base = prepared()
    first, second = base.clone(), base.clone()
    world_clock.reset_counters()
    deliver(first, 1200)
    counters = world_clock.counters()
    assert counters['freeSubsteps'] >= 1200 and counters['narrowSubsteps'] == 0
    deliver(second, 1200)
    assert first.state_id == second.state_id


def world_distance(a, b):
    keys = set(a) | set(b)
    return sum(abs(a.get(k, 0.) - b.get(k, 0.)) for k in keys)


def test_field_laws_converge_in_the_world_rate():
    """A slug of liquid released on the cavity's upper wall, followed for 0.6 s at five world rates."""
    finals = {}
    for rate in (10, 20, 40, 80, 160):
        engine = prepared(rate=rate)
        for i in range(11, 19):
            for k in range(21, 27):
                engine.state['fluid'][str(cell(i, 10, k))] = 1.5
                engine.state['fluidAddedMm3'] += 1.5
        act(engine, 'inspect', duration=.6)
        held, added = conserved(engine)
        assert held == pytest.approx(added, abs=1e-9)
        finals[rate] = engine.state['fluid']
    errors = [world_distance(finals[rate], finals[160]) for rate in (10, 20, 40, 80)]
    total = sum(finals[160].values())
    print('world-rate L1 error / total vs 160 Hz:', [round(e / total, 5) for e in errors])
    # First-order (explicit) relaxation: the error falls with the period.
    assert errors[0] > errors[1] > errors[2] > errors[3]
    # The declared 10 Hz (revision 1's own rate for stationary actions) keeps the
    # transient within 15 percent of the 160 Hz result (measured 13.7).
    assert errors[0] / total < .15


def stop_comparison(make, act_on, narrow_only):
    flight = make()
    flight_result = act_on(flight)
    narrow_only()
    narrow = make()
    narrow_result = act_on(narrow)
    assert flight_result == narrow_result
    assert flight.state_id == narrow.state_id
    return flight_result, flight


def test_tissue_in_the_path_stops_free_flight_exactly_where_the_narrow_phase_does(narrow_only):
    path = [(14., 14., 2.), (14., 7., 30.)]  # down into the block's wall beside the cavity
    result, engine = stop_comparison(prepared, lambda e: act(e, 'move', path=path, duration=1.), narrow_only)
    assert result['status'] == 'partial' and result['reason'].startswith('RETAINED_TISSUE_COLLISION')
    assert 0 < result['completedFraction'] < 1


def test_injury_mode_admission_matches_the_narrow_phase(narrow_only):
    path = [(14., 14., 2.), (14., 7., 30.)]
    result, engine = stop_comparison(lambda: prepared(injury_mode=True),
                                     lambda e: act(e, 'move', path=path, duration=1.), narrow_only)
    assert engine.state['injuryV1']['events']


def test_the_other_tool_in_the_path_stops_free_flight_exactly(narrow_only):
    result, _ = stop_comparison(prepared, lambda e: act(e, 'move', pose=(27., 2., 2.), duration=.5), narrow_only)
    assert (result['reason'] or '').startswith('TOOL_COLLISION')


def test_tissue_moving_into_the_path_at_a_world_tick_is_found(narrow_only, monkeypatch):
    original = world_clock.world_tick
    arrival = [None]

    def make():
        engine = prepared(blocked=True)
        # Absent (removed) material that a later world tick brings into the free path.
        engine.state['removed'] = sorted(engine.state['removed'] + BLOCKED)
        return engine

    def tick(engine, key):
        events = original(engine, key)
        if engine.state[world_clock.FIELD]['ticks'] == arrival[0]:
            engine.state['removed'] = [c for c in engine.state['removed'] if c not in BLOCKED]
        return events

    def run(engine):
        arrival[0] = engine.state[world_clock.FIELD]['ticks'] + 3
        return act(engine, 'move', path=[(14., 2., 12.), (14., 28., 12.)], duration=1.)
    monkeypatch.setattr(world_clock, 'world_tick', tick)
    result, engine = stop_comparison(make, run, narrow_only)
    assert result['status'] == 'partial'
    assert engine.state['slots']['left']['position'][1] < 20.


def test_rest_snapshot_keeps_deepcopy_types_aliases_and_values(monkeypatch):
    import copy

    from resectionlab import reference_paths

    class Copied:
        def __init__(self, value):
            self.value = value

        def __deepcopy__(self, memo):
            return type(self)(self.value)

    engine = prepared(revision=1)
    assert act(engine, 'configure', steppingRevision=3)['status'] == 'accepted'
    shared = [np.float64(.25), float('nan'), -0., -(2 ** 95)]
    model = {'z': shared, 'a': shared, 'tuple': (shared, Copied('custom copy'))}
    engine.state['fluid'] = model
    default = world_clock._rest_snapshot(engine)
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == 'rest-snapshot-deepcopy')
    reference = world_clock._rest_snapshot(engine)

    for snapshot in (default, reference):
        row = snapshot['models']['fluid']
        assert list(row) == list(model)
        assert row['z'] is row['a'] is row['tuple'][0] and row['z'] is not shared
        assert type(row['z'][0]) is np.float64 and row['z'][0] == .25
        assert row['z'][1] is shared[1] and np.signbit(row['z'][2]) and row['z'][3] == shared[3]
        assert row['tuple'][1].value == 'custom copy' and row['tuple'][1] is not model['tuple'][1]
        assert copy.deepcopy(row['z']) == row['z']
    assert default['digest'] == reference['digest']
