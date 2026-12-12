"""Journaled rollback of stepping revision 2: sparse checkpoints and a redo journal.

Revision 1 copies the rollback state (``surgical_engine._shared_ledger_checkpoint``)
before every contact substep, although a refusal ends the action, so at most
one of those copies per action is ever restored. Revision 2 keeps the copy
only every ``INTERVAL`` cost units and journals what ran since: each accepted
narrow-phase substep (its pose, orientation and articulation index) and each
free-flight run (its poses and sweeps). A refusal restores the last copy and
re-executes the journal, which leaves exactly the state the per-substep copy
would have restored, because a substep is a deterministic function of the
state and its journaled arguments (the recorded state ids of every replayed
operation rest on the same determinism).

Why a redo journal and not an undo log of writes: a substep writes through
more than ninety modules (instrument effects, injury, exposure, lattice,
vessels, fields, heat, drilling, suction, dressings), often through aliases
(``removed = state['removed']; removed.append``) and by replacing containers
(``state['removed'] = sorted(...)``). An undo log has to see every one of those
writes; one it misses corrupts the restored state silently. The redo journal
records nothing about writes, so there is nothing to miss: its only premise
is determinism, which the dual-run check below tests on every substep.

Engine attributes: the copy-based rollback restores ``engine.state`` only, so
attributes a refused substep set (per-substep power queues, injury dedupe
sets, keyed caches) stay as the refused substep left them. After the replay
the journal puts every attribute back to exactly those values, so the engine
object is as the copy-based rollback leaves it (caches mutated in place by the
replay hold only keyed, state-derived entries).

Verification: ``RESECTIONLAB_VERIFY_ROLLBACK_JOURNAL=1`` (or ``verify(True)``)
makes every journaled substep also take the reference copy, force a journal
rollback on the live engine, and assert that the journal-restored state id is
the copy's. The run then continues on the live objects (whose shared ledgers
now hold the replayed entries), so a verified run's later ids are compared
with the unverified run's as well. A real refusal is checked too: the state
the journal restores after a refused, partly executed substep (or free-flight
run) must have the id of the reference copy taken before that substep, so
writes the refused substep made before raising cannot survive the rollback.

A journal replay that raises anything (not only ``ValueError``) is
non-determinism, never a refusal: it is raised as ``JournalDiverged`` (a
``RuntimeError``, which ``SurgicalEngine._prepare_step`` does not turn into a
rejected action) with the cause chained. A cancellation check failing during
the replay is passed through unchanged.
``RESECTIONLAB_REFERENCE_PATHS=rollback-journal`` (or a replaced checkpoint
helper, or the ``rollback`` reference) keeps the per-substep copy.
"""
from __future__ import annotations

import os

from . import reference_paths

REFERENCE = 'rollback-journal'
INTERVAL = 8

_verify = [os.environ.get('RESECTIONLAB_VERIFY_ROLLBACK_JOURNAL', '') not in ('', '0')]
_counters = {'checkpoints': 0, 'journaled': 0, 'rollbacks': 0, 'replayed': 0, 'verified': 0,
             'verifiedRefusals': 0}


def counters():
    return dict(_counters)


def reset_counters():
    for name in _counters:
        _counters[name] = 0


def verify(enabled=None):
    """Read or set the dual-run verification mode."""
    if enabled is not None:
        _verify[0] = bool(enabled)
    return _verify[0]


class JournalDiverged(RuntimeError):
    """A replayed substep raised, or a verified rollback left a different state id.

    Never a refusal: it must reach the caller as an error (``_prepare_step``
    converts only ``ValueError``, ``KeyError``, ``TypeError`` and
    ``OverflowError`` into rejected actions).
    """


class Journal:
    """The last rollback copy of one trajectory and the substeps executed since."""

    def __init__(self, engine, interval=None):
        self.engine = engine
        self.interval = INTERVAL if interval is None else interval
        self.base = None
        self.wall_savepoint = None
        self.entries = []
        self.cost = 0
        self.expected = None

    def before(self):
        """Ensure a rollback copy (refreshed once the journal reaches ``interval``)."""
        if self.base is None or self.cost >= self.interval:
            from .surgical_engine import _shared_ledger_checkpoint
            self.base = _shared_ledger_checkpoint(self.engine.state)
            if '_wall_transition' in self.engine.__dict__:
                from .surgical_material_boundary import save_wall_checkpoint
                self.wall_savepoint = save_wall_checkpoint(self.engine, self.base[0])
            self.entries = []
            self.cost = 0
            _counters['checkpoints'] += 1
        self.expected = self._verify() if _verify[0] else None

    def record(self, replay, cost=1):
        """Journal an accepted step: ``replay()`` re-executes it on the state it started from."""
        self.entries.append(replay)
        self.cost += cost
        _counters['journaled'] += 1

    def rollback(self, *, keep=False):
        """Restore the state before the step being refused (the copy, then the journal).

        ``keep`` restores a copy of the rollback copy, so this journal stays
        valid (used only by the verification).
        """
        from .surgical_engine import _restore_ledgers, _shared_ledger_checkpoint
        engine = self.engine
        state, restore = self.base
        if keep:
            state, _ = _shared_ledger_checkpoint(state)
        attributes = dict(engine.__dict__)
        engine.state = state
        if not keep and self.wall_savepoint is not None:
            from .surgical_material_boundary import restore_wall_checkpoint
            restore_wall_checkpoint(engine, self.wall_savepoint)
        _restore_ledgers(restore)
        _counters['rollbacks'] += 1
        from .surgical_engine import _OperationCheckFailed
        try:
            for replay in self.entries:
                replay()
                _counters['replayed'] += 1
        except _OperationCheckFailed:
            raise
        except Exception as error:  # noqa: BLE001 - any replay failure is divergence, never a refusal
            raise JournalDiverged(f'ROLLBACK_JOURNAL_REPLAY_REFUSED: {type(error).__name__}: {error}') from error
        finally:
            restored = engine.state
            engine.__dict__.clear()
            engine.__dict__.update(attributes)
            engine.state = restored
        if not keep:
            if self.expected is not None:
                found = engine.state_id
                if found != self.expected:
                    raise JournalDiverged(f'ROLLBACK_JOURNAL_DIVERGED_AFTER_REFUSAL: copy {self.expected} journal {found}')
                _counters['verifiedRefusals'] += 1
            self.expected = None
            self.base = None
            self.wall_savepoint = None
            self.entries = []
            self.cost = 0

    def _verify(self):
        from .surgical_engine import _microstep_checkpoint
        engine = self.engine
        live = engine.state
        reference = _microstep_checkpoint(live)
        expected = _state_id(engine, reference)
        self.rollback(keep=True)
        found = engine.state_id
        if found != expected:
            raise JournalDiverged(f'ROLLBACK_JOURNAL_DIVERGED: copy {expected} journal {found}')
        # Continue on the live objects (their shared ledgers now hold the
        # replayed, equal entries), so the trajectory loop's references to
        # live sub-objects behave exactly as without verification.
        engine.state = live
        _counters['verified'] += 1
        return expected


def _state_id(engine, state):
    import copy
    shell = copy.copy(engine)
    shell.state = state
    return shell.state_id


def enabled(shared_rollback):
    """Journal the trajectory unless the reference copy is selected or the checkpoint helper was replaced."""
    return shared_rollback and not reference_paths.use_reference(REFERENCE)
