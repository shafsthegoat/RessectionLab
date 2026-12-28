"""A generated chronological grip receipt with an un-targeted release revision."""
import json
from pathlib import Path
import sys

import pytest

from test_surgical_live_loop import grip_client, grip_intent, run_loop  # noqa: F401
from test_surgical_view_delta import merge, wire

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from verify_live_manipulation import Mismatch, digest, verify  # noqa: E402


def generate_receipt(client, tmp_path, intent, release_after):
    initial = wire(client.held)
    summary, display = run_loop(client, [{'quantum': 0, 'seq': 1, 'intent': intent},
                                         {'quantum': release_after, 'seq': 2, 'intent': None}], quantum=.1)
    frames, last_cells, full = [], [], initial
    for shown in display.shown:
        full = merge(full, wire(shown['reply']))
        view = full['view']
        hand = view['slots']['left']
        cells = view['holds'].get('left', {}).get('cells', [])
        deformation = view.get('deformation') or {}
        frame = {**{key: shown[key] for key in ('loopId', 'quantum', 'stateId', 'inputSeq', 'operation')},
                 'fenceAt': shown['quantum'] * 100.,
                 'tool': {key: hand[key] for key in ('instrument', 'position', 'quaternion', 'inserted')},
                 'recorded': {'subSamples': None, 'cells': len(view['removed']), 'liquid': None}}
        if intent['kind'] == 'grip':
            grip = {'slot': 'left', 'active': hand['active'], 'cells': cells,
                    'deformationMm': [deformation.get(str(cell)) for cell in cells]}
            if shown['operation'] == 'deactivate':
                grip['releasedCells'] = last_cells
                grip['releasedDeformationMm'] = [deformation.get(str(cell)) for cell in last_cells]
            last_cells = cells or last_cells
            frame['grip'] = grip
        frames.append(frame)

    source = tmp_path / 'grip.ressectionlab'
    receipt = tmp_path / 'live.json'
    state = initial['view']['stateId']
    observation = {'schema': 'resectionlab.live-practice-measurement.v1', 'source': str(source),
                   'sourceSha256': digest(source), 'resume': {'position': initial['position'], 'stateId': state},
                   'ipc': [], 'manipulation': [{'shown': frames}],
                   'liveInputs': [{'loopId': summary['loopId'], 'seq': 2, 'intent': None, 'release': True}],
                   'loops': [{**summary, 'requestId': summary['loopId'], 'started': 0,
                              'request': {'expectedStateId': state, 'seq': 1, 'intent': intent}}]}
    receipt.write_text(json.dumps(observation))
    return receipt, observation, frames, summary


def test_grip_oracle_replays_held_and_released_vectors(grip_client, tmp_path):
    receipt, observation, frames, summary = generate_receipt(grip_client, tmp_path, grip_intent(grip_client), 5)
    assert frames[-1]['grip']['releasedCells']
    assert frames[-1]['grip']['releasedDeformationMm'][0] is not None
    result = verify(receipt, None, set(), tmp_path)
    assert result['liveQuanta'] == 6
    assert result['gripViewsChecked'] == result['renderedFramesChecked'] == len(frames)
    assert result['terminalState'] == summary['stateId']
    assert result['gripTerminals'][0]['neutralized'] is True
    assert result['actions'][-1]['grip'] == frames[-1]['grip']

    frames[-1]['grip']['releasedDeformationMm'][0][0] += .001
    receipt.write_text(json.dumps(observation))
    with pytest.raises(Mismatch, match='released displacement'):
        verify(receipt, None, set(), tmp_path)


def test_steer_oracle_verifies_a_receipt_without_grip_fields(grip_client, tmp_path):
    intent = {**grip_intent(grip_client), 'kind': 'steer', 'parameters': {}}
    receipt, _, frames, summary = generate_receipt(grip_client, tmp_path, intent, 3)
    result = verify(receipt, None, set(), tmp_path)
    assert result['liveQuanta'] == len(summary['quanta']) > 0
    assert all(action['operation'] == 'move' for action in result['actions'])
    assert result['renderedFramesChecked'] == len(frames)
    assert result['gripViewsChecked'] == 0
    assert result['gripTerminals'] == []
    assert result['terminalState'] == summary['stateId']
