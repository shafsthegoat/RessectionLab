"""Frozen recorded display states: the bridge's own replies for one state, read back by the desktop stand-in."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from resectionlab.desktop_bridge import BridgeSession, _Request
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_environment import SCHEMA

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'


def run(session, op, **args):
    return session.execute(op, args, _Request('frozen-test'), lambda *unused: None)


@pytest.fixture
def two_state_case(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from qualify_bipolar_thermal import make_case
    from resectionlab.imaging import save_case
    case, scene = make_case()
    engine = SurgicalEngine(scene)
    for duration in (.1, .2):
        assert engine.step({'slot': 'left', 'operation': 'configure', 'duration': duration, 'mechanicsRevision': 2})['status'] == 'accepted'
    record = {'environmentSchema': SCHEMA, 'mapping': scene.regions, 'branchId': 'main', 'position': 2,
              'parents': {'main': None}, 'branches': {'main': engine.snapshot()}}
    package = tmp_path / 'two-state.ressectionlab'
    save_case(case, package, artifacts={'surgical_toolbox': record})
    session = BridgeSession(tmp_path / 'transfers')
    try:
        loaded = run(session, 'loadCase', path=str(package))
        yield session, package, loaded['caseHash']
    finally:
        session.close()


def template(tmp_path):
    path = tmp_path / 'requests.json'
    path.write_text(json.dumps({'schema': 'resectionlab.frozen-display-requests.v1',
                                'inspect': {'caseHash': '$caseHash', 'command': 'inspect', 'practiceHistory': 'selected'},
                                'seek': {'caseHash': '$caseHash', 'command': 'seek', 'expectedStateId': '$stateId', 'position': '$position',
                                         'practiceHistory': 'selected'},
                                'requests': [{'op': 'ping', 'args': {}}, {'op': 'listRuns', 'args': {'caseHash': '$caseHash'}}]}))
    return path


def test_frozen_state_holds_the_bridge_replies_of_one_position_and_restores_the_session(two_state_case, tmp_path, monkeypatch):
    session, package, case_hash = two_state_case
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from dump_drawn_material_state import FROZEN_SCHEMA, write_frozen_display_state
    before = run(session, 'surgicalRehearsal', caseHash=case_hash, command='inspect', practiceHistory='selected')
    assert before['position'] == 2
    expected = run(session, 'surgicalRehearsal', caseHash=case_hash, command='seek', expectedStateId=before['view']['stateId'],
                   position=1, practiceHistory='selected')
    run(session, 'surgicalRehearsal', caseHash=case_hash, command='seek', expectedStateId=expected['view']['stateId'],
        position=2, practiceHistory='selected')
    bundle = tmp_path / 'bundle'
    identity = write_frozen_display_state(session, bundle, 1, case_path=package, requests=template(tmp_path))
    assert identity['position'] == 1 and identity['stateId'] == expected['view']['stateId'] and identity['caseHash'] == case_hash
    assert identity['implementation'] and 'write_frozen_display_state' in identity['provenance']
    manifest = json.loads((bundle / 'manifest.json').read_text())
    assert manifest['schema'] == FROZEN_SCHEMA and 'not replay-verified' in manifest['label']
    ops = [(r['op'], r['args'].get('command')) for r in manifest['replies']]
    assert ops == [('loadCase', None), ('surgicalRehearsal', 'inspect'), ('ping', None), ('listRuns', None)]
    inspect = manifest['replies'][1]['events'][-1]['result']
    assert inspect['position'] == 1 and inspect['view']['stateId'] == expected['view']['stateId']
    assert all(e['event'] != 'progress' for r in manifest['replies'] for e in r['events'])
    # The caller's session is back where it was.
    after = run(session, 'surgicalRehearsal', caseHash=case_hash, command='inspect', practiceHistory='selected')
    assert after['position'] == 2 and after['view']['stateId'] == before['view']['stateId']
    # Every transfer array is stored by content hash.
    hashes = set()
    json.dumps(manifest, default=str)
    def walk(value):
        if isinstance(value, dict):
            if isinstance(value.get('path'), dict):
                hashes.add(value['path']['$frozenAsset'])
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    walk(manifest['replies'])
    assert hashes and all((bundle / 'assets' / h).exists() for h in hashes)
    with pytest.raises(ValueError, match='empty'):
        write_frozen_display_state(session, bundle, 1, case_path=package, requests=template(tmp_path))

    # The desktop stand-in bridge answers the renderer's inspect with exactly this reply.
    node = shutil.which('node')
    if node is None:
        pytest.skip('node is not installed')
    transfer = tmp_path / 'stand-in'
    transfer.mkdir()
    script = ("const {createFrozenBridge}=require(process.argv[1]);const out=[];"
              "createFrozenBridge({bundle:process.argv[2],transferDir:process.argv[3],write:e=>out.push(e)})"
              ".answer({id:'r',op:'surgicalRehearsal',args:{command:'inspect',practiceHistory:'selected',caseHash:process.argv[4]}});"
              "process.stdout.write(JSON.stringify(out.at(-1)));")
    reply = json.loads(subprocess.run([node, '-e', script, str(ROOT / 'desktop/electron/frozen-bridge.cjs'), str(bundle), str(transfer), case_hash],
                                      check=True, capture_output=True, text=True).stdout)
    assert reply['event'] == 'result' and reply['result']['view']['stateId'] == expected['view']['stateId']
    assert reply['result']['position'] == 1


def test_assembly_refuses_a_checkpoint_it_cannot_reproduce(two_state_case, tmp_path, monkeypatch):
    """An assembled state comes only from a checkpoint whose restored state id matches its record."""
    session, package, case_hash = two_state_case
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from dump_drawn_material_state import ASSEMBLED_LABEL, assemble_frozen_display_state
    assert 'not recorded bridge replies' in ASSEMBLED_LABEL and 'not replay-verified' in ASSEMBLED_LABEL
    live = run(session, 'surgicalRehearsal', caseHash=case_hash, command='inspect', practiceHistory='selected')
    package.with_suffix('.json').write_text(json.dumps({'finalId': live['view']['stateId'], 'position': live['position'],
                                                        'actions': live['timeline']}))
    # This fixture's scene is built by the test, not from the saved case, so its checkpoint cannot be restored
    # from the package alone: the assembler must refuse rather than write a state it did not reproduce.
    with pytest.raises(SystemExit, match='restored state id differs'):
        assemble_frozen_display_state(package, tmp_path / 'assembled', requests=template(tmp_path))
