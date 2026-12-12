"""Engine-speed stage 3: unchanged-world scopes, the rollback journal, the batched shaft recheck and forks.

Generated fixtures (the stepping-revision-2 fixture of
test_surgical_world_clock), plus one placed-object refusal on the local
CTRL_1277 run 9 checkpoint that skips when that data is absent. The real operation's
evidence (every recorded id, the dual-run journal check on every substep of
the frozen workloads) is in docs/rehearsal-performance.md.
"""
import copy
from pathlib import Path

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_engine as se
from resectionlab import surgical_rollback_journal as rollback_journal
from resectionlab import surgical_world_clock as world_clock
from resectionlab import surgical_world_state as world_state
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_rl_protection import GuardConfig, ProtectionAnnotation, ProtectionSet

from test_surgical_world_clock import act, cell, prepared, scene


@pytest.fixture
def narrow_only(monkeypatch):
    def force():
        monkeypatch.setattr(world_clock, '_flight_allowed', lambda *args: False)
    return force


@pytest.fixture
def verify_pins():
    previous = se._occupancy_pin_verify[0]
    se._occupancy_pin_verify[0] = True
    yield
    se._occupancy_pin_verify[0] = previous


def reference(monkeypatch, *names):
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name in names)


# ---------------------------------------------------------------------------
# Unchanged-world scopes (revision-free occupancy answers)


def counting(monkeypatch):
    calls = [0]
    original = SurgicalEngine._keyed_occupancy

    def keyed(self):
        calls[0] += 1
        return original(self)
    monkeypatch.setattr(SurgicalEngine, '_keyed_occupancy', keyed)
    return calls


def test_a_scope_keys_once_and_answers_with_the_keyed_owner(monkeypatch):
    engine = prepared()
    calls = counting(monkeypatch)
    keyed = engine.occupancy()
    calls[0] = 0
    with world_state.unchanged_world(engine):
        owners = {id(engine.occupancy()) for _ in range(5)}
        assert engine.touched_many(((np.array([14., 14., 20.]), np.array([14., 14., 30.]), 1.),)) is not None
    assert owners == {id(keyed)} and calls[0] == 1
    # Outside the scope every call keys again.
    engine.occupancy(); engine.occupancy()
    assert calls[0] == 3


def test_scopes_are_revision_2_only_and_follow_the_reference_switch(monkeypatch):
    legacy = prepared(revision=1)
    calls = counting(monkeypatch)
    with world_state.unchanged_world(legacy):
        legacy.occupancy(); legacy.occupancy()
    assert calls[0] == 2 and '_occupancy_pin' not in legacy.__dict__
    engine = prepared()
    reference(monkeypatch, world_state.PIN)
    calls[0] = 0
    with world_state.unchanged_world(engine):
        engine.occupancy(); engine.occupancy()
    assert calls[0] == 2


def cavity_cells():
    return [cell(14, 14, k) for k in range(28, 31)]


WRITERS = {
    # Each occupancy input, edited in place through the public state graph.
    'removed': lambda e: e.state['removed'].extend(cavity_cells()),
    'removed-replaced': lambda e: e.state.__setitem__('removed', sorted(e.state['removed'] + cavity_cells())),
    'holds': lambda e: e.state['holds'].__setitem__('left', {'cells': [cell(14, 14, 27)], 'origin': [0., 0., 0.],
                                                             'offset': [0, 0, -1]}),
    'detachedFragments': lambda e: e.state.setdefault('detachedFragments', []).append(
        {'cells': [cell(15, 15, 27)], 'origin': [0., 0., 0.], 'offset': [0, 0, -2]}),
    'brainShiftV1': lambda e: e.state.__setitem__('brainShiftV1', {'level': 0.}),
}


@pytest.mark.parametrize('writer', sorted(WRITERS))
def test_every_occupancy_input_edit_gives_a_fresh_owner_outside_scopes(writer):
    engine = prepared()
    before = engine.occupancy()
    WRITERS[writer](engine)
    assert engine.occupancy() is not before


@pytest.mark.parametrize('writer', sorted(WRITERS))
def test_a_writer_inside_a_scope_is_caught_by_the_verification(writer, verify_pins):
    engine = prepared()
    with world_state.unchanged_world(engine):
        engine.occupancy()
        WRITERS[writer](engine)
        with pytest.raises(RuntimeError, match='OCCUPANCY_PIN_STALE'):
            engine.occupancy()
    # After the scope the edit is seen.
    assert engine.occupancy() is not None


@pytest.mark.parametrize('writer', sorted(WRITERS))
def test_release_and_state_replacement_end_the_pin(writer, verify_pins):
    engine = prepared()
    with world_state.unchanged_world(engine):
        pinned = engine.occupancy()
        world_state.release(engine)
        WRITERS[writer](engine)
        assert engine.occupancy() is not pinned
    other = prepared()
    with world_state.unchanged_world(other):
        pinned = other.occupancy()
        other.state = copy.deepcopy(other.state)
        WRITERS[writer](other)
        assert other.occupancy() is not pinned


def test_deformation_edit_inside_a_scope_is_caught(verify_pins):
    engine = prepared()
    engine.state.setdefault('deformation', {})
    with world_state.unchanged_world(engine):
        engine.occupancy()
        engine.state['deformation'][str(cell(6, 6, 30))] = [0., 0., .6]
        with pytest.raises(RuntimeError, match='OCCUPANCY_PIN_STALE'):
            engine.occupancy()


def test_a_fork_does_not_inherit_its_parents_pin(verify_pins):
    engine = prepared()
    with world_state.unchanged_world(engine):
        pinned = engine.occupancy()
        fork = engine.fork()
        fork.state['removed'].extend(cavity_cells())
        with world_state.unchanged_world(fork):
            assert fork.occupancy() is not pinned
        world_state.release(fork)
        assert engine.occupancy() is pinned


def test_trajectories_with_pinned_scopes_verify_and_match_the_reference(monkeypatch, verify_pins):
    path = [(14., 14., 2.), (14., 7., 30.)]
    runs = []
    for names in ((), (world_state.PIN, 'shaft-recheck')):
        reference(monkeypatch, *names)
        engine = prepared()
        result = act(engine, 'move', path=path, duration=1.)
        runs.append((result, engine.state_id))
    assert runs[0] == runs[1]


# ---------------------------------------------------------------------------
# Journaled rollback (sparse copies and a redo journal)


@pytest.fixture
def journal_interval(monkeypatch):
    def use(interval):
        monkeypatch.setattr(rollback_journal, 'INTERVAL', interval)
    return use


def compare_rollbacks(monkeypatch, make, run):
    """Copy-per-substep reference, journal, and journal with the dual-run check: same results and ids."""
    with monkeypatch.context() as m:
        m.setattr(reference_paths, 'use_reference', lambda name: name == rollback_journal.REFERENCE)
        rollback_journal.reset_counters()
        engine = make()
        expected = (run(engine), engine.state_id)
        assert rollback_journal.counters()['journaled'] == 0
    rollback_journal.reset_counters()
    engine = make()
    assert (run(engine), engine.state_id) == expected
    journaled = rollback_journal.counters()
    rollback_journal.reset_counters()
    previous = rollback_journal.verify()
    rollback_journal.verify(True)
    try:
        engine = make()
        assert (run(engine), engine.state_id) == expected
    finally:
        rollback_journal.verify(previous)
    verified = rollback_journal.counters()
    return expected[0], journaled, verified


INTO_TISSUE = [(14., 14., 2.), (14., 7., 30.)]


@pytest.mark.parametrize('interval', [1, 3, 8, 10 ** 6])
@pytest.mark.parametrize('flight', [False, True])
def test_tissue_contact_refusal_restores_the_copy_state(monkeypatch, narrow_only, journal_interval, interval, flight):
    journal_interval(interval)
    if not flight:
        narrow_only()
    result, journaled, verified = compare_rollbacks(
        monkeypatch, prepared, lambda e: act(e, 'move', path=INTO_TISSUE, duration=1.))
    assert result['status'] == 'partial' and result['reason'].startswith('RETAINED_TISSUE_COLLISION')
    assert journaled['rollbacks'] == 1
    if interval >= 8:
        assert journaled['replayed'] >= 1 and journaled['checkpoints'] < journaled['journaled']
    assert verified['verified'] >= journaled['checkpoints'] and verified['rollbacks'] > verified['verified']


@pytest.mark.parametrize('flight', [False, True])
def test_tool_collision_refusal_restores_the_copy_state(monkeypatch, narrow_only, journal_interval, flight):
    journal_interval(10 ** 6)
    if not flight:
        narrow_only()
    result, journaled, _ = compare_rollbacks(monkeypatch, prepared, lambda e: act(e, 'move', pose=(27., 2., 2.), duration=.5))
    assert (result['reason'] or '').startswith('TOOL_COLLISION') and journaled['replayed'] >= 1


def test_injury_mode_admissions_and_rigid_refusals_restore_the_copy_state(monkeypatch, narrow_only, journal_interval):
    journal_interval(5)
    narrow_only()

    def run(engine):
        results = [act(engine, 'move', path=INTO_TISSUE, duration=1.)]
        results.append(act(engine, 'move', pose=(27., 2., 2.), duration=.5))
        return results
    results, journaled, _ = compare_rollbacks(monkeypatch, lambda: prepared(injury_mode=True), run)
    assert journaled['journaled'] > 0


def protected_engine():
    base = scene()
    mask = np.zeros(base.shape, bool)
    mask[13:16, 5:8, 20:23] = True
    protection = ProtectionSet(base, [ProtectionAnnotation.from_mask(
        base, 'brainstem', mask, provenance='Explicit synthetic test membership; no patient claim')], clearance_mm=0.)
    engine = SurgicalEngine(base, protection=protection, guard_config=GuardConfig())
    assert act(engine, 'configure', clockRevision=1)['status'] == 'accepted'
    assert act(engine, 'position', position={'preset': 'prone'})['status'] == 'accepted'
    assert act(engine, 'configure', steppingRevision=2)['status'] == 'accepted'
    for hand, x in (('left', 2.), ('right', 27.)):
        assert act(engine, 'exchange', hand=hand, instrument='dissector')['status'] == 'accepted'
        assert act(engine, 'place', hand=hand, pose=(x, 2., 2.))['status'] == 'accepted'
    # A legacy guard-partial restore turns the protected refusal into a rollback.
    engine._restoring_legacy_guard_partial = True
    return engine


def test_protected_structure_refusal_restores_the_copy_state(monkeypatch, journal_interval):
    journal_interval(10 ** 6)
    result, journaled, _ = compare_rollbacks(
        monkeypatch, protected_engine, lambda e: act(e, 'move', path=[(14., 6., 2.), (14., 6., 25.)], duration=1.))
    assert (result['reason'] or '').startswith('PROTECTED_STRUCTURE') and journaled['replayed'] >= 1


def test_revision_1_keeps_the_copy_per_substep(monkeypatch, narrow_only):
    rollback_journal.reset_counters()
    engine = prepared(revision=1)
    act(engine, 'move', path=INTO_TISSUE, duration=1.)
    assert rollback_journal.counters()['journaled'] == 0


def test_the_journal_restores_engine_attributes_as_the_copy_leaves_them(monkeypatch, narrow_only, journal_interval):
    journal_interval(10 ** 6)
    narrow_only()
    seen = []
    for names in ((rollback_journal.REFERENCE,), ()):
        reference(monkeypatch, *names)
        engine = prepared()
        act(engine, 'move', path=INTO_TISSUE, duration=1.)
        seen.append(sorted(name for name in engine.__dict__ if name not in ('_cell_cover_cache',)))
    assert seen[0] == seen[1]


# ---------------------------------------------------------------------------
# Batched shaft recheck


def test_batched_shaft_recheck_matches_the_per_envelope_loop(monkeypatch):
    """Deformation present and both shafts inserted: one batched query per tick, same ids and events."""
    runs = []
    for names in ((), ('shaft-recheck',)):
        reference(monkeypatch, *names)
        engine = prepared(injury_mode=True)
        engine.state['removed'] = sorted(engine.state['removed'] + [cell(i, j, 27) for i in range(10, 20) for j in range(10, 20)])
        results = [act(engine, 'move', pose=(14., 14., 24.), duration=.5),
                   act(engine, 'move', hand='right', pose=(16., 16., 24.), duration=.5),
                   act(engine, 'inspect', duration=1.)]
        assert engine.state.get('deformation') is not None
        runs.append((results, engine.state_id))
    assert runs[0] == runs[1]


# ---------------------------------------------------------------------------
# Forks and clones


def ledger_engine():
    engine = prepared(injury_mode=True)
    act(engine, 'move', path=INTO_TISSUE, duration=1.)
    engine.state['observations'].extend({'kind': 'generated', 'values': [float(i), [i, i + 1]]} for i in range(3))
    assert engine.state['injuryV1']['events'] and engine.state['observations']
    return engine


EDITS = [
    lambda e: act(e, 'move', pose=(14., 14., 10.), duration=.3),
    lambda e: e.state['observations'].append({'kind': 'edit'}),
    lambda e: e.state['observations'].pop(),
    lambda e: e.state['observations'].__setitem__(0, {'kind': 'replaced'}),
    lambda e: e.state['injuryV1']['events'].clear(),
    lambda e: e.state.__setitem__('observations', []),
    lambda e: e.state['removed'].append(cell(14, 14, 30)),
    lambda e: e.state['fluid'].clear(),
    lambda e: e.state['slots']['left']['position'].__setitem__(0, 1.),
    lambda e: e.actions.append({'slot': 'left', 'operation': 'inspect'}),
    lambda e: e.history.clear(),
]


@pytest.mark.parametrize('edit', range(len(EDITS)))
@pytest.mark.parametrize('method', ['fork', 'clone'])
def test_editing_a_fork_never_changes_its_parent_and_vice_versa(edit, method):
    parent = ledger_engine()
    child = getattr(parent, method)()
    assert child.state_id == parent.state_id and child.state == parent.state
    parent_id, parent_actions = parent.state_id, copy.deepcopy(parent.actions)
    EDITS[edit](child)
    assert parent.state_id == parent_id and parent.actions == parent_actions
    child = getattr(parent, method)()
    child_id, child_actions = child.state_id, copy.deepcopy(child.actions)
    EDITS[edit](parent)
    assert child.state_id == child_id and child.actions == child_actions


def test_a_clone_detaches_ledger_entries_and_a_fork_shares_them():
    parent = ledger_engine()
    clone, fork = parent.clone(), parent.fork()
    assert clone.state['observations'][0] is not parent.state['observations'][0]
    assert fork.state['observations'][0] is parent.state['observations'][0]
    assert fork.state['observations'] is not parent.state['observations']
    clone.state['observations'][0]['kind'] = 'edited in place'
    assert parent.state['observations'][0]['kind'] == 'generated'


def test_the_split_clone_copies_exactly_as_the_reference_clone(monkeypatch):
    parent = ledger_engine()
    parent.state['aliased'] = [parent.state['slots']['left']['position']] * 2
    split = parent.clone()
    reference(monkeypatch, 'clone-split')
    whole = parent.clone()
    assert split.state == whole.state and split.state_id == whole.state_id
    for engine in (split, whole):
        assert engine.state['aliased'][0] is engine.state['aliased'][1]
        assert engine.state['aliased'][0] is not parent.state['aliased'][0]


# ---------------------------------------------------------------------------
# Journal replay failures and refusal-time verification


@pytest.mark.parametrize('failure', [KeyError, TypeError, ValueError])
def test_a_journal_replay_that_raises_is_divergence_never_a_refusal(monkeypatch, narrow_only, journal_interval, failure):
    journal_interval(10 ** 6)
    narrow_only()
    original = rollback_journal.Journal.record

    def broken(self, replay, cost=1):
        def replay_raises():
            raise failure('replay state missing')
        original(self, replay_raises, cost)
    monkeypatch.setattr(rollback_journal.Journal, 'record', broken)
    engine = prepared()
    before, count = engine.state_id, len(engine.actions)
    with pytest.raises(rollback_journal.JournalDiverged, match='ROLLBACK_JOURNAL_REPLAY_REFUSED') as caught:
        act(engine, 'move', path=INTO_TISSUE, duration=1.)
    assert isinstance(caught.value.__cause__, failure) and failure.__name__ in str(caught.value)
    assert engine.state_id == before and len(engine.actions) == count  # Nothing published.


def test_verification_checks_the_state_restored_after_a_refused_partial_substep(monkeypatch, narrow_only,
                                                                               journal_interval):
    journal_interval(10 ** 6)
    narrow_only()
    previous = rollback_journal.verify()
    rollback_journal.verify(True)
    try:
        rollback_journal.reset_counters()
        engine = prepared()
        result = act(engine, 'move', path=INTO_TISSUE, duration=1.)
        assert result['status'] == 'partial' and rollback_journal.counters()['verifiedRefusals'] == 1
        # A rollback that loses a journaled substep only on a real refusal (clean-boundary checks replay the full
        # journal) is caught at the refusal, not silently published.
        original = rollback_journal.Journal.rollback

        def lossy(self, *, keep=False):
            if not keep:
                self.entries = self.entries[:-1]
            return original(self, keep=keep)
        monkeypatch.setattr(rollback_journal.Journal, 'rollback', lossy)
        with pytest.raises(rollback_journal.JournalDiverged, match='DIVERGED_AFTER_REFUSAL'):
            act(prepared(), 'move', path=INTO_TISSUE, duration=1.)
    finally:
        rollback_journal.verify(previous)


REAL_OPERATION = Path(__file__).resolve().parents[1] / 'testcases/outputs/surgical-realism-20261129/operation'


@pytest.mark.skipif(not (REAL_OPERATION / 'run9/haemostasis.ressectionlab').exists(),
                    reason='needs the local CTRL_1277 run 9 packages (testcases/, not in Git)')
def test_a_placed_object_refusal_on_the_real_case_restores_the_copy_state(monkeypatch):
    """A suction move into a placed dural retaining stay (operative scene, stepping revision 2): the journal
    rollback after the refused substep equals the per-substep copy, and the dual-run check verifies it."""
    from scripts.engine_segment_bench import expected_ids, load_package, start_from_checkpoint
    package = REAL_OPERATION / 'run9/last-accepted.ressectionlab'
    scene, record, _ = load_package(package)
    expected = expected_ids(package, record)

    def make():
        engine, start = start_from_checkpoint(scene, record, REAL_OPERATION / 'run9/haemostasis.ressectionlab', expected)
        world_clock.configure(engine, 10)
        for action in record['actions'][start:start + 3]:  # Place the suction and move it into the cavity.
            assert engine.step(action)['status'] == 'accepted'
        return engine

    def run(engine):
        stay = next(o for o in engine.state['operativeExposureV1']['objects'] if o['id'] == 'retaining-stay-2')
        slot = engine.state['slots']['left']
        result = engine.step({'slot': 'left', 'operation': 'move', 'duration': 1.,
                              'path': [{'position': slot['position'], 'quaternion': slot['quaternion']},
                                       {'position': stay['positionMm'], 'quaternion': slot['quaternion']}]})
        return {k: result[k] for k in ('status', 'reason', 'completedFraction', 'stateId')}
    result, journaled, verified = compare_rollbacks(monkeypatch, make, run)
    assert result['status'] == 'partial' and result['reason'] == 'OPERATIVE_PLACED_OBJECT_COLLISION:retaining-stay'
    assert journaled['replayed'] >= 1 and verified['verifiedRefusals'] == 1
