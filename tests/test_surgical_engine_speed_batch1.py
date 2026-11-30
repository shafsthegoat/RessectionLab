"""Engine-speed batch 1: exact equality with the reference paths.

Each optimisation keeps its earlier implementation reachable through
``reference_paths.use_reference`` (``RESECTIONLAB_REFERENCE_PATHS=rollback,digest,
shared-observations,metrics`` selects them in a fresh process). These tests
run the same small fixtures both ways and compare results, snapshots and state
ids byte for byte, including forced mid-stroke rollbacks that append to the
append-only ledgers (observations, injury events, navigation readings).
"""
import copy
import json
import math

import numpy as np
import pytest

import resectionlab.surgical_engine as module
from resectionlab import native_backend, reference_paths
from resectionlab import surgical_injury as injury
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile
from resectionlab.surgical_scene import SurgicalScene


def encoded(value):
    return json.dumps(value, separators=(',', ':'), allow_nan=False)


BATCH1_PATHS = frozenset({'rollback', 'digest', 'shared-observations', 'metrics'})


def reference(patch, names=BATCH1_PATHS):
    original = reference_paths.use_reference
    patch.setattr(reference_paths, 'use_reference', lambda name: name in names or original(name))


def scene(*, injury_mode=False, kind='speed-batch1-engineering-fixture'):
    labels = np.zeros((32, 24, 24), np.uint16)
    labels[17:20, 7:10, 8] = 1; labels[8, 8, 8] = 1
    properties = {'tissuePhysicsV2': default_profile()}
    if injury_mode:
        properties[injury.PROPERTY] = injury.default_profile()
    return SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'bone', 'material': 'bone'}],
                         {'kind': kind}, properties)


class LedgerFailure(SurgicalEngine):
    """Appends to every append-only ledger in each substep, then may fail late."""
    fail_at = None

    def _physical_substep(self, *args):
        events = super()._physical_substep(*args)
        number = len(self.state['observations'])
        self.state['observations'].append({'kind': 'test-ledger', 'n': number, 'nested': {'cells': [number, -0.]}})
        if 'injuryV1' in self.state:
            self.state['injuryV1']['events'].append({'kind': 'test-event', 'n': number, 'structures': []})
        if self.fail_at is not None and self.state['elapsedSeconds'] >= self.fail_at:
            raise ValueError('TEST_LATE_DOMAIN_FAILURE')
        return events


def pose(x, z):
    return {'position': [x, 8., z], 'quaternion': [0., 0., 0., 1.]}


def prepared(injury_mode=False):
    engine = LedgerFailure(scene(injury_mode=injury_mode))
    for action in ({'slot': 'left', 'operation': 'place', 'duration': .1, 'pose': pose(8., 2.),
                    'parameters': {'radiusMm': .6}},
                   {'slot': 'left', 'operation': 'move', 'duration': .5, 'pose': pose(8., 5.)}):
        assert engine.step(action)['status'] == 'accepted'
    assert len(engine.state['observations']) > 3
    return engine


@pytest.mark.parametrize('injury_mode,native', [(False, True), (False, False), (True, True)])
@pytest.mark.parametrize('failure', ['first', 'later', 'none'])
def test_forced_rollback_restores_shared_ledgers_exactly(monkeypatch, injury_mode, native, failure):
    # Injury mode, or no compiled module, runs the Python substep loop that
    # owns the shared rollback; otherwise the compiled trajectory calls the
    # unchanged full-copy _microstep_checkpoint.
    if not native:
        monkeypatch.setattr(native_backend, '_module', None)
    current = prepared(injury_mode); expected_engine = current.clone()
    before = encoded(current.snapshot())
    for engine in (current, expected_engine):
        engine.fail_at = (None if failure == 'none' else
                          engine.state['elapsedSeconds'] + (.05 if failure == 'first' else .25))
    action = {'slot': 'left', 'operation': 'move', 'duration': .6, 'pose': pose(8., 7.)}
    ledger = current.state['observations']; entries = list(ledger)
    actual = current.step(action)
    with monkeypatch.context() as patch:
        reference(patch)
        expected = expected_engine.step(action)
    assert encoded(actual) == encoded(expected)
    assert encoded(current.snapshot()) == encoded(expected_engine.snapshot())
    assert current.state_id == expected_engine.state_id == actual['stateId']
    if failure == 'first':
        assert actual['status'] == 'rejected' and encoded(current.snapshot()) == before
    elif failure == 'later':
        assert actual['status'] == 'partial' and actual['reason'] == 'TEST_LATE_DOMAIN_FAILURE'
    # The source engine's ledger and its entries are untouched by the transaction.
    if failure == 'first':
        assert current.state['observations'] is ledger
    assert all(a is b for a, b in zip(ledger, entries)) and len(ledger) >= len(entries)
    # Continuation after the rollback stays identical.
    current.fail_at = expected_engine.fail_at = None
    follow = {'slot': 'left', 'operation': 'inspect', 'duration': .3}
    actual = current.step(follow)
    with monkeypatch.context() as patch:
        reference(patch)
        expected = expected_engine.step(follow)
    assert encoded(actual) == encoded(expected)
    assert encoded(current.snapshot()) == encoded(expected_engine.snapshot())


def test_rollback_after_ledger_replacement_and_pop(monkeypatch):
    class Replacing(LedgerFailure):
        def _physical_substep(self, *args):
            events = SurgicalEngine._physical_substep(self, *args)
            if self.fail_at is not None and self.state['elapsedSeconds'] >= self.fail_at:
                self.state['observations'].pop()
                self.state['observations'] = self.state['observations'] + [{'kind': 'replaced'}]
                raise ValueError('TEST_LATE_DOMAIN_FAILURE')
            return events
    results = []
    for use_reference in (False, True):
        engine = Replacing(scene(injury_mode=True))
        engine.step({'slot': 'left', 'operation': 'place', 'duration': .1, 'pose': pose(8., 2.),
                     'parameters': {'radiusMm': .6}})
        engine.state['observations'].extend([{'kind': 'seed', 'n': 1}, {'kind': 'seed', 'n': 2}])
        engine.fail_at = engine.state['elapsedSeconds'] + .25
        with monkeypatch.context() as patch:
            if use_reference: reference(patch)
            result = engine.step({'slot': 'left', 'operation': 'move', 'duration': .6, 'pose': pose(8., 7.)})
        results.append((encoded(result), encoded(engine.snapshot())))
        assert [row['kind'] for row in engine.state['observations']] == ['seed', 'seed']
    assert results[0] == results[1]


def test_stock_checkpoint_replacement_keeps_the_reference_rollback(monkeypatch):
    calls = []
    def counting(state, *args):
        calls.append(1)
        return copy.deepcopy(state)
    monkeypatch.setattr(module, '_microstep_checkpoint', counting)
    engine = prepared(injury_mode=True)
    assert calls  # Any replaced checkpoint helper still owns every substep.


def digests_equal(value):
    fast = module._chunked_owned_digest(value)
    assert fast is not None
    assert fast == module._owned_digest(value)
    return fast


def test_chunked_digest_matches_owned_digest_on_large_and_unusual_graphs():
    observation = lambda n: {'kind': 'surface-fluid-inspection', 'n': n, 'before': {'columns': list(range(120)),
                             'pools': [{'ij': [n, n + 1], 'v': n / 7.}]}, 'after': {'columns': [-0., 1e-310, 2.5e300]}}
    state = {'observations': [observation(n) for n in range(700)], 'removed': list(range(6000)),
             'fluid': {str(n): n / 3. for n in range(3000)}, 'é☃': ['\x00 "quoted" \\  '],
             'empty': {}, 'nothing': [], 'flag': True, 'none': None, 'big': 2**80, 'tuple': (1, 2.5, 'x')}
    value = {'scene': 'sha256:abc', 'state': state, 'protectionContract': 'sha256:def'}
    # More items than the native writer accepts in one call (65,536).
    assert len(state['observations']) * 130 + len(state['removed']) > 65536
    digests_equal(value)
    # NumPy scalars inside a field and inside one observation entry.
    state['operativeExposureV1'] = {'objects': [{'surfaceOffsetMm': np.float64(.25), 'n': np.int64(3)}]}
    state['observations'][5]['nested'] = [np.float32(.5), np.bool_(True)]
    digests_equal(value)


@pytest.mark.parametrize('bad', [{1: 'integer key'}, {'x': float('nan')}, {'x': object()}])
def test_chunked_digest_declines_where_the_reference_raises_or_converts(bad):
    value = {'scene': 's', 'state': {'observations': [bad] * 70, 'ok': 1}}
    assert module._chunked_owned_digest(value) is None


@pytest.mark.parametrize('injury_mode', [False, True])
def test_state_ids_and_previews_match_reference_across_a_fixture(monkeypatch, injury_mode):
    actions = [
        {'slot': 'left', 'operation': 'place', 'duration': .1, 'pose': pose(18., 4.),
         'parameters': {'radiusMm': 1.5, 'rpm': 80000., 'forceN': 20.}},
        {'slot': 'left', 'operation': 'apply', 'duration': 3., 'pose': pose(18., 10.)},
        {'slot': 'left', 'operation': 'apply', 'duration': 3., 'pose': pose(18., 10.)},
        {'slot': 'left', 'operation': 'withdraw', 'duration': .1},
        {'slot': 'right', 'operation': 'exchange', 'instrument': 'frazier_suction', 'duration': .1},
        {'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': pose(18., 4.),
         'parameters': {'radiusMm': .5, 'forceN': 0., 'flowMm3PerSecond': 1.}},
        {'slot': 'right', 'operation': 'move', 'duration': 1., 'pose': pose(18., 8.)},
        {'slot': 'right', 'operation': 'activate', 'duration': .3, 'parameters': {'radiusMm': 2.}},
        {'slot': 'right', 'operation': 'move', 'duration': .5, 'pose': pose(18., 30.)},
    ]
    fast = SurgicalEngine(scene(injury_mode=injury_mode))
    slow = SurgicalEngine(fast.scene)
    for action in actions:
        preview = fast.preview(action, include_view=False)
        actual = fast.step(action)
        with monkeypatch.context() as patch:
            reference(patch)
            expected_preview = slow.preview(action, include_view=False)
            expected = slow.step(action)
            expected_id = slow.state_id
        assert encoded(preview) == encoded(expected_preview)
        assert encoded(actual) == encoded(expected)
        assert fast.state_id == expected_id == actual['stateId']
        assert encoded(fast.snapshot()) == encoded(slow.snapshot())
        assert encoded(fast.metrics()) == encoded(slow.metrics())


def test_chunked_digest_declines_a_replaced_json_encoder_without_touching_it(monkeypatch):
    calls = []
    def changed_default(self):
        calls.append('default lookup')
        return lambda value: None
    monkeypatch.setattr(json.JSONEncoder, 'default', property(changed_default))
    value = {'scene': 's', 'state': {'observations': [{'n': n} for n in range(70)]}}
    assert module._chunked_owned_digest(value) is None
    assert calls == []


def test_transition_clone_shares_ledger_entries_but_not_the_ledger():
    engine = prepared()
    ledger = engine.state['observations']; entries = list(ledger)
    candidate = engine._transition_clone()
    assert candidate.state['observations'] is not ledger
    assert all(a is b for a, b in zip(candidate.state['observations'], entries))
    candidate.state['observations'].append({'kind': 'candidate-only'})
    assert len(ledger) == len(entries)
    detached = engine.clone()  # The public clone still detaches every entry.
    assert all(a is not b for a, b in zip(detached.state['observations'], entries))
    assert encoded(detached.state) == encoded(engine.state)


def test_operative_body_owner_map_is_built_once_per_scene():
    from resectionlab.surgical_engine import _operative_body_owners
    bodies = {'scalp': {'cells': [3, 1]}, 'bone': {'cells': [7]}}
    class Scene:
        properties = {'operativeExposureV1': {'bodies': bodies}}
    first = _operative_body_owners(Scene)
    assert first == {3: 'scalp', 1: 'scalp', 7: 'bone'}
    assert _operative_body_owners(Scene) is first
