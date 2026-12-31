# Rehearsal performance and remaining gates

## Development workflow: warm opens and long jobs

**Verified cache.** Opening a saved practice package with a cache root
(`BridgeSession.surgical_cache_root`, `rehearse_host_glioma.py run --cache DIR`)
either restores a signed entry (warm) or replays every action (cold) and then
seals one. An entry is bound to the package's branch record, the scene and the
implementation fingerprint: the source of every `src/resectionlab/*.py`, the
loaded code and the uppercase module constants of the engine modules, and the
numerical dependencies. A saved checkpoint whose actions are a prefix of a
sealed history is restored from that history, through the chained action
digests and per-position state ids in the entry's signed summary. Until
November 30 nothing was ever sealed for the host operation: a runtime memo in
`surgical_brain_shift.py` was named like a constant, filled after the dural
opening, and changed the fingerprint between the start and the end of every
replay, so each publish was dropped without a message. Runtime memos now use
lowercase names, and a test checks that no fingerprinted module mutates an
uppercase container.

**Why an open was cold.** `scripts/verified_cache_status.py PACKAGE --cache DIR`
answers hit or miss without replaying. A hit is exact or a prefix. A miss names
its reason: no entry, scene differs, or implementation differs, listing the
modules and whether code changed or a module-level container changed at
runtime. The status also lists the entries, their sizes and the disk budget.
Bridge replies carry the same report as `verifiedCache`, and every abandoned
capture or publication leaves a reason (`last_skip`): the budget with its sizes,
an oversized state, or a code change during the run.

**Fail-fast.** With `RESSECTIONLAB_REQUIRE_WARM_OPEN=1` (or
`session.surgical_require_warm_open = True`), an open that would replay raises
`CACHE_MISS: {reason}` instead. `RESSECTIONLAB_ALLOW_COLD_REPLAY=1` or
`rehearse_host_glioma.py run --allow-cold-replay` is the explicit opt-in. A
resumed `rehearse_host_glioma.py run --resume --cache DIR` fails fast by default.

**Segmented verification.** `scripts/segmented_verify.py PACKAGE --cache ROOT
--workers N` verifies a recording in up to five parallel segments, seals
partial heads as it goes, resumes from the longest, stops at the first action
after a source edit that changes the fingerprint, and seals the whole record
with a proof receipt. A followed live engine writes a compact snapshot every 50
actions to `ROOT/snapshots` so later verifications can be cut evenly. On the
459-action operation: 768 s sequential, 157–205 s with five workers (2.6–2.7 GB
in total), warm bridge open 4.98 s median (`scripts/bridge_warm_open.py`). The
proof, the state outside the id and the 1,897-action plan are in
[the resume guide](operative-rehearsal-resume.md#verifying-and-reopening-the-recording).

**Checkpoints are warm.** A signed open keeps capturing each later canonical
step of that history (the entry it opened from is linked into the live writer
at the first save, not at the open). Every `saveCase`, including the driver's named
checkpoints and its `last-accepted` after a crash, then seals the saved record
(reply field `verifiedCachePublication`). Such an entry records
`replayVerifiedThrough`: the states after it are this process's canonical
steps of the same recorded actions, checked against the engine's own receipts.

**Provisional restores (development only).** When only the implementation
differs, `RESSECTIONLAB_ALLOW_PROVISIONAL=1` (`session.surgical_allow_provisional`,
`rehearse_host_glioma.py run --provisional`) loads the authenticated state
under the label `provisional: implementation changed since verification`, with
the changed modules. Bridge replies show it, and snapshots and saved packages
carry it. It is never sealed. A real replay of the actions removes it. A
provisional state shows what the new code does from the old code's state. It
does not show that the new code reproduces that state, and it is never a
validation result. Every change to a source file in `src/resectionlab` changes
the fingerprint, including bridge and display modules: the engine's import
closure reaches `desktop_bridge` and `surgical_bridge`, so no narrower sound
scope exists today.

**One expensive job at a time.** Launch replays and captures through
`scripts/dev_job.py run --name NAME --kind replay|capture|test -- CMD ...`. A
second expensive job refuses and names the holder; `--wait` queues it instead.
Waiting jobs are served in the order they asked (a ticket per waiter in
`testcases/outputs/dev-jobs/queue/`), so a later job cannot overtake one that
is already waiting.
Each start and end is one line in `testcases/outputs/dev-jobs/status.jsonl`
(wall time, peak RSS, CPU and the last log lines). Read
`scripts/dev_job.py status` instead of tailing logs.

**Supervision lease for unattended agents.** A lead that delegates work to
agents writes a lease with `scripts/dev_job.py lease --extend MINUTES --holder
NAME` and renews it while it supervises. Once the lease file
(`testcases/outputs/dev-jobs/supervision-lease.json`) exists and its time has
passed, `dev_job.py run` refuses every job, tests included, with exit status 75,
and `dev_job.py lease` prints `EXPIRED`. An agent that sees this stops and
writes its hand-back. `lease --extend 0` stops all agents at their next check,
and `lease --clear` removes the lease. Without the file nothing changes.

Two parts do not depend on an agent's cooperation:

- A job that is running when the lease expires is terminated with its whole
  process group and ends with exit status 75 (`stoppedByLease` in the status
  line).
- `scripts/dev_job.py watchdog --grace-minutes M --stop-pattern REGEX` runs
  detached from the lead. When the lease expires it saves a checkpoint of the
  working tree (branch and status, the full diff against HEAD, the untracked
  source files as a tar) under `testcases/outputs/dev-jobs/checkpoints/` or
  `--checkpoint DIR`. It then waits the grace period for agents to stop and
  hand back by themselves. If the lease is still expired it sends SIGTERM to
  every process whose command line matches a pattern (the agents' host
  process), saves a second checkpoint and exits. It writes each step to
  `testcases/outputs/dev-jobs/watchdog.log`. Nothing resumes by itself. A
  renewed lease during the grace period cancels the stop, and a cleared lease
  ends the watchdog.

The hard stop ends every agent hosted by the matched process, including ones
of another session. An edit in progress at that moment may be left incomplete;
the two checkpoints show exactly what the tree held.

**On Windows** the commands and locks are the same. A job object takes the
place of the process group, so an expired lease ends the whole tree at once,
and the watchdog ends processes without a warning signal (it needs `git` on
`PATH`). The status line counts the CPU time of the tree and gives
`peakCommitMb`, the largest committed memory of any one process;
`peakRssMb` is null, because Windows does not report it for a tree.

**Implementation epoch of the proof caches.** `surgical_proof_cache.implementation_epoch()`
fingerprints every global of the modules a cached planning, strategy,
preparation or sensitivity verdict depends on. A global it cannot fingerprint
makes the epoch `None`, and every `ProofCache` then stops reusing verdicts
without any error. Between November 30 and December 11 this was the case for
the whole process: `surgical_engine` held `json.dumps` as a module global, and
later commits added `importlib` functions, `functools.lru_cache` wrappers,
numpy dispatchers and compiled scipy functions. Results were correct but
nothing was reused. The epoch now accepts a library callable only when
something pinned identifies it:

- a standard-library function or class by module and name, when the module is
  loaded from the interpreter's own standard-library directory (the interpreter
  build is part of the epoch);
- a numpy dispatcher through its implementation function, and a compiled scipy
  function through its extension file;
- `functools.lru_cache` of a project function through the wrapped function and
  the cache parameters. The memo is dropped whenever the epoch changes.

Custom callables, unbound wrappers and modules that only claim a library name
are still refused. `tests/test_surgical_proof_epoch_pins.py` checks both
directions, and that a fresh interpreter has an epoch. When a new module-level
global makes the epoch `None`, that test fails: fix the global, do not widen
the rule.

## Sections

Open the one file you need; each is a dated or topical part of this record.

| File | Covers |
| --- | --- |
| [01-manual-rehearsal-on-apple-m2-pro](rehearsal-performance/01-manual-rehearsal-on-apple-m2-pro.md) | Manual rehearsal on Apple M2 Pro; Cold and warm reopening with source-supported vessel lumens; Opening response on the source-supported lumen release; Exposed-vessel instrument response; Cold and warm reopening of the shift-aware operation; Native capsule batch preparation; Cold and warm reopening of the 459-action corridor operation; EDEN1277 z12 opening and manual instrument response on November 28; Real-head engine actions on November 27 |
| [02-real-head-field-tick-on](rehearsal-performance/02-real-head-field-tick-on.md) | Real-head field tick on November 30; Clean final comparison of the reference law (November 30); Stepping revision 2: a world clock beside the motion clock (November 30); Resident world state and native field tick (November 30); Fluid law revision 2 tick cost (November 30); Stage 3: unchanged-world scopes, journaled rollback and forks (November 30); Live practice on a late real-head state (November 30); Live view delta (November 30) |
| [03-live-step-fixed-cost](rehearsal-performance/03-live-step-fixed-cost.md) | Live step fixed cost (November 30, later); Live simulation loop (November 30, later); Tiered renderer admission (November 30, later); Direct live manipulation on the stage 6 recording (December 1) |
| [04-registered-cusa-after-source-covered-mesh-omissi](rehearsal-performance/04-registered-cusa-after-source-covered-mesh-omissi.md) | Registered CUSA after source-covered mesh omission; Renderer cost at registered CUSA sag onset; Native manual interaction on the registered field, December 3; Continuous checked desktop sequence with fluid law 2, December 3; Continuous checked desktop sequence with local wetting, December 3; Native drag completion and the oblique Frazier view, December 3; Progressive cut and held direction reversal, December 3; Matched quiet live performance with the combined build, December 3; Live render metrics: definitions; Exact contact acceleration for the registered cut; Pial contact and triangle witnesses; Settled pial displacement bounds |
| [05-occupancy-and-pial-edit-checks-during-a-register](rehearsal-performance/05-occupancy-and-pial-edit-checks-during-a-register.md) | Occupancy and pial edit checks during a registered CUSA cut; Native flat-tip contact and the revision 2 engine step, December 3; Memory during a registered CUSA hold; Direct viewport input on the registered compact case (December 3); Live state stream (December 3); Frozen complete episode ticks; Live tick stage profile and the live transaction (December 10); Dirty-set view building and typed field records (December 10) |
| [06-scenario-mode-of-the-hidden-harness](rehearsal-performance/06-scenario-mode-of-the-hidden-harness.md) | Scenario mode of the hidden harness (December 10); Renderer path of one live state (December 11); Incremental cavity surface and the state stream in the app (December 11); Response gate: the cavity band kept local in the renderer (December 11); The persistent episode loop of stepping revision 3 (December 11); The episode through the sidecar: message contract, stable pial rows and measurements (December 11); The episode stream completed and the episode in the desktop controls (December 12) |
| [07-persistent-episodes-in-rehearse](rehearsal-performance/07-persistent-episodes-in-rehearse.md) | Carving, stationary and idle ticks on late CTRL_1277: native coverage and an exact container lookup (December 11); Replay scope: one id per committed state, metrics on request, one scene proof per action (December 11) |
| [08-eden1277-operative-material-queries-on](rehearsal-performance/08-eden1277-operative-material-queries-on.md) | EDEN1277 operative material queries on November 28; Merged line on November 26; November 21 comparison; Capture-free committed actions; Acquired playback; Camera and proposed-tool input; Sustained tissue practice; Appearance, recordings and restart; Qualification and integration; Reproduce the manual workload |
| [09-archived-replay-measurements](rehearsal-performance/09-archived-replay-measurements.md) | Archived replay measurements; What changed; Measured results; Imported endpoint inspection; Optional close instrument view |
| [10-current-production-read-only-prefix-replay](rehearsal-performance/10-current-production-read-only-prefix-replay.md) | Current-production read-only prefix replay; Headless diagnostics and canonical audit |
| [11-long-operation-history-and-optional-idle-cooling](rehearsal-performance/11-long-operation-history-and-optional-idle-cooling.md) | Long-operation history and optional idle cooling; Optional native prefix JSON snapshots; Complete vascular GUI replay; Repeated full vascular qualification with compressed history/native cooling; Full vascular qualification with native JSON snapshots; Exact canonical snapshot hashing |
| [12-full-vascular-qualification-with-canonical-hashi](rehearsal-performance/12-full-vascular-qualification-with-canonical-hashi.md) | Full vascular qualification with canonical hashing; Gates that remain open; Reproducing the checks |
| [13-fresh-declared-skill-execution-after-replay-pers](rehearsal-performance/13-fresh-declared-skill-execution-after-replay-pers.md) | Fresh declared-skill execution after replay persistence; Operative framing within source imaging; Rejected narrower normal invalidation; Stable source IDs for raw bone updates; Full vascular application qualification on 45c88ec8; Native removed-list predicate experiment; Production admission and late-action frame capture; V10 clock-association failure and observer repair; Fresh vascular qualification with same-clock receipt proof; Recorded field-transfer display and current vascular qualification |
| [14-pinned-local-operative-cutaway](rehearsal-performance/14-pinned-local-operative-cutaway.md) | Pinned local operative cutaway; Conservative prefix JSON budget check and historical v14 qualification; Fresh observed field tokens and v15 qualification; Producer/consumer pipeline foundation; Fresh origin admission and pipeline audit guard; Complete patient producer/consumer run, October 23; Free Sandbox session (December 13) |
| [15-native-real-time-defects-s4](rehearsal-performance/15-native-real-time-defects-s4.md) | Native real-time defects, S4 (December 14); The session programme on the native world (N2, December 14); Loaded hold tick, S5 (December 14); Over-budget ticks, S6 (December 15); Native replay budget (December 20); Hidden native session budget (December 20); Compact thermal diffusion (December 20); Held cut contact diagnosis (S15, December 20); Solver and hardware evidence (December 20); Reducing repeated Sandbox work (December 20) · [Exact native tick optimizations](rehearsal-performance/15-native-real-time-defects-s4.md#exact-native-tick-optimizations) |
| [16-over-budget-ticks-s11](rehearsal-performance/16-over-budget-ticks-s11.md) | Over-budget ticks, S11 (December 18); Over-budget ticks, S10 (December 16); Over-budget ticks, S9 (December 15); Over-budget ticks, S8 (December 15); Over-budget ticks, S7 (December 15) |
| [17-native-frame-delivery-a2](rehearsal-performance/17-native-frame-delivery-a2.md) | Native frame delivery, A2 (December 14); Native FIELD delivery and visible response, A3 (December 15) |
| [18-the-session-programme-completes-on-the-native-wo](rehearsal-performance/18-the-session-programme-completes-on-the-native-wo.md) | The session programme completes on the native world, N3 (December 14); Plain Sandbox check and tray coverage (X1, December 15); First visible response and geometry with its pose, A4 (December 15); Native cutting strokes and grasp approach, N4 (December 15) |
| [19-tick-cost-on-the-recorded-sandbox-session](rehearsal-performance/19-tick-cost-on-the-recorded-sandbox-session.md) | Tick cost on the recorded Sandbox session (December 13); Native field installation, A5 (December 15); Cut worker and acknowledgement experiments; Allocation diagnosis; Ten warmed resets with resident coating; Confirmation of native presentation, A5; Native tick units, A6 (December 15) |
| [20-the-first-cut-and-the-install-credit](rehearsal-performance/20-the-first-cut-and-the-install-credit.md) | The first cut and the install credit; Motion during contact with N4; Field or card and the two renderer sizes; Confirmation of frames and visible response (A7); Native session memory (M1, December 15); What grew in the hidden app; Programme after paging the verifier |
| [21-native-renderer-allocations-and-warmed-resets-m2](rehearsal-performance/21-native-renderer-allocations-and-warmed-resets-m2.md) | Native renderer allocations and warmed Resets (M2, December 15); Ordered native stream storage (M2, December 15); Final M2 memory gate |
| [22-native-renderer-tasks-and-first-response-a8](rehearsal-performance/22-native-renderer-tasks-and-first-response-a8.md) | Native renderer tasks and first response (A8, December 16); Changed native blocks and pose updates (A9, December 18) |
| [23-sixteen-milliseconds-of-scripting-per-frame-a10](rehearsal-performance/23-sixteen-milliseconds-of-scripting-per-frame-a10.md) | Sixteen milliseconds of scripting per frame (A10, December 18) |
| [24-sandbox-mixed-tool-performance-s12](rehearsal-performance/24-sandbox-mixed-tool-performance-s12.md) | Sandbox mixed-tool performance (S12, December 19); Sandbox solver and cut processing (S13, December 19) |
| [25-sandbox-contact-and-cut-texture-performance-s14](rehearsal-performance/25-sandbox-contact-and-cut-texture-performance-s14.md) | Sandbox contact and cut texture performance (S14, December 19); Drawn physical effect (A11, December 20) |
| [26-main-thread-work-proportional-to-change-a12](rehearsal-performance/26-main-thread-work-proportional-to-change-a12.md) | Main-thread work proportional to change (A12, December 20); Bleeding supply and steady flow (F6, December 20) |
| [27-install-proportional-to-change-a13](rehearsal-performance/27-install-proportional-to-change-a13.md) | Install proportional to change (A13, December 20) |
| [28-free-deformable-pieces-p3c](rehearsal-performance/28-free-deformable-pieces-p3c.md) | Free deformable pieces (P3c, December 20); Thin stiff layers (D2, December 20) |
| [29-opening-the-skull-from-the-intact-head-b1](rehearsal-performance/29-opening-the-skull-from-the-intact-head-b1.md) | Opening the skull from the intact head (B1, December 20) |
| [30-first-drawn-contact-a14](rehearsal-performance/30-first-drawn-contact-a14.md) | First drawn contact (A14, December 20) |
| [31-combined-build-on-a-quiet-machine-i1](rehearsal-performance/31-combined-build-on-a-quiet-machine-i1.md) | Combined build on a quiet machine (I1, December 21); Brain-dura coupling and a smaller soft problem (S16, December 21) |
| [32-steady-pools-and-dry-wounds-f7](rehearsal-performance/32-steady-pools-and-dry-wounds-f7.md) | Steady pools and dry wounds (F7, December 21); Suction in a large pool and solids in a dry field (F1, December 27); Default renderer on recorded units (R1, December 21) |
| [33-contact-round-trip-on-the-default-renderer-r2](rehearsal-performance/33-contact-round-trip-on-the-default-renderer-r2.md) | Contact round trip on the default renderer (R2, December 21); R2 sessions with contact steps (December 21); Coupling made sound (S18, December 21) |
| [34-accessibility-demonstrated-physically-x2](rehearsal-performance/34-accessibility-demonstrated-physically-x2.md) | What the CUSA can reach at the tumour margin |
| [35 · Hands and prepared exposure](rehearsal-performance/35-realtime-rehearsal.md) | H1 and P1 clocks, disengagement, pen response, surface registration, scalp openings, recorded profiles and [display latency](rehearsal-performance/35-realtime-rehearsal.md#display-latency) |
| [36 · Drawing and contact](rehearsal-performance/36-surface-agreement.md) | G19 camera census, registered CUSA witnesses and local prepared fields |
| [37 · Prepared reach](rehearsal-performance/37-prepared-reach.md) | Standing count, full-tool sweep, paired directions and sensitivity to estimated vessel size |
