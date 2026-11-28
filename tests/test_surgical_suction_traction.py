"""Suction as the second hand (suctionTractionV1) on a small generated grid.

Synthetic engineering geometry; checks the declared hold law, not tissue data.
"""
import json
import math

import numpy as np
import pytest

from resectionlab import surgical_suction_traction as st
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_injury import PROPERTY as INJURY, default_profile as injury_profile
from resectionlab.surgical_physics_v2 import default_profile as v2_profile
from resectionlab.surgical_scene import SurgicalScene

Q = [0., 0., 0., 1.]


def pose(position):
    return {'position': [float(v) for v in position], 'quaternion': Q}


def scene(traction=True, *, extra=None, v2=True):
    labels = np.zeros((20, 20, 16), np.uint16)
    labels[:, :, 8:] = 1
    labels[6:10, 6:10, 8:11] = 2
    regions = [{'id': 1, 'name': 'Cerebral cortex', 'material': 'soft_tissue'},
               {'id': 2, 'name': 'Tumour core', 'material': 'tumor', 'target': True}]
    properties = {'tissuePhysicsV2': v2_profile()} if v2 else {}
    if traction:
        properties[st.PROPERTY] = {'schema': st.SCHEMA}
    properties.update(extra or {})
    return SurgicalScene(labels, np.eye(4), regions, {}, properties)


def engage(aspiration=None):
    parameters = {} if aspiration is None else {'parameters': {'aspiration': aspiration}}
    return [{'slot': 'left', 'operation': 'exchange', 'instrument': 'frazier_suction', 'duration': .1},
            {'slot': 'left', 'operation': 'place', 'duration': .1, 'pose': pose([14, 14, 3])},
            {'slot': 'left', 'operation': 'activate', 'duration': .1, **parameters},
            {'slot': 'left', 'operation': 'move', 'duration': .5, 'pose': pose([14, 14, 6.6])}]


def pull(z, duration=.5):
    return {'slot': 'left', 'operation': 'move', 'duration': duration, 'pose': pose([14, 14, z])}


def run(engine, actions):
    results = [engine.step(action) for action in actions]
    assert all(r['status'] == 'accepted' for r in results), [r.get('reason') for r in results]
    return results


def kinds(result):
    return [e['kind'] for e in result['events']]


# Captured from HEAD d49f379d before suctionTractionV1 existed (reference backend).
NO_PROPERTY_IDS = ['sha256:eb816dfa1bbca33f5650472099e721ab85663fa2d9f86781fa8bc9566d05e55b',
                   'sha256:1b53caacaec630f7cc02899c90a5065c68d45366ebfd9ce975023ee2006df2f4',
                   'sha256:ed56b827370dd1cea39d47d511cdbc608d50b1f290311740515b71c8f2110dfd',
                   'sha256:f29e2007fb5105caa7a5d3ea7c35d1f21848d239c048d3af7969329306a69a81',
                   'sha256:36612662c021f76d221f22a8d46fbaa0f7376179c65ce35a0ca475cddc11e1a2',
                   'sha256:8abf91fe46e39acaa7ce4ed3459b035fd6f3c67ba6de1c879882e09ff7d4cb7c',
                   'sha256:7708de78f2b220500cb374a6a13d394e06c8b25041edd92454ea605ee5aeaf4b',
                   'sha256:ef5d6437e25d48271843ad4a2dfebcc66be54c1c667b76aa6e92cf79562d94ec',
                   'sha256:2bf831d062b7a47d84cfa313a6743142e79fcf9ad529b147e8de36628cf059d7',
                   'sha256:6b43d9bfb3df0379b5cd30efeaa84f4d0a2325576377ee6637876928ddc14050',
                   'sha256:d2dbde30a8e094374df63926cf81a3668a91285ddc9a2036fc6cb37e630aa186',
                   'sha256:bc2b8449cfa55a2778a3105570c032b6f543c4d146f8f4d5697a13f02c9e9283']


def test_absent_property_keeps_suction_and_retractor_state_ids_and_events():
    engine = SurgicalEngine(scene(traction=False))
    engine.state['fluid']['1000'] = 1.
    actions = [
        *engage(),{'slot': 'left', 'operation': 'apply', 'duration': .5}, pull(5.),
        {'slot': 'left', 'operation': 'deactivate', 'duration': .1},
        {'slot': 'right', 'operation': 'exchange', 'instrument': 'brain_retractor', 'duration': .1},
        {'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': pose([4, 4, 3])},
        {'slot': 'right', 'operation': 'hold', 'duration': .2, 'pose': pose([4, 4, 6.])},
        {'slot': 'right', 'operation': 'move', 'duration': .4, 'pose': pose([4.4, 4, 6.])},
        {'slot': 'right', 'operation': 'release', 'duration': .1}]
    results = run(engine, actions)
    assert [r['stateId'] for r in results] == NO_PROPERTY_IDS
    assert not engine.state['holds'].get('left') and st.PROPERTY not in engine.state
    assert not any(k.startswith('suction') for k in engine.metrics())
    assert not any(e['kind'].startswith(('suction', 'tissue_reaction')) for r in results for e in r['events'])
    refused = engine.step({'slot': 'left', 'operation': 'activate', 'duration': .1, 'parameters': {'aspiration': .5}})
    assert refused['reason'] == 'Unsupported instrument parameters'


def test_profile_requires_schema_and_v2_mechanics():
    with pytest.raises(ValueError, match='REQUIRES_TISSUE_PHYSICS_V2'):
        SurgicalEngine(scene(v2=False))
    with pytest.raises(ValueError, match='PROFILE_INVALID'):
        SurgicalEngine(scene(extra={st.PROPERTY: {'schema': st.SCHEMA, 'maxVacuumMmHg': -1.}}))
    with pytest.raises(ValueError, match='PROFILE_INVALID'):
        SurgicalEngine(scene(extra={st.PROPERTY: {'schema': 'other'}}))
    with pytest.raises(ValueError, match='PROFILE_INVALID:holdFrameRevision'):
        SurgicalEngine(scene(extra={st.PROPERTY: {'schema': st.LEGACY_SCHEMA, 'holdFrameRevision': 1}}))
    engine = SurgicalEngine(scene())
    # 200 mmHg x pi (1 mm)^2: about 0.084 N at full vacuum.
    assert st.hold_force_n(engine, 1.) == pytest.approx(200 * 133.322 * math.pi * 1e-6)
    assert st.hold_force_n(engine, .5) == pytest.approx(st.hold_force_n(engine, 1.) / 2)


def test_suction_holds_gentle_traction_and_releases_at_the_force_limit():
    engine = SurgicalEngine(scene())
    results = run(engine, engage())
    assert 'suction_hold_created' in kinds(results[-1])
    hold = engine.state['holds']['left']
    assert 'target' in hold and hold['cells']
    row = engine.state[st.PROPERTY]['holds']['left']
    assert row['holdForceN'] == pytest.approx(st.hold_force_n(engine, .5))
    gentle = run(engine, [pull(6.2), pull(5.8)])
    assert 'left' in engine.state['holds']
    # The coupled hold drags the gripped patch toward the tip.
    moved = [np.linalg.norm(engine.state['deformation'][str(c)]) for c in hold['cells']]
    assert max(moved) > .3
    estimate = [e for e in gentle[-1]['events'] if e['kind'] == 'tissue_reaction_estimate']
    assert estimate and estimate[0]['instrument'] == 'frazier_suction'
    assert 0 < estimate[0]['magnitudeN'] < row['holdForceN']
    results = run(engine, [pull(5.4), pull(5.), pull(4.), pull(3.)])
    released = [e for r in results for e in r['events'] if e['kind'] == 'suction_hold_released']
    assert released and released[0]['reason'] == 'hold-force-exceeded'
    assert released[0]['loadN'] > released[0]['holdForceN']
    release = engine.state[st.PROPERTY]['releases'][0]
    assert release['reason'] == 'hold-force-exceeded' and engine.metrics()['suctionReleases'] >= 1
    # A torn-off patch is not re-gripped in the action that tore it.
    torn = next(r for r in results if any(e['kind'] == 'suction_hold_released' for e in r['events']))
    after = kinds(torn)[kinds(torn).index('suction_hold_released'):]
    assert 'suction_hold_created' not in after


def test_more_vacuum_holds_a_longer_pull_than_less():
    def release_depth(aspiration):
        engine = SurgicalEngine(scene())
        run(engine, [*engage(aspiration), pull(6.2), pull(5.8), pull(5.4)])
        z = 5.4
        while 'left' in engine.state['holds']:
            z = round(z - .05, 3)
            assert z > 3.
            run(engine, [pull(z, .25)])
        row = engine.state[st.PROPERTY]['releases'][0]
        assert row['reason'] == 'hold-force-exceeded' and row['loadN'] > row['holdForceN']
        return z
    assert release_depth(1.) < release_depth(.5)


def test_vacuum_off_releases_the_patch_and_withdraw_requires_release():
    engine = SurgicalEngine(scene())
    run(engine, engage())
    refused = engine.step({'slot': 'left', 'operation': 'withdraw', 'duration': .2})
    assert refused['reasonCode'] == 'RELEASE_BEFORE_WITHDRAWAL'
    result = run(engine, [{'slot': 'left', 'operation': 'deactivate', 'duration': .1}])[0]
    assert [e['reason'] for e in result['events'] if e['kind'] == 'suction_hold_released'] == ['vacuum-off']
    assert 'left' not in engine.state['holds']
    run(engine, [{'slot': 'left', 'operation': 'withdraw', 'duration': .2}])


def test_zero_setting_releases_before_moving_and_replays_the_accepted_preview():
    engine = SurgicalEngine(scene())
    run(engine, [*engage(.5), pull(6.2)])
    before = engine.snapshot()
    release = {**pull(5.8), 'parameters': {'aspiration': 0.}}
    preview = engine.preview(release)
    assert engine.snapshot() == before
    assert preview['status'] == 'accepted' and not preview['view']['holds']
    result = run(engine, [release])[0]
    assert result['stateId'] == preview['stateId']
    assert result['events'] == preview['events']
    assert engine.state['slots']['left']['active']
    assert 'left' not in engine.state['holds'] and not engine.state['slots']['left']['grip']
    released, = engine.state[st.PROPERTY]['releases']
    assert released['timeSeconds'] == before['checkpoint']['state']['elapsedSeconds']
    assert released['reason'] == 'vacuum-off' and released['holdForceN'] == 0.
    assert 'aspiration' not in kinds(result)
    assert 'suction_hold_created' not in kinds(result)
    replayed = SurgicalEngine(scene()).replay(engine.actions)
    restored = SurgicalEngine.restore(scene(), json.loads(json.dumps(engine.snapshot())))
    assert replayed.snapshot() == restored.snapshot() == engine.snapshot()


def test_positive_setting_updates_hold_strength_and_reducing_it_can_release_a_loaded_patch():
    engine = SurgicalEngine(scene(extra={INJURY: injury_profile()}))
    run(engine, engage(.5))
    for level in (.75, .25):
        run(engine, [{'slot': 'left', 'operation': 'apply', 'duration': .1, 'parameters': {'aspiration': level}}])
        hold = engine.state[st.PROPERTY]['holds']['left']
        assert hold['aspiration'] == level and hold['holdForceN'] == pytest.approx(st.hold_force_n(engine, level))
    run(engine, [pull(6.2)])
    result = run(engine, [{'slot': 'left', 'operation': 'apply', 'duration': .2, 'parameters': {'aspiration': .001}}])[0]
    release, = [event for event in result['events'] if event['kind'] == 'suction_hold_released']
    assert release['reason'] == 'vacuum-reduced' and release['loadN'] > release['holdForceN']
    assert not engine.state['holds'] and not engine.state['injuryV1']['avulsions']
    assert 'suction_hold_created' not in kinds(result)


def test_zero_vacuum_stops_fluid_uptake_and_positive_vacuum_can_reengage():
    engine = SurgicalEngine(scene())
    run(engine, engage(.5))
    wet = int(np.ravel_multi_index((14, 14, 7), engine.scene.shape))
    engine.state['fluid'][str(wet)] = .8
    apply = {'slot': 'left', 'operation': 'apply', 'duration': .1}
    run(engine, [{**apply, 'parameters': {'aspiration': 0.}}, apply])
    assert not engine.state['holds']
    assert engine.state['fluid'][str(wet)] == .8 and engine.state['fluidRemovedMm3'] == 0
    run(engine, [{**apply, 'parameters': {'aspiration': .4}}])
    assert engine.state[st.PROPERTY]['holds']['left']['aspiration'] == .4
    assert engine.state['fluidRemovedMm3'] == pytest.approx(.8)


def test_rejected_pressure_change_does_not_release_a_hold():
    engine = SurgicalEngine(scene())
    run(engine, engage(.5))
    before = engine.snapshot()
    action = {**pull(-300.), 'parameters': {'aspiration': 0.}}
    assert engine.preview(action)['status'] == 'rejected'
    assert engine.step(action)['status'] == 'rejected'
    assert engine.snapshot() == before


def test_legacy_suction_reopens_with_its_original_hold_and_state_id():
    old_scene = scene(extra={st.PROPERTY: {'schema': 'resectionlab.suction-traction.v1'}})
    engine = SurgicalEngine(old_scene)
    run(engine, [*engage(.5), {'slot': 'left', 'operation': 'apply', 'duration': .1, 'parameters': {'aspiration': 0.}}])
    # Captured on 5bf5ccae before the live vacuum correction.
    assert engine.state_id == 'sha256:4cae069e7896804cfe87f15f3d08272ea46e24a8592fd6ab1616347247231245'
    assert engine.state[st.PROPERTY]['holds']['left']['aspiration'] == .5
    assert SurgicalEngine.restore(old_scene, engine.snapshot()).snapshot() == engine.snapshot()


def test_injury_mode_records_a_torn_suction_patch():
    engine = SurgicalEngine(scene(extra={INJURY: {**injury_profile(), 'mode': 'injury'}}))
    results = run(engine, [*engage(), pull(6.2), pull(5.8), pull(5.4), pull(5.), pull(4.)])
    record = engine.state['injuryV1']
    tears = [e for e in record['events'] if e['kind'] == 'avulsion' and e['code'] == 'SUCTION_HOLD_EXCEEDED']
    assert tears and tears[0]['attachments'] == ['suction-patch:left'] and tears[0]['mechanism'] == 'traction'
    assert 'suction-patch:left' in record['avulsions'] and record['contused']
    assert any(e['kind'] == 'avulsion' for r in results for e in r['events'])


def test_suction_through_a_cottonoid_takes_fluid_without_holding_tissue():
    engine = SurgicalEngine(scene())
    tip = [14., 14., 6.6]
    # A placed cottonoid as the operative exposure records it (centre, radius, status).
    engine.state['operativeExposureV1'] = {'objects': [{'id': 'cottonoid-1', 'body': 'field', 'kind': 'cottonoid',
        'positionMm': [14., 14., 7.5], 'status': 'placed', 'heldBy': None, 'radiusMm': 1.45}]}
    wet = int(np.ravel_multi_index((14, 14, 7), engine.scene.shape))
    engine.state['fluid'][str(wet)] = .8
    results = run(engine, engage())
    assert 'left' not in engine.state['holds']
    assert 'suction_through_cottonoid' in kinds(results[-1])
    assert 'suction_hold_created' not in [k for r in results for k in kinds(r)]
    assert engine.state['fluidRemovedMm3'] == pytest.approx(.8) and not engine.state['fluid']
    assert engine.metrics()['suctionThroughCottonoidSeconds'] > 0
    assert st.cottonoid_over(engine, tip)['id'] == 'cottonoid-1'


def test_traction_replays_and_restores_deterministically():
    actions = [*engage(), pull(6.2), pull(5.8), pull(5.), pull(4.),
               {'slot': 'left', 'operation': 'apply', 'duration': .3}]
    engine = SurgicalEngine(scene())
    run(engine, actions)
    replayed = SurgicalEngine(scene()).replay(engine.actions)
    assert replayed.state_id == engine.state_id
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == engine.state_id
    partial = SurgicalEngine(scene())
    run(partial, actions[:5])
    resumed = SurgicalEngine.restore(partial.scene, json.loads(json.dumps(partial.snapshot())))
    for action in actions[5:]:
        assert partial.step(action) == resumed.step(action)
    assert partial.state_id == engine.state_id


def test_explicit_hold_frame_preserves_nonshifted_motion_and_replays():
    legacy = SurgicalEngine(scene())
    revised = SurgicalEngine(scene(extra={st.PROPERTY: {'schema': st.SCHEMA, 'holdFrameRevision': 1}}))
    actions = [*engage(.2), pull(6.5)]
    old, new = run(legacy, actions), run(revised, actions)
    assert [r['events'] for r in old] == [r['events'] for r in new]
    assert revised.state['deformation'] == legacy.state['deformation']
    hold = revised.state['holds']['left']
    assert hold['scenarioShiftAtGripMm'] == {str(cell): [0., 0., 0.] for cell in hold['cells']}
    assert st.CAPPED_TARGETS_FIELD not in hold
    assert 'scenarioShiftAtGripMm' not in legacy.state['holds']['left']
    assert SurgicalEngine.restore(revised.scene, revised.snapshot()).snapshot() == revised.snapshot()


def test_shift_control_must_precede_grip_and_be_declared_for_suction():
    engine = SurgicalEngine(scene())
    action = {'slot': 'left', 'operation': 'activate', 'duration': .1,
              'parameters': {st.SHIFT_REVISION_PARAMETER: 1}}
    rejected = engine.step(action)
    assert rejected['reasonCode'] == 'INVALID_SUCTION_TRACTION_SHIFT_REVISION'
    run(engine, engage(.2))
    before = engine.snapshot()
    assert engine.step(action)['reasonCode'] == 'SUCTION_TRACTION_SHIFT_REVISION_REQUIRES_NEW_HOLD'
    assert engine.snapshot() == before
    release = {'slot': 'left', 'operation': 'apply', 'duration': .1, 'parameters': {'aspiration': 0.}}
    run(engine, [release])
    invalid = {**action, 'parameters': {st.SHIFT_REVISION_PARAMETER: True}}
    assert engine.step(invalid)['reasonCode'] == 'INVALID_SUCTION_TRACTION_SHIFT_REVISION'
    revised = {**action, 'parameters': {**action['parameters'], 'aspiration': .2}}
    assert 'suction_hold_created' in kinds(run(engine, [revised])[0])
    assert 'scenarioShiftAtGripMm' in engine.state['holds']['left']
    assert SurgicalEngine.restore(engine.scene, engine.snapshot()).snapshot() == engine.snapshot()


@pytest.mark.parametrize('force_limit,effective', [(.08, .12), (.001, .05)])
def test_capped_suction_uses_the_solved_spring_and_clears_on_return(force_limit, effective):
    from resectionlab.surgical_deformation_v2 import tick

    physics = v2_profile()
    stiffness = physics['brain']['holdStiffnessNPerMm']
    physics['brain'].update(maxDisplacementMm=.12, maxForceN=force_limit)
    source = scene(extra={'tissuePhysicsV2': physics, INJURY: injury_profile(),
                         st.PROPERTY: {'schema': st.SCHEMA, 'holdFrameRevision': 1}})
    engine = SurgicalEngine(source)
    run(engine, engage(.1))
    result, = run(engine, [pull(5.95, .75)])
    hold = engine.state['holds']['left']
    cells = hold['cells']
    local = np.array([engine.state['deformation'][str(c)] for c in cells])
    capped = np.array([hold[st.CAPPED_TARGETS_FIELD][str(c)] for c in cells])
    assert capped == pytest.approx(np.tile([0., 0., -effective], (len(cells), 1)))
    expected = stiffness * np.sum(capped - local, axis=0)
    raw = stiffness * np.sum(np.subtract(hold['target'], hold['origin']) - local, axis=0)
    reaction, = [event for event in result['events'] if event['kind'] == 'tissue_reaction_estimate']
    assert reaction['reactionN'] == pytest.approx(-expected)
    assert np.linalg.norm(expected) < st.hold_force_n(engine, .1) < np.linalg.norm(raw)
    assert not engine.state[st.PROPERTY]['releases'] and not engine.state['injuryV1']['avulsions']

    restored = SurgicalEngine.restore(source, json.loads(json.dumps(engine.snapshot())))
    assert restored.snapshot() == engine.snapshot()
    off, = run(restored, [{'slot': 'left', 'operation': 'apply', 'duration': .1,
                          'parameters': {'aspiration': 0.}}])
    release, = [event for event in off['events'] if event['kind'] == 'suction_hold_released']
    assert release['reason'] == 'vacuum-off' and release['loadN'] == pytest.approx(np.linalg.norm(expected))
    assert not restored.state['holds'] and not restored.state['injuryV1']['avulsions']
    depleted = engine.clone()
    depleted.state['removed'] = [cells[0]]
    tick(depleted, .1)
    live_hold = depleted.state['holds']['left']
    assert set(live_hold[st.CAPPED_TARGETS_FIELD]) == {str(c) for c in cells[1:]}
    run(engine, [pull(hold['origin'][2], .75)])
    assert st.CAPPED_TARGETS_FIELD not in engine.state['holds']['left']


@pytest.fixture(scope='module')
def shifting_cortex():
    from scripts.generated_glioma_walkthrough_case import build_glioma_case
    from resectionlab import surgical_brain_shift as shift
    from test_surgical_brain_shift import with_properties

    _, base, _ = build_glioma_case()
    return with_properties(base, suctionTractionV1={'schema': st.SCHEMA},
        brainShiftV1=shift.default_property(base, settlingSeconds=.8, settlingSteps=2))


def seated_suction(source):
    from test_surgical_brain_shift import open_access

    engine = SurgicalEngine(source)
    run(engine, [{'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'duration': .1}])
    open_access(engine)
    survey = {'slot': 'right', 'operation': 'inspect', 'duration': .5}
    run(engine, [survey])
    assert engine.state['brainShiftV1']['level'] == 1
    seated = [36., 36., 58.]
    engine.state['slots']['left'].update(instrument=st.INSTRUMENT, position=seated,
                                         quaternion=[1., 0., 0., 0.], inserted=True)
    contacts = st._soft_contacts(engine, seated, 1.5)
    assert len(contacts) == 2
    return engine, contacts, {**survey, 'duration': .35}


def test_stationary_suction_takes_world_load_on_the_other_hands_clock(shifting_cortex):
    from resectionlab import surgical_brain_shift as shift

    engine, contacts, settle = seated_suction(shifting_cortex)
    seated = engine.state['slots']['left']['position']
    grip_sag = shift.active_map(engine).displacement_mm(contacts)
    assert np.max(np.linalg.norm(grip_sag, axis=1)) > 1.
    activate = {'slot': 'left', 'operation': 'activate', 'duration': .05}
    legacy, low, high = engine.clone(), engine.clone(), engine.clone()
    for run_engine, vacuum, opt_in in ((legacy, .2, {}), (low, .2, {st.SHIFT_REVISION_PARAMETER: 1}),
                                       (high, 1., {st.SHIFT_REVISION_PARAMETER: 1})):
        result, = run(run_engine, [{**activate, 'parameters': {'aspiration': vacuum, **opt_in}}])
        assert 'suction_hold_created' in kinds(result)
        assert run_engine.state['holds']['left']['cells'] == contacts
        assert np.linalg.norm(st.hold_load(run_engine, 'left')) == 0.

    guard = low.step({'slot': 'left', 'operation': 'withdraw', 'duration': .1})
    assert guard['reasonCode'] == 'RELEASE_BEFORE_WITHDRAWAL'
    for run_engine in (legacy, low, high):
        run(run_engine, [settle])
        assert run_engine.state['brainShiftV1']['level'] == 2
        assert run_engine.state['slots']['left']['position'] == seated
    assert legacy.state['holds']['left']['cells'] == contacts
    assert np.linalg.norm(st.hold_load(legacy, 'left')) == 0.
    assert not low.state['holds']
    release, = low.state[st.PROPERTY]['releases']
    assert release['reason'] == 'hold-force-exceeded' and release['loadN'] > release['holdForceN']

    hold = high.state['holds']['left']
    assert np.array([hold['scenarioShiftAtGripMm'][str(c)] for c in contacts]) == pytest.approx(grip_sag)
    later_sag = shift.active_map(high).displacement_mm(contacts)
    local = np.array([high.state['deformation'][str(c)] for c in contacts])
    assert np.all(np.einsum('ij,ij->i', local, later_sag - grip_sag) < 0.)
    expected = high.scene.properties['tissuePhysicsV2']['brain']['holdStiffnessNPerMm'] * np.sum(grip_sag - later_sag - local, axis=0)
    assert st.hold_load(high, 'left') == pytest.approx(expected)
    assert np.linalg.norm(expected) < st.hold_force_n(high, 1.)
    off, = run(high, [{'slot': 'left', 'operation': 'apply', 'duration': .1,
                      'parameters': {'aspiration': 0.}}])
    assert 'suction_hold_released' in kinds(off) and not high.state['holds']
    assert high.state[st.PROPERTY]['releases'][-1]['reason'] == 'vacuum-off'


def test_stationary_suction_uses_capped_world_spring_on_the_other_hands_clock(shifting_cortex):
    from resectionlab import surgical_brain_shift as shift
    from test_surgical_brain_shift import with_properties

    physics = v2_profile()
    stiffness = physics['brain']['holdStiffnessNPerMm']
    physics['brain'].update(maxDisplacementMm=.2, maxForceN=.001)
    source = with_properties(shifting_cortex, tissuePhysicsV2=physics, surgicalInjuryV1=injury_profile(shared_clock=True))
    engine, cells, settle = seated_suction(source)
    seated = engine.state['slots']['left']['position']
    grip_sag = shift.active_map(engine).displacement_mm(cells)
    run(engine, [{'slot': 'left', 'operation': 'activate', 'duration': .05,
                 'parameters': {'aspiration': .2, st.SHIFT_REVISION_PARAMETER: 1}}])
    assert st.CAPPED_TARGETS_FIELD not in engine.state['holds']['left']
    result, = run(engine, [settle])
    hold = engine.state['holds']['left']
    assert engine.state['slots']['left']['position'] == seated and hold['cells'] == cells
    raw_targets = grip_sag - shift.active_map(engine).displacement_mm(cells)
    unit = raw_targets / np.linalg.norm(raw_targets, axis=1)[:, None]
    capped = np.array([hold[st.CAPPED_TARGETS_FIELD][str(c)] for c in cells])
    assert capped == pytest.approx(unit * (.001 / stiffness))
    local = np.array([engine.state['deformation'][str(c)] for c in cells])
    expected = stiffness * np.sum(capped - local, axis=0)
    raw = stiffness * np.sum(raw_targets - local, axis=0)
    reaction, = [event for event in result['events'] if event['kind'] == 'tissue_reaction_estimate']
    assert reaction['reactionN'] == pytest.approx(-expected)
    assert np.linalg.norm(expected) < st.hold_force_n(engine, .2) < np.linalg.norm(raw)
    assert not engine.state[st.PROPERTY]['releases'] and not engine.state['injuryV1']['avulsions']


def test_retractor_reports_a_read_only_reaction_estimate():
    actions = [{'slot': 'right', 'operation': 'exchange', 'instrument': 'brain_retractor', 'duration': .1},
               {'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': pose([4, 4, 3])},
               {'slot': 'right', 'operation': 'hold', 'duration': .2, 'pose': pose([4, 4, 6.])},
               {'slot': 'right', 'operation': 'move', 'duration': .4, 'pose': pose([4.4, 4, 6.])}]
    with_estimate = SurgicalEngine(scene())
    without = SurgicalEngine(scene(traction=False))
    a, b = run(with_estimate, actions), run(without, actions)
    estimate = [e for e in a[-1]['events'] if e['kind'] == 'tissue_reaction_estimate']
    assert estimate and estimate[0]['instrument'] == 'brain_retractor'
    assert estimate[0]['magnitudeN'] > 0 and estimate[0]['inputForceN'] == 1.
    # The estimate reads state only: deformation is identical with and without it.
    assert with_estimate.state['deformation'] == without.state['deformation']
