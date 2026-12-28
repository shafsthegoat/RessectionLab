"""Resident world state and native field tick of stepping revision 2 (surgical_world_state).

The Python world tick is the reference. Each comparison runs the same actions
twice, once with ``world-tick-native`` and ``world-state-resident`` selected
as references and once on the resident arrays and the native kernel, and
requires the same canonical state id after every world tick and the same
JSON graph (types, dict insertion order, float bits) at the end. Generated
fixtures always run; the real-head checkpoints are git-ignored local outputs
and their tests skip when absent. Without the optional ``_world_cpp``
extension the native comparisons skip and the reference path is checked.
"""
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_deformation_v2 as lattice
from resectionlab import surgical_world_clock as world_clock
from resectionlab import surgical_world_state as world_state
from resectionlab.surgical_engine import SurgicalEngine

import test_surgical_world_clock as clock_tests
from test_surgical_field_tick_speed import identical
from test_surgical_world_clock import act, cell, prepared

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = frozenset({world_state.NATIVE, world_state.RESIDENT})
native = pytest.mark.skipif(world_state.native_module() is None, reason='_world_cpp not built (build_world_native)')


@contextlib.contextmanager
def reference(names=REFERENCE):
    saved = reference_paths.use_reference
    reference_paths.use_reference = lambda name: name in names or saved(name)
    try:
        yield
    finally:
        reference_paths.use_reference = saved


@contextlib.contextmanager
def tick_ids(monkeypatch, sink):
    """Record the canonical state id after every world tick."""
    original = world_clock.world_tick

    def tick(engine, key):
        events = original(engine, key)
        sink.append(engine.state_id)
        return events
    monkeypatch.setattr(world_clock, 'world_tick', tick)
    try:
        yield
    finally:
        monkeypatch.setattr(world_clock, 'world_tick', original)


def wet(engine, seed):
    """Liquid and debris over the cavity, some over capacity, some inside tissue, some on the boundary."""
    rng = np.random.default_rng(seed)
    fluid, debris = engine.state['fluid'], engine.state['debris']
    for _ in range(140):
        i, j, k = int(rng.integers(8, 22)), int(rng.integers(8, 22)), int(rng.integers(18, 30))
        key = str(cell(i, j, k))
        volume = float(rng.choice([rng.uniform(.01, .9), rng.uniform(1., 3.5)]))
        fluid[key] = fluid.get(key, 0.) + volume
        engine.state['fluidAddedMm3'] += volume
        if rng.random() < .5:
            debris[key] = debris.get(key, 0.) + float(rng.uniform(.0, .4))
    for k in (0, 1):  # liquid on the grid boundary in free space escapes on overflow
        key = str(cell(0, 15, k))
        fluid[key] = 2.5; engine.state['fluidAddedMm3'] += 2.5
        debris[key] = .3
    engine.state['debrisMm3'] = sum(debris.values())


def run_pair(monkeypatch, make, actions):
    """Reference and resident runs of ``actions``; ids after every world tick and the final engines."""
    runs = []
    for names in (REFERENCE, frozenset()):
        ids = []
        engine = make()
        with reference(names), tick_ids(monkeypatch, ids):
            results = [action(engine) for action in actions]
        runs.append((ids, results, engine))
    (ref_ids, ref_results, ref_engine), (ids, results, engine) = runs
    assert ref_ids and ids == ref_ids
    assert results == ref_results
    identical(ref_engine.state, engine.state)
    return ref_engine, engine


@native
@pytest.mark.parametrize('seed', range(6))
def test_native_tick_is_bit_identical_on_generated_wet_fields(monkeypatch, seed):
    def make():
        engine = prepared()
        wet(engine, seed)
        return engine
    before = world_state.counters()['nativeTicks']
    _, engine = run_pair(monkeypatch, make, [
        lambda e: act(e, 'inspect', duration=1.),
        lambda e: act(e, 'move', pose=(14., 14., 2.), duration=.7),
        lambda e: act(e, 'inspect', duration=.5)])
    assert world_state.counters()['nativeTicks'] - before >= 20
    assert engine.state['fluidEscapedMm3'] > 0  # the boundary escape ran


@native
def test_native_tick_matches_with_suction_and_irrigation_between_ticks(monkeypatch):
    """Legacy writers act at contact substeps between world ticks; the next tick sees their writes."""
    def make():
        engine = prepared()
        wet(engine, 11)
        assert act(engine, 'exchange', hand='right', instrument='frazier_suction')['status'] == 'accepted'
        return engine
    target = (14., 14., 22.)
    run_pair(monkeypatch, make, [
        lambda e: act(e, 'move', hand='right', pose=target, duration=.6),
        lambda e: act(e, 'apply', hand='right', duration=.8),
        lambda e: act(e, 'withdraw', hand='right', pose=(27., 2., 2.), duration=.4),
        lambda e: act(e, 'inspect', duration=.6)])


@native
def test_writes_between_ticks_and_rollback_are_never_stale(monkeypatch):
    """Direct legacy writes, a replaced field dict and a restored checkpoint all reach the next tick."""
    def mutate(engine):
        fluid, debris = engine.state['fluid'], engine.state['debris']
        first = next(iter(fluid))
        fluid[first] += .75                       # update in place
        fluid.pop(next(iter(reversed(fluid))))     # a pop (suction/CUSA uptake)
        fluid[str(cell(15, 15, 24))] = 1.25         # an insert (irrigation)
        debris[str(cell(15, 15, 24))] = .2
        engine.state['debrisMm3'] = sum(debris.values())
        return act(engine, 'inspect', duration=.3)

    def replace(engine):
        engine.state['fluid'] = dict(reversed(list(engine.state['fluid'].items())))  # new object, new order
        return act(engine, 'inspect', duration=.3)

    def rollback(engine):
        saved = json.loads(json.dumps(engine.state))
        act(engine, 'inspect', duration=.4)
        engine.state = saved                        # whole-state restore, as a refused substep does
        return act(engine, 'inspect', duration=.3)

    def make():
        engine = prepared()
        wet(engine, 5)
        return engine
    run_pair(monkeypatch, make, [lambda e: act(e, 'inspect', duration=.3), mutate, replace, rollback])


@native
def test_the_tick_rewrites_the_field_dicts_in_place():
    engine = prepared()
    wet(engine, 2)
    fluid, debris = engine.state['fluid'], engine.state['debris']
    assert world_state.field_laws(engine, engine.occupancy(), engine.scene.voxel_mm3, .1)
    assert engine.state['fluid'] is fluid and engine.state['debris'] is debris
    assert all(type(k) is str and type(v) is float for k, v in fluid.items())
    assert engine.state['debrisMm3'] == sum(debris.values())


def test_forks_are_isolated():
    parent = prepared()
    wet(parent, 3)
    act(parent, 'inspect', duration=.3)
    before = parent.state_id
    fork = parent.clone()
    act(fork, 'inspect', duration=1.)
    assert fork.state_id != before and parent.state_id == before
    if world_state.native_module() is not None:
        assert world_state.resident(fork) is not world_state.resident(parent)
        # Scene tables (grid, memo raster, label tables) are shared, not copied.
        assert world_state.tables(fork.scene) is world_state.tables(parent.scene)
    act(parent, 'inspect', duration=1.)
    assert parent.state_id == fork.state_id


def test_reference_runs_when_the_extension_is_absent(monkeypatch):
    engine = prepared()
    wet(engine, 4)
    expected = engine.clone()
    with reference():
        act(expected, 'inspect', duration=.8)
    monkeypatch.setattr(world_state, 'native_module', lambda: None)
    act(engine, 'inspect', duration=.8)
    assert engine.state_id == expected.state_id


def test_revision_1_never_touches_the_resident_state(monkeypatch):
    called = []
    monkeypatch.setattr(world_state, 'field_laws', lambda *a, **k: called.append(1) or False)
    monkeypatch.setattr(world_state, 'blocking_lut', lambda *a, **k: called.append(2))
    engine = prepared(revision=1)
    wet(engine, 1)
    act(engine, 'move', pose=(14., 14., 2.), duration=.7)
    act(engine, 'inspect', duration=.5)
    assert not called and '_world_state_resident' not in engine.__dict__


def test_lattice_obstacle_table_matches_isin():
    engine = prepared()
    shape = engine.scene.shape
    rng = np.random.default_rng(0)
    blocking = np.array([1], dtype=engine.scene.labels.dtype)
    removed = np.sort(rng.choice(np.prod(shape), 4000, replace=False)).astype(np.int64)
    for trial in range(200):
        vox = np.column_stack([rng.integers(0, n, 64) for n in shape])
        inside = np.ones(len(vox), bool)
        with reference():
            expected = lattice._obstacle_collision(engine, vox, inside, removed, blocking)
        assert lattice._obstacle_collision(engine, vox, inside, removed, blocking) == expected
        if trial % 2:
            # The same samples with every blocked one removed: no collision.
            cells = np.ravel_multi_index(vox.T, shape)
            removed = np.union1d(removed, cells)


def test_world_clock_rate_is_a_declared_parameter():
    engine = SurgicalEngine(clock_tests.scene())
    assert act(engine, 'configure', clockRevision=1)['status'] == 'accepted'
    for bad in (0, 1001, 40., '40'):
        result = act(engine, 'configure', steppingRevision=2, worldClockHz=bad)
        assert result['status'] == 'rejected' and result['reason'] == 'INVALID_WORLD_RATE'
    assert act(engine, 'inspect', worldClockHz=40)['reason'] == 'INVALID_STEPPING_REVISION'
    result = act(engine, 'configure', steppingRevision=2, worldClockHz=40)
    assert result['events'][-1] == {'kind': 'stepping_revision_enabled', 'revision': 2, 'worldRateHz': 40}
    assert world_clock.descriptor(engine)['worldRateHz'] == 40
    default = SurgicalEngine(clock_tests.scene())
    act(default, 'configure', clockRevision=1)
    assert act(default, 'configure', steppingRevision=2)['events'][-1]['worldRateHz'] == world_clock.RATE_HZ


_SCRIPT = '''
import sys
sys.path[:0] = [{tests!r}]
import test_surgical_world_state as t
from test_surgical_world_clock import act, prepared
engine = prepared(); t.wet(engine, 9)
act(engine, 'inspect', duration=1.); act(engine, 'move', pose=(14., 14., 2.), duration=.7)
print(engine.state_id)
'''


def test_determinism_across_two_processes():
    ids = []
    for _ in range(2):
        out = subprocess.run([sys.executable, '-c', _SCRIPT.format(tests=str(ROOT / 'tests'))], cwd=ROOT,
                             capture_output=True, text=True, check=True)
        ids.append(out.stdout.strip().splitlines()[-1])
    engine = prepared(); wet(engine, 9)
    act(engine, 'inspect', duration=1.); act(engine, 'move', pose=(14., 14., 2.), duration=.7)
    assert ids[0] == ids[1] == engine.state_id


# ---------------------------------------------------------------------------
# Real-head checkpoints (git-ignored local outputs).

OPERATION = ROOT / 'testcases/outputs/surgical-realism-20261129/operation'
PACKAGE = OPERATION / 'run9/last-accepted.ressectionlab'
# Workloads C, D, B and E of engine-speed-20261130: the first six recorded
# actions, or all of them with RESECTIONLAB_WORLD_STATE_FULL=1.
FULL = bool(os.environ.get('RESECTIONLAB_WORLD_STATE_FULL'))
CHECKPOINTS = {'stage-4-wet': (OPERATION / 'run8/stage-4-wet.ressectionlab', 15 if FULL else 6),
               'stage-5-controlled': (OPERATION / 'run8/stage-5-controlled.ressectionlab', 15 if FULL else 6),
               'first-cusa-contact': (OPERATION / 'run8/first-cusa-contact.ressectionlab', 15 if FULL else 6),
               'haemostasis': (OPERATION / 'run9/haemostasis.ressectionlab', 9 if FULL else 6)}


@native
@pytest.mark.parametrize('name', sorted(CHECKPOINTS))
def test_real_checkpoint_ids_agree_after_every_world_tick(monkeypatch, name):
    checkpoint, count = CHECKPOINTS[name]
    if not (PACKAGE.exists() and checkpoint.exists()):
        pytest.skip('real-head checkpoints are local git-ignored outputs')
    sys.path.insert(0, str(ROOT / 'scripts'))
    try:
        from engine_segment_bench import _step, expected_ids, load_package, start_from_checkpoint
    finally:
        sys.path.remove(str(ROOT / 'scripts'))
    scene, record, _ = load_package(PACKAGE)
    base, start = start_from_checkpoint(scene, record, checkpoint, expected_ids(PACKAGE, record))
    world_clock.configure(base)
    legacy, historical = set(record.get('legacyGuardPartialActions', [])), 'hardConstraintPolicy' not in record
    actions = [lambda e, i=i: _step(e, record['actions'][i], historical, i, legacy) for i in range(start, start + count)]
    ref_engine, engine = run_pair(monkeypatch, base.clone, actions)
    assert engine.state_id == ref_engine.state_id
