"""A prepared field declared on an intact start (surgical_start_edits.py): what it may take, that it equals the scripted
start edits digest for digest, that Reset returns to it, and that Rehearse and the Python engine refuse it."""
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import physics_episode, physics_world, surgical_start_edits as edits
from resectionlab.desktop_bridge import BridgeSession, _Request
from resectionlab.surgical_engine import SurgicalEngine

ROOT = Path(__file__).resolve().parents[1]
INTACT = ROOT / 'testcases/outputs/sandbox-20261213/world/ptnt9458-intact/intact-start.ressectionlab'
needs_intact = pytest.mark.skipif(not INTACT.exists(), reason='intact Sandbox start absent (optional local data)')
native = physics_world.module()


def box(centre, half, *classes, axes=None):
    return {'kind': 'box', 'centre': list(map(float, centre)), 'axes': np.eye(3).tolist() if axes is None else axes,
            'half': list(map(float, half)), 'classes': list(classes)}


def small_scene():
    names = ('Scalp skin', 'Skull cortical bone', 'Dura (assumed)', 'Cerebral cortex')
    labels = np.zeros((4, 4, 4), np.uint16)
    for k in range(4):
        labels[:, :, k] = 4 - k          # cortex at the bottom, skin on top
    regions = [{'id': i + 1, 'name': n, 'material': m} for i, (n, m) in enumerate(zip(
        names, ('soft_tissue', 'bone', 'membrane', 'soft_tissue')))]
    return SimpleNamespace(labels=labels, affine=np.eye(4), regions=regions, voxel_mm3=1.)


def test_the_samples_taken_are_those_inside_the_boxes_counted_once():
    scene = small_scene()
    # One skin cell whole, and half of the bone cell under it; the second box repeats a part of the first.
    solids = [box((1, 1, 2.75), (.5, .5, .75), 'soft_tissue', 'bone'), box((1, 1, 3), (.25, .25, .25), 'soft_tissue')]
    assert edits.taken(scene, solids) == {1: 64, 2: 32}
    assert edits.taken(scene, [box((1, 1, 1.5), (.5, .5, 2.), 'bone')]) == {2: 64}, 'only the named classes'


@pytest.mark.parametrize('solid', [
    {**box((0, 0, 0), (1, 1, 1), 'bone'), 'kind': 'capsule'}, box((0, 0, 0), (1, 1, 0), 'bone'), box((0, 0, np.inf), (1, 1, 1), 'bone'),
    box((0, 0, 0), (1, 1, 1), 'vessel'), box((0, 0, 0), (1, 1, 1)), box((0, 0, 0), (1, 1, 1), 'tumor'),
    box((0, 0, 0), (1, 1, 1), 'bone', axes=[[1, 0, 0], [0, 1, 0], [0, .5, .5]]), {**box((0, 0, 0), (1, 1, 1), 'bone'), 'omega': 1}])
def test_only_well_formed_boxes_of_scalp_bone_and_dura_classes_are_read(solid):
    with pytest.raises(ValueError, match='START_EDITS_INVALID'):
        edits.taken(small_scene(), [solid])


def request(session, operation, **args):
    return session.execute(operation, args, _Request('start-edits'), lambda *a, **k: None)


@pytest.fixture(scope='module')
def start(tmp_path_factory):
    """The engine of the local intact start and boxes over its planned opening: skin, bone, and the dura under them."""
    from resectionlab.imaging import load_case
    session = BridgeSession(tmp_path_factory.mktemp('intact'))
    identity = request(session, 'loadCase', path=str(INTACT))['caseHash']
    request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected', retainBaseline=True)
    engine = session.surgical_sessions[identity][1]
    plan = load_case(INTACT).metadata['integrated_rehearsal']['openingPlan']
    out = np.asarray(engine.scene.properties['operativeExposureV1']['bodies']['bone']['outward'], float) if 'outward' in \
        engine.scene.properties['operativeExposureV1']['bodies']['bone'] else np.asarray(engine.scene.affine, float)[:3, 2]
    axis = out / np.linalg.norm(out)
    centre = np.asarray(engine.scene.properties['operativeExposureV1']['bodies']['bone']['restCenterMm'], float)
    first = np.cross(axis, [1., 0, 0]); first /= np.linalg.norm(first)
    axes = [first.tolist(), np.cross(axis, first).tolist(), axis.tolist()]
    solids = [box(centre + 6. * axis, (3, 3, 2.5), 'soft_tissue', axes=axes), box(centre, (3, 3, 6), 'bone', axes=axes),
              box(centre - 3. * axis, (2, 2, 6), 'membrane', axes=axes)]
    yield SimpleNamespace(session=session, identity=identity, engine=engine, solids=solids, axes=axes, centre=centre, axis=axis, plan=plan)
    session.close()


def declare(engine, solids, **more):
    return engine.step({'slot': 'left', 'operation': 'configure', 'startEdits': {'revision': 1, 'solids': solids}, **more})


@needs_intact
def test_the_declaration_is_recorded_and_ends_what_the_python_engine_admits(start):
    engine = start.engine.fork()
    before = engine.state_id
    assert declare(engine, start.solids)['status'] == 'accepted'
    record, solids = edits.declared(engine)
    assert engine.state_id != before and record['revision'] == 1 and record['solids'] == 3 and solids == start.solids
    assert set(record['takenAtMostMm3ByRegion']) <= set(edits.REMOVABLE) and record['stage'] == 'prepared_field_declared'
    assert 'Not an operated opening' in record['statement'] and engine.state['removed'] == []
    for action in ({'slot': 'left', 'operation': 'exchange', 'instrument': 'cusa', 'duration': .1},
                   {'slot': 'left', 'operation': 'configure', 'startEdits': {'revision': 1, 'solids': start.solids}}):
        outcome = engine.step(action)
        assert outcome['status'] == 'rejected' and 'PREPARED_FIELD_SANDBOX_ONLY' in outcome['reason']
    assert edits.declared(start.engine) is None


@needs_intact
def test_a_list_that_reaches_brain_is_refused_by_name_and_changes_nothing(start):
    engine = start.engine.fork()
    before = engine.state_id
    deep = box(start.centre - 8. * start.axis, (3, 3, 6), 'soft_tissue', axes=start.axes)
    outcome = declare(engine, [*start.solids, deep])
    assert outcome['status'] == 'rejected' and 'START_EDITS_REFUSED' in outcome['reason'] and 'cortex' in outcome['reason'].lower()
    assert engine.state_id == before and edits.PROPERTY not in engine.state
    assert declare(engine, [])['status'] == 'rejected' and engine.step(
        {'slot': 'left', 'operation': 'configure', 'startEdits': {'revision': 2, 'solids': start.solids}})['status'] == 'rejected'


@needs_intact
@pytest.mark.skipif(native is None, reason='native world not built')
def test_the_declared_start_is_the_scripted_start_digest_for_digest(start, monkeypatch):
    engine = start.engine.fork()
    plain = physics_world.scene_from_engine(engine)
    hands, rate = physics_world.hands_from_engine(engine), float(engine.state['worldClockV2']['rateHz'])

    def digest(scene, archive):
        world = native.World(scene, hands, rate)
        if archive is not None:
            world.restore(archive)
        return world.digest()
    untouched = digest(plain, physics_episode._edited_start(native, plain, hands, rate)[0])
    monkeypatch.setenv('RESECTIONLAB_NATIVE_START_EDITS', json.dumps(start.solids))
    scripted = digest(plain, physics_episode._edited_start(native, plain, hands, rate)[0])
    monkeypatch.delenv('RESECTIONLAB_NATIVE_START_EDITS')
    assert declare(engine, start.solids)['status'] == 'accepted'
    scene = physics_world.scene_from_engine(engine)
    record, solids = edits.declared(engine)
    declared = digest(scene, physics_episode._edited_start(native, scene, hands, rate, declared=(engine.scene.regions, solids))[0])
    assert scene.digest == plain.digest and declared == scripted != untouched


@needs_intact
def test_the_sandbox_resumes_it_resets_to_it_and_rehearse_refuses_with_the_reason(start, tmp_path, monkeypatch):
    """The declaration as the last action of a saved package: the page is told of it, a Reset gives its state id again."""
    from test_surgical_episode_pause_reset import reset
    session = BridgeSession(tmp_path)
    try:
        opened = request(session, 'loadCase', path=str(INTACT))
        assert 'startEdits' not in opened['artifacts']
        entry = session.cases[opened['caseHash']]
        toolbox = json.loads(json.dumps(entry.artifacts['surgical_toolbox'], default=lambda v: dict(v) if hasattr(v, 'items') else list(v)))
        engine = start.engine.fork()
        assert declare(engine, start.solids)['status'] == 'accepted'
        branch = toolbox['branches'][toolbox['branchId']]
        saved = SurgicalEngine.snapshot(engine)
        branch.update(actions=saved['actions'], stateId=saved['stateId'])
        for key in ('checkpoint', 'history'):
            if key in saved:
                branch[key] = saved[key]
        toolbox['position'] = len(saved['actions'])
        summary = edits.summary(toolbox)
        assert summary['digest'] == engine.state[edits.PROPERTY]['digest'] and summary['solids'] == 3
        from dataclasses import replace
        from resectionlab.core import freeze_json
        session.cases[opened['caseHash']] = entry = replace(entry, artifacts=freeze_json({**entry.artifacts, 'surgical_toolbox': toolbox}))
        assert session._display_artifacts(entry)['startEdits'] == summary
        with pytest.raises(Exception, match='PREPARED_FIELD_SANDBOX_ONLY'):
            request(session, 'surgicalRehearsal', caseHash=opened['caseHash'], command='resumeSavedState', practiceHistory='selected')
        reply = request(session, 'surgicalRehearsal', caseHash=opened['caseHash'], command='resumeSavedState', practiceHistory='selected',
                        retainBaseline=True)
        assert reply['view']['stateId'] == saved['stateId']
        assert reset(session, opened['caseHash'], reply['branchId'])['view']['stateId'] == saved['stateId']
    finally:
        session.close()
