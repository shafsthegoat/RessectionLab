from contextlib import closing
from types import SimpleNamespace

import pytest

from resectionlab.core import semantic_digest
from resectionlab.surgical_walkthrough_guide import KEY, SCHEMA, matches_displayed_action, next_cue


def test_cue_requires_matching_source_branch_and_physical_boundary():
    action = {'operation':'apply', 'slot':'left', 'duration':.1}
    guide = {'schema':SCHEMA, 'caseHash':'case', 'sceneId':'scene', 'branchId':'branch',
             'steps':[{'before':'a','after':'b','action':action,'phase':'scalp','label':'Engage blade'}],
             'endpoint':'b'}
    guide['guideHash'] = semantic_digest(guide)
    engine = SimpleNamespace(_operative=True, scene=SimpleNamespace(identity='scene'), actions=[], state_id='a')
    assert next_cue(guide, engine, 'branch', 'case')['action'] == action
    guide['steps'][0]['label'] = 'Altered cue'
    assert next_cue(guide, engine, 'branch', 'case') is None
    guide['steps'][0]['label'] = 'Engage blade'
    assert next_cue(guide, engine, 'other-branch', 'case') is None
    assert next_cue(guide, engine, 'branch', 'other-case') is None
    engine.state_id = 'changed-before'
    assert next_cue(guide, engine, 'branch', 'case')['status'] == 'modified'
    engine.actions.append(action)
    engine.state_id = 'b'
    assert next_cue(guide, engine, 'branch', 'case')['status'] == 'complete'
    engine.state_id = 'altered-result'
    assert next_cue(guide, engine, 'branch', 'case')['status'] == 'modified'
    engine._operative = False
    assert next_cue(guide, engine, 'branch', 'case') is None


def test_displayed_action_comparison_only_equates_equal_json_numbers():
    action = {'duration':1.0, 'path':[[1.0, -0.0, .5]], 'extra':[True, None, '1']}
    submitted = {'duration':1, 'path':[[1, 0, .5]], 'extra':[True, None, '1']}
    assert matches_displayed_action(action, submitted)
    for changed in ({'duration':True}, {'duration':'1'}, {'duration':None}, {'duration':1.000001},
                    {'path':[[1, 0, .5, 0]]}, {'path':[[1, False, .5]]}, {'path':{'0':[1, 0, .5]}},
                    {'extra':[1, None, '1']}, {'extra':[True, None, 1]}, {'extra':[True, 'null', '1']}, {'new':None}):
        assert not matches_displayed_action(action, {**submitted, **changed})
    assert not matches_displayed_action(action, {key:value for key,value in submitted.items() if key!='extra'})


def test_guided_practice_replays_archive_numbers_through_the_authoritative_step(tmp_path):
    from resectionlab.desktop_bridge import BridgeError, BridgeSession, _Request
    from resectionlab.imaging import read_case_artifacts, save_case
    from resectionlab.surgical_engine import SurgicalEngine
    from scripts.generated_glioma_walkthrough_case import build_glioma_case

    case, scene, _ = build_glioma_case()

    def request(session, operation, **args):
        return session.execute(operation, args, _Request('guided-cue-test'), lambda *_: None)

    def surgical(session, command, **args):
        return request(session, 'surgicalRehearsal', caseHash=case.semantic_hash, command=command, **args)

    engine = SurgicalEngine(scene)
    parent = tmp_path/'parent.ressectionlab'
    source_record = {'mapping': scene.regions, 'branchId':'main', 'position':0, 'parents':{'main':None},
                     'branches':{'main':engine.snapshot()}}
    save_case(case, parent, artifacts={'surgical_toolbox':source_record})
    practice = tmp_path/'practice.ressectionlab'
    with closing(BridgeSession(tmp_path/'source-cache')) as session:
        request(session, 'loadCase', path=str(parent))
        source = surgical(session, 'inspect')
        opened = surgical(session, 'practice', expectedStateId=source['view']['stateId'], branchId='main',
                          position=0, checkpointSeal=source['practiceAdmission']['checkpointSeal'])
        request(session, 'saveCase', caseHash=case.semantic_hash, path=str(practice))

    action = {'slot':'right', 'operation':'exchange', 'duration':.1, 'parameters':{'jawOpeningMm':0.0},
              'instrument':'micro_scissors' if engine.state['slots']['right']['instrument']!='micro_scissors' else 'scalpel'}
    manual_action = {**action, 'parameters':{'jawOpeningMm':0}}
    initial = engine.state_id
    native = engine.preview(action, include_view=False)
    manual = engine.preview(manual_action, include_view=False)
    assert native['status'] == manual['status'] == 'accepted' and native['stateId'] != manual['stateId']
    assert engine.step(action)['stateId'] == native['stateId']
    followup = {'slot':'right', 'operation':'inspect', 'duration':.1}
    endpoint = engine.step(followup)['stateId']
    artifact = read_case_artifacts(practice)
    guide = {'schema':SCHEMA, 'caseHash':case.semantic_hash, 'sceneId':scene.identity, 'branchId':opened['branchId'],
             'steps':[{'before':initial, 'after':native['stateId'], 'action':action, 'phase':'test', 'label':'Choose shears'},
                      {'before':native['stateId'], 'after':endpoint, 'action':followup, 'phase':'test', 'label':'Survey'}],
             'endpoint':endpoint}
    artifact[KEY] = {**guide, 'guideHash':semantic_digest(guide)}
    guided = tmp_path/'guided.ressectionlab'
    save_case(case, guided, artifacts=artifact)

    with closing(BridgeSession(tmp_path/'guide-cache')) as session:
        request(session, 'loadCase', path=str(guided))
        shown = surgical(session, 'inspect', practiceHistory='selected')
        origin = {'expectedStateId':initial, 'expectedEpisodeId':opened['branchId'], 'practiceHistory':'selected'}
        token = shown['walkthroughCue']['token']
        selected = {**origin, 'action':manual_action, 'guidedCueToken':token}
        for args, message in (
                ({**selected, 'guidedCueToken':'wrong'}, 'recorded maneuver changed'),
                ({**selected, 'expectedStateId':'stale'}, 'scene changed'),
                ({**selected, 'expectedEpisodeId':'other'}, 'displayed practice episode changed'),
                ({**selected, 'action':{**manual_action, 'duration':.2}}, 'submitted action differs'),
                ({**selected, 'action':{**manual_action, 'parameters':{'jawOpeningMm':False}}}, 'submitted action differs'),
                ({**selected, 'guidedCueToken':True}, 'requires the displayed action'),
                ({**origin, 'guidedCueToken':token}, 'requires the displayed action')):
            with pytest.raises((ValueError, BridgeError), match=message):
                surgical(session, 'step', **args)
        assert surgical(session, 'inspect', practiceHistory='selected')['view']['stateId'] == initial
        assert surgical(session, 'preview', **origin, action=manual_action)['view']['stateId'] == manual['stateId']
        preview = surgical(session, 'preview', **selected)
        assert preview['status'] == 'accepted' and preview['view']['stateId'] == native['stateId']
        assert surgical(session, 'inspect', practiceHistory='selected')['view']['stateId'] == initial
        committed = surgical(session, 'step', **selected)
        assert committed['view']['stateId'] == native['stateId'] and committed['position'] == 1
        assert type(committed['timeline'][0]['action']['parameters']['jawOpeningMm']) is float
        assert committed['walkthroughCue']['status'] == 'ready' and committed['walkthroughCue']['token'] != token
        origin['expectedStateId'] = native['stateId']
        with pytest.raises(BridgeError, match='recorded maneuver changed'):
            surgical(session, 'step', **origin, action=followup, guidedCueToken=token)
        edited = surgical(session, 'step', **origin, action={**followup, 'duration':.2})
        assert edited['view']['stateId'] != endpoint and edited['walkthroughCue']['status'] == 'modified'

        request(session, 'loadCase', path=str(practice))
        with pytest.raises(BridgeError, match='recorded maneuver changed'):
            surgical(session, 'step', **selected)
