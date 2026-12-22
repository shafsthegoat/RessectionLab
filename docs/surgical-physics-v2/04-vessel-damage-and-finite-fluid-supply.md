# Surgical physics V2 · Vessel damage and finite fluid supply

Part of [Surgical physics V2](../surgical-physics-v2.md).

## Vessel damage and finite fluid supply

The vessel model is `compliant-wounds-v2`. Unique neighboring vessel-cell faces carry physical area from affine basis-vector cross products, injury severity s, patency, clot fraction c, and coagulation dose. Adjacent damaged faces cluster into one local outlet while preserving their distinct area contributions and emitted/reservoir volumes.

Direct transection sets severity to one and permanently clears face patency. Contact accumulates mechanical dose `F dt / (footprintArea × mechanicalDoseNs)` and, when explicitly supplied to the module, thermal dose `max(T−43,0) dt / thermalDoseCs`. Severity rises after combined normalized dose exceeds one. `mechanicalDoseNs` is a historical field name: its actual threshold units are N·s/mm². The integrated engine supplies mechanical contact force; it does not currently pass drill temperature into vessel contact. Thus thermal vascular injury is a module capability, not a coupled drill-to-vessel effect.

The shared compartment has capacity Vmax, remaining volume V, and pressure `P = P0 V/Vmax`. A wound's conductance is

`G = leakConductanceMmPerPaS × Σ(areaMm2 × s² × (1−c))`.

The compartment obeys `dV/dt = Grefill (P0−P) − ΣG P`. Refill and generated fluid have separate conserved volume ledgers. Clot approaches one with a first-order rate; coagulation also increases persistent clot according to integrated declared power exposure. Sealing does not restore patency. The ODE is integrated with tight numerical tolerances; generated volume is handed to the shared fluid system as an interval-average source rate exactly once. A blocked outlet retains fluid in its reservoir.

| Vessel parameter | Baseline | Units / meaning |
| --- | ---: | --- |
| pressurePa | 1000 | Pa full-compartment pressure |
| reservoirMm3 | 100 | mm³ capacity |
| refillConductanceMm3PerPaS | 0.001 | mm³/(Pa·s) |
| leakConductanceMmPerPaS | 0.0001 | mm/(Pa·s), multiplied by face area |
| mechanicalDoseNs | 2 | N·s/mm² contact-dose threshold |
| thermalDoseCs | 200 | °C·s above 43 °C |
| coagulationDose | 2 | declared power-proxy × seconds |
| clotRatePerSecond | 0.02 | 1/s |

A single finite compartment is not an anatomical vascular network. Neighboring outlets may cluster despite unknown anatomical connectivity. Caliber, collateral circulation, pulsatility, territory perfusion, and patient blood loss remain unknown. Grid-face area is a staircase approximation.

## Shared grid, transitions, and RL use

Source cell identities persist through cutting, deformation, and removal. Continuous displacement is mapped through the inverse scene affine and rounded onto the common source grid. Collision occupancy keeps all source memberships when soft cells compress into the same raster cell; visible occupancy is their union with deterministic region precedence. View `moved` pairs use that same raster. This avoids separate collision and display geometry interpretations, but it does not preserve incompressible volume or resolve subvoxel surfaces. The opt-in `removalFieldV1` (scene declaration with `cusaV4`) resolves sub-voxel CUSA removal: partly taken source cells carry exact integer sub-sample masks (4 per axis by default), the CUSA carves and contacts at that resolution, a cell joins `removed` only when emptied, and the display wall is extracted from the same field; other consumers still see whole cells until the engine applies the field to every capsule contact. Law, convergence, renderer contract and the matched real-case comparison are in the [CUSA contact model](../cusa-contact-model.md#sub-cell-removal-field-removalfieldv1).

Actions remain the public engine operations with a slot, optional pose/path, duration, and parameter dictionary. V2 adds `rpm`, `forceN`, and `duty`; pose motion and hold/release drive deformation, scissors create transections, and bipolar `power` supplies coagulation exposure. Public validation currently permits RPM 0–80000, force 0–20 N, and duty 0–1. Geometry and material checks can reject requests; a successful drilling dwell can return partial completion. Use committed elapsed time and actual slot pose, not requested duration or endpoint alone, when constructing transition records.

`observe()` exposes the declared profile, capability limits, slot state, and metrics. `view()` additionally exposes `drillingV2`, `vesselsV2`, continuous `deformation`, `deformationModel`, debris, source reservoirs, removal IDs, and raster movement pairs. Useful research observables include pending drill work, input/cutting/unused energy, generated heat, maximum temperature, removed volume, brain maximum displacement and elastic energy, neighbor displacement ratio, wound area, active wounds, pressure, vascular reserve, generated fluid, and conservation residuals. These are simulator observables, not measured patient outcomes.

Each microstep is checkpointed. An actual collision/error rolls back that microstep, retaining earlier completed microsteps. Work-limited bone dwell itself does not trigger that rollback. Preview operates on a cloned state; restore replays actions and verifies the resulting state identity and checkpoint. Fixed deformation residual time and all persistent physics ledgers are part of state. Solver tolerances and voxel approximations should be retained in any reproducibility claim.

### Stepping revision 2: world clock and free flight

Declared by a replayed `configure` action with `steppingRevision: 2` (needs the
shared physical clock and this V2 profile; refused with vessel rods or the
planar blade maneuver). Without it every recording replays unchanged.
Implementation: `src/resectionlab/surgical_world_clock.py`, reached from
`SurgicalEngine._execute` (trajectory loop) and the end of
`_physical_substep_reference`.

- **Motion clock** (revision 1's substeps, one per 0.333 mm or 0.1 s): guards
  and refusals, injury admission (blunt dose `force·dt`, laceration by travel),
  tool effects, contact seconds, material exposure, drill and bipolar heat
  (powers queued by a contact must be integrated over that substep's `dt`).
- **World clock**, at the declared `worldClockHz` (default 10 Hz) in simulated time from the declaration (integer tick
  count in `state.worldClockV2`, so replay is deterministic): brain shift, the
  tissue lattice (still its own 1/120 s fixed step with remainder), suction
  support, occupancy and the post-deformation shaft recheck, the vascular graph
  and the bleeding and fluid fields. The same simulated time gives the same
  ticks whatever the tool does. The world lags the motion clock by less than
  one period; an action's end state shows the world at its last tick.
- **Broad phase.** For an inactive move or withdrawal with nothing held, no
  other active hand, no protected clearance or cranial contract, and other
  inserted hands touching no tissue, the swept covers of every substep up to
  the next world tick are computed in one batch (native capsule kernel) and
  read against the current occupancy, with vessel-lumen refinement where a
  lumen section is in reach; the tool-pair test and the placed-object and
  bone-rest checks run as in revision 1 (objects provably clear of the whole
  run skip to the access-depth test). The contact-free prefix advances pose,
  elapsed time and travel per substep with the same arithmetic; idle heat is
  cooled over the run. From the first contact the revision-1 substep runs.
  After each world tick the rest of the path is queried again against the new
  occupancy. Guarantee kept: between world ticks occupancy can change only
  through a contact, which the narrow phase handles; at each tick every shaft
  is rechecked as before. A free-flight run is checkpointed once; any refusal
  inside it restores that state and replays the run through the narrow phase,
  so the stop pose, reason and injury admission are revision 1's.

Law classification (revision 1): rate-based — bleeding source emission
(`surgical_effects.py:418`), ooze (exact exponential, `surgical_vessel_bleeding.py`
`tick`), vascular graph (LSODA over each interval, `surgical_vascular_graph.py:495`),
lattice (fixed step and remainder, `surgical_deformation_v2.py:691`), brain shift
(elapsed time, `surgical_brain_shift.py:536`), drill heat (exact exponential,
`surgical_drilling_v2.py:83`), bipolar heat (implicit Euler, `surgical_bipolar_thermal.py:180`),
posture relaxation (explicit Euler fraction `4 s⁻¹·dt`, `surgical_position.py:277`);
instantaneous projections — fluid relocation out of material and overflow of
over-capacity cells onto free neighbours with room (`surgical_effects.py:483`,
`:546`), idempotent within a call; motion-based — injury travel, contact and
exposure ledgers (`surgical_clock.py:130`, `:143`). No law advances per call:
on the saved states, one simulated second of the field laws delivered as 10,
100 or 667 calls differs by at most 9·10⁻⁵ of the liquid (L1, `fluid_probe.py`).
The field laws are therefore reused unchanged at the world rate. The recorded
liquid is not level for a structural reason, not a call-count one: every
over-capacity cell (471 cells, 1,449 mm³ of excess at action 1,513) has only
full free neighbours, and overflow moves excess one face into a cell with room,
so pressure is never transmitted through a full column; relaxation moves only
downhill and only for the 2,000 lowest-numbered wet cells (314 cells, 674 mm³
never relax at 1,243). A hydrostatic (fill-and-spill) law would be its own
versioned change.

World-rate convergence (generated slug released on a cavity wall, 0.6 s;
L1 distance of the liquid from the 160 Hz result): 13.7 % at 10 Hz, 5.6 % at
20 Hz, 2.3 % at 40 Hz, 0.7 % at 80 Hz, exact conservation at every rate. 10 Hz
is revision 1's own rate for every stationary action; it was chosen because
any higher rate makes CUSA holds slower than revision 1 while the world tick
costs about 31 ms in Python. The rate is an assumed-research discretisation.
Measured speed and the matched real-case comparison are in
[rehearsal performance](../rehearsal-performance/02-real-head-field-tick-on.md#stepping-revision-2-a-world-clock-beside-the-motion-clock-november-30).

### Resident world state and native field tick

Active only under stepping revision 2 (`src/resectionlab/surgical_world_state.py`,
kernel `world_native.cpp`). Layout:

- **Per scene, shared by every engine and fork:** grid shape and integer
  strides (face neighbours in the laws' order −x, +x, −y, +y, −z, +z), a label
  table for the lattice obstacle test, and an occupancy memo raster (one
  `uint32` per cell, `tag << 1 | occupied`). Each occupancy owner the engine
  returns gets a tag (revision counter) when first seen; an owner's values are
  fixed at construction (the engine replaces it whenever its cache key
  changes), so an entry is valid exactly while its tag is the owner's. Misses
  are filled from the owner's vectorised `values_many` (the wet cells and their
  face neighbours before each tick, single cells from inside the kernel).
- **Per engine:** the liquid and debris fields as cell (`int64`) and volume
  (`float64`) arrays in the JSON dicts' insertion order, which relocation's
  walk and the `debrisMm3` sum depend on, and the cell↔key caches.

Synchronisation. The JSON graph stays canonical everywhere except inside one
call: at the field tick, after the sources loop, the arrays are loaded from
`fluid`/`debris`, the kernel runs relocation, overflow and relaxation, and the
dicts are rewritten in place in the kernel's insertion order before any other
code runs. Readers and writers of these fields run at contact substeps
between world ticks (suction, irrigation, kerf, CUSA uptake, drilling debris,
bipolar wetting, per-substep telemetry, rollback checkpoints and the restore
`engine.state = old`) and at action level (metrics, `view`, field film and
pools, assessments, closure readiness, milling and cleanup planning, RL
observations, snapshots, forks, state ids); none can observe a value the
kernel holds, because the kernel holds none between calls. The price is a
load and write-back per tick (part of the kernel's 1.4 ms on D). Tests cover
in-place updates, pops, inserts, a replaced dict and a whole-state rollback
between ticks. A resident state that is canonical across ticks would need
every one of those writers to go through the arrays (several are in files
other work owns) or a dict watcher; it would save the load and write-back,
not the tick.

Exactness contract. The Python laws are the reference and remain callable:
`RESECTIONLAB_REFERENCE_PATHS=world-tick-native` runs them instead of the
kernel; `world-state-resident` also turns off the label table of the lattice
obstacle test and the per-run vessel-lumen geometry memo of the broad phase.
The kernel repeats `_relocate_keys`, `_overflow_reference` and
`_relax_fluid_reference` expression for expression in binary64 (Python's
`max(0., x)` and `min(a, b)` argument rules, the same accumulation order,
dicts modelled as insertion-ordered entries); anything outside its domain
(non-float volumes, non-canonical keys, an active flow display trace, a
replaced `relax_fluid`, no extension) takes the reference. Evidence: state ids
equal after every world tick on the full workloads B, C, D and E and on
generated wet fields with relocation, overflow, boundary escape and suction;
equal in a second process; forks isolated; revision 1 never reaches the module
(`tests/test_surgical_world_state.py`).

World rate. On the real workloads every rate from 10 to 160 Hz gives the same
outcome within 0.01 % of the liquid and 6·10⁻¹¹ of the ooze; the generated slug
needs 40 Hz for 3 %. The stage-2 measurement put 40 Hz below real time, but its
timing harness disabled the per-transition scene verification share (see
[stage 3](../rehearsal-performance/02-real-head-field-tick-on.md#stage-3-unchanged-world-scopes-journaled-rollback-and-forks-november-30));
measured correctly, after stage 3, 40 Hz runs at 1.12–1.73 simulated seconds
per wall second on B–E. 10 Hz remains the default until the owner decides.
The recordings that declare revision 2 so far all name `worldClockHz`. These
are the integrated operation run 11 and the desktop practice episodes, at 20 or
40 Hz. A new default therefore would not change them. A recording that omits
`worldClockHz` takes the default, so after one exists a new default needs a new
declaration.

### Unchanged-world scopes, journaled rollback and forks

Stage 3 of the real-time engine, again revision 2 only (revision 1 never
enters these paths; its recorded ids are unchanged). Measurements in
[rehearsal performance](../rehearsal-performance/02-real-head-field-tick-on.md#stage-3-unchanged-world-scopes-journaled-rollback-and-forks-november-30).

**Occupancy without re-keying.** `SurgicalEngine.occupancy()` derives its
cache key from the whole of its inputs (removed cells, holds, detached
fragments, deformation, brain-shift state, operative exposure geometry) on
every call. Revision counters bumped at each write site cannot be made safe:
the writers are spread over dozens of modules and many write through aliases
(`removed = state['removed']`, `hold['offset'] = …`, `field = state['deformation']`)
or replace containers, so a grep inventory (78 sites matched by pattern in 29 modules,
`testcases/outputs/engine-speed-20261130/stage3/writer-inventory.txt`) is
known to be incomplete and a missed counter would return a stale owner. The
validity is therefore scope-based: `surgical_world_state.unchanged_world(engine)`
pins the first owner built inside it (with the full key, exactly as before) to
the current state object, and later `occupancy()` calls in the scope return it.
The scopes are placed only around code that provably calls no writer: the
broad-phase query of a free-flight run (`_others_clear`, `_first_contact`,
`_covers`: capsule covers, sweeps, owner lookups, vessel-lumen refinement) and
the world tick's post-deformation shaft recheck up to its first injury
admission (`release` drops the pin before `injury.admit` runs). Replacing
`engine.state` (rollback, restore, a fork) ends a pin implicitly, a fork never
inherits its parent's pin, and writers outside the scopes are seen by the full
key as before. `RESECTIONLAB_VERIFY_OCCUPANCY_PIN=1` re-keys every pinned
answer and raises `OCCUPANCY_PIN_STALE` if the owner would differ (it held on
every query of B–E); `RESECTIONLAB_REFERENCE_PATHS=occupancy-scope` turns the
scopes off. Tests edit each input through the public state graph inside and
outside a scope (`tests/test_surgical_world_revisions.py`).

**Batched shaft recheck.** The world tick's recheck of every inserted shaft
against the updated occupancy is one `touched_many` per tick (one owner, the
native batched capsule cover, the lumen section memo) instead of a `touched`
call per envelope; after an admission every later envelope is queried afresh,
exactly as the loop. `RESECTIONLAB_REFERENCE_PATHS=shaft-recheck` runs the
loop. Inside a `touched_many` batch and the broad phase, each vessel-lumen
section's support owners and their current points are also derived once per
section (state-only functions under `unchanged_state`).

**Journaled rollback.** A refusal ends the action, so at most one rollback
copy per action is ever restored, yet revision 1 copies the state before every
contact substep. `surgical_rollback_journal` keeps one shared-ledger copy per
eight cost units (a narrow substep is one unit, a free-flight run one plus its
world ticks) and journals what ran since; a refusal restores the copy and
re-executes the journal. This is a *redo* journal, not an undo log of writes:
an undo log must see every write a substep makes, through more than ninety
modules and their aliases, and one it missed would silently corrupt the
restored state. The redo journal needs no write inventory; its premise is
determinism of a substep given the state and its journaled arguments (pose,
orientation, articulation index; a free-flight run's poses and sweeps), the
same premise every recorded state id rests on. After the replay the engine's
attributes are put back exactly as the refused substep left them, which is
what the copy-based rollback leaves (per-substep heat queues, injury dedupe
sets, keyed caches). No substep kind falls back to the copy under revision 2;
the copy per substep remains under revision 1, with a replaced checkpoint
helper, with `RESECTIONLAB_REFERENCE_PATHS=rollback` or `rollback-journal`.
Verification: `RESECTIONLAB_VERIFY_ROLLBACK_JOURNAL=1` takes the reference
copy at every journaled step, forces a journal rollback on the live engine and
requires the journal-restored state id to equal the copy's; tests force real
refusals (tissue contact, tool collision, protected structure through a legacy
guard-partial restore, injury mode with rigid refusals) in narrow-only and
free-flight runs at intervals 1, 3, 8 and unbounded. Under verification a real
refusal is checked as well: the state the journal restores after the refused,
partly executed substep (or free-flight run) must have the id of the copy taken
before it, so a write the refused substep made before raising cannot survive
the rollback; one placed-object refusal (a suction move into a dural retaining
stay on the CTRL_1277 run 9 haemostasis checkpoint) is a test that skips
without the local data. A journal replay that raises anything is
`JournalDiverged` (a `RuntimeError` with the cause chained), never a rejected
action: `_prepare_step` turns only `ValueError`, `KeyError`, `TypeError` and
`OverflowError` into refusals, and before this a `KeyError` or `TypeError` in a
replay would have been reported as an ordinary refusal. A latent quirk is kept
as it was: after a free-flight refusal the trajectory loop keeps reading the
pre-rollback world-clock dict to split later runs at tick boundaries (it only
decides where broad-phase runs end; changing it would change revision-2 ids).

**Forks.** `fork()` is the transition clone made public: every container of
the state is the fork's own, while the entries of the append-only ledgers
(observations, injury events, navigation readings; invariant in
`_append_only_ledgers`) and of the committed actions and history are shared,
because the engine only ever appends a freshly built entry. A step, rollback,
append, truncation, replacement or field edit in either engine never shows in
the other; editing a shared ledger entry in place is the one edit a fork does
not detach, and `clone()` remains the fully detached editable copy. Scene data
(labels, prepared tables, the occupancy memo raster) is per scene for every
engine. `clone()` now offers each state field, not the whole state, to the
native copy (the whole was always declined after a costly attempt);
`RESECTIONLAB_REFERENCE_PATHS=clone-split` restores the whole-graph copy.

### Stepping revision 3: the moving hand's contact on the motion clock, everything else on world ticks

#### Declaration

Revision 3 is declared by a replayed `configure` action carrying `steppingRevision: 3` (and optionally
`worldClockHz`). It is stored in `worldClockV2.revision`.

- It records the rest law (`worldClockV2.restLaw`, see Rest) with the declaration.
- It may also be declared on an episode already at revision 2, as an explicit recorded upgrade of a saved
  revision-2 state. Every instrument must be withdrawn, inactive and holding nothing. The rate and tick count are
  kept, and `worldClockHz` is refused. The clock is re-anchored so that the current time is its current tick; the
  dropped revision-2 phase (under one tick) is reported as `droppedPhaseSeconds`. Through the bridge,
  `resumeSavedState` with `steppingRevision: 3` at the saved rate declares this upgrade as the child's first action.
  Any other change of law on a saved state stays refused (`SAVED_STATE_LAW_DIFFERS`).
- Recordings under revisions 1 and 2 never contain it and replay unchanged.

#### Law

- **Time is counted in integer world ticks.** The elapsed time is derived, `originSeconds + ticks / rateHz`, and
  never accumulated, so ticks and elapsed time cannot go out of step. An `advance` of n ticks runs exactly n ticks;
  a `quantum` runs exactly one. An ordinary action (any other operation) runs its motion substeps and the world
  ticks they owe; its end is then carried to the next tick boundary as a quantum's tick ends. The action's hand,
  whose substeps covered the first part of that tick, is stationary for the remaining (1 − f)·tick only. The tick
  then runs with that hand as the moving hand, and every other hand stationary over the whole tick. A 0.13 s apply
  at 40 Hz therefore equals a 0.15 s apply. An end within 1e-6 tick of a boundary, from the float sum of substep
  durations, is that boundary. Short of it, the hand dwells for the sliver left and the boundary tick runs once, as
  the owed tick, never as an extra stationary tick.
- **Narrow substeps** (revision 1's spatial substeps, 0.333 mm or 0.1 s) resolve only the moving hand's own
  contact: guards, refusals, injury admission, effects, contact seconds, material exposure and heat input.
  `surgical_clock.advance_instruments(..., hands={key}, holds=False)`.
- **Each world tick** first runs, with dt equal to the tick:
  - the contacts, effects and contact seconds of every hand without a control in the interval, including a
    stationary active instrument, its removal, aspiration and irrigation;
  - the contact seconds of held patches;
  - one thermal interval per heat model (drill, bipolar). The heat input banked by the substeps since the last
    tick (`worldClockV2.heatJ`, joules per cell) is deposited as mean power over the tick. Energy banked on a cell
    removed before the tick is counted in `heatRemovedWithTissueJ` and not deposited.

  Then it runs revision 2's world tick (brain shift, mechanics, suction-traction, shaft recheck, vascular graph,
  bleeding and fluid fields).
- **Consequence:** a stationary cutter's integration does not depend on how the other hand's path is subdivided.
  Revision 2 applied it once per narrow substep of the other hand.

#### Free flight

Admitted for `move`, `withdraw` and `place` of an inactive hand that holds nothing. The other hand may be active or
holding.

**Proof.** Between two world ticks nothing but the moving hand changes the world, and a run ends at the next owed
tick. So the occupancy, including held patches at their offsets, the other instruments' poses and the placed
objects are fixed over the run. The run is contact-free exactly when every swept cover of the moving hand misses:

- the occupancy (`_covers`, a superset of `touched`);
- the other instruments' capsules (`pair_conflict`);
- the placed objects (`_objects_clear` or `check_motion`).

A held specimen of the other hand is checked per substep. After each tick the remaining path is queried again.
Any refusal restores the run's start and replays it through the narrow phase.

Still excluded:
- protected clearances;
- cranial access and stages;
- a moving hand that is active, articulating or holding;
- the dressing forceps, the craniotome, and the field-dressing hand.

#### Quanta and idle spans

- **`quantum`:** `{'slot': first, 'operation': 'quantum', 'controls': [left?, right?]}`. It carries at most one
  control per slot, in slot order, and always advances exactly one tick.
  - Each control is prepared, admitted and executed exactly as the same standalone action of one tick's duration,
    from the quantum's start time, left then right, with no world tick between them. This includes the
    vessel-lumen breach revision of moving active scissors, recorded in the control; the procedure and domain
    refusals; and the operative passive-guard feedback.
  - A control stopped by contact after some substeps is a partial of that control. The hand is then stationary
    for the rest of the tick, with a stationary hand's contacts, effects and contact seconds.
  - A control stopped at its first substep changes nothing for its hand, as the standalone action is rejected with
    nothing changed. What it set before the substep (parameters, the activation a withdraw drops, the hand's hold
    and suction coupling) is undone, and the hand is stationary on the tick exactly as a hand without a control.
    The quantum still advances one tick. The receipt records the attempt: a `quantum_control_stopped` event, and the
    control's row with status partial, fraction 0, `unchanged`.
  - Then the one tick runs at the next tick's time. The controlled hands are the moving hands, and the active
    controlled hand is the mechanics' active hand, so a dissector `apply` is not a passive indenter.
  - Only an invalid or refused control rejects the quantum, atomically. That means validation, procedure or domain
    policy, a guard that discards the transaction, or a control with no motion that cannot run at all.
  - Injury events appear once in the receipt.
  - Control operations: move, apply, activate, deactivate, inspect, place, withdraw, hold, grasp and release.
- **`quanta`:** a recorded run of quanta, one control list per tick, at most 30 s. It executes exactly as the same
  quanta one by one (tested). It is written by the persistent episode loop. Its form is validated up front.
  Each control is validated at execution against the state of its own tick: a breach revision that is valid only
  after an activation earlier in the run replays (tested). The run is atomic. It is refused under closure readiness,
  which judges a transition as a whole.
- **Uncommitted ticks** (`tick_uncommitted`, the episode loop) go through the same admission as `step`
  (`_prepare_step` with `_uncommitted`). That includes the action revision, the procedure, domain and cranial
  checks, validation, the closure check, finalization and CUSA reconciliation; only the state id and the history
  entry are left out. Under a complete-sequence procedure policy or closure readiness, which judge each committed
  transition by its ids and action count, uncommitted ticks are refused outright.
- **Durations** of `advance`, `quantum`, `quanta` and their controls must be an int or float (not a bool), finite
  and positive, so recordings stay strict JSON.
- **`advance`:** `{'slot', 'operation': 'advance', 'duration'}`. The duration is a whole number of ticks, at most
  30 s. It runs the world alone, with every hand stationary.
- **Splitting idle spans:** `coalesce_idle` splits an idle span every 30 s from its start. Ten one-tick advances
  and one ten-tick advance reach the same state (tested).

#### Rest

The rest law is recorded in the state when revision 3 is declared (`worldClockV2.restLaw`, revision 1) and read
from there, as the rate is. Its tolerances are rates (`tolerancePerSecond`, assumed-research), scaled by the tick.
So where a decaying field freezes does not depend on the world rate: a cooling temperature rise freezes where its
rate of change falls below the declared rate, at any world rate.

The predicates, cheap ones first:

- **sources** (read before the tick): no active instrument. An open source never sleeps. When this fails, nothing
  is copied or compared.
- **brainShift** (read before the tick): absent, or at its final settling level.
- **fluid, mechanics, thermal, vascular:** each field the law names changed by at most its rate times the tick.
  Model clocks are excluded, including nested paths: `vesselsV2.elapsedSeconds`,
  `bipolarThermalV1.elapsedSeconds`, and `vascularGraphV1` `elapsedSeconds`, `interval` and `pending.interval`.
- **ledgers:** every other field is unchanged, compared by one canonical digest.

Rest is recorded only after a tick that ran. When all predicates hold, `worldClockV2.rest` is recorded. Each later
tick then only counts the tick (its time is derived), until any other action wakes the world. The receipt (`world_advance`) gives the number of ticks, the rest ticks, `atRest` and
the predicates that failed. A hold keeps the world awake, because contact seconds accumulate. Sub-tolerance
evolution of a resting model is dropped: this is part of the declared law, with assumed-research tolerances.

#### Agreement with revision 2

- **Single-hand episodes with the other hand never inserted:** removal, fields and every ledger are identical to
  revision 2 (tested on the coupon).
- **What differs by cadence:**
  - the contact seconds and exposure of an inserted inactive other hand, and of held patches. These are now
    integrated per tick and lag by less than one tick at an action's end;
  - drill and bipolar cooling, which now uses one implicit interval per tick instead of one per substep;
  - `elapsedSeconds`, and time stamps taken from it: revision 3 derives them from the tick count, while revision 2
    accumulates substep durations (they differ by under 1e-12 s on the coupon).

#### Review fixes (December 11)

An independent review reproduced four defects, all fixed and tested:

1. A float clock let an advance pass owe zero ticks (after about 13,000 ticks at 40 Hz), which recorded a false
   rest that stopped an open bleed. Fixed by integer ticks: a 20,000-tick idle at 40 Hz and at 1000 Hz now adds
   exactly the source's rate times the time.
2. A quantum with partial controls ran no tick, and a first-substep stop rejected the whole quantum.
3. Injury events were doubled in a quantum's receipt.
4. NaN, string and bool durations were accepted.

A second pass reproduced two more, fixed and tested: the end of an ordinary action integrated its hand again as a
stationary hand over the whole last tick, and a first-substep stop kept the control's pre-motion changes. It also
inferred two, fixed and tested: uncommitted ticks skipped transition-level admission, and `quanta` validated every
tick against the state before the run.

The first pass also inferred defects in the rest law (constants not recorded, per-tick tolerances, the bipolar clock), the
breach revision of scissors controls, the active hand of a quantum's tick, the bridge upgrade path and the rest
predicate cost. These are fixed as described above.
