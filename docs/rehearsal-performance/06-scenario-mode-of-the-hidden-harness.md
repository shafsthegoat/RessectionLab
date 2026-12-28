# Rehearsal performance · Scenario mode of the hidden harness (December 10)

Part of [Rehearsal performance](../rehearsal-performance.md).

#### Scenario mode of the hidden harness (December 10)

```
electron desktop/electron/verify-live-practice.cjs SOURCE OUT --size 1440x900 --stepping r2-40 --scenario \
  --duration 60 [--configuration current|integrated] [--seed N] [--stills]
```

The scenario runs one scripted, unrecorded free-manipulation session from the resumed state. Every input goes
through the production controls (pose fields, Place, Move, Withdraw, Hold tissue, Release, Apply, Practice
instrument, Live manipulation with W/S, the arrows and Space). Targets come from the state shown at the start and
the seed (`desktop/electron/live-scenario.cjs`):

- Site A is the working instrument's accepted pose.
- Site B is 3 mm across its shaft, in a seeded direction.
- The retained hold is 2.5 mm the other way, using the case's retract (or grasp) instrument.
- Suction goes to the largest pool's free surface.
- Haemostasis targets an open bleeding wound's centroid, using the case's coagulating instrument.

A hand withdrawn more than 250 mm away is brought in by placements of at most 200 mm (the engine refuses longer
segments with `PATH_TOO_LONG`). A cut press advances with a net commanded depth of at most 4 mm, then reverses as far as
it advances. Nothing patient-specific is built in. A target the state does not offer is recorded as skipped with the reason.

The segments are: approach A, cut A with irrigation, a lateral sweep, full withdrawal, approach B, cut B, a retained
hold with the other hand, cut B while the hold is retained, release, withdrawal, return to A, cut, withdrawal,
Frazier suction of pooled liquid, then haemostasis. A cut gesture includes advances, reversals, releases and
re-presses of Space, and lateral arrow sweeps. `--duration` is the live-manipulation time, split across the
gestures by fixed shares. Committed approaches and withdrawals come on top.

Metrics go to `live.json` under `scenario.metrics`. They are reported for the whole session and for every 10 s
window:

- world ticks and simulated seconds per wall second, over the window and while a loop runs
- frames per second
- input-to-visible physical response per input kind: press, reversal, stop, activation, release, lateral, and
  `commit:<operation>` for committed controls
- each unmatched input, with its reason
- shown-geometry age: how long a committed geometry-changing state waited to be drawn
- the Newton iterations and residual of the Hex8 solve per state
- memory of the main, renderer and GPU processes and the sidecar, with the slope in MiB per minute
- refusals by reason
- the configuration active at the end

`summarize-live-practice.mjs [--text] RUN_DIR` prints the session, the windows and one MET/UNMET line per gate:

- at least 40 world ticks per wall second while a loop runs
- simulated time at least equal to wall time
- at least 30 FPS (60 is the aim)
- p95 input-to-visible under 100 ms

A gate is met only if the session value and every window with at least 2 s of loop time meet it. In the p95, an
unmatched input counts as unbounded, so a stall is never averaged away. Runs with `--stills` take captures between
segments, so their timings are not valid for the gates.

What bounds an unattended session is unchanged:

- Each live gesture is at most 15 s of wall time.
- The sidecar ends a loop after 60 simulated seconds (`MAX_SECONDS`), after 5 s without input, on a refusal, an
  engine stop or a display acknowledgement timeout.
- The engine refuses actions past `MAX_STEPS`.
- The harness has a wall deadline of 4 × duration + 900 s.

The world does not advance between gestures. A gesture runs only while an instrument is taken.

**First integrated session in the app (December 10).** Hidden app, registered CTRL_1277 stand-off state, 60 s of live
manipulation at 1440 × 900 without stills, seed 1, on this Mac with other jobs running. All six integrated
declarations were accepted (removal field revision 2 with tip revision 3 and `pia-clipped-v1`, Hex8 revision 4,
inactive CUSA contact, embedded vessels, arachnoid membrane, fluid law 4).

| Gate | Session | Worst 10 s window | Result |
| --- | ---: | ---: | --- |
| World ticks per wall second while a loop runs (at least 40) | 11.0 | 8.6 | unmet |
| Simulated over wall time while a loop runs (at least 1) | 0.28 | | unmet |
| Frames per second (at least 30) | 57.2 | 27.7 | unmet in one window |
| p95 input-to-visible response (under 100 ms) | unbounded | | unmet: 23 of 182 inputs unmatched |

Median input-to-visible response was 652 ms for a press, 581 ms for a stop, 394 ms for activation and 469 ms for a
lateral move. Shown geometry lagged its state by 162 ms at p95 and 806 ms at most. The sidecar grew from 358 to
494 MiB (165 MiB per minute). Removal was 0.72 mm³. The session did not exercise a retained hold or Frazier suction
(the helper-hand placement was refused with `TOOL_COLLISION`), nor haemostasis (no open wound), and no liquid pooled.
The Hex8 solve reported 0 iterations at every sampled state, which is unexplained. In the stills the cavity is drawn
by the material-boundary consumer, the small cut has a stepped outline under `pia-clipped-v1`, and the CUSA is drawn
as a solid round-ended rod although the engine reports the open tube. An earlier run without vessels, membranes and
the fluid law reached 27.6 ticks per wall second.

**Three-minute session and required segments (December 10).** The scenario now lists the segments a session must
exercise and reports each as exercised or not exercised with the engine's reason: withdrawal and revisit, a second
site, irrigation, a retained hold with the other hand active, a bleed, Frazier suction of pooled liquid and
haemostasis. The second hand's entry is tried from alternative poses whose shafts diverge from the working
instrument, and each refusal is recorded. Same state and configuration, 180 s of live manipulation at 1440 × 900,
594 s of wall time, other jobs running on the machine.

| Gate | Session | Worst 10 s window | Result |
| --- | ---: | ---: | --- |
| World ticks per wall second while a loop runs (at least 40) | 4.77 | 1.71 | unmet |
| Simulated over wall time (at least 1) | 0.12 | | unmet |
| Frames per second (at least 30) | 24.4 | 0 | unmet |
| p95 input-to-visible response (under 100 ms) | unbounded | | unmet: 111 of 445 inputs unmatched |

Exercised: withdrawal and revisit, the second site, irrigation. Not exercised: the retained hold (the retractor
approach ended `partial TOOL_COLLISION:right` and the hold held 0 cells), the bleed (scissors at the nearest uncut
lumen reported `no_material_effect`), suction of pooled liquid (none pooled: the CUSA's aperture takes its own
irrigation back at aspiration 0.5) and haemostasis (no open wound). Median input-to-visible response was 1,332 ms
for a press and 772 ms for a lateral move.

Three causes were measured afterwards:

- The second hand's committed place, move and withdraw took 49 to 107 s each, during which nothing is drawn.
  Headless, a 0.1 s transit place costs 2.8 s with the cutter inactive and 32.0 s with it active: the other hand's
  stationary active CUSA is applied again at every narrow substep of the motion (642 times), and free flight is
  refused for a place, for any active instrument and for an existing hold. This is a defect of stepping revision 2.
- The world does not advance between gestures: in a 5 s idle probe the clock, bleeding and relaxation stood still.
  Of 566.9 s of wall time, 66.8 s were simulated.
- The sidecar's resident memory swings (313 to 1,336 MiB) are pages returning from the macOS compressor, not
  allocation: headless, Python-live allocations level off about 55 MB above the start and the physical footprint
  stays between 1.10 and 1.33 GB, held by the case load (about 420 MB) and the registered pia's tables (about
  390 MB). The harness should sample footprint, not resident size.

#### Renderer path of one live state (December 11)

Runs: hidden app, 1440 x 900, integrated configuration, the scenario's 60 s `cut-a` gesture only
(`--plan-until cut-a`), CTRL_1277 stand-off package. `scenario-5` carries a renderer CPU profile
(`--cpu-profile --profile-gesture cut-a`, 500 us sampling, frames mapped through the bundle's source map);
`scenario-6/7` add the source scene's asynchronous work log (`sourceAsync`: each material-band and field-wall
worker request with its outcome, and each band-wall pose), drained from the `anatomy-frame` record.
The runs and their analyzer are local evidence under `testcases/outputs/` (see the [local storage ledger](../local-storage-ledger.md)).

| ms, median / p95 | POSE (136 states) | FIELD (23 states) |
| --- | --- | --- |
| sidecar build of the view | 130 / 188 | 144 / 613 |
| commit to renderer receipt | 136 / 194 | 166 / 681 |
| merge of the delta | 0.2 / 0.2 | 0.3 / 2 |
| wait for install | 6.8 / 10.6 | 10.6 / 248 |
| install (source scene part) | 7.8 / 9.8 (3.3 / 4.5) | 10 / 143 (4.3 / 137) |
| frame CPU | 1.3 / 1.6 | 1.9 / 47 |
| frame to GPU fence | 13.7 / 21.9 | 18.2 / 64 |
| received to pixels | 18.7 / 35.3 | 40.5 / 479 |
| committed to pixels | 158 / 217 | 216 / 1039 |

- The renderer main thread is 72 % idle. Per second: three.js drawing 80 ms (the anatomy pass, attributed to
  `renderAnatomyScene` in `vesselSlabContext.ts`), V8 program 61 ms, React 29 ms, source scene 17 ms, GC 6 ms.
- The binary state stream is not used by the app: `App.tsx` builds the surgical API without `onStream` and
  `types.ts` does not declare it, so `run.fields` is unset and no loop requested `stateStream` (0 of 12). Every
  live state arrives as JSON; `surgical-state-stream.ts` decoding does not run.
- The cavity wall of the integrated configuration (material boundary `pia-clipped-v1`) is rebuilt whole in
  `materialBoundary.worker.ts` for each new band digest: 904 / 1161 ms per build (lattice 744 / 974, wall
  64 / 147, pia 49 / 111, weld 18 / 21) for about 8,360 rows, 20,100 vertices and 25,200 triangles, while
  a build adds 0 to 45 rows. One request is in flight; a result whose digest is no longer the target is dropped
  and the newest band sent (2 to 3 of 10 to 21 builds, at most 2 in a row). On the main thread the applied band
  costs 22 / 37 ms and each band-wall pose rebuilds a new 20,100-vertex mesh in 5.6 / 14 ms (12 to 21 poses).
- The frame that records a FIELD state as drawn is the install frame; the band surface itself appears about
  one build (0.9 to 1.3 s) later.
- Stale geometry: frames whose newer geometry state had not reached the renderer, 196 / 686 ms (max 843; the
  sidecar build plus the transport); received but not installed 210 / 699 ms (max 864: FIELD admission waiting
  for the band worker); installed but not drawn, none.
- Inputs without a drawn change before the next input: all 17 in each 60 s run had no consuming state received
  before the next input (sidecar-bound).
- Sidecar memory: physical footprint and resident size are both sampled (`/usr/bin/footprint`, 1 s). Footprint
  went from 732 to 1,177 MiB, resident size from 504 to 662 MiB; neither correlates with any counter (r <= 0.63).

#### Incremental cavity surface and the state stream in the app (December 11)

- The app now hands `onStream` to the surgical API (`App.tsx`, `types.ts`), so live loops request `stateStream`
  and FIELD states arrive as binary frames (12 of 12 loops; decode 0.3 / 1 ms per frame). After the session the
  harness (`--stream-parity`) compares the stream-merged held view with a full JSON reply of the same state, field
  by field (canonical JSON, SHA-256): no field differs.
- `MaterialBandBuilder` (`materialBoundarySurface.ts`) is the incremental band build. It caches each cell's
  lattice samples by the cell's exact inputs: a row cell by its row, a shell cell by the cell (rest pia only).
  It keeps the band box's fields and the ascending list of crossing cubes. An edit rewrites the changed cells
  and the cells whose shell status changed, then recomputes the opening extension and the three blur passes over
  the region they reach. A changed box refills everything from the cache; a changed quantum or law starts over.
  Phase (b) visits only the held crossing cubes and phase (a) only the held in-box pial vertices and triangles,
  in the reference's order. The pial clip, weld and compaction run whole. `buildMaterialBand` stays the reference
  (the same bytes as before the change on every recorded request).
- Proof of identity:
  - Unit test on generated scenes under v1, v2 and v3, with and without vessel cells. A moving, growing carve, a
    box that grows and shrinks, dropped rows and an empty batch are compared byte for byte against the reference
    after every batch.
  - Every recorded request of a real 60 s cut (14 under v1 and 13 under v3), replayed through both builds by a local bench script: no mismatch.
  - Matched stills of the same held state under both builds.
- Worker protocol: one job in flight. The job carries edits against the rows the worker holds. A result whose band
  is older than the target is drawn and the newest is sent as edits against it.
  `localStorage['rl.materialBandBuild'] = 'reference'` restores the old protocol (whole reference builds, stale
  results dropped) for A/B checks.
- With the box unchanged, the cavity clip texture rewrites only the texels whose value changed.
- The harness reports the cavity surface actually drawn: the GPU fence of the frame that drew the first applied
  band built from the state or a later one. Stale surface is reported per frame alongside it.

The same 60 s cut at 1440 × 900 under the practice configuration, before (whole builds, stale results dropped) and
after (incremental, one job in flight, cavity texels reused):

| Measure | Before | After |
| --- | --- | --- |
| Worker build, p50 / p95 | 1006 / 1114 ms | 86 / 166 ms |
| FIELD received to cavity surface drawn, p50 / p95 / max | 1218 / 2249 / 2249 ms | 227 / 391 / 472 ms |
| Frames showing a stale surface for over 100 ms | 908 | 103 |
| Main-thread apply, p50 / p95 | 26.6 / 42.3 ms | 15.2 / 21.5 ms |
| Frames per second | 65.6 | 64.4 |
| Builds applied / discarded | 12 / 1 | 28 / 0 |

The p95 response gate of 100 ms is not met: the pial clip, weld and compaction still run whole on every build, and
under `pia-clipped-v3` the wall stage takes about 98 ms with the smoothed normals.

#### Response gate: the cavity band kept local in the renderer (December 11)

The mechanism is in the [viewer contracts](../../desktop/src/viewer/docs/04-material-band-under-pia-clipped-v3-the-lamp-shad.md#response-gate-the-band-build-kept-local-december-11). The table gives the renderer's part and the whole path side by side: the whole path is 219 to 261 ms at the median and 393 to 944 ms at p95 against a 100 ms p95 gate. **Not met.**

##### Budget of the band update, renderer part and whole path (cut-a of scenario-11, duration 300 s; hidden harness)

The gate is input to visible physical response. The renderer part below runs from FIELD received to the GPU fence of
the frame that drew its cavity surface. The whole path adds the sidecar's build of that state
before it is received (126-130 ms median). The input column runs from the newest loop input the state consumed being
sent to that fence, which also contains the sidecar's quantum. Median/p95 in ms. The first row is the viewer of `d3bfa663`.

| Run | renderer part | whole path (sidecar build + renderer) | newest input sent to drawn | received to sent | queue | build (band surface) | main apply (cavity) | frame to fence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v1 1440, d3bfa663 | 226/307 | - | - | - | 13/152 | 103/221 | 14/26 | 20/26 |
| v1 1440, band kept local | 115/261 | 257/522 | 748/1543 | 12/90 | 14/93 | 71/117 (53/71) | 14/22 (7/8) | 21/25 |
| v1 1440, one outstanding build | 103/262 | 261/944 | 509/1281 | 2/81 | 5/154 | 60/171 (45/132) | 8/26 (0/2) | 20/27 |
| v1 1050, band kept local | 122/300 | 243/1016 | 740/1758 | 13/167 | 14/168 | 67/159 | 14/21 (7/9) | 18/26 |
| v1 1050, one outstanding build | 86/234 | 219/426 | 460/791 | 2/76 | 5/129 | 49/154 | 7/14 (0/0) | 17/24 |
| v3 1440, band kept local | 113/209 | 243/430 | 733/1157 | 11/90 | 14/91 | 70/132 | 19/27 (7/8) | 19/23 |
| v3 1440, one outstanding build | 111/251 | 245/393 | 530/769 | 2/78 | 5/133 | 77/145 | 15/20 (0/1) | 20/26 |
| v3 1050, band kept local | 123/206 | 254/336 | 682/833 | 11/13 | 12/14 | 83/161 | 19/26 (7/8) | 18/22 |
| v3 1050, one outstanding build | 103/263 | 259/584 | 500/981 | 2/77 | 5/128 | 70/164 | 14/22 (0/1) | 17/22 |

The sidecar's build of a state is 134-141 ms (median) before it is received. Input-to-drawn also contains the
sidecar's quantum and its publication interval (band states arrive 0.9-2.3 s apart, median), so it is reported, not
optimised here.

##### Continuous cuts: one outstanding build

How the worker keeps one build outstanding is in the [viewer contracts](../../desktop/src/viewer/docs/05-one-outstanding-build-under-continuous-cuts.md#one-outstanding-build-under-continuous-cuts-december-11).

Stress record (the real worker module on its own thread, each recorded cut's edits sent
every 25-50 ms, sent gap median 40 ms):

| Record | edits | results | edits per result | edit to result, median/p95/max | build median/max | unposted edits at a post, max | reference mismatches |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v1 1440 | 20 | 14 | 1-3 | 115/181/211 | 45/172 | 4 | 0 |
| v3 1440 | 20 | 12 | 1-3 | 147/206/214 | 57/156 | 4 | 0 |
| v1 1050 | 19 | 12 | 1-3 | 121/192/192 | 54/162 | 4 | 0 |
| v3 1050 | 9 | 5 | 1-4 | 180/229/229 | 58/170 | 4 | 0 |

Results arrive in order, the queue never holds more than the edits of one build, and no edit waits longer than the
build in progress plus one build of the union.

What still separates the renderer part from 100 ms is the main thread, not the worker: the view merge of a live
state (about 73 ms on half the states, `mergeMs`) and the state install (55-80 ms long tasks) delay both the frame
and the receipt of the worker's result (tissue + transfer p95 67-83 ms). The episode stream's field records, which
build no full view, remove that work from the critical path.

#### The persistent episode loop of stepping revision 3 (December 11)

Code: `src/resectionlab/surgical_episode_loop.py`, and `SurgicalEngine.tick_uncommitted` / `commit_ticks`.
Tests: `tests/test_surgical_episode_loop.py`. The stepping law is [stepping revision 3](../surgical-physics-v2/04-vessel-damage-and-finite-fluid-supply.md#stepping-revision-3-the-moving-hands-contact-on-the-motion-clock-everything-else-on-world-ticks).

##### What it is

There is one writer per practice episode, and it exists only under `steppingRevision: 3`. It advances the world one
world tick at a time, from resume or practice start until save, leave or reopen.

- Each tick turns the goals into at most one control per slot. A tick with a control is one `quantum`, applied left
  then right. A tick with none is a one-tick `advance`, which costs O(1) at rest.
- There is no cap on simulated time and no idle exit. A cancel and a hard wall-clock watchdog end the loop.
- Revision 2 episodes keep today's gesture loops in `surgical_live_loop`.

##### Recording

Ticks run on the engine without a state id (`tick_uncommitted`). At each commit boundary, the ticks since the last
one become one recorded action (`commit_ticks`), and the state id is computed there only.

- **`quanta`:** `{'slot': first, 'operation': 'quanta', 'controls': [[controls of tick 1], ...]}`. It executes
  exactly as the same quanta one by one (tested). Each tick is finalized as its own action would be.
- **`advance`:** a coalesced idle span.
- **`exchange`:** an ordinary action, recorded between runs.

Commit boundaries:

- a goal set, ended or cancelled;
- a switch between quanta and idle;
- 30 simulated seconds;
- a save, or the end of the episode.

The recorded receipt is `world_clock.combine` of the tick outcomes. It equals the receipt `step` gives when the
action is replayed, events included (tested). A recorded run is cut at a partial tick, so a partial tick is always the
run's last.

**`MAX_STEPS` (8192) needs no change.** Recorded actions grow with goals and cuts, not ticks. In the coupon test the
recording is fewer actions than a third of the ticks; in the 60 s episodes see the action counts in the measurements.
Even at a goal every 2 s plus a cut every 30 s, 8192 actions last over 4 hours.

##### Command contract of the bridge as first designed

This was the contract as designed with the loop. The bridge layer now implements it with `episodeInput`
commands and a `saveEpisode` command, as described under "The episode through the bridge, headless" below,
which is the current reference; the sidecar routing and the desktop controls are not wired yet.

The loop is started by `resumeSavedState` or by practice start, with `steppingRevision: 3`. The bridge's single
numerical worker runs it as one job. Every other numerical request first closes the loop (commit) and runs after it.

| Command | Arguments | Effect |
| --- | --- | --- |
| `setGoal` | `caseHash`, `episodeId`, `goal` | Validated by `validate_goal`. It replaces the slot's goal and cuts the run. |
| `cancelGoal` | `caseHash`, `episodeId`, `slot` | Ends the slot's goal and cuts the run. |
| `episodeAck` | `revision` | The newest revision the renderer shows. The FIELD lane builds its next delta against it. |
| `stopEpisode` | `reason` | Commits and ends the loop (save, leave and reopen call it). |

Goals: `{kind, slot, ...}`. The defaults are the live loop's declared caps: 15 mm/s and 60 °/s at most, defaults
15 mm/s and 30 °/s.

| `kind` | Fields | Ticks |
| --- | --- | --- |
| `place` | `pose` | 1 |
| `move` | `pose`, `apply?`, `parameters?`, `speedMmPerSecond?`, `angularDegPerSecond?`, `pivot?` | until the pose is reached, or until contact (partial) |
| `steer` | `velocityMmPerSecond` [3], `apply?`, `parameters?` | until cancelled or replaced. The existing keys map onto this: key down sets the velocity, key up cancels. |
| `apply` | `parameters?`, `seconds?` | for `seconds`, or until cancelled |
| `hold`, `release`, `activate`, `deactivate` | `parameters?` | 1 |
| `withdraw` | `distanceMm?` (50), `speedMmPerSecond?` | retracts along the shaft, then withdraws in place |
| `exchange` | `instrument` | an ordinary action between runs |

What the loop sends:

- **POSE frames:** every tick, with a per-tick `revision` integer.
- **FIELD records:** keep their revision and base revision.
- **The canonical `stateId`:** only on a commit receipt.
- **The tick row** (`ms`, `simSeconds`, `wallSeconds`, `behindTicks`, `overrun`): with each POSE frame.
- **Goal ends** (`done`, `partial` with the engine's reason, `refused`, `cancelled`, `replaced`): as events.

The simulation never waits for the renderer. A tick over its 25 ms budget is reported, never dropped or shortened.

##### Measurements (December 11, headless, not paced)

Each run is a 60 s simulated episode of goals at 40 Hz (2,398 ticks) through a headless driver; the driver and
its result files are local evidence under `testcases/outputs/` (see the [local storage ledger](../local-storage-ledger.md)).

The episode:

1. Approach: place, then move.
2. Activate, then cut with four reversals.
3. Tube press: on the coupon, with `tubeContactRevision: 1` declared.
4. The second hand: transit place and place, move beside the cutter, hold, apply, release, withdraw.
5. Deactivate, back out, 5 s idle, revisit.
6. Cutter withdraw, then idle to 60 s.

The recording was then replayed from the episode start and every recorded id compared. Tick costs are
milliseconds per tick, p50 / p95.

| | Coupon (tube contact declared) | CTRL_1277 late state (revision 2 upgraded to 3) |
| --- | --- | --- |
| Wall time | 5.2 s | 70.8 s |
| Ticks per wall second | 464 | 33.9 |
| Simulated / wall time | 11.6 | 0.85 |
| All ticks | 0.31 / 13.6 | 12.8 / 103.8 |
| Idle ticks | 0.31 / 0.3 (2,069 rest ticks) | 8.6 / 13.9 (never at rest: brain shift settling, then vascular flow and ledgers) |
| Quantum ticks | 12.6 / 18.1 | 44.1 / 126.0 |
| Stationary active cutter (403 quantum ticks on CTRL_1277) | 0.0 / 6.2 | 82.6 / 130.8 |
| Quantum ticks without the stationary cutter | 12.6 / 18.1 (stationary part 0.0 / 6.2) | world tick 6.9 / 101.8; motion and other 9.2 / 82.1 |
| Rest law per idle tick | 22 awake idle ticks before rest, 10.3 ms each in total | 0 / 5.0 |
| Transition clone per tick | 0.4 | 1.0 / 1.2 |
| Commit (one state id per recorded action) | 0.6 median, 1.9 max | 2.7 median, 6.4 max |
| Ticks over 25 ms | 4 | 528 |
| Ticks behind real time | at most 18 | at most 1,346; 427 at the end |
| Recorded actions for 2,398 ticks | 46 | 42 (50 with the setup) |
| Replay ids | equal (46 actions, 4.5 s) | equal (50 actions, 54.7 s) |

Goal ends on the coupon: the tube press ended partial `TUBE_CONTACT_LIMIT`, and the move back from the wall was
`done`. The first cut ended partial `TISSUE_ASPIRATION_IN_PROGRESS`. Every other goal on both states ended `done`.

The CTRL_1277 state offered no open bleed at that point: fluid was never the awake reason. The idle bleed is shown
by `test_with_no_goal_an_open_bleed_keeps_ticking_and_the_pool_rises`.

The loop's own overhead is the transition clone, the rest law and the commit. On CTRL_1277 the time goes to the
stationary active cutter (the polytope gathers of the material boundary) and to the world tick while the brain shift settles.

##### The episode through the bridge, headless (December 11)

Implemented in the bridge layer and proven headless on the bridge's numerical worker with the binary stream on a
pipe; the sidecar routing (`surgicalEpisode`, `episodeInput` in `desktop_bridge.py`) is not applied and no desktop
control uses it yet. Code: `surgical_live_loop.py` (`EpisodeRunner`, `FieldPublisher`, `EpisodeConsumer`,
`runtime_episode_job`), `surgical_bridge.py` (`episode_admit`, `episode_commit`), `surgical_episode_loop.py`
(`on_commit`, `due`, `rebase`, `CATCH_UP_POLICY`). Tests: `tests/test_surgical_episode_bridge.py`.

**Contract.**

Start: after `practice` or `resumeSavedState` has declared stepping revision 3, the desktop sends
`surgicalEpisode {caseHash, expectedEpisodeId, expectedStateId, practiceHistory: 'selected', realTime, stateStream}`.
The episode id is that request's id. It runs as the numerical worker's job (the single writer) until stopped. A
revision-2 episode is refused (`EPISODE_LOOP_REQUIRES_STEPPING_REVISION_3`) and keeps the gesture loops.

Commands (`episodeInput {episodeId, command, ...}`; mailbox only, any time):

| command | payload | effect |
| --- | --- | --- |
| setGoal | goal | replaces that slot's goal (the goal kinds above) |
| cancelGoal | slot | ends that slot's goal (a commit boundary) |
| episodeAck | revision | the newest FIELD revision the consumer applied: its base for later records |
| saveEpisode | path | commit at a boundary, write the package with `saveCase`, continue (pacing re-anchored) |
| stopEpisode | reason | commit what ran, end the loop (leave) |

Any other numerical request stops the episode first (it commits and returns), as with the live loop.

**Publication per tick, with no view build.**

* POSE every tick: frame seq = quantum = tick revision (an integer, consecutive); accepted poses, world ticks,
  simulated time; the state id bytes on the first tick after each commit boundary only; BEHIND flag while owing ticks.
* FIELD (field records, `resectionlab.field-records.v1`) on a tick where a typed field changed: `removed`, `fluid`,
  `deformation` (as displayed) and the registered pial positions. Each record is cumulative against the consumer's
  acknowledged base: the FIELD base token is the acknowledged tick revision, each record's base the field's revision in
  that base. While the acknowledged base predates the newest change, the records are sent again every
  `FIELD_RESEND_TICKS` (4) ticks.
* JSON events: `started` (rate, catch-up policy), `goal` (slot, kind, status, reason), `commit` (revision, canonical
  state id, operation, position), `rate` (every wall second: ticks per second, simulated over wall, ticks behind,
  tick and publication cost p50/p95/max, bytes per second), `saved`, `failed`.

**A consumer that falls behind**: apply only the newest FIELD message to the buffers of the base it names (keep the
buffers of each acknowledged base until a message names a newer one), acknowledge it, and skip everything older.
Skipping is safe because no record edits a message the consumer may not have applied. Proof:
`test_field_records_are_cumulative_so_a_consumer_dropping_every_second_message_reaches_the_same_bytes`.

Not published per tick: `moved` (derived inside the full view); the desktop reads it from a view at a commit.

**Commits, save, leave, reopen, failure.**

Ticks run on the episode's own engine. At each boundary (goal set, ended or cancelled; quanta/idle switch; 30 s;
save; stop) the ticks are recorded as one action and a detached fork is installed in the bridge (record row,
deferred archive commit, sole-writer id: `episode_commit`). A save flushes that commit and writes the package the
existing way; reopening the package and starting `surgicalEpisode` on the same episode id continues it (same branch,
appended actions). A failure inside a tick ends the loop with `failed` (last committed state id and position, ticks
lost) and leaves the last committed state installed: an ordinary step continues from it.

**Real-time accounting and the declared catch-up policy.**

`CATCH_UP_POLICY = {name: 'run-owed-ticks', sleepWhileBehind: false, skipPhysics: false, rescaleDt: false,
rebasedPauses: ['save']}`: a tick starts no earlier than its simulated time on the wall clock; an overrun is never
shortened, skipped or rescaled; owed ticks run back to back until on time; a save re-anchors pacing (reported as
paused seconds). The stream reports ticks behind and simulated over wall.

Pial positions cost about 60 ms to publish on CTRL_1277 whenever a motion tick invalidates their memo, so they are
sampled at most every 0.25 s of simulated time (`PIAL_PUBLISH_INTERVAL_S`, declared in the `started` event); each
sample is exact. Their packet is a sparse list of moved vertices, so a change in which vertices moved sends a full
record of about 3.5 MB.

**Measurements, paced at 40 ticks per second, 60 simulated seconds.** Goals for both hands, a cancel in mid-goal,
5 s idle, a save in mid-goal and a reopen; a reader thread applies and acknowledges the records.

| | Coupon | CTRL_1277 late state |
| --- | --- | --- |
| Ticks per wall second (target 40) | 39.95 | 29.7 |
| Simulated / wall time | 1.00 | 0.74 |
| Tick cost, p50 / p95 | 2.6 / 8.1 ms | 13.4 / 103 ms (523 overruns) |
| Publication cost, p50 / p95 | 0.17 / 0.22 ms | 0.03 / 0.5 ms (231 ms at most, on pial samples) |
| Ticks behind, at most / at the end | 17 / 0 | 827 / 0 (repaid while idle) |
| Published | 14.6 KB/s | 330 KB/s on average; 3 to 45 KB/s between six full pial records |
| Replay of the recorded actions | 38, every id equal | 44, every id equal, including the saved state |
| Save in mid-goal | not applicable (no package) | 1.6 s |
| Reopen of the saved package | not applicable | 216 s: `loadCase` verifies the child episode by replay; then continued on the same branch |

A quantum tick on CTRL_1277 (887 of them) costs 45.7 ms at the median: about 31 ms is the moving cutter's own
carving on the motion clock and 7.4 ms the world tick; the stationary instrument's part of the world tick is
0.02 ms at the median and 87 ms at p95, on the ticks where the other hand moves. Idle ticks cost 12.6 ms and never
rest on this state. The real-time gate and the warm reopen under 10 s are not met on the real head.

#### The episode through the sidecar: message contract, stable pial rows and measurements (December 11)

Status (December 11): implemented and tested through the real sidecar process; the renderer does not use it yet. Code:
`desktop_bridge.py` (routing: `surgicalEpisode`, `episodeInput`, stop on any other numerical request, timeout and
close hooks), `surgical_live_loop.py` (EpisodeRunner, FieldPublisher, PialBand, moved_pairs, EpisodeConsumer,
episode_field_payload, runtime_episode_job), `surgical_bridge.py` (episode_admit, episode_commit),
`surgical_episode_loop.py` (on_commit, due, rebase, CATCH_UP_POLICY). Tests: `tests/test_surgical_episode_bridge.py`
(the sidecar subprocess test is
`test_the_real_sidecar_runs_an_episode_from_its_protocol_and_any_other_request_stops_it_first`).

##### Message contract (sidecar.cjs, IPC, controls)

Transport: the JSON-lines protocol on the sidecar's stdin/stdout (unchanged), plus the binary state stream on the
inherited pipe named by `--stream-fd` (Electron passes fd 3). Every JSON request is
`{"id": string, "op": string, "args": object, "timeoutMs": int}`.

###### Operations

| op | args | response | notes |
| --- | --- | --- | --- |
| `surgicalEpisode` | `caseHash`, `expectedEpisodeId` (the selected practice episode's branch id), `expectedStateId` (the last state id the bridge returned), `practiceHistory: "selected"` (required), `realTime` (bool, default true), `maxWallSeconds` (≤ 3600, default 3600), `stateStream: true` (send frames on the pipe; refused if the sidecar has no stream fd) | `{"event":"live","live":{...}}` events while it runs, then one terminal `result` (the summary below) or `error` | The episode id is this request's `id`. `timeoutMs` may be up to 3 600 000, as for `surgicalLiveLoop`. Runs on the numerical worker as the single writer. Refusals (terminal `error.code`): `EPISODE_LOOP_REQUIRES_STEPPING_REVISION_3` (a revision-2 episode keeps the gesture loops), `SURGICAL_STATE_STALE`, `EPISODE_STALE`, `EPISODE_UNAVAILABLE`, `INVALID_ARGUMENT`. |
| `episodeInput` | `episodeId` (the `surgicalEpisode` request id), `command`, then that command's keys: `goal`, `slot`, `revision`, `path`, `reason` | immediate `result {"episodeId", "accepted": bool}` | Mailbox only: never waits for the worker and never touches the engine. `accepted: false` when no episode with that id is running or it is already stopping. An invalid command or goal is `error INVALID_ARGUMENT` (message `EPISODE_INVALID: ...` or the goal validator's code). |
| any other request (`surgicalRehearsal`, `saveCase`, `loadCase`, ...) | - | as before | Once admitted, stops a running episode first: the episode commits what ran and sends its terminal `result` before this request runs. These leave it running: `ping`, `liveInput`, `episodeInput`, `sandboxWorkingSite`, `surgicalLiveDebrief`; a request the dispatcher refuses (bad start arguments, `BUSY`, `PHYSICS_WORLD_UNAVAILABLE`); and `cancel` of any other request. `cancel` ends an episode only when it names the episode's own id. The episode's own timeout, `shutdown` and the sidecar's close stop it too. A live loop follows the same rules. |

###### Commands (`episodeInput.command`)

| command | keys | effect |
| --- | --- | --- |
| `setGoal` | `goal` | replaces that slot's goal (goal kinds under "What it is" above). A goal change is a commit boundary. |
| `cancelGoal` | `slot` (`left`/`right`) | ends that slot's goal (status `cancelled`). |
| `episodeAck` | `revision` (int) | the newest FIELD message the renderer has APPLIED (its tick revision): the base of later records. |
| `saveEpisode` | `path` | commit at a boundary, write the package with `saveCase` (the existing path), continue; real-time pacing is re-anchored after the save (the pause is not owed). |
| `stopEpisode` | `reason` (optional) | commit what ran and end (leave). |

###### JSON events (`{"id": episodeId, "event": "live", "live": {...}}`, schema `resectionlab.episode-stream.v1`)

| `live.kind` | fields |
| --- | --- |
| `started` | `rateHz`, `catchUp` (the declared policy), `realTime`, `stateId`, `position`, `fieldRecords` (`resectionlab.field-records.v1`), `fieldIntervalsSeconds` (`{"sourcePialBoundaryV1": s}`; 0 means every tick), `pialRows` (`band` or `sparse-packet`), `movedPublished` |
| `goal` | `revision`, `slot`, `goal` (kind; `exchange` for an instrument exchange), `status` (`done`, `partial`, `cancelled`, `replaced`, `refused`, `withdrawn`), `outcomeClass` (operator-observable: `accepted`, `contact-stop`, `contact-limit`, `cutting-dwell`, `refused-tool`, `refused-workspace`, `refused-guard`, `engine-limit`, `refused-other`; null for cancelled or replaced), `reasonCode` and `reason` (developer only: an operator display shows `outcomeClass`, never the reason, which can name the material met) |
| `commit` | `revision`, `stateId` (canonical), `operation` (`quanta`, `advance` or a step), `status`, `position` |
| `rate` | every wall second: `ticksPerSecond`, `simulatedOverWall`, `behindTicks`, `tickMs` and `publishMs` (`p50`, `p95`, `max`), `bytesPerSecond`, `rateHz` |
| `saved` | `revision`, `stateId`, `position`, `ms`, `verifiedCachePublication` (`{published, entry, positions}` or the reason it was not published) |
| `failed` | `code`, `message`, `lastCommittedStateId`, `lastCommittedPosition`, `uncommittedTicksLost`, `revision` |

Terminal `result` (summary): `status` (`stopped` or `failed`), `reason`, `ticks`, `ticksPerSecond`, `simulatedOverWall`,
`behindTicksMax`, `behindTicksEnd`, `overruns`, `tickMs`, `publishMs`, `commitInstallMs`, `poses`, `poseBytes`,
`fieldMessages`, `fieldBytes`, `bytesPerSecond`, `commits`, `saves`, `goalEnds`, `stateId`, `position`,
`startPosition`, `catchUp`, `rateHz`, `wallSeconds`, `pausedSeconds`, `simulatedSeconds`, and `failure` when failed.
After the terminal message the renderer must take `stateId`/`position` as the episode's committed endpoint (the
next ordinary request names that state id).

###### Binary frames on the stream fd (little-endian, `resectionlab.state-stream.v1`)

Frame header, 32 bytes then the loop id padded to 8 (`'<4sHHIIIHHQ'`):

| offset | type | field |
| --- | --- | --- |
| 0 | 4 bytes | magic `RLS1` |
| 4 | u16 | kind: 1 POSE, 2 FIELD, 3 END |
| 6 | u16 | header bytes (32 + loop id + padding) |
| 8 | u32 | payload bytes (≤ 64 MiB) |
| 12 | u32 | seq: the tick revision (consecutive integers from 1) |
| 16 | u32 | quantum: the tick revision |
| 20 | u16 | loop id bytes (the episode id, UTF-8, ≤ 128) |
| 22 | u16 | 0 |
| 24 | u64 | input seq: the last mailbox command applied before this tick |

POSE payload, every tick: 88 bytes (`'<dddddIBBBB32sII'`) then 112 bytes per slot (`'<16s32sdddddddB7x'`, slots in
name order):

| offset | type | field |
| --- | --- | --- |
| 0 | f64 | simulated seconds since the episode started |
| 8 | f64 | engine elapsed seconds |
| 16 | f64 | lag seconds (ticks behind / rate) |
| 24, 32 | f64 | 0 (epoch fields of the gesture loop) |
| 40 | u32 | world ticks of the engine |
| 44 | u8 | status (0 accepted) |
| 45 | u8 | operation (255: none) |
| 46 | u8 | outcome class (0 accepted) |
| 47 | u8 | slot count |
| 48 | 32 bytes | canonical state id (sha256 digest) on the first tick after a commit; zero otherwise |
| 80 | u32 | flags: 4 BEHIND (the loop owes ticks), 8 CONTACT |
| 84 | u32 | 0 |
| slot + 0 | 16 bytes | slot name |
| slot + 16 | 32 bytes | instrument |
| slot + 48 | 7 × f64 | accepted position xyz (mm, RAS+) and quaternion xyzw, bit-exact to the engine |
| slot + 104 | u8 | bits: 1 active, 2 inserted, 4 grip, 8 holding |

FIELD payload, on a tick where a published field changed (and again every 20 ticks (`FIELD_RESEND_TICKS`) while the acknowledged base
predates the newest change): 64 bytes (`'<IIII32sHHId'`) then the token and base token (ASCII, together padded to
8), then sections (`'<HHIQ'`: code, dtype, element count, padded body bytes):

| offset | type | field |
| --- | --- | --- |
| 0 | u32 | seq = the tick revision |
| 4 | u32 | section count |
| 8, 12 | u32 | 0 |
| 16 | 32 bytes | 0 (state ids travel in POSE and commit events) |
| 48 | u16 | token bytes: the revision as decimal text |
| 50 | u16 | base token bytes: the ACKNOWLEDGED revision the records edit, as decimal text (0: none) |
| 52 | u32 | 0 |
| 56 | f64 | 0 |

Sections: one `REPLY_JSON` (code 1, `{"schema", "revision", "base", "fieldRevisions"}`) and one `RECORD` section
(code 32) per changed field. Record header, 32 bytes (`'<HBBIIIIII4x'`): field u16, op u8 (0 FULL, 1 RANGES,
2 KEYED, 3 ABSENT), dtype u8, width u32, rows u32 (after apply), revision u32, base u32 (the field revision it
edits; 0 for FULL), count u32, deleted u32; then FULL rows×width elements; RANGES count (start u32, count u32)
pairs then those rows; KEYED count keys i32 (padded), count rows, deleted keys i32 (padded).

| field id | field | kind, dtype, width | rows |
| --- | --- | --- | --- |
| 1 | pial positions | dense, u32, 4 | `pialRows: band`: one row per band vertex (vertex id, f32 voxel x, y, z bits), stable order for the episode; vertices first moved outside the band are appended. Write each row's position into the source pial mesh by vertex id. `sparse-packet` (reference path): the moved vertices only. |
| 2 | removed cells | keyed, i32, 0 | removed working-grid cells (a key set) |
| 3 | moved | dense, i32, 2 | the view's `moved` pairs (from cell, to cell), every tick |
| 4 | deformation | keyed, f64, 3 | displayed local deformation per cell (mm) |
| 5 | fluid | keyed, f64, 1 | fluid per cell |

Final FIELD frame (flush at stop): after the last tick of a stopped episode, the interval fields (pial rows, moved)
are sampled from the committed endpoint and, if the acknowledged base lacks anything (a change not yet sent, or sent
and not yet acknowledged), one more cumulative FIELD frame is sent with seq = last tick + 1 and the FINAL flag (bit 2
of the FIELD header's flags word at offset 8). Apply it like any other; no POSE carries that seq. After a failure no
flush is sent (the loop's engine may hold an uncommitted tick); reopen to redraw.

END payload: empty; sent once, after the final FIELD frame if there is one (its seq is then that frame's seq),
otherwise after the last tick.

###### What the renderer needs, and where it is

| need | where in the stream | status |
| --- | --- | --- |
| instrument change in a hand | POSE slot `instrument` every tick; `goal` event `exchange` with its status | published |
| hand pose, insertion | POSE slot position and quaternion (accepted, bit-exact), bit 2 inserted | published |
| activation | POSE slot bit 1 (active); `goal` events `activate` / `deactivate` | published |
| retained hold and release | POSE slot bits 4 (grip) and 8 (holding); `goal` events `hold` / `release`; the held tissue's displacement in `moved` (field 3) | published (moved at the derived interval) |
| refusals and contact stops | `goal` event `status` refused / partial with `outcomeClass` | published |
| removed tissue | field 2 every tick it changes | published |
| fluid per cell | field 5 every tick it changes | published |
| deformation as displayed | field 4 every tick it changes | published |
| pial surface | field 1, stable band rows, at the derived interval (0.25 s) and in the final frame | published |
| fragment state | detached fragments' cell displacement in `moved`; fragment identity, count and holder are not in the stream | not yet |
| cavity wall of removal field 2 (partial-cell rows, material boundary surface) | not in the stream | not yet |
| bleeding (sources, rates, vessel lumen breaches) | not in the stream | not yet |
| fluid bodies and pools (hydrostatic levels, display pools) | not in the stream (only fluid per cell) | not yet |
| thermal field, cuts and cut edges, dura flap state, operator observation | not in the stream | not yet |

not yet means the runner does not build these during an episode: today they come only from a full view, which the
episode never builds (a full view is built at open, and by an ordinary request, which stops the episode). The next
unit adds them as incremental view fields published at the derived interval from the fields whose state changed
(the dependency table of `surgical_view_delta`), and an explicit `episodeInput requestView`.

###### Acknowledgement rule and a renderer that falls behind

1. POSE frames are never acknowledged or throttled. Draw only the newest POSE received before each display frame;
   skip the others. Hand poses are the engine's accepted poses. The stream never interpolates, and the default drawing is the published pose; a renderer may interpolate between two published poses only as a labelled display option, off by default, and never extrapolates.
2. FIELD frames: every record is cumulative against the base the header's base token names (a revision the renderer
   acknowledged), never against the previous message. Keep the buffers of each base you acknowledged until a message
   names a newer one. When several FIELD frames are waiting, apply ONLY the newest to the buffers of its base and
   drop the older ones (a message older than the one applied is ignored).
3. After applying a FIELD message, send `episodeInput {episodeId, command: "episodeAck", revision: <its seq>}`. Until
   it arrives the sidecar keeps resending cumulative records every 20 ticks, so a lost or skipped message converges.
4. A message naming a base you never acknowledged is a protocol error (`EPISODE_STREAM_BASE` in the reference
   consumer): stop the episode and reopen.
5. The BEHIND flag and `rate.behindTicks` say the engine owes ticks (it never skips or rescales time). Show it; do not
   speed playback.

Reference consumer: `surgical_live_loop.EpisodeConsumer` (and the sidecar subprocess test).

###### Patch centre on practice playback frames

A `surgicalRehearsal seekFrame` reply of a practice episode on a host-rehearsal scene carries `patchCentre`
(`surgical_patch_centre.publication` of the displayed engine; step, inspect and episode replies do not carry it):

| key | value |
| --- | --- |
| `status` | `declared-by-rule`, or `UNKNOWN` (no cortical-contact landmark and no dura flap with brain under it on the entry axis) |
| `centreRasMm` | `[x, y, z]` (mm, RAS+) or null when UNKNOWN |
| `source` | `centre of the exposed field (cortex under the dural opening)` (the bridge passes no landmarks), or null |
| `reason` | only when UNKNOWN |
| `staticLattice` | `needed` (a Hex8 revision-4 declaration must carry `staticLatticeRevision: 1`: a legacy lattice at rest that no resting revision-3 patch owns) or `not-needed` |

The desktop shows these and uses them for a tissue declaration instead of recomputing them; it never substitutes a
tool pose for an UNKNOWN centre.

##### Pial publication: stable rows (PialBand)

The pial positions are a record with stable rows: the band's vertices by id in a fixed order for the episode, exact
float32 voxel positions (the view's values; rest positions for vertices that did not move). A change in which
vertices moved is a RANGES diff of the rows whose position changed; FULL only when most rows changed (or on the
first record). `RESECTIONLAB_REFERENCE_PATHS=episode-pial-sparse` keeps the sparse packet rows. Cadence: see the
measurements; the declared interval is in `started.fieldIntervalsSeconds`.

`moved` is published per tick (field 3), built from the same three sources as the view (`moved_pairs`, equal to
`engine.view()['moved']`).

##### Warm reopen of an episode save

When the episode starts on an engine followed by a live verified-cache capture (a verified open with a cache root,
as the packaged sidecar has), each commit installs the committed state with that capture, which records the new
state (`episode_commit`). `saveEpisode` then publishes the saved checkpoint as a signed entry through the existing
`publish_saved_checkpoint` (provenance `canonical-replay-then-live-canonical-steps`, `replayVerifiedThrough` = the
replayed prefix). Reopening the package is one authenticated read; replay verification stays the cold path and is
unchanged. An episode started from `resumeSavedState` (not replay-verified) or in a development sidecar without
`surgical_cache_root` has no capture: its save is not sealed and reopening it replays.

##### Real-time accounting and catch-up policy (declared)

`CATCH_UP_POLICY = {name: 'run-owed-ticks', sleepWhileBehind: false, skipPhysics: false, rescaleDt: false,
rebasedPauses: ['save']}`: a tick starts no earlier than its simulated time on the wall clock; an overrun is never
shortened, skipped or rescaled; owed ticks run back to back until on time; a save re-anchors pacing.

##### Commits, save, leave, reopen, crash

Ticks run on the episode's own engine. At each boundary (goal set, ended or cancelled; quanta/idle switch; 30 s;
save; stop) the ticks are recorded as one action and a detached fork is installed in the bridge (record row,
deferred archive commit, sole-writer id). A failure inside a tick ends the loop with `failed` and leaves the last
committed state installed.

##### Measurements (December 11, headless, HEAD exports plus this unit's files, real time at 40 Hz, both hands)

| | CTRL_1277 (P0: resumed, withdrawn, set up, revision 3) | CTRL_1686 (stand-off, withdrawn, revision 2 to 3) |
| --- | --- | --- |
| verified open before the episode (cold, captured) | 192.7 s (position 282) | 208.9 s (position 273); upgrade 1.7 s to 275 |
| ticks, ticks per second, simulated over wall | 2416, 29.9, 0.75 | 2413, 17.4, 0.43 |
| tick p50 / p95 / max | 13.6 / 102.9 / 815 ms | 23.9 / 161.6 / 939 ms |
| publication p50 / p95 / max | 0.03 / 0.52 / 222 ms | 0.11 / 0.24 / 52 ms |
| commit install p50 / p95 (with live capture) | 7.4 / 91 ms | 14.5 / 121 ms |
| behind max / at end (ticks) | 808 / 0 | 2787 / 349 |
| bytes per second (average) | 353 KB/s | 195 KB/s |
| FIELD messages | 40 | 6 |
| save (pause), sealed | 3.2 s at 311, published | 3.6 s at 303, published |
| warm reopen (loadCase + inspect), exact hit | 10.5 s (1.6 + 8.9) | 6.4 s (1.8 + 4.6) |
| cold reopen of the same package | 227.8 s, same endpoint id, same 311 recorded ids as the sealed entry | not run |
| consumer equals endpoint, moved equals view | yes, yes (23 251 rows) | yes, yes (21 786 rows) |

The pial FULL records (3.9 MB on CTRL_1277, 5.1 MB on CTRL_1686) come every 10 s of simulated time: each is a
brain-shift settling step (`brainShiftV1` level), which moves 229 228 of 242 829 band vertices (318 112 on
CTRL_1686); in between, the cut-boundary transport is a RANGES diff of 400 to 1140 rows (6 to 18 KB).

##### What still runs per tick and per commit on the episode path (CTRL_1277 late state, cProfile of the worker, 2413 ticks)

No full view is built during an episode: there are no calls to `engine.view`, the material-boundary view, the pial
view or `view_delta` between open and stop. A full view is built at open, and on any other request, which stops the
episode first. Below are the costs per tick in profiled milliseconds (the profiler inflates them):

| work | where | cost | removable how |
| --- | --- | --- | --- |
| scene metadata proof: `marshal.dumps` of the scene metadata, once per tick (`metadata_scope` / `_reprove`) | `surgical_scene.py` | 5.2 ms/tick | the scene is immutable within an episode; prove it at commit or checkpoint only |
| transactional state copy `_transition_clone` → `_copy_engine_data` (deepcopy, 1872 calls/tick) | `surgical_engine.py` revision 3 | 1.3 ms/tick | journaled rollback (`surgical_rollback_journal`) instead of a per-tick clone |
| lattice map in Python (`lattice_map_reference`, `transport_rows_reference`): the native kernel declines a split `CutBoundaryTransport` | `surgical_material_boundary.py` | 8.6 + 5.4 ms/tick | native kernel for the split transport |
| operative substep in Python (`_physical_substep_reference` through `operative_python_substep`) | engine / `native_backend.py` | 4.4 ms/tick | stage ownership transfer (ruling 3) |
| pial band rows (at the 0.25 s interval) | `surgical_live_loop.py` | 2.4 ms/tick average (24 ms per sample) | incremental from the cut journal |
| `state_id` | per commit only (46 calls) | 2.9 ms each | checkpoints only (next unit) |
| verified-cache capture: JSON plus gzip plus sha256 of every state field (`after_step`), packaged sidecar only | `surgical_verified_cache.py` | about 80 ms per commit at p95 (commit install 91 vs 2.5 ms) | encode only the fields that changed |

Native coverage of the worker's own time (tottime): 4.0 % inside the `resectionlab` native extensions, 15.2 % in
NumPy C, 19.8 % in other C (12.5 % of it is `marshal.dumps`), and 61 % in Python. The native crossings per tick are:
`canonical_json_digest` 59, `bindings_unchanged` 34, `function_identities` 9.7, `capsule_chunk` 2.9 and
`copy_engine_graph` 1.8.

Memory: RSS fell from 1.43 GB after the open to 0.82 GB at the end of the run. From the first quarter of the run
to its end, RSS changed by −289 MB over 2001 ticks, so the run shows no growth.

#### The episode stream completed and the episode in the desktop controls (December 12)

Two units land together: the Python stream publishes what the renderer and the controls lacked, and the desktop
runs revision-3 practice as one persistent episode. The wire layouts are in
[the stream contract](../episode-stream-contract.md). The integrated configuration still declares stepping revision
2, so this path is reached with the stepping choice "Revision 3 · persistent episode, world clock 40 Hz".

Status at the close of the branch: the gates are not met on this path (about 24 ticks per second in the app
under load against 40, matched response p95 229 to 274 ms against 100). No app session was recorded after the
review fixes below, so their effect on response and stale geometry is not measured.

##### Stream additions (Python)

The sidecar's single writer applies mailbox commands between ticks. An accepted input receives a positive sequence number scoped to the episode. Goal events use that number to correlate results with inputs. A cancelled goal names the cancel or stop sequence and retains the creating sequence as `setSeq`.

The engine records combined controlled or idle intervals. The checkpoint period is 2 simulated seconds. Activate, deactivate, hold, release, exchange, a controlled/idle change, save and stop also delimit runs. Only sampled goal changes appear in `goalRows` on the history receipt, with one row per hand and tick and only changed target parameters. The state ID still comes from the engine at recorded checkpoints. A cold restore reconstructs checkpoint IDs from the recorded controls. Verified cached history retains goal provenance.

POSE keeps its existing slot size and carries the per-control outcome class plus contact and contact-stop bits for each hand. These flags use the current tick's attributed outcome. The existing accumulated contact ledger has no hand attribution for stationary contact. The `started` event carries the scene's exchange catalogue, accepted parameter bounds and the two slots' parameter overrides.

A requested view carries a display ID for its captured revision. The writer hands a detached fork to the display worker. Full and potentially expensive projections use a spawned process with one private copy of the trusted scene and the exact captured tick. Slot, fragment and ID-only requests can run directly on the display worker. One request can run at a time and the newest waiting request replaces the preceding one. The same worker publishes exact sampled fluid pools, fluid bodies, bleeding, lumen, wounds, fragments, thermal state and cuts on the ordered JSON lane. Samples with unchanged dependencies bypass the builder. Vessel lumen updates have a 1.5 simulated second interval, based on their measured 25.7 ms mean sample cost on the late CTRL_1277 state. Other derived fields use 0.25 simulated seconds. The writer skips a sample while the display worker is busy. A field may send a replacement or patch, and the worker samples the committed endpoint before the terminal receipt. Fragment IDs are episode-scoped. Their positions are physical RAS offsets. All these publications project simulator state or model estimates and preserve the source's provenance and unavailable values.

FIELD id 6 carries the material-boundary rows as keyed U32. The start metadata declares the mask layout or the label-wall layout, the physical grid and the number of words per row. The label wall puts the current material and vacant rows together with the contact builder's carrier bytes. The writer uses dirty journal results when it holds a valid cursor. The journal survives accepted transitions and the rollback of a generated contact stop with the current material journal hooks. A lost cursor produces a detached, bounded rebuild and retains the revision of that capture. Wall and transport data can therefore lag POSE while the workers catch up. The teardown sends the exact endpoint wall and digest. The integrated configuration needs no new declaration.

In the first late CTRL_1277 recording, 1,729 ticks ran at 33.15 ticks/s. Tick cost averaged 23.65 ms with 50.20 ms at p95. The wall used 726.31 record bytes per tick. Its 8,492 decoded endpoint rows and digest matched the ordinary material view. The saved position 353 reopened at the same state and history through both the verified cache and independent cold replay.

The paired `label-net-v1` proof on the late case ran at 22.99 ticks/s with the wall record and 23.23 ticks/s with it disabled. Tick mean and p95 were 35.31 and 74.41 ms with the wall, and 36.52 and 74.39 ms without. The wall-on decoder matched all 30,899 endpoint rows and their digest. Four journal calls returned changes and the fallback did zero work. Journal samples reached 1.69 s at p95, so the current label path can pause publication visibly. The writer advanced 691 ticks during a 32.49 s full subprocess view request. The response describes the exact revision captured when the request began.

The generated contact-stop trace retained the cursor with the rollback hooks. Contact-stop performance on late CTRL_1277 remains unmeasured. The native runs refused the deeper move on an older lattice binding, and the separate reference-path run timed out waiting for a cut goal.
