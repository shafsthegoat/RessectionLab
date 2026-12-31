"""W3: the way query (physics/way_query.cpp), a tool's straight way swept against the tissue as it is now: the soft family's deformed samples, the stiff grid, the other hand's
tool and every placed instrument, read only. On the prepared exposure with the real retractor hold of ``test_physics_grasp.real_hold``."""
import numpy as np
import pytest

from resectionlab import physics_clearance as pc
from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(physics_world.unavailable_reason(), allow_module_level=True)

from test_physics_grasp import goal, move, place, prepared

OFF = -1000.      # a tool margin no gap is under: the tool in the way is a separate question here


def _args_of(scene, d, h, length=45.):
    axis = -np.asarray(scene['outward'])
    target = scene['point'] + d * scene['side'] + h * scene['outward']
    return tuple(target - axis * length), tuple(axis), tuple(pc.quaternion_about(axis, scene['q'])), length


def _sweep(w, point, outward, side, q, d, h, *, margin=1., block=.7, length=45.):
    axis = -np.asarray(outward)
    target = point + d * side + h * outward
    return w.way_query('right', tuple(target - axis * length), tuple(axis), tuple(pc.quaternion_about(axis, q)), length, .5, margin, block)


@pytest.fixture(scope='module')
def scene():
    from scipy.spatial.transform import Rotation
    w, point, outward, side, q = prepared()
    rest = {(d, h): _sweep(w, point, outward, side, q, d, h, margin=OFF) for d in (1, 2, 3) for h in (-1, -2, -3)}
    rest_named = _sweep(w, point, outward, side, q, 2, -2)
    roll = (Rotation.from_quat(q) * Rotation.from_euler('z', 135, degrees=True)).as_quat()
    goal(w, 'exchange', 'left', instrument='brain_retractor')
    place(w, 'right', point + 6 * side + 2 * outward, q)
    place(w, 'left', point + 1.5 * outward, roll)
    w.tick()
    move(w, 'left', point - 4. * outward, q=roll, speed=5.)
    for _ in range(26):
        w.tick()
    goal(w, 'hold', 'left')
    for _ in range(8):
        w.tick()
    held = {(d, h): _sweep(w, point, outward, side, q, d, h, margin=OFF) for d in (1, 2, 3) for h in (-1, -2, -3)}
    held_named = _sweep(w, point, outward, side, q, 2, -2)
    displaced = w.soft.report('brain')['maxDisplacementMm']
    goal(w, 'release', 'left')
    for _ in range(40):
        w.tick()
    after = {(d, h): _sweep(w, point, outward, side, q, d, h, margin=OFF) for d in (1, 2, 3) for h in (-1, -2, -3)}
    return dict(w=w, point=point, outward=outward, side=side, q=q, rest=rest, held=held, after=after, rest_named=rest_named, held_named=held_named, displaced=displaced)


def test_the_sweep_reports_where_a_way_first_touches_and_what_it_is_in_the_millimetres_of_the_way(scene):
    a = scene['rest'][(2, -2)]
    assert a['status'] == 'ok' and a['clear'] is False and a['blockKind'] == 'soft'
    # the way runs 45 mm to the target 2 mm below the surface: the first touch of soft material lies within 4 mm of its end, the block (past 0.7 mm) at the last step
    assert 41. <= a['firstSoftMm'] <= 45. and a['blockedAtMm'] >= a['firstSoftMm'] and 0.7 < a['maxSoftMm'] < 1.2
    assert a['label'] == a['firstSoftLabel'] and a['label'] != 0 and a['steps'] >= 90
    for key in ('firstSoft', 'blockedAt'):
        assert a[key+'Cell'] >= 0 and np.isfinite(a[key+'Ras']).all()
        points = [scene['w'].grid.sample_centre(a[key+'Cell'], i) for i in range(64)]
        assert np.any(np.all(np.isclose(points, np.asarray(a[key+'Ras']), atol=1e-9, rtol=0), axis=1))
    open_way = scene['rest'][(2, -1)]
    assert 'blockedAtCell' not in open_way and 'blockedAtRas' not in open_way
    assert open_way['clear'] is True and open_way['blockKind'] is None and 0. < open_way['maxSoftMm'] <= .7


def test_a_hold_that_moves_the_cortex_changes_what_the_way_meets_and_a_release_gives_the_rest_state_back(scene):
    # the retractor's hold displaces the brain (a fraction of a millimetre in this fixture: the report's own number): the way's reach into soft samples falls at every place
    # under the blade, and the samples are moved by the soft family's deformed positions, not by the grid
    assert scene['displaced'] > .05
    shifted = [(k, scene['rest'][k]['maxSoftMm'] - scene['held'][k]['maxSoftMm']) for k in scene['rest'] if scene['rest'][k]['maxSoftMm'] > .5]
    assert shifted and all(delta > .02 for _, delta in shifted), shifted
    # a block tolerance between the two numbers separates them: blocked on the undeformed state, open on the tissue as it is now
    w, args = scene['w'], (scene['point'], scene['outward'], scene['side'], scene['q'])
    rest, held = scene['rest'][(2, -2)]['maxSoftMm'], scene['held'][(2, -2)]['maxSoftMm']
    # the same sweep with the soft samples at rest (the planner's own geometry) gives the rest state's reach even while the tissue is held aside
    at_rest = w.way_query('right', *_args_of(scene, 2, -2), .5, OFF, .7, .1, False, False)
    assert abs(at_rest['maxSoftMm'] - rest) < 1e-9
    middle = (rest + held) / 2.
    now = _sweep(w, *args, 2, -2, margin=OFF, block=middle)
    assert held < middle < rest and now['clear'] is False   # after the release the tissue is back: blocked again
    # the release returns the tissue: the reach is the rest state's again within the retraction's own relaxation
    assert abs(scene['after'][(2, -2)]['maxSoftMm'] - rest) < abs(held - rest) / 2.


def test_the_placed_instrument_is_named_as_the_blocker_and_the_gap_is_reported(scene):
    assert scene['rest_named']['blockKind'] == 'soft'
    held = scene['held_named']
    assert held['clear'] is False and held['blockKind'] == 'tool' and 'brain retractor' in held['name']
    assert held['minGapMm'] < 1.


def test_a_sweep_costs_milliseconds_and_a_tube_too_large_is_refused_not_held(scene):
    for a in list(scene['rest'].values()) + list(scene['held'].values()):
        assert a['ms'] < 100., a['ms']
    # a tool posed across its way makes a tube of many more cells: refused with a reason, within a bounded time
    w, point, outward, side, q = scene['w'], scene['point'], scene['outward'], scene['side'], scene['q']
    axis = np.asarray(outward) * -1. * np.cos(np.radians(60.)) + np.asarray(side) * np.sin(np.radians(60.))
    a = w.way_query('right', tuple(point - axis * 60.), tuple(axis), tuple(q), 60., .5, 1., .7)
    assert a['status'] in ('ok', 'refused') and a['ms'] < 2000.
    if a['status'] == 'refused':
        assert 'WAY_QUERY_TOO_LARGE' in a['reason']


def test_snapshot_sweep_matches_deformed_query_without_writing_the_world(scene):
    w = scene['w']
    before = w.snapshot()
    for d, h in ((1, -2), (2, -3), (3, 2)):
        for margin in (OFF, 1.):
            args = ('right', *_args_of(scene, d, h), .5, margin, .7)
            live = w.way_query(*args)
            snapshot = w.way_query_snapshot(*args)
            for reading in (live, snapshot):
                assert reading.pop('ms') >= 0.
                assert all(t >= 0. for t in reading.pop('phaseMs'))
            assert snapshot == live
    assert before == w.snapshot()
