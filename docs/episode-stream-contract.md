# Episode stream contract

What the persistent episode (stepping revision 3) publishes to the desktop, as implemented in
`src/resectionlab/surgical_live_loop.py`, `surgical_state_stream.py` and `surgical_material_boundary.py`, and decoded
in `desktop/src/surgical-episode.ts`, `surgical-episode-run.ts` and `desktop/src/viewer/materialBoundarySurface.ts`.
The base message contract (commands, POSE and FIELD framing, acknowledgement) is in
[rehearsal performance](rehearsal-performance/06-scenario-mode-of-the-hidden-harness.md#the-episode-through-the-sidecar-message-contract-stable-pial-rows-and-measurements-december-11).
For the [live state stream](rehearsal-performance/05-occupancy-and-pial-edit-checks-during-a-register.md#live-state-stream-december-3),
see the original POSE and FIELD framing. This page covers the persistent
episode decoder, input timing, [pause and reset](#pause-resume-and-reset),
[material wall rows](#material-wall-stream-api) and [hand samples](#hand-samples-in-operate).

## Episode stream additions for the desktop decoder

These additions use the existing JSON event envelope and binary stream schemas.

Only a Sandbox start sends `sandbox: true` on `surgicalEpisode`. An omitted or false flag
uses the Python runner even with `RESECTIONLAB_SANDBOX_WORLD=native`; non-booleans are invalid.
A Sandbox runs on the native world unless `RESECTIONLAB_SANDBOX_WORLD=python` selects the Python
engine. Without a qualified build the start fails with `PHYSICS_WORLD_UNAVAILABLE`, whose sentence
names the reason and both remedies; it never moves to the Python engine by itself. Read `started.engine` (`native`, absent for Python) rather than inferring the
engine from the request. Native bipolar inputs report `electricalJ` when heat was delivered;
this measures energy, not successful coagulation.

### 2. Mailbox sequence

An `episodeInput` result is `{episodeId, accepted, inputSeq}`. An accepted command gets a positive integer sequence scoped to this episode. A request for a missing or stopping episode gets `accepted: false` and `inputSeq: null`. Invalid command arguments still return an error.

In a goal's parameters, send `suctionTractionShiftRevision` and
`suctionTractionAcquisitionRevision` as JSON integers. The episode parser
preserves those numeric types through both validations of the goal. The
engine validates the revision value and the instrument state at execution.

Every `goal` event carries `inputSeq` and `setSeq`. `setSeq` identifies the original `setGoal`. `inputSeq` identifies the command that ended the goal when it was cancelled by `cancelGoal` or `stopEpisode`, and equals `setSeq` for other endings. An exchange or a refused `setGoal` carries its own sequence in both fields. A cancellation issued for an empty slot generates no goal event.

The existing u64 at binary header offset 24 gives the most recently applied mailbox sequence (0 before the first command). It can advance past a goal's sequence, for example when processing a FIELD acknowledgement. A terminal FIELD and END reflect the applied stop command when there was one. Match individual inputs to goal events by their sequences.

The [native publisher](../src/resectionlab/physics_episode.py) keeps the
latest acknowledgement for each native sequence. Once 128 older entries
can be dropped it retains the last applied sequence and pending commands.
It retires goal metadata after translating the entire frame. The terminal
goal log remains separate. Compare with
`RESECTIONLAB_REFERENCE_PATHS=episode-retain-mail` in the
[publisher tests](../tests/test_physics_episode.py).

### 3. Checkpoints and history

`started.checkpointPeriodSeconds` and the terminal result declare 2.0 simulated seconds. Goal changes alone have no commit event. Control ticks for activate, deactivate, hold, grasp and release, exchanges and extractions, transitions between idle and controlled runs, save and stop also make checkpoints. The state id in a commit remains canonical.

History entries can carry `goalRows` for provenance. Each row is `[tickIndexInRun, slot, kind, inputSeq, targets]`. Indices are zero-based within the action's recorded ticks. For each hand, a changed goal records only changed values of `pose`, `velocityMmPerSecond` and `parameters`, using one row at most per tick. Target values are carried forward across checkpoint boundaries. `end` rows carry `{status}`, an exchange has a row with `{instrument}` on its own action and an extraction a row with
`{parameters}` (or `{}`) on its own action. A mailbox goal replaced before a tick has no history row. Cancellation after the last tick can still produce its goal event. Cold replay uses the recorded controls and reconstructs the checkpoint IDs. The verified cache retains the original history with its provenance.

The [Python episode loop](../src/resectionlab/surgical_episode_loop.py)
keeps the newest 2,400 detailed tick rows. At 40 Hz over ten minutes that
is 10× fewer rows than the 24,000 retained with
`RESECTIONLAB_REFERENCE_PATHS=episode-rows-unbounded`. Each tick still
contributes an eight-byte timing sample for exact percentiles. The
[loop tests](../tests/test_surgical_episode_loop.py) compare actions,
state IDs and aggregates. This ratio applies only to the Python row count.
Native Sandbox has its own publisher and process memory measurements.

### 4. Per-hand outcomes in POSE

Each 112-byte slot still starts at payload offset `88 + slotIndex * 112`. The new little-endian layout is `<16s32sdddddddBB6x`. The slot flag byte at offset 104 keeps bits 1, 2, 4 and 8. Bit 16 means the control reported contact or cutting dwell. Bit 32 means that contact limited or stopped the control. Bit 64 (native episodes only, December 14) means an instrument of this hand was left in the field: the hand changed tool and the instrument it held a retained hold with stays there, still loaded (`placed`). Offset 105 is the control's outcome-class byte, using the existing class codes from the POSE header. 255 represents an absent or unclassified control. Bytes 106 through 111 are padding.

**POSE layout revision 2: the tissue's reaction per hand (native episodes, O1, December 21).** The POSE flag `256`
(`POSE_REACTION`) in the header word at payload offset 80 declares that every slot carries `reactionN`, a little-endian
f32 at slot offset 108 (bytes 106 and 107 stay padding; slot layout `<16s32sdddddddBB2xf`, still 112 bytes, so no byte is
added per tick). It is what the world pushes back on that hand's tool this tick, in newtons, as a magnitude (no frame):
the soft solve's reaction on the tool plus the tick-average impulse of free bodies on it, or, when stiff anatomy or the
other tool stops the tool, the hand's force that the stop balances (`HandView.tissueReaction`, `physics/runner.hpp`). It
is 0, never absent, when the tool touches nothing. Under a press (`pressN`) the hand's own force is the set force, so this
is the measure of whether the tissue holds the tool or gives way: on exposed brain a 1 N press meets 0.013 N.
Revision 1 wrote those bytes as zero padding and never sets the flag; a decoder reads `reactionN` only under the flag, so
every recorded unit stream decodes unchanged (`desktop/tests/surgical-state-stream.test.mjs`,
`tests/test_surgical_state_stream.py`).

**POSE layout revision 3: the reaction split, and the placed instruments' load (O1, December 21).** The POSE flag `512`
(`POSE_SPLIT`) declares that each slot's bytes 106–111 are three little-endian IEEE half floats (three significant
digits; still 112 bytes per slot, no byte added): `softReactionN`, the soft solve's reaction on the tool plus free bodies'
impulse while it touches anything; `stopForceN`, the hand's force that a stop by stiff anatomy or the other tool
balances, 0 when nothing stops it; and `placedReactionN`, the load on the instruments this hand placed (a retractor held by
G, or left in the field when the hand took another tool; grasp's `placed.reaction`), 0 when it has none. A revision 3
record leaves `POSE_REACTION` clear, so a revision 2 decoder sees no reaction rather than a wrong one; the revision 3
decoders derive `reactionN` as the stop's force when the tool is stopped, else the soft reaction. Only a build whose hand
view carries the split (`HandView.softReaction`, `stopForce`) publishes it; older builds stay revision 2. The hand card
words it: a stop by stiff anatomy that carries at least 5 mN more than the soft reaction says what it is stopped on and the force (*stopped on Vein · 2.50 N*, then *tissue
0.013 N* if the soft reaction is at least 1 mN); soft contact alone says *tissue 0.013 N*; under R the set force comes
first (*pressing 1.00 N*). A placed retractor carrying under 5 mN of soft load says *placed, resting on Vein · carrying no
load*, and above it *holding tissue · 0.80 N*, updated as the tissue relaxes (`placedHoldText`, `handForceText` in
`desktop/src/sandbox.ts`). This is the wording for a stream without the revision 4 fields below.

**POSE layout revision 4: what stops the tool, and how hard the stiff thing itself pushes (December 26).** The POSE flag
`1024` (`POSE_STOP`, always with `POSE_SPLIT`) declares that bytes 8–13 of each slot, the unused end of its 16-byte name,
are `stiffForceN` (little-endian half float) and four codes (u8): `stopTip` and `stopShaft`, the anatomy the tool meets at its
tip (within 3 mm of it along the shaft) and along its shaft, then `instrumentTip` and `instrumentShaft`, the other instrument
it meets there. The slot stays 112 bytes; bytes 14–15 are zero without revision 5. A page that does not know the flag ends the name at its first
zero and reads the slot as before; a record without the flag has no such fields.

An end can meet anatomy and an instrument at once, and then both are named. It carries one name of each sort: a vessel before
any other anatomy, else the deepest; the nearest instrument. A name says "touches", loaded or not: the body lies within the
contact tolerance (0.05 mm) of the tool where the tick left it, on every tick, also while the hand holds the tool placed; or,
where the tool then stands clear, it blocked the tick's motion. The distance is to the body's outermost sub-sample centres, where
the solver stops tools, not to the drawn surface, which lies about an eighth of a cell nearer the tool. An instrument left in the
field after its hand took another has no slot and no names; the tools that touch it name it.

`stiffForceN` is what all the stiff things named in the slot push the tool with together; it is not divided among them. Contact
is a motion constraint without a force of its own, so it is given only where the balance on the tool leaves nothing else: 0
when nothing stiff is met or the tool got where hand and tissue balance, and the hand's force less the soft reaction when it is
held short of that at rest (it moved less than 0.001 mm and the soft reaction changed by at most 5 mN in the tick). NaN,
decoded as null, is UNKNOWN: a tool moving along what it touches, an edge that cuts, jaws stopped short, a free piece pushing
too, a placed tool, whose arm shares the load, or a shaft held by its turn: the force that answers the hand's torque acts at a
lever the engine does not solve for (`stopForceN` then shows only the small stretch of the hand's spring). `stopForceN` stays
the hand's whole force.

**POSE layout revision 5: what the drawing of an instrument needs (December 26).** The POSE flag `2048`
(`POSE_INSTRUMENT`, always with `POSE_STOP`) declares three things. Bytes 14–15 of each slot are `jawOpeningMm`, a
little-endian half float: the opening the tick ended with, in the profile's own measure (the distance between the axes of
the two jaws at their tips), 0 for a tool without jaws. Slot flag bit 128 is `driven`: the tool is in the field and either
its switch is latched (`active`) or an `apply` of this hand was not refused this tick, the rule by which the world's
cutting, suction, irrigation and heat run a tool. Under a press the switch stays off and this bit is set. After the last
slot follows one 36-byte row, `<IHe7f`, for each instrument left in the field that no hand holds: its id, its index in
`nativeWorld.assembliesV1`, its jaw opening, the position of its tip in RAS mm and its unit quaternion (x, y, z, w). It
still collides and holds tissue, and creeps when its arm yields. Its id is not a rigid body's id. The number of rows is the
rest of the payload divided by 36; without one the record has the size of revision 4. A record without the flag is refused
when it is longer than its slots, and has none of these fields; an instrument is then drawn at the opening of its
parameters.

**POSE layout revision 6 for the jaw grip.** Under `POSE_INSTRUMENT`, flags bits 12–13 for the first slot in
wire order and 14–15 for the second record what the jaws hold. Zero leaves the answer unknown, as in older
streams. One means attached tissue, two a free piece and three both. Only a nonzero code on a gripping hand
uses slot bytes 6–7, after the slot name terminator, for `gripReactionN` as a little-endian half float. This is
the magnitude of the grip reaction, independent of contact and the closing force. A piece may be held in
free space. The hand card follows the drawn revision, omitting material labels and body identifiers. The slot
size and all previous fields stay unchanged.

**POSE layout revision 7 for the working end.** Under `POSE_INSTRUMENT`, bits 16–17 and
18–19 of the header flag word describe the first two hands in wire order. In each pair the
low bit declares four little-endian half floats at slot offsets 40, 42, 44 and 46. They
carry `softContactN`, `footLoadN`, `underEdgeMm` and `tableAngleDeg`. A negative value
means absent. Zero degrees is a measurement. The high bit means the guard foot itself met
stationary bone. An ID needing 24 or more UTF-8 bytes takes priority and neither bit is
set. The terminator for shorter IDs precedes the readings. Slots remain 112 bytes. A
record without the flag pair retains the old interpretation.

**POSE layout revision 8 for contact locations.** Under `POSE_INSTRUMENT`,
bits 20–23 and 24–27 indicate optional points for the first and second
hand in wire order. In each group the bits refer to `stopTip`, `stopShaft`,
`instrumentTip` and `instrumentShaft`, in order. After **all** 112-byte slots
and before any placed tools, append one 16-byte little-endian `<3fHBx>`
record per set bit from low to high. This gives the projected instrument
point (three finite RAS+ mm floats), a uint16 tissue label (0 when absent),
a shaft flag (0 or 1) and one byte of padding. A point requires its named
contact. Its absence leaves the location unknown. Decoded hands expose
`stopPoints` keyed by contact. Markers follow the pose of the submitted
frame. No bit means no extra bytes. Locations never enter a snapshot.

A `rotaryInjury` event reports soft tissue removed by that hand's rotary tool, even
one sample. It carries `slot`, `instrument`, `surface` (burr or flute) and the tick's
`revision`. The native runner keeps each incident through skipped publications
and exchanges. The injury line leads the card independently of the press summary
or a later empty cut. The message carries no tissue label or target position.
An unpowered stop or a high force alone does not establish removal.

A separate live `overload` event carries `slot`, `instrument`, `body`, `count` and `revision`
for cause 256. The publication thread tracks how many new cells each hand directly loaded
past the limit. When revisions are skipped, count is the increment and the named tool and
body are those of the last attributed contact. The card labels the event *Recorded*. It can remain through a tool
exchange or a later positive distance on the instrument axis. The forward distance is measured
on a single ray from the displayed pose. It does not date an event or rule out side contact.
The operator still stops on an injury or unexpected removal. See the [wording and stop tests](../desktop/tests/sandbox-operator-words.test.mjs). A placed tool, an indirect strain or multiple hands on a strained cell leave the
global warning unassigned. A pressure event names the source of the first row to exceed
the limit there. The ledger records the cause once per cell. These observations reset on
restore and add no state fields. See the [native and framing tests](../tests/test_margin_readings.py)
and [desktop stream and hand tests](../desktop/tests/margin-readings.test.mjs).

| Code | Name | | Code | Name |
| --- | --- | --- | --- | --- |
| 0 | nothing | | 7 | `otherInstrument` |
| 1 | `bone` | | 8 | `placedInstrument`, one that holds tissue (a retractor under G or left in the field) |
| 2 | `dura` in place | | 9 | `contactLimit`: the hand is held at its limit and nothing stiff is met |
| 3 | `foldedDura` | | 10 | `vessel`, vein or artery UNKNOWN |
| 4 | `foldedScalp` | | 11 | `scalp` in place |
| 5 | `vein` | | 12 | `tissue`: other stiff anatomy (brain outside the computed region, falx) |
| 6 | `artery` | | 13 | `looseBody`, a free piece |

The hand card and the tag word these fields alone (`desktop/src/sandbox-touch.ts`; the sentences are in the
[desktop workflow](desktop-workflow.md)): *stopped on* from 5 mN of `stiffForceN`, or an unknown force with the hand
5 mN past the soft reaction; else *touching*. *no load* is said only of a force of exactly zero; a force under the written
precision reads *<0.001 N*. A vein, artery or vessel with any force, or an unknown one, is said to have an UNKNOWN
tolerance: no blunt injury to a vessel is modelled. A name and its force are written with the frame that draws the pose they
come from.

Code 9 appears as `stopTip` when nothing else is named. Code 13 appears at the tip, shaft or both where a loose piece
pushed the tool. A piece that stopped the tool takes precedence over anatomy at that end. A piece pushed along by the
tool gives precedence to the anatomy it touches. These reports reset on restore. The force reads UNKNOWN until the next tick.

The flags come from slot-attributed control outcomes on the current tick. Stationary contact and contacts without a slot-attributed outcome have no per-hand flag. The global CONTACT flag is retained and also set when the current tick reports per-hand contact.

For native Rigid and Contact 7, a free-body impact sets contact on that hand.
The native runner reports the opposite impulse divided by the tick duration
as `rigidReactionN` and the capped hand load as `contactForceN`. POSE carries
the contact and limit bits, without either vector.

Native POSE sets held (8) for jaw, placed and suction holds. Jaw also sets grip (4).
A native `holdEnded` event (version 1) carries `slot`, `hold`, `instrument`, `reason`
and the delivering frame's `revision`. It needs no goal. A slow reader gets
every ending in order, including an exchange while paused. A placed tool
left with its arm still holds until released or picked up. Exchange
ends the hand's attachment with `INSTRUMENT_CHANGED`. Withdrawal reports
`WITHDRAWN`, pickup by motion reports `PICKED_UP` and release reports
`RELEASED`. A restore clears pending reports.

### Input effect evidence

When `started.inputEffects` is true, the same ordered JSON lane also carries
`{kind: "inputEffects", revision, effects: [...]}`. Each row names the hand
(`slot`) and the mailbox command (`inputSeq`). A populated revision names the
tick that sampled the goal, including a sampled goal that produced no control.
An exchange runs between ticks. Its row names the next POSE revision, where the
committed exchange will first appear. Mailbox refusals, cancellation and
replacement before sampling use a null revision.

With native latency tracing, an accepted or partial outcome with a tick also carries
`acceptedHand` (instrument, position, quaternion, active and inserted). This is the accepted
hand at the effect, independently of POSE delivery. It cannot establish that the hand was
drawn. The harness separately checks the installed mesh, the projected tip and GPU completion
and records the reason when these do not match.

A controlled tick reports `status`, `operation`, `outcomeClass`,
`removedSubSamples`, `removedCells` (newly emptied source cells), `movedMm`
(accepted tip displacement), `rotated`, `toolStateChanged`, `aspiratedMm3`, and
`contactStop` when applicable. The accepted control and its own dwell supply the
effects for that hand. CUSA apply also reports `materialChanged` and
`liquidChanged` from accepted effects and the retained-field comparison.
The row of a navigation pointer or a stimulator carries `readout`, resolved for that outcome's tip. The pointer's is a
`navigation` reading of the reported position: on every apply, and on any accepted or partial input that ends with its tip
in contact. The desktop keeps the reported position, the declared error and the contact, and drops the rest.
A native episode's row that removed material adds `removedByLabel`: `removedSubSamples` split by the name of the scene
region each sub-sample was labelled with, `{"Tumor": 41, "Cortex": 3}`, summing to that count. It says whose label was
taken, not whether the label is right: the region's own provenance does that.
An absent cutting target or a stable material field can establish zero retained
material change. A field stamp alone does not prove a visible change. Irrigation
can be aspirated within the same control with no retained liquid change. These live
rows stay ephemeral across replay, saving, and cache publication.

A zero-effect row can carry an explicit `noEffectReason`, such as
`TARGET_ALREADY_REACHED`, `NO_TISSUE_IN_CUTTING_REGION`, or the engine's refusal
reason. `noRemovalReason` describes the removal component of an apply that can
also move the tool or aspirate liquid. An unclassified outcome can have zero
known measured components and no reason. The meter keeps it unexplained.
A `cancelled` row for a cancel command names the goal it ended (`setSeq`).
`NO_GOAL_TO_CANCEL` records an empty hand's cancel request. A goal displaced
before sampling has its own `superseded` row.

On the native world a zero-distance move can still rotate the tool. The publisher compares
adjacent native frames of the same instrument. It reports rotation separately and only gives
an unchanged pose a reason (the native code if present, else `CONTACT_NO_TRAVEL` with contact
or `NO_POSE_CHANGE` without it). A missing previous frame supplies no such evidence.
Since A11, travel under 1 µm (the desktop meter's smallest drawn translation) counts as an
unchanged pose. Its row keeps the measured `movedMm` and gains the same reason. The desktop
meter counts a move as a tool effect only above the same 1 µm.
For stationary suction the native fluid result `NO_LIQUID_AT_MOUTH` or `NO_LIQUID_ASPIRATED`
also explains an apply when contact moved the hand passively. This requires an apply-only goal
and no liquid or material effect. A moving goal retains its own travel evidence.

**Outside the view (N3).** A native placement, withdrawal or exchange whose
accepted POSE and installed hand agree, and whose drawn hand the viewer itself
marks `hidden: "tip off screen"` (the tip projects outside the frame), is
classified `outside-view`: the engine applied it and the world holds the change,
but no drawing can show it, so it is counted for what it is and never enters
the response times. A steer or exchange of a parked tool (neither the hand before
the input nor any accepted hand of its command is inserted) whose drawn hand is
`hidden mesh` is also `outside-view` (R2): the surgeon view does not draw a parked
tool. An inserted tool that is not drawn, a hand with no stated reason, or any
other kind of input (a move, an apply) stays `unexplained`.

**Drawn under the next command.** A steer can have one tick of its own and be replaced by the hand's next command
before any frame draws that tick. The tool did move, so the steer counts as `applied`, with the reason `drawn under
the next command`, and is timed to the first completed frame that shows the tool nearer to where the steer left it
than to where it was. That frame's POSE must be later than the steer's own tick.

**Replaced before drawn.** A held key sends a command every 12 to 20 ms, so a `move` or `steer` can be replaced before
any frame draws it. Such a command is `superseded` (`REPLACED_BEFORE_DRAWN`), with no response time, when the record
shows all of it: every effect row accepted or partial and none without effect, the tool moved, the goal ended
`replaced`, a later command of the hand, and a completed frame that went past its last tick with a later command's
POSE and the tool drawn there as the engine had it, or off screen. A mesh the viewer failed to draw, a frame that
disagrees with its POSE, or no frame past that tick leaves it `unexplained`.

**The unit of the accounting.** The session's input-accounting gates count unexplained commands: one inside a press
whose other command was drawn counts too. The classes are listed by press (one key press or pointer input), which is
also the unit of the response clocks. Two hand samples sharing a timestamp remain separate events.
The [operator clock export](../desktop/electron/live-session-accounting.cjs) uses the slot with
the acquisition time. [Regression checks](../desktop/tests/surgical-episode.test.mjs) cover a
silent hand beside a responding one and two different frame times at the same timestamp.

**Lost inputs.** Each command says what became of its send (`transport`): `acknowledged`; `mailbox-refused` (the
receipt was negative), `send-failed` (the call threw) and `unacknowledged` (sent, never answered) are lost, counted
per command and per press whatever else in the press was applied; `queue-cancelled` and `safety-blocked` (the app's
safety queue dropped or refused it, the latter with `SAFETY_TRANSITION_FAILED`) and `queued` are the app's own and
are not transport losses. A genuine engine refusal is acknowledged and carries the engine's reason.

**What stays unexplained in the recorded sessions of December 26.** On the reading that wants the tip in view, a
command whose frame drew the shaft with the tip outside the picture has no class and reads `unexplained` (sixteen
presses in seventeen comparison sessions, three in forty-three plain runs); the other readings count it as applied.
Eighteen commands read "frame without the requested change": the frame shows the command's pose and not the change its
goal asked for; why is not traced. Neither is hidden by the rule above.

### Native wet-field fields (P5a)

On `started.engine === "native"` the fluid family publishes keyed F64 fields (changed rows only, FULL after a
restore): `fluid` (FLUID_CELLS, id 5: liquid volume in mm³ per source cell; a deleted key is a dry cell),
`fluidSpeciesV1` (width 3: blood, irrigant and CSF mm³ per cell), `woundsV1` (keyed by wound id, width 12:
RAS x, y, z of the wound now, outflow mm³/s, opening mm², vessel pressure, back-pressure and tool contact pressure
in mmHg, sealed 0/1, seal share, burst pressure in mmHg, class 0 UNKNOWN / 1 arterial / 2 venous),
`fluidLedgerV1` (key 0, width 12: declared, irrigated, bled, aspirated, spilled and held mm³, held blood, irrigant
and CSF mm³, residual mm³ (always 0), electrical J, coagulated cells) and `coagulationV1` (thermal damage Ω per
cell; Ω ≥ 1 is coagulated, also bit 64 of `injuryV1`). Input effects of a hand whose suction or irrigation changed
the liquid carry `aspiratedMm3` and `liquidChanged`.

**Changed rows only (F7).** `woundsV1` is written when its content changed, not on every tick of a moving wound or a
flowing one whose reports did not change. `coagulationV1` rows are written again when the dose moved by a thousandth
since the row was last written, or crossed 1. `temperatureV1` is keyed upserts and deletions (FULL on the first tick and
after a restore): a warm cell's row is written again when its temperature moved by 0.05 K, its degree-seconds by 1/64
(floor 0.05 K s) or its seconds at or above 47 °C by 0.5 s since it was last written, and a cell that cooled out of the
field is deleted, so a reader's copy lags the world by less than one quantum of each. A tick on which nothing moved that
far publishes none of these fields. The state and its digest are not affected, and a pool the fluid family carries
(`fluidSteadyRevision` 1) publishes no `fluid` rows.

**On the stream (unit D2).** The native families the renderer draws travel as typed keyed FIELD records under
their native names and row layouts: `fluidSpeciesV1` (id 8, F64 × 3), `woundsV1` (id 9, F64 × 12), `coagulationV1`
(id 10, F64 × 1), `rigidBodies` (id 11, F64 × 13: body id → centre of mass RAS mm, unit quaternion x, y, z, w,
velocity mm/s, angular velocity rad/s), `detachedCells` (id 12, U32 × 1: source cell → rigid body id), `bodyCellsV1`
(id 17, U32 × 3: source cell → body id and the retained sub-sample mask, low and high word) and
`temperatureV1` (id 13, F64 × 3: °C, degree-seconds above ambient, seconds at or above 47 °C). See [released instruments](#goal-kinds-and-the-order-of-input) for id 16. Id 7 stays reserved.
Under separation revision 4 `crumbsV1` (id 18, U32 × 2: source cell → loose sub-samples lying there, the label with
most), `looseLedgerV1` (id 19, U32 × 2: label → sub-samples lying as crumbs, sub-samples aspirated) and, under support
revision 4 or later, `startIslandsV1` (id 20, U32 × 3: source cell → island number, mask low and high word; in a FULL only) join
them. A sample is thus in one of: attached, `startIslandsV1`, `bodyCellsV1`, `crumbsV1`, aspirated, removed.
No Python view carries these names, so a Python episode never writes them; `deformation` (id 4) and `fluid` (id 5)
keep their ids. `bodyCellsV1` is the material grid's own row: written on the tick
a free body (id from 2^20) takes a cell and deleted when it gives the cell back, so a piece's shape is sent once and its
pose with `rigidBodies`. From that tick `materialBoundaryV1` publishes those cells as empty (mask 0, no positive cut
distance), as contact, liquid, heat and cutting already read them, while `removed` and the removal ledger leave them out:
a carried piece is not resected. A prepared start's folded flaps own cells under small ids and are not free bodies.
X1 carries two additional accounting records through the same keyed buffers:
`fluidLedgerV1` (id 14, F64 × 12, key 0 as above) and `injuryV1` (id 15, U32 × 2, source cell →
cause bits, vessel cut 0/1). These are available to the view without a drawing of their own. A native
`started` adds `nativeWorld` (`schema: resectionlab.native-world-display.v1`, the world's one `gravityRasUnit` or
null without a posture, the carried `fields`, and `labelDensitiesV1`: [label, kg/m³] of every label the engine can weigh). A
unit in which a `bodyCellsV1` id has no `rigidBodies` row is incomplete and is refused whole. The desktop derives from these rows the records it already
draws: `fluidBodiesV2` (level liquid, revision-4 container) and `vesselBleedingV1` (wound emitters at the wound's
current position); see the [viewer contract](../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#native-world-liquid-wounds-bodies-and-deforming-sheets-unit-d2).

### Latency stamps

Set `RESSECTIONLAB_EPISODE_LATENCY=1` for the hidden episode capture. Each
relevant command's `inputTiming` event names `inputSeq`, `slot` and the first
sampling revision, with `mailboxEpochMs`, `tickStartEpochMs`, `tickEndEpochMs`
and `owedTicks`. Owed ticks are the real-time pacing debt when the writer
samples the goal. An exchange supplies the start and end of the between-tick
action and a null debt. The writer records the tick start and end in the
existing POSE time fields. The optional final eight bytes of the binary
header, after the padded loop ID, hold a little-endian float64 publication time
in epoch milliseconds. It times enqueueing the complete POSE or FIELD for
binary delivery. The main process then stamps receipt of the complete frame.
The renderer records receipt, admission, submission and the completed fence.
The hidden capture calibrates the renderer clock against main. Cross-process
differences near zero can be signed within that calibration error.

With `poseLaneVersion: 1`, `nativeLatency.poseLane` gives the revision,
generation, geometry dependency and encoding time (`poseMs`) of every
drained pose, sent alone or inside its UNIT. A separate pipe row names each actual write.
`frames` retains the field reader's sample and credit history. The pose
meter uses the first receipt of a tick. For a duplicate copy in a UNIT,
only the field meter uses the outer receipt. A pose supplies neither
a field receipt nor evidence of displayed heat, removal or GPU completion.

When `started.prioritizeCutWall` is true, the first positive removal for each
goal requests a complete wall sample ahead of the regular interval. The writer
can still defer a label-wall sample while its worker is occupied. The next
available sample covers the newest accepted state. A changed wall enters the
same cumulative FIELD lane and carries its actual sampled revision.
`episode-first-cut-wall` selects the ordinary interval for every sample.

### 5. Instruments at start

`started.instruments` is an object keyed by exchange instrument ID. Each entry includes `id`, display `name`, `radiusMm`, the engine's tool fields and available catalogue geometry, `defaultParameters` keyed by parameter name, and `parameterLimits` keyed by parameter name with inclusive `[min, max]` pairs. Revision selectors are outside these controls. The catalogue includes CUSA (`cusa`), Frazier (`frazier_suction`), bipolar (`bipolar_forceps`) and retractor (`brain_retractor`) on the generated test scene. Availability is scene-specific. An exchange still requires the hand to meet the engine's current exchange conditions.

`started.slots` is keyed by the slot name. Each entry is `{instrument, parameters}`, with the current parameter overrides. For effective defaults, combine these with the catalogue defaults for that instrument.

For a native Sandbox start, `started.nativeWorld.simulationProfile` and
the recording's `simulationProfile` carry the same
`resectionlab.simulation-profile.v1` declaration. It contains the name,
all resolved values and explicit overrides, even those equal to a preset
value. A null value leaves a declaration to the scene or an optional law
absent. The recording's `delivery` block gives the negotiated unit window,
removal credit and pose lane version (zero when absent). The command log
retains each take's speed. Reference paths are independent of [launch profiles](desktop-workflow.md#sandbox-profiles).

`sceneDigest` remains the physical scene checksum used in snapshots.
`profiledSceneDigest` also binds the name and sorted values in the ninth
scene input. Replay checks both digests and the two copies of the profile.
Older scenes restore their archived laws without consulting live switches.
New Rehearse scenes use `RESECTIONLAB_NATIVE_EDGE_BALANCE=2` by default.
The recorded sharp instruments carry `edgeBalanceRevision: 2`. Research
keeps the original blade. A recorded Rehearse profile with balance 1
and no override still restores balance 1.

### 6. Requested views

Send `episodeInput` with `command: "requestView"` and optional `fields` (up to 128 field names). The reply follows the usual mailbox sequence rules. The JSON live event is `{kind: "view", revision, inputSeq, view}`. The fork is captured between ticks at the returned revision. `view.stateId` is the display ID `episode:<episodeId>:<revision>`, including when specific fields were requested. An empty field selection returns only this ID. A missing requested field is omitted. Omitting `fields` requests a full view. A view event may carry `error: {code, message}` in place of `view`.

On `started.engine === "native"` the persistence fields come from the native world, not from the committed practice engine (which a native session never changes). A request for any of `removed`, `holds`, `fluid`, `cusaV4` or `nativeWorldV1` takes a snapshot of the world at a tick boundary through the runner's mailbox and restores it into a second world that is never ticked; the tick thread does no extra work. `removed` is the emptied cells of the material grid, `cusaV4.removalFieldV1.removedSubSamples` its removed sub-sample count, `holds` is `{hand: {cells, kind, instrument, samples}}` for each retained hold (a placed instrument's `cells` is `[placedId]` and survives its hand changing tool, marked `leftInPlace`; a jaw or suction grip reports its sample indices), `fluid` is `{liquid: {volumeMm3}}` with the liquid the world holds, and `view.stateId` stays the display id (a view event without it is dropped by the desktop). `nativeWorldV1` (`resectionlab.native-world-view.v1`) adds `stateId` (`native:<digest>`), `digest` (the world's digest at that tick), `baselineDigest` (the digest of the baseline snapshot the world restores on Reset, equal across episodes begun from the same committed state), `ticks`, `simSeconds`, the placed instruments (`id`, `instrument`, `owner`, `attached`, `holdingForceN`, `reactionN`) and the liquid ledger (`addedMm3`, `aspiratedMm3`, `spilledMm3`, `heldMm3`, `residualQuanta`). Input-effect rows of a hand whose irrigation changed the liquid carry `irrigatedMm3` beside `aspiratedMm3`.

Only the newest waiting request is retained, and a superseded build may be discarded. Full views and named requests for geometry or other potentially expensive fields are built in an episode-local subprocess using a private snapshot of the trusted scene and the detached tick. A request limited to slot pose, fragments or the display ID can use the display thread directly. Match responses by `inputSeq` and use `revision` when comparing them to other publications. Continue applying binary FIELD and POSE publications separately. A requested view supplies no new FIELD acknowledgement base and creates no checkpoint.

**Observation and evaluation data.** The stream is not an operator-only channel. What an operator observes is what the
app draws and words: the POSE hands, the drawn geometry and liquid, the hand cards and the outcomes of their inputs.
The same stream and views also carry values the screen need not show: source labels in the wall rows, vessel pressure and
class in `woundsV1`, injury causes in `injuryV1`, and the digests in `nativeWorldV1`. Those, the scene's label grid, its
vessel tables (`physics_vessel_targets`) and the native world's accessors are privileged: a check may verify with them,
and nothing may steer an action from them on an operator's behalf.

### 7. Derived and direct view fields

The ordered JSON lane emits `{kind: "viewField", revision, name, value}`, or the same event with `patch` in place of `value`. An optional field can instead be removed with `absent: true`. A full value establishes that field's base. Each patch edits the most recent value for that same name from this lane. Apply updates in arrival order and track revisions per name. JSON events are independent of binary FIELD acknowledgements and can arrive after a POSE at a later revision. Apply newly received values to the current display while retaining their own revision for age tracking.

A patch is an array of operations. `[path, value]` sets or replaces the given path and `[path]` deletes it. A path is an array of object keys or numeric array indices from the field root. The writer samples about every `started.fieldIntervalsSeconds.viewFields` simulated seconds, skips samples while the display worker is busy, and flushes remaining changes at the endpoint. A named entry of `fieldIntervalsSeconds` overrides the derived interval for that field. The current `vesselLumenV1` interval is 1.5 simulated seconds. Endpoint JSON field revisions use the last tick revision plus one, as terminal FIELD frames do. When a delta is large, it is sent as a replacement value.

Field names are `displayFieldPoolsV1`, `fluidBodiesV2`, `vesselBleedingV1`, `vesselLumenV1`, `sources`, `vesselWounds`, `fragments`, `thermal`, `bipolarThermalV1`, `cuts`, `cutEdges`, `transectedEdges`, `flapComponents`, `separatedAttachments` and, on an operative engine, `operativeExposureV1`. Except for the new `fragments` projection, values and optional presence follow the corresponding full engine-view fields. Each fragment row is `{id, cells, holder, offsetMm}`. `id` is a zero-based episode identity assigned on first observation, `cells` is the source-cell count, `holder` is the holding slot or null, and `offsetMm` is a three-element physical RAS displacement vector in millimetres. A fully requested view or a request for `fragments` returns the same projection at the requested snapshot revision.

`operativeExposureV1` (December 13) carries the exposure bodies exactly as the full view's `operativeExposureV1` has them (`SurgicalEngine._operative_exposure_view`): for `scalp`, `bone` and `dura` the status (attached, incised, reflected, held, parked, seated, closed), `angleRad`, `heldBy` and the grip offset, the retained `cells` with their `centersMm`, `cutCells`, `seamEdges`, `cutCount` and `edgeCount` (the incision's cut share), `removedCells` (kerf and port), the hinge and the closure anchors; plus `objects` (stays, clips, cottonoids and the like with their holders), `accessOpen`, `boneRest` and, on a prepared field, `preparedExposure`. It is the display's own input: the desktop puts it in the displayed view in place of the start's, and the exposure-body drawing (the opened scalp wound along the cut part of the line, the flap at its current pose, the kerf and the burr port) and the hand card ("Holding the dural flap", the incision's cut edges) read it. It follows the lane rules above: a full value first (about 2.1 MB on the PTNT_9458 heads, once per episode), then patches against the last value of the name (a holder or status change is about 200 bytes; 400 cut scalp edges are a patch of about 13 KB because the cut lists are replaced; a flap that moves is about 120 KB per sample), sampled on the existing display worker, flushed at pause, stop and the endpoint, skipped while no state key its builder reads has changed (`surgical_view_delta.independent_of`), never built on the tick thread, and display data only: no recorded state id depends on it. `tests/test_surgical_episode_bridge.py::test_exposure_bodies_are_an_ordered_view_field_equal_to_the_full_view` pins equality with the full view across a full value, a cut and a reflected, held flap.

### 1. Material wall FIELD record

`started.materialBoundary` describes the static material packet, including its view schema, law, shape and RAS affine, `subSamplesPerAxis`, word bit order, distance quantization and encodings, band size, the removal `declaration`, and optional `labelBoundary` and contact primitive. The episode adds `wallLayout` and `wallRowWords`. Cavity wall rows use FIELD id **6** (`materialBoundaryV1`), a keyed U32 record. Id 7 is reserved. The key is the source cell, encoded as i32, and keys are sorted. Every record carries the declared width. Use the standard FULL or KEYED merge, including keyed deletions. The per-field revision in the header and `fieldRevisions.materialBoundaryV1` identifies the captured wall state. An asynchronous wall capture can be older than the enclosing FIELD frame, so use the wall field revision for geometry age and caching.

Let S = `subSamplesPerAxis³`. For `material-mask-v1`, word 0 has the source label in bits 0–15, and null markers at bits 16 (all material), 17 (pia), and 18 (uncut). Next come `ceil(S/32)` words of mask bits, as in the removal field, then `S/4` words each of signed int8 pia and uncut values. Null mask words are zero. Null distance bytes are +127. Width at n = 4 is 35 words. The decoded legacy row is `[cell, label, words|null, pia|null, uncut|null]`, with base64 distance bytes. The earliest law omits the uncut element in its JSON representation and still carries the null marker on the wire.

On `started.engine === "native"` the grid includes **all** labelled cells in the band of every edit,
including partial edits to scalp, subcutaneous tissue, bone and dura. Outside the pia table bit 17 is set.
The whole cell is material at rest, and the two mask words alone identify retained samples (all zero
without bit 16 means emptied). FIELD 6 supplies both the opening and the wall. The separate removed-cell
set cannot describe partial cuts. The existing Python episode and the 35-word layout are unchanged.

Prepared native starts may include `materialBoundary.nativeRestSamplesV1`
in the started event. This is a base64 sequence of little-endian `<III>`
rows containing a flat C-order cell key and the low and high words of
the 64 retained samples at rest. Bit `16*x + 4*y + z` selects a subcell.
The stream omits full cells. A zero row is meaningful. No field means
the registered exterior is unavailable. Runtime loss and motion still
come from the ordered field deltas.

Native episodes declare view v2, `pia-clipped-v2`, with `nativeCutFront: 1`. The rest pia retains its
v1 bytes and `pialDistanceQuantumMm`. Words 19–34 hold signed int8 distances in **independent**
`uncutDistanceQuantumMm` units (twice the largest sub-sample spacing divided by 127). Bit 18 means
no stored front, bytes +127. Use the mask fallback for an old opening with no front. Grid archive v3
reads v2 with its material fronts and no gap rows, and v1 with neither table. Distances decrease by minimum
over cuts. At material samples retained bits stay positive and cleared bits negative, including tied
samples at the capacity limit. Moving tools sample the deformed positions before removal. The face
depth is limited by the stroke and suction draw and the midpoint of the last taken and first untaken
samples. A moving sharp edge samples the sweep to the paid pose, including the turn. The edge sweep,
closing jaws (at the reached aperture) and failure fronts are geometric estimates constrained by the actual mask.
The mask still decides occupancy, contact and accounting. This declaration makes no polytope contact
claim. An edit can dirty neighbouring wall rows without changing their masks or physical journals.

**Native gap rows.** With `nativeGapRows: 1`, negative FIELD 6 keys are distance-only
companions. The target cell is `(-1 - key) % (nx * ny * nz)`. Only nonnegative keys
describe physical material. Archive v3 keeps each label's distances through other labels and
empty space within 4 mm or the band radius of lost samples, whichever is greater, rounded up
per axis. A uniformly positive clamp needs no row. These extensions never enter contact or
the stroke limit. Restore replaces the table and republishes FULL to the episode.
A free body takes the surface over it along: the grid also publishes rows for the samples outside a tissue
whose nearest retained cell of that tissue, within 4 mm, is a free body's (−127 there, 127 elsewhere). They are derived from the
owners when a body comes free, not archived, and stay open until a restore. Reopening a saved state derives them
again for the bodies it holds, not for a piece already taken out.

The native episode projects these rows before comparing with the acknowledged FIELD. A
target already in the same sheet reads its own physical row. At other targets only the
minimum signed byte per sample across the sheet's donors is used. A vessel can be cut but
does not extend a cortical opening. One slot per target and sheet suffices, with keys
`-1 - target - slot * cellCount` for scalp, bone, dura and pia (slots 0–3). Bits 0–15 hold a
representative sheet label for routing only. Bits 16 and 17 are set and words 19–34 hold the
minimum. Older per-label companions decode through the same union. Monotone deltas include
prior minima until the next grid FULL. A reset to an uncut start drops every extension.

**Sparse native wall records.** For the native 35-word mask only, bit 7 of the record op
modifies FULL or KEYED. Keys and their padding are unchanged. The data starts with all
word-zero flags in row order, then three blocks in order (mask, pia, uncut). Within a block,
concatenate the words of just the present rows in key order, without padding. Each null flag
omits its block for that row. Wire-only bit 19 omits an uncut block of all −127, mutually
exclusive with bit 18. Strip bit 19 and restore the canonical words before applying the
record. KEYED deletions follow the data as usual. After a base is acknowledged even large
updates send only changed keys. A recovery FULL remains self-contained. Python-engine
records retain their original encoding.

For a native monotone wall update, insert new keys into the sorted
snapshot and retain the changed row indices. Only reuse these indices
if both predecessor arrays are the exact arrays of the encoder base.
A blocked publication can accumulate several deltas. Difference the
complete snapshots in that case and on any other base mismatch.
Weak references to the arrays avoid retaining older snapshots.
`RESECTIONLAB_REFERENCE_PATHS=episode-wall` selects the previous
merge and full comparison. [Wire tests](../tests/test_surgical_state_stream.py)
exercise direct and skipped bases with the same encoded bytes.

On ordered native delivery, the desktop keeps the named base and
the current revision immutable. When the last base naming a 35-word
mask expires, its payload may become the decoder's one spare for the
next KEYED merge. The memory meter includes its full capacity. The
view holds an ordered array of decoded rows, sharing unchanged rows
and keeping the same sparse worker edits. Late readers have no
dependency on recycled words. For native deformation and fluid (4 and 5)
and families 8–15, ordered views share the
detached FULL columns or the fresh columns produced by a KEYED merge.
Readers may keep these snapshots across updates and release. They must
never write to or transfer the arrays. Other views still copy the live
columns. [VectorRows](../desktop/src/viewer/nativeFieldRows.ts) keeps
the numeric lookup for deformation while the ordered keys match. A
legacy object read materializes only the requested triple. Worker jobs
receive columns, since that object is a proxy. The
[liquid job](../desktop/src/viewer/nativeLiquidJob.ts) copies the mask
words for wet cells before the wall buffer can return to the decoder.
The binary format and credit boundary are unchanged.
The [episode tests](../desktop/tests/surgical-episode.test.mjs)
check both lifetimes. [Storage measurements](rehearsal-performance/21-native-renderer-allocations-and-warmed-resets-m2.md#ordered-native-stream-storage-m2-december-15).

For `label-wall-v1`, word 0 has the original label in bits 0–15, vacant in bit 16, and null markers at bits 17 (f), 18 (g), and 19 (carrier). Next come `S/4` words each of signed int8 f, g and carrier values. Null f and g bytes are +127 and null carrier bytes are −1. Width at n = 4 is 49 words. The decoded row is `[cell, label, vacant, f|null, g|null, carrier|null]`, with base64 byte arrays. Vacant rows, including those for displaced bodies, are in the same record. Carrier values are −1 for not carried, −2 for no carrier, or the fine-lattice offset index. Decode all packed bytes in little-endian order.

A terminal `wallDigest {revision, bandDigest}` names the authoritative digest of the entire wall for that wall revision. `requestView` can also return the full material-boundary packet with its digest. During play, the FIELD record revision identifies the wall. `started.fieldIntervalsSeconds.materialBoundaryV1` declares the sampling interval. The label-wall reader uses the owner's dirty journal when available and takes a detached sample when the cursor is invalidated. No interpolated or partially rebuilt wall is published. The final worker flush includes the endpoint even when the last ordinary interval was skipped.

For an owned mask wall the cursor also reads the removal store's per-source revisions, including tombstones. Journal lineage must continue across accepted writes. On a lost cursor the publisher rebuilds and establishes a new cursor. On ordinary writes it packs only affected rows and edits band membership around added or dropped sites. `episode-wall-owned-rows` restores snapshot comparison for the mask layout. The label layout continues to use the label-specific occupancy and carrier dependencies.

`cutBoundaryTransportV1` is another ordered JSON `viewField` when the transport model has a value, with the rules in item 7.

For a KEYED row, pad the key group and the deleted-key group independently to eight bytes. Row data immediately precedes the deleted-key group. With an odd U32 row width, deletions can begin at a four-byte boundary. The outer SECTION's byte count excludes its final alignment padding.

**Cavity wall built by the engine.** With `cavityWall: true` in `surgicalEpisode` the Sandbox also sends the wall the
page would build from a unit's FIELD 6 rows, as section **33** (U8) of the same FIELD payload, only when those rows
changed. FIELD 6 itself is unchanged. The native Sandbox requests this by default. Set
`RESECTIONLAB_REFERENCE_PATHS=episode-page-wall` to restore the worker's brain wall.
Without the request, on the separate lanes, or where the engine does not
hold the registered pia it gave the page, no section 33 is sent and the page builds the wall as before.

`RESECTIONLAB_REFERENCE_PATHS=native-wall-rebuild` selects the original native builder at wall creation.
Both builders use the same published rows and emit the same section 33 bytes. The incremental builder
checks the tile signs before filling the padded fields. A rim can patch its signed samples in place while
the opening and its bounds stay fixed. The patch includes neighbours when exterior support changes and
invalidates crossings and gradients within two samples. A changed box or a dense edit uses a full fill.
The [wall wire test](../tests/test_physics_grid.py) compares both builders and the page across cuts and Reset.

The body is little endian: i32 version (1), reset, rim, 17 counts, 5 numbers of the rim's slot order, the number of
columns and their lengths, then the columns, each padded to four bytes. [`wall.cpp`](../src/resectionlab/physics/wall.cpp)
(`columns`, `wall_record`) gives their order and [`nativeWallRecord.ts`](../desktop/src/viewer/nativeWallRecord.ts) reads
them. It holds the tiles and clip cells that changed since the unit before and the rims' new slots. A unit whose
FIELD 6 record is FULL, or whose predecessor had no wall rows, starts anew (`reset`). A page that cannot use a section 33 builds that wall
from FIELD 6, logs the band outcome `engine-refused` with its cause, and names the cause as `reason` in the unit's
`episodeAck`. The engine then starts anew with the next changed rows. The page asks again after 40 units if it still cannot use one.
Scalp, bone and dura openings are not in section 33. The page's band worker builds them from FIELD 6, and
a unit that changed them is drawn, and acknowledged, with both.

### Preparation and reader backpressure

Before the pacing clock starts, the episode validates the scene source and prepares the pial table for the admitted Hex8 owners, the rest-space owner binding, and the stable pial-band rows. Motion and new topology still use the current state. The rest-space binding is reusable only with the same scene table, ordered owners and removed cells. The band reads exact projected voxel coordinates without constructing the dense RAS contact projection. The patch overlays base motion at fixed row indices, including vertices it returns to rest. `episode-publication-cold`, `episode-pial-binding`, `episode-pial-display-rows` and `episode-pial-band-overlay` select the respective reference paths.

With a binary reader the writer coalesces FIELD work while a sent frame awaits acknowledgement. It can postpone an entire cortical sample until the acknowledgement or the 20-tick resend interval. A first cut can request the next cortical sample earlier than its usual cadence. The newest buffers are compared with the acknowledged base, and the resend remains cumulative. All accepted POSE revisions still travel, and each typed record retains its own content revision. The terminal FIELD samples the committed endpoint and precedes END even when the reader has already acknowledged all displayed values. `episode-field-coalescing` restores immediate sends on each field change.

#### Ordered native tick units (A6)

A real-time native Sandbox on the desktop binary stream declares
`started.unitWindow` (1–3). Python episodes and Rehearse keep their previous
protocol. `RESECTIONLAB_REFERENCE_PATHS=episode-units` selects the previous
native lanes. `RESECTIONLAB_NATIVE_UNIT_WINDOW` selects the credit count (default 1).

* Frame kind 4 (UNIT) has the ordinary RLS1 header. Its payload is exactly
  one complete POSE frame followed by one complete FIELD frame, including
  their headers. The episode, sequence, quantum and input sequence agree
  across all three headers. Sequence and quantum are the tick revision.
  The outer publication timestamp applies to both. Existing row formats,
  per-field revisions and the frame size limit are unchanged.
* The native reader takes the latest frame and the accumulated row edits
  under one lock. If a later tick has staged edits it waits for that frame.
  Every live unit advances the decoder base, even a pose with no changed
  records. The first base is zero. Subsequently it is the previous **sent**
  unit, never a credit. Sequence gaps are expected when no slot is free.
  A missing base, mismatched pair or overflow stops the stream.
* Neither the writer nor Electron replaces an enqueued unit. The reader
  decodes synchronously in order and queues complete views for installation.
  It announces demand and the received pose at once. A4 still counts newer
  poses waiting for the current geometry. The head cut starts preparation
  at handoff. Later cuts cannot supersede its worker result. A credit is
  `episodeAck` naming the installed revision, once its geometry and hands
  are together. The completed GPU fence is still required for evidence of
  first visible response and for display publication.
* With the [direct native surface](../desktop/src/viewer/README.md)
  selected, return this same credit after WebGL flushes the exact
  unit's first draw and its fence. This prevents an installed unit from
  being replaced between CPU admission and the draw. The same pending
  publication must still own the installed view, with the wall and
  registered sheet settled. A newer demand cannot release that slot.
  The existing ordered credit map still rejects unknown, duplicate or
  out-of-order acknowledgements. A failed submission cannot release it.
  A failed completion is a display error and supplies no response evidence.
  Lighting refinements own no credit. Only an unchanged block of the
  same topology generation can receive them, across poses of that block.
* The publisher holds at most the declared number of uncredited revisions.
  With no slot it continues ingesting native edits and reporting every
  input effect. The next send differences the newest buffers against the
  last sent base, including erasures. Duplicate and unknown credits free
  nothing. If a credit arrives between ticks, the publisher can release
  its newest complete unsent sample immediately. While blocked it checks
  the mailbox at most 2 ms into a native wait. A newly returned sample
  takes priority over the waiting sample. Occupancy counts the original
  tick decision once. A later send after draining its rate window has a
  separate `creditRetry` timing record, with no second tick.
  Pause can flush an unsent last tick when a slot is available.
  The terminal full-state difference uses the last sent base and the
  existing final FIELD followed by END. It needs no install credit.
  Discarding the episode retires its entire lane.
* Native pipe timing rows are collected only with
  `RESSECTIONLAB_EPISODE_LATENCY=1`. END still reports every traced write.
  Untraced native writes keep no per-frame timing history. See the
  [writer measurement](rehearsal-performance/20-the-first-cut-and-the-install-credit.md#native-session-memory-m1-december-15).

**Independent native poses.** Start the desktop with
`RESECTIONLAB_SANDBOX_POSE_LANE=1` to opt in for real-time Sandbox
sessions. The desktop otherwise keeps the ordered UNIT stream.
A Sandbox binary reader requests
`poseLaneVersion: 1` in surgicalEpisode. Only a real-time native writer
using ordered units can confirm it, by echoing 1 in `started`. Without
confirmation, ordered delivery remains UNIT only. Set
`RESECTIONLAB_REFERENCE_PATHS=episode-ordered-unit` to keep the original
ordered stream. The older `episode-units` and
`episode-pose-geometry-hold` references disable the negotiation too.

* Kind 1 (POSE) now also arrives independently on the ordered pipe. RLS1
  header bytes 22–23 carry a little-endian uint16 generation on these
  poses and their UNIT copies. The initial generation is 1. Restore
  advances it. Unnegotiated frames retain zero. Both hands, placed tools,
  contact, input sequence and the required geometry come from the same
  committed tick, before the ordinary sample combines any unread events.
  A restore while paused sends no unit until the next tick: that tick
  carries the restored hands and the restored tissue together.
  Sequence and quantum are the native revision. Control messages create
  no new tick. The reader drains through the serial of its sample before
  encoding fields, even when all field credits are occupied.
* Every native tick's pose is delivered once. A tick whose UNIT can leave
  at once travels inside it. A tick whose UNIT is held back by the
  install credit, and every tick older than the reader's sample, travels
  as an independent POSE. When the credit returns for a tick already sent
  that way, its UNIT repeats the pose.
* An independent pose earns no credit and advances no FIELD base. A UNIT
  still contains both frames. Receiving the same pose again must not
  reissue a pose, regress the hand or create another response. A separate
  pose must be consecutive. Only an ordered UNIT with the next valid
  field base can bridge a gap. The two transports for started and binary
  frames can race. At most three early units and 64 early poses may wait
  for started.
* The native ring holds 64 tick snapshots. The FIFO writer admits at most
  64 independent poses including the write in progress. On a ring gap
  or a refused ticket, `poseOverflow` identifies the last queued revision
  (`after`) and the first observed gap or refusal (`revision`). Independent
  delivery stops until the next complete UNIT reestablishes both hands
  and all outstanding field changes. Terminal FIELD and END keep their
  order, including when no credit returns before stop. Summary counters
  `poseRows`, `poseOverflows` and `poseResyncs` distinguish successful
  independent sends, interruptions and recoveries. `unitRateHz` counts
  only complete units. An overflow can remain unresolved at stop.
* When the second slot is reserved for the first removal, the pose
  writer and UNIT writer use the same admission decision. Inspect the
  whole sample's accumulated losses without advancing either hand's
  last cutting input. Only the UNIT writer records those inputs and
  spends the reservation. While one slot is occupied, an ordinary
  pose still travels separately. Both credits must return before a
  second exception. `episode-pose-window-only` reproduces the former
  window-only decision for diagnosis. It can skip poses silently.
  The [display report](#checking-the-drawn-pair) checks the accepted
  sequence from 1 to the final tick as well as the overflow count.

**Native UNIT buffer ownership.** The ordinary desktop sidecar may keep
one receive buffer of at most 1 MiB. A subsequent UNIT of exactly the same
size can reuse that allocation only after the owner has synchronously
copied the previous message through Electron. Any additional stream
listener, failed send or abandoned delivery prevents that reuse. END
clears the slot. FIELD, POSE, END and the prefix pipeline keep their own
buffers. The install credit, frame sequence and renderer still refer to
the original UNIT. Set `RESECTIONLAB_REFERENCE_PATHS=episode-unit-allocations`
before launch for independent allocations on every frame.

Run `node --test desktop/electron/state-stream.test.cjs desktop/electron/surgical-episode-ipc.test.cjs`
for fragmentation, ordering, invalidation and owner tests. On Electron
44.5.1 a separate hidden receiver checked 96 frames after the sender
overwrote its bytes immediately on return. All lengths, offsets, sequence
numbers and payloads matched, including 75 reuses, the exact 1 MiB limit
and larger packets. The local probe and result are under
`testcases/outputs/sandbox-20261220/{unit-smoke.cjs,unit-preload.cjs,units.log}`.
On the clean 1440 × 900 stream the 16,541 UNITs totalled 2,717 MiB.
Applying this rule to the recorded lengths would avoid allocating 778 MiB
across 7,925 frames. Every byte is still sent. Cumulative allocation
savings do not predict a working-set slope.

#### Presented hand and depth evidence (A7)

The native hand card takes the mounted instrument, insertion and
activation from accepted poses. A depth sample identifies the pose read
by the surface query. Neither changes the binary stream. The hidden
meter reads the committed text, episode, revision and applied sequence
at frame submission, then uses that frame's completion fence. It must
find the same accepted pose and an input effect for that hand. A tray
choice, progress message or optimistic label cannot supply this evidence.

The [native hand reader](../desktop/src/SandboxDepth.tsx) joins the
observed slot and tool to its POSE. Contact, force and limits are
available there. Distance along the shaft, visibility from the current
camera and the uncut bone crossing still require displayed surfaces.
The page queues that work on `anatomy-frame`. A microtask runs after
the final fence and flush and before paint. The renderer confirms the
same serial, episode, view and scene revision. A failed submission,
changed scene or missing match cannot carry over a numerical reading
or marker. A newer frame, hand change or unmount retires the request.
The card and tag update together. A withdrawn burr can still report
its labelled last bore.

Two draws can reuse a depth result only with the same resolved microscope
image, tool geometry, pose, contact flags, camera projection and pane.
`native-depth-ray-every-call` recomputes the ray and
`native-depth-sync` restores the synchronous listener through
`RESECTIONLAB_REFERENCE_PATHS`. The [hand card checks](../desktop/tests/sandbox-drawn.test.mjs)
and [renderer checks](../desktop/src/viewer/surgicalRenderer.test.mjs)
cover invalidation. The A7 observation still reads the text already
committed at submission. It cannot take credit for a later React commit.

The [hidden harness](../desktop/electron/live-session-page.cjs) keeps the latest drawn hand frame separate from
the accepted pose stream. Only `--episode --cut-revisit` indexes previous right-hand positions by revision to
return to a recorded cut. The [session tests](../desktop/electron/live-episode-session.test.cjs) check both paths.

For a parked hand or a tool with no vertex on screen at the last
completed frame before input, A7 can use an earlier changed tool label
(exchange), state (place, withdraw or power change), or depth reading
(motion). A shaft in view keeps the field rule. So do cutting and
liquid effects, missing visibility evidence and unverified changes.
The report retains the tip-in-view and field-only measurements and
their separate accounting, including misses.

#### First engine response (A8)

New native sessions report A8 beside A3, A4 and A7. The gate takes
the first completed frame with a verified change for that input.
While the very first wall waits, the native card subscribes to the
running episode and can seed its text from the newest accepted hand
of that same episode. A frame showing that card before any scene pose
has a separate `earlyCards` record. It supplies no geometry, wall
revision, field latency or A7 sample.
Each meter groups the same commands by episode, hand and input time
and keeps its own misses. Earlier traces retain their original gate.

* A powered translation can show movement before cutting. The motion
  must advance along the commanded velocity or towards its target.
  The accepted or partial effect must name that sequence and hand,
  match the sampled pose at that revision, and precede replacement
  of the goal. The installed mesh must agree and be visible, or the
  depth text on the card must have changed from the pre-input fence
  at the corresponding engine sample. A stationary apply still needs
  its field effect. A4 retains the latency to drawn removal.
* Heat without travel is an effect (R2). An accepted or partial
  bipolar effect that delivered electrical energy (`electricalJ > 0`)
  is drawn by the first completed frame whose field revision, and
  content revision when stated, reaches the effect's revision. The
  meter's kind is `heat`. It is a revision test: the thermal and
  coagulation fields of that tick are installed, not a pixel change.
  The first engine-response meter accepts that drawn heat as the
  response of an apply. Otherwise an apply needs removal or liquid
  there, and a passive pose correction never answers it.
* A change of tool or insertion state can be read on the card even
  if a shaft was visible at input. Check the old and new committed
  text and require the new instrument and state in the stamped pose.
  Withdrawal may also show travel or a changed depth before parking.
* For hold, grasp and ordinary moves the accepted approach can be
  seen before the endpoint. Other verified field and card changes
  remain eligible. A goal event, cosmetic animation, progress
  message or locally predicted target never constitutes a response.

See the [clean-session audit and per-class results](rehearsal-performance/22-native-renderer-tasks-and-first-response-a8.md#native-renderer-tasks-and-first-response-a8-december-16).

#### Separate lanes (native reference and earlier writers)

For a native episode with `nativeCutFront: 1`, the grid and pial rows are sampled on each
native tick (1/rate seconds). The serial wait wakes on publication. Its 20 ms timeout services
the mailbox while idle. The publisher reads pending acknowledgements before encoding the next
sample. With `started.fenceCutFields`, the signed wall shares the motion reader's
backpressure. The publisher ingests every delta while one FIELD is outstanding. After
its fence the next FIELD covers all intervening edits and erasures relative to the
acknowledged base. The 20-tick resend, pause and terminal flush remain cumulative.
POSE, commands and physics advance independently. Without the flag a changed wall
remains immediately due even with an outstanding FIELD. A start without a material
wall omits the flag.

The native sidecar alone can supersede an unsent POSE or FIELD while its pipe is busy. One
whole hands snapshot and one cumulative FIELD can wait behind a write in progress. Each
replacement goes to the back of this pair, preserving the order of the surviving publications.
Every FIELD still transforms the acknowledged base into the entire sampled state, including
erasures. Stable key columns can be shared across immutable buffers. The terminal FIELD
precedes END, which drains both lanes. The summary counts these replacements separately as
`pipeCoalesced.pose` and `pipeCoalesced.field`. Input effects, goal events, tick recording,
and the Python episode FIFO are independent of this queue.

The desktop releases IPC storage on consumption. It acknowledges a complete cut FIELD after
merging the buffers on older signed streams. With `fenceCutFields` it acknowledges the
admitted sample at its own completed geometry fence, as for motion. A superseding
resend cannot be acknowledged by the old fence.
The launch view at revision zero has no FIELD. Once admitted, one sample finishes
through its own fence, and only the newest complete successor waits. Newer demand counts as
stale immediately, but cannot displace an active build or prevent its fence from releasing
the slot. The band is prepared before the new sample is installed. POSE remains independent.
Older native streams without that declaration retain their settled-fence acknowledgement.

With `RESSECTIONLAB_EPISODE_LATENCY=1` native rate events and the final summary include `nativeLatency` batches.
`retained` counts outstanding sent bases, distinct NumPy columns by identity and their
payload bytes across the current, acknowledged and sent fields. This excludes Python
object overhead and the native world. The session samples the receiver's bases,
WebGL geometries and textures, and the main process's Node memory counters alongside
the ordinary process readings. Applied band tasks expose the worker's current row,
front, rim and tissue tile counts and tissue column bytes.
`ticks` records every revision, end wall time (seconds relative to `epochMs`), total ms and per-family ms.
`frames` records skipped ticks, queue depths, ingestion and encoding ms and FIELD section sizes and row counts.
`wakeupMs` estimates tick end to publisher entry from the shared epoch. `waitingForAck` reports a
changed sample held for the reader, and `wallRevision` identifies the latest ingested wall.
`fieldPublishedEpochMs` repeats the FIELD timestamp, so a measurement can distinguish the first
covering publication from the later one on a settled frame.
The terminal batch drains the remainder. Each named record adds `encodeMs` for differencing
and binary packing. The terminal `nativeLatency.pipe` rows give the writer queue depth at
enqueue, queue wait and write time by frame kind and revision. The hidden harness records
main-process queue and synchronous send times in `latency.relay`, and each episode's
`receipts` and `completed` frames alongside its input evidence. These observations never
enter snapshots or the physics digest.

The session summarizer joins the winning input by episode, hand, timestamp and sequence.
`delivery.classes` separates first covering publication from a later settled FIELD or
visible POSE. Encode, worker and install are nested spans. An absent span is unmeasured.
`wallAtPose` independently compares the displayed wall with the ingested wall revision
at the displayed POSE even when the decoder has received no newer sample. The original
stale gate still runs unchanged.


### Pose and geometry of one tick (A4)

A native POSE frame declares, in the uint32 after the flags (POSE byte 84, zero before A4 and on the
Python engine), `geometryRevision`: the newest field content revision the publisher had ingested when
it encoded that tick on the original path (`FieldPublisher.last_change`).

With the independent lane the tick thread instead stamps the last global
geometry change before the reader takes any deltas. A tick with only
`temperatureV1` and/or `coagulationV1` updates inherits the prior dependency.
An empty tick does too. Every other published family, including unknown
ones and deletions, advances the dependency. A full start or restore
requires the first unit of that generation. Nothing about distance from
the hand relaxes this rule. Thermal appearance and dose evidence still
depend on the installed FIELD. All of these counters are publication
metadata outside the command log, world snapshot and state ID.

A FIELD of message revision `M` carries every change up to `M`, so the consequence of tick `N` is
the POSE of `N` plus the first FIELD with `M >= geometryRevision(N)`. The viewer installs a POSE only
over drawn geometry of such a FIELD; until it is drawn the viewer keeps presenting the older pose and
the older geometry together and counts the hold (README, *Pose and geometry of one tick*). A
`geometryRevision` of zero never holds. `episode-pose-geometry-hold` sends zero, which restores
install-on-receipt. The publisher already waits on the runner's frame serial (`wait_serial`), not on
a cadence: it wakes when the tick thread publishes, and its 20 ms timeout only services the Python
mailbox while the world is idle. No Python runs on the tick thread.

#### Checking the drawn pair

The [hidden workload report](rehearsal-performance/35-realtime-rehearsal.md#display-latency)
checks every GPU-completed pose frame, including coherent holds outside
the active spans. The published wall for that pose must equal the drawn
wall. A separate pose between sampled units needs a covering FIELD at
least as recent as its geometry dependency. Compare the published wall
of that FIELD when the exact tick has no sample. An older FIELD than
the dependency is a failure even if the two wall numbers are identical.
The intact prefix before the first removal can lack a cavity. A missing
wall after a cut or incomplete coverage is unknown. The normal active
clocks and the counts against the newest admitted and delivered updates
stay separate.

The verifier records the draw trigger, field readiness and depth probes
on the page clock. Join the serial and completion timestamp to the
successful fence check. Submission to that check includes listener work
before the fence flush. The interval from the last unsuccessful check
to observation bounds the polling delay from above. A first-check hit
leaves the entire interval from flush uncertain. Only an independent
completed GPU timer query measures execution time. Never subtract the
bound or the timer result from the response clock.

For a linked response the report's `display.slow` joins the command,
effect type, effect tick, episode and frame to the original winning
observation. The motion clock follows the pose actually seen. Removal
follows the field actually seen, even if both answers share a frame.
The interval to that publication includes any wait for a later visible
update. The signed pipe time can straddle zero within clock alignment
error. Keep this split separate from the first covering unit's credit
and publication clocks.

### Coherent cortical samples

When `started.coherentCortex` is true, FIELD metadata can include
`cortex: {revision, fields}`. The revision certifies one engine state for the
pial positions, moved raster, removed cells, local deformation, material wall,
brain shift, source vacancy and cut transport. The first sample carries the
three JSON fields `brainShiftV1`, `sourceVacancyV1` and
`cutBoundaryTransportV1`. A later sample can carry only the JSON values changed
since the acknowledged FIELD base. A null explicitly withdraws a field.
The same base applies to the typed records in the frame. An unchanged typed
record retains its content revision, including when the writer verifies the
wall rows against a newer state. Its content revision is distinct from the
sample revision.

If a label-wall build takes a worker, the other members are read from that
build's fork before the sample is published. The other JSON view fields and
the instrument POSE lane keep their own cadence. The renderer binds the
source-vacancy packet to the cortical sample and verifies the scene identity.
It holds the installed cortical sample while the material band prepares and
installs the new positions, wall, shift and clips in the same display task.
The settled wall age uses the cortical sample revision. `episode-cortical-sample`
selects the earlier independent sampling for differential runs.

`RESECTIONLAB_EPISODE_PUBLICATION_PROFILE=1` adds an opt-in terminal receipt for tick kind, accepted operations, refusals, mailbox time, synchronous phases, field ages and typed section bytes. The pial timings separate base motion, the current cut transport and binding, including table reads for newly encountered owners. Derived JSON samples carry their own worker build time and payload byte counts in the receipt. Those JSON bytes exclude the sidecar's outer event wrapper. The existing display counters still measure renderer delivery and GPU settlement separately.

## Goal kinds and the order of input

Native `letGo` is a between-ticks hand command, distinct from releasing a
grip. It transfers the tool to Rigid, empties the slot and interrupts a
sampled motion. The first and last actual centres and orientations of the
last tick determine release velocity. Placement starts at rest. An empty
hand can exchange, and a second release reports `EMPTY_HAND`. Its instrument
id is the empty string. A successful input reports `toolStateChanged`.

New worlds report `nativeWorld.failureRevision=7` with Soft archive 18
([what each revision changes](rehearsal-performance/31-combined-build-on-a-quiet-machine-i1.md)).
Revision 7 gives brain tissue an ASSUMED viscosity, 0.1 s times its shear
modulus. It removes the jumps of released tissue (up to 1.45 mm in a tick)
and leaves the hold at rest as it was (56.0 mN before and 41.1 mN after the
cuts on `op12`).
Revision 8 is opt-in with `RESECTIONLAB_NATIVE_FAILURE=8`. Under holds
or external contact, a supported elastic layer can bear against several
rigid faces at a concave corner. The nearest face and each perpendicular
face neighbour have separate unilateral rows. Extra rows are rebuilt from
current occupancy. Each solved step still has to pass the existing rest
test. The independent held-viscosity setting is unchanged. Earlier
recordings retain their declared policy. See the held corner tests in
`tests/test_physics_gravity.py`.
Revision 3 retries a failed ordinary solver-1 linear step with a stable
contact set once from zero free displacement at the original tolerance.
Revision 2 retains the atomic stop without this retry.
Each rate event and the session summary count `softFallbackTicks`
since runner start, including across Reset. The summary also counts
`softFallbacks` by region. Each latency tick gives that tick's count.
The started event, rates, timings and summary also carry
`softRejectedSettles`, the current world's count of failed static
initializations, including before tick one. Reset restores that count.
A stop holds deformation for the entire step, arrests velocity, lets
stress relax and counts strain exposure. No failed trial force or tear
is applied. See [D2](rehearsal-performance/28-free-deformable-pieces-p3c.md#thin-stiff-layers-d2-december-20).
Restoring older archives gives revision 1, including historical errors.

`RESECTIONLAB_NATIVE_STRANDS=1` (off by default) declares strand revision 1
on a fresh world with the linear law and solver 1. Cuts side by side leave
slivers one element wide. The solver's fine level then solves each such
strand exactly instead of node by node, to the same tolerance. Soft archive
21 stores the choice and `soft.parameters()` reports it as `strandRevision`.
See [ten cuts](rehearsal-performance/35-realtime-rehearsal.md#what-grows-with-each-cut).

`RESECTIONLAB_NATIVE_FIELD=1` (off by default) declares field revision 1 on a
fresh world with the linear law and solver 1. A coarse layer then lies under
the brain's cover, and tissue keeps what a tool did to it instead of returning
to the scan. Soft archive 22 stores the choice and the layer's state.
`soft.parameters()` reports it as `fieldRevision`. See
[the layer](simulator-qualification/06-whole-field-layer.md).

`RESECTIONLAB_NATIVE_EDGE_SPLIT=2` (off by default) lets scalpels, knives and
scissors part tissue without removing any. Each such instrument declares
`edgeSplitRevision` 2. Grid archive 5 stores the links the blade cut, and
FIELD 24 `cutLinksV1` (U32 x 3) publishes them: the cell of the lower sample;
its sub-sample in bits 0-5, the axis in bits 6-7 and the crossing in bits
8-15 (0 at the lower sample, 255 at the upper); and the normal as three
signed bytes, towards the upper sample. The field is sent only when an
instrument declares it. See
[cuts without a width](simulator-qualification/07-cuts-without-a-width.md).

The started event's `nativeWorld.sheetRevision` reports the restored
soft family's layer law. Revision 1 uses the original mean-dilatation
elements. [Revision 2](rehearsal-performance/28-free-deformable-pieces-p3c.md#thin-stiff-layers-d2-december-20)
also records the last converged anatomical contact pairs and their active
flags in Soft archive 17. The optional free-piece law is independent.

The started event's `nativeWorld.contactParameters` reports
`recoveryMmPerS`, `recoveryRangeMmPerS` and `recoveryProvenance` on
worlds with the unloading law. The ASSUMED range is 0–10 mm/s, from
command travel alone to an extra 0.25 mm per 40 Hz tick. This is a
sensitivity interval, with no measured hand recovery rate. Contact 9
stores the value. Contact 8 retains the implicit 2 mm/s.

With `RESECTIONLAB_NATIVE_APERTURE=2`, the started event's
`nativeWorld.apertureParameters` lists each participating tool's
`apertureRevision`, `gripForceCapN` and `gripStiffnessNPerMm`. The hand
reports the admitted `jawOpeningMm`. Contact 10 stores the uncompressed
opening for repeated closure. The last sweep's `apertureForceN` is a
diagnostic. Earlier scenes keep the commanded opening.

`RESECTIONLAB_NATIVE_GRIP=2` declares grip revision 2 on a fresh Sandbox (Grasp
archive 7; without it 5, unchanged). The jaws hold the material between them
along their whole length. They close at `jawClosingSpeedMmPerSecond` (20,
assumed), push the air out and press the material until its own stiffness bears
the clamp. The `hands` row reports the opening that results, between the jaws'
axes. Only what both jaws press is held, another loose piece between them keeps
them apart until it has left, and a `grasp` stays active until they have
closed. A `grasp` with a pose reaches ahead with the jaws as open as they are,
closes where the stroke ends or bone, a tool or the hand's limit stops it, and
opens them again when nothing was between them. A piece whose last attachment
goes while they hold it becomes a rigid body in that tick, turned as it was
held, and the grip passes to it. That needs `RESECTIONLAB_NATIVE_SEPARATION=2`
too; with the grip alone a free piece stays tissue until it is let go, and is a
body then. Of several pieces the jaws keep the one with most of the material
between them, or the attached tissue if that has more; the others are bodies as
well. Held samples that are cut or aspirated away leave the grip, which ends
when none is left. The jaws draw that body by a damped spring as stiff as the
pressed material is in shear (`stiffnessNPerMm`), so bone, tissue, tools and
other bodies stop it. On tissue and on a body they pass on at most the force
they close with (`bearsN`, up to the clamp) along their closing direction and
friction times that across it, in the step that applies it. Beyond that they
slide on what they hold; samples that leave their faces are let go, and the
grip ends by `GRIP_SLIP` when none is left. A stretch along the closing
direction beyond that force ends it by `CLAMP_FORCE_LIMIT`.
`World.grasp.hand()` reports the force passed on (`reactionN`, `momentNmm`),
the force that holding without a limit would have taken (`demandN`), the
stretch (`lagMm`) and the slide of the step (`slidMm`). On `release` it falls.
The jaws may leave the dent they stand in, but come no deeper into it. The grip
revision cannot change while jaws hold, close or stand in a piece they let go.
The piece's `rigidBodies` row can start turned. An instrument picked up in the
jaws stays fixed to them.

`RESECTIONLAB_NATIVE_SEPARATION=2` declares separation revision 2 on a fresh
Sandbox (Attach archive 5; without it 4, unchanged). Tissue that jaws pull
past its region's `tensileTearStrain` parts along source-cell faces. The
material grid keeps the parted faces (archive 4 once there is one) and no
sub-sample is removed: `materialBoundaryV1`, `removed` and the volume by label
do not change. A parted face carries no stiffness, tie or bond, so a piece is
free when its last attachment parts or is cut, and whole cells go with it. The
grip does not end by `GRIP_TEAR`. Tension then clears nothing except under an
edge, a dissecting tip or a turning burr.

A component of at most `debrisSamples` (64 sub-samples, 1 mm3) that no jaws
hold becomes a crumb: its samples leave the grid and lie, counted by label, in
the source cell where they land along gravity. A driven suction mouth takes
crumbs within its bore and declared draw, up to its aspiration capacity.
`world.attach.crumbs()` returns the loose amounts by cell and label and the
aspirated amounts by label. Crumbs are not published or drawn.

Tissue stops a body where it lies at rest. The pull has drawn the bed up, so a
piece that comes free in the jaws overlaps the rest place of cells it only
touches. Those cells do not stop it until it has been clear of them once
(grid archive 4). Under revision 2 any other tissue in its way stops it like
stone, and the jaws end by `GRIP_SLIP`.

`RESECTIONLAB_NATIVE_SEPARATION=3` adds to revision 2 that a free piece of soft
tissue gives way where it touches (`rigid_yield.hpp`): against fixed material
and other such pieces it carries pressure in proportion to its overlap, as
stiff as the equilibrium moduli of the layers squeezed. It is drawn out past
an edge that stands in its way with the load that takes, lies as deep as its
weight presses it, and slides down what is steeper than its friction (0.5)
holds. Its row keeps one rigid pose, the overlap stands for
what is flattened, and the fixed tissue is neither moved nor loaded by it.
Tools and stiff bodies stop it as before.

`RESECTIONLAB_NATIVE_SEPARATION=4` replaces revision 3 where that failed (`rigid_core.hpp` states the law and its
assumptions; revision 3 stays selectable). Bone, and tissue at least ten times as stiff as the piece, are walls: the
piece without a layer of one sixth of its own thickness on every side never enters them, at any speed or pull, and the
layer gives way with the piece's modulus. Bodies come to rest as heaps, each borne by something that does not move. A
piece that leaves the grid is held where it is. A crumb lies on what is below it, tissue or a body, and falls on when that
goes. `separationRevision` cannot change while crumbs, aspirated amounts, parted faces or beds exist.

`RESECTIONLAB_NATIVE_SUPPORT=4` checks support of soft groups through whole faces of samples, so tissue on a stem of one
sample stays attached. An island held only by its tie to bone is free when the bone goes or the tie is released. Islands
that nothing holds when the world is made are named once (`startIslandsV1`) and come free when they are first touched.

`RESECTIONLAB_NATIVE_SUPPORT=5` excludes the original beds of moved exposure bodies when finding those islands.
A retained cell with no other support now appears in the initial list even if it touches a folded flap's former
bed. A cell tied to retained bone stays supported. Cells assigned to loose bodies during the take still count
in the start inventory. The attach archive stores the support revision. The list is derived on demand and also
affects detachment checks, so recordings through revision 4 retain their original rule.

`RESECTIONLAB_NATIVE_SUPPORT=6` also reads `surfaceEstimateV1.vesselTies` when present. Its two sorted lists,
`vesselLabels` and `tiedLabels`, are recorded with the support revision. This is an assumed attachment. One
retained sample sharing an uncut face with a supported component of a listed non-vessel label can hold a vessel
component. A nearby sample, a folded bed and a loose piece provide no support. A bed that detaches further away
also wakes its overlying vessels. The vessel can still reach the far field directly. Merely retaining half its
original material does not hold a declared vessel up. This rule grants no stiffness, strength or load transfer.
Without the lists, support follows revision 5. Replaying earlier revisions uses the recorded rule and archive layout.

`RESECTIONLAB_NATIVE_GRIP=3` presses everything between the jaws, attached and loose, as layers in series. Each layer
is held by its own friction, and the opening is that of their summed thickness. `World.grasp.hand()["layers"]` lists them.
Blades that close through the air are stopped by bone and by the other tool. One that meets either pushes its hand aside
by up to the clamp force, and a reach ahead goes on past what it only leans on that much.
With separation 4 a driven suction mouth also holds a loose piece that covers it, and takes up one that fits its bore.

`nativeWorld.contactParameters.projectionRevision` is 4 for a new world (Contact 15), 1 for the
original soft-reaction response and every recording that carries it. `RESECTIONLAB_NATIVE_PROJECTION=1|2|3` selects
the earlier laws for a new world. Under revision 2 Contact 11 bounds the reaction-driven target before the obstacle
sweep. At excess load the travel budget is the command distance plus
`recoveryMmPerS` times the step. Below the cap it is at least the
maximum steering distance for that step. The hand releases its
offset when that motion carries the tip into air. Placements, free flight
and cutting edges keep their own motion. Restore takes the revision
and aperture declaration from the archive.

`RESECTIONLAB_NATIVE_PROJECTION=5` selects Contact 17. During passive contact the hand estimates stiffness
from the change of the complete reaction vector and retains the tangential spring in its implicit step.
A stiff slide stops retrying once a sweep gains at most 2% of the remaining requested distance.
Free material uses a conservative contact band of up to 0.001 mm for short advances. Closing points still
require the ordinary impulse law and the actual gap still determines penetration. Contact 16 wraps the
base version during a pending release, including a snapshot between cancellation and the next tick.

Revision 3 adds four rules, so that a tool never moves further in a tick than its hand:
- A first touch has a tangent, measured from the air the tool came from. Without one a cutter that squeezed tissue
  against a retractor was thrown 2 mm out and back every other tick and cut nothing.
- The lean a goal drops (`releasePush`) is not travel the tool may catch up in that tick.
- A tool slides along the other hand's tool, without friction, instead of standing against it.
- A tool stopped by a loose piece it cannot move goes on along the piece (`rigid.cpp`). Before, a retractor drawn out
  past one stood for six ticks and then followed its hand 2.3 mm in one.

Revision 4 (Contact 15) lets a tool leave stiff anatomy (bone, a vessel, stiff dura) the way it leaves a flap. A tool that leans on
it can roll, turn along it and draw back along its shaft: a `releasePush` goal with a pose keeps only the part of the turned lean
along the turn it asks for, and a turning or outgoing step that is microns too deep over the 0.25 mm samples is lifted out, at
most 0.05 mm off the place the goal holds. A straight push in is not lifted and stops as before, with the same force. Under revision 3
a shaft on a generated bone edge refused a pure roll and a turn along the edge, and a cutter leaning on a vein came 2.6 mm of the
50 mm back. A turn into bone now gives about 0.8 degrees before it stops, no deeper than 0.05 mm (none under revision 3, same
edge). Stiff intact dura is NOT MEASURED: in the prepared exposure the dura is soft or a moved flap.

A withdrawal counts the distance commanded, under every revision, so a tool that is truly held (a cutter placed 0.82 mm inside a vein
in the prepared exposure) is taken out of the field once that distance has been counted, without having moved. Two gaps stand beside
it: a raw `place` 0.82 mm inside a vein is accepted, and a tool embedded like that does not come out under revision 4 either.

`contactParameters.movedBodyRevision` is 3 for a new world with a folded scalp or dura flap or a parked bone flap
(Contact 14, carried in 15): the body is a fixed, stiff obstacle where it is posed, met as bone is by tips and shafts and by the
stroke, way, working-space and placement checks. It does not bend, slide or get pushed aside. In such a world a
sweep step that gains under 2 % of what it asked for ends that tick's sweep, and the tool goes on in the next tick.
A tool leaning on such a body can turn away, roll and slide on it: a `releasePush` goal with a pose keeps only the part of
the turned lean along the turn it asks for, and a step that is microns too deep over the 0.25 mm samples is lifted out, at
most 0.05 mm off the place the goal holds, so a turn into the body still stops. Revision 2 (Contact 13, December 25, 2026
only; `RESECTIONLAB_NATIVE_MOVED_BODIES=2`) lacks both, can hold a tool that is asked to turn or draw along a flap, and keeps
`projectionRevision` 3.
Its pose is authored (ASSUMED), so a stop on it is a limit of this prepared exposure, not patient evidence. Under 1
(`RESECTIONLAB_NATIVE_MOVED_BODIES=1` and every earlier recording) it stops nothing.

A tool pressed on stiff, clamped tissue can still step back and forth by up to its own 0.125 mm a tick.
A tool stopped by a force cap as low as the tissue's own push tries a further 0.125 mm about every two seconds. Under
failure revision 7 the tissue then pushes back with about twice the cap for one tick and settles within 20 ticks.

The started event's `nativeWorld.bodySoftRevision` reports the runner's
actual baseline, including a resumed world. Revision 1 collides with the
retained material without loading soft tissue. Revision 2 loads and
activates tissue and is experimental. Revision 3 tries a supported
linear patch with swept collision behind it. Detached islands, Ogden
and layered solves, hand sweeps admitted before the soft solve and
rejected impact trials use retained support. The experimental indicator
does not mean the tool is currently loading tissue.
Rigid archive 8 stores this value even in an empty world. It also
admits motion against rigid bodies before tissue rows and clips cutting
edges against bodies under one-way support. Versions 6 and 7 imply 2. Older archives imply 1.
A fresh Sandbox selects 1 unless `RESECTIONLAB_NATIVE_BODY_SOFT` is 2 or 3.
For a transitional recording with no initial Rigid section, Contact 7
identifies Rigid 7. Contact 6 ran with Rigid 4, 5 and 6. Replay reads
the terminal section for those starts. A raw ambiguous start without
that evidence uses 4 unless restored with an explicit `omitted_rigid`.

Native FIELD 16 `releasedInstrumentsV1` is keyed by rigid body id. Each
float64 row holds the zero-based index in the start's
`nativeWorld.assembliesV1`, jaw aperture in mm and three tip-local centre
coordinates in mm. Read this metadata on insertion or full replacement.
While the tool moves, `rigidBodies` carries its centre, orientation and
velocities on every changed tick. Recover the tip by subtracting the rotated
offset from the centre. Reset removes the row and the mesh.

Native FIELD 21 `staysV1` is keyed by the stay's id. Each float64 row holds its bite and its instrument's tip (RAS mm, six
values), the force in N that the tissue bore in the last solved tick, 1 while a hand has the line and 0 while the
self-retaining arm has it, and the instrument's index in `nativeWorld.assembliesV1`.
It is present only in a scene that declares a stay (`RESECTIONLAB_NATIVE_STAY=1` through `4`) and once one has been placed. A line
that ends is reported in `holdEnds` with hold `stay`. A continuous Apply press toggles a stay on its first tick only.
If a steering update keeps Apply down after a release, the following accepted tick with no new effect reports
`TOOL_STATE_ALREADY_SET`. The hand card retains the original result. An actual miss still reports the reason from the
engine. See [the publication tests](../tests/test_physics_episode.py) for both the hook and the suture.

Under `RESECTIONLAB_NATIVE_STAY=4` a new line records `stayRestRevision=2` on the bite input.
Its initial tip-to-bite distance is slack. Pulling stretches the line under the same force, purchase
and failure limits used after taking it back from the arm. Earlier recordings retain their initial pull.

Native FIELD 23 `softPiecesV1` and FIELD 22 `softNodesV1` are the soft solver's own field, of the regions that declare
`drawnElements` (the scalp of `RESECTIONLAB_NATIVE_SCALP_LAW=2` and `3`, and of `RESECTIONLAB_NATIVE_EDGE_SPLIT=2`). They are display only: not state and not in a digest.
Keys are stable slots with the region's index above bit 24 (1 scalp, 2 dura). A piece is 25 u32: the place of its element
(two cells an edge) in ten bits an axis, its eight node keys (corner order z, y, x fastest first) and its 512 retained
quarter-millimetre samples (`(x * 8 + y) * 8 + z`). A node is the f32 bits of its RAS displacement in mm; a node without a
row is in its place. The scalp is drawn from them ([`softField.ts`](../desktop/src/viewer/softField.ts)): each point follows
the piece that holds the nearest retained sample, so the two lips of a cut move apart as they do in the world.
`RESECTIONLAB_REFERENCE_PATHS=native-cell-pose` keeps the earlier drawing from `deformation`, one displacement a cell.

With `RESECTIONLAB_EPISODE_LATENCY=1`, each native timing row can also
carry counts of released instruments asleep, awake with an impulse or
soft load, or awake without either (`releasedAsleep`, `releasedInContact`,
`releasedInFlight`). The counts are taken after the timed tick. A stall
does not establish rest. `rigidStalls`, `rigidSoftOverlapMm` and
`rigidDeepestMm` refer to the whole rigid family in that tick.
`scripts/native_tick_trace.py PACKAGE --native --release --out R.json`
requires a confirmed release after Resume and a subsequent tick.

`setGoal` takes the kinds of `surgical_episode_loop.GOAL_KINDS`: `place`, `move`, `steer`, `apply`, `hold`, `grasp`,
`release`, `withdraw`, `activate`, `deactivate`, `exchange` and `extract` (December 13: `grasp` and `extract` added).

- `grasp {slot, parameters?, pose?}` is the engine's `grasp` (tumour, membrane and bone-flap forceps; dressing forceps
  and the Raney clip applier on an operative scene). Without a pose it is one control in place, a checkpoint of its own
  like `hold`. The engine closes the jaws only at `jawOpeningMm <= 0.5`, so send `parameters: {jawOpeningMm: 0}`.
- `hold` and `grasp` may carry a `pose` (with `speedMmPerSecond`, `angularDegPerSecond`, `pivot` as for `move`): a closing
  stroke steered toward the pose at the declared caps, one `hold` or `grasp` control per tick (each tick a checkpoint),
  ending `done` at the pose or at the first tick on which the hand holds, or `partial` with the engine's contact reason.
  This is the route of a practice hold or grasp, which sends a path: an inactive instrument stops at contact short of
  the tissue it should take, so an in-place grasp there touches nothing (`no_material_effect`). A retractor that already
  carries tissue (`softReactionN` ≥ 0.005) is held in place: the page sends `hold` without a pose.
- `extract {slot, parameters?}` is the engine's `extract` of the hand's grasped fragment, membrane or flap. It is not a
  quantum control: like `exchange` it runs between ticks as its own recorded action (`operation: 'extract'`, one tick's
  duration, ending on a world tick), when it reaches the head of its hand. Its `inputEffects` row and `goal` event are
  those of an exchange (`operation: 'extract'`, revision of the next POSE; `status: 'rejected'` with the engine's reason,
  for example `GRASP_BEFORE_EXTRACTION`, `MOVE_FRAGMENT_THROUGH_EXIT_BEFORE_EXTRACTION`, a null revision).
- `move {slot, apply: true, stroke: 'touch' | 'feed', parameters, speedMmPerSecond}` (native, no `pose`) is a powered stroke
  whose end the engine chooses. At the tick boundary that takes the command, the stroke query (`physics/stroke_query.cpp`)
  checks the approach from the hand as it is. A clear stroke starts at that boundary as an ordinary `move`, to 0.25 mm past
  the first tissue it can fragment (`touch`) or to the end of the clear feed (`feed`); the command log holds that `move`, so
  replays need nothing new. Otherwise nothing is powered and the `goal` event and `inputEffects` row are `refused` with
  `NO_CLEAR_STROKE: <sentence>`. Either way a `stroke` event `{inputSeq, slot, answer}` says what was decided.
  The press waits in the command reader for that boundary and the check, so no later command can overtake it: a release
  read first would leave the tool powered. A command of either hand read meanwhile would have waited for the same boundary
  anyway. The mailbox lock, which the publisher and a stop also take, is held for one boundary at a time: if the hand moved
  since the pose the check was given, the lock is let go before it is asked again. `answer.clearance.mailboxMs` is the whole
  wait and `heldMs` the longest hold.
- `steer {slot, velocityMmPerSecond, parameters: {pressN, pressDirX, pressDirY, pressDirZ}}` (native, O1, December 21) is
  a light, steady press: while it is the hand's goal the command's offset from the actual tool along the press direction
  (the given unit vector, the operator's view into the field; else the tool's shaft) is held at `pressN / k`, so the
  hand's own capped spring rests on the tissue at `pressN` newtons while the velocity draws the tool. Toward the tissue
  the command follows at most at the steering cap (15 mm/s); an offset above the set force is released at once. A steer
  with a press may have zero velocity. A goal without `pressN` is unchanged, so every recording made before it replays
  to its digest (`physics/contact.cpp` PRESS, `tests/test_physics_cutting.py` press tests). The desktop sends it while
  **R** is held.
- `stroke: 1 | 2 | 3 | 4 | 5` on a `steer` or `move` goal (native, O3) draws a tool over or through tissue the way a hand does. While the
  tool touches, the hand keeps leaning on it along the shaft by what it last pressed with (4 to 8 N; 4 N if it never pressed;
  lifting forgets it) and moves only across the shaft, so the tool rides up and down with what it rests on. A steer mostly
  along the shaft is an ordinary press or lift; one that presses while it moves draws firmly (8 N). `2` to `5` are for a blade: it moves only in its own
  plane and turns about its shaft toward the asked direction as it travels (1.5 mm of travel, at most 60 degrees/s, never on
  the spot). `3` is `2`, except that a blade more than 20 degrees across the asked line is first rolled to it, at 240 degrees/s whatever its
  travel: under `2` a limb begun square to an edge stood still for 0.4 s and began with a bend. A session declares its law
  with `RESECTIONLAB_NATIVE_BLADE_STROKE` set to 2 through 5. The scene keeps it with the blade, `started.nativeWorld.strokeRevision` tells the page, and a
  recording keeps what its goals carried. The engine sets the roll, so a `move` goal's own quaternion follows it. Where its own cut left the tool nothing to
  rest on it is still drawn and sinks up to 1 mm to find it. The numbers are assumed, not measured on
  a surgeon's hand. Where a law is declared the desktop sends it for a native scalpel moved by arrows or an image drag, with the motion slid along
  the line of sight into the plane across the shaft (`live-manipulation.ts acrossShaft`). In a session that declares none it sends no `stroke`: the scalpel is steered like any other tool. A goal without it is unchanged
  (`physics/contact.cpp` STROKE).
  `4` is `3` with the depth left to the hand. `1` to `3` lean on the tool again every tick, so a blade drawn sideways through tissue that asks
  less than 4 N goes down until something stops it. Under `4` a draw goes as deep as the goal's own part along the shaft takes it, with
  up to 8 N of requested forward spring load. A rising surface can compress the spring further. Only a tool that something stiff has stopped, bearing 6 N for 0.1 s beyond what the edge pays for its cut, is drawn with a lean, the
  one it was pressed with (up to 8 N). Where that support falls away the tool follows for 1 mm under its last rest. A lift, or a goal without
  `stroke`, ends that. The law reads no material. To cut to bone, press until the hand is stopped and then draw, or press while drawing.
  Under `5` the hand yields excess axial preload during a combined press and draw, up to the steering speed cap. The total reaction still includes cutting and lateral resistance.
  On a released `move` only, `strokeEnd: 1` reports a partial stop when the remaining displacement lies across the flat below the 0.5 mm turn threshold. The blade stays in its plane.
  The native desktop cancels a positional finish still outstanding after 750 ms and discards accumulated motion. A fresh steering key can interrupt it sooner.
- `releasePush: 1` on a `steer`, `move` or `withdraw` goal (native) lets a tool leave what it leans on at once. The hand's
  command may stand up to the coupling cap (5 mm at 10 N) beyond a stopped tool. In the goal's first tick the part of
  that offset opposed to the goal's motion is dropped; without it the command first walks back to the tool (350 ms for a
  withdrawal, 1 s for a pull-back at 5 mm/s). A held or attached load keeps its pull. The bridge adds it to every live goal
  without `pressN` (`physics_episode.py _native_goal`). A goal without it is unchanged, so earlier recordings replay to
  their digest (`physics/contact.cpp` RELEASE, `tests/test_physics_contact.py`).
- `handBack: 1` on a `release` or `letGo` goal (native): an instrument never vanishes from tissue it holds aside. A release
  gives a mounted blade back to the hand where it stands, still loaded, and the tissue follows as the hand draws it away
  (`withdraw`, `steer`, `move`); a `letGo` leaves a mounted one on its arm. A release by a hand that now carries another
  instrument is refused `ON_ITS_ARM` while the parked one carries load, and a `letGo` of a tool that is not mounted but
  holds more than 5 mN of tissue aside is refused `HOLDS_TISSUE_ASIDE`. Without the parameter the blade left the world in
  the goal's tick and tissue drawn 6 mm aside sprang back up to 4.4 mm in that tick. The bridge adds it to every live
  goal; a goal without it is unchanged, so earlier recordings replay to their digest (`physics/grasp.cpp`,
  `tests/test_physics_grasp.py`).
- Effect rows of a blade driven mostly along its own normal carry `noRemovalReason: BLADE_FLAT_ACROSS_CUT` (cutting
  family version 10, new worlds; archives of version 9 or earlier keep `BELOW_CUTTING_LOAD`): the card says the flat of
  the blade is across the cut and which keys turn it.
- Refusals keep the engine's words: a grasp by an instrument without that operation ends `refused` with
  `QUANTUM_CONTROL_REJECTED:<slot>: UNSUPPORTED_OPERATION_FOR_TOOL`; an extraction by one is rejected
  `UNSUPPORTED_EXTRACTION` (or `UNSUPPORTED_OPERATION_FOR_TOOL` when the mechanics revision has no extraction path).

**Order of input** (December 13). The goals of one hand keep their mailbox order and only the two
named below are dropped before a tick sampled them. A newer goal takes the hand at once only from a goal that yields: one a tick already sampled and that is a
pose target (`move`, `steer`), an open-ended `apply`, or a one-tick goal whose control ran; that goal ends `replaced`
(a one-tick goal `done`), as before. Otherwise the newer goal waits in the hand's queue: behind a goal no tick has
sampled, behind a `withdraw` or an `apply` for `seconds` until it ends, and behind every goal already waiting. Two goals
are dropped before a tick, each with its own `superseded` row (`REPLACED_BEFORE_TICK`): a `move` or `steer` that no tick
sampled, by a newer `move` or `steer` of the same hand; and, in a live native episode, an open-ended `apply` that no tick
sampled, by a `move` or `steer` right behind it with the device on (`apply: true`), which does what the dwell asked for
and moves too. The runner notes the second kind in its log (`overDwell: true` on the newer goal): a replay drops the same
dwell, and a recording without the note replays as it ran. `RESECTIONLAB_REFERENCE_PATHS=native-dwell-waits` keeps the
newer goal waiting one tick behind the dwell. A one-tick goal hands its ending tick
to the next waiting goal, so a burst such as activate, move, move, deactivate, exchange runs as the activate's tick, the
newest move (one tick, then it yields), the deactivate's tick and the exchange, each with its own `inputEffects` row,
in that order. An exchange or extraction that waited is reported when it runs, between the goal events of the goals that
ended before it. `cancelGoal` ends the hand's goal and every goal waiting behind it (each with its own `cancelled` goal
event; the cancel's row names the running goal). `pauseEpisode` cancels waiting goals the same way. The removed
`EPISODE_TRANSITION_PENDING` refusal (a goal posted behind a pending `deactivate` or `release`) is now a wait.
`RESSECTIONLAB_REFERENCE_PATHS=episode-goal-replace` restores the earlier rule (the newest goal replaces any goal,
sampled or not, with that refusal) for differential runs of recorded mailbox traces.

**When a tick starts** (native, December 25). A tick is due every 25 ms. A fresh input (any `setGoal` but an open-ended
`apply`) starts the next tick at once if the engine is idle, at most one period before it is due; the ticks after it keep
the schedule. Simulated time therefore leads the wall clock by at most one tick and the lead never accumulates; the step,
the order of input and the ticks of a hand without input are unchanged. A dwell alone waits for its time, because the
feed that replaces it usually follows within 3 ms, and so does a `cancelGoal`.
`RESECTIONLAB_REFERENCE_PATHS=native-tick-on-schedule` starts every tick when it is due. `inputAdmission.tickStart` in the
started event, the closing summary and the native recording says which rule ran: `input` or `schedule`. It is a fact about
the take only: a recording stores the tick that applied each command, so a replay does not read it.
`inputTiming.mailboxEpochMs` is on the ticks' steady clock; the system clock drifts from it by several ms in a long session.

**Native input admission** (`started.nativeWorld.inputAdmissionRevision: 2`, also on the native recording).
The renderer sends `inputEpochMs` with each native `setGoal` and `cancelGoal`, using the ordinary input's
`performance.timeOrigin + inputAt` before any app queue. The bridge maps this to seconds since runner startup
on the pacing clock, bounds it to startup through receipt and uses receipt if omitted. The latency meter is optional.
Both edges keep their own times. Before tick `r + 1`, the runner applies the FIFO prefix eligible by that tick's
scheduled time (start plus `r / rateHz` plus paused time). Older owed ticks run with their existing goals.
The runner checks its mailbox before each tick and runs due ticks back to back without a catch-up limit.
An event that arrives after its boundary can first affect the next unrun tick. Already completed work stays final.
Internal stops generated by the simulation keep their own boundary. A cancellation is always admitted and ends
a held motion on the release timestamp. Deactivation, release, letting go and Stop are eligible immediately
in mailbox order. Explicit unpaced replay still takes its commands on the recorded revisions.

For example, if 759 ticks are owed at the press and a release 100 periods later arrives after 852 ticks have
run, the goal covers ticks 760 through 859. The recording logs actual application revisions 759 and 859.
Replay uses those revisions directly, including for recordings predating this field. For differential tests,
`RESECTIONLAB_REFERENCE_PATHS=native-input-immediate` restores revision 1, which drained all available commands
before the next tick and reset the pacing anchor on resume. No solver or snapshot format changes.

The live native mailbox samples debt even during an unfinished tick. Revision 2 declares `inputAdmission.warnTicks`
(4) and `refuseTicks` (40) with the revision in the start, summary and recording. Below 4 ticks the hand takes
input normally. From 4 the hand card warns how far behind it is
(**Simulation behind · 0.3 s**); up to 39 every motion is still taken. At 40 or more a new motion or activation
gets a `SIMULATION_BEHIND` refusal with its own sequence, input effect and goal end. The card says
**Simulation behind. Motion not started. Release and retry.** New work stays blocked until debt falls below 4.
Cancellation, deactivation, release, letting go and Stop bypass the block. The thresholds are 100 ms and 1 s at 40 Hz.
The summary counts each accepted mailbox command in the warning band (`acceptedBehind` and
`acceptedBehindByCommand`) and each overload refusal (`refusedBehind`). The live session meter and
`summarize-live-practice.mjs` add those counts across episodes. Either count fails a timed session's input latency
gate, including when a refused goal has no matching frame. Recordings and untimed checks cannot qualify.

### Releasing a push toward a tracked pose

`releasePush` drops the whole opposed lean in a goal's first tick. That is right for a held key, a withdrawal or
any pose farther off than the lean: the tool leaves on the first tick instead of after the command has walked back
over up to 5 mm. A tracked hand often asks for less. With a lean of .357 mm on bone and a pose .06 mm back, the
full release put the command .3 mm past that pose, and the next pose of the same retreat was then forward of the tool.

A `move` with `trackedReturnRevision: 2` drops the lean only as far as its own pose along the step. While the pose is
still inside the obstacle the tool stands and its load falls with the pose. Once the pose has come out the tool
follows it. A pose farther off than the lean gives the same result as the full release. The law of the turn, the speed
limits, the single newest goal and cancellation are unchanged. The page sets it on every goal of a stream taken with
`returnPathRevision: 2`. Omission or 1 keeps the full release, so earlier recordings replay to their digest
(`physics/contact.cpp` RELEASE, [the hand tests](../tests/test_physics_hand_hold.py)).

### Hand tracking under load

Set `RESECTIONLAB_NATIVE_HAND_HOLD=2` before creating an operative
scene to record `handHoldRevision=2` and the actual coupling on each instrument, including the
navigation pointer and optional bone punch. Omission or 1 keeps the original scene. Replay uses
the recorded scene. No environment setting rewrites an existing instrument.

On a revision 2 or 3 scalpel, `RESECTIONLAB_NATIVE_BLADE_HOLD=2` alone
changes only hand tracking. With both hold options enabled the rigid
interface keeps the scalpel's original 4 N/mm. The two tracking settings
do not compound. The catalogue test in
[hand tracking](../tests/test_physics_hand_hold.py) checks both combinations.

Set `RESECTIONLAB_NATIVE_HAND_ROLL=2` independently when building a new scene to declare
`handRollRevision=2` on each instrument. At a stiff stop the hand measures angular
deflection from the vector and scalar magnitudes of the relative quaternion using
twice their atan2 angle. Equal orientations can otherwise produce a small apparent
lean that limits the next steering step. The threshold stays at 1e-8 radians.
Free motion, sweep angles, angular rate, spring stiffness and torque limits are
unchanged. Omission or 1 keeps the original scene and the acos calculation.
See [the hand tests](../tests/test_physics_hand_hold.py).

| Tool class | Tracking stiffness N/mm | Force cap N | Maximum offset mm |
| --- | --- | --- | --- |
| Cutting blades with their own 20 N declaration | 56 | 20 | .3571 |
| Other cutting, powered, grasping, retracting, sensing and placement tools | 56 | 10 by default | .1786 at 10 N |

These are **ASSUMED** simulator settings. A common translational spring models hand tracking.
In the loaded scalp fixture 8–15 N then needs .14–.27 mm of deflection. Tool-specific force
caps, rotational coupling, motor power, jaw clamp and stay limits do not change. A rigid chip's
grip or suction seal still uses the pre-change `interfaceStiffnessNPerMm` (normally 2).
Spring travel is measured between command and achieved pose. A separately reported grip or line
reaction need not enter that spring. This is no force or injury calibration.
See [the loaded-hand checks](../tests/test_physics_hand_hold.py) and
[admission and replay](../tests/test_physics_episode.py).

### Native admission revision 3

This rule is opt-in with `RESECTIONLAB_NATIVE_INPUT_ADMISSION=3`. The episode
declares it at start, in its summary and on the recording. It keeps revision 2's native scheduling,
warning threshold and hysteresis. `RESECTIONLAB_REFERENCE_PATHS=native-input-block-all` selects the
revision 2 refusals and `native-input-immediate` still selects revision 1.

While blocked, Withdraw joins cancellation, release, letting go, deactivation and Stop as always
admitted by the backlog gate. It remains a swept motion on its scheduled tick. An unpowered
steer or move without a positive press can also pass when it unloads the hand. The mailbox reads
both hands from one latest published native frame. It takes the dot product of requested translation
with the reaction on this hand (`reactionN - contactForceN`, since the coupling force is the hand's
push on the tool). A positive component beyond numerical roundoff qualifies. For a pose goal the
native steering law computes the first translation from the command pose, including pivot constraints.
A pure turn or tangent does not establish unloading. With no frame, withdrawal and the original
release controls remain available. The rule describes intent at admission. The field may change
before application and ordinary contact still decides what moves.

If only the opposite hand bears load, the free hand can steer or move without applying power or
pressing, or place a withdrawn instrument subject to the usual exterior checks. When neither hand
bears load the ordinary overload block still applies. No activation or powered stroke bypasses it.
Revision 3 counts all accepted commands from four ticks onward, including the exemptions at 40 or
more. They still fail the timed input gate. See `tests/test_physics_episode.py -k loaded_hand_admission`.

### Native admission revision 4

`RESECTIONLAB_NATIVE_INPUT_ADMISSION=4` keeps revision 3's admission rules. When a cancellation is at
least four ticks ahead of the next unsimulated boundary, the runner applies it at that boundary.
Immediately preceding steer, move or apply goals for that hand accompany it in order, so the engine
never samples a superseded velocity or pulse in the intervening ticks. An earlier unrelated input,
including the other hand's, retains FIFO precedence and can delay cancellation. Ordinary timing stays
in effect below the warning threshold. This does not skip ticks or interrupt a solve in flight.
Replay follows the logged application revisions. `RESECTIONLAB_REFERENCE_PATHS=native-timed-release`
restores revision 3's timing. See `tests/test_physics_world.py -k overdue`.

### Native admission revision 5

`RESECTIONLAB_NATIVE_INPUT_ADMISSION=5` applies a cancellation at the first unrun boundary
once it is one full tick overdue. It preserves sub-tick sequencing and cannot undo a tick
already in flight or work committed before a delayed event reached the engine. A withdrawal
at least four ticks overdue also starts immediately and travels along the shaft under contact.
While blocked, a stationary Space toggle on an in-hand line becomes an explicit release.
The replay records the release, so a lost line cannot become a second bite. An overdue key-up
immediately following that release waits for its one tick.

### Native admission revision 6

The [Rehearse profile](desktop-workflow.md#sandbox-profiles) selects
revision 6 unless an admission revision is set explicitly. The engine records the selected revision.
`RESECTIONLAB_NATIVE_INPUT_ADMISSION=6` lets a disengaging control cross
the time barrier of an overdue mailbox. Under debt the episode cancels
old goals for that hand before a lift, withdrawal, release, let-go or
deactivation. A translation must relieve the reaction on its own hand.
Power and positive press are ineligible. Tracked expiry still uses the
original acquisition time. Release still needs an attachment and a
withdrawal still sweeps the shaft. This changes input scheduling only.

An unrun action displaced by the stop ends as cancelled with the reason
`DISENGAGING`. Replay reads the cancellations and operations at their
recorded boundaries with their original IDs. The other hand retains its
scheduled tick. While the log can contain IDs out of numerical order,
the published input watermark advances only over a complete prefix.
The existing `native-timed-release` reference option restores revision 3
timing. See [the controlled hold](rehearsal-performance/35-realtime-rehearsal.md#disengagement-under-debt).

### Paused reach inspection

`sandboxReachMap` takes a case hash, episode ID, selected slot, tool
ID and one saved unit quaternion. The [sidecar](../src/resectionlab/desktop_bridge.py)
requires a matching paused native episode. The [worker](../src/resectionlab/sandbox_reach.py)
uses the published pause frame for the current tool direction and
aperture. It restores the prepared start in a separate reader. A continued
episode must have its original retained baseline. A missing start, changed
hand, competing query or resumed episode cannot publish a new inspection.

The answer carries the episode and pause revision, the modelled sites,
the structures and per-variant hits. It issues no tick input, takes no
publication credit, changes no recording and provides no motion command.
One publication holds the prepared geometry and up to six directional
results at its own variant settings. See the [receipt contract](rehearsal-performance/37-prepared-reach.md).

### A native Bring is a question followed by ordinary hand commands

A `sandboxWorkingSite` request with a native hand asks where that tool can
approach. A pointer supplies the actual displayed point. The answer reports
the working site, approach, offset from that point and the stand-off. An
authored grip is never substituted for the pointer. A registered site can
be offset, and the material surface can differ from the displayed mesh.
An answer does not move the tool or reserve a way through tissue.
`routeFrom` is where the hand stood in the world that was asked. When the hand
must be lifted over tissue (`routeLiftMm`), the desktop lifts it from there:
the pose it last drew can be seconds old and still in a cut the blade has left.

For a pointed surface near an opening cut in bone, Bring estimates the opening direction
from a connected component of missing bone samples. It fits a cylinder to that cut in RAS
millimetres, then requires a cross section with retained bone around the empty core.
This local estimate uses at most 32,768 cells, 65,536 removed samples and 512 hull vertices,
with radius 0.5–4 mm and an allowance of 0.5 mm at a sampled rim. Missing support,
an incomplete local cut or a failed fit leaves the earlier search available. The estimate
does not identify a safe passage through the opening. A narrow exit can still block a feed.

The opening direction gets the first full sweep, including after an exchange. A withdrawn
shaft already parallel within one degree can keep its orientation. If the estimate is unavailable,
a withdrawn shaft within 3 mm of the site still gets its previous direction checked when
retained bone surrounds an empty section of its line. The same 4 mm stand-off, optional
fully swept 4.5 mm retry for a rim graze, facing and stiff tolerances apply. The hand card
reports the pointed site's distance from the fitted line and whether that direction was used.
The pointed site never moves to the centre of the opening. A blocked direction leaves other
approaches available. `RESECTIONLAB_REFERENCE_PATHS=bring-bore-centre` selects the
previous-shaft check alone. `bring-normal-first` selects the original ordering.

**Moved tissue on Bring.** The pointed place is read against deforming tissue where it stands, so a point on bone or pericranium that a
reflected flap has uncovered is a surface. The undeformed reading still found the flap lying there and refused with `NO_SURFACE`. Tissue
moved by 0.05 mm or more within 60 mm is posed by the soft solve's displacement; all else is the grid's own answer.
`RESECTIONLAB_REFERENCE_PATHS=bring-tissue-at-rest` selects the undeformed reading.

The sidecar captures that hand's input count **before** starting the worker.
Another goal or cancel on that hand, a pause (including a quick pause and
resume), or Stop invalidates the question. The other hand remains independent.
The worker checks a three-second wall budget across both searches, while
waiting for the view and between poses. It answers `BRING_CANCELLED` or
`BRING_TIMEOUT` and discards even a late clear answer. An in-flight native
read can still take time to finish. No tick is skipped or rescheduled.
Touch and working-space queries keep their own rules.

For a hand already in the field the direct return uses the actual jaw opening.
A narrow capsule can pass entirely through a stiff fold without ever exceeding
the usual 0.7 mm grid allowance. Where that allowance leaves less than a 0.22 mm
probe radius, the planner checks the capsule against the contact tolerance
instead. The sweep follows translation and turn at the Bring rates, including
a turn in place. It bounds motion between samples and refines possible hits
against stiff samples and displaced flaps. A capsule can back out of existing
contact. A graze within a quarter of the contact tolerance may cause an
unnecessary detour. A blocked direct return still needs a clear exterior
approach. This check changes neither exterior sweeps nor contact.
`RESECTIONLAB_REFERENCE_PATHS=bring-route-grid-allowance` selects the previous
direct check. See `tests/test_physics_clearance.py -k thin`.

Where the native binding supports it, every deformed sweep of a surface
search reads the same restored snapshot under the view lock, with the GIL
released. `RESECTIONLAB_REFERENCE_PATHS=bring-live-sweeps` selects the earlier
per-sweep runner mailbox reads. Older builds use those reads too. Actual
motion still runs the current world's contact solver on every tick. See
`tests/test_physics_way_ladder.py` and `tests/test_physics_way_query.py`.

**Moved tissue on Bring.** The pointed place is read against deforming tissue where it stands, so a point on bone or pericranium that a
reflected flap has uncovered is a surface. The undeformed reading still found the flap lying there and refused with `NO_SURFACE`. Tissue
moved by 0.05 mm or more within 60 mm is posed by the soft solve's displacement; all else is the grid's own answer.
`RESECTIONLAB_REFERENCE_PATHS=bring-tissue-at-rest` selects the undeformed reading.

## Pause, resume and reset

The mailbox takes two more commands, and the bridge one more request. All three work on the one existing writer and the
one committed practice endpoint (`surgical_live_loop.py`, `surgical_episode_loop.py`, `surgical_bridge.py`); the same
commands serve Rehearse and the Sandbox.

The native runner's public `paused` flag reads the newest published
frame without consuming its events. Once it reports a pause, a reader
can record the frame serial and wait for the next control frame after
Reset without mistaking the pause frame for the reset reply.

When a native checkpoint is restored, the first soft mesh scan also checks
for edits made since that restore. Removing bone under a tied scalp or
dura layer (`peelRevision: 2`) can wake it even when every piece of soft
tissue is still present. This check uses the restored grid's edit journal
and adds no archived fields. `RESECTIONLAB_REFERENCE_PATHS=soft-restore-scan-only`
selects the earlier scan for comparison. Exercise both layers with
`pytest tests/test_physics_gravity.py -k first_bone_edit_after_restore`.

**`pauseEpisode`** (no arguments; reply `{episodeId, accepted, inputSeq}`). The writer takes it at a tick boundary, in
mailbox order:

1. every active goal ends as a `cancelGoal` ends it: a `goal` event with status `cancelled`, reason `EPISODE_PAUSED`,
   `inputSeq` the pause's sequence and `setSeq` the goal's own;
2. every hand whose instrument is transiently active (`slots[hand].active`) and that holds nothing (no entry in
   `holds`, no grip) receives the ordinary `deactivate` control through the normal tick path: two ticks (the control,
   a checkpoint of its own, and the tick that ends the goal), with guards, effects and recording as for a user's
   deactivate. Its `inputEffects` row carries the pause's `inputSeq`. A suction grip, a retractor hold, a grasp and any
   placed instrument are **not** released;
3. the writer commits (an `advance` action of the ticks since the last checkpoint, if there are any), brings the wall,
   cortical and view-field lanes to that state, and sends one FIELD for it (fields are labelled with the last tick's
   revision, the message with the next number; the first tick after a resume sends no FIELD of that number, the next one
   carries everything cumulatively; a stop while paused sends its final FIELD one number later still);
4. it emits `{schema: EPISODE_STREAM, episodeId, kind: 'paused', inputSeq, revision, simSeconds, stateId,
   deactivated: [hand names]}`. `revision` is the last tick, `simSeconds` the simulated seconds of the run so far,
   `stateId` the committed state.

Steps 2 and 3 are the Python runner's. The native world (the Sandbox default) cancels both hands' goals and pauses: it
deactivates no tool (`deactivated` is empty) and commits nothing (`stateId` is the state the episode started from). A
powered hand is therefore still powered after `resumeEpisode`, and an idle powered CUSA in tissue removes what it
reaches; a client releases it with its own `deactivate` (the desktop ends its held inputs first). On either engine a
stop, which a Reset sends, ends every goal as `cancelled` with the stop's reason and sequence, one posted in the same
tick included; a command posted after it is answered `accepted: false`.

While paused no tick runs and simulated time does not advance. `episodeAck`, `requestView`, `saveEpisode` and
`stopEpisode` behave as before. A `setGoal` or `cancelGoal` is answered, never dropped: a `goal` event with status
`refused`, reason `EPISODE_PAUSED` and its own `inputSeq` and `setSeq` (a cancel names `goal: 'cancel'`), and an
`inputEffects` row with `noEffectReason: 'EPISODE_PAUSED'`. A second `pauseEpisode` emits `paused` again with the new
`inputSeq` and the same `revision`, `simSeconds`, `stateId` and `deactivated`.

**`resumeEpisode`** (no arguments) excludes the paused wall time from pacing. Python uses `EpisodeLoop.rebase`.
Native admission revisions 2 through 6 shift the schedule only by the pause duration, preserving both pre-pause debt
and any tick started early before the pause. It emits `{kind: 'resumed', inputSeq, revision}`. When already running it emits the
same event and does nothing else. The paused wall time (from the pause to the resume, or to the stop) is added to the
summary's `pausedSeconds`: it is outside the wall budget and the rate statistics (the rate window restarts at the
resume). `CATCH_UP_POLICY.rebasedPauses` lists `save` and `pause`.

**Desktop Reset reply (A8).** After a native episode the renderer
requests `nativeResetJson` on `resetPractice`. Main consumes this
transport option locally. For that request id only the generic
operation notification carries the terminal identity. The complete
reply travels once on the request promise, with the view encoded as
JSON. The renderer decodes it before the usual baseline and state
checks. Python Sandbox and Rehearse keep their existing reply path.

**Discarded native display on Reset.** Detaching releases a pending IPC delivery, even
between receipt and the scheduled flush. On the owning native renderer's stop request
`discardDisplay: true` retires the outstanding and queued FIELD along with the delivery
timer. This flag stays in Electron. The sidecar still stops the writer, records the
episode and flushes END before the result. Ordinary stops still require consumption of
the terminal FIELD. A discarded sample never becomes a reconstruction base.

**Reset to the baseline** is a bridge request on the same path as `resumeSavedState`.

- `resumeSavedState` accepts `retainBaseline: true` (a boolean). Right after the resume installs the practice endpoint,
  the session keeps one baseline for the case: a private fork of that committed engine and the practice record (episode
  identity, position, declared laws and their recorded actions) without its rebuildable branch snapshot. Without the
  argument nothing is kept and the resume is unchanged.
- `resetPractice {caseHash, expectedEpisodeId}` (`surgicalRehearsal`) names the displayed practice episode (anything else:
  `EPISODE_STALE`; no retained baseline for this open case: `PRACTICE_BASELINE_MISSING`; both are checked before anything
  is stopped). It (1) stops a live episode writer of that session with reason `reset`, without saving, and joins it, so
  its terminal frames have gone out and its last commit is in the cache; in the sidecar the supersede of the running
  episode names the same reason; (2) discards the deferred commit, the live view base and lineage, the sole-writer
  identity and the frame and material-section engines of that case; (3) installs a fresh fork of the baseline engine
  (topology, removal field in either store, deformation and mechanical history, holds, instrument slots and activation,
  injury, fluid, heat, clock, random generator, actions and history) and the record under a **new** `practice-<uuid>`
  episode id, so the old id is refused by every later `surgicalEpisode`, `resetPractice` or `step` (`EPISODE_STALE`);
  (4) replies with the reply of `resumeSavedState` (the view to install, `branchId`, `practiceEpisode`, the practice
  admission and metrics), whose `view.stateId` is the baseline's. The baseline stays for the next reset. The archive
  snapshot of the restored endpoint is written by the next request that reads the archive, as after a commit. No history
  is replayed and nothing is read or reopened. A record bound to cranial planning roots refuses
  (`PRACTICE_BASELINE_UNSUPPORTED`): their registry names the episode id.
- A later `resumeSavedState`/`practice` start without `retainBaseline` drops the baseline, as does a replay-verified
  open; a baseline of an earlier open of the same file (another case entry) is never used.

## Material boundary view schema v3

Accept `resectionlab.material-boundary-view.v3` with law `pia-clipped-v3` and a `labelBoundary` declaration. The existing v1/v2 layouts still apply to views without the declaration. Read `shape`, the rest voxel-to-RAS `affine`, and `subSamplesPerAxis` as before. `labelBoundary` carries the law record. The `rows` array is sorted by source cell, with one entry per cell. A displaced flap has a row even when it is far from an edit.

Each row is `[cell, label, vacant, f, g, carrier]`.

- `cell` is the C-order rest cell id `(i * ny + j) * nz + k`. `label` is the original uint16 label. The boolean `vacant` overrides that label as a material classification. In particular, a held, supported or parked body is vacant at rest and must take precedence over static geometry there. Its own displayed body comes from the existing exposure-body path.
- `f` and `g` are signed int8 arrays, each of length S = n³, encoded as base64 of the raw bytes. Sample bit `(a * n + b) * n + c` has fine-lattice coordinate `q = n * [i,j,k] + [a,b,c]` and rest voxel coordinate `(q + 0.5) / n - 0.5` on each axis. For either field, null means an array of +127. Both fields are already evaluated by the contact builder's rules. In particular, absent sources, lowered vacant fronts and the carrier's f are already accounted for. Multiply by the distance quantum only when displaying a distance in mm.
- `carrier` is a base64 signed int8 array of the same length. Null means all -1. -1 is uncarried, -2 means a positive label term with no eligible carrier, and 0–63 select an offset in the stencil below. A carried point's ownership is the sample at `q + STENCIL[carrier]`. Use floor division by n to get the carrier cell and the remainders to get its bit. This is a fine-lattice offset, so it can change the bit without changing the cell. For a negative code, the ownership stays with the point itself and the encoded fields already describe whether it is solid.
- `bandDigest` includes these exact rows. There is no second array of vacant rows. Outside the published wall, the existing static layers still supply the scene. Use explicitly published rows first, including those with a nonzero original label and `vacant: true`. An omitted unlabelled point beyond the wall skin defaults to f = g = -127. Exact wall/contact comparisons apply where the required labelled corner rows are published.

Generate the stencil by adding every ordered pair of offsets from `[0,0,0]`, the seven nonzero binary vectors, and their negatives. Deduplicate, remove zero and sort by squared length, then lexicographically by all three components. The resulting order is the 64-entry `surgical_label_boundary.STENCIL`.

### Geometry

A lattice cube uses corners `4*di + 2*dj + dk`. Visit shared cubes once, including cubes across row or chunk boundaries. All eight corners positive in both fields form a whole cube. Otherwise, the fixed tetrahedra are 0137, 0157, 0237, 0267, 0457 and 0467. In each tetrahedron, interpolate f and g independently and clip its solid by f > 0 and g > 0. The closed hull has three types of vertices. Keep original corners satisfying both nonnegative tests. Intersect each edge with each strict sign crossing and retain the intersection if the other field is nonnegative there. On each triangular face, solve f = g = 0 in barycentric coordinates and keep the solution if all weights are nonnegative and the system is nonsingular. Keep boundary faces once and discard internal faces. The cut wall is f = 0 within g > 0 and the material skin is g = 0 within f > 0. Continue the existing registered-pia compositing policy where the cut has not opened the pia.

For the ownership of a full cube choose the first corner with maximal min(f, g). For a clipped tetrahedron choose the first corner with maximal min(f, g) among corners with g > 0. Resolve the chosen corner through its carrier, when present, before selecting the source label or bit.

For exact contact positions use the engine's current per-vertex map after clipping in rest fine-lattice coordinates. The implementation of `lattice_map_reference` chooses the geometric source cell of the nearest fine-lattice sample per axis (ties to even), including for a vertex in a tetrahedron owned by a carrier. It uses that source's raster relocation on the base affine, then applies the cut transport at the unshifted voxel point if supported. For a source outside the patch, choose the nearest patch cell among its 26 raster neighbours by squared distance to its closed voxel box, with ties to the lower id. Clamp the unshifted voxel point into that box, evaluate that source's cut transport there, and add the displacement to the base RAS point. Use the current relocation and cut-transport inputs alongside the wall rows to compute world positions. Applying a single polytope owner's transform to all vertices, or interpolating already mapped corner positions, can differ from contact when transforms vary across the lattice. Carrier ownership and vertex mapping are distinct in the current native and Python builders.

The current `cutBoundaryTransportV1` packet supplies a majority element id per source and its element corner offsets. On a fractured patch it includes negative piece ids and `pieceIndexBase`, but carries no sub-sample piece memberships. `CutBoundaryTransport.decode` currently declines those ids. To pose the v3 wall exactly under fracture, the transport publisher needs the split block tables as well. An additive per-block record can contain `[globalBlockId, pieceElementIds, labels]`, where the signed labels in C order select an index in `pieceElementIds` or are -1 for a removed sub-sample, with an accompanying `samplesPerBlockAxis`. Decode a negative id's global block as `floor((-id - 1) / pieceIndexBase)` and use that block's rest low corner. For a supported point, sample all sides within 1e-9 in dimensionless sub-sample coordinates, preferring the incoming piece and otherwise choosing the first retained label in Kuhn corner order. In void, keep the incoming piece. That packet addition belongs to the transport publisher.

## Material wall stream API

Use these four functions in `resectionlab.surgical_material_boundary` for the declared label boundary, on the episode writer thread after acceptance. The owned mask publisher shares the cursor and change functions and retains its mask-specific row packing.

- `wall_cells(engine)` returns the sorted, unique `int64[K]` source ids in the current wall. It unions the band, the displaced bodies and the skin rows of their vacant neighbours.
- `wall_rows(engine, cells)` returns `(label, vacant, f, g, carrier)` in the supplied cell order, including an empty input. The dtypes and shapes are `uint16[K]`, `bool[K]`, and three `int8[K,S]` arrays, where S = n³. A displaced row retains its original label and has `vacant=True`. Use the encoded f and g directly. Carrier values are -1 (not carried), -2 (no carrier) or a fine-lattice offset index 0–63. See the [material boundary view](#material-boundary-view-schema-v3).
- `wall_cursor(engine)` returns an opaque cursor for the state used to build the current full wall. Keep it only as long as you hold the rows of that publication. Call without an intervening mutation between reading the rows and taking the cursor.
- `wall_changes(engine, cursor)` returns `(cells, kinds, box, cursor)` or `None`. Ids are sorted, unique `int64[K]` and kinds are `uint8[K]` OR flags. The `int32[6]` box is inclusive `[minI,minJ,minK,maxI,maxJ,maxK]` and is `[0,0,0,-1,-1,-1]` when there are no changes. Flags are MASK=1 (mask, presence, newly published), EMPTIED=2, UNCUT=4, VACANT=8 (vacant row or its carrier dependency), DROPPED=16 (a possibly evicted wall row or a reconciled field row). With DROPPED, check current membership using `wall_cells(engine)` once and delete only absent ids. A reconciled row can still be published. `None` means rebuild in full after an independent fork, restore, an untracked field replacement, history eviction, or with `material-journal` selected.

The label WALL layout from the spec uses one little-endian uint32 header per row (bits 0–15 label, bit 16 vacant, bit 17 f is all +127, bit 18 g is all +127, bit 19 carrier is all -1) followed by fixed-width signed byte rows f, g and carrier in that order. The payload is 49 uint32 words at n = 4. Each group has S bytes. The supported n values (2, 4 and 8) all give S divisible by four, so W = 1 + 3*S/4. No WALL_SKIN record is needed for this declaration.

```python
from resectionlab import surgical_material_boundary as wall

delta = wall.wall_changes(engine, cursor)
if delta is None:
    cells = wall.wall_cells(engine)
    held.replace(cells, wall.wall_rows(engine, cells))
    cursor = wall.wall_cursor(engine)
else:
    cells, kinds, box, cursor = delta
    if (kinds & wall.DROPPED).any():
        import numpy as np
        keep = np.isin(cells, wall.wall_cells(engine))
        held.delete(cells[~keep])
        cells = cells[keep]
    held.upsert(cells, wall.wall_rows(engine, cells))
```

For v1/v2/v3 laws with no label declaration, continue using the existing words/pia/uncut publication.

### Accepted transition succession

The cursor continues across an accepted per-tick transition of the persistent episode and across a recorded action. It can skip several accepted transitions as long as their records remain in the bounded history. Pass the same cursor after adoption without comparing the field dict for identity on the publisher side. `begin_wall_transition(engine, candidate)` stages writes privately on the candidate. `accept_wall_transition(engine, candidate)` publishes them at adoption. A discarded candidate leaves the committed cursor and records usable. A contact rollback to a checkpoint registered inside the same candidate continues incrementally. It may report cells written before rollback even when their final rows equal the preceding publication. A rollback to an unregistered replacement still requires a full refresh. Separate forks and save/restore establish their own cursors. The bridge's detached transaction transfers ownership only at its request commit.

The four reader function signatures and row layouts above apply throughout. The engine and the bridge carry the transition hooks (`begin_wall_transition`, `accept_wall_transition`). Twelve focused journal and publisher tests passed with those hooks in place.

The rollback hooks (`save_wall_checkpoint`, `restore_wall_checkpoint` in the engine, the world clock and the rollback journal) register a copy when the trajectory takes it and check that exact state object, its saved field dict, and the pending transition when the copy becomes current. The redo journal registers the replacement before it replays accepted substeps so subsequent writes join the same journal. Its verification-only copy restores the original live field and has no effect on wall lineage. The two contact tests exercise repeated stops, then another cut, on both the redo and per-substep-copy paths.

## Native navigation pointer

At native scene construction, `RESECTIONLAB_NATIVE_POINTER=2` records `pointerGeometryRevision=2`
and a dedicated assembly for the navigation pointer. The 1.25 mm ball radius comes from the
[Medtronic Navigation 9732296 long pointer](https://accessgudid.nlm.nih.gov/devices/00885074416922)
with a 2.5 mm ball diameter. The straight shaft of radius 0.5 mm, handle dimensions and tracked
reference are assumptions. The ball centre is 1.25 mm behind the pose along local +Z. Its distal
pole is the pose origin and the point used by navigation, including when the shaft is tilted.
The tissue can touch any part of the sphere. No correction moves the navigation point to a
lateral contact. The viewer uses the same assembly. The original two-electrode pointer alias
remains the default. Neither option changes the cortical probe or the overload criteria.

## Stationary jaw commands

An unpowered native move may specify both `parameters.jawMotionRevision = 1` and
`parameters.jawOpeningMm`. At an already reached pose the first tick still sends the aperture
through ordinary contact and grasp processing. A held load can resist closure or be released by
opening. A tool without jaws refuses with `TOOL_HAS_NO_JAWS`. No position or activation change
is requested. A measured change in opening on this move reports `toolStateChanged` even at
a stationary tip. With latency measurement on, `acceptedHand.jawOpeningMm` is the resulting aperture.
An unchanged opening and tip keep their no-effect reason. Older commands keep the existing `TARGET_ALREADY_REACHED` behavior.
See [stationary, loaded and restore controls](../tests/test_physics_jaw_move.py).

Revision 2 makes the aperture a target. The **assumed** ceiling is 20 mm/s between jaw centres,
the existing default for grasp closure. A symmetric jaw tip moves at most 10 mm/s relative to
the instrument. At 40 Hz this permits 0.5 mm of aperture change per tick even with a stationary
hand. A positive `jawSpeedMmPerSecond` may lower that ceiling. Each step starts at the last
physical aperture, so replacing the goal can reverse the stroke immediately. The contact sweep
checks the other tool and stiff obstacles, and carries the contact plane of each retained soft
sample from the entry side of the moving jaw into the tissue solve. The grasp law can arrest
closure. The command carries its revision into replay. Set `RESECTIONLAB_NATIVE_JAW_MOTION=2`
for live G and Space closure. This does not promote an unpowered tray setting to a finger command.
Effects include `jawTargetMm`, the achieved `jawOpeningMm` and `jawTargetReached` on measured
ticks. Contact can leave a residual even when the requested rate is below the ceiling.

## Hand samples in Operate

The page accepts a window CustomEvent named `sandbox-hand-sample` in an armed native Sandbox.
This adapter is before the same steering, per-hand episode sender and native admission as keyboard or pointer input.
It sends no pose writes. A tracked device must calibrate millimetres and the clock before publishing.

```json
{"v":1,"kind":"take","slot":"left","source":"A","seq":1,"tMs":0,"active":false,"jawOpeningMm":null}
```

Send one such row as event detail with `inputAt` added, the sample's acquisition time in
`performance.now()` milliseconds (file origin plus tMs). Use positive increasing integer seq per source and
slot, normally 50 Hz per hand. Each hand independently takes control of an already placed visible tool.
The page answers synchronously with `sandbox-hand-anchor` carrying source, slot, seq, inputAt, position and
quaternion from the drawn instrument. If a pose was supplied on take it is that device's origin at the anchor.
A subsequent kind `sample` carries absolute tip `position` in RAS+ mm and a unit tool-to-RAS
`quaternion` in [x,y,z,w] order, local +Z toward insertion. Set `active` for held apply,
`jawOpeningMm` for an explicit unpowered aperture edit (including while held), or null to preserve ordinary jaw ownership. Opening deliberately can release a held piece. A finger sample leaves the measured aperture in the hand. A subsequent neutral take, keyboard motion or timeout leaves that aperture alone. A new finger command, changed tray setting, deliberate jaw action or tool change can change it. A single inactive sample can request an
`action` of take, release or extract through the same G/X controls. Check the resulting grip before moving.
End with kind `end` and the same identifiers and timestamps. Use Bring, Withdraw and the tray outside a stream.

A fresh neutral take transfers ownership. Escape, losing focus, manual steering of that hand, a 120 ms
timeout or a pose step over 4 mm or 20 degrees interrupts steering. Cancellation preserves a mechanical hold.
Set `jawMotionRevision` on take only (1 by default or 2 for swept targets). A jump in aperture alone
does not interrupt tracking. Revision 2 admits it at the native rate, even for a step over 4 mm.
Release or an explicit increase in aperture can open a hold. Contact and load limits still apply.
For the default mapping, reversals correct for blocked travel, reducing that correction along the return to the
anchor. Motion remains leashed to the latest reported pose. Omit `mapping` or give `return` on take.
Only the generated hidden free and contact trials can compare absolute and incremental mappings.
Device, operator and hand-file inputs reject those choices. Absolute steering can maintain full
load while the controller is retreating. Incremental steering can travel past the calibrated origin
after contact. Replay of native recordings uses the recorded goals. A take can still specify
`speedMmPerSecond` (5 by default or 15 for trials).
Select `returnPathRevision` only on a neutral take. Omit it or set 1 for the original Return path.
That path discounts the reach blocked at reversal in proportion to the distance left to home.
If spring release already moved the tool farther back, the next request can pull it towards the wall again.
Revision 2 scales the remaining reach by the returning device fraction. Once commanded,
a shorter reach is an upper bound even when an older outward pose is published late.
Spring release can shorten the reach further. For example, with 2.875 mm
remaining at the device and .2625 mm remaining at the tip, a device sample at 2.75 mm requests
.2625 × 2.75 / 2.875 mm. Motion across the reach and roll keep their original mapping. This is
a page calculation. Record the take to reproduce input. Native replay uses the recorded goals.
Its goals also carry [`trackedReturnRevision=2`](#releasing-a-push-toward-a-tracked-pose).

During a neutral retreat, a late outward pose can put the current target beyond the
1.5 mm leash. If a new leashed target would extend the reach, the page retains the
issued goal and reports `unchanged` with reason `pending-retreat`. Cancellation, power
changes, finger control and explicit actions still take priority. The latest goal wins,
including when several samples arrive in one tick. No extra increments are queued.
The original pose lifetime follows that goal at the tool speed limit. An end or timeout
can stop it short. The single-tick option below can stop short even with a continuing
stream of identical samples.

The `sandbox-hand-receipt` event reports page handling. Use the engine command record for admission,
effects and supersession, then POSE and completed frames for motion. See
[the page tests](../desktop/tests/sandbox-device.test.mjs).

### Direct hand samples

Choose `mapping: "direct"` only on a neutral take with position and unit quaternion.
The displayed, inserted tool becomes the anchor. In RAS+ millimetres the target is the
anchor plus the change from the input origin. Rotation is the sample quaternion
times the inverse origin quaternion times the anchor quaternion. Reposition by
ending, moving the source and taking again. A neutral origin sends no goal.
The new source must acquire its own anchor. Only a matching owner may end it.

Direct mode bypasses the leash, return correction, pivot, stroke, button closure,
the push-release shortcut and placement aids. Omit the return revision. Only version 2 allows discrete actions in direct mode. Both pose and jaw
use revision 2. With the original steering law each changed axis requests
at most one native increment. [Faster steering](#two-local-hand-sources)
allows up to three.
A powered stationary sample carries a pose with zero motion axes. Supply an
explicit jaw target independently of power, or null to leave aperture alone.
A neutral stop cancels any unsampled motion or power on this hand.
The default 4 mm and 20 degree jump limits, native speed limits, sampled aperture
sweep, tool limits and collisions still apply. A blocked instrument can remain
behind the input even during reversal. No correction is applied for this.
Page receipts describe dispatch only. Check native admissions and realized motion
against the recorded commands, including any cancellations or replacements.

### Two local hand sources

In the primary checkout, build the desktop and start the local Electron app with
a **prepared** package. Substitute the absolute path of that package and use a
new directory each time.

```sh
pnpm --dir desktop build
pnpm --dir desktop start --case "/absolute/path/to/prepared.ressectionlab" --sandbox --hand-sources "/tmp/rl-hands-$$"
```

The desktop creates that private directory (0700) with two motion sockets,
`left.sock` and `right.sock`. The directory must be absent, with a short path
on a local filesystem supporting Unix sockets. The sockets never listen on a
network interface. This option is off by default. Only connect trusted local
adapters. The original version 1 uses RAS+ millimetres. Send one UTF-8
JSON object per line, up to 1024 bytes. Use a positive, strictly increasing
integer sequence per connection. Timestamp each acquisition from the same
computer's Unix epoch clock in milliseconds, without changing the timestamp
when forwarding it. Process-relative clocks can disagree by several
milliseconds. The broker compares with the system epoch, refusing a pose
over 120 ms old or more than 1 ms in the future. An invalid timestamp from
the current owner also causes a local stop. This can end a stream but
cannot apply a pose, close a jaw or supply power.

The Hands preload compares the local epoch and steady clocks as samples
arrive. A step in the system clock can invalidate Chromium's fixed page
origin. The preload corrects that origin for both pen and bare hand,
then converts the original acquisition back to epoch time at dispatch.
The native mailbox checks its own steady clock for the same reason.
These corrections use local clock readings only. Time in the socket,
page queue and bridge still counts against the sample lifetime.

A JavaScript adapter can call this function on acquisition, supplying
a connected socket and a measured sample.

```js
function send(socket, seq, kind, position, quaternion, active = false, jawOpeningMm = null) {
  const row = {v: 1, kind, seq, epochMs: Date.now()};
  if (kind !== 'end') Object.assign(row, {position, quaternion, active, jawOpeningMm});
  socket.write(JSON.stringify(row) + '\n');
}
```

1. Enter Operate. Insert the intended tools using ordinary controls and keep the tip
   of each visible. Device samples never choose or bring a tool.
2. On each socket send a neutral `take` with position, unit quaternion in xyzw order,
   active false and jawOpeningMm null. Wait for an `anchored` response. The socket
   assigns the hand and unique source, and requests [direct mode](#direct-hand-samples).
3. Send `sample` with the same fields. Each version 1 reply contains just `seq` and handling
   `status`. A `steered` receipt means dispatch, not motion or material change.
   Version 1 returns no image, anchor or case state. Keep reading replies.
4. To reposition, send `end` without motion fields, wait for `ended`, move the
   input freely and take again. A newly connected source can transfer one hand
   by a successful neutral take. This retires the previous writer. Neither
   a disconnect nor a transfer ends the other hand's gesture.
5. After a gap over 120 ms or a jump, take again from neutral. Malformed lines,
   sequence or clock reversals, an unanswered page or an excessive queue
   disconnect the affected writer. There are at most two connected writers,
   12 pending rows and one outstanding page receipt per hand during normal
   operation. Only one source owns a slot. Losing focus clutches the tracker
   and closes both tool connections. The camera and calibration stay live
   over `hands.sock`. Returning to the window requires fresh neutral takes.
   A hidden automation window is for diagnostic inputs only.

Version 2 uses the same connection, clock, sequence and ownership rules. Use
`v:2` throughout a take, including its end. The only extra fields are

| Row | Optional fields |
| --- | --- |
| Neutral take | `speedMmPerSecond` (5 by default, or 15), `steeringRevision` (2 enables 60), `frame` (`"ras"` by default, or `"desk"`), `scale` (desk only, 1 through 5, default 3), `pen` (live desk only, "A" or "B") |
| Inactive sample | `action` (`"take"`, `"release"` or `"extract"`), from a deliberate key or pedal press only |

A successful version 2 take returns `{seq,status:"anchored",anchor:{position,quaternion},view:{position,target,up}}`.
Values use RAS+ mm, xyzw rotation and a unitless up direction. For a marked
live pen the anchor is the measured pose mapped through the shared registered
desk. The view supplies the axes of the accepted
[work plane](desktop-workflow.md#adjust-the-work-plane), including any tilt
and turn. A bare-hand tray pickup uses the drawn tool pose and those same
axes. Other takes use the drawn tool pose and the current camera.
Other replies contain only `seq` and `status`. A
neutral take establishes coordinates without moving the tool. The separate take action attempts a grip.
Neither can change tools. The renderer admits a marked take only after the
[Hands picker](desktop-workflow.md#pick-up-and-set-down-instruments) has confirmed a
matching native instrument, slot and marker. Opening the picker ends tool
motion. The physical pen tag stays in the wire log and is omitted from replay
input. Unmarked legacy and replay takes still use the original slot rules.

A deliberate open-to-pinch gesture over a tray model can request an inactive
placement on the page. Bare input uses the same acquisition clock, pose guards
and receipt path, with no power, jaw or action requests. The renderer releases
on open fingers, tracking loss, clutch or loss of focus. A display-only
floating copy after a wrist changes tools carries no contact or force state.

For desk input use board millimetres with x right, y away and z up. Both
marked pens use one desk-to-RAS transform per calibrated episode. Render,
placement and motion share its origin and basis. Scale divides translation
only. A new take after clutch or tracking loss retains the registration.
An explicit [surface pick](desktop-workflow.md#pick-a-place-on-the-head)
uses the displayed triangle, its viewer-facing normal and a second ray along
that normal. Paper centre is 0.25 mm outside the displayed patch. Picking
blocks takes. It requires no mount, placement job or reported tissue load.
Plane offsets are absolute patient millimeters along the initial desk axes.
Rotations pivot at the center of the paper. Opening the editor parks both
tools and blocks takes until the editor closes. Neither accepting nor
canceling an edit reattaches a tool. Recording and replay disable edits.
A marked scalpel uses the same freehand mapping as other calibrated
instruments. Hiding the tracking display does not affect the six measured
degrees of freedom or the motion timeout.
Legacy unmarked input freezes screen right, up and the direction toward the viewer
at the take and maps relative to the drawn anchor. End unmarked input before
moving the camera and take again afterwards.

At 120 ms from acquisition, cancel outstanding motion and clear the target.
For an inactive marked pen with no jaw or action, the renderer retains only
the registration until 120 ms from receipt. This lets a fresh frame already
in processing continue the stroke. Both the next acquisition gap and the age
of the next frame must still be at most 120 ms. No movement or pedal request
continues on the expired sample. Powered, jaw and action timeouts require a
fresh neutral take.

For a marked pen under faster steering the [tracker](../tracker/README.md#install-and-run)
sends the current capture once, with its original timestamp. Its motion cap
is 3 desk mm and 15° per 20 ms, prorated up to two periods. The page still
checks the acquisition gap and jump independently. The [recorded scene](#5-instruments-at-start)
determines blade balance independently of steering.

**Steering on new Hands takes.** The tracker selects revision 2 by default.
Use `--steering-revision 1` for a new take with the original law.
Only a version 2 take can declare
`steeringRevision:2`. That take requests 60 mm/s by default (5 and 15 remain
valid) and 240°/s. Its jump limit is 4 desk mm and 20° per 20 ms of acquisition
time, proportional to the interval between consecutive samples. A gap beyond
120 ms still ends the take. The native move carries the revision, sample
sequence and axis mask in `parameters`. The target can advance through swept
contact for up to three ticks, until a replacement, cancellation or expiry
120 ms after acquisition, whichever comes first. Early expiry records a
`cancelGoal` with reason `POSE_SAMPLE_EXPIRED` and the original `expiredInputSeq`.
Its reserved negative sequence number targets just that sample and preserves
earlier snapshots. A stationary, inactive
sample with no jaw target cancels motion. The caps bound the commanded step.
The contact spring can move the realized tip at a different speed.

Ordinary Sandbox inputs keep their per-take declaration whether Research
is named or selected by default. A Hands launch with `--profile research`
or an explicit `--steering-1` caps new tracked takes at revision 1.
Omit the declaration for the original single-tick law. Set
`RESECTIONLAB_REFERENCE_PATHS=native-steering-1` in the launcher and tracker
to choose it for new inputs. The stored native commands determine replay.

To check the whole path after building, run
`desktop/node_modules/.bin/electron desktop/electron/verify-hands.cjs PACKAGE NEW_OUTPUT`
on a prepared start with the right instrument visible and room to retract.
The hidden window measures the drawn displacement for a 30 mm rightward
desk motion at 50 Hz, 3:1 and 15 mm/s. The error must be at most 0.5 mm.
Add `--steering-2` for the 1:1 check. Its synthetic 20 mm move takes 200 ms.
The endpoint uses the last GPU-completed frame at the final acquisition.
The later settled pose is reported separately. Keep the captures and receipt private.
The [freehand stroke check](agent-index.md#build-and-test) uses an intact
start and `--hands --pen-follow --freehand-cut`. It exercises the one-pen
control, zoom, a deliberate tracking gap and measured native removal.

The third local socket, `hands.sock`, has a single tracker peer. The tracker
sends [status and geometry](../desktop/src/hands-protocol.ts) as JSON Lines
up to 16 KiB, with 21 desk landmarks per observed hand and confidence. The
[broker](../desktop/electron/hands-telemetry.cjs) drops stale frames and
disconnects on malformed data. Only the focused page sends named tracker
controls on this connection. No camera images, paths, tool choices or
engine calls cross it. During tip calibration the tracker reports the
pen, left or right corner index, hold progress, saved-fit flag and guidance phase.
The first corner is a known pivot. The second corner is an independent
check. Single-camera setup finishes with A. From that verified state,
`addPen` stops input and starts B. Recording and replay block this command.
While checking B, `singlePen` completes calibration with verified Pen A alone. Tracking and tool ownership are separate.

The [calibration preview](../desktop/electron/hands-preview.cjs) uses a
separate display-only `view.sock` in the same private directory. It carries
a reduced primary camera JPEG (at most 768 × 576 and 128 KiB), its timestamp
and calibration step, and optional target and marker diagnostics. A failed
right-corner check can include its signed XYZ difference in desk mm.
There is no provisional tip or shaft projection during placement.
It follows processed frames up to 60 Hz and has no path to a goal or receipt.
Frames over 500 ms old are dropped.
Closing this channel leaves calibration and the two tool sockets alone.
Calibration frames are excluded from replay and recording logs.

[Transport](../desktop/electron/sandbox-hand-sources.cjs) ·
[Page bridge](../desktop/electron/sandbox-hand-stream.cjs) ·
[Tests](../desktop/electron/sandbox-hand-sources.test.cjs).
These interfaces do not establish human usability or motion-to-photon latency.

### Halting a tracked pose

The original stream keeps its last target until arrival, replacement, end or the 120 ms watchdog.
A repeated pose can renew that target while the actual hand is still catching up. A neutral take
can opt in to `poseSampleRevision=2`. Omission or 1 keeps the original stream.

In revision 2 the page compares consecutive calibrated device poses. It grants translation only
when position changes and rotation only when orientation changes. A repeated neutral pose requests
neither. A still hand can continue to apply power or move a finger by sampling those controls.
No separate cancel is required to stop tracking. End and timeout still release ownership.

By default each accepted move or apply sample grants at most one native tick,
including any swept jaw motion. The separate [steering revision](#two-local-hand-sources)
extends that lifetime for direct moves only.
The recorded goal carries `poseSampleRevision=2`, the source's `poseSampleSeq` and
`poseSampleAxes` (bit 0 for translation, bit 1 for rotation). They do not become instrument
settings. `SAMPLE_COMPLETE` ends an unrenewed increment even if the target is farther away.
The last requested position is not an arrival guarantee. Input gaps can reduce travel, with no
catch-up. Already admitted increments retain their scheduled ticks. The hand stops at its last
commanded increment and contact, grip, spring relaxation and time continue. A held keyboard
direction remains continuous until release, as do ordinary goals without a sample declaration.
A fresh manual steering key or wheel turn can interrupt an unfinished native drag on that hand.
The sender cancels the old target before steering from the current pose. It leaves mechanical holds and the other hand alone.
Successive positional drags retain their existing order.
See [native sample tests](../tests/test_physics_pose_sample.py) and [manual interruption tests](../desktop/tests/sandbox-two-hands.test.mjs).

### Hidden hand trials

With the hand pose recorder installed, add `--session --steps m --hand-stream FILE` to the
hidden Sandbox harness. Supply ordered JSON Lines in the format above, omitting inputAt.
For version 2 add `slot` and a stable per-connection `source` to each socket row.
Use either acquisition `epochMs` or relative `tMs` throughout the file. Playback
uses one shared origin and the same direct mapping as the sockets.
The operator's `hands` command checks the entire file before starting playback. Only a take may
select `jawMotionRevision` or `poseSampleRevision`. Omit either or give the number 1 or 2. A wrong value or field location
refuses the file and names the row.
A fresh origin is shared by both hands. File playback runs in the renderer. Alternatively use
`--hand-trial free|contact|stress|loaded|aperture --seed N`. The aperture trial backs away with both tools, keeps the tips stationary, requests three forceps openings and separately cycles the right tool on and off. Use at least 110 seconds of headroom for
preparation and the loaded run. The generator uses only the starting drawn poses. Read the hand
cards and trace to confirm that contact or a hold actually occurred. A trial name does not prove it.
The bridge calls `play(rows)` with a 1.5 s operator lease. A single source's gap or watchdog stops motion and power on that hand. Its later samples are logged in `skipped` until a fresh neutral take. The other hand continues. Lease loss, late playback, other refusals and explicit cancellation stop both. Synthetic trials use `play(rows,false)`.

Keep hand-input.jsonl and hand-stream.json with the private session trace. Run
`node desktop/scripts/summarize-hand-stream.mjs OUT` for hand-samples.jsonl and hand-summary.json.
Position and rotation error compare the request with the most recent POSE or completed visible
frame at acquisition. Lag uses only linked session meter rows. Unavailable observations stay null.
A command or a dispatch is insufficient evidence of movement or activation. The flags for
unexpected power and removal inspect the first recorded hand effect only.
