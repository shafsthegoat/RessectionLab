"""Step events never alias the shared append-only ledgers (observations are shared with forks and rollback copies).

A caller that edits an event it was handed must not change the engine's state id, a fork, or a fork's ledger.
Generated grids only.
"""
import numpy as np

from resectionlab import surgical_navigation as navigation
from resectionlab.surgical_effects import apply_effect, initialize_effect_state
from resectionlab.surgical_engine import SurgicalEngine
from tests.test_surgical_functional_mapping import cell, scene as mapping_scene
from tests.test_surgical_navigation import pointer_actions, small_scene


def _mutate(event):
    event['kind'] = 'edited by caller'
    for value in event.values():
        if isinstance(value, list):
            value.append('edited')


def test_a_mapping_event_is_a_detached_copy_of_its_observation():
    engine = SurgicalEngine(mapping_scene())
    initialize_effect_state(engine)
    tip = (15, 10, 10)
    engine.state['slots']['left'].update(instrument='subcortical_probe', parameters={'amplitudeMa': 8.})
    events = apply_effect(engine, 'left', 'apply', [cell(*tip)], np.asarray(tip, float), [0, 0, 0, 1], 1)
    ledger = engine.state['observations'][-1]
    assert events[0] == ledger and events[0] is not ledger
    fork = engine.fork()
    before, fork_before = engine.state_id, fork.state_id
    _mutate(events[0])
    assert engine.state_id == before and fork.state_id == fork_before
    assert engine.state['observations'][-1]['kind'] != 'edited by caller'


def test_a_navigation_event_returned_by_step_does_not_edit_the_ledger_or_a_fork():
    engine = SurgicalEngine(small_scene(navigationV1=navigation.default_property(seed=3)))
    results = [engine.step(action) for action in pointer_actions(np.array([11.5, 11.5, 8.]))]
    assert [r['status'] for r in results] == ['accepted'] * 3
    event = next(e for e in results[-1]['events'] if e.get('kind') == 'navigation')
    assert event == engine.state['observations'][-1] and event is not engine.state['observations'][-1]
    fork = engine.fork()
    before, fork_before = engine.state_id, fork.state_id
    _mutate(event)
    assert engine.state_id == before and fork.state_id == fork_before == results[-1]['stateId']
    assert fork.state['observations'][-1]['kind'] == 'navigation'
