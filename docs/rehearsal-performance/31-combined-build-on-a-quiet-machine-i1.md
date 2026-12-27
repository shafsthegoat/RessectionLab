# Rehearsal performance · Combined build on a quiet machine (I1, December 21)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Combined build on a quiet machine (I1, December 21)

**What a surgeon would have met.** On the build of December 21 (`b1d75607`), the 10-minute mixed session had three interruptions.
- A tool change sometimes drove the new instrument deep into the brain, or through the scalp from the side of the head, and left it there. The field then stuttered for up to a minute, at 5 to 20 ticks a second.
- When a vessel bled beside the dura, the dura's solve failed and was thrown away on most ticks for several seconds.
- Once a wound had been opened, it was never sealed, and the blood kept the liquid model busy until the next Reset.

None of these is physics the rehearsal needs. The first is how far a Bring pushes. The second repeats a failed solve. The third is an unsealed wound and a full pool re-solved on every tick.

**Receipts and conditions.**
- **Explained sessions.** A14's two sessions of 03:44 and 03:55 EST (`a14/final1440`, `a14/final1050`). Export of `b1d75607`, native `f9a4dd40`. Start load 3.07 and 2.92, swap 0. Not marked indicative.
- **Their renderer.** Both ran with `RESECTIONLAB_REFERENCE_PATHS=native-first-surface`, the renderer's opt-in direct path, which A14's launch script set. Their tick, tick-rate and per-family numbers do not depend on the renderer and stand. Their frame and latency numbers are the direct path's. The default worker-first renderer on a quiet machine with today's engine is NOT MEASURED.
- **Per-family times.** These sessions' `session-trace.json` carries every tick's family times and soft counters under `latency.episodes[].native` (21,752 and 24,726 timed ticks). The attribution below reads those first.
- **New recording.** I1 recorded the same 600 s 1440 × 900 session, seed 20261203, on a private export of `b1d75607` whose binary matches `f9a4dd40`. It also ran with `native-first-surface`. Programme PASS, indicative: load 4.29 → 5.74, swap 0. Worst 10 s window 9.5 ticks/s; worst frames 1 fps (direct path).
- **Frozen workloads.** The four recorded episodes are in `testcases/outputs/sandbox-20261220/i1/rec1440/rec/`:
  - `b818db51`: 12,524 ticks, final `sha256:6fb55de2…`
  - `d5eb65d8`: 8,794 ticks, final `sha256:5e432823…`
  - `35cf2665`: 1,537 ticks
  - `98213f0d`: 15 ticks
- **Replays.** Unpaced with per-family and per-region rows (`i1/tools/attrib.py` over `native_tick_trace.replay_once`). Both long replays reproduce their recorded digests.
- **Comparison.** A13's sessions on `06170332` were restored from the external drive; all four files verified against `archive.sha256`.

**Gates on the quiet sessions** (engine rows; frames on the direct path):

| | 1440 × 900 | 1050 × 720 | A13 on `06170332` (load about 5) |
|---|---:|---:|---:|
| tick p95 | 31.8 ms | 36.9 ms | 23.5 / 21.0 ms |
| mean tick rate | 36.5 /s | 38.6 /s | 39.6+ /s |
| worst 10 s tick rate | 3.7 /s | 18.8 /s | 29.8 / 29.9 /s |
| backlog | growing (+61 ticks/min) | not growing | not growing |
| fallbacks, all ticks | 0 | 0 | (no counter) |
| stroke and world-read lateness charged to ticks | 10 ms in total | 11 ms in total | (not charged) |

The stroke-read charge of `19255f6e` is negligible. No soft fallback fired in either quiet session.

**Attribution.** Family times are means per tick from the live trace. Region counters come from the replays of the I1 recording.

| Stretch | What the hands were doing | Family, region and counters | Code condition | Physics or redundant | Commit | Measured with it on → off |
|---|---|---|---|---|---|---|
| (a) 1440, 470–540 s; I1 245–305 s | A refused irrigation Bring, then tool changes to the frazier suction and the CUSA. Each entered "via tool change", 17.85 mm inside the brain (A14). In I1 the CUSA was placed at the low lateral head and moved 27 s at 15 mm/s toward a stand-off at (−55.9, −1.7, 27.4) | soft 80.5 ms mean, 234 p95 (A14); contact 9 ms. I1: the scalp region solves 945 of 1,682 ticks at 4.8 rounds, 70 CG iterations and 1,368 anatomy rows, displaced 25.45 mm. 1 fallback | `physics_clearance.choose_surface` → `_yielding_way` (soft material yields along any length of way; `softMm` is counted but not bounded), used by the tool change's bring (`use-surgical.ts` `bring` → `engineSitePlan`) | redundant: a placement the user never asked for; the contact law does not stop a shaft in brain (`test_deep_cusa_on_prepared_start` reaches 25 mm) | `1bacc8c6` | Same command log without the 10 Bring commands (revisions 9,918–11,600): tick mean 33.5 → 5.6 ms, p95 92.0 → 6.1 ms, ticks over 25 ms 891 → 0, scalp solves 945 → 0, CG iterations 145,572 → 7,485. Failure revision 1 instead of 3: unchanged (native probe identical tick for tick) |
| (b) 1050, 220–243 s and 248–259 s | Bipolar forceps, then the drill, brought by tool change into the field (bipolar 3.6 mm deep) | soft 29–50 ms a tick while the tool is in the field, 0.0 the tick after its withdrawal; each stretch starts with a rejected settle (#11, #12) | as (a): a tool left inside tissue. A tool at a 4 mm stand-off rests under revisions 1 and 3 (native probe: 0 solving ticks of 200) | redundant (placement) | `1bacc8c6` (A14's session was not recorded; inferred from the live trace and the probes) | not switched on this session |
| (b) I1 bleeding step, 373–383 s | Frazier suction steering beside the vessel target, deep in a sulcus | DURA: 24-round contact cap; 39 fallbacks in 67 solves; 19 rounds and 734 iterations a tick; tick 97.5 ms | `soft.cpp` failure revision ≥ 2: a failed step is rolled back and `reject_trial` clears every row's active flag and pressure, so the next tick starts the same problem cold (review finding 4) | redundant repetition of a failed solve | `2a62a277`, `2a02a83f` | Failure revision 1 (070c6739's selection, transplanted into the recorded start): 44.6 ms, 7.6 rounds, 313 iterations, 64 of 67 converged, 0 fallbacks |
| (b) 1050, 260–350 s | The opened wound bleeds; the pool grows | fluid 13–18 ms. I1 `d5eb65d8`: wound 1 at 77.2 mm³/s, never sealed. Fluid 0.55 → 7.5 ms as wet cells grow 155 → 2,118 and pressure nodes 341 → 2,862, at 2 substeps. With the pool full (held 1,722 mm³, the rest spilling) every tick still runs 185 CG iterations over 2,862 nodes (3.7 ms in the solve) | `fluid.cpp` `after_families`: the field is awake while any wound is unsealed, and the pressure solve starts afresh each substep | physics while the wound bleeds; re-solving an unchanged steady field is redundant | `be321e0f` (the step really opens a vessel), with the bipolar's "no heat delivered" leaving it unsealed | not switched |
| (c) 1440, 170–300 s, idle hold windows | Grasp hold or placed retractor; CUSA resting | 7.2 ms a tick: soft 2.3 (brain awake every tick), fluid 1.9, cutting 1.4, publish 0.8, contact 0.6. Every tick publishes deformation (about 12,000 rows), temperature and coagulation (12,000–18,500 rows each, from the first bipolar heat to the end of the episode), pia rows and wounds | `soft.cpp` rest rule: `unloaded` requires no holds, loads or prescribed displacements, so a region under a grasp hold is solved every tick; fluid as above (an unsealed wound at zero flow keeps the field awake); the heat field republished in full | the hold: redundant once still; the heat field: pre-existing | Not between `fff1274b` and `b1d75607`: A14's `item1` on `fff1274b` has the same 7.1–7.7 ms split and 23–27 fps. A13 on `06170332`: soft at rest (0.0 ms), fluid 0.5 ms, tick 3.2 ms, 40–60 fps | not switched |
| (d) 1440, idle and exchange p95 219–264 ms | The cranial drill (hard impact, drill, then idle) | soft median 60 ms, max 225, at revisions 5,914–6,009, 0–200 ticks after rejected settles #8 and #9; the exchange p95 is (a)'s frazier | rejected settle (failure revision ≥ 2) followed by an awake region, by timing only | not decided: I1's recording did not reproduce the drill stretch, and a drill at a stand-off rests under both revisions | `2a62a277` (candidate) | not switched |

**A still tool keeps its region awake.** Native probes on the prepared start, outside the session:
- The CUSA pressed 3 mm into the brain and left still for 60 s keeps the brain solving on every tick (1 round, 5 CG iterations, 2.85 ms).
- The frazier suction 18 mm in solves every tick (36 iterations, 7.4 ms).
- A bipolar or drill at a 4 mm stand-off rests.

This is review finding 3: the contact rows come back with bitwise different poses, so S5's rest under unchanged rows never applies. It is pre-existing, and it is the brain's 2.3 ms in (c).

**Renderer's share of (c).** In the hold windows the tick is healthy (40 ticks/s, p95 about 9 ms) but the direct-path sessions drew 23–27 frames a second.

Engine side: an awake brain republishes about 12,000 deformation rows a tick, and the heat and coagulation fields about 15,000 rows each, on every tick. At `06170332` the same windows published no deformation and drew at 40–60 fps.

Renderer side: the renderer unit replayed 2,050 recorded units of I1's 240–300 s through three renderers on one engine (`037e6fee`; `r1/runs/rp-{head,old,direct}`; instrumented, one run each). Mean and worst 10 s fps:

| renderer | mean fps | worst 10 s fps | main thread | late units | load |
|---|---:|---:|---:|---:|---:|
| default worker-first (HEAD) | 40.8 | 26.9 | 618 ms/s | 35 | 5.0–6.1 |
| `06170332`'s renderer | 34.1 | 28.7 | 604 ms/s | 1,373 | 3.2–2.6 |
| opt-in direct path | 34.7 | 21.1 | 949 ms/s, 353 ms/s of it synchronous pose preparation | 1,908 | |

The default renderer did not regress. The quiet sessions' frame numbers are the direct path's.

**Reproducing tests** (I1 work counters and subsequent fixes)
- `tests/test_physics_surface_bring.py::test_a_bring_way_presses_no_more_than_a_few_millimetres_of_soft_tissue`: a pocket floor under 12 mm of cortex. The default rule's way crossed 12.50 mm of soft tissue (limit 3 mm): XFAIL at `cbbd69bd`. **Fixed by W2, December 21:** a pointed Bring's way ends at the first touch of soft material (`touchBackMm`), so the way crosses at most the touch tolerance plus the 0.5 mm of the touch search (limit set to that physical bound, `SOFT_TOUCH_MM + 0.5`, not to the 3 mm of the frozen version) and the marker is removed; under `bring-soft-yield` the Bring is refused: PASS. A Bring the user did not point (tool change, F without a pointer) takes strict ways only (`press=False`).
- `tests/test_physics_soft.py::test_the_recorded_bleeding_step_does_not_fall_back_tick_after_tick`: the frozen `d5eb65d8` recording (optional local data; skips without it). Dura fallbacks over revisions 1,380–1,450 must be at most 3: XFAIL with 39 fallbacks in 67 solves at 19 rounds.
- `tests/test_physics_contact.py::test_real_start_a_still_pressed_tool_lets_the_brain_rest`: the CUSA pressed 3 mm into the brain of the prepared start and left still for 2,400 ticks (60 s, three times the slowest declared relaxation time). The brain must not solve in the last 400: XFAIL. The I1 probe of the same press solved on all of its last 1,200 still ticks, 1 round and 5 CG iterations, 2.85 ms each.
- `tests/test_physics_fluid.py::test_a_wound_held_at_zero_flow_by_tamponade_lets_the_field_rest`: a venous wound under 20 mm of irrigant bleeds nothing; the field must come to rest and skip its ticks: XFAIL; 0 flow, yet 200 of the last 200 ticks run a substep and the field never rests.

**W2 (December 21): what the light press does on brain.** O1's `steer` goal parameter `pressN` is the hand's own admittance law, not a force set-point reached on soft tissue. Measured on the prepared exposure with the CUSA: from a distance the tool follows its command toward the tissue at the steering cap until contact, and in contact it creeps in proportion to the press, about 20 mm/s per newton (0.2 N: 4 mm/s; 0.03 N: 0.6 mm/s; 0.01 N: 0.2 mm/s) with a reaction of only 0.002 to 0.01 N, because a light spring on brain gives way. Nothing stops at the set force. A Bring therefore ends its move at the first touch by distance (stand-off plus `touchBackMm`, the way to the first soft sample found on the 6 mm sweep and refined to 0.5 mm) and sends `pressN` 0.02 N for 1 s, which holds the contact and creeps about 0.4 mm (0.5 mm measured in 1.5 s on the corridor start). The force is ASSUMED, range 0.01 to 0.05 N (`sandbox.ts touchPress`); no depth constant is tuned. For the press control: a key held at the default 4 N over exposed brain would drive the tool in at an extrapolated 80 mm/s (not measured; the hand's 15 mm/s steering cap may be what limits it). Test: `test_a_light_press_holds_the_contact_for_its_own_duration_creeps_by_less_than_a_millimetre_and_ends_when_the_next_goal_comes`.

**W2 (December 21): a Bring's move ends at the first contact; what is still missing.** In a 240 s mixed programme at 1050 × 720 (`w2/runs/w2-m1050`) the left retractor's tool change moved 30 mm into a cavity whose brain a hold had displaced, stopped 16 to 30 mm short at contact and was drawn back out after 40 s: soft 117 to 145 ms and contact 6 to 14 ms a tick from 195 to 228 s (rigid 0, cutting under 6 ms), worst window 6.24 ticks/s. The query had called the way clear because it tests the undeformed material grid. The hand's move now ends on the tick of its first contact report (`parameters.stopOnContact`, `contact_stop`; see the desktop workflow); the same programme rerun (`w2/runs/w2-m1050r`, with `RESECTIONLAB_NATIVE_RECORD_DIR`, recordings in `w2/rec1050/`) did not repeat the retractor stretch (its retractor change took 2.4 s) but had another soft collapse in the bleeding phase, 130 to 140 s: soft 107 ms and contact 7 ms a tick, 88 ticks in the window, episode `surgical-7a77209e-3ecd-4569-937d-da1710ccfb23`.

The original Bring swept the resting grid in 6 mm steps over 90 mm, missing displaced tissue (10–60 ms to restore, 60 ms for a retractor ladder). The native check below supplements that sweep.

**W3 (December 21): the way query on the tissue as it is now, slice 1 (landed: the native query and its use in the ladder; the depth stop is opt-in).** `physics/way_query.cpp` (`World::way_query`, `Runner::way_query` through `read_world`, bindings.cpp: four additive hunks) sweeps a tool's straight way in steps of 0.5 mm against the soft family's DEFORMED sample positions (`Soft::deformed`, region by region), the stiff grid, the other hand's tool and every placed instrument, read only, no Python in the tick (native tick gate: 243 ticks, tick-thread Python calls 0; two recordings replay to their final digests). It returns the first touch of soft and stiff material along the way, the first blocker (stiff or soft deeper than 0.7 mm, a tool within 1 mm) with its label or name, the deepest reach and the smallest gap. Cost on the prepared exposure: 1.5 to 2.5 ms at rest and 2.9 to 13 ms on held tissue (the deformed positions of up to 30,000 samples); a tube of more than 250,000 cells (a tool posed across its way) is refused with `WAY_QUERY_TOO_LARGE`. Each sweep is its own mailbox request between two ticks, so a Bring never holds a tick; at most 24 sweeps a question (`NativeWay.MAX_SWEEPS`), after which the undeformed grid's answer stands. In the ladder (`physics_clearance.surface_clearance(native=...)`) a rung the undeformed grid calls clear is confirmed or rejected by the sweep, and one it blocks only by soft material is offered to it; the card's obstruction names come from the query that decided (`tried[...]['deformed']`). `RESECTIONLAB_REFERENCE_PATHS=bring-clearance-python` keeps the Python-only planning.

*Two honest limits.* (1) The stop on contact (`NativeEpisodeRunner.contact_stop`, opt-in `bring-first-contact-stop`) fires on the planner's own geometry, the grid at REST, or on the displaced tissue, and testing both was necessary: a brain gives way to a CUSA at a few hundredths of a newton, so the depth in the DISPLACED samples stays at 0.01 mm while the tool ploughs 30 mm through it (that is why the old Bring drove in), and only the depth in the rest grid grows past 0.7 mm. With the stop on, one 240 s session at 1050 × 720 (`w2/runs/w2-m1050g`) collapsed in the retractor's hold (4 to 10 ticks/s for 55 s) while the pointed retractor Bring was stopped against the other instrument; the cause is not established, so the default stays off. (2) "Clear at rest, blocked when displaced" is NOT shown, and "blocked at rest, open after retraction" is shown only through a 0.06 to 0.08 mm change in reach (0.79 to 0.73 mm of soft depth at the same place; a block tolerance between the two numbers separates them, and the release gives the rest value back), because the real hold of the prepared start displaces the brain by at most 0.19 mm (soft report `maxDisplacementMm`) and only away from the blade. A larger displacement needs a hold scenario that moves tissue into the way. Not done: the yielding pass and the touch-back still use the undeformed grid; cells of displaced flaps are left out of the query.

*X2's C1 place* (RAS about [-0.8, 20.4, 95.8], offered by the planner, 5.5 mm short on a Vein at the 10 N cap): not shown whether the vein lies inside the planner's 0.7 mm tolerance or is missed by its sampling. Likely cause (not shown): the planner sweeps in 6 mm steps and a thin vessel falls between steps; the native sweep steps 0.5 mm. Exact next step: load that state and run `world.way_query` along the way with block 0.7 (it answers the vein with its label and its distance along the way).

### Brain-dura coupling and a smaller soft problem (S16, December 21)

**What a surgeon notices.** A bleeding step with suction beside the
dura no longer stalls tick after tick when its solve fails (opt-in failure
revision 4). A tool left still in the cortex keeps the brain solving because
the tissue really is still creeping under it (the 20 s relaxation branch),
not because the simulation fails to notice it is still. Opt-in coupling 2 ties brain and dura through the pia-arachnoid complex where the interface is intact: the bipolar stretch beside the dura no longer stalls (worst 10 s window 28.9 → 39.8 ticks/s), and the cut beside a loaded retractor's p95 falls from 81.5 to 33.5 ms.

#### Item 0, the failure policy and a tool held still

Ordered by the lead after the quiet sessions of December 21
(diagnosis I1). Load and swap are beside each number; all runs one at a
time in the job lock.

* **Selection (`070c6739`).** A new world takes the scene's soft
  `failureRevision` (1, 2, 3 or, since `14353c7e`, 4; absent keeps 3 and
  the digest of earlier scenes) or `RESECTIONLAB_NATIVE_FAILURE` on
  creation. Revision 1 writes the unwrapped model archive, which reloads
  as revision 1. Soft and gravity suites on that build: 149 passed,
  3 opt-in skips (load 5.5–8.5).
* **Counters (`a1697666`).** Per region and tick: `coldRestarts`,
  `settleRejected`, `awakeAfterRejectedSettle` (and, with revision 4,
  `settleStallAccepted`). The runner's tick timing sums them with
  `softRounds` and `softIterations`, which include a discarded first
  attempt, so a tick a retry rescued no longer looks clean. Not state.
* **Failure revision 4 (`14353c7e`, opt-in).** (a) A settle whose every
  pass converged but which stopped without progress within `FLICKER_MM`
  (1e-4 mm) is rest, as under revision 1. An unconverged or exhausted
  settle is still rejected. (b) After a whole-step stop the rows keep the
  reaction of the held field (stiffness times penetration, active where
  violated) instead of none. On I1's frozen bleeding step (`d5eb65d8`,
  revisions 1,380–1,450) the dura makes 67 solves at 6.7 rounds with
  1 fallback and 0 cold restarts (load 13). Revision 3 gave 39 fallbacks
  at 19 rounds, 97.5 ms a tick; revision 1 gave 0 at 7.6 rounds, 44.6 ms.
  The 120° off-plan scalp incision fails under it (the other 39 cutting
  checks pass): the accepted stalled dura settles (last changes 4e-7 to
  2.2e-5 mm) change the trajectory. Revision 3 stays the default.
* **An early stop of the discarded first attempt: dropped.** Under
  revision 3 it cannot be exact, because `update(false)` on the first
  attempt's final iterate decides whether the cold retry runs at all.
  Inside revision 4 a stop at relative residual 1e6 was tried: in the
  frozen B1 check the first attempts of ticks 215–217 pass 1e6 and still
  converge with no retry, and stopping them raised the severed
  transmission to 0.677 N of 3.6 N (18.8 %, limit 1 %).

**A tool held still (0f): creep, not a missed rest.** Prepared PTNT_9458
start, the tool brought in at 5 or 15 mm/s and then left still.

| Tool, depth | Still ticks | Brain solves | Iterations | ms | Travel per tick mm | Tool move per tick mm |
| --- | --- | --- | --- | --- | --- | --- |
| CUSA 2 mm | 200 | 200 | 3.1 | 2.0 | — | 2.4e-7 |
| CUSA 6 mm | 1,800–2,000 | 200 | 4 | 3.0 | 1.1e-5 | 5.5e-8 |
| CUSA 18 mm | 200 | 200 | 28.9 | 5.7 | — | 7.4e-7 |
| Frazier 18 mm | 0–200 | 200 | 47 (max 332, 9 rounds) | 9.9 | 6.3e-3 | 6.9e-7 |
| Frazier 18 mm | 1,800–2,000 | 200 | 16 | 7.6 | 5.5e-5 | 8.5e-8 |

Load 4.2–6.0 (18–19 in one Frazier run), swap 0. Over the 50 s hold at
18 mm the reaction relaxed from 4.48 to 3.52 mN (−21 %) and no row came or
went after the first seconds. The field still moved 5.5 times the rest
travel (1e-5 mm) a tick: the brain's 20 s Prony branch. Contact planes were
never reused, because the tool's admittance moves it 1e-7 mm a tick, but
that noise is two to three orders below the creep. The approach inside the
tissue cost a median 9 rounds and 239 iterations a tick (56–95 ms) at
2,453–2,788 rows on 1,961 elements.

A declared coarser cadence was built and measured against every-tick
stepping in lockstep, then **rejected**. A creeping region whose rows (same
samples, clearance within 1e-4 mm), holds (targets within 1e-4 mm) and
loads (1e-6 N) were unchanged held its field for three ticks and then
stepped once over the elapsed 0.1 s. It was slower: Frazier at 18 mm
11.0–11.9 ms mean against 6.6–7.0 (p95 18.7–21.5 against 7.7–8.3), CUSA at
6 mm 4.1–4.4 against 3.3–3.8. Its interval steps cost about three single
steps each (the inertia term falls sixteenfold), and rows left the
tolerance on about half the cycles. Its error was within the 5 % gate
(field 8.1e-3 mm of a 4.0 mm peak, reaction 1.7 %; per-update jumps
7.6e-3 mm and 7.7e-5 N). A rate tolerance on rest is not justified either:
the reaction changes 21 % over the hold. With the brain retractor of the
grasp tests placed 1.5 mm into the cortex and left still, the brain rests
after 54 ticks under revision 1. In I1's session the brain was awake on all
2,300 'hold/still' ticks (1.04 rounds, 17.7 iterations, 4.5 ms, about 790
rows), but those windows are short gaps between actions (the first are 70,
9, 9 and 22 ticks), often with a second tool still in tissue: settling
after the previous stroke or cut. I1's strict test of a 3 mm press left
still for 60 s expects rest; the field there still creeps above the rest
travel. What would lower this standing cost is a cheaper single-tick creep
solve (item 3).

**Failure revision 5, the default until revision 6.** Revision 3 with
revision 4's part (b) alone: after a whole-step stop the rows keep the
held field's reaction, and stalled settles stay rejected as under 3.
Old archives keep their law. Revision 4 stays opt-in with its incision
failure. Acceptance, on HEAD `b8987317` plus the switch (load 2–5.5,
swap 0):

* PASS the frozen bleeding step (`d5eb65d8`, revisions 1,380–1,450):
  67 dura solves at 6.6 rounds, 1 fallback, 0 cold restarts. Revision 3
  gave 39 fallbacks at 19 rounds (97.5 ms a tick); revision 1 gave 0 at
  7.6 rounds (44.6 ms).
* PASS 43 of 43 cutting checks, the 120° off-plan scalp incision
  included.
* PASS `physics_reference.py --fast` at its frozen statuses (10 PASS,
  4 FAIL, 2 NOT MEASURED, 1 NOT GATEABLE).
* PASS all 14 frozen recordings under their recorded law, every family:
  the six clean ones, `cafb93a8`, `c61b8715`, `830c7a06`, `b818db51`,
  `d5eb65d8`, `5889ed9f`, `a16cf20e`, `f189ebd3`.
* PASS determinism of revision 5 on `d5eb65d8`: 1, 4 and 6 workers,
  each with two workers in reversed order restored at 4,397, all
  `7920e1acfb1f`.
* PASS the soft and gravity suites: 157 passed, 3 opt-in skips, 1 expected
  failure (I1's recorded-law test).

Two frozen tests of revision 3's cleared reaction now declare
`failureRevision: 3`, with nothing else changed, and have revision-5
counterparts asserting the held field's reaction. I1's strict
bleeding-step test keeps its marker: it restores the recording's own
revision 3, which a new-world default cannot change.

**Failure revision 6, the default until revision 7 (December 23).** In the
recorded 1050 session (`9346f2`, 8,074 ticks) most dura solves had no tool
on the dura: the moving cover woke a sheet that lay within 0.4 µm of the
scan, and rows of micrometre and smaller clearance then alternated for up to
78 ticks at about 30 ms. Revision 6 is revision 5 with four changes for
regions without fragments: (a) a sheet without creep (dura, scalp) rests
once a quiet step moves nothing by more than 1e-4 mm; (b) resting within
1e-3 mm of the scan, it stays at rest while the cover adds intact tissue or
drops tissue, and an edit wakes it; (c) an anatomy row whose sign is wrong
by at most 1e-4 mm calls for no further round, so for one tick it may hold
or miss at most stiffness × 1e-4 mm (about 0.04 N per dura row); (d) twelve
contact rounds instead of six may end early. Tool rows keep the exact test,
and tissue with creep (the brain) keeps its rest rule.

With it, and under every revision, dura and scalp are solved beside the
brain (four threads and two) and anatomy rows are built in parallel. This
changes no byte. `RESECTIONLAB_REFERENCE_PATHS=soft-serial-regions,soft-serial-anatomy`
selects the former order.

An install of the moving cover also keeps the caches of the scan's labels and
of the grid's empty elements (December 24). On a recorded loaded operation the
median install tick went from 22 to 13 ms (load 5 to 6, INDICATIVE), and seven
recordings replay byte for byte. `soft-full-rebuild` makes both anew.
The new mesh's block pattern is built in parallel, the replaced region is freed
off the tick, and a later contact round redoes only the coarse products that
its rows touch (T2, December 27; `soft-full-rebuild` redoes them all). Two
patient recordings end on the digest of the build before it. The gain on a
whole tick is NOT MEASURED.

Replays with four workers, median of three passes; before is the recorded
law with the former order (load 4.1–5.2), after is revision 6 (load
2.0–3.4), swap 0.5 GiB. *Applying* is the tick that takes a recorded goal
with tissue work (12 to 41 per recording, one pass).

| Recording | Ticks over 25 ms | p50 / p95 / max ms | Worst paced 10 s, ticks/s | Applying tick p50 / p95 ms |
| --- | --- | --- | --- | --- |
| `9346f2` mixed session | 907 → 373 | 5.1/32.2/139 → 4.5/24.1/88 | 31.4 → 37.7 | 11.2/39.4 → 11.1/33.5 |
| `4c1647b9` held cut | 318 → 61 | 2.3/25.1/158 → 2.3/18.6/172 | 11.1 → 36.7 | 24.3/71.3 → 14.2/20.0 |
| `830c7a06` contact | 1,187 → 21 | 6.0/35.6/125 → 3.8/11.7/144 | 27.9 → 37.4 | 12.8/38.8 → 9.9/22.3 |

What it changes, in lockstep with revision 5 at every 25th tick: on
`9346f2` the same 23,989 sub-samples are removed and the largest differences
are 0.0046 mm (brain), 0.0094 mm (dura), 0.0036 mm (hands) and 0.0036 N.
On the older `d5eb65d8`, `830c7a06` and `4c1647b9` the trajectories part by
millimetres, but so do two runs of revision 5 whose solves differ only in
their tolerance: those recordings cannot tell the two revisions apart.

Acceptance: soft, gravity, cutting (with the 120° off-plan scalp incision),
contact, fluid, grasp, rigid and episode suites; `physics_reference.py
--fast` at its frozen statuses; eighteen recordings byte for byte under
their recorded law (`7a77209e` NOT MEASURED: its scene files are gone); one
digest for revision 6 with four workers and with two in reversed order
restored halfway.

One wall-clock check has no margin, with or without this change:
`test_a_bring_move_ends_on_the_tick_the_hand_first_touches_not_at_the_hands_cap`
wants a mean tick under 5 ms after the tool stops. Four runs each gave 4.00
to 4.96 ms before and 4.80 to 5.13 ms after (medians 4.88 and 4.91), and one
of the four after runs was over. The limit is unchanged.

Of the 373 over-budget ticks in `9346f2`, brain accounted for 45 %, fluid 23 %, dura 16 % and contact 9 %.
A Lanczos estimate cost 3 ms without reducing the 32 iterations (edge 7.5, bound 8). Predicting contact rows increased the rounds, and a force limit on (c) quadrupled them.

**Failure revision 7, the default of new worlds (December 24).** On the
app's loaded operations (one hand holds a cortical wall aside, the other
cuts beside it) revision 6 had two defects.

* *Stalls.* A tool on exposed dura met the brain's rest surface as a rigid
  body with the dura's own 70 MPa. The dura could not give, and hundreds of
  rows changed sides in every round: one stretch of `fl16` ran at 15 ticks/s.
* *Jumps.* Tissue moved in one tick where no tool carried it.

Revision 7 is revision 6 with seven changes, (a) to (g) in `soft.hpp`,
"Failure 7", for every region but the scalp, whose off-plan incision checks
depend on its row order. (a) to (d) keep displaced tissue in the solve until
it is back at rest, keep loaded tissue in it, let the far support follow the
box over a second, and turn the elements a third of a tick late. (e) starts
a point that carried load in contact and gives a sheet 24 cheap contact
rounds before the converged ones. (f) puts the stiffnesses of dura and brain
in series, as sheet revision 2 does. (g) is a viscosity. A step still ends
on the same convergence test. `failureRevision` 1 to 6 select the former
laws, and recordings keep theirs.

**The viscosity is ASSUMED.** Tissue with creep resists the rate of its shear
with 0.1 s times its shear modulus (linear law only). The deficiency: released
tissue jumped by up to 1.08 mm in a tick on `fl22` and 1.45 mm on `op13`, which
a viewer reads as snapping, so the recovery a surgeon watches was misleading.
The lighter hold of the edge-on blade (`op35`, about 10 mN) shows it too:
without (g) a visible point jumps by 0.37 mm while the other hand cuts and
again at the withdrawal, with it by at most 0.06 mm.

| Largest jump of a visible point, mm | Revision 6 | Without (g) | Revision 7 |
| --- | --- | --- | --- |
| `fl22` | 1.14 | 0.38 | 0.05 |
| `op12` | 1.47 | 0.26 | 0.04 |
| `op13` | 1.45 | 0.49 | 0.02 |
| `op14` | NOT MEASURED | NOT MEASURED | 0.03 |
| `op21` | NOT MEASURED | 0.28 | 0.02 |
| `op35` | NOT MEASURED | 0.37 | 0.06 |

A jump is the change of a point's move from one tick to the next, beyond the
tools' own motion; the target is 0.1 mm. Two seconds before the release to
six after it; `op35` from the draw on.

The assumed number moves the recovery little. At 0.05, 0.1 and 0.2 s a wall
point (median) has made 90 % of its return 3.08, 3.08 and 3.38 s after the
release on `fl22`, and 4.17, 4.23 and 4.38 s on `op13`. The largest jump is
0.50, 0.05 and 0.03 mm on `fl22` (the 0.50 while the other hand cuts) and
0.05, 0.02 and 0.02 mm on `op13`. The hold at rest does not change: the blade
on `op12` carries 56.0 mN before and 41.1 mN after the cuts, as under
revision 6. `op13` gives 58.4 and 42.8 mN (57.8 and 42.5), `op14` 33.6 and
20.3 mN (28.3 and 15.8). The largest shaft that fits stays 4.7, 4.7 and 3.5 mm.

Replays with six workers, one pass each, INDICATIVE; before is the recorded law
(load 4.0–6.9), after is revision 7 (load 4.1–5.7), swap
0.8–1.1 GiB. *Applying* is the tick that takes a goal with tissue work.

| Recording | Ticks over 25 ms | p95 / max ms | Worst paced 10 s, ticks/s | Applying tick p50 / p95 ms |
| --- | --- | --- | --- | --- |
| `fl22` | 128 → 23 | 14.7/219 → 13.2/61 | 25.6 → 39.7 | 8.2/16.7 |
| `op21` | 59 → 9 | 15.4/103 → 13.1/41 | 38.5 → 39.8 | 9.6/16.0 |
| `fl16` | 279 → 7 | 20.7/152 → 11.1/44 | 14.9 → 39.8 | 9.8/16.8 |
| `ca1` | 126 → 20 | 16.6/109 → 16.3/59 | 36.7 → 39.7 | 9.7/17.7 |
| `op12` | 8 → 3 | 15.2/32 → 14.2/31 | 39.8 → 39.8 | 10.7/16.4 |

`op35`, same conditions: 123 → 7 ticks over 25 ms, p95 16.5 → 12.1 ms, worst
10 s 38.1 → 39.9 ticks/s.

**A loose piece in its cavity.** A piece cut free and lying against the wall
steps 25 times a tick, and each collision pass compared all its boxes with
all boxes of the wall and the tools: 890,000 pairs a tick in the slowest
stretch of the filmed operation. The time shows under contact, because a
moving tool runs the pieces' step first (`Rigid::admit_tools`). Each box now
keeps the wall boxes within 0.5 mm of it until it has moved that far, as
released instruments already did, and skips a tool part that lies beyond one
of its faces: about 300 full tests a tick instead of 32,000. Only pairs that
cannot change the step are left out, so every state is the same.
`RESECTIONLAB_REFERENCE_PATHS=rigid-instrument-pairs` selects the full scan.
Replays with six workers, load 3.9–6.2, INDICATIVE; the film twice:

| Operation, revision 7 | Ticks over 25 ms | p95 ms | Worst paced 10 s, ticks/s |
| --- | --- | --- | --- |
| Film, 1050 × 720 | 96, 103 → 14, 1 | 14.0, 14.3 → 13.6, 11.9 | 38.9, 38.9 → 39.8, 39.9 |
| Verification, 1440 × 900 | 674 → 6 | 35.5 → 12.9 | 16.7 → 39.6 |

Twelve ticks of the second still spend over 10 ms in contact, the longest 96;
their cause is NOT MEASURED.

**The later hold is lighter than under revision 6.** On `op35` the blade holds
12.6 mN in the first 5 s under both laws. While the other hand works it holds
10.8 mN against 12.6 over 10 to 20 s, and 9.8 against 11.8 over 30 to 50 s.
An independent replay traced this to (b): without the protection of displaced
tissue near a load revision 7 gives 12.6 and 11.6 mN. Revision 6 lets that
tissue fade and pulls it back toward the scan, which pushes on the blade. One
moment, 12 s after G, solved in a box held at half-widths of 12, 16, 20 and
24 mm gives 11.4, 10.8, 10.6 and 10.2 mN, within 0.1 mN under either law.
Revision 7's 10.9 mN there is nearer to the widest box than revision 6's
13.2. The load still falls with the widest box; its limit is NOT MEASURED.

What the default law now does that a hand can notice:

* A tool stopped at a force cap as low as the tissue's own push tries a
  further 0.125 mm about every two seconds, as before. The tissue now pushes
  back with about twice the cap for one tick and settles in 18 ticks (a third
  over the cap and 2 ticks before).
* A lifted fold is back within 0.001 mm after 1.4 s instead of 0.8 s.
* A still blade that carries only 0.25 mN loses the tissue for about six
  ticks when the other hand presses quickly beside it. It then carries the
  same load as before.
* In the first tick of a sudden 2 mm pull the tissue holds 27 % more than the
  Python patch, which has no viscosity; after one second they agree within
  11 %, as under revision 6.

Acceptance: soft, gravity, cutting, contact, bone, tools, grasp, rigid, world,
grid, episode, fluid and Bring suites; the 33 frozen reference checks at their
statuses; twenty recordings byte for byte under their recorded law; one digest for
`op12` with 1, 2, 4 and 6 workers, in reversed order and after a restore.

#### Far field 2, a bounded solve around a long shaft (T2, December 27)

**Opt-in, not a default.** Rule (b) of revision 7 keeps every element that a
pressed shaft holds displaced, so the solve grew with the length of shaft
under load. `farFieldRevision: 2` (`soft.set_parameters`, or
`RESECTIONLAB_NATIVE_FAR_FIELD=2` on creation; Soft archive 21) keeps the
same tissue and solves the part away from the tools in cells of twice the
element's edge. It needs failure revision 7 and the linear law, solver,
contact and coupling 1. Recordings without it replay unchanged.

**The rule.** A 2 × 2 × 2 block of whole elements with every point more than
3 mm (ASSUMED; 1, 2, 3 and 5 mm gave the same differences) from every tool
moves with its eight corners. A shaft's field varies as the logarithm of the
distance *r*, so an element of edge *h* misses a part of it that goes with
(*h*/*r*)²; a 4 mm cell 3 mm from a shaft misses less than the 2 mm elements
that touch it. The eight elements keep their own moduli, creep, mass, supports
and loads and share one rotation and one mean dilatation, because eight
separate ones would lock at a Poisson's ratio of 0.495. Forming a cell moves
nothing: its inner nodes keep what they held besides the corners' field.
Cut elements, and blocks beside a cut whose corners differ, stay fine.

Measured on a Windows PC (Core i5-8600K, about half as fast as the Mac) with four
workers, one run per case, INDICATIVE; the walls of 10, 20, 30 and 40 mm and the
tunnel past 40 mm on a build that still made a new topology on one thread. *Wall*: the CUSA works
the last 6 mm at the tip while its shaft is pressed 2 mm into the wall of a
slot. *Tunnel*: it works itself down from the surface, loaded all round.
*Patient*: worked in along its axis from the recorded start of a prepared
exposure. Before is failure revision 7, after is far field 2.

| Case | Pieces solved | Soft step p50/p95 ms | Tick p50/p95 ms |
| --- | --- | --- | --- |
| Wall, 10 mm | 1,443 → 603 | 13.9/18.8 → 8.6/12.4 | 17.4/22.5 → 12.6/20.4 |
| Wall, 20 mm | 2,039 → 913 | 27.0/37.9 → 12.3/16.8 | 32.2/43.7 → 17.2/26.5 |
| Wall, 30 mm | 2,145 → 969 | 28.2/46.1 → 14.6/24.3 | 34.0/54.8 → 21.5/32.6 |
| Wall, 34 mm | 2,189 → 1,016 | 28.3/51.0 → 14.4/19.7 | 34.4/59.8 → 21.2/28.1 |
| Wall, 40 mm | 2,255 → 1,118 | 28.8/61.3 → 15.5/21.8 | 36.1/75.1 → 22.5/37.1 |
| Tunnel, 30 to 35 mm | 2,880 → 1,407 | 33.9/42.0 → 18.9/24.8 | 43.3/53.0 → 29.3/36.5 |
| Tunnel, 35 to 40 mm | 3,312 → 1,554 | 39.3/50.8 → 19.9/28.4 | 50.7/63.9 → 31.9/45.8 |
| Tunnel, 40 to 45 mm | 3,744 → 1,729 | 50.1/63.3 → 24.0/32.0 | 62.1/79.0 → 36.0/54.9 |
| Tunnel, 45 to 50 mm | 3,888 → 1,806 | 51.0/58.1 → 40.4/55.3 | 62.9/71.2 → 57.5/80.8 |
| Patient, 20 to 25 mm | 2,613 → 1,769 | 32.5/41.7 → 33.1/54.2 | 46.2/59.7 → 49.7/75.6 |
| Patient, 25 to 30 mm | 2,964 → 1,982 | 42.8/47.1 → 34.2/39.9 | 57.8/69.1 → 50.6/63.4 |
| Patient, 30 to 35 mm | 3,568 → 2,128 | 51.2/58.3 → 36.4/53.9 | 69.1/85.7 → 55.5/82.9 |

The pieces solved are about halved; they still grow with depth, at half the
rate. On the patient the tick's p95 does **not** improve, and at half this PC's
time it would miss the 25 ms gate at 34 mm (about 41 ms).

| Difference from failure revision 7 | Force median / largest | Tissue, largest | Tip | Sub-samples removed |
| --- | --- | --- | --- | --- |
| Wall, 34 mm | 1.3 % / 21.9 mN | 0.76 mm in the press, 0.36 mm in the work | 0.011 mm | 1,518 / 1,520 |
| Tunnel, 40 mm | 1.4 % / 8.6 mN | 0.12 mm | 0.004 mm | 8,447 / 8,434 |
| Sweep of ±7 mm, 34 mm | 7.0 % / 210 mN | 2.38 mm | not compared | 5,882 / 5,776 |
| Patient, 34 mm | 12.9 % / 28.2 mN | 0.78 mm | 0.086 mm | 4,580 / 4,578 |

Revision 7 differs from itself when the hand is moved 0.02 mm: 1.7 % and
0.10 mm on the wall, 1.1 % and 0.07 mm in the tunnel, 5.8 % and 4.44 mm in the
sweep. On the patient that comparison is NOT MEASURED, so 12.9 % cannot be read
as scatter. In 1 of 12 shifted tunnels far field 2 gave a peak of 148 mN for
four ticks that revision 7 did not give in 12; its cause is UNKNOWN.

NOT MEASURED: repeats, the Mac, contact stops, a session in the app, and the
physics suites on this law and on the build that carries it.

**The wrong answer it could give** is a wall that is too stiff and lags
behind the shaft, because a cell can only add stiffness. A first version that
left the far nodes where they were and solved them a block at a time gave
exactly that: the force of a tunnel was off by 26 % (median) and up to twice as
large. `test_the_far_wall_in_cells_follows_a_leaning_shaft_as_the_elements_do`
leans a shaft in and out of a wall under both laws and compares the force and
the swing of the tissue 3 to 8 mm behind it.

#### Item 1, the brain-dura interface

**Reading before building.** Today the two sides of the
brain-dura interface disagree. The brain region (submerged, no anatomy
rows) declares the dura label sliding: each brain face touching static
dura gets a bilateral normal-only spring of 100 μ/h per area, at rest.
With μ = 290 Pa and h = 2 mm that is 14.5 kPa/mm. The dura region
(in air, so it bears) treats every retained brain sample within 0.5 mm
of its corner samples as a rigid unilateral row of 25 E s = 437.5 N/mm,
also at rest. Neither side sees the other move. D2 counted 615 such rows
per held-cut tick, 137,240 of 167,842 changes on the same sample pair.

Anatomically the cortex is not a separate body pressing on the dura.
Dura, arachnoid, a CSF space crossed by trabeculae, and pia form one
tethered layer where the leptomeninges are intact. A free surface exists
only where the arachnoid is opened, the dura cut or reflected, or the
tissue removed. Measurements of that tether:

| Quantity | Value | Source and status |
| --- | --- | --- |
| PAC normal traction modulus, human, in situ | 12.6 ± 4.8 kPa fully recruited trabeculae; 10.7 ± 5.1 kPa all 88 locations (2.39–22.5) | [Benko et al. 2021](https://pubmed.ncbi.nlm.nih.gov/34020233/), JMBBM 120:104579, five post-mortem heads, OCT under 10–30 mmHg, linear; full text read. Strain = membrane displacement / an **assumed** 1 mm arachnoid-pia distance |
| PAC shear modulus, bovine | 11.73, 20.04, 22.37 kPa at 0.8, 7.3, 72 s⁻¹ | [Jin, Yang, King 2011](https://pubmed.ncbi.nlm.nih.gov/21087768/), J Biomech 44:467, abstract only; specimen thickness not read |
| PAC out-of-plane stiffness identified in vivo (the owner's reference) | 7.7 kPa (springs 8.0 N/m, per-subject 5.5–14.0) over a subarachnoid space of at least 2 mm | [Bennion et al. 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC9748497/), J R Soc Interface 19:20220557, FEBio, Ogden brain μ 670 Pa, α −19, k 148 kPa. Tension-only pia-to-dura springs, CSF by fluid-structure interaction, **dura rigid and fixed to the skull**. Full text partly read |

As stiffness per area: normal kn = 12.6 kPa / 1 mm = 0.0126 N/mm³
(Benko range 0.0024–0.0225; Bennion 7.7 kPa / 2 mm = 0.0039). Tangential
kt = 11.73 kPa / 1 mm = 0.0117 N/mm³ at the slowest rate, over an
ASSUMED 1 mm thickness (rate range 0.0117–0.0224). The brain's present
normal support (0.0145 N/mm³) lies inside the measured normal range.
The dura's present row stiffness per corner sample is about 7,000 N/mm³.

The owner's five questions for a compliant bilateral coupling:

1. Observable behaviour: the cortex under intact dura moves with its
   coverings and stays covered. Where a cut or a removed or moved
   flap opened the interface, it falls away. A retractor beside the
   bone edge loads the cortex beyond it through the tether.
2. Decisions it can change: how far the cortex beyond the craniotomy
   rim moves under retraction, and whether a dura edge lifts into the
   working view. Both affect exposure and the corridor.
3. Cheaper than today: yes. A fixed sparse spring block that never
   changes its active set replaces about 600 flickering unilateral rows.
4. Independent evidence: Benko 2021 and Jin 2011 measure the tether.
   Bennion 2022 identifies it in vivo. No evidence supports a rigid brain
   proxy under the dura.
5. Cost: the dura's rows and their search go away. The dura's solve
   keeps only tool, bone and vessel rows.

What it does not represent: no CSF volume or flow and no tension-only
asymmetry. Compression uses the same spring, where Bennion uses fluid.
The dural border cell layer between dura and arachnoid has no measured
stiffness or strength, so the chain is taken as the PAC alone (ASSUMED).
No traction failure: only a cut, removed material or a moved cell opens
the interface.

**First measurements, before qualification.** The coupling as built in the
unit's export: `soft.couplingRevision=2` couples the regions named brain and
dura on every cell face where both cells are static and unedited. The
coupling is a spring per area (kn 0.0126, kt 0.0117 N/mm³) lumped on the
face nodes by the exact integral of each corner's shape function. Its
operator block is fixed (no active set) and not scaled by memory. The
partner's displacement enters the right-hand side, Gauss–Seidel in scene
order. Coupled dura cells skip brain targets in their anatomy rows, and
coupled brain faces replace the sliding support at dura. A cut, removed
material or a moved flap opens the interface for good, and the existing
rows and supports return there. A resting region wakes when the partner
moved more than the rest travel at a coupled corner. Unit checks on a brain
block under a held dura plate: normal reaction against the series
compliance d / (1/(kn A) + H/(E A)) within 1e-10 at one and two cells per
element; tangential on a rigid block −0.016 %; an opened interface
separates under tension (weight only) and carries compression through the
rows.

Unpaced replays, four workers, one run each, load 2.4–3.9, swap 0. The
held cut starts from a snapshot after tick 4582 of `4c1647b9`; `830c7a06`
(F6d's rec-d1050, a checksum-verified local copy) runs from its start. The
recorded law reproduced the recorded digest `96225e06`. Tick ms
mean / p95 / max:

| Workload | Law | Tick ms | Dura rounds / CG iterations | Dura step + row search ms | Dura anatomy rows per tick |
| --- | --- | --- | --- | --- | --- |
| Held cut 4583–4864 | recorded (sheet 1, failure 1) | 22.1 / 81.5 / 125 | 443 / 18,744 | 1,718 + 291 | 941 |
| Held cut | failure 3 | 22.1 / 81.1 / 124 | 443 / 18,744 | 1,695 + 294 | 941 |
| Held cut | sheet 2 | 22.8 / 56.7 / 97 | 312 / 13,668 | 1,324 + 502 | 946 |
| Held cut | coupling 2 | 20.8 / 33.5 / 63 | 343 / 20,026 | 1,275 + 362 | 235 |
| `830c7a06` whole, 6,836 ticks | recorded | 10.3 / 34.1 / 118, worst 10 s 28.9 ticks/s | 5,757 / 325,026 | 26,582 + 6,683 | 953 |
| `830c7a06` whole | coupling 2 | 6.6 / 19.2 / 65, worst 10 s 38.9 ticks/s | 1,928 / 97,744 | 7,168 + 2,673 | 224 |
| Bipolar, 1,388 ticks | recorded | 26.2 / 37.1 / 59, worst 10 s 28.9 | 4,684 / 268,605 | 22,077 + 5,852 | 1,097 |
| Bipolar | coupling 2 | 8.3 / 19.0 / 42, worst 10 s 39.8 | 488 / 21,079 | 1,597 + 714 | 237 |
| Transection (scissors ticks that removed material) | recorded, 116 ticks | 19.9 / 71.1 / 116 | 143 / 6,390 | 685 + 83 | 1,299 |
| Transection | coupling 2, 141 ticks | 23.4 / 31.1 / 46 | 154 / 14,183 | 1,071 + 258 | 306 |

The brain is unchanged (2,206 against 2,224 ms of step over the held cut).
What remains under the coupling: on the held cut the dura's CG iterations
rose, because a 0.0126 N/mm³ tether stiffens its weak modes far less than
the 437.5 N/mm rows did. In the transection the moving brain wakes the
coupled dura on every tick (141 of 141). The brain's cut ticks are 38 % of
the held cut. The coupling stays opt-in until its qualification in this
record. The transection is a different cut under the two laws (141 against
116 removing ticks), so it is not the same work.
