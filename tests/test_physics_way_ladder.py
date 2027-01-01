"""W3: the Bring's ladder proposes on the undeformed grid and the native way query (``physics_clearance.NativeWay``) decides on the tissue as it is now. Fake native answers."""
import numpy as np

from test_physics_surface_bring import UP, Q0, Lattice, _choose, _flat, _slot_world, _world
from resectionlab import physics_clearance as pc


def answer(clear=True, kind=None, label=1, name='', at=10., gap=None):
    return {'status': 'ok', 'clear': clear, 'blockKind': kind, 'label': label, 'name': name, 'blockedAtMm': at, 'minGapMm': gap, 'ms': 1.}


def test_exchange_rechecks_the_whole_shortened_way_without_any_penetration_allowance():
    chosen = dict(axis=[0., 0., -1.], site=[0., 0., 0.], boreBackMm=1.)
    ends = []

    def sweep(slot, start, axis, q, length, step, margin, block, touch, yields, deformed):
        assert slot == 'left' and block == touch == 0 and not yields and deformed
        assert np.allclose(pc.shaft_axis(q), axis) and length == pc.SWEEP_BACK_MM
        ends.append((start + axis * length)[2])
        return answer(True) if len(ends) > 1 else answer(False, 'soft', at=length - 1.)

    assert pc.exchange_standoff(sweep, 'left', chosen, Q0) == 1.5
    assert ends == [5., 6.5]
    assert pc.exchange_standoff(sweep, 'left', chosen, Q0) == 0.
    for kind, at in [('tool', 89.), ('stiff', 89.), ('soft', 80.), ('soft', 89.)]:
        assert pc.exchange_standoff(lambda *args: answer(False, kind, at=at), 'left', chosen, Q0) is None


def test_a_tool_is_set_down_nearer_only_over_a_way_the_strict_sweep_finds_open():
    chosen = dict(axis=[0., 0., -1.], site=[0., 0., 0.])

    def meets(at, status='ok'):
        def sweep(slot, start, axis, q, length, step, margin, block, touch, yields, deformed):
            assert slot == 'right' and block == touch == 0 and not yields and deformed and margin == pc.CLEARANCE_MARGIN_MM
            assert np.allclose(start, [0., 0., 4. + pc.START_FAR_MM]) and length == pc.START_FAR_MM and np.allclose(pc.shaft_axis(q), axis)
            return {**(answer(True) if at is None else answer(False, 'soft', at=at)), 'status': status}
        return pc.open_start(sweep, 'right', chosen, Q0, 4.)

    assert meets(None) == 0.
    assert meets(20.) == 10. + pc.START_KEEP_MM, 'what is met keeps its distance: only open way is left out'
    # met early: nothing may be left out, and the usual start keeps its own answer
    assert meets(0.) is None and meets(pc.START_KEEP_MM) is None and meets(None, 'refused') is None


def test_a_way_the_undeformed_grid_calls_clear_is_confirmed_by_the_tissue_as_it_is_now_and_rejected_when_that_blocks_it():
    geometry = _flat()
    scene, world = _world(geometry)
    plain = pc.choose_surface(scene, geometry, world, 'right', np.array([0., 0., 0.]), UP, Q0)[0]
    asked = []

    def blocks_the_first(start, axis, quaternion, length, yields):
        asked.append(np.asarray(axis, float))
        return answer(False, 'soft', label=1, at=length - 2.) if len(asked) == 1 else answer(True, gap=9.)
    native = pc.NativeWay(blocks_the_first)
    chosen, tried, why = pc.choose_surface(scene, geometry, world, 'right', np.array([0., 0., 0.]), UP, Q0, native_way=native)
    assert why is None and native.rejected == 1 and native.confirmed >= 1
    # the first rung (the surface normal) was rejected by the native sweep and the next one chosen; the card names what it met
    assert not np.allclose(chosen['axis'], plain['axis']) and tried[0]['blocker'] == 'Scalp skin' and tried[0]['deformed'] is True and tried[0]['blockerClass'] == 'soft'
    assert tried[0]['at'] == 2.
    assert native.sweeps == len(asked) and native.budget == pc.NativeWay.MAX_SWEEPS - len(asked)


def test_a_way_the_undeformed_grid_blocks_only_by_soft_material_is_offered_when_the_tissue_now_leaves_it_open():
    scene, geometry, world = _slot_world(7)
    asked = []

    def open_now(start, axis, quaternion, length, yields):
        asked.append((np.asarray(axis, float), yields))
        return answer(True, gap=5.)
    # no native sweep: a strict Bring finds no way (the walls are soft, a tool change is refused); with it the way along the slot is offered, strict, pressing nothing
    chosen, tried, why = pc.choose_surface(scene, geometry, world, 'right', np.array([0., 0., -9.8]), UP, Q0, press=False)
    assert chosen is None and why.code == 'SURFACE_BLOCKED'
    native = pc.NativeWay(open_now)
    chosen, tried, why = pc.choose_surface(scene, geometry, world, 'right', np.array([0., 0., -9.8]), UP, Q0, press=False, native_way=native)
    assert why is None and native.opened >= 1 and not chosen.get('yields') and float(np.dot(chosen['axis'], -UP)) > .9
    assert all(yields is False for _, yields in asked)


def test_the_native_sweeps_of_a_question_are_bounded_and_a_failed_sweep_leaves_the_undeformed_answer():
    geometry = _flat()
    scene, world = _world(geometry)
    native = pc.NativeWay(lambda *a: answer(False, 'stiff', label=4, at=1.), budget=2)
    chosen, tried, why = pc.choose_surface(scene, geometry, world, 'right', np.array([0., 0., 0.]), UP, Q0, native_way=native)
    assert native.sweeps == 2 and native.budget == 0
    assert sum(1 for t in tried if t.get('deformed')) == 2 and chosen is not None        # past the budget the undeformed grid's answer stands
    broken = pc.NativeWay(lambda *a: (_ for _ in ()).throw(RuntimeError('runner stopping')))
    chosen2, tried2, why2 = pc.choose_surface(scene, geometry, world, 'right', np.array([0., 0., 0.]), UP, Q0, native_way=broken)
    assert chosen2 is not None and not any(t.get('deformed') for t in tried2)


def test_a_blocked_bring_tells_where_the_tool_would_stop_coming_in_not_where_the_obstacle_ends():
    # a 6 mm bone cap just above the stand-off: the grid search meets it at the stand-off itself, the tool coming in 6 mm earlier
    cap = Lattice(lambda p: np.where((p[:, 2] <= -10.) & (p[:, 2] > -10.5), 6, np.where((p[:, 2] <= 0.) & (p[:, 2] > -6.), 4, 0)))
    scene, world = _world(cap)
    asked = []

    def coming_in(start, axis, quaternion, length, yields):
        asked.append((np.asarray(start), np.asarray(axis)))
        return answer(False, 'stiff', label=4, at=length - 6.)
    chosen, tried, why = pc.choose_surface(scene, cap, world, 'right', np.array([0., 0., -10.2]), UP, Q0, native_way=pc.NativeWay(coming_in, budget=0))
    assert chosen is None and why.code == 'SURFACE_BLOCKED' and tried[0]['at'] == 0. and why.told == {'straightStopMm': 6.}
    assert '; straight in, Skull cortical bone would stop it 6 mm short of the stand-off; in the way: Skull cortical bone (' in why
    start, axis = asked[-1]
    assert np.allclose(axis, [0., 0., -1.]) and np.allclose(start + axis * pc.SWEEP_BACK_MM, np.array(tried[0]['site']) - axis * pc.STANDOFF_MM)


def test_prefer_a_surface_approach_clear_of_stiff_tissue_then_the_smallest_tilt(monkeypatch):
    geometry = _flat()
    scene, world = _world(geometry)

    def choose(depths):
        def sweep(_start, axis, *_):
            depth = depths[0 if np.allclose(axis, -UP) else 1]
            return dict(answer(), maxStiffMm=depth, maxSoftMm=.6)

        return pc.choose_surface(scene, geometry, world, 'right', np.zeros(3), UP, Q0, native_way=pc.NativeWay(sweep))

    chosen, tried, why = choose((.49, .04))
    assert why is None and tried[0]['clear'] and tried[0]['maxStiffMm'] == .49
    assert chosen['tiltDeg'] > 0 and len(tried) > 1
    assert np.allclose(chosen['site'], tried[0]['site'])
    assert choose((.05, .01))[0]['tiltDeg'] == 0.
    # Every way grazes. The old tolerance remains available.
    assert choose((.49, .1))[0]['tiltDeg'] == 0.
    monkeypatch.setattr(pc.reference_paths, 'use_reference', lambda name: name == 'bring-lean-first')
    assert choose((.49, .04))[0]['tiltDeg'] == 0.


def test_bring_deadline_refuses_even_a_late_clear_answer_and_never_issues_the_next_sweep(monkeypatch):
    geometry = _flat()
    scene, world = _world(geometry)
    now = [0.]
    monkeypatch.setattr(pc.time, 'monotonic', lambda: now[0])

    def slow(*args):
        now[0] += pc.BRING_BUDGET_S + .1
        return answer(True)

    native = pc.NativeWay(slow)
    result = pc.bounded_bring(lambda: pc.choose_surface(scene, geometry, world, 'right', np.zeros(3), UP, Q0,
                                                        native_way=native), lambda: False)
    assert result['status'] == 'refused' and result['code'] == 'BRING_TIMEOUT'
    assert native.sweeps == 1
    assert pc.bounded_bring(lambda: answer(True), lambda: False)['clear']


def test_own_hand_interrupts_an_unfinished_bring_but_the_other_hand_does_not():
    from resectionlab.physics_episode import NativeEpisodeRunner

    owner = NativeEpisodeRunner('two-hands')
    interrupted = owner.bring_interrupted('right')

    def search():
        owner.post('cancelGoal', slot='left')
        pc.check_bring()
        owner.post('cancelGoal', slot='right')
        pc.check_bring()
        raise AssertionError('continued a cancelled search')

    assert pc.bounded_bring(search, interrupted)['code'] == 'BRING_CANCELLED'
    assert owner._hand_inputs == {'left': 1, 'right': 1}
    assert pc.bounded_bring(lambda: answer(True), owner.bring_interrupted('right'))['clear']


def test_approaches_without_a_facing_axis_return_a_named_refusal(monkeypatch):
    geometry = _flat()
    scene, world = _world(geometry)
    monkeypatch.setattr(pc, 'surface_axes', lambda *args: iter(()))
    chosen, tried, reason = pc.choose_surface(scene, geometry, world, 'right', np.zeros(3), UP, Q0)
    assert chosen is None and tried == [] and reason.code == 'NO_FACING_WAY'


def test_bring_never_restores_a_waiting_view_after_interrupt_or_pause_resume():
    from resectionlab.physics_episode import NativeEpisodeRunner

    owner = NativeEpisodeRunner('pause-resume')
    interrupted = owner.bring_interrupted('left')

    class BusyView:
        def acquire(self, timeout):
            owner.post('pauseEpisode')
            owner.post('resumeEpisode')
            return False

    def waiting():
        with pc.bring_view(BusyView()):
            raise AssertionError('a stale search restored the world')

    assert pc.bounded_bring(waiting, interrupted)['code'] == 'BRING_CANCELLED'
    assert pc.bounded_bring(lambda: answer(True), owner.bring_interrupted('left'))['clear']


def test_bring_back_to_bore_tries_its_previous_axis_at_the_same_site_only_if_clear(monkeypatch):
    from test_physics_surface_bring import Lattice

    geometry = Lattice(lambda p: np.where(p[:, 2] <= 0., 4, 0))
    axis = pc._unit([-.45, .05, -1.])
    roll = pc.quaternion_about(axis).tolist()
    floor = axis * 2.
    point = floor + [1., 0., 0.]

    def bore(p):
        return (np.linalg.norm(np.cross(p, axis), axis=1) < 2.) & (p[:, 2] > floor[2])

    def ask(empty=bore, position=floor, blocked=False, graze=False):
        scene, world = _world(geometry, empty=empty)
        hands = world.hands()
        hands[0].update(position=list(position), quaternion=roll)
        world.hands = lambda: hands

        def sweep(start, direction, *args):
            nonlocal graze
            if graze and np.allclose(direction, axis):
                graze = False
                return dict(answer(), maxStiffMm=.22)
            return answer(False, 'stiff') if blocked and np.allclose(direction, axis) else answer()

        return pc.choose_surface(scene, geometry, world, 'right', point, UP, roll, native_way=pc.NativeWay(sweep))

    chosen, tried, why = ask()
    assert why is None and chosen['rule'] == 'previous bore axis'
    assert np.allclose(chosen['axis'], axis) and len(tried) == 1
    assert chosen['tiltDeg'] > 1.
    farther, probes, why = ask(graze=True)
    assert why is None and len(probes) == 2 and np.allclose(farther['axis'], axis)
    assert farther['boreBackMm'] == .5 and np.allclose(chosen['site'], farther['site'])
    from resectionlab import desktop_bridge
    reply = desktop_bridge._surface_working_site(lambda *args, **kwargs: dict(farther, status='site', clearance={}),
                                                 np.asarray(point), UP, {'slot': 'right'}, {})
    assert reply['standoffMm'] == 4.5 and np.allclose(reply['standoffRasMm'], np.array(chosen['site']) - 4.5 * axis)
    blocked, attempts, why = ask(blocked=True)
    assert attempts[0]['rule'] == chosen['rule'] and not attempts[0]['clear']
    assert why is None and not np.allclose(blocked['axis'], axis)
    assert np.allclose(blocked['site'], chosen['site'])
    assert ask(position=floor + [10., 0., 0.])[0]['rule'] != chosen['rule']
    assert ask(empty=None)[0]['rule'] != chosen['rule']
    monkeypatch.setattr(pc.reference_paths, 'use_reference', lambda name: name == 'bring-normal-first')
    old = ask()[0]
    assert old['rule'] != chosen['rule'] and np.allclose(old['site'], chosen['site'])


def test_opening_axis_comes_from_grid_after_exchange_not_the_new_shaft(monkeypatch):
    from test_physics_surface_bring import Lattice
    geometry = Lattice(lambda p: np.where(p[:, 2] <= 0., 4, 0))
    geometry.regions = [dict(id=4, name='Skull cortical bone', material='bone')]
    axis = pc._unit([.17, -.09, -1.])
    lateral = pc._unit(np.cross(axis, [0., 1., 0.]))
    floor = 2.75 * axis

    def bore(p):
        return (np.linalg.norm(np.cross(p, axis), axis=1) < 2.) & ((p - floor) @ axis < 0.)

    scene, world = _world(geometry, empty=bore)
    grid = world.grid
    grid.rest_mask = lambda cells: np.full(len(cells), 2**64 - 1, np.uint64)

    def masks(cells):
        samples, row = pc._sample_points(geometry, cells, grid.rest_mask(cells))
        bits = ~grid.empty(samples).reshape(-1, 64)
        return np.sum(bits.astype(np.uint64) << np.arange(64, dtype=np.uint64), axis=1, dtype=np.uint64)

    grid.mask = masks
    hands = world.hands()
    hands[0].update(position=[20., 20., 30.], quaternion=Q0)
    world.hands = lambda: hands
    point = floor + 1.65 * lateral
    def ask(blocked=False):
        def sweep(start, direction, *args):
            return answer(False, 'stiff', label=4) if blocked and direction @ axis > .9999 else answer()
        return pc.choose_surface(scene, geometry, world, 'right', point, UP, Q0, native_way=pc.NativeWay(sweep))
    chosen, tried, why = ask()
    assert why is None and tried[0]['rule'] == 'opening axis'
    assert chosen['bore']['followed'] and chosen['axis'] @ axis > .9999
    assert 1.3 < chosen['bore']['offsetMm'] < 1.9
    blocked, attempts, why = ask(True)
    assert not attempts[0]['clear'] and not blocked['bore']['followed']
    assert np.allclose(blocked['site'], chosen['site'])
    for sign in [-1, 1]:
        fit = pc._cut_bore(geometry, world, floor + sign * lateral * 1.65, UP, UP)
        assert fit is not None and fit[0] @ axis > .9999
    # An uncut ridge between two separate openings and a shallow plane are not returns.
    assert pc._cut_bore(geometry, world, floor + 3.2 * lateral, UP, UP) is None
    grid.empty = lambda p: bore(p) & (np.abs(p @ lateral) > .35)
    assert pc._cut_bore(geometry, world, floor, UP, UP) is None
    grid.empty = lambda p: np.zeros(len(p), bool)
    assert pc._cut_bore(geometry, world, floor, UP, UP) is None
    grid.empty = bore
    monkeypatch.setattr(pc.reference_paths, 'use_reference', lambda name: name == 'bring-bore-centre')
    old = ask()[0]
    assert 'bore' not in old and np.allclose(old['site'], chosen['site'])
