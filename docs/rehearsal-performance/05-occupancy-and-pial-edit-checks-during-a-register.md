# Rehearsal performance · Occupancy and pial edit checks during a registered CUSA cut

Part of [Rehearsal performance](../rehearsal-performance.md).

#### Occupancy and pial edit checks during a registered CUSA cut

The unshifted revision-2 raster reuses the ordered claims of moved exposure bodies
when their rounded source pairs, body ownership and cleared base occupants agree. Soft
tissue and held fragments still compose against the current state. A shared destination
uses the full composition and collision check. Each published occupancy owns its
destination and membership maps.

Pial contact now checks a shared source vertex's edit proximity and ownership once
within a registered projection and edit tree. The witness table holds one immutable
byte per vertex. Face orientation and closest-point checks use the same geometry and
probe rules. Set `RESECTIONLAB_REFERENCE_PATHS=unshifted-operative-overlay,pial-edit-vertices`
to select the two original paths, separately or together.

Four warm, alternating pairs executed each 800 ms stroke on the same pinned inputs.
Median engine time fell from 1.77 to 1.35 s for the recorded local-wetting stroke and
from 1.76 to 1.37 s for hydrostatic fluid revision 2. Both strokes ran all 32 world
ticks with the same state ID at each tick. The local-wetting stroke advanced
0.59 simulated seconds per wall second. The audit matched the prepared geometry
and trust for all 164 pial face covers per stroke and every ordered entry in
21 reused operative overlays. The recorded local-wetting replay also matched
all 18 action IDs from the cut through Frazier withdrawal. In the separate
local-wetting profile, inclusive occupancy time fell from 751 to 272 ms and
prepared face witness time from 265 to 81 ms.
Source and binary checksums, per-tick IDs and the replay driver are in
`qc/engine-continuation-20261203/active-contact-throughput/production-reuse/` on the owner drive.

The closest-point query still evaluates the complete ordered cover. When it finds
a physical hit, only touching faces can add owners, so the edit and orientation
checks run on those faces. A query without a physical hit still considers all faces
for inside and outside witnesses. Set `RESECTIONLAB_REFERENCE_PATHS=pial-deferred-trust`
to evaluate face trust before the distance query.

Four warm alternating pairs against `ef9624ed` reduced the same strokes from 1.33
to 1.20 s and from 1.35 to 1.26 s, respectively. The audit matched the full
distances and closest points at 540 originating calls per stroke, including
156 edited physical covers and 44 covers without physical hits. The audited
trust rows fell from 305,943 to 33,667 per stroke. The recorded strokes supplied
no protected contact IDs. An additional 20 actual physical probes per law
reproduced the same results with a source contact marked protected, across ten
reference configurations. Every world-tick ID and all 18 replay action IDs
through withdrawal matched. The source, timing pairs, and leaf audit are in
`qc/engine-continuation-20261203/active-contact-throughput/deferred-pial-qualification/`
on the owner drive.

The Hex8 tick also reuses the checked cut-edge ledger and selects nonzero
history and displacement rows in array order before writing the existing
state fields. Four rotated four-arm runs on `ef9624ed` measured the two
changes together at 1.32 → 1.26 s for the local-wetting stroke and
1.32 → 1.28 s for hydrostatic revision 2. Each combined run was faster
than its matched reference. Individual changes had mixed timing on the
hydrostatic stroke. Both individual selectors and the combined path
reproduced all 32 tick IDs on each law, and the combined path reproduced
the 18 local-wetting actions through withdrawal. The comparisons used the
preceding pial implementation. These differences cannot be added to the
deferred-trust timings above. Use `hex-cut-edges` and `hex-sparse-publication`
in `RESECTIONLAB_REFERENCE_PATHS` to restore the original operations.
`active-contact-throughput/hex-publication/` in the same archive contains
the four-arm timings, source hashes and replay driver.

The Hex8 admissibility check uses a Frobenius bound on the displacement gradient
to certify batches safely inside the original volume and strain limits. It leaves
a numerical margin to each limit and uses the original determinant and singular
value tests whenever the bound is inconclusive. Both successful paths continue
through the obstacle check. Set `RESECTIONLAB_REFERENCE_PATHS=hex-admissible-strain` to use
the original numerical checks throughout.

On `a45be4fb`, the 26 admissibility checks in each registered stroke took about
63 ms under the original path and 13 ms with the bound. Four warm alternating
pairs measured whole-engine medians of 1.20 to 1.10 s for local wetting and 1.22
to 1.14 s for hydrostatic revision 2. The guard profile isolates about 51 ms of
savings per stroke. Both strokes reproduced all 32 tick IDs. The 18-action
local-wetting replay matched all 364 ticks, all 269 guard decisions, and every
obstacle query. It certified 253 batches and used the original numerical checks
for all 16 loaded-grip batches. The replay and boundary tests are in
`active-contact-throughput/hex-admissibility/certificate/` in the same archive.

The 0.8-second local-wetting stroke checked 352 ordered shaft segments. Only
one inserted segment per tick had pial or cut-wall candidates. The first
withdrawn segment prepared geometry also needed by that inserted segment.
A separate conservative screening prototype returned the same 352 results
and skipped zero queries. Median shaft time went from 241 to 249 ms. The
per-segment receipt is in `active-contact-throughput/shaft-query-study/by-segment.json`.

#### Native flat-tip contact and the revision 2 engine step, December 3

Configuration: stepping revision 2 at 40 Hz, removal field revision 2 (flat
tip, `pia-clipped-v1`), tissue mechanics revision 3, registered CTRL_1277
scene. Headless, engine step only (no view build): 20 CUSA quanta of 0.1 s
(12-notch receipt, 80 world ticks) and the 7-quantum Frazier grip receipt
(28 ticks). One run per arm through `scripts/dev_job.py`. "Before" selects
`RESECTIONLAB_REFERENCE_PATHS=flat-tip-native,cut-owner-patch-memo,material-contact-batch,flat-tip-patch-set`.

Where a CUSA quantum went before (mean ms per quantum; spans nest):

| Stage | ms |
| --- | ---: |
| World ticks (4 per quantum) | 48.2 |
| of which Hex8 tick (mechanics revision 3) | 22.1 |
| of which shaft recheck | 9.1 |
| Keyed and shifted occupancy (`surgical_brain_shift` overlay reuse checks) | 18.3 |
| State id | 14.6 |
| `touched` chain (flat-tip gather, cut-owner query, material and lumen refinement) | 13.3 |
| Metrics | 4.9 |

With any one stage at zero the quantum mean (about 100 ms) would fall by that
row: occupancy to about 82 ms, Hex8 to about 78 ms, state id to about 85 ms.
No single stage brings the p95 under 60 ms.

| Arm | Quantum median / p95 / max (ms) | Tick median / p95 / max (ms) | Ticks per wall s | Sim / wall | Peak RSS | Fork |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| CUSA, before | 89.8 / 148.3 / 171.3 | 12.0 / 21.3 / 48.3 | 40.0 | 1.00 | 1053 MB | 1.6 ms |
| CUSA, after | 82.0 / 125.6 / 127.6 | 11.1 / 17.5 / 36.3 | 45.8 | 1.15 | 1062 MB | 1.4 ms |
| Frazier grip, before | 177.2 / 187.1 / 187.5 | 12.1 / 13.5 / 35.7 | 22.2 | 0.56 | 1074 MB | 2.5 ms |
| Frazier grip, after | 186.7 / 195.7 / 195.7 | 12.1 / 13.1 / 33.0 | 21.5 | 0.54 | 1134 MB | 2.1 ms |

The CUSA engine step holds 30 ticks/s and 1× at the 0.1 s quantum in median
and in total, but its p95 quantum (126 ms) is still above 100 ms. The Frazier
grip does not reach either target; its difference is run-to-run noise, since
the grip uses none of the changed paths. Its quantum is dominated by the
registered pial transport (`surgical_pial_boundary._single_transport`, 56 ms
per quantum) and the Hex8 tick.

Exactness: state ids after every quantum and every inner substep and world
tick were equal between the two selections (CUSA 20 quanta and 110 inner ids;
Frazier 10 prefix ids, 7 quanta and 35 inner ids). The recorded oracle runs
`A` (120 actions from source), `B` (1184, 15 actions) and `D` (1513, 15
actions) of `scripts/engine_segment_bench.py` exited 0 with the kernels
selected, and the 13 state ids of the removal field revision 2 acceptance
script equal those of its first run.

Still Python: Hex8 (mechanics), the shifted-occupancy reuse checks, state id
and metrics, pial transport, and the assembly of `gather`. The next lever for
CUSA is the occupancy overlay reuse check, which walks label and body maps to
prove the overlay unchanged; immutable mappings would make it an identity
test. For the grip it is the pial transport. Code and build are in the
[C++ acceleration record](../cpp-acceleration.md#native-flat-tip-contact-of-removal-field-revision-2-_contact_cpp-december-3).

#### Memory during a registered CUSA hold

The sidecar used to retain every committed engine object until the operator released the control.
A streamed view delta only needs the last displayed ancestor and the current endpoint. A replay
of the compact registered gesture at action 274 exercised the same 20 accepted states and the
same 15 displayed states under both implementations. The maximum number of engine objects
retained by the lineage fell from 20 to two. In fresh processes using identical pinned source
and native binaries, peak sidecar RSS fell from 1,471 to 1,327 MiB. This measures process memory
on the recorded gesture. The Mac's swap use depends on the rest of its workload.

Set `RESECTIONLAB_REFERENCE_PATHS=live-view-lineage` to retain the complete historical chain.
Compiled module identities, source, inputs, per-quantum counts and receipts are archived under
`qc/engine-continuation-20261203/live-view-lineage/` on the [owner drive](../local-storage-ledger.md).

#### Direct viewport input on the registered compact case (December 3)

The 1050 × 720 production window resumed registered CTRL_1277 boundary 275
with the 40 Hz world clock, local Hex8 mechanics, source-pial contact,
sub-cell removal, cut-boundary transport and hydrostatic fluid revision 2.
After neutral axial retraction to boundary 279, two trusted Chromium input
gestures moved 18 CSS pixels across the operative field in opposite directions.
Each changed the accepted tip by 0.352 mm. A press and release at distinct
positions, without an intermediate move, also changed the accepted tip by
0.352 mm in one action. The optical camera matched throughout. Injecting an
intermediate move reporting zero pressed buttons recorded no input or action.
The fastest regrab produced a lost-capture event and stopped after the first
accepted move. The separate renderer test used a delayed terminal display and
verified that an independent queued reverse rebases on the accepted pose when
capture persists, and that Escape, a changed hand or an expired request
discards it.

A separate native computer-use run opened the local-wetting case at action 275 on build
`9f435ea2`. Two primary drags in the operative field and one on the pad moved the cursor
but left the physical tip stationary. The app received a primary down, displaced moves
reporting zero held buttons, then an up at the new position. The three gestures produced
no steering intent. The same operator then reversed with the arrow keys, advanced with
the wheel, applied the stationary CUSA, withdrew and selected irrigation.

| Native input | Physical result | Input to first accepted / matching GPU display |
| --- | --- | --- |
| Right arrow | 1.042 mm lateral travel | 212 / 561 ms |
| Left arrow | 1.583 mm in the opposite direction | 94 / 204 ms |
| Wheel | 0.250 mm axial travel | 76 / 146 ms |
| Space held at the new pose | 11 apply quanta, zero tissue removed | 89 / 165 ms |
| Checked withdrawal | 50.0 mm to the exterior | 601 / 648 ms |
| Select irrigation | Right hand accepted the new instrument at action 296 | 374 / 413 ms |

An earlier Space press ended while the preceding arrow gesture was still draining and
produced zero apply actions. Injury totals and the source case file stayed unchanged.
The synchronized native events, engine actions and GPU receipts are under
`qc/engine-continuation-20261203/live-native-candidate/latest-native-compact-275-296/`
on the [owner drive](../local-storage-ledger.md).

The [native drag retest and Frazier measurements](04-registered-cusa-after-source-covered-mesh-omissi.md#native-drag-completion-and-the-oblique-frazier-view-december-3) cover the corrected controls on this checkpoint.

#### Live state stream (December 3)

A live loop started with `stateStream: true` publishes on a second, binary pipe. The sidecar's fd 3 is opened with `--stream-fd 3`, and the code is in `src/resectionlab/surgical_state_stream.py` and `desktop/src/surgical-state-stream.ts`. Stdout keeps the JSON protocol for requests and terminal results. The desktop requests the stream whenever the main process opened the pipe; `RESSECTIONLAB_STATE_STREAM=0` restores the JSON live path, which stays the reference.

- **POSE** (88 bytes plus 112 per slot): sent at once for every committed quantum, refusals included. It carries the state id, the slot poses bit for bit, status, operation, an operator-observable outcome class and wall-clock stamps. The renderer receives it as the `surgical-accepted-pose` DOM event, before any React state change.
- **FIELD**: one shown state, as a view delta against the newest acknowledged token. Pial rows, `removed`, `moved`, `deformation` and removal-field rows travel as typed sections; the rest is the residual view-delta JSON. Only one FIELD frame is unacknowledged at a time, and states in between are coalesced. With the stream there is no 0.2 s display interval.
- A writer thread encodes and writes frames, and never reads the engine.
- A shared-memory ring would need a native Node addon, so it was not built. A pipe write takes 0.2 ms median and 12 ms p95 for FIELD frames.

Headless arms on the real head, 20 CUSA quanta of 0.1 s from the recorded receipt, two repeats each, plus the Frazier grip receipt (7 quanta). Both arms use one build; "JSON" runs the same code without `stateStream`:

| Arm | Bytes per shown state, median (p95) | Simulation-thread publish per state | Engine step, median (p95) | Ticks per wall second | Sim / wall |
| --- | --- | --- | --- | --- | --- |
| CUSA, JSON | 267 kB (5.72 MB) | 58–70 ms | 137–142 (248–264) ms | 19.3–20.0 | 0.48–0.50 |
| CUSA, stream | 192 kB FIELD (4.46 MB) + 352 B POSE | 58–60 ms | 152–155 (267–306) ms | 18.8–19.2 | 0.47–0.48 |
| Grip, JSON | 271 kB (279 kB) | 57–59 ms | 282–304 (349–362) ms | 13.1–13.9 | 0.33–0.35 |
| Grip, stream | 195 kB FIELD (3.85 MB) + 352 B POSE | 52–62 ms | 288–293 (347–366) ms | 13.3 | 0.33 |

Pacing to real time did not change the CUSA result. The JSON arms were 19.1–19.8 ticks/s and the stream arms 18.0–18.5 ticks/s.

The stream cuts bytes by about 28 %. It also delivers the accepted pose 50–150 ms sooner than the shown state, because a POSE frame needs no view build. Throughput does not change. View building (`publish.build_view`, 46 ms median) still runs on the simulation thread: native code barely releases the GIL, and scene memos are shared with the engine, so a threaded build would race them. Engine stepping is 70 % of wall time, so the 30 ticks/s and 1× targets are not reachable by publication changes alone. The FIELD encode (20 ms median, mostly the residual JSON) runs on the writer thread but still holds the GIL.

Exactness:
- Real-head grip, decoded at emission and merged by the ordinary view-delta rules: 7 of 7 FIELD frames equal `engine.view` with display fields.
- `tests/test_surgical_state_stream.py` checks the same on generated cases: a CUSA cut with removal and settling under three random acknowledgement-skip patterns, and a grip, draw and release.
- A Python-encoded golden fixture is decoded by the TypeScript decoder and merged through `SurgicalViewDeltaStore`.

The stream changes no engine code path.

**In the hidden app.** This used the render-loop owner's harness: `verify-live-practice --trials 30`, 30 phase-randomised, non-feedback-paced inputs per condition, on the registered CUSA standoff and on Frazier pre-grip 285. Stepping was revision 2 at 40 Hz, with the removal field on, at build `cb5fe006` plus other owners' uncommitted tree. In the "stream" arms each quantum is 0.1 s. In the "tick" arms, `RESSECTIONLAB_LIVE_QUANTUM_S=0.025` makes each quantum one world tick, so the intent is sampled every tick and each tick is one recorded action with its own POSE frame. Input-to-visible is the trusted input to the GPU fence of the first frame drawing the matching accepted pose, median / p95 in ms; the in-table counts are measured inputs out of all inputs.

| Condition | Ticks/s | Sim/wall | States/s | Press | Reversal | Activation | Release | Geometry change |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CUSA 0.1 s, 1440 × 900 | 13.4 | 0.34 | 2.9 | 480 / 690 | 470 / 648 (22/30) | 311 / 585 | 212 / 328 | 917 / 2003 (19/30) |
| CUSA 0.1 s, 1050 × 720 | 13.2 | 0.33 | 2.9 | 492 / 806 | 480 / 684 (23/30) | 292 / 634 | 201 / 309 | 855 / 1084 (15/30) |
| CUSA tick, 1440 × 900 | 7.2 | 0.18 | 3.9 | 260 / 429 | 391 / 618 (29/30) | 212 / 294 | 162 / 240 | 756 / 2078 (17/30) |
| CUSA tick, 1050 × 720 | 6.8 | 0.17 | 3.6 | 335 / 453 | 402 / 592 (26/30) | 238 / 300 | 179 / 269 | 746 / 2112 (25/30) |
| Grip 0.1 s, 1440 × 900 | 17.5 | 0.44 | 3.0 | 532 / 810 | 273 / 639 (11/30) | 260 / 506 | 124 / 156 | – |
| Grip 0.1 s, 1050 × 720 | 16.8 | 0.42 | 3.0 | 402 / 803 | 287 / 526 (12/30) | 346 / 454 | 96 / 260 | – |
| Grip tick, 1440 × 900 | 4.3 | 0.11 | 3.7 | 451 / 551 | 420 / 553 (27/30) | 292 / 356 | 192 / 320 | – |
| Grip tick, 1050 × 720 | 4.3 | 0.11 | 3.6 | 414 / 571 | 405 / 544 (25/30) | 294 / 341 | 187 / 315 | – |

The renderer ran at 71–89 fps, with receipt-to-shown of 50–69 ms p95.

None of the three gates is met: at least 30 updates/s, at least 1× real time, and input-to-visible p95 under 100 ms. One-tick quanta lower the CUSA press and activation p95 by about 40 % but halve the tick rate. A grip tick also pays the neutral-release probe each tick.

The headless profile of 80 one-tick CUSA actions, with profiler overhead, splits the cost per tick:

| Part | Time per tick |
| --- | --- |
| Engine step | 85 ms |
| — contact refinement in `touched` | 38 ms |
| — world tick | 31 ms |
| — shaft plan | 13 ms |
| Scene metadata proofs (four per tick, about 2.7 ms each) | 10.6 ms |
| State id | 5 ms |
| Bridge request setup | 5 ms |
| View build and view delta, for each shown state (`engine.view` 47 ms) | 66 ms |

The view build runs on the simulation thread between ticks. An input that arrives during it waits for it, then for one tick step, before its POSE frame can leave. Meeting 30 ticks/s needs three things:
- a tick of about 25 ms or less, which is native contact work;
- metadata proofs, state id and request setup proved once per held control or made incremental;
- the view build moved out of the simulating process, or replaced by dirty-region fields produced by the tick itself. The GIL rules out a thread for this.

#### Frozen complete episode ticks

Run `scripts/live_tick_profile.py` on a saved, registered checkpoint with the inserted right CUSA at the working
site. The example uses the existing CTRL_1277 checkpoint. The profiler preserves its action prefix, records the
withdrawal and integrated declarations, and explicitly upgrades the clock to stepping revision 3.

```sh
P=.venv/bin/python
A=testcases/outputs/engine-continuation-20261203/render-loop/inputs/registered/transport-cusa-standoff.ressectionlab
O=testcases/outputs/patient-to-surgery-20261212/a1
$P scripts/dev_job.py lease
$P scripts/dev_job.py run --name episode-late-wall --kind replay --wait -- \
  $P scripts/live_tick_profile.py "$A" --scenario late --mode wall --out "$O/late-wall.json"
```

The unpaced desktop `EpisodeRunner` drives its real `EpisodeLoop`, installs each committed fork through the
bridge, and encodes the stream with deterministic immediate field acknowledgements. Complete tick time includes
the input mailbox work for that tick, loop execution, synchronous publication and in-tick commit installation.
The runner's wall total also includes the stop flush and outstanding publication work. The profile uses an
embedded checkpoint and an in-process sink. Verified-cache capture, browser rendering, pipe backpressure and
input-to-visible latency require their own measurements.

Use `--mode stages` for named Python stage timings and `--mode coverage` for native crossings and native time
on the writer thread. Compare complete-tick performance with interleaved `--mode wall` receipts. Stage summaries
include zero for ticks in which a stage did not run, and the exclusive columns avoid counting child stages twice.
The coverage payload sizes are a lower bound from the first argument. Process RSS covers the Python runner and
its threads. The receipt includes the package and configuration digests, source and binary hashes, effective
declarations, phase goals, prepared commit actions and the observed commit ids.

`--compare RECEIPT` checks the same controls and stops at the first changed commit boundary. Each run also replays
its recorded actions from the post-setup fork unless `--no-replay` is set. Use `--export-package PATH` to write
the endpoint and its per-commit receipt for `engine_segment_bench.py --from checkpoint` using the original package.
The `helper` and `loaded` scenarios attempt a second-hand hold. A loaded result requires both retained purchase
and a nonzero solver iteration count during the hold. `wet` adds irrigation without aspiration, a settling interval,
and aspiration without irrigation on the integrated fluid law. The receipt marks unsupported scenarios, records
refusals, and requires observed deposit, aspiration and redistribution before counting the wet workload as exercised.
The episode command exits 2 for an unsupported scenario and 1 for a failed run or comparison.

For the app's own workload, set `RESECTIONLAB_EPISODE_CONTROL_TRACE=1` on the
[hidden verifier](07-persistent-episodes-in-rehearse.md#hidden-verification). The terminal summary retains goal and
cancel payloads, save boundaries, the last completed tick and each installed
commit ID. The revision of a command is the number of ticks already completed
when the sidecar takes it from the mailbox. This retains superseded inputs and
the order of commands that arrived between the same two ticks.

Pass the original episode start package and the verifier's `live.json` to
`scripts/live_tick_profile.py PACKAGE --recorded LIVE.json --mode stages --out PROFILE.json`.
The driver also accepts the extracted `controlTrace` object. Admission checks
the package checkpoint against the recorded start. The unpaced run admits
both hands' goals through the episode runner, preserves save-triggered commit
boundaries and compares each installed ID with the app. A second replay
checks those IDs from the recorded engine actions. The trace carries the
controls and commit boundaries. The profiler supplies immediate FIELD
acknowledgements and omits save file I/O. Add `--tick-ids` for a separate
per-tick identity pass. The receipt includes the count and share over 25 ms,
their tick classes and ranked exclusive stage times. It also lists the
classes at and above p95 and the ten slowest ticks. A recorded workload uses
the declarations in its embedded start checkpoint. Its comparison remains
valid after changes to the configuration used to prepare future starts. With
`RESECTIONLAB_EPISODE_PUBLICATION_PROFILE=1`, the app's per-tick `workMs`
includes the mailbox, synchronous preparation, loop execution, publication
and goal replies. It excludes deliberate pacing waits and the terminal flush.

##### Three recorded app workloads (December 12)

The hidden app captures requested 60 seconds with frame recording disabled.
The capture export used base `c37d60a9` with the control receipt and tick
instrumentation. The immutable `before-*/live.json` receipts are under
`qc/patient-to-surgery-20261212/a6/` on the project drive. Use the original
start packages and the corresponding receipt together.

| Workload | Start package, under `testcases/outputs/patient-to-surgery-20261212/` | Accepted ticks | Mailbox commands | App commit IDs |
| --- | --- | ---: | ---: | ---: |
| Late CTRL_1277 | `fixtures/desk/ctrl1277-episode-saved.ressectionlab` | 2,544 | 1,068 | 195 |
| CTRL_1686 | `fixtures/desk/ctrl1686-episode-saved.ressectionlab` | 2,687 | 1,110 | 199 |
| PTNT_9458 lateral corridor 2 | `b5/corridor-2/start-final/cusa-standoff.ressectionlab` | 855 | 643 | 117 |

CTRL_1686 missed the final deactivation fence. Corridor 2 captured the return
input and its `DISPLACEMENT_COLLISION` refusal under the original recorded
declaration. The opt-in shift membership revision was absent on all three.

The rankings below use the instrumented baseline pass. Each stage value is
the mean exclusive milliseconds across all ticks over 25 ms in that trace.
The p95 classes count the main contributors in the upper 5% of all ticks.

| Workload | Ticks over 25 ms | Leading exclusive stages, ms per slow tick | Main p95 classes | Maximum tick | Load average (1/5/15 min) |
| --- | ---: | --- | --- | --- | --- |
| CTRL_1277 | 624 (24.5%) | Hex8 build 7.31, polytope build 6.67, material plan 3.15, keyed occupancy 2.89, instrument clock 2.70, material owner patch 2.50, cut transport 2.41, state copy 2.37 | Right apply 81, carving 15, left move 10 | Left move 355 ms, including 274 ms in cold pial nearest points | 4.34/3.75/3.45 |
| CTRL_1686 | 399 (14.8%) | World tick 5.26, rest-ledger digest 4.81, keyed occupancy 4.55, state copy 3.83, state identity 3.59, contact `touched` 3.50, pial nearest points 2.49 | Idle 52, carving 21, right apply 20, left move 20 | Right deactivation 643 ms, including 502 ms in keyed occupancy | 2.90/3.34/3.34 |
| PTNT_9458 | 576 (67.4%) | Exterior pia 17.59, pial nearest points 8.60, fluid flood 7.40, contact `touched` 7.28, keyed occupancy 6.27, Hex8 build 5.57, Hex8 factor 4.29 | Right move 25, idle 5, carving 4 | Right move 1,807 ms, including 1,548 ms in cold pial nearest points | 3.82/3.63/3.44 |

The paired hidden app run at `3484aa3e` used the same viewport and start as
each baseline. Backlog is reported as maximum / terminal owed ticks. Tick
quantiles include mailbox handling and synchronous commit and publication.
Response quantiles use the first physical effect on a completed frame for
each matched input.

| Workload | Ticks/s | Backlog max/end | Tick p50/p95/max, ms | Response p50/p95, ms | Matched/inputs |
| --- | ---: | ---: | ---: | ---: | ---: |
| CTRL_1277, 1440 × 900 | 37.18 → 39.06 | 244/189 → 223/59 | 18.87/68.47/440.31 → 15.15/64.04/223.38 | 106.4/196.3 → 100.4/202.5 | 93/181 → 93/181 |
| PTNT_9458 corridor 2, 1050 × 720 | 12.26 → 17.10 | 1,994/1,926 → 1,663/1,467 | 77.16/213.24/2,000.48 → 36.44/176.70/477.75 | 326.2/585.1 → 299.1/1,052.2 | 33/124 → 33/124 |

Load average (1/5/15 min, start → finish) for CTRL_1277 was
2.56/2.92/3.15 → 3.19/3.09/3.19 before and
3.44/3.17/3.27 → 3.18/3.16/3.26 after. For corridor 2 it was
4.94/3.59/3.37 → 4.63/3.80/3.46 before and
3.43/3.21/3.27 → 4.07/3.50/3.38 after. Both after runs failed the 40 ticks/s
and 100 ms p95 gates. CTRL_1277 missed the final deactivation fence. The
patient left withdrawal became visible, while the return and two left-hand
traverse checks were still missing. The patient after run's p95 carve
response spent 111.5 ms in the consuming tick, 577.2 ms from effect to FIELD
publication, and 288.6 ms from FIELD readiness to frame start. The slowest
matched response was a withdrawal with 12.90 seconds from consumption to
the recorded effect. The faster engine ticks therefore did not lower the
app's response p95 on this paired run.

The stock sidecar and the profiler hold a scene metadata proof across trusted ticks. They revalidate at least every
40 ticks, before committing, on both sides of exchanges, and across saves and foreign hooks. Source binding and
array checks still run at each engine check. A source change aborts the episode with the last installed commit
available for revalidation. The rest test still uses the same model fields, tolerances and ledger digest. The
snapshot uses the engine's exact copier. The vessel provider builds the current capsule list once per block,
rejects boxes with a proven separating axis, and retains the original arithmetic and order for the remaining pairs.

Use the following independent `RESECTIONLAB_REFERENCE_PATHS` names for paired runs.

| Name | Reference path |
| --- | --- |
| `episode-scene-proof-per-tick` | Use the action-local proof on every episode tick. |
| `rest-snapshot-deepcopy` | Use `deepcopy` for each rest model. |
| `vessel-contacts-all-capsules` | Build and test the full tool capsule list for each rod. |
| `episode-ledger-digest` | Re-encode append-only ledger entries for each rest digest and commit. |

The trusted episode writer owns a canonical ledger byte cache between its
ticks. A foreign callback or the end of the ownership scope discards the
cached entries. The original per-call digest remains available. On CTRL_1686,
the trial reduced the exclusive rest digest from 2.51 to 0.76 ms per tick
and idle tick p95 from 36.44 to 25.47 ms. Complete-tick p95 was 29.23 ms,
against 37.74 ms on the baseline. Start loads were 2.90 and 2.92 (1 minute).
That trial matched the app's 199 commit IDs and all 199 replay IDs.

##### Hex8 model keys during recorded steering

The CTRL_1277 app trace has 2,544 completed world ticks and 195 installed
commits. Its first stage pass ranked Hex8 model construction highest among
ticks above 25 ms (7.31 ms mean exclusive), followed by material polytope
construction (6.67 ms). The reader called the builder about 25 times per
`right:apply` tick even when the model stayed current.

The memo checks the patch, hosts, removed list, cut edges, rigid and carried
cells, detached fragments, canonical material-law key and the typed carve
store's stamp before reconstructing the model key. Legacy mask dictionaries
take the full key path. `hex-build-inputs` selects that path for both
representations. The Hex8 model and solver use the same inputs.

In stage mode, complete tick p50/p95/max changed from 18.18/61.91/355.23 ms
to 15.55/56.19/341.07 ms. Hex8 build cost across all ticks fell from 4.10
to 1.33 ms per tick exclusive. The fraction over 25 ms fell from 24.5%
to 23.1%. The two 1-minute load averages at profile start were 4.34 and
3.26. Both passes matched the app's 195 commit IDs. The steering and
carving gate remains open.

##### Material and fluid geometry on recorded sessions

Two later corridor 2 trials kept the same fluid-law arithmetic and matched
all 117 app commit IDs. When a native flood rebuilds and its previous trace
has a large sparse bounding box, it now warms the inspected cells and
their neighbouring indices. The original per-cell miss handler remains
the authority for any cell outside the warm set. `fluid-container-prefill-sparse`
selects the original bounding-box warmup. In stage mode, exclusive flood
cost averaged 3.98 → 2.53 ms over the full trace and complete tick p95 went
from 173.38 to 172.21 ms. The 1-minute start loads were 2.75 and 3.58.

`fluid-container-pia-adjacency` selects a separate occupancy query for each
clipped candidate. The batch path reads all valid faces at once, then
preserves the candidate order when building partial entries. With only
that fluid change enabled over the pial-kernel pass, the exterior pia
stage averaged 10.58 → 4.45 ms exclusive and complete tick p95 was
164.24 ms at a 3.07 start load. That trial matched the 117 ordinary replay
IDs as well. The fluid booking was identical, including zero conservation
violations over the 853 checked wet ticks.

On CTRL_1277 the native cube cache now maps an integral lattice vertex once
within a gather when several remapped cubes share it. The reference remains
selectable with `material-cube-corner-reuse`. Against the Hex8 pass, the
`right:apply` p95 fell from 79.29 to 75.20 ms and material polytope time in
that class fell from 12.08 to 11.38 ms per tick inclusive. Complete-tick p95
fell from 56.19 to 54.48 ms. The 1-minute load averages were 3.26 and 3.47.
Both runs matched all 195 app commits.

PTNT_9458 corridor 2 recorded 855 ticks and 117 commits. In its initial stage
pass, the 576 ticks above 25 ms spent a mean 17.59 ms exclusive extending
the fluid container at the pia, 8.60 ms in pial nearest-point work and
7.40 ms in flood work. Reusing positive and negative exterior answers
(`fluid-container-pia-noop`) reduced exterior extension from 11.85 to
10.60 ms per tick across the full session. The same pass includes the
Hex8 model-key memo. Complete-tick p95 changed from 189.94 to 174.24 ms
at 1-minute loads of 3.82 and 3.57.

The existing world extension evaluates closest points in the original
triangle-region order. The pial and label tables use that kernel after a
bit-exact comparison on each of the supported batch sizes. With the fluid
change already active, nearest-point time fell from 5.86 to 0.75 ms per
tick exclusive and the maximum complete tick fell from 1,878.75 to
789.49 ms. P95 was 173.38 ms at a 1-minute load of 2.75. Both patient
candidates reproduced all 117 app commit IDs and the fluid ledger.
`pial-closest-points` selects NumPy.

##### Material gather and the episode tail (December 12)

The frozen late and wet profiles declare `pia-clipped-v1` with the revision-3 tube. The native polytope
builder serves `pia-clipped-v3`. The frozen late profile recorded zero calls to that builder.

In a locked run on CTRL_1277 with the original gather, all 77 commit IDs matched the frozen receipt.
Over its 79 late-carve ticks, `gather` ran 5.9 times per tick and took 36.7 ms inclusive at the median.
The dominant part was `CutBoundaryTransport.points_ras` at 17.9 ms. The gather itself accounted for
5.8 ms exclusive. Raster sample construction and conversion to RAS accounted for 1.4 and 2.0 ms.
`_Table.info` took 1.1 ms and mask unpacking took 0.19 ms. The measured output buffers from
`samples`, `to_ras`, `points_ras`, `info`, mask unpacking and occupancy lookups totalled
8.75 MiB per late-carve tick. Those allocations give a lower bound on array traffic.
Outside gathers, the two swept-region calls took 5.8 ms exclusive, the contact-limited pose took
1.7 ms exclusive, and the physical-substep body took 4.2 ms exclusive. These timings exclude
their separately measured child calls.

The slowest tick was the first setup tick at 1,986 ms. Of that, 1,889 ms populated initial
material rows through `_Table.info` during publication. Of the 178 slowest ticks, 80 were idle,
22 late carve, 22 approach, 16 late stationary, 13 stationary, 13 late idle, 10 initial
carve and 2 setup. `FieldPublisher.sample` was the largest exclusive stage in 134 of these
ticks, followed by `points_ras` in 20 and graph copying in 12.

During translation, the flat tube tests the wider swept cover. The first gather warmed the pial
table and its returned geometry was discarded. The optimized path keeps the original mask and
pial batch order and skips the unused coordinate transforms and sample arrays for stock
transports. `RESECTIONLAB_REFERENCE_PATHS=cusa-unused-tube-gather` retains the full gather.

The stage and coverage reports include per-stage call counts and selected material
array sizes. The output sizes cover raster, pial and transport arrays. They exclude
intermediate NumPy scratch. The native store separately counts bytes copied into
forked columns and written rows, and the size of the typed gather outputs. The
crossing payload reports the first argument size, including arrays shared without
copying. Native share and crossings come from the instrumented writer thread.

The fused path matched 85 recorded positions on CTRL_1277, all six CTRL_1686
witness positions and 160 legacy live quantum IDs. At CTRL_1277 position 359,
the native and dict stores produced the same 800,431 ordered snapshot bytes and
36 verified-cache parts and descriptors at a fixed fingerprint. Fresh processes
opened the saved package through its checkpoint using each representation.
Both matched the warm continuation's next-action ID.

The first fused runs exposed a copy regression in idle and in approach. The
native graph copier rejected the new field type and sent the surrounding state
through the Python copy. Across two repetitions per arm, late-carve p50
fell from 54.1 to 45.7 ms and the complete late episode's p50 rose from
9.4 to 12.5 ms. Fork and rollback now put the typed field's fork in
the existing copy memo before the native call. An alias check exercises both
paths and confirms that the owned field and its aliases share one fork.
Select `material-copy-memo` to reproduce the earlier traversal.

The frozen late and wet episodes exercise contact and removal planning in the
existing cavity. The owned-store receipts count zero material-row writes and
zero fork column copies during both workloads. The
[archived deep carve](../native-core-plan.md#historical-comparisons-when-the-original-fixtures-are-available)
exercises the writers. Both representations matched all 54 archived IDs and
removed 125 sub-samples during 24 deepening commands. Across the 240 ticks in
those commands the native store copied 9,660 bytes of fork columns, wrote
12,600 row bytes and allocated 29,958,812 bytes of gather output. The native
polytope builder recorded zero mirror decodes.

In instrumented late-carve ticks after the memo change, median gather time was
51.1 → 34.0 ms. The largest remaining exclusive stages averaged 10.3 ms in
grouped transport, 8.4 ms in the surrounding gather, 8.2 ms in narrow-substep
processing, 7.2 ms in field publication and 5.9 ms in Hex8 build. The
selected Python arrays accounted for 9.05 → 2.59 MB of output per tick.
Publication was the largest exclusive stage in 163 of the 179 ticks in the
episode's upper five percent. These measurements use the coverage mode's
instrumentation overhead.

| Coverage workload | Project-extension share, before → after | Crossings per tick | First-argument bytes per tick | Selected Python array bytes per tick |
| --- | ---: | ---: | ---: | ---: |
| Late carve | 3.41% → 3.94% | 131.1 → 152.1 | 1,932 → 16,187 | 9,054,005 → 2,593,371 |
| Whole late | 5.80% → 5.94% | 142.7 → 174.2 | 177 → 888 | 454,296 → 155,340 |
| Whole wet | 6.07% → 6.22% | 155.6 → 190.2 | 236 → 968 | 469,041 → 162,777 |

The owned-store coverage runs allocated 21,124,545 bytes of typed gather
output in the late episode and 23,226,645 bytes in the wet episode. They
recorded zero fallbacks for the store, transport and native graph copy.
The original transport was selected explicitly on the reference arms.
Both optimized recordings replayed every commit with the same ID
(77 late and 86 wet).

With all three A1 reference switches enabled together, both representations
also matched the 77 late commits, 86 wet commits, 160 live quantum IDs, 85
CTRL_1277 archive positions and six CTRL_1686 witness positions.

Two interleaved wall repetitions per arm used identical source and binary
fingerprints. These are the medians of the two runs in each arm.

| Workload | Complete tick p50 / p95 / max, ms | Ticks/s | Start / end / peak RSS, MiB |
| --- | ---: | ---: | ---: |
| Late carve, 79 ticks | 53.99 / 117.54 / 119.17 → 40.62 / 99.67 / 100.18 | 16.58 → 21.26 | 1086.9 / 867.9 / 1244.1 → 1087.3 / 884.5 / 1165.9 |
| Whole late, 3,568 ticks | 9.39 / 62.30 / 2010.96 → 9.62 / 57.50 / 2014.90 | 56.53 → 59.47 | 1086.9 / 867.9 / 1244.1 → 1087.3 / 884.5 / 1165.9 |
| Whole wet, 3,814 ticks | 10.24 / 58.52 / 2027.56 → 10.45 / 58.59 / 2012.51 | 52.97 → 54.16 | 1079.3 / 963.7 / 1226.0 → 1086.1 / 955.0 / 1313.7 |

The late-carve median still exceeds the 25 ms budget. The two-second
tail starts in first-use pial table population. Periodic field publication
dominates the remaining slow ticks, so publication is the next part of unit 5.

##### Episode publication preparation and reader backpressure (December 12)

Set `RESECTIONLAB_EPISODE_PUBLICATION_PROFILE=1` on `live_tick_profile.py --scenario late|wet --mode wall`
or on the hidden episode harness. The receipt separates the synchronous writer phases, the derived JSON worker,
and the per-family wire bytes. Run under the shared job lock. The complete-tick stopwatch includes input,
physics, synchronous publication and commit installation. The separate `tickMs` in the app ends before publication.

| Family | Work and scheduling | Reference late / wet bytes |
| --- | --- | ---: |
| Hands | Pose, contact and input sequence are packed synchronously every accepted tick. The next pose after a commit also carries its canonical id. | 1,284,480 / 1,373,040 |
| Material wall | The starting band and packed rows are built before the loop. At the sampled interval, changed masks or front rows and band membership need rebuilding. Label-wall membership and carrier rows can use a detached snapshot on a lost cursor. A stop flushes the wall and its digest. | 1,176,392 / 1,176,392 |
| Pial band and moved raster | At the sampled interval the writer projects the current pial positions, packs stable rows and diffs against the acknowledged base. The raster recomputes only when the move sources differ. The projection's first read used to populate static rows for Hex8 owners. | 23,378,264 + 186,280 / 23,378,264 + 186,280 |
| Hex8 and removed cells | The writer checks local deformation and removed cells every tick. The full cut transport, including its owner map and corner displacements, is a periodic JSON worker field. The frozen episodes sent no separate deformation records. | 5,616 removed + 213,909 cut transport / same |
| Fluid and pools | The writer checks free-fluid rows every tick. Derived pools and body descriptions are sampled on the JSON worker; wet work exercises deposit, redistribution and aspiration. | 0 + 12,935 / 544,408 + 154,372 |
| Vessels | Bleeding, wounds and lumen are built on the JSON worker. Lumen samples at a 1.5 s simulated interval. | 2,830,963 / 2,835,458 |

These are one locked late and wet reference run. Binary counts include each family's section framing.
Derived JSON counts include the event object. They exclude the sidecar wrapper and can vary with worker scheduling.
Both carve groups averaged about 55 ms per periodic pial projection. Late carve emitted only 14,360 FIELD record
bytes across its 79 ticks. Whole field encoding and dispatch averaged 0.013 ms across the late episode, with an
11.4 ms maximum. The initial headless advance following the exchange spent 1,924 ms in pial projection and about
1,942 ms in publication. The complete tick reached 2,037 ms including the mailbox exchange. Bridge commit install
took 1.42 / 1.92 ms p50 / p95 over the reference late episode. Commit installation may also capture an authenticated
cache position when the bridge has an active cache writer. The timed frozen episode uses an in-memory installed branch.

The historical hidden app probe's 765 ms publication maximum fell in revisions 538–545, inside the left-hand
withdrawal's motion run. The 381 ms engine-side maximum fell in revisions 1558–1565 during active right-hand
steering. Both windows lie between commits. The older receipt stores one maximum per window. A separately
instrumented 45 s reference run located the same withdrawal class at revision 585 with 361 ms of publication,
including 346 ms of pial projection, 12 ms of moved-raster work and 2.6 ms of FIELD work. Its largest engine-side
tick was another left-hand move at revision 592, 238 ms with 0.04 ms publication and no commit. It did not reproduce
the historical 381 or 765 ms sample. The historical receipt cannot identify the exact engine stage of the 381 ms case.

Admission now warms the pial table and the fixed owner binding for the admitted patch before ticking. Binding reuse
compares the ordered Hex8 owners and removed cells against the scene-bound table. Current corner displacements still
drive each projection. The owned mask-wall publisher reads the store's per-source revisions and the wall journal,
including tombstones. It rebuilds changed packed rows and falls back to a full wall if lineage cannot be proven.
Binary readers can coalesce upcoming display samples and cumulative sends while an acknowledgement is outstanding.
The stop always samples the committed endpoint before sending END. [Episode stream contract](../episode-stream-contract.md#preparation-and-reader-backpressure)

The band can now build its exact voxel rows directly from the base projection and the current cut transport, without
materializing the full world-space contact surface. In the locked late runs the reference, prepared binding and direct
band paths averaged 54.9, 42.0 and 39.8 ms per late-carve pial sample. Whole-late publication p95 was 48.0, 42.2 and
38.8 ms. The final row overlay replaces the full sparse merge with writes into a stable vertex-to-band index. With
the prior grouped transport selected, publication p95 was 4.3 ms and the complete late-carve p95 was 47.5 ms.
The delayed-reader frame checks compare decoded wall rows, pial positions and cut transport against a fresh complete
view, including the forced terminal field. Each of eight generated stream configurations checked all 16 accepted
operations and decoded 12 FIELD frames. A separate overlay check preserves the row of an appended vertex and the
rest-position bits when the patch returns a vertex to rest. Saved-state resume and verified practice both returned
JSON with the expected state id and material field in the native and NumPy-backed bridge checks.

For unsplit CUSA transport on the stock half-cell lattice, the grouped gather now reuses exact Hex8 weights indexed
by local cell and sub-sample. The original affine product and corner contraction keep their ordering. The measured
exclusive grouped-transport time was 10.02 → 6.49 ms per late-carve tick. The discarded starting-pose gather can
warm only the scene table in the same source order. This saved 0.31 ms per tick in pial row preparation, with no
measured improvement in the complete-tick p95 of that arm. The annular sweep computes its endpoint rows directly
and omits the aperture projection on metal-only reads. Annular sweep time was 2.82 → 1.95 ms per late-carve tick,
and complete-tick p95 was 44.5 → 42.1 ms in that pair. The three paths have independent reference switches.

| Frozen workload | Complete tick p50 / p95 / max, ms | Ticks/s | Publication p50 / p95 / max, ms | Binary bytes/tick | Peak RSS, MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Late carve, 79 ticks | 40.55 / 97.57 / 124.58 → 35.08 / 42.06 / 65.35 | 21.41 → 27.45 | 0.043 / 56.95 / 60.23 → 0.043 / 4.70 / 23.66 | 542 → 542 | whole late process |
| Whole late, 3,568 ticks | 9.62 / 57.38 / 2,037.34 → 9.61 / 32.67 / 207.42 | 59.47 → 87.53 | 0.036 / 47.95 / 1,942.18 → 0.036 / 4.30 / 44.94 | 7,297 → 7,297 | 1,173 → 1,183 |
| Whole wet, 3,814 ticks | 10.49 / 58.57 / 2,016.57 → 10.49 / 33.61 / 237.37 | 54.09 → 76.27 | 0.040 / 48.20 / 1,941.46 → 0.039 / 4.36 / 69.22 | 7,038 → 7,039 | 1,220 → 1,191 |

The carved subset's bytes count POSE and typed sections. Whole-episode bytes also include FIELD framing. The
extra derived JSON averaged 871 bytes per late tick and 854 per wet tick in both arms. The initial prepared late
tick took 8 ms in pial projection. Preparation before pacing took about 4.0 s, from 2.2 s with the cold reference.
No owned wall cursor invalidations occurred in either headless workload. Late carve still exceeds 25 ms p95.

The 45 s hidden overlay run passed all 13 coverage checks. It reached 34.85 ticks/s with 258 ticks behind at the
end. The instrumented reference reached 34.25 ticks/s with 285 ticks behind. Publication p95 was 58.18 → 4.03 ms.
The renderer counted 19 of 1,712 and 26 of 1,724 stale-geometry frames, respectively, with maximum waits of
188 and 129 ms. The sidecar's wall data age p95 / max was 971 / 1,058 → 1,030 / 1,118 ticks. That age measures
time since the last changed wall data and continues to grow when rows are unchanged. The overlay run postponed
31 pial and moved samples and recorded 179 wall cursor reads with zero misses. A 1,038 ms publication outlier
on an active right-hand apply remained in the overlay run. A follow-up with pial stage timing recorded a 614 ms
left-hand move publication, including 534 ms in static pial rows for the changed Hex8 owner set. The prepared first
pial projection took 3.7 ms in that repeat. Preparation covers the admitted patch, and later owner sets can still
reach cold rows. The repeat reached 35.29 ticks/s with 253 ticks behind, and missed the fenced deactivation matches
for both cycles despite accepted deactivation events. These runs did not reach the 40 Hz sustained gate.

The locked replay matrix ran the stock paths, each of the nine new reference switches individually, the earlier
switches together, and all switches together. Each of the 12 selections matched 77 late and 86 wet episode commits
and their replays, 160 legacy quantum ids, 85 CTRL_1277 checkpoint positions, six CTRL_1686 witness positions and
54 archived deep-carve ids. Each also reproduced the 800,431-byte ordered snapshot and 36 verified-cache parts and
descriptors, then produced the same next state id after cold reopen. The stock late and wet runs recorded zero
owned-wall cursor misses or unavailable native material calls. Selecting the earlier gather reference intentionally
used its original path 2,024 times in the late run and 2,759 times in the wet run of the combined selection.

#### Live tick stage profile and the live transaction (December 10)

`scripts/live_tick_profile.py PACKAGE --out R.json [--config C.json] [--quanta N] [--seed S] [--compare OTHER.json]`
drives `LiveLoop` in-process on a saved package. It uses a seeded script of held controls (advance, hold and apply,
reverse, lateral sweep, apply, release), a real FIELD/POSE stream with acknowledgement and the live stage timers
(`rehearsal_timing.LIVE_STAGES`). The timers cost under 0.15 % of a quantum and write no state; timed and untimed
runs give the same ids. `--compare` exits 1 if any per-quantum state id differs. The sidecar's `--rehearsal-timing`
now also times `surgicalLiveLoop`.

After the first ordinary quantum of a held control the loop admits a `surgical_bridge.LiveTransaction`. Later quanta
check identity (case entry, frozen archive, cached engine, sole-writer state id, pending commit) and step with
`SurgicalEngine.step_detached`, which makes one state copy where fork and step made two. Outcome metrics are computed
when a state is shown or at the end of the loop. One scene-metadata scope spans the loop, and
`surgical_scene.metadata_checkpoint` gives each quantum and each shown state the proof an action's scope ends with,
so a scene edited during the loop still fails before the next state is published. Refusals, grips, full cases, study
replays, task domains and planar-blade scenes take the ordinary request.
`RESECTIONLAB_REFERENCE_PATHS=live-transaction,live-metadata-chain` selects the previous paths.

Measured on this Mac (M2 Pro, 16 GiB, other agents running) with 160 one-tick quanta, seed 1, from the registered
CTRL_1277 CUSA standoff checkpoint. "Integrated" declares Hex8 revision 4, embedded vessels, membranes and the
pia-clipped removal field on that state. All 160 per-quantum state ids are equal before and after and between the
new and the reference selection, and `engine_segment_bench` workloads B and D exit 0.

| Arm | Fixed overhead per quantum (ms) | Ticks per wall second | Quantum median / p95 (ms) |
| --- | ---: | ---: | ---: |
| Checkpoint laws, before | 17.14 | 7.12 | 73.8 / 107.4 |
| Checkpoint laws, after | 9.33 | 7.26 | 70.3 / 100.6 |
| Integrated, before | 13.03 | 4.70 | 68.9 / 97.1 |
| Integrated, after | 6.16 | 4.77 | 65.1 / 99.6 |

The fixed overhead that remains is the canonical state id (2.4–4.8 ms), one state copy (1.3–1.8 ms) and one metadata
proof per quantum and per shown state (1.35 ms each). The gate of 40 ticks per wall second is unmet and is set by
physics and view building, not by this overhead. Per world tick in the integrated arm, with the tissue at rest
(0 Newton iterations): the Hex8 revision 4 tick takes 47 ms, of which the membrane block is 26 ms and the coupling
assembly 11 ms; the narrow contact substep takes 35 ms on the quanta that have one and free flight 21 ms on the
others. A shown state costs 138 ms of view building on the tick thread (58 ms under the checkpoint laws). This arm
does not load the tissue, so it understates a late cut.

A later change of December 10 keeps the membrane, vessel and coupling-assembly results resident between ticks and
reuses them only when the exact bytes of their inputs are unchanged
([record](../surgical-physics-v2/03-one-material-boundary-and-one-transport-removal.md#resident-coupled-blocks-with-identical-results-december-10)). On this arm, reference
and new path run back to back under the same heavier machine load, the Hex8 revision 4 tick falls from 74.2 to
10.4 ms per tick with all 160 state ids equal.

Checks: `tests/test_surgical_live_transaction.py` (ids, history, timeline, shown replies and outcome key order
against the reference at quanta of 0.025 s and 0.05 s, skipped shown states, `step_detached` against fork and step,
a scene edit during the loop, proof counts) and `tests/test_live_tick_profile.py`.

#### Dirty-set view building and typed field records (December 10)

**Dirty-set view building.**

`surgical_view_delta.build_view` already omits a view field whose state reads (`DEPENDS`) did not change since the
acknowledged base. The registered pia (`sourcePialBoundaryV1`) and the pia-clipped material boundary
(`materialBoundaryV1`) had no entry and were rebuilt for every shown state (65 ms and 46 ms of the 151 ms build on the
integrated arm). They now declare their reads (`DIRTY_SET_FIELDS`) and `SurgicalEngine.view` skips their builders when
omitted. A full view is still built on open, reopen, resync or a request without a base.
Reference: `RESECTIONLAB_REFERENCE_PATHS=live-full-view` rebuilds both fields at every shown state.

**Typed field records (`resectionlab.field-records.v1`).**

A FIELD payload carries the JSON view delta (REPLY_JSON) and one RECORD section (code 32) per changed typed field.
Each record has a 32-byte little-endian header (`<HBBIIIIII4x`: field u16, op u8, dtype u8, width u32, rows u32,
revision u32, base u32, count u32, deleted u32) and raw little-endian rows; no JSON per element, so a native core can
write the same bytes.

| id | field | layout |
| --- | --- | --- |
| 1 | pial positions (`positionsByVertexLE`) | dense u32 × 4 |
| 2 | removed cells (strictly ascending lists only) | keyed i32, width 0 |
| 3 | moved pairs | dense i32 × 2 |
| 4 | deformation rows | keyed f64 × 3 |
| 5 | fluid cells | keyed f64 × 1 |

Ops: FULL (whole field), RANGES ((start, count) u32 pairs then their rows), KEYED (ascending i32 keys and rows, then
deleted keys), ABSENT (the held buffer no longer stands for the field). `revision` is the FIELD sequence that wrote
the record and `base` the revision it edits; a mismatched base is refused. A record falls back to FULL when more than
half of the rows changed.

Renderer (`desktop/src/surgical-state-stream.ts`, `FieldStreamDecoder`): persistent buffers per field, applied in
place by range or key (dense capacity grows by doubling), cleared on a full frame or an unknown base. Pial ranges with
an unchanged row count are also exposed as `viewDelta.pialPositionRanges`. `coalesceRecords` (and
`surgical_state_stream.coalesce`) merge records by the union of ranges or keys with the latest rows; applying the
coalesced record equals applying the records in order.

**Exactness.**

`tests/test_surgical_field_records.py`: at every published state, the client's previous view plus the JSON delta and
decoded records equals the full view built from scratch. Arms: the generated glioma case under the checkpoint laws
(injury, bleeding, navigation, brain shift, dissector press, CUSA cut, irrigation, withdrawal) published every action
and every third action; a registered pial coupon with the pia-clipped removal field and Hex8 revision 4 (carving,
deformation, withdrawal) every tick and every second tick; an embedded vessel under Hex8 revision 4 gripped and pulled
by a Frazier; and the `live-full-view` reference arm. Renderer: `desktop/tests/surgical-state-stream.test.mjs`
(in-place apply, random coalescing equals sequential apply, base mismatch refused). State ids: the 160-quantum
`scripts/live_tick_profile.py --compare` runs (see numbers).

**Numbers.**

160 one-tick quanta, seed 1, CUSA standoff checkpoint, every tick shown (same working tree; the reference arm is
`live-full-view`). State ids equal in all arms (160 and 60-quantum compares against the earlier runs).

| arm | ticks/wall s | view build ms median / mean | pial + boundary builds | FIELD bytes median / mean |
| --- | --- | --- | --- | --- |
| integrated, `live-full-view` | 6.01 | 136.6 / 142.2 | 160 + 160 | 91 444 / 145 743 |
| integrated, dirty set | 8.42 | 133.9 / 94.7 | 86 + 83 | 91 444 / 145 743 |
| checkpoint laws (as-is) | 7.29 | 60.9 / 68.4 | pial 142, no boundary | 183 808 / 240 250 |

The pia and boundary are rebuilt only when deformation, exposure, transport or removal changed (about half the ticks
of the held-control script). Publication is still far above 3 ms per tick: what remains every tick is the lumen
(13 ms, a flow-only change rebuilt whole), exposure (9 ms, depends on `slots`), observe, physics (4 ms) and metrics,
and `drillingV2.temperatureC` (77 kB of JSON per tick) is not yet a typed field.
