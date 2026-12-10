"""Two resident Hex8 patches (opt-in ``multiPatchRevision: 1`` of tissue mechanics revision 4).

Generated slab only: 40 x 24 x 18 cells of 1 mm, tissue at z >= 8. The left Frazier grips and
pulls at (12, 12); the right hand works at x = TX (a second Frazier that grips and pulls, or a
dissector that travels). The control is one fixed box (half-width 8, s = 1) covering both sites.
"""
import copy

import numpy as np
import pytest

from resectionlab import surgical_suction_traction as st
from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile as v2_profile
from resectionlab.surgical_scene import SurgicalScene
from tests.test_surgical_tissue_mechanics_v4 import _run

Q = [0., 0., 0., 1.]
HOLD_X, TX = 12., 23.


def slab():
    labels = np.zeros((40, 24, 18), np.uint16)
    labels[:, :, 8:] = 1
    regions = [{'id': 1, 'name': 'Cerebral cortex', 'material': 'soft_tissue'}]
    return SurgicalScene(labels, np.eye(4), regions, {}, {'tissuePhysicsV2': v2_profile(), st.PROPERTY: {'schema': st.SCHEMA}})


def pose(x, z, y=12.):
    return {'position': [float(x), float(y), float(z)], 'quaternion': Q}


def declare(engine, kind):
    if kind == 'reference':
        payload = hex4.default_declaration(((HOLD_X + TX) / 2., 12., 8.), half_width_mm=8., cells_per_element=1,
                                           persistenceRevision=1, recentre=False)
    else:
        payload = hex4.default_declaration((HOLD_X, 12., 8.), half_width_mm=4., cells_per_element=1,
                                           persistenceRevision=1, multiPatchRevision=1)
    return engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2,
                        'worldClockHz': 20, 'tissueMechanics': payload})


def grip(slot, x):
    return [{'slot': slot, 'operation': 'exchange', 'instrument': 'frazier_suction', 'duration': .1},
            {'slot': slot, 'operation': 'place', 'duration': .1, 'pose': pose(x, 3.)},
            {'slot': slot, 'operation': 'activate', 'duration': .1},
            {'slot': slot, 'operation': 'move', 'duration': .5, 'pose': pose(x, 6.6)},
            {'slot': slot, 'operation': 'move', 'duration': .2, 'pose': pose(x, 6.1)}]


def disp(engine, i, k=9):
    key = str(int(np.ravel_multi_index((int(i), 12, k), engine.scene.shape)))
    return float(np.linalg.norm(engine.state['deformation'].get(key, [0., 0., 0.])))


def holds(engine):
    state = engine.state[hex4.FIELD]
    out = dict(state['lastTick'].get('holds', {}))
    second = state.get('multiPatch', {}).get('secondary')
    if second and second['lastTick']:
        out.update(second['lastTick'].get('holds', {}))
    return {hand: row['magnitudeN'] for hand, row in out.items()}


def two_grips(kind):
    engine = SurgicalEngine(slab())
    assert declare(engine, kind)['status'] == 'accepted'
    _run(engine, grip('left', HOLD_X) + grip('right', TX) + [{'slot': 'right', 'operation': 'inspect', 'duration': .5}])
    return engine


@pytest.fixture(scope='module')
def gripped():
    return {kind: two_grips(kind) for kind in ('multi', 'reference')}


def test_multi_patch_is_opt_in_and_validated():
    for bad, code in (({'multiPatchRevision': 2, 'persistenceRevision': 1}, 'INVALID_TISSUE_MULTI_PATCH_REVISION'),
                      ({'multiPatchRevision': 1}, 'TISSUE_MULTI_PATCH_REQUIRES_PERSISTENCE_AND_RECENTRE'),
                      ({'multiPatchRevision': 1, 'persistenceRevision': 1, 'recentre': False},
                       'TISSUE_MULTI_PATCH_REQUIRES_PERSISTENCE_AND_RECENTRE')):
        engine = SurgicalEngine(slab())
        payload = hex4.default_declaration((HOLD_X, 12., 8.), half_width_mm=4., cells_per_element=1, **bad)
        result = engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2,
                              'worldClockHz': 20, 'tissueMechanics': payload})
        assert result['status'] == 'rejected' and result['reasonCode'] == code
    engine = SurgicalEngine(slab())
    assert declare(engine, 'reference')['status'] == 'accepted'
    assert 'multiPatch' not in engine.state[hex4.FIELD]


def test_two_patches_match_one_large_box_at_both_grips(gripped):
    multi, reference = gripped['multi'], gripped['reference']
    state = multi.state[hex4.FIELD]
    assert state['multiPatch']['mode'] == 'split' and state['multiPatch']['counts']['spawned'] == 1
    assert state['lastTick']['multiPatch']['arrangement']['secondaryHolds'] == ['right']
    a, b = holds(multi), holds(reference)
    for hand in ('left', 'right'):
        assert a[hand] == pytest.approx(b[hand], rel=.07)
    for x in (HOLD_X, TX):
        assert disp(multi, x) == pytest.approx(disp(reference, x), rel=.25)
    # Each patch reports its own solve; both were loaded and solved.
    second = state['multiPatch']['secondary']['lastTick']
    assert state['lastTick']['solve']['status'] == second['solve']['status'] == 'solved'
    assert state['lastTick']['solve']['loads']['holdSprings'] and second['solve']['loads']['holdSprings']


def test_hold_released_while_the_tool_works_elsewhere(gripped):
    rows = {}
    for kind, engine in gripped.items():
        engine = engine.clone()
        _run(engine, [{'slot': 'left', 'operation': 'deactivate', 'duration': .05},
                      {'slot': 'right', 'operation': 'inspect', 'duration': .05}])
        rows[kind] = engine
    multi, reference = rows['multi'], rows['reference']
    state = multi.state[hex4.FIELD]
    # The released Frazier stays at the tissue as a tool: the right grip now pins the primary patch
    # and the released region keeps its own resident patch (no box moved).
    assert state['multiPatch']['counts']['roles-exchanged'] == 1 and state['multiPatch']['mode'] == 'split'
    assert state['lastTick']['multiPatch']['arrangement']['primaryHolds'] == ['right']
    assert disp(multi, HOLD_X) == pytest.approx(disp(reference, HOLD_X), rel=.25)
    assert holds(multi)['right'] == pytest.approx(holds(reference)['right'], rel=.07)
    for kind, engine in rows.items():
        _run(engine, [{'slot': 'left', 'operation': 'withdraw', 'duration': .1, 'pose': pose(HOLD_X, 1.)},
                      {'slot': 'right', 'operation': 'inspect', 'duration': 1.}])
    mp = multi.state[hex4.FIELD]['multiPatch']
    assert mp['mode'] == 'single' and mp['counts']['retired'] == 1
    # Withdrawn, the released region goes dormant and recovers freely, without the far field of the
    # right grip and without its neighbours: measured 1.8e-3 mm against 3.7e-3 mm in the solved large
    # box 1.2 s after release (peak 4.6e-2 mm). Bound: 10 % of the peak, not of the residual.
    peak = disp(gripped['reference'], HOLD_X)
    assert disp(multi, HOLD_X) == pytest.approx(disp(reference, HOLD_X), abs=.1 * peak)
    assert disp(multi, HOLD_X) < disp(reference, HOLD_X)
    assert holds(multi)['right'] == pytest.approx(holds(reference)['right'], rel=.07)


def travel(kind, xs):
    engine = SurgicalEngine(slab())
    assert declare(engine, kind)['status'] == 'accepted'
    _run(engine, grip('left', HOLD_X) + [
        {'slot': 'right', 'operation': 'exchange', 'instrument': 'dissector', 'duration': .1},
        {'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': pose(TX, 3.)},
        {'slot': 'right', 'operation': 'move', 'duration': .2, 'pose': pose(TX, 6.)}])
    events = []
    for x in xs:
        _run(engine, [{'slot': 'right', 'operation': 'move', 'duration': .05, 'pose': pose(x, 6., 15.)}])
        events.append(engine.state[hex4.FIELD]['multiPatch']['mode'])
    return engine, events


def test_tool_travels_to_the_hold_and_back_with_history_preserved(monkeypatch):
    transitions = []
    reassign = hex4._reassign

    def checked(engine, state, boxes):
        mp = state['multiPatch']
        before = {}
        for record in [state] + ([mp['secondary']] if mp['secondary'] is not None else []):
            before.update(copy.deepcopy(record['history']))
        result = reassign(engine, state, boxes)
        after = dict(state['history'])
        if mp['secondary'] is not None:
            after.update(mp['secondary']['history'])
        period = hex4._refresh_ticks(engine, state['persistence'])
        now = hex4._world_time(engine)
        retired = 0
        for key, value in before.items():
            if key in after:
                assert after[key] == value          # moved between patches unchanged
            else:
                record = hex4.dormant_record(state, int(key.split(':', 1)[0]), period)
                assert record is not None and record['sinceSeconds'] == now
                assert record['entries'][key] == hex4.dormant_entry(value)
                retired += 1
        transitions.append((result, retired))
        return result
    monkeypatch.setattr(hex4, '_reassign', checked)
    path = list(np.arange(TX, HOLD_X + 1.9, -1.)) + list(np.arange(HOLD_X + 3., TX + .1, 1.))
    engine, modes = travel('multi', path)
    control, still = travel('multi', [TX] * len(path))
    counts = engine.state[hex4.FIELD]['multiPatch']['counts']
    assert modes[0] == 'split' and 'merged' in modes and 'single' in modes and modes[-1] == 'split'
    assert counts['merged'] >= 1 and counts['split'] >= 1 and set(still) == {'split'}
    assert any(result != ['kept'] for result, _ in transitions) and any(retired for _, retired in transitions)
    # Back in the same two boxes as the control: the hold's reaction and region are within tolerance
    # (the difference is the path through a larger, more compliant box, not lost history).
    assert holds(engine)['left'] == pytest.approx(holds(control)['left'], rel=.07)
    assert disp(engine, HOLD_X) == pytest.approx(disp(control, HOLD_X), rel=.25)


def test_snapshot_restore_and_replay_reproduce_state_ids():
    actions = grip('left', HOLD_X) + grip('right', TX) + [{'slot': 'left', 'operation': 'deactivate', 'duration': .1},
                                                         {'slot': 'right', 'operation': 'inspect', 'duration': .3}]
    first = SurgicalEngine(slab())
    declare(first, 'multi')
    ids = [first.step(action)['stateId'] for action in actions]
    restored = SurgicalEngine.restore(first.scene, first.snapshot())
    assert restored.state_id == first.state_id
    extra = {'slot': 'right', 'operation': 'inspect', 'duration': .2}
    assert restored.step(extra)['stateId'] == first.clone().step(extra)['stateId']
    again = SurgicalEngine(slab())
    declare(again, 'multi')
    assert [again.step(action)['stateId'] for action in actions] == ids


def test_unloaded_patch_reports_a_skipped_solve_not_zero_iterations():
    engine = SurgicalEngine(slab())
    declare(engine, 'multi')
    _run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .1}])
    solve = engine.state[hex4.FIELD]['lastTick']['solve']
    assert solve['status'] == 'skipped-unloaded' and solve['mainSolves'] == 0
    assert not any(solve['loads'].values())
    assert engine._hex8_solve_report['primary'] == solve


def test_single_patch_solve_report_is_kept_off_the_hashed_state():
    engine = SurgicalEngine(slab())
    payload = hex4.default_declaration((HOLD_X, 12., 8.), half_width_mm=4., cells_per_element=1)
    engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2,
                 'worldClockHz': 20, 'tissueMechanics': payload})
    _run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .1}])
    assert engine._hex8_solve_report['status'] == 'skipped-unloaded'
    _run(engine, grip('left', HOLD_X))
    tick = engine.state[hex4.FIELD]['lastTick']
    report = engine._hex8_solve_report
    assert 'solve' not in tick and report['status'] == 'solved'
    assert report['pcgIterations'] == tick['iterations'] > 0 and report['loads']['holdSprings']
