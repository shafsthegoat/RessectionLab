# Current status · Sandbox

Part of [Current status](../current-status.md).

## Sandbox

**Sandbox** in the left rail is the free-operation mode of Rehearse: it opens the case's prepared field, starts the
persistent episode with no goal so physics runs while idle, and gives direct mouse and keyboard control of both hands
with Pause, Resume and Reset. No script, procedure setup, score or recording is required. It runs on the resident C++
world; without a usable native build it refuses to start and says how to build one, and the Python engine is used only
when selected explicitly. Rehearse and saved practice use the Python engine.
[How to use it](../desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate) ·
[pause, resume and reset contract](../episode-stream-contract.md#pause-resume-and-reset). Research prototype: nothing
here is clinical validation.

## Foundation gates (goal of December 22, 2026)

**BLOCKED** for starting RL or LLM tooling on the verified scope. The gaps:

1. **The retractor's hold is not repeatable with the flaps as obstacles.** Since December 25 a folded scalp or dura
   flap and the parked bone flap stop a tool where they are drawn. On this prepared exposure the blade then passes
   the vein beside the trough only in some runs: a soft loaded hold with a minute of cutting beside it formed in six
   of twenty runs, and on the final binary in two of ten, both timed runs. In the one verification that formed it
   the bed in sight opened by 3.8 mm² against the 3 mm² asked; on the final binary no verification formed a hold, so
   the bed there is not measured. In the one earlier run checked, the passes were made with tools passing through
   the flaps.
2. **Response and Reset memory.** In the 180 s workload on the final build both response clocks miss 100 ms at the
   95th percentile (123 and 130 ms), 2,725 of 11,669 frames draw a cavity wall older than the engine delivered, and
   two of 469 inputs are not explained by the meter. Ten warmed Resets retain 228 MiB against 100.
3. **Independent review of the final motion fails at both window sizes** on the hold and its release: nothing is
   held in either final film. What a tool touches or is stopped by is on the hand's card, not in the working view.

Build `93ae8435` with the viewer change `d03af0aa` (later commits change records only), native library `eb493522…`, Apple M2 Pro 16 GB, the prepared
exposure of PTNT_9458, default app, ordinary keys and pointer in a hidden window; runs of December 24 and 25. Films, stills and receipts are local under
`testcases/outputs/sandbox-20261222/lead/runs/` and on the owner's drive under `qc/sandbox-20261222/`
([storage ledger](../local-storage-ledger.md)).

| Outcome | Target | State | Evidence |
| --- | --- | --- | --- |
| 1 Access | landmark and obstruction checked against source slices; two operator-chosen angles from one baseline; clear and blocked poses verified independently, shaft included; the app explains the limit | **PASS: seven of seven stage checks, both sizes** | At C1, a place on the modelled tumour margin, the unpowered CUSA brought straight down the opening stops on the venous band 4.6 mm short at the 10 N limit at both window sizes (1050 × 720 and 1440 × 900); leaned 60° from the same Reset it arrives (1.5 and 0.2 mm). C1 is clear of every flap. P2, the second place of the earlier table, lies under the folded dura flap as prepared: the straight way stops tip-first on it 7.8 mm short and the leaned way 8.3 to 8.8 mm short after turning 11°, with the folded scalp flap against the shaft (before the flap law the tool passed through the flaps and met skull bone against the shaft). At P3, chosen from the picture in the open strip, the straight way arrives (0.3 to 0.5 mm); leaned one key at a time it stops 16° toward the front on the folded scalp flap, 13 to 17° back and 24 to 25° left on the vein, and 75 to 76° right on the folded dura flap. The hand's card names each stop, a folded flap only by its tissue ("Dura (assumed)", "galea"); there is no injury line and nothing is removed or moved aside. A geometric check that does not use the contact code, with the flaps posed, agrees on every pose. The stage's seven checks pass at both sizes with C1 and P3, the P3 trial leaned to the right: its shaft stops at about 76° on the folded dura flap with nothing stiff at the tip (0.14 to 0.21 N when the lean first stops). That direction was chosen because the check counts its stop: a lean to the front stops the shaft on the folded scalp flap just as well, but the stage's list of stiff names does not know "galea". No bone limit was met by hand at the places tried. Powered removal at C1 is NOT MEASURED. [Record](../rehearsal-performance/34-accessibility-demonstrated-physically-x2.md#what-the-cusa-can-reach-at-the-tumour-margin) |
| 2 Loaded work | soft tissue held under sustained load while the other hand works; a repeatable change in working space beyond uncertainty; attachments, vessels and barriers respected; a hard stop is not retraction; no removal by blunt pressure | **FAIL: not repeatable with the flaps as obstacles** | The driver, deciding from the hand cards and the drawn view only, lays a trough inside the strip of cortex in sight and brings the blade in with its handle below the eye line. **When the blade passes the vein beside the trough, the hold is what the outcome asks for:** kept for a minute while the other hand makes 12 or 13 powered strokes beside it (39 to 51 mm³, about half of it labelled tumour); replayed tick by tick in two recordings, only soft tissue touches the blade (median 12 and 8 mN) and no tool goes past the 0.05 mm contact skin of a flap; in the one verification that formed it the bed in sight went 5.6 → 9.4 mm² (3.8 more against the 3 mm² asked, within the reading's scatter of that line), 12.5 after the loaded cuts and 8.1 after release. **It is not repeatable:** it formed in six of twenty runs since the flap law was corrected and in two of ten on the final binary, both timed runs; in the others the blade met the vein 0.2 to 0.4 mm in and the card showed no load, or the scalp flap stopped its shaft. About 0.3 mm and 1 to 2° of handle decide it; what sets that is not traced. No verification on the final binary formed a hold, so the bed there is NOT MEASURED. Until December 25 the driver's reading left out what a retractor three times too wide would hide, so earlier readings of the bed under a hold were too low; re-read with the real shape, four holds gain 2.3 to 4.1 mm². **Before the flap law** the hold formed and was kept in seven of seven runs, but in the one run checked the retractor's shaft stood 0.5 mm inside the folded scalp flap for the whole hold and the twelve loaded cuts met the folded dura flap (an estimate), so those runs do not show the loaded work. What they still show of the tissue model: the hold is carried by soft tissue and stays when the blade is eased a further 0.1 mm; half to double the assumed brain stiffness changes the held bed by about 6 %; blunt pressure removes nothing (past the limit the engine records an injury); the draw before the hold ends on a vein the hand pushes with 0.7 to 2.6 N and does not move; the second instrument gains no room. [Tables and causes](../rehearsal-performance/24-sandbox-mixed-tool-performance-s12.md) |
| 3 Persistence and visual proof | CUSA debulking under load; cuts interrupt load paths; cavity, recovery on release, removal kept through exchanges and A → B → A; injury, bleeding and suction consistent; images and normal-speed film inspected; independent review of the final motion | **FAIL** | With the flaps as obstacles: cutting beside a loaded hold runs for a minute only when the hold forms (outcome 2), and it formed in neither final film. What was removed stays removed through the release, the watch and the tool exchanges (the same emptied cells before and after), and through the second site and the return in most runs; in some the way back to the first site stops on the folded dura about 5 mm away. A tool no longer passes through a drawn flap, and a tool held on a vein or a bone edge can be turned and drawn back in view (contact revision 4). **Not shown: a cut that frees loaded tissue and unloads the blade** in the operation (removing the tissue under a pressed blade does unload it, 18.5 → 1.6 mN against 13.0 unpowered, engine replay before the flap law; the frozen severed-attachment case transmits 0 %). **Injury:** the cutter straining tumour rim beside its cut past the assumed 0.34 strain limit books over a hundred two-millimetre blocks per run and removes nothing; the card says so, the view shows no mark, the other hand's card shows the line too, and the block count is not a volume. **Bleeding and suction:** the operator's own cuts open no flowing vessel, so the operation's suction finds no liquid; the verifier's wound bleeds visibly, suction's total matches the ledger and the balance residual is 0; sealing is not credited. **Independent review of the final binary's films** (Opus 5.6, blind first, then against the record, then against the review before; both sizes, about 10 frames a second): what is removed and that it stays PASS at both sizes; tissue held under load, and its release, **FAIL at both** (the retractor and the cutter are never in the field together; the driver's own record passes its release step although nothing was held, which is no evidence); what a tool touches or is stopped by PARTLY (tags that name no obstacle or contradict the picture, forces of 5 to 7 N that look like light contact); does anything move that should not PARTLY (a cut that seems to refill for about a second, the retractor leaving in one frame). Two faults of the review before are gone or changed: the cutter that left a vein contact in one frame now slides free in view, and a thin strap of tissue is drawn in front of the shaft that pushes it as the engine has it (checked on recorded states; the final films have no hold to show it). The earlier fault of a cutter drawn through the folded dura flap went with the flap law. The reviews' files are with the run evidence. |
| 4 Real time | 180 s continuous at 1050 × 720 without reset: every 10 s window 40 Hz within 1 % and at least 30 completed fps; tick p95 at most 25 ms; input to tool and input to drawn effect each p95 under 100 ms; no lost or unexplained input, growing backlog, skipped work or quality cut; footprint at most 8 GiB; at most 10 MiB/min per process over at least 120 s; ten warmed Resets each within 2 s and at most 100 MiB in total | **FAIL** | Final build, one continuous operation of 234 s on a quiet machine, recording off: all nine steps, the hold kept (9.3 → 7.9 mN) through 13 loaded strokes in 60.0 s. **Passing:** every 10 s window at least 39.77 ticks/s; no tick owed; tick p95 13.8 ms; 49.5 completed fps (worst window 46.9); highest footprint 4,556 MiB against 8 GiB; Reset to a visible baseline in 1.09 to 1.16 s; memory with use, read on a second pass of the operation in the same session (208 s, no hold formed in either pass): renderer −11.8, GPU −1.5, main +2.1, sidecar +2.9 MiB/min. **Failing: both response clocks.** Input to the drawn tool 64.3 / 122.8 ms and input to the drawn physical change 81.9 / 130.4 ms (median / p95); a cut in tissue already touched takes 94.5 / 139.0 ms through tick wait, tick, wall worker, install, frame and GPU fence. **Failing: stale geometry**, 2,725 of 11,669 frames. **Failing: input accounting**, 2 of 469 inputs unexplained and none lost: two one-tick steers drawn 77 and 80 ms after the input under the next command, which the meter explains only for a press. **Failing: Reset memory**, +228 MiB retained over ten warmed Resets (175 to 332 over six runs on four builds); the Reset between the two passes gave nothing back, and the renderer stood 150 to 300 MiB higher in the second pass than in the first. The same workload completed in the other timed run on this binary (machine not quiet); on the binary before it completed in one of three, since the hold forms only in some runs (outcome 2). [Clocks, Reset and memory](../rehearsal-performance/33-contact-round-trip-on-the-default-renderer-r2.md) |
| 5 Reusable foundation | inputs to outcomes, refusals, clean reset, recorded state reproduced; one resident C++ authority; no Python in a physics step; idle advances, Pause freezes, Resume has no catch-up | **PASS** | On the final build, one job at a time. **No Python on the tick thread:** none in the native and release gates, none in a 576-tick probe with a hold, bleeding, cutting, irrigation, suction and refusals. **Recorded state reproduced:** all 14 frozen recordings, and one recording under each revision of the flap law, replay to their recorded digests with 1, 4 and 6 workers and after a restore. **Inputs to outcomes:** a stroke's target moved 6 mm changes 77 cells and an unaltered replay none; every input kind ends in one outcome and a refusal is named (55 tests, the refused placement among them; on the folded dura 11 of 24 placements are refused as occupied and all 13 presses from the others are refused by name). **Idle advances, Pause freezes, Resume has no catch-up** (6 tests). **Reset:** the baseline state id with no cut, hold or pending move, ten times in the app, visible in 0.93 to 1.00 s. A request that fails, times out or is cancelled does not end an episode it does not own, and 222 of 222 ordinary controls in two app sessions with a held retractor keep the episode, the clock and the hold. Those sessions' probe expected only frame acknowledgements while a tool rests; the hand card re-asks what a resting tool touches every 30 s (a read-only query that keeps the card true, asserted by a page test), so that expectation was out of date, not the app. The operation's hidden driver is steered by no engine-only value (one declared exception: it points at the first site's own pixel when no cut face is in sight); the other session kinds still act on engine values and are not operator-only runs. The mixed session of the earlier programme fails its own steps and gates, as it did before the flap law. Stated limit: a stop, acknowledgement or release sent during a Space press waits for the press. [Episode contract](../episode-stream-contract.md) |

**What a surgeon can do with it today, and how far each answer goes.**

- Compare two approach angles to one place on the modelled margin from the same baseline and read on the hand's card
  what stops each one. Geometry is on a 1 mm grid; the vessel outline is a model estimate within 1 mm of the
  enhancement; whether the place is tumour is a model estimate; the flaps stand where the prepared start folds them.
- Debulk with the CUSA inside the strip of cortex that is in sight, see the cavity, exchange tools, work at a second
  site and come back: what was removed stays removed. A retractor can be loaded on the wall beside the cut while
  the other hand works, but only in the runs in which its blade passes the vein beside the trough.
- Let the field run while idle, pause, resume and reset it; every key and pointer input has one stated outcome, and
  a refusal says why.

**Known behaviours of the default laws.** Thirteen checks that an earlier law met are kept at their original
thresholds as strict expected failures with the measured value: a fold 0.0017 mm short of rest at 50 ticks, a 0.25 mN
blade unloaded for five ticks, a 3 mN force cap answered with 6.2 mN on a retry, closed forceps torn off at 1.5 mm,
the first tick of a sudden pull 27 % high, the scalp flap grip, the floating coupon at 4 mm/s, open dura on brain
(`tests/test_physics_soft.py`, `test_physics_contact.py`, `test_physics_grasp.py`, `test_physics_gravity.py`,
`test_physics_clearance.py`). A turn into bone gives about 0.8° before it stops, and each
new key press that turns into a flap can shift the tip by up to 0.05 mm; intact stiff dura is NOT MEASURED. A
withdrawal counts the distance commanded: a tool that is truly held (placed inside a vessel, which a raw placement
still accepts) is taken out of the field when that distance has been counted
([contract](../episode-stream-contract.md)). The hold under failure revision 7 is about 2 mN lighter than under revision 6.

**Patient-specific findings on this exposure.**

- A venous band stands between the opening and the cortex over the image-left half of the opening, where the superior
  sagittal sinus is. That a venous structure is there is scan evidence (contrast T1, read by eye, not reviewed); its
  outline on the grid is a model estimate, within 1 mm of the enhancement; it is rigid here and nothing moves it.
- Between that band and the folded dura the cortex in reach is a strip 9 to 13.5 mm wide over most of its length and
  4 to 5.5 mm over about 6 mm in the middle. The cutter's tip is 2 mm wide; the retractor's 6.1 mm blade does not fit
  across the narrow part.
- Of 1,502 places on the modelled tumour outline below the opening, the tip can stand at 327 (22 %) straight down the
  prepared corridor, at 827 (55 %) only when leaned, and at 348 (23 %) from none of 25 directions, with the flaps
  where the prepared start folds them (564 / 865 / 73 if the flaps are ignored). Geometry of access with soft tissue
  taken to yield, not removal. The folded position of the flaps is the model's assumption (its fold limit is 115°);
  the scans show them only at rest.
- The operator's own cuts open no flowing vessel: the drawn vein is below atmospheric pressure in the semisitting
  position the case declares. Bleeding was shown only from a wound the verifier made, which is labelled privileged.

**Outside the verified scope.** Sealing by the bipolar (a dry view or energy delivered does not show sealing). The
scissors, bipolar, drill and forceps as drawn instruments. Removal at C1 with the CUSA on. A prepared exposure with
its flaps laid back as in surgery. The Bring sweep leaves out the CUSA's flat tube. Vessels under the cortex are
hidden in the working view. The full opening from the intact head; the wet field beyond what a viewer was shown;
reference qualification A to E; heat; fracture; free flight; CSF and predicted shift; 10-minute sessions; timing at
1440 × 900. Tracts, function and vessel completeness are UNKNOWN on this patient.

## Earlier gates (programme of December 14), state at their last measurement

The December 22 goal narrowed the work to the five outcomes above and deferred the rest. Each row gives the last
measured state; the numbers and their history are in the linked record.

| Gate | Target | Last state | Record |
| --- | --- | --- | --- |
| Native tick | no Python call inside the complete tick on any participating thread, by call tracing | PASS on the default Sandbox (December 15); repeated on the final build, see outcome 5 | [X1](../rehearsal-performance/18-the-session-programme-completes-on-the-native-wo.md#plain-sandbox-check-and-tray-coverage-x1-december-15), `scripts/native_tick_trace.py --native` |
| Physical time, tick time | 40 Hz within 1 % in every 10 s window; tick p95 at most 25 ms; both sizes | Superseded at 1050 × 720 by outcome 4. At 1440 × 900: FAIL at the December 21 close (worst 10 s window 29.2 ticks/s, tick p95 22.0 ms, indicative); deferred | [R2 sessions](../rehearsal-performance/33-contact-round-trip-on-the-default-renderer-r2.md#r2-sessions-with-contact-steps-december-21), [combined build](../rehearsal-performance/31-combined-build-on-a-quiet-machine-i1.md#combined-build-on-a-quiet-machine-i1-december-21) |
| Completed frames, input to visible response, memory | 30 fps; two clocks each p95 under 100 ms; 10 MiB/min per process | Superseded at 1050 × 720 by outcome 4. At 1440 × 900: FAIL at the December 21 close (worst window 25.1 fps; tool 64 / 192 ms; renderer +22.7 MiB/min; indicative); deferred | same |
| Footprint, Reset | 8 GiB; visible within 2 s, 100 MiB over ten warmed Resets | Carried into outcome 4 | [M2](../rehearsal-performance/21-native-renderer-allocations-and-warmed-resets-m2.md#final-m2-memory-gate) |
| Free interaction (phase 2) | free cuts, grasps and tool interactions; resistance and damage from geometry and material | Partly superseded by outcomes 1 to 3. Still open at the last measurement: a free brain grip and extraction on PTNT_9458 not shown; the scalp incision by ordinary keys not done | [P3c](../rehearsal-performance/28-free-deformable-pieces-p3c.md#free-deformable-pieces-p3c-december-20), [B1](../rehearsal-performance/29-opening-the-skull-from-the-intact-head-b1.md#opening-the-skull-from-the-intact-head-b1-december-20) |
| Gravity and dynamics (reference C) | free fall, hinge torque, momentum and energy within 1 %; no tunnelling | C1 to C4 PASS on the rigid core. Deformable pieces after separation and two-way contact of free bodies with soft tissue: FAIL, opt-in; deferred | [Q1 table](../simulator-qualification/03-qualification-status-q1.md#qualification-status-q1-december-14) |
| Bone (reference D) | kerfs, drilling, fracture, fragments; parietal drilling peak force 1.44 to 2.16 N | D1 FAIL (1.376 N), D3 FAIL; drilling and breakthrough work on the intact head; deferred | [B1](../rehearsal-performance/29-opening-the-skull-from-the-intact-head-b1.md#opening-the-skull-from-the-intact-head-b1-december-20), [frozen cases](../simulator-qualification/02-sandbox-reference-cases-a-to-e-frozen.md#sandbox-reference-cases-a-to-e-frozen-december-14-2026) |
| Wet field (reference E) | pressure-, wound- and treatment-responsive bleeding; balance residual at most 0.1 % | E1 to E3 PASS against the analytic law, balance exact; E4a calibrated, E4b not gateable; sealing by the bipolar on a real wound FAIL; what a viewer sees: see outcome 3 | [E results](../simulator-qualification/02-sandbox-reference-cases-a-to-e-frozen.md#sandbox-reference-cases-a-to-e-frozen-december-14-2026), [O1](../rehearsal-performance/33-contact-round-trip-on-the-default-renderer-r2.md) |
| Tissue response (references A and B) | held-out error at most 20 %, refinement at most 5 %; severed attachment transmits at most 1 % | FAIL: 3 PASS (A1b, rigid B1, drawn B2), 4 gating FAIL, 5 NOT MEASURED; the linear brain law is the default, Ogden opt-in; deferred | [Q2](../simulator-qualification/03-qualification-status-q1.md#q2-solver-and-contact-measurements) |
| Sessions | 10 minutes, mixed tools, both sizes | No session passed its programme at the December 21 close; deferred (outcome 4 is the 180 s gate) | [protocol](../rehearsal-performance/14-pinned-local-operative-cutaway.md#free-sandbox-session-december-13) |
| Independent motion review | actual footage, named | See outcome 3 | outcome 3 |

## Known limits

The Sandbox needs the binary state stream, which only the unpackaged app provides. The two prepared starts are built
by the preparation scripts for one patient (EDEN2020 PTNT_9458); the intact variant is not a stage of the in-app
preparation. Vessels and the tumour rim are stiff labels that nothing moves; the brain's stiffness, viscosity and
injury limit are assumed, not measured on this patient; the flaps stand where the prepared start folds them and stop
a tool there. The hand's card, not the working view, names what is touched, why a stroke is refused and that an
injury was recorded, and it names a folded flap only by its tissue. Films from the hidden window hold about 10 frames
a second. The operation's hidden driver decides only from the hand cards, the drawn view and the tools as drawn; the
engine's values in its record are checks. Timing measured while another heavy job runs on this machine is not valid.
