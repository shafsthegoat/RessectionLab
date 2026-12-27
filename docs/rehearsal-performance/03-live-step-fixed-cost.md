# Rehearsal performance · Live step fixed cost (November 30, later)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Live step fixed cost (November 30, later)

Profile of a held live step before this change (`live2/step_profile.py`,
headless bridge, late state, revision 2 at 40 Hz, 18 held steps, wall-clock
spans median / p95 ms; spans nest; `prof-spans-r2-clean.log`, cProfile in
`prof-cprofile-r2.log`):

| Piece | ms |
| --- | ---: |
| Bridge dispatch (whole step, before encoding) | 181 / 229 |
| Engine step | 122 / 136 |
| — world ticks and physics (`_execute`) | 84 / 99 |
| — scene metadata proofs (`require_cache_source`, 11 marshal encodings of 2.6 ms; 8 in the step, 3 more in the view) | 21 + 8 |
| — state id (one digest; `observations` 15.5 of it) | 22.6 / 22.7 |
| — `metrics()` (physics and vascular metrics 4.9, removed volumes 1.8) | 7.2 / 7.3 |
| — fork, receipt copies, validation, finalisation, native prepare | 3.6, 3.5, 0.1, 0.1, 0.1 |
| View build (`build_view`) | 54 / 102 |
| — `displayFieldPoolsV1` | 13.8 |
| — `vesselLumenV1` (rebuilt and found equal on every revision-2 step) | 12.8 / 57.8 |
| — physics descriptor (vascular descriptor: full-volume label count, profile copy) | 8.5 |
| — `operativeExposureV1` summary (found equal on every held step) | 6.6 / 8.0 |
| — `sourceVacancyV1` (the only costly display field) | 5.6 |
| — comparisons with the client's value | 1.7 |
| JSON encoding | 2.2 |

What changed (each optimisation keeps its reference path):

- **Scene metadata proved once per action** (`surgical_scene.metadata_scope`,
  `scene-check-scope`). The first check of a scene in an engine action or a
  live bridge step encodes its metadata. Later checks of that action reuse
  that proof. The scene is proved again before any foreign check callback
  and at the end, so an edit still fails the action before its result
  leaves. The desktop's own cancellation check is recognised by code
  identity. A live step now makes 2 proofs instead of 11.
- **Ledger entry bytes reused in the state id** (`digest-ledger-cache`, live
  sole-writer steps only). An entry of an append-only ledger that is the very
  object encoded in the previous step keeps its canonical bytes. The hashed
  byte stream is unchanged.
- **Removed volumes from counts** (`metrics-counts`). The per-label and
  target volumes come from label counts and a table of sequential additions.
  The values are bit-identical to the per-cell sums.
- **Built fields carried when their inputs did not change**
  (`surgical_view_delta`). The audited reads of each builder are listed in
  the module. They were checked by reading each builder and by poisoning
  every other state key (`surgical_view_audit`,
  `tests/test_surgical_view_dependencies.py`). `displayFieldPoolsV1` reads
  `patientPosition` and `fluid`. `vesselLumenV1` reads four keys plus the
  vascular segments of `consequence_evidence`, compared as canonical JSON,
  which costs 2.6 ms instead of 12.8 ms. `operativeExposureV1` is rebuilt
  unless every changed key is one that no reachable function reads.
  `sourceVacancyV1` follows the engine's occupancy key and is carried with
  the new state id. The physics descriptor changes on every held step
  through its vascular summary, so it is always rebuilt.
- **Sub-field patches.** A changed dict field (lumen, physics, exposure,
  vascular graph, bleeding, CUSA, pools, metrics, fluid) is sent as path
  edits when they are under half its size. The renderer copies only the
  edited containers.
- **`removalFieldV1Changed`**, for the viewer. These are the source cells
  whose removal-field row changed since the base.

Exactness:

- Frozen workloads A (120 from source), B and D reproduce every recorded
  state id (`live2/ids.log`).
- A recorded live sequence (19 revision-2 and 18 legacy steps) replays
  through `engine.step`, with every reference path, to the same state ids
  (`live2/ids-replay.log`).
- On 18 held and 9 committed steps per law, the view rebuilt from deltas
  equals the full view field for field (`live2/verify-*-a.log`).
- Generated-case tests: `tests/test_surgical_live_step_cost.py`,
  `tests/test_surgical_view_dependencies.py`.

Headless after the change, held steps:

| Arm | Dispatch ms | Reply KB |
| --- | ---: | ---: |
| R2 40 Hz, before | 182 | 184 |
| R2 40 Hz, suction apply | 60–119 | 64 |
| R2 40 Hz, CUSA advance | 119 | 67 |
| R2 40 Hz, CUSA apply | 96 | 65 |
| Legacy (reply before: 600 KB) | 71–143 | 64–67 |

Hidden harness after the change (`live2/run-arms.sh`, `run-field.sh`,
`summary.json`). The protocol is as above. The removal-field arm declares the
field through the new checkbox and adds a committed move into the tumour
before the CUSA holds. The renderer bundle included the rendering agent's
uncommitted viewer edits of the time. Values are held-tick median / p95 ms.
Admission is response-to-fence less the main-to-renderer IPC and the merge.

| Arm, size | Engine | View + encode | Transport | Main → renderer | Merge | Reply KB | Admission | Held tick input-to-visible | Simulated s / wall s | World ticks / s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Legacy, 1440 × 900 | 47 / 90 | 36 / 75 | 1.4 / 2.0 | 2.7 / 3.1 | 0.1 / 0.2 | 64 | 37 / 45 | 130 / 184 | 0.39 | — |
| R2 40 Hz, 1440 × 900 | 57 / 107 | 17 / 30 | 1.4 / 1.7 | 2.7 / 2.9 | 0.1 / 0.2 | 64 | 36 / 47 | 123 / 164 | 0.43 | 17.2 |
| R2 40 Hz + field, 1440 × 900 | 72 / 95 | 33 / 97 | 1.5 / 2.0 | 2.8 / 3.3 | 0.2 / 8.7 | 64 | 296 / 342 | 421 / 490 | 0.25 | 9.9 |
| Legacy, 1050 × 720 | 48 / 80 | 37 / 80 | 1.5 / 2.0 | 2.8 / 6.2 | 0.1 / 0.1 | 64 | 38 / 45 | 139 / 174 | 0.39 | — |
| R2 40 Hz, 1050 × 720 | 54 / 110 | 17 / 29 | 1.4 / 1.8 | 2.7 / 3.1 | 0.1 / 0.2 | 64 | 32 / 38 | 112 / 153 | 0.44 | 17.4 |
| R2 40 Hz + field, 1050 × 720 | 70 / 108 | 32 / 106 | 1.5 / 2.2 | 2.7 / 15.4 | 0.2 / 8.9 | 64 | 290 / 342 | 410 / 491 | 0.25 | 10.0 |

Every held tick was a delta reply (32 of 32 per arm), and none was dropped.
The before rows are in the table above: held-tick input-to-visible was
184 / 224 ms (revision 2) and 203 / 244 ms (legacy).

The field arm's held CUSA ticks changed `cusaV4` on every step but took no
sub-sample at the control's default settings, so `removalFieldV1Changed` was
empty. Its renderer admission (about 290 ms) is the viewer's handling of a
field-declared state; that belongs to the rendering side. In the headless
probe, with the recorded CUSA settings and the tunnel apply, each held advance
tick named 4–8 changed rows, dispatched in 124–179 ms with a 69 KB reply
(`live2/field-probe.log`).

Gates:

- **Held-tick input-to-visible under 100 ms p95: not met.** It is 153–184 ms
  without the field.
- **At least 30 physical updates per wall second: not met.** The held
  sequences reach 4.8–5.5 substeps and 17.2–17.4 world ticks per wall
  second.

Remaining budget, revision 2 at 40 Hz, 1440 × 900, median / p95:

- engine 57 / 107 ms: world ticks and physics, which are physics-module
  owners' work; the engine and bridge side is about 35 ms of fixed cost
  removed here;
- view and encode 17 / 30 ms (engine and bridge: the physics descriptor and
  the remaining compared fields);
- transport, IPC and merge 4 ms;
- renderer admission 36 / 47 ms (rendering agent).

The engine's own p95 already exceeds 100 ms on CUSA advance ticks.

### Live simulation loop (November 30, later)

Before this change, each held tick was one round trip: input, bridge step, reply, viewer admission, then the next
tick. The simulation could advance only as fast as the whole chain. The opt-in loop
(`src/resectionlab/surgical_live_loop.py`; **Live simulation loop** under **Hold controls**, revision 2 only)
separates simulation, input and display:

- **Simulation.** While a control is held, the sidecar steps quanta of 0.1 s back to back (4 world ticks at
  40 Hz). Each quantum is one ordinary checked `move` or `apply` toward the held direction, the action a held
  step sends. It goes through the bridge's live step, so guards, refusals, injury, recording, state ids and the
  deferred archive commit are unchanged in kind. No quantum starts before its simulated start on the wall clock.
  An overrun is never shortened or dropped: the loop falls behind and records its simulated-time lag.
  0.05 s quanta were slower, because each action has a fixed cost of about 35 ms (state digest, scene proofs,
  metrics). Headless, with CUSA advance, they gave 17.6–24.4 world ticks per second against 32.5 for 0.1 s
  quanta (`probe-*.log`).
- **Input.** The desktop sends `liveInput` messages at any time: intent, release, stop and acknowledgement. The
  sidecar's reader thread answers them while a quantum runs. Each quantum samples the newest intent at its start
  and records that input's sequence number. Release ends the loop after the current quantum. A refusal, partial
  action, contact stop or engine limit ends it with the held control's rule and reason (`hold_stop`). Eight
  simulated seconds also end it.
- **Display.** A quantum's reply is not built (`surgical_bridge.QuietStep`). When the viewer has admitted the
  last shown state, the desktop acknowledges it. The loop then builds the newest state as a delta against that
  state. Its base engine is an earlier engine of the loop's own lineage (`surgical_view_delta.in_lineage`).
  States in between are recorded. At most one submitted state is unacknowledged at a time. The newest unsent
  state replaces earlier unsent states. The delta is computed directly against the state the desktop holds. The
  reconstructed view equals the full view of the newest state for any skip pattern, and `changedFields` names
  every field that differs from it. The view is built on the simulation's thread. While the loop is behind real
  time, it sends a new state at most every 0.2 s. The first state that sampled a new input is sent as soon as the
  desktop is ready. After physics stops, the loop waits up to 12 seconds for an outstanding display
  acknowledgement before sending a newer endpoint. The endpoint also requires its own acknowledgement.
  A timeout or interruption records the pending quantum and state ID. The renderer then requests an ordinary
  full endpoint inspection. The verifier records that handoff and its fence separately, including when the
  inspected endpoint and the pending streamed state share an ID.
- **One writer.** The engine is Python and holds the GIL, so a second thread would only interleave. The loop
  therefore runs as one job on the bridge's single numerical worker (`BridgeRuntime._work_live`), and every engine
  read and write happens there. `liveInput` touches only the loop's mailbox. Any other request first stops the
  loop, including save, seek, inspect, another case or a cancel. It is queued behind the loop's job on the same
  one-thread executor, so it runs after the current quantum and the final state. There is no second thread that
  calls the session. The test counts concurrent `BridgeSession.execute` calls (`tests/test_surgical_live_loop.py`).
- **Fallbacks.** A rejected or non-deferred step is answered in full by the ordinary path and ends the loop. A
  base the bridge cannot match gets a full reply with a new token. Any request between loops drops the base and
  the lineage (`flush_before`).

Measurement (`loop/run-arms.sh`, `loop/live/summary.json`). Hidden harness, revision 2 at 40 Hz, the late
CTRL_1277 state as above. Both paths ran the same timed input: 2 s holds of suction apply, CUSA advance and CUSA
apply, with the recorded run 8 CUSA settings (1, 0.5, 2 mL/min, 1). The descent ended with the tunnel apply. A
withdrawal and re-entry followed. Each hold is a trusted press and release.

- Simulation is measured from the first request to the last reply (request/response) or from loop start to end.
  Lag is per quantum, in ms (median / p95 / max).
- Display counts states admitted to a GPU fence per second, and states skipped.
- Press is the trusted press to the fence of the first state that sampled it. Stop is the trusted release to
  the fence of the final state. Sample is each shown state's quantum start (or tick request) to its fence.
- Percentiles use the nearest rank. With three holds per arm, the press and stop p95 is the maximum.

| Path, size | Quanta / s | World ticks / s | Sim s / wall s | Lag ms | States shown / s | Skipped | fps (GPU ms) | Press ms | Stop ms | Sample ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Request/response, 1440 × 900 | 4.5 | 17.8 | 0.44 | — | 4.1 | 0 | 73.1 (7.0 / 8.6) | 398 / 866 | −16 / −16 | 132 / 397 |
| Loop, 1440 × 900 | 8.9 | 35.4 | 0.88 | 56 / 278 / 338 | 5.1 | 22 | 65.6 (6.7 / 9.7) | 368 / 440 | 245 / 337 | 132 / 438 |
| Request/response, 1050 × 720 | 5.1 | 20.2 | 0.51 | — | 4.7 | 0 | 64.4 (6.7 / 9.2) | 350 / 447 | −5 / 36 | 115 / 363 |
| Loop, 1050 × 720 | 8.9 | 35.8 | 0.89 | 30 / 315 / 389 | 5.1 | 23 | 65.2 (6.5 / 9.2) | 345 / 409 | 256 / 376 | 124 / 418 |
| Loop + removal field, 1440 × 900 | 9.4 | 37.7 | 0.94 | 20 / 181 / 187 | 3.6 | 35 | 82.9 (6.9 / 8.1) | 777 / 811 | 374 / 721 | 114 / 830 |

Press latency per hold (suction, CUSA advance, CUSA apply) on the loop was 128, 440 and 368 ms at 1440 × 900. With
the field it was 119, 811 and 777 ms. The request/response stop is negative or near zero because releasing a
held step cancels the tick in flight: the last motion shown predates the release, and the tick's work is
discarded. The loop instead finishes its quantum and shows it. Its stop latency is that quantum plus one admission.

The renderer's admission of a cutting CUSA state is the largest single cost. Reply received to fence is
40 / 265 ms on the loop (median / p95), against 37–48 ms for suction states. It is 656 ms at p95 with the
field declared. The loop's own view build is 19–23 ms median and 49–58 ms p95. During the rendering hold the camera
moves every frame and live states wait for admission: 2 of 21 states were shown in 3.6 s, on both paths. That
hold measures fps only.

Replay proof (`loop/replay_saved.py`, `script-*.log`, `realtime.log`):

- A scripted loop session ran headless. Its input was bound to quantum indices: release at quantum 20 of each of
  three holds. The session had 70 actions, 60 of them quanta. It was saved, and a fresh process replayed it
  through `engine.step`, using the reference implementation of every live-step optimisation. Every recorded
  state id matched. The saved package's episode actions equal the recorded ones, and its endpoint is the
  replayed final id.
- A second run of the same script gave identical state ids.
- A wall-clock session (66 actions, release on a 2 s timer) also replays to every id. With wall-clock input, the
  quantum that samples a release depends on timing: that run's CUSA advance hold ran 16 quanta, against 20 in the
  scripted runs. The recording replays, not the input timing.
- Frozen workloads A (120 from source), B and D reproduce every recorded state id (`loop/ids-run.log`).

Gates:

- **At least 30 physical updates per wall second: met on the loop.** It ran 35.4–37.7 world ticks per wall second
  in the app and 30.7–39.9 headless (`realtime.log`). Request/response ran 17.8–20.2. Simulated seconds per wall
  second rose from 0.44–0.51 to 0.88–0.94. The loop is still behind real time on CUSA advance, where one
  0.1 s quantum costs 93–115 ms in the engine.
- **30 fps: met** (64–83 fps while stepping).
- **Input-to-visible p95 under 100 ms: not met.** Press is 345–440 ms median / p95 without the field, and
  sample-to-visible is 124–132 ms median. Three costs bound it:
  - the first quantum, 60–115 ms of engine time (physics and engine owners);
  - the view build of the shown state, about 20–50 ms (bridge view fields);
  - renderer admission of a cutting state, 160–260 ms (rendering agent). A display skip cannot remove this cost.

The loop removes the round trip from the simulation rate. It does not make any single state faster to show.

Whole-cell removal was unchanged by the held strokes headless: 5,017 cells, and 5,018 in one scripted run. The
field arm changed removal-field rows. Memory was short during the runs (about 4 GB free, swap in use), and engine
quanta in the app ran slower than headless (suction 55–80 ms against 55 ms). Not done:

- Direction changes during a hold. The protocol and tests cover them (scripted intent changes), but the hold
  buttons have no in-hold direction input, so none was measured in the app.
- A mouse or keyboard pose-target control. The loop accepts `pose` intents, but no desktop control sends them
  yet.

### Tiered renderer admission (November 30, later)

The live loop above was bounded by the renderer: admitting a cutting CUSA state blocked the main thread for
160–260 ms (656 ms p95 with the removal field), so the desktop acknowledged late and the loop skipped most
states. A renderer CPU profile of the field arm (`render-live/baseline/…/profile-held-cusa-advance.cpuprofile`)
put about 90 % of that in liquid layers: the wet coat (`fluidCoat`, about 300 ms per state, rebuilt on every held
CUSA state and again on every field-wall result) and the cavity floor it reads (`fluidFloorGeometry`, 100–200 ms
on the field wall), neither of which is drawn when liquid bodies are, plus the liquid bodies themselves
(`liquidBodies`, about 90 ms when irrigation changes the ledger).

Admission is now tiered (`desktop/src/viewer/README.md`, "Admission is TIERED"): the immediate tier (tools,
activation, HUD, exposure, films, the field diff, liquid-level uniforms) runs with the state; the wall's chunk
re-extraction and the legacy liquid bodies run in workers for the newest state only and are swapped in when
ready; the coat and its floor are built only where no liquid body is drawn. After the deferred queue drains the
picture is exactly a synchronous build of the newest state (`liquidAdmission.test.mjs`, and the wall's
incremental-equals-full test); stills wait for the drain.

Hidden harness, loop on, revision 2 at 40 Hz, removal field declared, recorded CUSA settings with the tunnel
apply (`render-live/run-live.sh`; `render-live/{baseline,tier1,after}/…/live.json`). Per hold of 2 s: states
shown (all states the loop sent were shown; the loop skips the others itself, at most one state every 0.2 s
while behind real time), receipt-to-visible and sample-to-visible median / p95 ms, synchronous admission of a
shown state, the deferred tier's pending window (state admitted to drained) and world ticks per wall second.

| Hold, size | Build | Shown / s (skipped) | Press ms | Stop ms | Admission ms | Receipt → visible | Sample → visible | Pending window | World ticks / s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CUSA advance, 1440 × 900 | before | 1.5 (18) | 880 | 817 | 406 / 448 | 703 / 745 | 879 / 908 | — | 33.4 |
| CUSA advance, 1440 × 900 | after | 4.2 (7) | 187 | 155 | 13 / 15 | 45 / 54 | 195 / 260 | 118 / 139 | 30.1 |
| CUSA apply, 1440 × 900 | before | 1.7 (17) | 832 | 447 | 410 / 439 | 447 / 741 | 585 / 875 | — | 36.6 |
| CUSA apply, 1440 × 900 | after | 4.7 (10) | 167 | 157 | 12 / 15 | 44 / 69 | 165 / 239 | 73 / 97 | 37.7 |
| Suction, 1440 × 900 | after | 9.5 (1) | 138 | 99 | 14 / 15 | 43 / 50 | 125 / 142 | 0 | 40.0 |
| CUSA advance, 1050 × 720 | before | 1.7 (17) | 829 | 768 | 380 / 418 | 673 / 681 | 820 / 832 | — | 34.9 |
| CUSA advance, 1050 × 720 | after | 4.3 (7) | 179 | 126 | 13 / 14 | 42 / 65 | 186 / 265 | 123 / 143 | 30.5 |
| CUSA apply, 1050 × 720 | before | 1.8 (17) | 802 | 427 | 390 / 399 | 443 / 673 | 568 / 801 | — | 38.2 |
| CUSA apply, 1050 × 720 | after | 4.7 (10) | 165 | 150 | 13 / 15 | 42 / 54 | 160 / 221 | 72 / 88 | 37.9 |
| Suction, 1050 × 720 | after | 9.5 (1) | 130 | 104 | 12 / 14 | 38 / 44 | 116 / 136 | 0 | 39.9 |

Rendering while the scope moves every frame: 82–83 fps, GPU 6.9–7.0 / 7.9–8.3 ms (median / p95), unchanged.

- **States shown per second equal states sent: met.** No state the loop sent waited on admission; the remaining
  skips are the loop's own display cap while it is behind real time. Showing more states costs the loop view
  builds on its simulation thread: CUSA advance ran 30.1 world ticks per wall second against 33.4 before.
- **Deferred-tier completion under 150 ms p95 for a cutting state: met** (88–143 ms; the wall worker).
- **Input-to-visible p95 under 100 ms: not met.** Press is 165–187 ms median: the first quantum (60–115 ms of
  engine time), the view build (20–50 ms) and receipt to visible (about 45 ms, of which 13 ms is admission and
  the rest the React commit, one frame and the fence poll). The renderer's share is no longer the largest.
- Level-surface liquid (fluid law 2), 360-frame orbit on the settled a1243 bundle (frozen studio, legacy bodies →
  level surfaces): 1440 × 900 GPU 8.07 / 12.61 → 8.80 / 13.48 ms, 39.5 → 39.8 fps; 1050 × 720 8.29 / 11.66 →
  8.01 / 12.42 ms, 39.5 → 39.6 fps. The GPU p95 gate (12 ms) is exceeded on that state before and after.
- The camera-orbit hold still shows 2 of 22 states (as before the change): with the viewing angle set every
  frame, states are not shown until the orbit stops. Not investigated.
- **Fluid law 2 live (November 30, render-finish).** With the law declared the delta merge in the renderer took
  145–190 ms per CUSA state (`render-live/law2/…/live.json`): `applyViewPatch` copied every container on an
  edited path once per op, and a law-2 state patches about a thousand cells of `fluid` (quadratic; 5.7 s for
  1,500 ops on a 12,000-cell dict in a micro-benchmark). Each container is now copied once per patch (4.5 ms in the
  same benchmark); no wire change. Same harness, loop on, revision 2 at 40 Hz, removal field and fluid law 2,
  recorded CUSA settings with the tunnel apply, tip camera (`render-finish/live/`, no frames captured):

| Hold, 1440 × 900 | Build | Shown (skipped) | Press ms | Stop ms | Merge ms median / max | Receipt → visible | Pending window |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CUSA advance | before | 6 | 389 | — | 175 / 186 | about 220 | — |
| CUSA advance | after | 9 (6) | 209 | 216 | 0.7 / 0.9 | 39 / 82 | 120 / 145 |
| CUSA apply | before | 7 | 393 | — | 154 / 166 | — | — |
| CUSA apply | after | 9 (7) | 210 | 85 | 0.7 / 0.8 | 52 / 63 | 2 / 12 |
| Suction | after | 17 (4) | 191 | 112 | 0.1 / 0.8 | 41 / 64 | 0 / 14 |

  At 1050 × 720 (frames captured): advance 209 / 214 ms press / stop, receipt → visible 37 / 78; apply 218 / 116,
  52 / 67. Receipt → visible p95 is still over 60 ms on the cutting advance (the React commit and one frame; the
  wall worker's pending window is separate). Rendering while the scope moves: 83 fps, GPU about 7 ms median.
- Level liquid after the domain change, 360-frame orbit, 1440 × 900 frozen studio: a1243 law 2 GPU 9.23 / 13.43 ms
  (before 8.80 / 13.48), 39.3 fps; i1680 8.81 / 10.99 ms, 38.2 fps (no earlier figure on that bundle). The march
  now ends once under 0.4 % of the light comes back; the 12 ms p95 is still exceeded on a1243.

The live delta now keeps hydrostatic body records when an instrument moves without changing the liquid inventory.
The body builder also reads occupancy and the law's ledger, so a delta under fluid law 2 rebuilds it even when
the cell volumes match. Sparse face connectivity replaces the Python union loop for display pools.
`RESECTIONLAB_REFERENCE_PATHS=field-pool-connectivity` selects the previous implementation. The two paths
produce identical pool ordering, levels and volumes in the anisotropic-grid comparison. Neither writes engine state.

### Direct live manipulation on the stage 6 recording (December 1)

The production Electron verifier resumed `integrated/run1/stage-6-controlled.ressectionlab` at action 1,726
(`559780e2…`) on the source-backed EDEN2020 CTRL_1277 fixture with a synthetic lesion. It used the source
surfaces, stepping revision 2 at 40 Hz, 0.1 s live quanta, the declared sub-cell removal field and fluid law 2.
The two viewports used the same production build and engine module digests on an M2 Pro with 16 GiB at DPR 1.
The original warm-only open returned `CACHE_MISS`, then **Resume saved state for practice** returned the saved
checkpoint in 2.9–3.1 s and admitted it with settled source surfaces in 33.1–34.1 s from the resume click.
This was an unverified saved-state resume. Cold replay and verified warm-open receipts are separate from the
gesture timings below.

The right hand used the checked dry-wall approach in `steer-plan.json`, with a 12 mm microscope field at 16°
tilt and azimuth 150°. Trusted pointer input took the manipulation pad through six alternating 7 px moves.
Holding W advanced the inactive tool, Space changed the same live gesture to an active cut, and S reversed the
motion after the act key was released. The CUSA was withdrawn and parked at a checked exterior pose before the
left Frazier entered on the recorded 1,717–1,720 approach. A separate Space hold applied suction at fixed pose
with 0.5 vacuum and 40 mm³/s set flow. Its microscope field was 18 mm. The first compact suction probe recorded
`INVALID_SUCTION_TRACTION_SHIFT_REVISION`. The wire normalizer now preserves the integer revision required by
the ordinary action contract, and both subsequent runs accepted suction.

Each input latency starts at the trusted DOM event timestamp. The accepted-state endpoint ties a completed
GPU fence to the sampled intent and looks for the first motion in the requested direction relative to the
preceding admitted frame. The pose-crossing endpoint measures signed displacement from the last pose visible
before the input. The view can already have moved farther forward while the reversal command waits, so the
two fences can differ. The legacy input metric used the pre-input pose test for motion and the first committed
apply for Space. Space still uses its first committed apply for the accepted-state endpoint. The settled-field
time requires a completed frame after the deferred wall or liquid work for that state. The median and p95 use
nearest rank. With nine matched CUSA inputs per size, p95 is the largest observed latency. FPS counts
submitted frames across the gesture.
World ticks count physical updates within the sidecar loop, and the loop's wall time includes its input and
display pacing. Neither quantity substitutes for visible state delivery.

| CUSA with frame capture off | Accepted input p50 / p95 (ms) | Legacy input p50 / p95 (ms) | Apply → recorded / settled (ms) | Reverse direction / pose crossing (ms) | FPS | World ticks per wall s | Sim s / wall s | Sent and fenced (skipped) | Removal |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1440 × 900 | 205 / 663 | 205 / 934 | 224 / 514 | 663 / 934 | 22.3 | 17.7 | 2.10 / 4.74 | 16 / 16 (5) | 1,099 sub-samples, 10 whole cells |
| 1050 × 720 | 203 / 640 | 203 / 640 | 241 / 501 | 640 / 640 | 22.6 | 18.7 | 2.20 / 4.70 | 17 / 17 (5) | 1,070 sub-samples, 10 whole cells |

For CUSA, DOM event to first dispatch p95 was 12.8 / 20.2 ms at normal / compact, and the first simulation
sample p95 was 192 / 82 ms. GPU timer p95 was 13.6 / 12.0 ms, and frame interval p95 was 136 / 128 ms.
Apply quantum median / p95 was 199 / 372 ms at normal and 200 / 357 ms at compact. Reply receipt to fence
median / p95 was 47 / 397 and 49 / 367 ms. Deferred admission was 7 / 273 and 6 / 249 ms over the sent states.
Release to the terminal fence was 90 and 108 ms. The trusted gesture and accepted-state delivery are established
at both sizes. The measured CUSA runs exceed 100 ms p95 and fall below 30 rendered frames and 30 world ticks per
wall second.

| Frazier with frame capture on | Apply → settled (ms, one press) | FPS | World ticks per wall s | Sim s / wall s | Sent and fenced (skipped) | Liquid volume change (mm³) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1440 × 900 | 373 | 10.9 | 27.0 | 1.80 / 2.67 | 10 / 10 (8) | 1,334.36 → 1,318.55 (−15.81) |
| 1050 × 720 | 247 | 13.6 | 28.6 | 2.00 / 2.80 | 12 / 12 (8) | 1,334.37 → 1,318.58 (−15.79) |

The filmed Frazier numbers include capture overhead. The matched pairs show the central dry wall receding
after the CUSA, and a band of tissue exposed along the upper-right pool edge after Frazier suction. The clear
CUSA stills show the tool outside the view and have identical accepted optical camera values before and after
within each viewport. Full-window stills show focus on the manipulation pad at each size. The earlier filmed
CUSA probes recorded 934 and 923 removed sub-samples, and their separate build and timing receipts remain with
the films. The compact mixed run persisted and logged its passed functional receipt, then hung during Electron
shutdown. The verifier-owned process was terminated after capture, so the job status records a nonzero exit.

The owner's drive holds the plan, raw states sampled by the live loop, stills, films and checksums under
`qc/engine-continuation-20261201/live/`. `steer-{1440,1050}-final/live.json` and
`mixed-production-summary.json` contain the mixed-arm receipts. Each final run includes
`frames/tip-clear-before.png`, `frames/tip-clear-after.png`, `frames/suction-before.png`,
`frames/suction-after.png`, `frames/cusa-focused-app.png` and `suction.mp4`. The CUSA films are
`steer-{1440,1050}-film/cusa.mp4`.

The wide-window receipt independently replayed from the saved action-1,726 checkpoint. All ten ordinary setup
and withdrawal actions and 39 live quanta matched their recorded state IDs. All 26 completed instrument frames
matched the engine's pose, removed cells and sub-sample count, and the recorded body IDs, levels and volumes
at the renderer's reporting precision. The physical clock also matched at each quantum. The verified suffix
ended at `sha256:745366ff5daf51754fadc0a7824c079a7332bf6eabeab4a150b37fc9123fbb59`. The endpoint and
implementation fingerprint are in `steer-1440-final/action-oracle.json`.

**Native liquid search on the recorded cut.** Two profiled CUSA actions spent 258 and 260 ms in
the Python priority flood as it found the basin connected to the changing wall. An optional
`_world_cpp` kernel visits the same neighbors, records every occupancy dependency including
downhill outlet probes, and orders equal-height cells by their source ID. Select
`RESECTIONLAB_REFERENCE_PATHS=fluid-priority-flood` for the Python search.

Four fresh, unprofiled replays used the same wide-window input receipt, alternating Python,
native, native and Python. Each arm reproduced all 49 action IDs and the 26 displayed states.
Across the seven CUSA applications, per-run median step time was 235.2 / 236.6 ms with Python
and 196.7 / 197.3 ms with the native search. The respective maxima were 377.4 / 365.8 ms and
290.7 / 295.2 ms. The compact receipt then reproduced 10 ordinary actions, 42 quanta and 29
displayed states. These headless times exclude the bridge and drawing. The runner, immutable
source and all five per-action receipts are in `qc/engine-continuation-20261201/live/flood-ab/`.

**Shifted body occupancy on the recorded cut.** Stepping revision 2 can reuse a private body
overlay when the scenario shift, rounded source-to-raster movements, and cleared status of
every base owner at their destinations still agree. The returned occupancy has its current
cleared mask and independent membership lists. Carried fragments and changed dependencies
take the original guarded path. Select `RESECTIONLAB_REFERENCE_PATHS=shifted-body-overlay`
to rebuild on every call. Alternating the execution order on forks of the same input matched
all 13 paired CUSA action results, 101 recorded action state IDs and 55 fenced displays.
For the five tissue-removing quanta at each size, median engine step time fell from 238.04 to
166.47 ms at 1440 × 900 and from 242.95 to 176.65 ms at 1050 × 720. Time inside occupancy
fell from 43.61 to 10.54 ms and from 46.18 to 11.26 ms, respectively. All 11 warm lookup
attempts during those quanta reused the overlay. One retained memo used at most 5.23 MiB
by a conservative container count that excludes the shared scene labels and shift map.
These timings exclude IPC and rendering. The per-action and aggregate receipts are in
`qc/engine-continuation-20261201/live/shifted-occupancy-ab/`.

**Reuse when a recorded cut removes local displacement pairs.** In the registered
CUSA cut, each measured quantum built five occupancy owners. The rebuild between
warm hits dropped two local displacement pairs while 23,279 rounded operative
body pairs, their cleared base-owner dependencies, and their body assignments
held steady. The remaining local claims are resolved in their original order.
The resolved operative claims are reused when their destinations are disjoint
from the local claims and all original dependencies still agree. Added or
rerouted local pairs, changed rounded operative pairs, competing destinations,
carried fragments, and changed base or material dependencies use the original
guarded path. Warm owners share immutable membership rows until a caller
requests the public mutable memberships. The mutable rows and lookup arrays
remain independent across owners and engine forks.

Four alternating pairs for each recorded wide CUSA cut measured 346.7 → 327.9 ms
for quantum 20 and 361.3 → 344.3 ms for quantum 21. The selectively refreshed
lookup took 10.5 and 10.3 ms in the instrumented passes. Full action results,
all 25 recorded state IDs, and 15 display fences matched. At each measured
quantum, 122,000 or more sampled raster locations matched the original owner,
including ordered shared ownership and the exact moved map. The independent
compact recording reproduced all 35 state IDs and 15 display fences. Four
pairs there measured 382.4 → 359.2 ms for quantum 30 and 394.2 → 361.3 ms for
quantum 31. Both reference switches reproduced the same results independently.
The original eager copy and full overlay refresh are selectable through
`RESECTIONLAB_REFERENCE_PATHS=shifted-overlay-copy,shifted-overlay-soft-removals`.
These timings cover the engine. The paired receipts and pinned comparison
source are in `qc/engine-continuation-20261203/shifted-occupancy/` on the
owner's drive.

**Building the next display after a cut.** The deferred reply now checks scene metadata
once around view assembly. It reuses a vessel-lumen view when the cut spared all its
source wall owners and the other dependencies still match. It sends changed paths for
operator observations, displaced vacancies and hydrostatic bodies when that reduces
the packet size. On the same two recorded stage-6 cutting updates, the median of four
alternating builds per arm fell from 130.0 to 49.8 ms and from 133.7 to 50.0 ms.
The packets fell from 135.0 to 85.8 kB in each case. The preceding update fell from
36.8 to 32.5 ms and from 88.8 to 15.7 kB. Each reconstructed display matched the
full view, including the original state ID. These timings cover view construction
on an already accepted state. The frozen-source wrapper, per-field comparisons and
median timings are in `qc/engine-continuation-20261201/live/cut-view/`.

```sh
live="$HDD/qc/engine-continuation-20261201/live"
asset="$PWD/testcases/outputs/engine-speed-20261130/integrated/run1"
.venv/bin/python scripts/dev_job.py run --name live-steer-normal --kind capture -- \
  env RESSECTIONLAB_REQUIRE_WARM_OPEN=1 RESSECTIONLAB_REHEARSAL_TIMING=1 \
  RESSECTIONLAB_SOURCE_SURFACE_DIRS="$asset" desktop/node_modules/.bin/electron \
  desktop/electron/verify-live-practice.cjs "$asset/stage-6-controlled.ressectionlab" "$live/steer-normal-repeat" \
  --size 1440x900 --stepping r2-40 --removal-field --fluid-law --continuous --plan "$live/steer-plan.json" \
  --stills --frames --frame-ms 100 --film-stroke suction
node desktop/scripts/summarize-live-practice.mjs "$live/steer-normal-repeat"
```

Build the production renderer first. Use `--size 1050x720` and a fresh output directory for the compact run.
Use `--stills` alone for timing with capture off during both gestures.

Replay a captured gesture with the same source checkpoint. Supply `--source` if that file moved and
`--profile-state` with a recorded state ID to profile the action ending there.

```sh
.venv/bin/python scripts/dev_job.py run --kind replay --name verify-steering --wait -- \
  .venv/bin/python scripts/verify_live_manipulation.py "$live/steer-1440-final/live.json" \
  --output "$live/steer-1440-final/action-oracle-repeat.json"
```

#### Same-build repeat with frame capture off

The later 100 ms repeats left capture off during both gestures. Both sizes used the same renderer bundle
(`index-Cck0BFRt.js`, SHA-256 prefix `6423de518b16`), engine and native extension digests, and implementation
fingerprint `f23c655d15a4be9b222fe2723ef86f9800e4ef41ba77295ce9d2b52abc85e056`. The normal-size repeat is
`steer-quantum-ab/arm-100-1/live.json` and the compact repeat is `steer-1050-clean/live.json` in the same HDD
directory. `clean-production-summary.json` has both repeats. Raw receipt SHA-256 values are
`980d68204b6f881bd4324f61d3f719a7e64613ca4cfefb2b5382e3ac69ca8ecf` and
`77085adc165bfa6361fc9c36bcc3a8340989978ba7726c9fa14786cb762d04e0`, respectively.

| Clean repeat | CUSA first direction p50 / p95 (ms) | CUSA FPS / ticks per wall s | CUSA sent and fenced | Frazier settled apply (ms, one press) | Frazier FPS / ticks per wall s | Frazier sim s / wall s | Frazier sent and fenced | Frazier liquid change (mm³) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1440 × 900 | 232 / 627 | 22.57 / 16.25 | 17 / 17 | 333 | 9.98 / 36.84 | 2.40 / 2.61 | 10 / 10 | −15.76 |
| 1050 × 720 | 185 / 566 | 21.91 / 18.42 | 17 / 17 | 202 | 12.79 / 38.90 | 2.50 / 2.57 | 13 / 13 | −15.73 |

CUSA removed 853 and 1,070 sub-samples and cleared 6 and 10 whole cells, respectively. Frazier passed 30
world ticks per wall second at both sizes. The end-to-end simulated-to-wall rates were 0.92 and 0.97.
The compact repeat exited cleanly after writing the receipt.

#### Integrated quiet repeat with terminal acknowledgement

The follow-up used the production `index-1GjdKXJe.js` bundle (SHA-256 prefix `bc5759983e57`) and
engine implementation `721a3f183d7bcbe9d5da769744901d4d08da0f1541a544d5fcd16e76d5fbc236`. The
source file, resumed action 1726, CUSA starting state and input plan match the earlier quiet pair.
Frazier used the same placement plan after each run's actual CUSA cut. Its complete starting state IDs
differ from the earlier pair. Screenshot capture and profiling were off throughout these gestures.

| Viewport | CUSA direction p50 / p95 (ms) | CUSA crossing p95 (ms) | CUSA FPS / ticks per wall s / simulated s per wall s | CUSA sent / fenced | Frazier settled apply (ms) | Frazier FPS / ticks per wall s / simulated s per wall s | Frazier sent / fenced |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1440 × 900 | 195 / 557 | 878 | 23.92 / 18.07 / 0.45 | 17 / 17 | 219 | 12.79 / 35.09 / 0.88 | 13 / 13 |
| 1050 × 720 | 244 / 552 | 992 | 22.15 / 16.70 / 0.42 | 16 / 16 | 249 | 13.59 / 31.00 / 0.78 | 12 / 12 |

CUSA removed 1,099 and 1,113 sub-samples and cleared 10 whole cells at each size. The first settled
cut arrived at 534 and 538 ms. Frazier aspirated 15.75 and 15.78 mm³. All four terminal streams were
acknowledged, and both processes completed profile cleanup. The saved-state clicks took 34.51 and
33.62 seconds to admission, including 3.77 and 3.22 seconds waiting on the bridge, respectively.
Frazier exceeded 30 world ticks per wall second, with submitted frame rates and simulated-to-wall rates
below the rendering and real-time gates at both sizes.

The receipts and comparison to the earlier pair are in
`qc/engine-continuation-20261201/live/integrated-quiet-plus-oracle-20261201/quiet/` on the owner's drive.

#### 100, 50 and 25 ms steering intervals

The 1440 × 900 trial used the same production renderer, engine module bytes, 40 Hz world clock,
and CUSA starting state for each interval. It ran one pass per interval with capture off during each gesture.
The harness revision changed after 100 ms to add separate Frazier grip recording. The CUSA input sequence
and its starting state matched across all three passes. Eight trusted movement inputs per pass supplied
the timing rows. Space apply has its own row in the receipts. The nearest-rank p95 in each column is the
largest of the eight observations. The original capture timestamps time the commit and GPU fences.
Exact replay provides the before and after tool poses that identify the first in-direction commit,
including states that the renderer coalesced.

| Quantum | First sample p50 / p95 (ms) | First directional commit p50 / p95 (ms) | First directional GPU fence p50 / p95 (ms) | Crosses pre-input pose p50 / p95 (ms) | CUSA world ticks per wall s | CUSA states sent and fenced | CUSA removed sub-samples |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 ms | 6 / 242 | 99 / 371 | 183 / 627 | 183 / 938 | 16.25 | 17 / 17 | 853 |
| 50 ms | 5 / 117 | 63 / 194 | 152 / 800 | 152 / 960 | 13.65 | 17 / 17 | 1,147 |
| 25 ms | 5 / 213 | 52 / 267 | 132 / 577 | 132 / 1,207 | 8.30 | 20 / 20 | 820 |

The shorter intervals reduced the median movement response. The single reversal took longer to cross
the earlier visible pose at both shorter intervals, and physical updates per wall second fell. The desktop
keeps the 100 ms default. The verified suffix shared four ordinary setup actions and matched all 43, 32
and 39 live quanta, including the separate Frazier run at 100 ms. At 27, 17 and 20 GPU-fenced states it
also matched the tool pose, removal counts and liquid quantities at display precision. The replay records
both whole-package fingerprints and the matching engine module hashes. The source checkpoint's earlier
history remains unverified by this suffix replay. The raw receipts, exact replay script and checksums are
in `qc/engine-continuation-20261201/live/steer-quantum-ab/`. `ab-comparison.json` links each movement to its
first matching committed and displayed state IDs.

Four capture-off 100 ms reversals reached the key listener within 0.3 ms and the mailbox within 13.9–24.8 ms.
The first reverse samples started 27.5–242.4 ms after the keydown. In the wide same-build arm the sidecar
sampled an older forward request after the keydown but before the new request arrived. That ordinary move
advanced the tip 0.5 mm and took 226 ms. In the other three runs the reverse request arrived before the
next engine sample. The two compact runs still took 426 and 442 ms from the first reverse commit to the
first directional fence. The preceding sent cut state was admitted in each case, and three reverse states
coalesced while it was pending. `reversal-latency.json` records the mailbox and state timestamps.

#### Full-head Frazier grip and release

The grip verifier used `mechanics-full-head/registered/frazier-contact-ready-v3.ressectionlab` from the
owner's drive. It explicitly resumed action 282 (`ee15f479…`) with the registered source surfaces, the
40 Hz world clock, the mechanics V3 lattice and legacy liquid. The right Frazier was inactive at the
already checked contact point. G engaged grip, one trusted wheel notch withdrew the tip 0.250 mm, and
G keyup recorded ordinary deactivation. The first displaced fence at both sizes carried 0.070126 mm of
recorded deformation for held source cell 1,903,397. The following stationary active quantum reached
0.073677 mm relative to the acquired position. After another 0.10 simulated seconds the released vector
was [−0.023626, −0.006735, −0.023264] mm RAS, with a residual change of 0.008991 mm relative to acquisition.
The terminal state had vacuum off and no held source cells.

| Viewport | Sent and fenced (skipped) | Simulated s / wall s | G-down → activation fence (ms) | Wheel → first directed fence (ms) | G-up → neutral fence (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1440 × 900 | 6 / 6 (1) | 0.70 / 4.77 | 1,109 | 1,758 | 1,250 |
| 1050 × 720 | 6 / 6 (0) | 0.60 / 5.07 | 1,199 | 1,912 | 1,397 |

These filmed arms include capture overhead. The loaded full-window still shows keyboard focus on the pad,
one held source cell, and the operative-field grip indication. The focused optical camera is identical at
acquisition, load and release. The held and released comparison stills also have identical accepted tool
position and orientation. The registered owner triangle projects behind the gray shaft in both comparisons.
A neighborhood mask excluding gray shaft pixels and their three-pixel margin finds 53 and 29 material
pixels changing by at least eight channel levels at normal and compact size. Those changes are outside
the projected owner triangle and the films provide no direct view of that owner's displacement.

Receipts, decoded frame sequences, `grip.mp4`, and the loaded and released stills are in
`qc/engine-continuation-20261201/live/full-head-grip-{1440x900,1050x720}/` on the owner's drive.
`grip-fixed-pose-pixel-check.json` gives the camera projection and mask counts. The optical alternatives
in `grip-oblique-camera-candidates.json` are ranked by clearance from the same loaded tool geometry.
The production viewer then opened the exact loaded fence (`b655dace…`) in the frozen optics harness.
Each of five tool-clear oblique views first hit neighboring cavity owner 1,928,447, 0.266–0.323 mm
in front of the held owner's witness. `frozen-grip-optics/loaded/witness-rays.json` records the actual
displayed surface intersections.
The two `action-oracle.json` receipts independently replayed seven and six live quanta from the exact
embedded checkpoint. Each matched all six fenced views, including held source indices, projected deformation
vectors, the released vector and the inactive neutral terminal. The terminal ordinary action is pathless
deactivation of the owned hand, even when the release revision has no target.

#### Filmed CUSA contact with cut-boundary transport

The declared transport trial used the registered full-head CUSA standoff at action 274 (`0e7adae6…`).
The Desktop explicitly resumed the saved checkpoint and displayed **Cut boundary transport · revision 1**
without a duplicate global error. The checked right CUSA shaft and inactive standoff were already in the
package. Space began ordinary application. Twelve trusted wheel inputs requested 3 mm of axial travel,
Space-up ended application, and an accepted public move returned the tip to the original standoff.

| Viewport | Saved-state click to admission (s) | Space-down to first effect / settled field (s) | Sent / GPU-fenced | Space-up to settled neutral fence (s) | World ticks per wall s | Simulated s / wall s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1440 × 900 | 108.165 | 7.675 / 7.775 | 16 / 15 | 7.568 | 7.88 | 0.197 |
| 1050 × 720 | 78.996 | 7.183 / 7.304 | 15 / 15 | 10.746 | 8.22 | 0.205 |

Both cuts removed 715 quarter-grid sub-samples (11.171875 mm³) and cleared five whole cells. The settled
terminal tip advanced 2.99905 mm at each size and its instrument was inactive. Both arms fenced the 0.75,
1.50 and 2.25 mm checkpoints before release. The fourth checkpoint reached its 12-second wait limit in
both arms. The physically reached position belongs to the terminal fence after release. Wide quantum 66
was accepted and arrived in the renderer at 148,174.7 ms in its navigation clock. It was handed to the
viewer 0.1 ms later and has no recorded GPU fence. The next 47 captured snapshots still showed quantum 57
on both the canvas and panel. They next admitted the neutral quantum 72. The raw verifier exited 2 at
both sizes.

The same accepted tip position, orientation and 12 mm optical camera frame the before and retracted
stills. Both show the new cavity above and to the right of the instrument after retraction. The diagnostic
movies decoded at both sizes from 157 and 172 captured frames. Photograph cadence and the two saved-state
admission times are distinct from the renderer and physics measurements in the quiet late-case workload.
Both Electron processes reached the end of the APFS profile-cleanup trace.

The movies, matching PNGs, and unchanged `live.json` records are in
`qc/engine-continuation-20261201/live/declared-cusa-ready/cusa/{1440x900,1050x720}/` on the owner's drive.
`observed-cusa-evidence.json` in that directory links the matched stills by state and SHA-256 and records
the unfenced quantum, physical counts and release timings. The declared Frazier trial found no retained
owner at the previous grip pose. The alternate geometric search produced candidates but stopped before
submitting them to the public engine guard. This filmed pair establishes CUSA contact and removal under
the declared law. The separate full-head grip films above use the earlier law.

The independent oracle used the frozen film implementation (`f4926a179d45…`). It matched every one of the
73 ordinary live quanta per size and the subsequent checked retraction, including the engine state IDs and
physical clocks. It also checked the recorded tool pose and field counters for all 15 fenced states at each
size. Wide quantum 66 matched as a committed physical action and remained outside the displayed set.

| Exact wide quantum | New sub-samples | Filmed sidecar step (ms) | Direct engine (ms) | Profiled direct engine (ms) |
| --- | ---: | ---: | ---: | ---: |
| 42, first change | 43 | 572.9 | 463.0 | 526.4 |
| 57, middle of the changing quanta | 104 | 702.9 | 526.1 | 662.1 |

The second direct prefix profiled only these two state transitions. The profiles attribute 304 and 334 ms
to the shaft recheck, with pial contact refinement and sparse projection among its nested costs. The
direct and profiled calls omit the film's view delivery and GPU intervals. The two exact oracles, profiles
and timing split are in `qc/engine-continuation-20261201/live/integrated-quiet-plus-oracle-20261201/declared-oracle/`.

The physical pial query now merges the local overrides into the sorted rows of the settled brain shift.
At quantum 42, the median of two paired direct steps fell from 461 to 356 ms. At quantum 57 it fell
from 518 to 407 ms. Ten complete projections retained identical vertex IDs, coordinates and displacement
bounds. All 106 traced contact queries, all 74 wide action IDs including retraction, and all 15 fenced
views matched. `RESECTIONLAB_REFERENCE_PATHS=pial-shift-row-merge` selects the original projection.
The paired timing and oracle are in `live/declared-pial-projection-ab/comparison.json` in the same archive.

The subsequent compact motion frame stores moved RAS and voxel rows once and gathers the queried faces
on demand. Its paired steps were 347 → 316 ms and 432 → 402 ms at the same two quanta. All 74 action IDs,
15 fenced views, 106 contact results and ten complete coordinate frames matched the preceding path.
`RESECTIONLAB_REFERENCE_PATHS=pial-packed-frame` selects its full-array reference.
The read-only cut-owner cache separately reduced repeated topology lookups from 45 to 5 at quantum 42
and from 53 to 13 at quantum 57. Median complete steps in its three-pair comparison were 430 → 424 ms
and 545 → 512 ms. All 52 capsule results per quantum and the 74-action oracle matched. The selector is
`cut-owner-patch`. The stationary operative-body pair cache took 51.1 → 28.7 ms and 88.5 → 84.8 ms
inside shifted occupancy, with all 58 prefix states and clocks checked. Its selector is
`shifted-operative-pairs`. Each comparison used its own matched software pair.

Changing the controller schedule also changes the physical actions. At quanta 42 and 57 a single
100 ms action took 429 and 496 ms of direct engine time. Four 25 ms actions at the same target advanced
the same four world ticks and reached the same tip position. They produced a first result in 157 and
173 ms and took 648 and 803 ms in total. At quantum 57 they removed 105 sub-samples against 104 in the
single action. The normal controller retained its 100 ms action duration. The per-action receipts are in
`live/declared-cut-transport-batch/`, `live/declared-pial-packed-frame-ab/` and
`live/shifted-operative-pairs-ab/`.

At the first brain shift all 229,225 positions changed. Decoding the full packet and updating the registered
cortical mesh, including indexed normals and bounds for 307,210 vertices and 612,742 triangles, took
28.7 ms in the packed implementation against 276.7 ms in the original CPU comparison. Four acquired
states matched byte for byte. When only 861 positions changed on the older grip pair, the delta required
57,107 bytes for the field against 4,890,462 bytes for the full field. Preparing the separate brain-shift
display texture on the first cut fell from 1,649 to 402 ms with identical samples. An acquired late-stage
vacancy gate took 11.16 ms to filter against 29.28 ms for full-line convolution. These isolated CPU
comparisons are archived in `physical-visual-coupling/cusa-wall-cpu/`,
`physical-visual-coupling/brain-shift-cpu/` and `live/cut-view/late-head-1440-cpu/`.

#### Registered CUSA retest after pial and display changes

Both sizes reused the same action 274 checkpoint, twelve wheel notches, four axial milestones and 12 mm
camera. The retest used `index-C81jM79c.js` (SHA-256 prefix `142256209eb9`) and engine implementation
`2a6211d174970e6dcdf807703b6d4ac953a5edc24c23ea797590503e3141422e`. It independently times the first
directionally moving streamed fence for each notch batch, then the fence at its full requested advance.
Completed non-preview GPU frames during the trusted held interval supply the display rate.

| Viewport | First moving fence by batch (s) | First settled field (s) | Held GPU FPS | World ticks per wall s | Simulated s / wall s | Sent / streamed fences |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1440 × 900 | 2.851, 0.408, 1.203, 11.134 | 5.864 | 2.10 | 6.92 | 0.173 | 16 / 15 |
| 1050 × 720 | 2.868, 0.772, 0.986, 8.336 | 5.313 | 1.96 | 7.28 | 0.182 | 15 / 15 |

Each loop advanced 276 world ticks over 6.9 simulated seconds. Loop wall time was 39.91 s wide and
37.93 s compact. The held-input windows used for GPU FPS were 27.61 and 26.59 s respectively.

Both arms cut 716 sub-samples (11.1875 mm³), cleared five whole cells and returned to the initial pose
for the matched cavity stills. Three of four milestones fenced before release, with both inactive terminal
states reaching exactly 3 mm of advance. The compact terminal was streamed and acknowledged 11.394 s
after Space-up. At 1440 the stream reported an acknowledgement timeout for quantum 65. A separate full
inspection restored the inactive endpoint and fenced at 16.337 s after Space-up. The recovered fence is
recorded separately from the 15 streamed fences. The strict timing receipts exited 2, and both movies decoded.

Wide quantum 65 reached the renderer at navigation time 114,243 ms and was handed to the viewer 3 ms
later. Modeled cortex admission dispatched one worker at t=114,351.9 ms for two changed indices. It
remeshed one of 150 chunks, ran 3.408 s of global fairing and returned a 101.58 MB geometry result 16.547 s
after dispatch. The previous accepted state stayed on the canvas and panel through 66 captured snapshots.
The worker returned after the separate inspection handoff, and the matching display geometry installed
for the recovered endpoint. Modeled cortex preparation exceeded the wide acknowledgement window.
The worker receipt accounts for 12.2 ms of extraction and 123.6 ms of assembly separately from fairing.
This diagnostic run enabled the frozen-view worker cache. Its input digest and IndexedDB result writes
are outside the worker preparation timers. Their contribution to the remainder of the round trip is
unmeasured. The normal renderer also needed the underlying model admission on this build.

| Viewport | Saved-state click to admission (s) | Bridge response (s) | Modeled-mesh request → last result (s) | Main install (s) | Resumed frame start → submitted → published (renderer s) |
| --- | ---: | ---: | ---: | ---: | --- |
| 1440 × 900 | 75.837 | 2.662 | 65.604 | 5.571 | 76.725 → 82.755 → 82.856 |
| 1050 × 720 | 80.936 | 2.626 | 70.404 | 5.577 | 80.778 → 86.837 → 86.926 |

Both openings queued 23 modeled surface jobs and one label-packing job. They transferred 418,782,048 bytes
of modeled meshes and 15,231,068 bytes of packed labels at each size. Source archive loading took 1.535
and 1.373 s. Both resumed publications first appeared in external view. The startup and live work traces
preserve their frame identities, mode and renderer-stage timestamps. Both Electron shutdown traces reached the end of
APFS profile cleanup. The movies, stable stills and `receiver-timeout-stage-analysis.json` are in
`qc/engine-continuation-20261201/live/declared-cusa-fence-retest/cusa/` on the owner's drive.
