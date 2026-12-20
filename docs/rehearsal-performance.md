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

## Manual rehearsal on Apple M2 Pro

This work is merged onto the vascular parity line (`shaf/medivis-vascular-parity-20261125`, merge `bcf3be83` on `f2562cae`). The parity line changed the same engine and renderer code after the performance branch was frozen, so the merge re-applies the performance work onto the current code. The sections below retain the EDEN1277 operative measurements, the merged-line benchmarks and the original November 21 comparison on the performance branch.

### Cold and warm reopening with source-supported vessel lumens

The final 459-action CTRL_1277 operation reopened from an empty verification
cache on the internal SSD in **993.84 s**. A fresh desktop bridge spent
2.13 s loading the case and 991.72 s inspecting it, replayed actions 1–459,
and published one authenticated cache entry. A second process loaded and
inspected the same case in **5.51 s**, with two hits and zero misses or
publications. Both reported closure, the same terminal state and ordered
history. An independent forced-reference replay matched the initial state
and all 459 subsequent states. C++ handled the supported numerical paths.
Python orchestrated the operation and SciPy integrated vascular flow.
These timings end at the bridge response. The clinical film and manual
interaction use the desktop renderer.

### Opening response on the source-supported lumen release

On the same Apple M2 Pro, the frozen November 27 build and the final lumen
release each ran four times on the intact recovered case. The process order
was AB, BA, AB, BA. Each hidden 1440 × 900 desktop used a fresh profile and
empty private verification cache. Each timing spans the trusted click through
the GPU fence for the frame that published the accepted state. The 24 measured
commands and their camera poses, actions, outcomes and states matched across
both builds. Three stationary hold commands per run were checked separately.

| Recovered-case commands | Samples per build | Frozen median / p95 (ms) | Final median / p95 (ms) |
| --- | ---: | ---: | ---: |
| All guided opening commands | 96 | 244.7 / 909.6 | 229.9 / 852.4 |
| Instrument commands | 92 | 239.8 / 909.6 | 229.3 / 852.4 |
| Scalpel applications | 68 | 239.0 / 1,130.2 | 221.5 / 1,141.6 |

All four pairs had a lower guided median and p95. The pooled guided p95 fell
57.2 ms and the scalpel p95 increased 11.4 ms. Against the measured iteration
05 distribution, the final guided p95 fell 37.6 ms and the scalpel p95 increased
41.7 ms. The final guided p95 remains 101.9 ms above the earlier frozen 750.5 ms
repeat. The no-regression gate remains unmet.

On the separate canonical source, the final 25 measured commands took
329.6 / 1,019.6 ms median / p95. Its 17 scalpel applications took
329.2 / 1,319.7 ms. The corresponding iteration 05 results were
329.4 / 959.7 ms and 320.0 / 1,299.8 ms. The measured camera poses matched
exactly. One coordinate at the first excluded stationary hold differed from
iteration 05 by 2.84 × 10⁻¹⁴ mm. All nine processes reached the expected saved
states, covering 244 commands. The local index binds the raw receipts,
frozen inputs, exact driver, release and per-command paired results.
[Same-case timing evidence](../testcases/outputs/surgical-realism-20261128-continuation/timeline/2026-11-28-06-material-solids-and-source-lumens/measurements/interaction/same-case/index.json).

Two subsequent native changes reuse capsule geometry during collision queries
and prove the byte budget of ordinary built-in JSON values before streaming a
response. An unsupported value still takes the original encoding path. The
combined build reproduced the verified 27-action opening and 28-action
canonical snapshots. It also completed nine fresh hidden desktop runs, with
244 saved boundaries. Per-input timing ended at the GPU fence for the
accepted state. Each of the four alternating pairs improved on both the
overall opening and the scalpel subset.

| Recovered opening | Inputs per build | Matched baseline median / p95 (ms) | Combined build median / p95 (ms) |
| --- | ---: | ---: | ---: |
| All guided commands | 96 | 233.9 / 819.6 | 170.1 / 739.5 |
| Scalp applications | 68 | 220.5 / 1,069.9 | 169.3 / 1,011.1 |

These p95 values clear the earlier recovered controls of 750.5 and
1,030.6 ms. The separate canonical run measured 269.5 / 901.4 ms for all
25 inputs and 259.4 / 1,229.9 ms for 17 scalpel applications. Its p95
remains 29.7 ms and 7.2 ms above the best prior canonical result,
respectively. The recorded camera settings matched on every recovered input.
The maximum numeric difference across those rendered frame cameras was
1.14 × 10⁻¹³. All nine host records found the separately monitored viewer
absent. The focal vessel-withdrawal comparison below has a different workload.
[Matched release measurements](../testcases/outputs/surgical-realism-20261128-continuation/interaction-06-combined-same-case/balanced-combined-z12-result.json)

### Exposed-vessel instrument response

Four alternating pairs of fresh hidden desktops opened a verified warm
checkpoint at action 286. They submitted the same seven public guide commands
at the same microscope camera and 1,072 × 818 framebuffer. Across 28 clicks
per release the input-to-visible median/p95 was **1.061/8.994 s** on iteration
05 and **1.440/9.727 s** on iteration 06. All 56 matching GPU fences carried
the expected state. The median paired difference was +348 ms. Withdrawal had
the highest median in both releases (8.964 and 9.715 s). The corresponding
median bridge times for withdrawal were 8.779 and 9.533 s.

The source geometry and requests match. The 05 strand transected at action
291 while the 06 source-supported wall model recorded no material effect
at that pose. This measures the cost of operating the two releases with
their different physical outcomes. The nine-run opening comparison above
holds outcomes and state identities fixed. The separate sidewall and full-cut
experiments use different requests. [Local raw evidence](local-storage-ledger.md)

An isolated follow-up on the 06 case reduced the work to project the local
vessel-wall owners through the shift field. It retained the full local
displacement checks. The original eight hidden desktops measured
1,300.0/8,824.1 ms before and 1,144.1/8,113.3 ms after (median/p95,
28 clicks per arm). Short background tests overlapped one original pair.
A repeat rule recorded before inspecting the timings replaced that entire
pair in a second analysis. The clean series measured **1,300.7/8,724.0 ms
before and 1,144.1/8,073.7 ms after**. All four clean pairs improved at
both the scissors application and the subsequent 559-substep withdrawal.
Each pair reached the same accepted state, camera and completed GPU frame
for all seven requests. The action-293 branch snapshots matched exactly.
The withdrawal still takes about eight seconds. The optimized median
also exceeds the 1,061 ms recorded on the earlier 05 physics.
[Original and clean timing evidence](../testcases/outputs/surgical-realism-20261128-continuation/interaction/focal-owner-optimization/same-case-focal-clean-result.json)

### Cold and warm reopening of the shift-aware operation

The 458-action CTRL_1277 episode reopened in **801.14 s cold** from an empty
verification cache, including 1.48 s to load the case and 799.66 s to inspect
and replay it. The warm run took **4.94 s** in a second desktop-bridge process,
with two verified-cache hits, zero misses and zero publications. The ordered
history digest was
`8fe7a2293a4829656bf585de8c93ecba1d567b7363c202812e3ac65d4c042217`
in both processes. The backend was forced to C++ for its supported numerical
paths. Python ran the authoritative procedure orchestration. The package and
cache were on the internal SSD. Brief source tests and a renderer compilation
overlapped part of the cold replay. The two cases below have different action
histories. Individual click-to-frame measurements use the separate matched
desktop protocol.

Four paired hidden-desktop runs on the intact recovered host used the same
24 guided clicks and three excluded dwell commands, alternating which build
ran first. The 96 timed clicks per build matched their commanded camera
and authoritative state. The pooled input-to-visible median/p95 changed from
239.7/959.5 ms to 234.4/890.0 ms. For the 68 scalp clicks per build the
figures were 238.0/1,090.4 ms and 229.0/1,099.9 ms. The scalp p95 increased
9.5 ms. The final guided p95 is 139.5 ms above the earlier 750.5 ms frozen
repeat. The original 969.6 ms first-run p95 is also retained below.

On the separate canonical source, the 25 measured inputs took 329.4/959.7 ms
against the prior delivery's 319.0/871.7 ms. Its measured camera poses
matched exactly. One coordinate in a subsequent excluded dwell differed by
2.84 × 10⁻¹⁴ mm. All nine processes reached the expected saved states. The
performance gate remains unmet. The raw results and frozen protocol are in
the [iteration 05 drive archive](local-storage-ledger.md).

### Native capsule batch preparation

The engine now reuses the inverse-axis lengths and grid limits within each
batch of tool capsules. A single native result chunk requires one immutable
copy. Four alternating pairs on each of two recorded opening actions gave
median engine-step times of 630.9 to 589.6 ms and 917.9 to 856.7 ms. An
early withdrawal on the source-bound vessel case took 748.6 to 762.5 ms.
Each comparison reproduced the ordered native query packets, returned cell
sets, engine snapshot and action outcome. These timings include the engine
step only. The interaction measurements use trusted desktop inputs and the
first GPU fence on the accepted frame.

### Cold and warm reopening of the 459-action corridor operation

The EDEN2020 CTRL_1277 material-frame rehearsal closed with 447 fully accepted
and 12 partially accepted actions. On the local SSD, an empty verification
cache and a fresh desktop-bridge process took **892.54 s** to load the package
and inspect the recovered state. Loading took 1.48 s and surgical inspection
took 891.07 s, including ordered replay through action 459 and one signed
cache publication. A second fresh process took **4.84 s** for the same request.
It reported two cache hits, zero misses, zero publications and no canonical
replay. The package, branch, ordered authoritative history and terminal state
matched in both processes. These measurements end at the bridge response.
The earlier 2,928-action z12 measurement uses a different episode.

### EDEN1277 z12 opening and manual instrument response on November 28

The EDEN2020 CTRL_1277 synthetic 02 opening lets the operator see when a scalpel
movement changes the scalp incision. The benchmark opens the intact z12 head
from its verified practice branch, with the polished source surfaces beside
the package. Each measured click sends a real command through the production
controls. Each interval ends when the GPU fence for the frame that published the
accepted physical state completes. The case, scene, state, frame serial and
display generation must match. The hidden-window GPU measurement ends before
physical display presentation. The 2,928-action episode's cold replay and
verified-cache reopen are separate workloads.

The host was an Apple M2 Pro with 16 GiB, Darwin 25.6.0 and Electron 44.5.1.
Each arm used a fresh hidden Electron profile, a 1440 × 900 window at DPR 1,
a local SSD and the same readable source assets. The OS file cache was left
warm. The initial state had zero preceding engine commands. All interactions
started after that state reached the microscope. Capture and sidecar diagnostic
timing were disabled. The original November 27 production renderer
(`index-pxhaY5iC.js`, head `5bf5ccae`) measured **264.3 / 969.6 ms**
median / p95 over 24 committed inputs in the first continuation run. The merged
line's earlier tissue/wound control measured **89.9 / 247.1 ms** on its own
workload.

The matched repeat compared that frozen runtime with the November 28 13:55
candidate (`index-BiA8M7LI.js`, including visible scalp incision banks) and
the repaired renderer (`index-YYQcQ1e1.js`). The repair shares the intact
skin and incision-bank material. The two candidate bundles have identical
backend files and differ in two renderer source modules. Each table entry is
one run of the indicated workload. The hidden app ran serially with competing
solvers paused. The table gives milliseconds per build. The median averages the middle pair for an even count.
The p95 uses the nearest rank and equals the maximum for samples below 20.

| Workload | Samples per run | Frozen median / p95 | 13:55 candidate median / p95 | Repaired median / p95 |
| --- | ---: | ---: | ---: | ---: |
| All guided opening inputs, including initial inspection | 24 | 240.6 / 750.5 | 244.1 / 749.3 | 229.4 / 739.6 |
| Guided instrument commands after inspection | 23 | 239.3 / 750.5 | 239.0 / 749.3 | 229.3 / 739.6 |
| Full-path scalpel applications within that opening | 17 | 239.3 / 1,030.6 | 230.0 / 1,329.9 | 229.2 / 1,020.0 |
| Main handler to bridge return on the 24 opening commands | 24 | 169.3 / 657.7 | 165.9 / 661.3 | 160.5 / 651.7 |
| Manual keyboard jog committed by a click on Move tool | 4 | 198.2 / 228.7 | 203.8 / 219.0 | 199.2 / 208.3 |
| Physical pointer hold to first accepted moving frame | 2 | 202.6 / 206.9 | 192.8 / 197.8 | 188.3 / 189.5 |
| Each proposed held movement to its accepted frame | 6 | 196.7 / 205.8 | 189.1 / 218.6 | 191.4 / 207.1 |

Ten of the seventeen scalpel applications cut additional modeled seam edges.
Seven produced no material effect. Opening step 24 added 36 edges, bringing the
total to 48 of 1,016. Its accepted GPU frame arrived in 1,030.6 / 1,329.9 ms
on the frozen / candidate builds. The respective bridge times were 928.7 /
935.6 ms. The anatomy draw took 1.5 / 238.8 ms. The candidate loaded one
additional WebGL program when incision banks first appeared in the accepted
frame. A second 13:55 run immediately before the repair again loaded that
program at the first bank frame. Its draw took 16.3 ms and its 24-input
median / p95 was 230.2 / 772.1 ms. Restarting Electron with a fresh profile
leaves the host's graphics-driver cache in place.

The repaired first bank frame rendered six incision samples in 2.7 ms of
anatomy drawing, with 33 WebGL programs before and after. The fixed setup
spent 20 ms preparing the incision geometry. On the immediate comparison,
the first draw of the source head took 165 / 495 ms before / after the fix,
and program counts rose from 9 to 21 / 23 during that draw. The initial
source frame completed on the GPU at 24.37 / 25.30 s on the renderer clock.
Launch to verified microscope took 24.77 / 25.59 s. The repair improved both
the median and p95 of the 24-command and 17-stroke distributions relative to
the frozen baseline. On the four manual jogs the median rose by 1.0 ms, and
on six held movements the proposal-to-frame p95 rose by 1.3 ms. The longer manual comparison below retains all three subsequent pairs.

After step 24, one genuine **Hold to apply** gesture per build held the scalpel
at the accepted endpoint for three 0.1 s steps. The working envelope intersected
32 seam source cells, including 16 scalp-body cells. The first accepted frame
arrived in 195.9 / 197.4 / 198.1 ms across the three builds. All three commands left the tip and the 48 cut
edges unchanged. The manual positioning control instead began after setup
step 5, with the scalpel parked outside the head. Two opposing pairs of
0.5 mm keyboard jogs and two three-step mouse holds returned the tip to the
starting RAS position. Both builds saved identical command streams and physical
state hashes within each workload. The tissue digests at the start and finish
of the exterior control matched.

A predeclared manual repeat ran three consecutive frozen/repaired pairs, with
the starting arm alternating across pairs. All six fresh processes completed
the same ten manual movements after setup. Every saved action and displayed
state matched. macOS media analysis used 58–81% of a core at the recorded run
boundaries. The benchmark left that service running. The table pools only these
three runs per arm. The earlier single runs remain above.

| Manual measurement | Samples per arm | Frozen median / p95, ms | Repaired median / p95, ms |
| --- | ---: | ---: | ---: |
| Trusted keyboard-proposed, click-committed jog | 12 | 208.1 / 238.5 | 202.7 / 238.8 |
| Physical pointer hold to its first accepted frame | 6 | 198.7 / 205.5 | 199.7 / 209.2 |
| All physical initiations, clicks and hold starts | 18 | 199.7 / 238.5 | 199.7 / 238.8 |
| Visible per-tick proposal to its accepted frame | 18 | 192.4 / 216.4 | 198.9 / 310.1 |

The 310.1 ms tick was the third 0.5 mm advance in one sustained hold. It spent
234.2 ms between the main handler and bridge return, with 3.6 ms of accepted
frame submission and no additional WebGL program. The same step took 250.5
and 208.1 ms on the other two repaired runs, with 173.0 and 134.9 ms in the
bridge. Its three frozen bridge intervals ranged from 126.8 to 138.3 ms.
The release/cancellation arrived 26.2 ms after that slowest bridge return.
The measured increase in held-tick p95 remains unresolved in these six runs.

An SSD-only Node and Python sidecar replayed the same actions on each frozen
runtime, checking each accepted hash against the actual app. In three fresh
ordinary processes per arm, the third advance took 164.7–323.7 ms on the
frozen transport and 155.1–227.3 ms on the repaired-renderer transport.
Both arms showed run-to-run variation. Separate instrumented processes
measured that step at 196.2 and 188.2 ms. The latter had a 1,689,820-byte
reply. The engine step took 6.0 ms, JSON-budget checking 48.4 ms, output
serialization 29.3 ms, Node parsing 8.0 ms, and recursive asset exposure
49.3 ms. The only observed Python GC events over 0.5 ms during that step
took 1.3 and 2.2 ms. The original GUI run had per-stage tracing disabled,
so its 234.2 ms bridge interval cannot be attributed to one of these stages.

The Electron asset registry now copies ordinary JSON synchronously and
awaits real file-descriptor checks. The traced parked-action payloads and
accepted hashes matched. Across the six held advances or retractions the
time spent exposing assets dropped from 36.8–52.5 to 1.7–3.5 ms. On the
third advance that stage took 1.7 ms and the whole sidecar request took
143.8 ms. These diagnostics measure transport work separately from the
operator-to-frame distributions.

A second predeclared comparison measured the transport change in the real
app. Both arms used the repaired scalp renderer and exactly the same engine
and Electron main code, apart from `assets.cjs` (SHA-256 `489bc5af82e2`
before and `19447be6b1b3` after). Three consecutive manual pairs alternated
starting arm. Each run used a new process and profile. Two subsequent fresh
processes completed the identical 24-command opening and three stationary
applications, with the shortened traversal first. Every accepted and saved
state matched. macOS media analysis used 38–150% of one core at the run
boundaries.

| Physical input or timing interval | Samples per arm | Prior transport median / p95, ms | Shortened traversal median / p95, ms |
| --- | ---: | ---: | ---: |
| Jog click to accepted GPU frame | 12 | 200.1 / 248.1 | 189.1 / 217.7 |
| Physical hold to first accepted GPU frame | 6 | 198.2 / 216.6 | 187.4 / 194.8 |
| All physical clicks and hold starts | 18 | 199.0 / 248.1 | 188.8 / 217.7 |
| Per-tick proposal to accepted GPU frame | 18 | 191.5 / 237.5 | 186.2 / 210.2 |
| All guided opening inputs | 24 | 234.4 / 829.7 | 220.2 / 760.0 |
| Guided instrument commands after inspection | 23 | 230.1 / 829.7 | 220.1 / 760.0 |
| Guided scalpel applications | 17 | 229.2 / 1,028.1 | 219.4 / 999.7 |
| Main handler to bridge return on all opening commands | 24 | 163.8 / 738.2 | 148.8 / 675.5 |

The stationary hold's first accepted frame took 207.3 / 175.8 ms. All four
manual groups with the shortened traversal measured lower median and p95
than the original three-run frozen control, including the held-proposal
tail of 210.2 versus 216.4 ms. Both opening endpoints improved against the
concurrent prior transport. Against the earlier frozen 240.6 / 750.5 ms on
24 inputs, the new median fell 20.4 ms and p95 rose 9.5 ms. In both runs
that p95 was stroke 15, whose bridge interval was 657.7 / 675.5 ms. The
first frozen 24-command run is also retained at 264.3 / 969.6 ms.
The opening comparison therefore leaves a 9.5 ms increase over the lower
historical full-sequence p95. Each new arm contributed one opening run.

The delivered material-frame host is a distinct source (`5396f6c055c4`).
Its integrated renderer (`index-CwpvuxKd.js`) ran 25 guided commands, including
physical head positioning, at **339.4 / 919.6 ms**. Its 23 instrument commands
measured 339.4 / 919.6 ms, the 17 scalpel applications measured 329.2 /
1,259.6 ms and the main-handler/bridge interval on all 25 was 253.5 / 834.3 ms.
The step-25 state (`67171901e421`) matched the canonical operative history
with 48 cut edges and six visible incision samples. The additional three
stationary apply ticks preserved all 48 edges. The first accepted dwell frame
took 335.4 ms. The control saved 28 commands.

A separate renderer-only comparison retained the material-frame case, all 28
actions, the current engine and the same Electron main process code. The
prior and repaired renderers differed in two source modules. Across all 25
opening commands, median / p95 was 340.4 / 941.6 ms before and 339.2 / 929.8
ms after the repair. The 17-scapel-application results were 327.5 / 1,249.0
and 329.3 / 1,341.9 ms. The worst command was the first visible bank frame on
each build. Its anatomy draw fell from 17.8 to 2.0 ms, and the repaired frame
created no program. Its bridge interval rose from 1,141.0 to 1,243.5 ms on
the identical backend. Each arm had one run, so this pair measures a longer
end-to-end tail while the rendering component improved. Initial microscope
readiness was 26.76 and 26.85 s.

The first material cut on the canonical host occurred at step 9 and added
one edge. There were zero visible incision-bank samples at that step.
Prior/repaired click-to-GPU time was 390.7/359.1 ms, including
284.0/280.7 ms in the bridge and 36.6/16.1 ms in CPU frame submission.
Step 25 added 36 edges and displayed the first six bank samples. A separate
traced native sidecar measured the engine step at 92.7 ms for step 9 and
1,089.7 ms for step 25. On the latter, reference execution consumed
1,068.6 ms, and the 1,733,876-byte reply took 33.0 ms to serialize, 8.1 ms
to parse in Node and 43.7 ms to expose its assets. A function profile
counted 37 physical substeps on step 9 and 499 on step 25. The largest
step-25 component was the swept-contact query, followed by instrument
envelope sweeps, field updates and rollback checkpoints. The shortened
asset traversal preserved the same response sizes and reduced step-9/25
asset exposure to 3.7/4.5 ms. Simulation wall time varied across those
diagnostic runs. The complete stage and function profiles are under
`interaction/sidecar-attribution/` in the same SSD evidence directory.

The final delivered runtime repeated the predeclared 25-command opening on
that same material-frame source, followed by the three stationary applications.
An independent SSD copy matched all 677 source, script, Electron and renderer
files, including `index-Bz6ZVlhi.js` (`43e10f6a0f95`), `assets.cjs`
(`19447be6b1b3`) and the native extension (`08be52600ae9`). Its empty
private verification cache was separate from the long-episode cold-reopen
test. All 28 saved commands, accepted states and cameras matched the earlier
canonical controls. Each GPU fence identified the frame carrying its accepted
state. This comparison has one opening run per build.

| Same canonical material-frame input | Samples per run | Earlier integrated median / p95, ms | Delivered median / p95, ms |
| --- | ---: | ---: | ---: |
| All guided opening clicks | 25 | 339.4 / 919.6 | 319.0 / 871.7 |
| Guided instrument commands | 23 | 339.4 / 919.6 | 319.0 / 871.7 |
| Full-path scalpel applications | 17 | 329.2 / 1,259.6 | 309.7 / 1,222.7 |
| Main handler to bridge return | 25 | 253.5 / 834.3 | 246.6 / 789.0 |

The delivered step-9 tissue cut reached its accepted GPU frame in 349.2 ms,
including 268.7 ms in the bridge. Step 25 reached six visible bank samples
at 1,222.7 ms, with 1,116.1 ms in the bridge, 3.0 ms drawing anatomy and
36 WebGL programs both before and after. The stationary hold's first accepted
frame took 278.2 ms, compared with the earlier integrated 335.4 ms. The
delivered opening and scalpel median and p95 were also lower than both earlier
renderer-only controls on this host. The separate z12 distribution above
retains its measured 9.5 ms historical p95 increase.

The files under `testcases/outputs/surgical-realism-20261128-continuation/interaction/`
include `opening-prefix.json`, `prepare-guided-prefix.py`, `repaired-z12-controls.json`,
`predeclared-manual-repeats.json`, `repeated-manual-result.json`,
`canonical-material-control.json`, `canonical-renderer-pair.json`,
`predeclared-transport-repeats.json`, `transport-manual-result.json`,
`transport-guided-result.json`, `predeclared-delivered-control.json`,
`delivered-runtime-copy-receipt.json`, `delivered-canonical-result.json`,
the per-action raw receipts and the exact
z12 guide. The separate target fixture lives in the adjacent `interaction-material/`
directory. The guided
source SHA-256 starts `e53a9e3eea3d`, the adjacent source surface SHA-256 starts
`b040ed420b9a`, and the verified opening boundary is `aac37d8171fd`. The
guide builder independently replays the source actions before producing the
editable start. With these files restored, the two verifier modes can be run
serially from the repository root. Use a fresh destination for each run.
Set `REHEARSAL_PERF_MAIN` to the frozen runtime's absolute
`desktop/electron/main.cjs` path when comparing a preserved build.

```sh
evidence="$PWD/testcases/outputs/surgical-realism-20261128-continuation/interaction"
desktop/node_modules/.bin/electron desktop/electron/verify-manual-practice.cjs "$evidence/guided-start.ressectionlab" "$evidence/repeat-opening" --automation-hidden --matched-performance --benchmark --dpr-one --guided-prefix "$evidence/opening-prefix.json" --incision-hold
desktop/node_modules/.bin/electron desktop/electron/verify-manual-practice.cjs "$evidence/guided-start.ressectionlab" "$evidence/repeat-manual" --automation-hidden --matched-performance --benchmark --dpr-one --guided-prefix "$evidence/opening-prefix.json" --manual-live
```

### Real-head engine actions on November 27

The real-head operative scene (151 × 151 × 167 cells with `operativeExposureV1`, `tissuePhysicsV2` and `cusaV3`) runs every action through the Python reference substep, about 56 to 150 substeps an action. Its time went to per-substep lookups rather than physics. These changes cut it without changing any result:

- An occupancy lookup of a small cover reads each cell from the live moved and membership maps. Before, each lookup copied the 17,700-entry moved map in C++ and sorted the membership keys.
- The CUSA contact search (`contact_limited_pose`) uses one occupancy owner and one removed-cell set for the whole search. It resolves each probe's cover once, not twice, and sorts contacts only for the pose it returns.
- A state id no longer passes the whole state through `freeze_json`/`thaw_json` because of two NumPy scalars in the exposure objects. It fell from 21 to 8 ms.
- The bone-rest tool check uses the engine's exact bounding-box screen, and the rollback checkpoint runs its type checks in C.
- The engine snapshot, the view history, the bridge's step timeline and its saved record use the split native copy instead of `copy.deepcopy`. The snapshot computes its state id once.

On one M2 Pro, with other rehearsal processes running, each comparison ran both trees side by side. Every boundary state id and outcome status matched the recorded episode.

| Measurement | Before | After |
| --- | ---: | ---: |
| Engine replay of actions 700–800 from a saved boundary | 116.8 s | 60.6 s |
| Engine replay of actions 0–264 | 226.2 s | 126.3 s |
| Bridge step on actions 265–464, median / p95 | 1,106 / 3,858 ms | 647 / 1,732 ms |
| Cold open of the 264-action workspace, empty cache | 248.7 s | 133.9 s |

The full 1,509-action replay took 808 s of engine time and reproduced all 1,510 state ids. A cold open of that workspace with an empty cache took 917 s and published one verified entry. The earlier measurements were 2,590 s and 2,662 s, under a different load. The 264-action ratio projects about 1,700 s before the change under this load. The bridge results and saved records of 60 consecutive steps were byte-identical between the trees.

The remaining cost is mostly in these places:

- `surgical_exposure_geometry.moved` takes 6 ms for each occupancy rebuild, which happens about eight times an action while the CUSA removes cells. It could cache each body's moved pairs by pose and filter by the removed set.
- The flap-carry collision loop `_clear_body` computes `_distance` over every body cell for each sample. A bounding-box screen could skip most of those calls.
- The bridge's JSON budget walk takes about 106 ms a step over a 3.9 MB result.
- The native capsule covers of the instrument assembly.
- The microstep rollback copy.
- File-integrity checks on native calls made outside the substep guard.

### Real-head field tick on November 30

On the paused EDEN2020 CTRL_1277 operation, cProfile put 58–78 percent of
substep time in `tick_fields`: per-cell scalar shifted-occupancy lookups (7.2
million in 15 late actions) and NumPy neighbour generation in the fluid
overflow pass, and a Python choice loop in posture relaxation. Engine-speed
batch 2 visits only overflowing cells in the same order with stride
neighbours and one batched occupancy query per substep, decides relaxation
choices in arrays, and keeps a long-lived shifted occupancy's value array.
The original paths stay selectable (`RESECTIONLAB_REFERENCE_PATHS`), a
differential test compares the state after every substep, and every recorded
state id is reproduced. Segment wall time: debulking 60.6 → 24.0 s, field
control 58.5 → 15.3 s, late suction and parking 237.2 → 42.2 s, haemostasis
103.5 → 14.6 s (the last two also include the concurrent rollback-copy work;
the table and the attribution are in the
[engine speed handoff](operative-rehearsal-resume.md#engine-speed-handoff)).
Batch 3a (same day) kept the lattice tick's ledger and material views between
substeps, halved the CUSA contact search's `touched` calls and shared each
lumen section's geometry across that search, and proved unchanged scene
metadata without re-digesting it: debulking 24.0 → 18.1 s, field control
15.3 → 13.0 s, late suction and parking 42.2 → 35.2 s, haemostasis
14.6 → 11.8 s and the first 120 actions from source 78.8 → 67.0 s, every
state id reproduced.

These mid-day batch figures were measured in the shared working tree while
other agents' engine-core edits were present: batch 1 in a copy of the source
that held their uncommitted files, batches 2 and 3a in the tree itself, where
"reference" switched back only that batch's paths. They show each batch's
share, not a clean before and after. The clean comparison follows.

### Clean final comparison of the reference law (November 30)

Measured on the evening of November 30 on a quiet machine
(`testcases/outputs/engine-speed-20261130/final-bench/`, `run-final.sh`,
`summary.txt`, per-workload `*.json` and `*.log`). `scripts/engine_segment_bench.py`
re-executed the same recorded actions twice: from a `git archive` export of
`84309f3e` ("before"), and from the branch head ("after"; code of
`9ac07d29`, the later commits are documentation). Both used legacy stepping,
with no revision-2, removal-field or fluid-law declaration. Every recorded
state id was equal in both trees. Per-action times are in seconds.

| Workload (actions) | Total s | Median s | p95 s | Max s | Simulated s per wall s | Peak RSS MB | Speedup |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A early opening, from source (120) | 75.0 → 54.0 | 0.35 → 0.20 | 2.04 → 1.72 | 3.1 → 3.0 | 2.241 → 3.116 | 707 / 688 | 1.39× |
| B debulking from 1,184 (15) | 61.5 → 19.5 | 2.95 → 0.83 | 7.99 → 2.58 | 9.3 → 3.0 | 0.567 → 1.789 | 709 / 719 | 3.16× |
| C field control from 1,243 (15) | 59.8 → 11.7 | 1.46 → 0.40 | 16.93 → 2.73 | 22.7 → 4.3 | 0.109 → 0.557 | 702 / 713 | 5.12× |
| D late field control and parking from 1,513 (15) | 252.9 → 37.5 | 3.36 → 0.66 | 32.67 → 4.77 | 123.8 → 17.0 | 0.044 → 0.295 | 706 / 711 | 6.74× |
| E haemostasis from 1,807 (9) | 110.8 → 12.0 | 1.81 → 0.67 | 42.28 → 4.15 | 42.3 → 4.2 | 0.037 → 0.343 | 706 / 717 | 9.26× |

The exit gate asks for at least 5× on every workload, so it is met on C, D and
E and not on A or B. Real time (1 simulated second per wall second) under the
legacy law is reached on A and B but not on C, D or E. The baseline column is
the reference for the gate. The batch tables above and in the
[engine speed handoff](operative-rehearsal-resume.md#engine-speed-handoff) used
other "before" figures, such as D at 237.2 s, measured on other sessions and
trees. Those figures are not substitutes for this comparison.

### Stepping revision 2: a world clock beside the motion clock (November 30)

Revision 1 advances the whole world once per spatial substep of the moving
tool (`max(ceil((distance + 40·angle) / 0.333 mm), ceil(duration / 0.1 s))`),
so the cost of passive physics follows tool travel, not simulated time. An
instrumented re-execution of the frozen workloads
(`testcases/outputs/engine-speed-20261130/world-clock/measure_step1.py`,
`step1-summary.txt`; walls inflated about 1.7× by the instrumentation) gave:

| Workload | Substeps | Simulated s | Free flight (substeps / wall) | World work | dt median | World updates at 10 / 20 / 60 Hz |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B debulk 1,184 | 360 | 34.8 | 0 % / 0 % | 56 % | 97 ms | 349 / 697 / 2,091 |
| C field 1,243 | 509 | 6.5 | 95 % / 78 % | 68 % | 3.9 ms | 66 / 131 / 391 |
| D late park 1,513 | 2,537 | 11.1 | 87 % / 75 % | 67 % | 1.2 ms | 111 / 222 / 665 |
| E haemostasis 1,807 | 837 | 4.1 | 98 % / 82 % | 63 % | 3.1 ms | 41 / 82 / 246 |

"Free flight" is an inactive move or withdrawal, nothing held, no other active
instrument and no swept contact. World work is the field tick, lattice,
vascular graph, thermal end steps, suction support and post-deformation shaft
recheck. B is all CUSA holds already sampled at 10 Hz, so any world rate above
10 Hz would make it slower; that fixed the declared rate.

`surgical_world_clock.py` (opt-in `configure` with `steppingRevision: 2`) keeps
the revision-1 substeps for everything coupled to a contact and moves passive
physics onto a 10 Hz world clock; an inactive move is tested by one batched
swept-cover query per world interval and its contact-free prefix advances
kinematically (design and guarantees in
[surgical physics V2](surgical-physics-v2.md#stepping-revision-2-world-clock-and-free-flight)).
Matched comparison on forks of the saved checkpoints, revision 2 declared on
the fork, the same recorded actions (`matched_run.py`, `compare_matched.py`,
`*-compare.txt`):

| Workload | Wall s rev 1 → 2 | Median / p95 / max per action (s) | Simulated s per wall s | Legacy substeps → world ticks |
| --- | ---: | --- | ---: | ---: |
| B debulk | 18.2 → 17.8 | 0.79/2.54/2.87 → 0.75/2.48/2.82 | 1.92 → 1.95 | 360 → 348 |
| C field | 11.0 → 3.9 | 0.38/3.00/4.08 → 0.27/0.46/0.62 | 0.59 → 1.67 | 509 → 65 |
| D late park | 34.8 → 7.3 | 0.63/7.80/15.80 → 0.37/1.03/1.18 | 0.32 → 1.51 | 2,537 → 110 |
| E haemostasis | 11.3 → 3.9 | 0.66/3.34/3.91 → 0.45/0.80/0.86 | 0.36 → 1.06 | 837 → 41 |

Every action status, reason and end pose, every removed cell, injury event,
deformation node (0.0000 mm difference) and material-exposure ledger matched.
The liquid differs by at most 0.2 mm³ of about 3,000 mm³ (B, C): the world
clock lags the motion clock by less than one 0.1 s period, so the last
fraction of a period of ooze has not yet been emitted (B: 0.21 mm³ less added,
every ooze entry correspondingly smaller). Liquid balance is exact in both.
Peak RSS 658–698 MB in both. Without the declaration the recorded ids are
unchanged (A: 120 of 120 from source, B 15, C 15, D 15, E 9).

The worst workload, E, runs at 1.06 simulated seconds per wall second: real
time is reached, without margin. Profile of D under revision 2 (9.9 s
profiled): a world tick costs about 31 ms (field tick 13, lattice 12, the rest
vascular graph, occupancy and shaft recheck), 35 percent of the total; a
narrow-phase contact substep about 6–7 ms of motion work (contacts, vessel-lumen
refinement, rollback checkpoint 2.4 ms); the broad phase 15 ms per world
interval, most of it the per-capsule vessel-lumen refinement when a lumen
section lies within the run's bounds; state ids 0.7 s. The next step is a
resident typed-array world state (fluid and debris as dense float arrays over
the free cells, lattice nodes and velocities as arrays, occupancy as a
revisioned integer raster) with a native field and lattice tick and a journaled
rollback: that removes the 31 ms Python world tick (target under 3 ms, allowing
20–40 Hz) and the per-substep checkpoint, and is what a 10× margin needs.

### Resident world state and native field tick (November 30)

Stage 2 (`surgical_world_state.py`, `world_native.cpp`; design, sync and
exactness contracts in
[surgical physics V2](surgical-physics-v2.md#resident-world-state-and-native-field-tick),
build in [C++ acceleration](cpp-acceleration.md#native-world-tick-of-stepping-revision-2-_world_cpp-november-30)).
Matched runs on forks of the same checkpoints, revision 2 declared on the
fork, the Python tick (`RESECTIONLAB_REFERENCE_PATHS=world-tick-native,world-state-resident`)
against the resident arrays and native kernel, run back to back
(`testcases/outputs/engine-speed-20261130/world-state/run-matched.sh`,
`matched_ws.py`, `compare_ws.py`, `compare.txt`). The state id after every
action is the same at 10 Hz on all 54 actions; the differential tests compare
it after every world tick.

| Workload | Wall s | Median / p95 / max per action (s) | Simulated s per wall s | ms per world tick | ms per contact substep | Broad phase ms per run | Peak RSS MB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| B debulk | 22.6 → 18.6 | 1.05/3.09/3.25 → 0.92/2.67/2.93 | 1.54 → 1.88 | 35.4 → 23.7 | 23.4 → 23.6 | – | 660 / 680 |
| C field | 5.0 → 4.0 | 0.36/0.59/0.68 → 0.26/0.48/0.63 | 1.30 → 1.64 | 37.7 → 24.3 | 9.9 → 9.9 | 10.6 → 7.3 | 647 / 646 |
| D late park | 8.7 → 7.9 | 0.47/1.24/1.26 → 0.44/1.23/1.27 | 1.27 → 1.40 | 32.0 → 21.4 | 4.6 → 5.0 | 8.6 → 8.6 | 656 / 680 |
| E haemostasis | 4.4 → 4.2 | 0.49/0.88/0.95 → 0.39/0.90/0.92 | 0.93 → 0.98 | 28.0 → 21.2 | 9.8 → 10.3 | 20.3 → 16.4 | 637 / 630 |

(Walls include about 3 % timer overhead; machine-to-session variance is about
10 %, so the stage-1 table above is not directly comparable.) Of the world tick
the field part fell from 10–14 to 5–7 ms (the kernel itself 1.4 ms; the rest is
ooze and the vascular graph interval) and the lattice from 12–13 to 6–7 ms (the
obstacle test). Under cProfile (D) the remaining 16.5 ms tick is the lattice
7.4 ms (solve, exposed-patch activation, system), the post-deformation shaft
recheck 5.1 ms (`touched`, which recomputes the occupancy key per envelope),
fields 2.6 ms and the vessel graph 0.8 ms. A contact substep is unchanged
(4.6–23 ms; its rollback checkpoint 2.5 ms). The broad phase memo of section
geometry helps where many sections are in reach (C, E) and not in D, where the
per-capsule `refine_contacts` calls (0.17 ms each, 3,676 in D) remain.

World rate. Delivering the same actions at 20, 40, 80 and 160 Hz:

| Workload | Simulated s per wall s at 10 / 20 / 40 / 80 / 160 Hz | ms per tick at 10 / 40 / 160 Hz |
| --- | --- | --- |
| B | 1.88 / 1.37 / 0.91 / 0.54 / 0.32 | 23.7 / 19.7 / 17.7 |
| C | 1.64 / 1.23 / 0.75 / 0.50 / 0.27 | 24.3 / 21.6 / 18.9 |
| D | 1.40 / 1.14 / 0.79 / 0.50 / 0.28 | 21.4 / 17.8 / 17.2 |
| E | 0.98 / 0.87 / 0.62 / 0.43 / 0.25 | 21.2 / 18.1 / 16.9 |

Against 160 Hz every rate gives the same statuses, reasons, end poses, removed
cells, injury events and deformation (0.0000 mm), ooze entries within 6·10⁻¹¹
relative, and liquid within 0.01 % (L1; B 0.35 mm³ at 10 Hz, 0.08 at 40 Hz of
2,912 mm³; D and E identical): on these workloads the liquid is near its
structural steady state, so the rate barely matters. The generated released
slug is the binding transient (13.7 / 5.6 / 2.3 / 0.7 % at 10 / 20 / 40 / 80 Hz),
so the lowest rate under 3 % on every comparison is 40 Hz, and at 40 Hz all
four workloads fall below real time (0.62–0.91). The default therefore stays
10 Hz pending a decision; the rate is now a declared parameter (`configure`
with `steppingRevision: 2, worldClockHz: N`, 1–1000) recorded in the state, so
a recording replays at its own rate. The per-tick cost no longer falls with a
faster kernel: about 17 ms remains at any rate, almost all outside the field
laws.

Unchanged by stage 2: recorded revision-1 ids (A 120 of 120 from source, B 15,
D 15, `*-legacy-ids.json`); clone of the haemostasis checkpoint 71 → 78 ms
(noise), a fresh engine over a decoded state 73 → 73 ms, a JSON reset 48 → 49 ms
(`forkbench.py`, `fork-*.json`). A fork's first tick costs 1.4 ms more than its
second (its key cache); the 14.5 MB occupancy memo is per scene, not per fork.

### Fluid law revision 2 tick cost (November 30)

The opt-in hydrostatic fluid law (`fluidLawRevision: 2`; law and evidence in
[surgical physics V2](surgical-physics-v2.md#fluid-law-revision-2-hydrostatic-fill-and-spill-per-body))
replaces the native field kernel's relocation, overflow and relaxation. Its
Python tick on settled real states is 2.9 / 3.0–3.2 / 1.8 ms (C / D / E)
against the kernel's 1.0 / 0.8 / 0.4 ms; on D the recorded actions run at 1.99
and 1.46 simulated s per wall s at 20 and 40 Hz, against 2.37 and 1.85 without
the law. A native kernel is not built yet.

### Stage 3: unchanged-world scopes, journaled rollback and forks (November 30)

Revision 2 only (design and safety arguments in
[surgical physics V2](surgical-physics-v2.md#unchanged-world-scopes-journaled-rollback-and-forks)):
occupancy owners pinned inside provably write-free scopes instead of re-keyed
per query, a batched post-deformation shaft recheck, one rollback copy per
eight journaled steps with a redo journal, per-section lumen support points,
a cheaper `clone()` and a public `fork()`. Evidence under
`testcases/outputs/engine-speed-20261130/stage3/` (`run-*.sh`, `matched_s3.py`,
`compare_s3.py`, `compare-*.txt`).

Harness correction. The matched-run harness of stages 1 and 2 timed
`SurgicalEngine._substep` by replacing it, which made `_stock_graph_transition`
false, so the vascular-graph helpers re-verified the scene metadata (a 2.5 ms
`marshal` encoding of the properties) four times per world tick and per
substep: 3.6 s of a 22 s profile of B. Production steps were never affected.
`matched_s3.py` admits its timer as stock; every number below uses it.
A second, environmental bias: `native_backend._check_live` stats 34 backend
files on each native call outside the bounded executor, 0.04 ms from a copied
tree and 0.10 ms from `src/` on this Mac. The before/after table therefore runs
both versions from copied trees (`before-src`, `final-src`), interleaved.

Identity. Revision-2 state ids equal to the previous implementation after
every action of B, C, D and E at 10, 20 and 40 Hz (162 of 162). Recorded
revision-1 ids equal on A (120 from source), B, C, D and E. Dual-run journal
check (`RESECTIONLAB_VERIFY_ROLLBACK_JOURNAL=1`, with
`RESECTIONLAB_VERIFY_OCCUPANCY_PIN=1`) on B–E at 10 Hz: a forced journal
rollback at every journaled step, 862 rollbacks replaying 2,569 steps, every
journal-restored id equal to the copy's and every action id equal; every
pinned occupancy answer equal to the re-keyed owner. The real workloads
contain no narrow-phase refusal, so the tests force them (tissue contact, tool
collision, protected structure, injury mode, narrow and free flight).

Simulated seconds per wall second, before → after (fair A/B, copied trees):

| Workload | 10 Hz | 20 Hz | 40 Hz | ms per world tick at 10 / 40 Hz (after) | ms per contact substep (after) | Rollback copies at 10 Hz |
| --- | --- | --- | --- | --- | ---: | --- |
| B debulk | 2.45 → 2.51 | 2.06 → 2.09 | 1.52 → 1.73 | 15.9 / 8.8 | 20.1 | 360 → 53 (0.69 → 0.11 s) |
| C field | 2.19 → 2.33 | 1.79 → 1.89 | 1.20 → 1.33 | 11.3 / 9.7 | 4.2 | 64 → 19 |
| D late park | 1.88 → 2.19 | 1.59 → 1.95 | 1.27 → 1.56 | 10.2 / 6.7 | 3.5 | 397 → 64 (0.86 → 0.16 s) |
| E haemostasis | 1.44 → 1.51 | 1.26 → 1.35 | 1.02 → 1.12 | 10.4 / 6.8 | 5.9 | 41 → 12 |

Run from `src/` (the production layout on this Mac, slower file stats) the
after column at 40 Hz is B 1.68, C 1.39, D 1.41, E 0.95. The shaft recheck is
2.0–2.5 ms of the tick (5.1 ms before, under cProfile).

World rate decision. 40 Hz, the lowest rate whose released-slug error is under
3 %, is now real time on all four workloads (1.12–1.73), with a margin of 12 %
on E, which falls just below real time (0.95) when the integrity check stats
from `src/`. Recommendation: make 40 Hz the default for new revision-2
declarations (no recording declares revision 2 yet, so the change is free)
once the per-call integrity stat is batched, which on its own restores E's
margin; until then 20 Hz (5.6 % slug error, 1.35–2.09) is the safe real-time
choice. The default stays 10 Hz until the owner decides. Later the same day two
things changed. The disk part of the integrity check now runs once per action
([C++ acceleration](cpp-acceleration.md#native-world-tick-of-stepping-revision-2-_world_cpp-november-30)).
Recordings that declare revision 2 now exist: run 11 and the desktop practice
episodes. All of them name `worldClockHz` (40 Hz, or 20 Hz in practice), so a
new default would still not change them. The default is still 10 Hz.

Forks (haemostasis checkpoint, median of 7, from `src/`, `forkbench.py`,
`fork-*.json`): `clone()` 73 → 46 ms (the whole-state native attempt that was
always declined is skipped; the rest is the observation entries and one
integrity check per native call); `fork()` 1.75 ms (target under 10 ms; it is
the transition clone, 1.7 ms before and after); a fresh engine over a decoded
state 75 → 74 ms and a JSON reset 48 → 49 ms, unchanged (both rebuild from
JSON).

Profile at 40 Hz after stage 3 (final tree, cProfile). B (29.6 s): world ticks
17.8 s, 12.8 ms each = field laws 5.1 ms (the ooze/bleeding tick alone 3.6 ms,
Python), lattice 4.5 ms (of which exposed-patch activation 1.4 ms), shaft
recheck 2.7 ms; the brain-shift occupancy owner is rebuilt after every CUSA
removal (116 rebuilds, 46 ms each, 5.3 s); CUSA instrument advance 5.7 s.
D (10.1 s): ticks 8.7 ms (lattice 3.9, shaft 2.4, fields 1.8), free flight
3.0 s, drilling heat integration 1.5 ms per call (0.9 s), integrity checks
0.6 s, state ids for the harness 1.1 s. Next: an incremental brain-shift owner
(update for removed cells instead of rebuilding), the ooze tick and the lattice
step in the world kernel, and one integrity check per tick instead of per
native call.

### Live practice on a late real-head state (November 30)

The live desktop can now start a practice episode on a late state with
stepping revision 2 ([how to start one](desktop-workflow.md#start-a-real-time-practice-episode-from-a-saved-late-state)).
The workload is CTRL_1277 run 8 `stage-5-controlled` (action 1,513). The
episode is resumed from the package's embedded engine state. It is **resumed
from a saved state, not replay-verified**. The scene draws the production
operative source surfaces from `baseline-images/source-asset-run8` (found
through `RESSECTIONLAB_SOURCE_SURFACE_DIRS`, with a case-hash check).

Protocol (`desktop/electron/verify-live-practice.cjs`, summary
`desktop/scripts/summarize-live-practice.mjs`). Each arm used a fresh hidden
Electron at DPR 1 with the window never shown, run through `dev_job.py`. The
same trusted CDP inputs on the production controls ran in this order:

1. Suction: place, align, lower, hold to apply ×8, then a second hold while
   the viewing angle changes every animation frame (the rendering
   measurement), lift and withdraw.
2. CUSA: place on the planned line, descend (2.94 s), activate, hold to
   advance ×8, hold to apply ×8, deactivate, withdraw, re-place and re-enter.

The control's own eight-second limit ends a hold early, so each held sequence
had 6–8 ticks. Input-to-visible ends at the completed GPU fence of the frame
that published the matching accepted state. It starts at the trusted input
for clicks and the first held tick, and at the tick's request for later held
ticks. The rendering hold is excluded from latency.

Rendering, while a hold is stepping and the camera moves every frame. The
hidden window drives requestAnimationFrame at about 100 Hz.

| Arm | 1440 × 900 fps | GPU ms median / p95 | 1050 × 720 fps | GPU ms median / p95 |
| --- | ---: | ---: | ---: | ---: |
| Legacy | 62.7 | 7.0 / 8.7 | 69.0 | 6.9 / 8.7 |
| Revision 2, 20 Hz | 66.6 | 7.0 / 8.4 | 68.2 | 6.9 / 8.4 |
| Revision 2, 40 Hz | 64.8 | 7.0 / 8.1 | 69.1 | 6.9 / 8.3 |

Physics, during the held ticks. Rates are per wall second of the held
sequences, end to end, with the engine-only rate in brackets. Bridge-step ms
are median / p95, split into the engine (`simulationStep`), Python view,
display fields and encoding (dispatch minus engine, plus serialize and write),
and transport (main-process handler minus Python time).

| Arm, size | Substeps / s | World ticks / s | Simulated s / wall s | Engine ms | View + encode ms | Transport ms | Whole bridge ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Legacy, 1440 × 900 | 1.06 [11.6] | — | 0.08 [0.90] | 110 / 129 | 397 / 490 | 36 / 46 | 550 / 631 |
| R2 20 Hz, 1440 × 900 | 1.15 [12.8] | 1.79 [20.0] | 0.09 [1.00] | 96 / 143 | 379 / 401 | 32 / 37 | 508 / 536 |
| R2 40 Hz, 1440 × 900 | 1.16 [12.3] | 3.58 [37.9] | 0.09 [0.95] | 105 / 117 | 373 / 393 | 32 / 37 | 510 / 534 |
| Legacy, 1050 × 720 | 1.19 [12.6] | — | 0.09 [0.98] | 96 / 132 | 357 / 376 | 32 / 35 | 488 / 511 |
| R2 20 Hz, 1050 × 720 | 1.18 [13.2] | 1.83 [20.4] | 0.09 [1.02] | 94 / 138 | 366 / 384 | 32 / 36 | 498 / 513 |
| R2 40 Hz, 1050 × 720 | 1.17 [11.7] | 3.64 [36.3] | 0.09 [0.91] | 103 / 156 | 362 / 391 | 35 / 36 | 501 / 530 |

Substeps are `SurgicalEngine._substep` calls. Free-flight motion substeps of
revision 2 are not counted. A held 0.1 s tick is one substep. In the engine,
40 Hz gives 4 world ticks per 0.1 s tick, whatever the time spent. The
committed long moves differ much more. The CUSA re-entry down the line
(2.94 s) took 3.19 s of engine time under the legacy law, against 0.69 s at
20 Hz and 1.04 s at 40 Hz. The CUSA withdrawal took 3.30 s, against 0.35 s
at 20 Hz and 0.51 s at 40 Hz (all at 1440 × 900). Click-to-visible for moves was 4.25 / 4.32 s (legacy) against 1.41 /
1.97 s (40 Hz). For withdrawal it was 4.37 / 4.39 s against 1.39 / 1.41 s.

Input-to-visible (ms, median / p95). No accepted state was dropped or
skipped: every accepted held state reached a GPU fence (21–24 per arm).

| Arm, size | Trusted inputs (clicks and hold starts) | Held ticks | Response to fence | Held CUSA advance tick | Held suction tick |
| --- | ---: | ---: | ---: | ---: | ---: |
| Legacy, 1440 × 900 | 1,530 / 4,391 | 1,077 / 1,279 | 557 / 723 | 1,039 / 1,208 | 1,076 / 1,279 |
| R2 20 Hz, 1440 × 900 | 1,219 / 1,760 | 1,020 / 1,079 | 515 / 664 | 1,019 / 1,020 | 1,070 / 1,180 |
| R2 40 Hz, 1440 × 900 | 1,331 / 1,970 | 1,010 / 1,089 | 505 / 683 | 1,010 / 1,079 | 1,059 / 1,159 |
| Legacy, 1050 × 720 | 1,429 / 4,301 | 989 / 1,021 | 505 / 631 | 991 / 1,021 | 989 / 1,118 |
| R2 20 Hz, 1050 × 720 | 1,230 / 1,690 | 1,000 / 1,069 | 532 / 641 | 999 / 1,010 | 1,031 / 1,139 |
| R2 40 Hz, 1050 × 720 | 1,300 / 1,983 | 1,018 / 1,119 | 507 / 655 | 1,011 / 1,050 | 1,030 / 1,160 |

Gates. **Rendering at least 30 fps: met** (62.7–69.1 fps while stepping).
**Input-to-visible p95 under 100 ms: not met.** It is 10–20 times too slow.
**At least 30 physical updates per wall second: not met** end to end, at
1.1–1.2 substeps and 1.8–3.6 world ticks per second. The engine alone
reaches 37.9 world ticks per engine second at 40 Hz, so the stepping itself
is not the limit. A held tick waits for its accepted frame before the next is
sent. Each 0.1 s tick then costs about 1.0 s:

- Python view, display fields and encoding: about 375 ms. This includes
  `engine.view` at 216 ms, with 76 ms for the `observations` deep copy alone,
  JSON serialization at 64 ms and the pipe write at 37 ms.
- Renderer from response to fence: about 510 ms, mostly admission and
  source-surface rebuild. CPU frame submission is 1.5 ms and GPU time is 7 ms.
- Engine: about 100 ms, including two state digests at 51 ms.
- Transport: about 34 ms (Electron parse, asset exposure and forwarding).

Each reply is 5.7 MB. Only 16 of its 56 view fields change per held step.
Bridge-only probe (`delta-probe.log`): a field-level delta would be 0.21 MB
and encode in 2.4 ms instead of 64.7 ms. It would also save most of the
37 ms write and 31 ms Electron parse/forward. The view could skip building
the 40 unchanged fields: `observations` at 2.5 MB, `operativeExposureV1` at
1.7 MB, `vesselLumenV1` at 0.46 MB and `moved` at 0.42 MB. The field-level
delta that followed is described below; no binary protocol was needed.

Bridge changes measured headless on the same state, revision 2 at 40 Hz,
median per held step (`ab-*.log`). Deferring the per-step snapshot and
archive freeze to the next reader cut 596–669 ms to 397–422 ms. The same
31-action sequence fell from 24.55 to 17.59 s. Checking the backend files once
per bridge action instead of per native call was 17.59 s against 18.74 s with
`RESECTIONLAB_REFERENCE_PATHS=native-file-check`. That difference is within
run-to-run noise on held steps.

Stills. Each arm and size wrote before, after-suction and after-sequence
stills (`source/<arm>-<size>/*.png`). The revision-2 and legacy stills are
pixel-identical at both sizes. At the default microscope camera, the
reflected dural flap hides the cavity, so the liquid step is not visible in
these stills. They confirm the same field and camera, not the pool. The
episodes differ in state: each arm reached its own final state id and 0.3–0.4
simulated seconds more or fewer, because the hold limit gives different tick
counts.

Footnote, the earlier fallback: before the asset was resolved, the legacy
arm at 1440 × 900 drew the 1 mm engine-cell fallback. Its figures were
39.1 fps, GPU 16 / 21 ms, held ticks 834 / 1,164 ms, response to fence
269 / 579 ms. They are not the operative scene and are kept only under
`live/fallback/`.

Not done: a pre-change latency baseline from a `git archive` export of
`84309f3e`. That code has neither the saved-state resume nor the control. It
can reach this state only by a cold replay of 1,513 actions, more than an
hour on current code and several hours on that code. No older number is
substituted. Evidence: `testcases/outputs/engine-speed-20261130/live/`
(`run-arms.sh`, `source/summary.json`).

### Live view delta (November 30)

A live practice step now answers with only what changed
(`resectionlab.view-delta.v1`; `src/resectionlab/surgical_view_delta.py`,
`desktop/src/surgical-view-delta.ts`). The desktop sends `viewBase` with a
practice start, resume, inspect and step. Every reply to such a request carries
a `viewToken`. A step that names the token of the reply the session last sent
receives:

- the changed top-level view fields, always including `stateId`;
- `observations`, `history` and the reply's `timeline` as tails after the
  base's first `from` entries;
- `viewDelta`: the `changed`, `removed`, `ledgers` and `carried` reply fields
  (`planningAdmission`, `practiceMetrics`, `timeline`), plus `removedCells`
  (`added`, `dropped`) when `removed` changed.

The renderer rebuilds the complete response before any check or consumer reads
it. Unchanged fields stay the base's own objects, and the view gains
non-enumerable `changedFields`. Anything else gets a full reply with a new
token. That includes another token, an intervening writer or archive navigation,
a reconnect (tokens carry a random per-session nonce), another case
or episode, a subclassed or resident engine, or a ledger whose prefix is not the
base's. A client that does not send `viewBase` gets the same replies as before.
Saved packages are unchanged.

Loading the same case's operative source surfaces preserves the live view token.
The asset reader reads the case and writes display transfers. The bridge still
flushes pending snapshots and clears its cached action identity on that request.
On the first grip after a source load, reusing the displayed base reduced the
response from 7.98 MB to 92 KB. Across two quiet pairs at 1440 × 900, median
view preparation fell from 286 to 35 ms and G-down to the first visible held
frame from 901 to 388 ms. At 1050 × 720 the corresponding times fell from
285 to 36 ms and from 950 to 375 ms. All eight runs reproduced the same seven
accepted states and acknowledged the terminal neutral state. One compact
reference frame coalesced while the tool was stationary. Two initial wide runs
overlapped unrelated tests and are excluded from the quiet timings. Release
timing showed no improvement in this comparison.
`RESECTIONLAB_REFERENCE_PATHS=source-read-view-base` restores the full reply.
The native receipts are in the three `first-grip-source-view-base-*` directories
under `qc/engine-continuation-20261203/` on the owner drive.

The bridge does not build what it will not send. It compares each top-level
state key of the new state with the base engine's (identity first, then value:
0.2–0.4 ms). It then omits from `SurgicalEngine.view` every field whose audited
state keys did not change, when the scene, guards and scenario declarations are
the same objects. These are the direct state copies, `scene`, `catalog`,
`protection`, `brainShiftV1`, `moved`, `deformation` and
`originalTargetResidualMm3`. Other fields are built and compared with the
client's value; only unequal ones are sent. The step forks the cached engine
(1.8 ms, against 42 ms for `clone()`). It passes `step()` the previous step's
own state id under the bridge's sole-writer flag, and reuses the step's metrics
for the view. `step()` now runs inside `native_backend.action_scope` for every
caller. Exactness checks:

- a 40-step generated-case test with removal, bleeding, mapping, a refusal and
  injury (`tests/test_surgical_view_delta.py`);
- every step of the 27-step late-state probe (`delta/probe-verify.log`): the
  rebuilt view equals, field for field, the view built without deltas;
- frozen workloads A, B and D: every recorded state id is unchanged.

Headless, late state, revision 2 at 40 Hz, median of 18 held steps
(`delta/time-1.log` before, `delta/probe-delta-3.log` after): bridge dispatch
fell from 399 to 159 ms. The engine step fell from 119 to 91 ms (one digest
instead of two). The reply fell from 5.71 to 0.18 MB, and encoding from 64 to
2.3 ms.

Hidden harness after the change (`delta/live/`, `run-arms.sh`,
`summary.json`), same protocol as above. Every held tick was a delta reply
(32 of 32 per arm). Values are median / p95 ms. The "before" rows are the table
above, taken before both this change and the viewer's incremental admission
(`76d83641`). Its transport column did not include the main-to-renderer IPC.

| Arm, size | Engine | View + encode | Transport | Main → renderer | Merge | Reply MB | Beyond engine | Held tick input-to-visible |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Legacy, 1440 × 900, before | 110 / 129 | 397 / 490 | 36 / 46 | — | — | 5.7 | — | 1,077 / 1,279 |
| Legacy, 1440 × 900 | 72 / 130 | 71 / 107 | 4.1 / 5.3 | 14.6 / 25.3 | < 0.1 | 0.60 | 90 / 127 | 203 / 244 |
| R2 40 Hz, 1440 × 900, before | 105 / 117 | 373 / 393 | 32 / 37 | — | — | 5.7 | — | 1,010 / 1,089 |
| R2 40 Hz, 1440 × 900 | 76 / 97 | 59 / 100 | 2.1 / 2.8 | 5.7 / 14.5 | < 0.1 | 0.14 | 67 / 109 | 184 / 224 |
| Legacy, 1050 × 720, before | 96 / 132 | 357 / 376 | 32 / 35 | — | — | 5.7 | — | 989 / 1,021 |
| Legacy, 1050 × 720 | 72 / 130 | 70 / 108 | 4.0 / 5.4 | 14.6 / 25.3 | < 0.1 | 0.60 | 90 / 126 | 203 / 234 |
| R2 40 Hz, 1050 × 720, before | 103 / 156 | 362 / 391 | 35 / 36 | — | — | 5.7 | — | 1,018 / 1,119 |
| R2 40 Hz, 1050 × 720 | 80 / 87 | 60 / 104 | 2.2 / 2.8 | 5.9 / 15.2 | < 0.1 | 0.14 | 69 / 112 | 184 / 223 |

Response to fence is now 39–52 ms (median). The held sequences ran
0.32–0.34 simulated seconds per wall second end to end, against 0.08–0.09
before. The engine alone ran 1.24–1.25. That is 4.0–4.2 substeps per wall
second, and 13.4 world ticks per wall second at 40 Hz. Trusted clicks and hold
starts were 409 / 1,100 ms (revision 2) and 916–926 / 3,423–3,511 ms (legacy).
Rendering while stepping was 52–53 fps for revision 2 and 65–69 fps for legacy.

Gates:

- **Reply under 0.3 MB:** met for revision 2. Not met for legacy:
  `vesselLumenV1` (0.49 MB) changes on every legacy held step, so it is sent
  whole.
- **View, encode, transport and merge under 40 ms median and 60 ms p95 beyond
  the engine step:** not met (67–90 / 109–127 ms).
- **Held-tick input-to-visible under 100 ms p95:** not met (223–244 ms).

The remaining Python time is the fields that are rebuilt every step and then
compared. On the late state these are `displayFieldPoolsV1` (14 ms),
`vesselLumenV1` (13 ms; it reads `vascularGraphV1`, which changes on every held
step), the physics descriptor (9 ms) and the `operativeExposureV1` summary
(7 ms). The display fields take another 6 ms. Skipping those would need audited
dependencies inside the lumen, pool and exposure modules. Each held tick still
waits for its accepted frame before the next request.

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

#### Registered CUSA after source-covered mesh omission

The ordinary production renderer reopened the same action 274 checkpoint using the explicit saved-state
practice control. Both sizes used the same registered source, 12 mm camera, twelve trusted wheel notches in
four batches while Space was held, and ordinary checked retraction. The filmed and quiet runs used
`index-BitVK6qQ.js` (SHA-256 prefix `bd3893388ae3`), engine implementation `2c6211e4168f…`, and the same
input plan. The quiet runs captured stills outside the timed gesture. All four runs used ordinary renderer
caching without the frozen-view probe.

| Capture | Viewport | First moving fence from each batch's first notch (ms) | Full milestone fence (ms) | First settled cut (ms) | Space-up to original neutral fence (ms) |
| --- | --- | --- | --- | ---: | ---: |
| Filmed | 1440 × 900 | 671, 2718, 994, 2387 | 671, 2718, 2544, 4157 | 1576 | 353 |
| Filmed | 1050 × 720 | 2877, 270, 1494, 1900 | 2877, 1089, 2998, 3310 | 5592 | 425 |
| Quiet | 1440 × 900 | 286, 2919, 879, 1566 | 626, 2919, 2210, 3026 | 1313 | 425 |
| Quiet | 1050 × 720 | 292, 2785, 841, 1572 | 643, 2785, 2192, 2936 | 1309 | 399 |

| Capture | Viewport | Held GPU FPS | GPU FPS through original neutral | World ticks / simulated s / wall s | World ticks per wall s | Simulated s per wall s |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| Filmed | 1440 × 900 | 4.52 | 4.47 | 96 / 2.40 / 11.90 | 8.07 | 0.202 |
| Filmed | 1050 × 720 | 4.30 | 4.31 | 136 / 3.40 / 12.31 | 11.05 | 0.276 |
| Quiet | 1440 × 900 | 4.87 | 5.06 | 92 / 2.30 / 9.85 | 9.34 | 0.233 |
| Quiet | 1050 × 720 | 4.90 | 5.01 | 92 / 2.30 / 9.54 | 9.64 | 0.241 |

FPS counts completed non-preview GPU frames. The quiet held windows contained 46 frames over 9.450 s and
45 over 9.175 s. Through the original neutral fence they contained 50 over 9.875 s and 48 over 9.574 s.
The cut remained below real-time simulation and the display rate remained around 5 FPS with capture disabled.
Every run fenced 15 of 15 states sent by the live loop, reached all four milestones before release, advanced
3.00 mm, sent and acknowledged the original neutral state, and passed the guarded retraction. Separate endpoint
inspection was unused. Matched before and retracted poses and cameras showed a persistent cavity. Each run
removed 715 sub-samples (11.171875 mm³) and cleared five whole cells. Both quiet runs reached the same exact
neutral (`0bbb8bea…`) and retracted (`0fddce0f…`) state IDs.

The largest quiet frame gaps were 2.421 s wide and 2.379 s compact at the same admitted quantum 6
(`ce743f7c…`). Its delta reached the viewer in 0.2 ms after receipt, and its original GPU fence followed
1.808/1.788 s after receipt. The source update accounted for 1.313/1.318 s, with zero modeled geometry
jobs in that interval. Physics kept advancing while the prior frame stayed visible. Later tissue-changing
quanta 19 and 20 took 0.878–0.987 s in the engine before delivery, showing a separate cost in physical
stepping.

All four ordinary openings admitted registered source replacements for 23 modeled layers and packed
15,231,068 bytes of labels in one worker job. For each run, the three cut-related admissions joined the
actual partial label installs on case, scene, display identity, state and model/source generations. They used
zero modeled geometry worker jobs. The original film wrapper exited 2 because its omission check selected the
uncovered-geometry change count. The independent receipt join verifies the intended omission on the immutable
film data. The corrected quiet observer passed at both sizes. The matched action 274 Surgeon crops from the
prior renderer and source-covered renderer were pixel-identical in all six comparisons.

The saved-state click-to-admission measurements were 10.892/10.339 s on film and 11.484/21.268 s quiet,
wide/compact respectively. Bridge responses were 2.845/2.671 s and 2.859/2.824 s. The quiet compact opening
spent 14.922 s in the modeled-state install span after label packing, compared with 4.554–4.593 s in the other
three arms. The preceding 75.837/80.936 s openings used the diagnostic worker cache, so those measurements
combine the effects of cache and renderer differences.

The local records are `qc/engine-continuation-20261201/live/declared-cusa-source-covered-film/` and
`declared-cusa-source-covered-quiet/` on the owner's drive. The film record contains decoded movies, original
receipts, `cusa/coverage-reassessment.json` and `matched-surgeon-rgba-proof.json`. The quiet record contains
the matched stills and `cusa/observed-cusa-evidence.json` alongside the complete fence receipts.

#### Renderer cost at registered CUSA sag onset

The first cut in the wide film changed 249 of 260 accepted vessel paths when brain sag began. The source
scene rebuilt 253 pieces, including neighboring bores at shared junctions. An exact replay of the five
published states through quantum 6 found 1,640 ms of vessel work on the main thread in the instrumented
Node reference run. Sampling attributed about 1.1 s to repeated signed-distance queries for junction
clipping. The display projected the new brain-shift lattice in a separate 391 ms.

The bore queries now group consecutive cone spans in an ordered bounds tree. A branch is skipped only
when its positive distance lower bound would have skipped each contained span under the existing rule.
The brain-shift projection marks the conservative voxel bounds of each sample's finite support and
evaluates the existing RAS weights inside those bounds. Each dense shift packet is decoded once.
The final version also evaluates cone and grid coordinates directly, packs taper samples by bucket,
and retains the existing arithmetic and sample order.

| Quantum 6 work | Reference | Bounds and single decode | Final renderer |
| --- | ---: | ---: | ---: |
| Direct source-scene update | 1,540 ms | 862 ms | 629 ms |
| Instrumented vessel lumen update | 1,640 ms | 921 ms | 678 ms |
| Instrumented brain-shift grid update | 391 ms | 351 ms | 246 ms |

All three arms installed the same state IDs and rebuilt the same vessel pieces. Mesh positions, normals,
indices, attributes and owner arrays matched byte-for-byte across all 339 meshes. The shift textures,
packed labels, cavity clip and three registered pick witnesses also matched. These CPU measurements
used the renderer's synchronous test backend in Node. Live input latency and completed desktop frames
still need measurement. The common inputs, separate renderer files, profiles and checksum receipt
are on the owner's drive in
`qc/engine-continuation-20261201/live/source-q6-registered-ab-20261203/`. The final renderer's receipt is
in `scalar-renderer/comparison.json` under that directory.

Large registered vessel updates now prepare two batches of affected walls and the associated
brain-shift grid on dedicated workers. The previous accepted scene and its picks stay available
while they run. The renderer installs the result with the current view and tools before submitting
the frame for a GPU fence. A stale result cannot install across a changed view or source. If a worker
fails, the same geometry builder runs on the CPU admission path.

The production Electron comparison replayed the same accepted q0, q3, q5 and q6 packets from the
registered checkpoint at each size. It used the same camera in each pair and captured stills after
measurement.

| Viewport | Scalar receipt to completed fence | Worker receipt to completed fence | Source-scene update, scalar → worker |
| --- | ---: | ---: | ---: |
| 1440 × 900 | 951 ms | 533 ms | 668 → 49 ms |
| 1050 × 720 | 960 ms | 552 ms | 670 → 49 ms |

The workers prepared q6 in about 400 ms at both sizes and transferred 16.45 MB. At the reported
fence the cavity had grown from 10,744 to 11,176 triangles in each arm. The settled renderer stills
were pixel-identical at each size, with the same cameras, owner picks, mesh buffers, packed labels
and coarse and dense shift textures. These measurements cover the renderer receipt to GPU completion
for replayed engine views. The first changed frame remains above the 100 ms interaction target.
The four receipts, settled stills and verification are in `atomic-workers/electron-comparison.json`
and its neighboring folders in the same local archive.

The localized junction pass preserves a triangle when one vertex is farther from every guarded
neighboring bore box than the triangle's longest edge. Its exact signed distances cannot change whether
the original clip keeps them. The remaining triangles use the existing full distance whenever
its magnitude matters and an ordered sign test for terminal subdivision and bisection. All
fifteen published frames and the starting view matched the full traversal byte for byte in the
source replay. The comparison covered ownership, picks, clip fields and both shift textures.

With the narrowed worker request and the same physical packets, the localized pass reduced
receipt to completed fence from 549 to 407 ms at 1440 × 900 and from 525 to 400 ms at 1050 × 720.
Worker preparation fell from 390 to 260 ms and from 379 to 248 ms, respectively. Both arms
fenced the updated cavity and matched settled geometry, ownership and camera at each size.
These are receiver timings from the matched production replay. The full scene and Electron
receipts are in `local-junction-work/` in the same archive.

A follow-up kept the localized junction code and tested an exact coarse shift projection in source-grid tiles.
Each tile used its RAS corner bounds to discard samples whose support could not reach it. The remaining
samples contributed in the original bucket order. All 16 registered coarse and dense grids matched, including
the 90 × 83 × 91 q6 grid. An isolated repeated comparison reduced the coarse and dense grid cook from
about 206 ms to 101 ms. A separate vacancy experiment retained the rest-space gate when its selected removed
cells matched exactly. At q6 the moving vacancy changed, while the same 30 removed cells defined the gate.
Rebuilding that gate alone took about 1 ms on the recorded input.

The final combined build took 479 ms from q6 receipt to completed fence at 1050 × 720 and 445 ms at
1440 × 900. The pinned renderer took 439 ms and 423 ms. The shift worker itself dropped from 199 to 166 ms
and from 218 to 168 ms. The vessel workers still took longer than the shift worker. Both viewport pairs matched
accepted states, geometry, owner picks, labels, camera, shift and vacancy textures, and settled pixels. The
renderer retained the existing paths. The extra vessel worker also lacked a measured completed-fence gain.
A separate profile measured 33 ms for the accepted shared-pia update and 36 ms for source-vacancy sync.
The exact inputs, candidate source, measurements, and GPU receipts are under `shift-locality-work/`
in the same archive.

At the two fixed 12 mm projections, conservative bounds on the preceding and
accepted walls put 45 compact and 46 wide paths inside the color, depth or
in-pane pick frustum. The offset lamp can add shadows from outside the view.
Including shadow casters raises the total to 71 of 253 affected meshes at both
sizes. Cooking those walls still needs neighboring bore data from 27 further
paths. The bounds contained all 402,209 old and 402,207 new affected vertices.
A 20 mm camera pan exposes a triangle on an excluded path, and changing the
pane aspect alone exposes another. Live publication continues to install the
complete scene. A view-specific result would need to bind camera, light, pane
and display mode to the published state before drawing, picking or exporting.
See `q6-frustum-admission/visibility-audit.json` under the registered q6 archive.

Quantum 6 was the only vessel rebuild after opening in the 16 recorded packets.
Only five of the 253 recooked paths retained exact position and normal buffers.
Reusing identical whole buffers could save up to 0.88 MB of a 16.45 MB worker
transfer and 65 KB of the 4.65 MB uploaded for either recorded viewport.
Partial uploads could save 113 KB across 1,677 ranges. The expensive bore
calculations would still run. See `q6-buffer-reuse/receipt-summary.json`.

Caching every source-vertex attachment saved about 15 ms in serial vessel
preparation before transfer costs. Packed normals saved about 11 ms. Two
variants that pruned junction distance queries took longer. All 16 packet
comparisons preserved geometry and owner buffers. These trials have CPU
timings only. See `rest-vessel-attachments/receipt-summary.json` in the same archive.

#### Native manual interaction on the registered field, December 3

The owner's 28.824-second recording matches the CTRL_1277 Frazier practice package
at action 282, state `ee15f479…`. It had 40 Hz stepping, a 4³ removal field and a
local Hex8 patch. It predates cut-boundary transport and hydrostatic fluid law 2.
Across its 1,554 frames the requested tip first appeared at 6.743 s and the request
reached the 1.5 mm leash at 6.963 s. The large red change at 8.135 s preceded the
vacuum request at 23.543 s. No recorded frame confirmed tissue purchase. The owner's
input packets and resulting episode were unavailable for attribution of that wound.

A new manual episode from the same saved state reproduced the control problem.
Dragging directly on the field orbited the camera while steering was armed. Depth
keys advanced and retracted the accepted tip. Withdrawal was disabled for lack of
an exterior placement. The 16 appended actions included 14 moves, one activation
and one deactivation. The engine recorded ten new blunt cortical collision events,
seven before vacuum, with 9 mm³ of additional contusion and 10 mm³ of laceration.
No fluid was aspirated. The original movie, frame timeline, build hashes and
separate reproduction are in `qc/engine-continuation-20261201/live/registered/owner-manual-20261202/`.

Two subsequent manual episodes used compatible 40 Hz stepping, Hex8 mechanics,
cut-boundary transport, the 4³ removal field, hydrostatic law 2 and the finite
Frazier contact declaration. These are distinct interactions with separate starting
states and immutable builds. The two episodes and the original traces are in
`qc/engine-continuation-20261203/live-native-candidate/` on the [owner drive](local-storage-ledger.md).

| Native input and window | Completed GPU frames/s | World ticks/wall s | Simulated s/wall s | Input and visible response |
| --- | ---: | ---: | ---: | --- |
| 1440 × 900, first stationary Frazier hold | 4.99 | 10.70 | 0.267 | Activation accepted in 452 ms, purchase visible in 1,150 ms. Release accepted in 264 ms and visible in 337 ms. |
| 1050 × 720, three CUSA cutting holds | 6.50–6.91 | 11.39–12.20 | 0.285–0.305 | The three visible cut changes took 898, 741 and 1,057 ms from Space down. |

The wide frame rate counts completed non-preview GPU frames between G down and G up.
The world rates cover the entire live loop including neutralization. All five published
wide states reached a GPU fence. The tip stayed stationary while the vacuum held
two source owners in this first trial. Checked axial withdrawal and exchange to irrigation succeeded
later in the same saved episode with the injury ledger unchanged.

The compact 55-second normal-speed recording starts at action 275. The operator
advanced by keyboard and wheel, held Space at three depths and retracted. Each
hold published one newly cut geometry, or 0.34–0.43 new cut states per wall second
over the individual loops. Together they removed 273 sub-samples (4.265625 mm³).
Across the filmed loops, all 33 streamed states reached a GPU fence. Matched movement
inputs had p95 240 ms to accepted motion and 553 ms to its visible frame. Lateral
reversal, checked withdrawal and exchange to Frazier were saved after the film.
The full continuation to 316 also recorded 13 mm³ more contusion and 10 mm³ more
laceration. The appearance combines those injuries and CUSA removal. Gross irrigation
and removal were both 76.67 mm³ with zero liquid retained at the end. This film
does not demonstrate local field clearance or moving Frazier traction.

#### Continuous checked desktop sequence with fluid law 2, December 3

The 1440 × 900 and 1050 × 720 production windows resumed the same registered CTRL_1277
CUSA standoff at action 275 (`adc82949…`). Both used 40 Hz stepping, local Hex8 mechanics,
cut-boundary transport revision 1, the 4³ removal field, hydrostatic liquid law 2 and the
finite Frazier mouth declaration. Trusted desktop input drove the ordinary pose, Apply,
withdrawal, exchange and live grip controls. Both arms saved action 293 (`a6384fa3…`)
with the Frazier inactive and outside the field. Each saved package retained the starting
12 injury events and 30 mm³ of recorded prior laceration.

| First observed GPU-visible state (seconds from recording start) | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: |
| CUSA cavity, 719 removed sub-samples and 5 cleared cells | 4.72 | 4.61 |
| Hydrostatic irrigation | 5.65 | 5.50 |
| After local CUSA aspiration | 6.24 | 6.11 |
| Checked CUSA withdrawal, cavity clear of the tool | 8.34 | 8.27 |
| Frazier grip acquisition | 19.83 | 19.57 |
| Frazier has drawn the held wall by 0.500 mm of tip travel | 21.80 | 21.52 |
| Neutral grip release | 22.68 | 22.39 |
| Final checked Frazier withdrawal | 25–26 | 25–26 |

The fixed microscope camera shows a new cavity edge during the accepted CUSA stroke. The
shaft and sleeve cover part of the cavity until withdrawal. At identical camera and CUSA
pose, small pale translucent patches appear after the irrigation pulse and mostly disappear
after aspiration. The modeled pulse retained 6.666666 mm³. The following step aspirated
0.687288 mm³ and spilled 2.298346 mm³, leaving 3.681032 mm³. At the end 0.138176 mm³
remained and the integer hydrostatic balance closed exactly. Physical adhesion remains
unresolved. The nearby cut-wall probe put the closest wet cell 0.772 mm from the posed
wall on this cut.

During the Frazier draw the held source owners moved 0.395 and 0.408 mm at the measured
0.500 mm tip displacement. The fixed-camera loaded and released views show a subtle change
in the exposed cavity wall. The shaft masks the directly held owners at this view angle.
The accepted poses, owner deformation vectors and matching GPU fences supply the direct
motion evidence.

| Moving-grip measurement during capture | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: |
| Completed non-preview GPU frames/s during the held input | 5.23 | 5.28 |
| World ticks/s through neutral release | 8.72 | 8.83 |
| Simulated seconds per wall second | 0.218 | 0.221 |
| Activation accepted / first visible (ms) | 287 / 364 | 281 / 355 |
| Release accepted / first visible (ms) | 732 / 919 | 719 / 899 |
| Matching GPU fences for streamed states | 7/7 | 7/7 |
| First matched draw accepted / its changed tissue state visible (ms) | 683 / 862 | 683 / 853 |
| Fenced states with changed held or released owner deformation per wall second | 1.56 | 1.58 |

The motion, physics and visibility rates remain below the real-time targets. These measurements
come from the filmed arms. The 30.000-second versions use the contiguous interval from the first
frame through the checked withdrawal and settled tail. Both full one-minute captures, timestamped
matched stills, source-frame hashes, and production workspace saves are retained in
`qc/engine-continuation-20261203/live-native-candidate/integrated/` on the [owner drive](local-storage-ledger.md).
The renders use `index-Bbwa8XIn.js` (SHA-256 prefix `b836f9294911`).
A separate checked CUSA withdrawal from the same pre-cut state produced a tool-clear
before view at each size. `matched-tool-clear/` pairs it with the filmed end view at
the identical camera, with both hands withdrawn and zero versus 719 new sub-samples.

A separate uncarved wide preflight moved 0.25 mm outward and then 0.50 mm in the
opposite direction. The reversal reached the accepted engine pose in 78 ms and its
matching GPU fence in 144 ms. It overshot the original standoff by 0.25 mm, which
stopped that preflight before cutting. The trusted events and matching state receipts
are in `integrated/reversal/`.

A separate 1440 × 900 setup check opened the uncarved parent action 250. Starting practice
installed the 40 Hz world clock and sub-cell removal field at actions 251 and 252. Both
hands remained withdrawn. The **Local tissue mechanics** panel offered **Limit Frazier
tissue grip to supported cut walls** after **Transport cut boundaries with local tissue
motion** was selected. The ordinary **Use continuum at proposed tip** action accepted
both revision declarations at action 253 (`f3b7610a…`). Unchecked, checked and accepted
stills and the returned action are in `live-native-candidate/finite-mouth-ui/` under the
same owner-drive study.

#### Continuous checked desktop sequence with local wetting, December 3

The production app resumed the registered action 275 standoff (`418463791b64…`) with
the declared 40 Hz clock, local Hex8 mechanics, 4×4×4 removal field, transported cut
boundary, finite Frazier contact and fluid law 3. The harness used trusted pointer,
keyboard and wheel events on ordinary controls. Both arms used the same 12 mm microscope
camera. The CUSA cut used the checked **Apply tool** stroke, followed by a stationary
0.20-second irrigation pulse and a 0.12-second aspiration pulse. Live **G** and two wheel
notches acquired and drew the same Frazier contact, then neutralized it before checked
withdrawal. Confirmation of physical input and publication came from matching engine
states and non-preview GPU fences.

| First visible event (seconds from capture start) | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: |
| New CUSA cavity | 4.21 | 4.04 |
| Irrigated state | 5.08 | 4.91 |
| Cleared after aspiration | 5.67 | 5.46 |
| Frazier holds two owners | 19.50 | 19.00 |
| Frazier has drawn back 0.50 mm | 21.51 | 20.97 |
| Grip released | 22.45 | 21.80 |
| Checked final withdrawal | 25.80 | 25.10 |

The cut removed 719 sub-samples (11.234375 mm³ of sub-cell removal), and the removal
count increased by five whole cells. The irrigation pulse added 6.666666 mm³ to the dry cut field.
Aspiration removed the admitted fluid. Final integer input and removal were both 34,952,536
quanta, with zero spill and ending inventory. The 0.50 mm draw moved the held owners
0.395 and 0.408 mm. The injury ledger remained identical to the opening ledger, with
12 earlier events. Both hands finished withdrawn at action 293 (`c0cfcf848650…`). An
independent [matched dry, wet and aspirated study](surgical-physics-v2.md#fluid-law-revision-3-local-transport-and-an-exterior-outlet)
tests whether the wet signal lies on supported cut-wall geometry. The movie holds the same
camera and accepted tool pose during irrigation and aspiration. In the native cavity crop,
irrigation changed 373 and 216 pixels by at least eight RGB levels. The dry-to-dry crops
differed by 63 and 28 pixels at the same threshold. The wet signal is subtle in the movie.

The filmed moving-grip intervals had 5.40 and 5.13 completed GPU frames/s, 8.28 and 8.73
world updates/s and 0.207× and 0.218× simulation speed. Activation reached the engine in
351 and 337 ms, and the matching GPU fence followed at 434 and 411 ms. Release reached
the engine in 771 and 687 ms, and the matching fence followed at 984 and 870 ms. All seven
streamed grip states were fenced at each size. These captured intervals still miss the
real-time gates.

The full continuous captures and the 30.000-second playback copies share their first 900
decoded frames. Both short copies include the complete checked withdrawal. Separate checked
pre-cut withdrawals (`b0a43736668b…`) provide matching tool-clear stills with zero new
sub-samples. The compositor samples, movie and source checksums, stills and saved packages are in
`qc/engine-continuation-20261203/live-native-candidate/integrated-law3/` on the [owner drive](local-storage-ledger.md).
The snapshot uses production bundle `index-Bo4hEMuN.js`, checked world binary `0235ac7a4e3f…`,
and engine implementation `4a4160138a64…`.

#### Native drag completion and the oblique Frazier view, December 3

At 1050 × 720 the unmodified renderer received three native mouse sequences with a
primary-button down, coordinate-changing moves reporting `buttons=0`, and a release at
the new endpoint. They produced zero accepted motion. With the reviewed endpoint fix,
four viewport and two pad drags each committed one inactive motion quantum. The ±19 px
viewport pair moved 0.375 mm each way. The larger viewport and pad pairs reached the
0.500 mm quantum cap, with 0.708 mm and 0.191 mm remaining to their requested targets.
The three reversals returned to the exact opening tip coordinates and camera. The six
delivered pointer releases reached the engine in 113–236 ms and a matching GPU fence in
138–559 ms.

At 1440 × 900 the native app opened the exact Law 3 pre-grip at action 285, and the
operator made two stationary **G** acquisitions and releases. No accepted tip translation
occurred in either held loop. After ordinary **Activate tool**, the checked **Move tool**
step at action 303 translated the tip +0.250079 mm in R. An exact replay of all 20 accepted
states found 0.462 and 0.476 mm of movement in held owners 1903730 and 1903897. The modeled
reaction reached 0.01790 N. **Release tool** neutralized both contacts and left 0.0083 and
0.0086 mm of residual owner displacement at the stationary pose. Checked withdrawal
traveled 50 mm and ended with both hands out at action 305, with the opening injury and
removal ledgers unchanged. The ordinary move took 2,461 ms to return and 2,913 ms to its
matching GPU fence. The native first-input recording covers the first **G** release at
action 288. Subsequent actions have input, acceptance and publication receipts.

The paired continuous checks repeated the same Law 3 sequence in the fixed 32°/105°
microscope view selected by the supported-wall visibility comparison. The film at each
size shows the displaced cavity rim during a 0.50 mm draw. Each 30.000-second delivery
matches the first 900 decoded frames of its full capture, with checked withdrawal at
26.15 and 25.92 seconds. The 1440 × 900 and 1050 × 720 moving-grip intervals had 5.01 and
4.70 completed GPU frames/s, 7.80 and 7.95 world updates/s, and 0.195× and 0.199× simulation
speed. All seven streamed states were fenced at both sizes. The new view improves tissue
visibility and the motion still misses the real-time gates.

The stationary neutral check still runs before a held grip state can be committed. When
that exact engine and action reach release, the bridge reuses the detached result and
commits through the ordinary cancellation fence. Alongside the checked endpoint, it
retains just the new action and receipt from history. With the archived oblique Law 3
grip inputs, the reference release took 196–236 ms and reuse took 5.3–5.4 ms. All seven
state IDs, the final snapshot and the merged view matched. The separate mailbox-to-commit
pair measured 235.75 ms with the reference path and 6.46 ms with reuse. These timings end
at bridge commit. `RESECTIONLAB_REFERENCE_PATHS=live-grip-neutral-reuse` selects the
previous solve at release. The paired receipt is under
`qc/engine-continuation-20261203/neutral-grip-release-reuse/` on the owner drive.

In four reciprocal-order 1440 × 900 production desktop runs, every arm reproduced
the archived seven accepted state IDs and their seven matching GPU fences. Each
arm moved the held tip by 0.50 mm before release. The neutral step fell from
190.9 to 6.1 ms at the median. Median key-up to the visible neutral frame fell
from 709 to 616 ms. The prior move was already running when the key came up.
Release dispatch to the start of neutralization took 340 and 372 ms, and neutral
commit to completed frame took 175 and 234 ms, respectively. The four receipts
are in `neutral-grip-release-reuse/native-wide-a45be4fb-registered/paired-neutral-native.json`
in the December 3 archive.

An accepted G-up now cancels a still-uncommitted grip move when it wins the request
fence. A move that has won the fence stays in the recording. In the matched native
wide test, G-up arrived during a second 0.250 mm draw from the same accepted pose.
The reference completed that draw. The new path kept the prior tip position. Release
IPC to neutral commit fell from 446 to 7.4 ms, and trusted G-up to the matching neutral
GPU fence fell from 838 to 231 ms. Both arms then accepted and fenced ordinary exterior
withdrawal with both hands out. Independent engine replay reproduced each arm's
committed IDs and checked the 50 mm withdrawal with unchanged injury and removal
ledgers. `RESECTIONLAB_REFERENCE_PATHS=live-grip-move-preemption` selects the previous
interactive behavior. Receipts are in `grip-release-preempt-move/` in the December 3 archive.

In a separate hands-on 1440 × 900 test at action 285, holding G for 1.806 s
acquired two cut-wall owners and releasing G neutralized vacuum. All seven
accepted states reached a matching GPU fence. The first held frame appeared
1,003 ms after key-down and the neutral frame 338 ms after key-up. Two short
Right and Left keypresses then moved the inactive tip 0.0833 mm each way,
restoring the starting RAS position exactly. The corresponding frames appeared
332 and 396 ms after key-down. The fixed camera and unchanged removal ledger
are recorded with the input trace in
`neutral-grip-release-reuse/visible-wide-a45be4fb/personal-cua-frozen/`.

In a hands-on compact run on `b7c450ec`, the first G hold acquired two
cut-wall owners. G-down to the first displayed grip took 459 ms and G-up to
visible neutral took 110 ms. S went down 13 ms after G-up and remained down
for 229 ms, through the neutral frame. The app recorded no S movement. A
later W press moved the inactive tip 0.083 mm. The second G hold showed
vacuum after 306 ms but acquired no tissue, then showed neutral 85 ms after
release. The ordinary Withdraw button completed at action 313. Its matching
frame appeared 2.24 s after the click, with both instruments out. The raw
keyboard trace and receipts are in `visible-grip-compact-b7c450ec-r1/` in the
December 3 archive.

The controller now retains a newly pressed direction through a successful
G-up while that key stays down. In the matched compact window the reference
dropped the held S input. The corrected controller started two inactive moves
after neutral and moved 0.538 mm. Both arms completed a checked withdrawal.
In a repeat, pressing S 13 ms after G-up and holding it through neutral
moved 0.541 mm. Releasing S before neutral, holding Space through neutral,
leaving the pad with Tab or continuing to hold an S pressed before G-up each
produced zero subsequent steering. The native input, action and GPU timing
receipts are in `held-s-release-native-b7c450ec-plus-ui/` and
`held-s-release-native-safe-controls/` in the December 3 archive.

In the freshly built compact app at `62ad4eef`, a hands-on G hold at action
285 acquired two wall owners. The first held frame took 440 ms and release
took 97 ms to become visible. S went down 14 ms after G-up, while release
was still pending. Three inactive moves retracted the tip 1.042 mm and W
reversed it by 0.583 mm. The first moving frames appeared 287 and 341 ms
after the respective key presses. Every move started while its key was
down. The ordinary withdrawal then retracted the tip 50 mm at action 297
and appeared 1,242 ms after the click. The camera and removal count stayed
fixed. See `visible-primary-final-frazier/` in the same archive.

The archived matches, local inputs, movie source frames and saved checkpoints are in
`qc/engine-continuation-20261203/live-native-candidate/pointer-completion-native-review/`
and `integrated-law3-oblique/` on the [owner drive](local-storage-ledger.md).

#### Progressive cut and held direction reversal, December 3

The fixed oblique camera recorded four ordinary checked CUSA applications of 0.20 seconds
each along the original 3 mm stroke. The same Law 3 checkpoint advanced through strictly
increasing source-owner removal masks of 16, 239, 495 and 726 sub-samples at both sizes.
The third step stopped after 94.5% of its requested travel for tissue aspiration. The fourth
reached the original endpoint and brought the total to 11.34375 mm³ of sub-cell removal.
The opening injury ledger was unchanged. The 6.666666 mm³ irrigation pulse cleared after
aspiration, with zero ending liquid and spill. The two 31-second unspliced excerpts include
all four cut states, the irrigation and aspiration, the Frazier sequence and the final checked
withdrawal. Both are decoded-frame matches to the starts of their full 60-second captures.

At the first pit the shaded depression and visible tube were separated by 47–49 native
pixels in the wide view and 37–38 in compact. The 16 removed source-grid centers were
1.883–1.949 mm from the accepted tip and 1.875 mm forward along the shaft. They were
1.35–1.83 mm farther from the microscope than the tip. The declared powered radius is
2.0 mm, from the 1.5 mm working radius and 0.5 mm assumed fragmentation margin. The
0.5 mm outer radius metal tube ends at the working center. The visible separation includes
a real physical gap between the metal and the removed sample centers.

On that intact registered line, a scratch comparison of 288 trusted rays through the
authored 0.39–0.50 mm annulus found a 1.618 mm minimum pial gap at the first filmed pit
pose. The unchanged powered Apply with amplitude, vacuum and irrigation set to zero
stopped on the aspiration hold with a 1.438 mm minimum gap and no removal or injury.
An inactive checked approach began recording injury at 1.125 mm of advance while the
annulus remained at least 1.243 mm from the pia. These checks expose a reach limit for
contact-only annular acquisition along this guarded line. The experiment kept the current
laws and used the illustrative authored bore geometry.

Two further checked approaches on intact CTRL_1277 tissue rotated the tip
7.00° and 6.84°. Both hit the existing aspiration hold with 1.469 and
1.416 mm of clearance from the metal ring to the pia. All 216 registered
rays per approach had trusted support. On the existing cut wall the
corresponding support was unknown. Each trial preserved the injury, removal
and liquid ledgers.

A flat generated coupon isolated a second cause. The stock rounded shaft
cap first touched the registered surface while the open metal rim was still
0.4999–0.5001 mm away. At that pose continuous triangle contact preceded
contact with any removal sample center. The 288 sampled rays through the
rendered annulus crossed the flat face once the metal rim reached its plane.
That last pose was a geometry probe. The ordinary zero-effect approach stopped
earlier at the coupon's closed-access guard and then withdrew. Eleven controls
preserved the tissue and fluid state. These probes place separate bounds on
the current shaft and working-tip approximations. See `annulus-feasibility/`
under the progressive-film archive for the retained evidence.

Experiments in fresh porcine tissue found that tip impact and fluid forces during
the forward stroke both contributed to fragmentation. Integra reports up to
0.355 mm of tip stroke for one 23 kHz Excel handpiece and describes suction
drawing tissue into contact. Neither source establishes the simulator's 2 mm
spherical treatment reach. A contact-based model would need the posed distal
surface, its swept motion, and the displacement of supported tissue drawn toward it.
[Bond and Cimino, 1996](https://pubmed.ncbi.nlm.nih.gov/8701547/) · [Integra CUSA Excel technical brief](https://app.sales.integralife.com/advanced-energy/tissue-ablation/cusa-excel/cusa-excel-system/cusa-excel-technical-brief.pdf)

The Frazier drew both owners 0.395 and 0.408 mm at a 0.500 mm tool displacement, then
reversed 0.250 mm in the same hold. The reversal reached the engine and matching GPU fence
in 474/673 ms at 1440 × 900 and 601/808 ms at 1050 × 720. The filmed grip ran at 6.04 and
5.53 completed GPU frames/s, 8.99 and 8.08 world updates/s, and 0.225× and 0.202× simulation
speed. The accepted grip streams had 10/10 and 9/9 matching fences. Both hands finished
withdrawn at 28.51 and 29.38 seconds. The films, raw frames, mask proof, motion and gap
receipts, and matched tool-clear stills are in
`qc/engine-continuation-20261203/live-native-candidate/integrated-law3-progressive/` on the
[owner drive](local-storage-ledger.md).

A separate hands-on trial used the compact production app at device-pixel ratio 2.
From the registered Law 3 state at action 275, a single click on **Apply tool**
requested the original 0.8 s powered stroke in one command spanning 32 world
ticks. The accepted reply arrived after 1,992 ms and its matching GPU frame
after 2,836 ms. The main process handled the request for 1,846 ms, then the
reply took another 141 ms to reach the renderer. Action 276 reproduced the
historical state ID and removed 719 sub-samples (11.234375 mm³), emptying five
source cells. A click on **Withdraw tool** with a 1 s duration retracted the
CUSA 50 mm. The reply arrived after 1,795 ms and the matching frame after
1,892 ms. The camera and removal count stayed fixed through withdrawal. With
the metal clear, the wall had a smooth brown interior, a pale rim and little
visible depth contrast. The delay forced a pause between steering decisions.
These are individual command timings from the qualified framed build, whose
UI predates the subsequent held-direction fix. The matched stills, input
events, replies, GPU fences and build identity are in
`visible-law3-powered-cusa-r1/` in the same archive.

#### Matched quiet live performance with the combined build, December 3

The comparison reused the registered action 274 CUSA checkpoint, the same 12 mm microscope
camera, both viewport sizes at device-pixel ratio 1, and twelve trusted wheel notches in four
batches while Space stayed held. The normal production renderer had capture disabled during
manipulation. The 40 Hz Hex8, cut-boundary transport and removal-field declarations, and the
original liquid law, matched the earlier quiet runs. Both combined arms fenced all 15 streamed
states, reached the checked depth, removed 715 sub-samples and five whole cells, and completed
the original neutral fence and ordinary retraction.

| Measure | 1440 × 900 earlier → combined | 1050 × 720 earlier → combined |
| --- | ---: | ---: |
| Completed GPU frames/s while held | 4.87 → 8.42 | 4.90 → 8.51 |
| World updates/s | 9.34 → 13.20 | 9.64 → 14.14 |
| Simulated seconds per wall second | 0.233 → 0.330 | 0.241 → 0.353 |
| First moving pose commit, p95 across four matched batches (ms) | 2,714 → 1,258 | 2,584 → 1,218 |
| First moving GPU fence, p95 across four batches (ms) | 2,919 → 1,384 | 2,785 → 1,341 |
| First settled cut from Space down (ms) | 1,313 → 1,072 | 1,309 → 916 |
| Space up to the original neutral GPU fence (ms) | 425 → 309 | 399 → 259 |

Commit timings pair the ordinary engine quantum with the same first visible moving state.
The world-loop interval fell from 9.85 to 5.76 seconds and from 9.54 to 5.66 seconds. The
feedback schedule sampled fewer quanta inside the shorter loops. Fixed-input engine state
equivalence remains covered by the replay receipts. These runs still miss the 30 FPS,
30 updates per second, 1× simulation and under-100 ms p95 targets.

The frozen combined snapshot had implementation fingerprint `83700947be74…`, strict loaded
world binary `0235ac7a4e3f…`, and loaded production bundle `index-Ce0PXVRD.js` (`f5da3a7a824c…`).
That bundle names `sourceMotion.worker-x2_MUaDB.js` (`930fd058aefd…`) for the source-motion
work. The non-preview completion matched registered source and display identities at each
size and took 401 and 405 ms. The paired inputs, hashes, worker evidence and original receipts
are in `qc/engine-continuation-20261203/live-native-candidate/combined-quiet/` on the [owner drive](local-storage-ledger.md).

A repeat on pinned `ef9624ed` used the same quiet inputs, backend and two
cameras. It fenced all 15 streamed states per size and removed the same 715
sub-samples and five source cells. At 1440 × 900 and 1050 × 720 respectively,
completed-frame rates reached 9.25 and 9.87 FPS and first moving GPU fences
reached 1,275 and 1,154 ms p95. First accepted motion took 1,128 and 1,021 ms
p95. World throughput fell to 12.53 and 13.36 ticks/s (0.313× and 0.334×),
and release-to-neutral GPU time increased to 357 and 332 ms. The feedback-paced
input schedule can produce different numbers of simulated ticks. All four depth
targets and the retracted final pose matched the earlier pair.
`combined-quiet-ef9624ed/paired-metrics.json` in the same archive records both
arms and their source checks.

The same production gesture on `b7c450ec` used the original checkpoint's
liquid law and 40 Hz clock. The wide run advanced 76 ticks and the compact
run advanced 72. Each displayed all 15 sent states, removed 715 sub-samples
and five whole cells, and completed the checked retraction. The fixed-camera
measurements below exclude screen recording during the gesture.

| Measure | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: |
| Completed GPU frames/s | 9.11 | 9.16 |
| Visible tool pose or removal changes/s | 1.71 | 1.91 |
| Settled cavity removal changes/s | 1.33 | 1.53 |
| Physical ticks/s | 13.63 | 13.08 |
| Simulated seconds per wall second | 0.341 | 0.327 |
| Wheel input to first accepted moving pose, p95 of four batches (ms) | 828 | 581 |
| Wheel input to first visible moving pose, p95 of four batches (ms) | 1,217 | 1,287 |
| Space-up to visible neutral state (ms) | 325 | 273 |

The first accepted moving pose includes an intermediate state even when the
renderer receives a later pose first. With that definition the comparable p95
on `ef9624ed` was 907/767 ms, wide/compact. The visible p95 improved by 58 ms
wide and increased by 133 ms compact. In the slow compact batch, 798 ms
elapsed between first accepted motion and its frame. The sidecar built the
reply in 271 ms, delivery took 90 ms, and the renderer took 437 ms. In the
wide run, building the previous stationary step's reply took 226 ms before
the engine sampled the new intent. Receipts and matched stills are in
`combined-quiet-b7c450ec/` in the same archive.

The Electron main process now scans and counts only each arriving slice of a
sidecar response until the newline arrives. Previously it rescanned the entire
partial line for every pipe chunk. The two 5.72 MB replies at the first global
shift took 44.4 and 49.8 ms to read, parse, expose and emit through the
production sidecar. Incremental line assembly took 7.7 and 7.5 ms on the same
bytes. All 15 events per size retained their order and complete payload. The
32 MiB per-line limit still counts decoded UTF-8 bytes, excluding the newline.
These timings end at main-process emission. The input references, checks and
reproducer are under `qc/engine-continuation-20261203/q6-sidecar-framing/` on
the [owner drive](local-storage-ledger.md).

The Python reply builder now reuses the display window derived from the same
opening geometry during brain-shift initialization. It also counts the quotes
and backslashes in long printable ASCII strings when proving that a reply fits
the JSON budget. If it cannot prove the reply fits, the existing encoder
checks it. On the exact saved inputs and original binary, compact q6 reply
construction fell from 191 to 134 ms and wide from 186 to 132 ms. All 30
transmitted replies, reconstructed browser views and next display bases
matched, along with all 37 physical state IDs. An isolated native byte-count
prototype took 114–116 ms for the same complete replies. Select `view-shift-display-window`
and `json-budget-ascii` in `RESECTIONLAB_REFERENCE_PATHS` to repeat the
original operations. The comparison is in `quiet-reply-b7c450ec/` in the
December 3 archive.

With those Python changes held fixed, a subsequent live pair used the
original and incremental Electron line readers. Wide and compact each sent
the same q6 state across their two arms. Time from estimated sidecar send to
renderer receipt fell from 90 to 52 ms wide and from 136 to 82 ms compact.
Time from commit to the completed frame for that state fell from 766 to
713 ms and from 873 to 817 ms, respectively. All four arms preserved the
cut, release and checked withdrawal. Every sent state reached its matching frame.

| Final 12-notch gesture | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: |
| Completed GPU frames/s | 8.88 | 9.21 |
| Visible tool pose or removal changes/s | 1.81 | 1.84 |
| Settled cavity removal changes/s | 1.45 | 1.43 |
| Physical ticks/s | 13.72 | 13.05 |
| Simulated seconds per wall second | 0.343 | 0.326 |
| First accepted moving pose, p95 of four batches (ms) | 556 | 474 |
| First visible moving pose, p95 of four batches (ms) | 1,217 | 768 |
| Space-up to visible neutral (ms) | 324 | 336 |

The corresponding first-visible p95 with the original reader was 1,185 ms
wide and 958 ms compact. The improvement at q6 did not give a consistent
whole-gesture latency improvement at both sizes. The wide arms advanced 80
ticks each and displayed 16/16 and 15/15 sent states. The compact arms
advanced 68 ticks each and displayed 14/14 in both. Receipts are in
`q6-sidecar-framing/native-qualification/` in the December 3 archive.

#### Live render metrics: definitions

The December 3 "completed GPU frames/s" counted frames of an on-demand renderer with a
fixed camera, so it measured how often accepted states arrived, not how fast the renderer
can draw. Its "p95" was the largest of four feedback-paced batches. From December 3 the
live harness (`desktop/electron/live-render-metrics.cjs`, used by every
`verify-live-practice.cjs` run) reports six separately named groups. All timings are on
the renderer clock. The held window runs from the first to the last trusted input change.
Screen capture is off for timing runs. A recorded run is a separate run and says so.

- **Continuous render rate.** Frames submitted per second over the held window. The report
  includes frame intervals, CPU submission time and GPU timer time per frame (median, p95,
  maximum, and counts over 16.7 and 33.3 ms). It also reports main-thread stalls: the
  lateness of a 4 ms timer chain, kept when over 8 ms.
- **State delivery.** Accepted live states received by the renderer, shown (first drawn
  by a GPU-fenced frame) and skipped (coalesced by the engine or received and never
  shown), per second, plus receipt to first shown.
- **Visible physical change rate.** Fenced frames per second that differ from the previous
  frame because of an engine change. Each kind is counted from the renderer's per-frame
  `engineFrame` record (`engineFrameTrace.ts`): instrument pose or activation, removal
  or cavity geometry, tissue displacement, and liquid. Geometry settle delay runs from the
  engine's accepted commit, and separately from renderer receipt, to the first fenced
  frame whose `settledStateId` is that state or a later one. It is reported for states
  that change removal geometry. Whole-cell removal and brain-shift states are listed
  separately and not averaged in.
- **Input to visible.** Each trusted input change is classified: press (W, S or a wheel
  notch from rest), direction reversal, stop (last motion key up), activation (Space or G
  down) and release (Space or G up). The latency runs from the input's event time to the
  GPU fence of the first frame whose drawn, engine-accepted instrument shows the
  consequence. Each input is bound to the live intent revision it produced (loop and
  sequence). Only a state of that loop that consumed that revision or a later one can
  count, so a later input's effect is never credited to an earlier one. For press, the
  tip moves 0.01 mm along the requested shaft direction. For reversal, it moves 0.01 mm
  back from the farthest point drawn after the input. For activation, the drawn slot is
  active or the state is an accepted apply quantum. For release, the state is not an
  apply, or it is the terminal state of the loop the release ended. For stop, it is any
  consuming state or that terminal state. An input whose consequence the engine never
  executed is counted in `inputs` but not in `measured`. Geometry latency runs from an
  activation or a press while active to the first settled frame with more removed
  sub-samples. Each row is split into input to engine sample, sample to commit, commit
  to receipt and receipt to fence. `--trials N` replaces the scripted gesture with N
  cycles of phase-randomised input changes. Each step waits a random interval and never
  waits for the display, so a p95 is over at least N inputs of each kind.
- **Simulation rate.** World ticks and simulated seconds per wall second and lag, as the
  live loop reports them, not derived from frames.
- **Memory.** Working sets of the renderer, GPU and main processes from Electron and the
  sidecar RSS from `ps`, sampled every 500 ms: start, peak and end.

Each run writes `run.liveRender` in `live.json` and the raw trace as
`trace-<kind>-<size>.json`.

#### Exact contact acceleration for the registered cut

The stock CUSA pose search now prepares transported retained boxes and their bounding spheres once
per ordered source cover in its read-only world scope. Each probe still computes its own broad cover,
tests its capsule, and traverses the same bisection. The memo is limited to four covers of at most
4,096 sub-samples each and requires the same pinned state, transport evaluator and frame. The
point–triangle kernel also skips duplicate endpoint features and impossible line features for
coincident endpoints while retaining the original witness order. Select the original paths
independently with `RESECTIONLAB_REFERENCE_PATHS=cusa-prepared-pose` or `point-triangle-contact`.

Four alternating before/after pairs used the same starting states and recorded actions for the two
slow wide-film cutting quanta. The comparison overlaid the three production Python files on
`1ed014d9` with the original recorded native module. The candidate fingerprint was `9345b9b78ab9…`.
The combined changes reduced median engine step time from 741.9 to 536.9 ms (27.6%) for quantum 20
and from 805.2 to 528.6 ms (34.4%) for quantum 21. Either original path could be restored independently
with the same complete action results and state IDs. Separate instrumented comparisons matched all
75 sphere positions and owner lists in the pose searches and the binary distance and witness outputs
of all 254 triangle queries in the two quanta. Each of these cuts still took about 0.53 s to advance
0.10 simulated s.

Replaying the full wide and compact film receipts reproduced 25 and 35 original state IDs
respectively, with 15 original display fences verified in each. The verifier also checked recorded
tool poses, removed sub-samples and cells, liquid levels and volumes, and the world clock. These
measurements are engine replay timings. Admission and display timing require a live capture.
The pinned inputs, timing pairs and oracle reports are in
`qc/engine-continuation-20261201/live/registered-contact-20261203/` on the owner's drive.

#### Pial contact and triangle witnesses

The pial query now prepares the moved triangles, source-owner trust, orientation and proximity
of their vertices to edited tissue once for each reused cover. The current closest-point check
still runs for each probe. Prepared rows belong to a single projection and edit tree, with at
most eight covers of up to 4,096 faces each. `RESECTIONLAB_REFERENCE_PATHS=pial-contact-face-cache`
restores the per-query face tests.

The optional `_world_cpp` build fuses the zero-length capsule's face, edge and vertex tests
into one binary64 pass. It keeps the reference feature order and compares the rounded distances
so exact ties return the same witness. `point-triangle-native` selects the NumPy specialization
independently. The Python path also handles an absent extension, unsupported buffers and coordinates
outside the finite qualified range. The live implementation seal binds the selected native entry point
and its build receipt.

Three rotated same-input comparisons from `5b4bda06` measured the two slow late-cut quanta.
Software profile times include profiling overhead.

| Quantity (ms) | Quantum 20, baseline → both | Quantum 21, baseline → both |
| --- | ---: | ---: |
| Median engine step | 562.9 → 415.6 | 564.1 → 419.8 |
| Inclusive triangle evaluation | 115.5 → 25.7 | 109.0 → 20.5 |
| Exclusive pial refinement | 105.2 → 19.3 | 103.2 → 19.3 |

Every paired arm produced the same full action result and state ID. A separate audit matched
the NumPy results byte for byte across 230 native queries and 263,603 triangles in the recorded
quanta. The combined trial reproduced 25 wide and 35 compact action IDs and 15 original display
fences at each size. The remaining late steps take about 0.42 s per 0.10 simulated s.
The input and build hashes, samples, profiles and receipts are under `narrow-phase-comparison/`
in the same drive directory.

#### Settled pial displacement bounds

Each of the two late wide quanta rebuilt 229,225 shifted cortical rows four times, while
only 875–883 local rows were affected and the shifted vertex membership stayed identical.
The pial query now shares one projection within the existing read-only world pin. When
the settled row membership and order agree, it computes the displacement bound from
the exact updated rows and the greatest untouched member of a cached set of up to
2,048 leading settled norms. It retains the full reference affine product and uses
the full bound scan when the settled membership changes or the shortlist is exhausted.
The original paths are selectable independently as `pial-world-pin` and `pial-settled-bound`.

Eight alternating, warm pairs used independently advanced histories and each arm's
own preceding pial memo. Wide quantum 20 went from 354.4 to 326.4 ms and quantum 21
from 384.1 to 358.5 ms. The corresponding compact trial measured 357.8 to 334.8 ms
and 385.5 to 359.6 ms for quanta 30 and 31. The production replay reproduced 25 wide
and 35 compact action IDs and 15 original display fences at each size. The paired
audits matched the packed voxel coordinates, RAS positions, moved vertex IDs and
maximum displacement bytes. Receipts and the exclusive profiles are in
`post-overlay-profile/`, `pial-natural-compact/` and `pial-scoped-production-wide/`
in the same drive directory.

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
[C++ acceleration record](cpp-acceleration.md#native-flat-tip-contact-of-removal-field-revision-2-_contact_cpp-december-3).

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
`qc/engine-continuation-20261203/live-view-lineage/` on the [owner drive](local-storage-ledger.md).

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
on the [owner drive](local-storage-ledger.md).

The [native drag retest and Frazier measurements](#native-drag-completion-and-the-oblique-frazier-view-december-3) cover the corrected controls on this checkpoint.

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
[hidden verifier](#hidden-verification). The terminal summary retains goal and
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
[archived deep carve](native-core-plan.md#historical-comparisons-when-the-original-fixtures-are-available)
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
The stop always samples the committed endpoint before sending END. [Episode stream contract](episode-stream-contract.md#preparation-and-reader-backpressure)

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
([record](surgical-physics-v2.md#resident-coupled-blocks-with-identical-results-december-10)). On this arm, reference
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
The runs and their analyzer are local evidence under `testcases/outputs/` (see the [local storage ledger](local-storage-ledger.md)).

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

The mechanism is in the [viewer contracts](../desktop/src/viewer/README.md#response-gate-the-band-build-kept-local-december-11). The table gives the renderer's part and the whole path side by side: the whole path is 219 to 261 ms at the median and 393 to 944 ms at p95 against a 100 ms p95 gate. **Not met.**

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

How the worker keeps one build outstanding is in the [viewer contracts](../desktop/src/viewer/README.md#one-outstanding-build-under-continuous-cuts-december-11).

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
Tests: `tests/test_surgical_episode_loop.py`. The stepping law is [stepping revision 3](surgical-physics-v2.md#stepping-revision-3-the-moving-hands-contact-on-the-motion-clock-everything-else-on-world-ticks).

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
its result files are local evidence under `testcases/outputs/` (see the [local storage ledger](local-storage-ledger.md)).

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
| any other request (`surgicalRehearsal`, `saveCase`, `loadCase`, `ping`, ...; only `liveInput`, `episodeInput` and `surgicalLiveDebrief` are exempt, as for the live loop) | - | as before | Stops a running episode first: the episode commits what ran and sends its terminal `result` before this request runs. `cancel` with the episode's id also stops it (as a live loop). The request's timeout and the sidecar's close stop it the same way. |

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
[the stream contract](episode-stream-contract.md). The integrated configuration still declares stepping revision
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

##### Persistent episodes in Rehearse

Select **Revision 3 · persistent episode, world clock 40 Hz** when starting practice or resuming a compatible saved
checkpoint. An upgrade from revision 2 requires both instruments to be withdrawn. A saved revision-3 checkpoint
retains its declaration. Resume uses the saved state and labels its replay verification status.

Select a hand and enter **Live manipulation → Take instrument**. Deactivate an instrument before taking it if the
checkpoint saved it active. The first goal starts the persistent sidecar episode. The world keeps advancing between
gestures and while switching hands. The viewer draws the newest engine POSE. Each hand card reads its instrument,
insertion and activation from the same published state. **End episode** commits and redraws the endpoint. An
ordinary rehearsal operation or workspace save first stops the episode and synchronizes the endpoint. A Frazier
release requests an engine action and the hand's POSE supplies confirmation of held tissue.

| Control | Mailbox goal |
| --- | --- |
| Arrows, W/S, Q/E, operative drag and wheel | `move` toward the displayed proposal, with apply enabled while Space is held |
| Space with a stationary tip | `apply` until release |
| G held and released with a supported suction tool | `hold` and `release` |
| Place, Move, Apply, Activate, Deactivate, Hold and Release | Corresponding single goal |
| Withdraw | `withdraw` along the accepted shaft, subject to the engine's checks |
| Instrument chooser after withdrawal | `exchange` |

Re-entry uses an exterior placement and a checked move. An explicit multi-waypoint action and withdrawal to a proposed
pose use the ordinary rehearsal path. Goal-end status uses the operator outcome class. A hold requires engine evidence
of purchase. The status shows when physics owes ticks.

`desktop/src/surgical-episode-run.ts` owns one run and posts inputs directly to the mailbox. It matches returned
mailbox sequences and goal events, decodes per-hand contact from POSE and applies each binary FIELD against the
acknowledged base it names. The ordered JSON lane supplies derived view fields. A requested view is a snapshot
matched by mailbox sequence and does not enter the renderer's FIELD acknowledgement chain. `episodeDisplay.stale`
names the changing fields drawn from the starting view. `episodeDisplay.fieldRevisions` retains each published
field's own revision, including a wall sampled before its enclosing FIELD message. An endpoint inspect replaces
stale fields with the committed state.

The two wall layouts are documented in [the stream contract](episode-stream-contract.md). For `label-net-v1`, the material worker
clips the two zero planes in each tetrahedron. It reads vacancy, source labels and fine-lattice carriers from the
published rows. The wall's pick owner uses the carrier. Vertex motion uses the geometric nearest-sample owner,
including raster relocation and supported cut transport. The source pia and the existing exposure-body geometry
remain the display sources for their respective surfaces. A label row outside the published wall cannot supply
a matching contact surface. Schema-v3 bands use the whole-band worker path.

###### Hidden verification

`desktop/electron/verify-live-practice.cjs PACKAGE OUTPUT --episode --stepping r3-40 --size WIDTHxHEIGHT --duration 65`
drives the actual app controls. With `--record-ms 160`, it captures the hidden window on a 160 ms schedule and records
the actual requested times. The frames are encoded to H.264 with `ffmpeg` and the phase stills kept (the driver used on December 12 is archived with the hand-backs).
`desktop/scripts/summarize-live-practice.mjs RUN_DIR` reads the receipt. Use the supervision lease and a
`scripts/dev_job.py run --kind capture` job. The derived CTRL_1277 practice checkpoint (`ctrl1277-episode-saved.ressectionlab`) is archived on the owner's drive with the other packages of this round.

The verifier checks physical travel separately during each hand's steering gesture, then checks the exchanged tool and
the withdrawn and inserted states against both POSE and the hand cards. It compares the committed removal ledger
with the opening view and waits until the canonical endpoint is drawn.

Measure from the production event timestamp through input handling, goal dispatch, mailbox and physics, IPC, renderer
installation and a completed GPU fence. The meter requires a matching physical consequence in the affected hand's
sequence window. Consecutive goals generated by one held input share the event timestamp. Unmatched inputs are
reported separately. A carve can also be checked by comparing the committed endpoint's engine removal ledger with
the opening view. Recording overhead is included when the run captures frames.

Report the sidecar's terminal tick rate and ratio of simulated to wall time, the renderer's fenced frame rate,
and the H.264 capture rate separately. The `fromStart` timings cover the interval between the first and last
frame marking each field as still drawn from the start. The `staleGeometry` timings concern a newer FIELD waiting
to be drawn and count unsettled frames separately. The wall record can carry an earlier sampled wall revision.
Process working-set growth is the mean of the last two samples minus the mean of the first two samples. Record
machine load before and after a capture, and identify any concurrent work when comparing timing across runs.

The episode receipt includes each binary FIELD application and main-thread stage intervals for record decode,
record merge, view overlays, wall rows, and the ordered JSON field lane. Viewer intervals cover pial and cavity
installation, cut transport, wall and patch posing, vessels, source-scene traversal and WebGL uploads taking at
least 0.1 ms to submit. Each Chromium long task
records overlapping stage intervals, material-band worker completions and CPU render intervals. Memory samples
include the named FIELD bases and their retained typed buffers as well as the viewer's resource counts.
The summary includes an active-only memory comparison beginning with the first sampled FIELD buffers and
retains the whole-session comparison for earlier receipts. The V8 heap and backing-storage samples describe
the inspected renderer and can vary with collection timing. The summary also combines the flush and first
viewer installation for the same revision, counting overlapping time once and reporting any missing pair.
Later worker installations have their own timings.
See the [viewer contract](../desktop/src/viewer/README.md#material-band-under-pia-clipped-v3-the-lamp-shadow-and-wall-normals-december-11).

The episode records queue time before an accepted view is handed to React and marks the start of viewer
admission. Shared-pia and wall-pose worker round trips are separate from their installation spans.
`cutToVisibleMs` starts at the first applied FIELD whose sampled wall revision covers the matched removal
and ends at the first corresponding completed frame. The summary retains per-cut revisions and stamps,
and counts explicit geometry waits even when the frame omits the tools and has no settled state id.

The historical 904 ms result in `a6/after-ptnt9458/live.json` can be joined using the first wall
FIELD for effect revision 22. View publication followed FIELD application by 3 ms. The first
viewer install after publication began 246 ms after FIELD application and still carried revision
16. It spent 54 ms on the main thread, including 32 ms in the cavity update and 4.5 ms in native
exposure geometry. The first newer band request was posted to the worker 352 ms after FIELD application.
That request took 496 ms to install, with 467 ms in the worker including 416 ms in the lattice and
32 ms in pial clipping. Its successor reached the worker at 631 ms and installed at 884 ms. The
renderer started the matched frame at 886 ms and completed the fence at 899 ms. The observed texture
submissions in this interval took at most 0.3 ms. The wait for the older result and the band lattice
build account for the tail. The older receipt lacks separate queue and worker-posting timestamps for
the shared-pia and wall-pose jobs, so their overlapping waits cannot be assigned separately.

On the December 12 clean baseline (`6a3dc75c`, prepared PTNT_9458 corridor 1 from `b6`, 1050 × 720,
60 s recording off, one-minute load 5.93 → 4.92), the nine matched first cuts took 96 ms at the median
and 263 ms at p95 from the matched FIELD application to the fence. FIELD apply to frame start was
74/245 ms, CPU submission 3/21 ms and submit to fence 15/21 ms. The first matched cut spent 223 ms
from band request to result installation, including 129 ms of lattice work and 29 ms of pial clipping.
Viewer installation across the run was 3.2/10.7 ms. Shared-pia worker result installation was
1.7/2.0 ms. The earlier CTRL_1277 A5 receipts reached 105/210 ms at 1050 × 720 and 120/231 ms at
1440 × 900 between the matched FIELD application and fence. These baseline numbers use the older
matched-FIELD clock. The new metric distinguishes engine wall sampling from a subsequent view.
`qc/patient-to-surgery-20261212/v1/before-patient-1050x720-timed/live.json` on the data drive
preserves the patient baseline.

Starting the band job at FIELD application reduced the first patient band request from 223 to 91 ms
on the next run. The first affected frame started after 97 ms and took a further 195 ms to fence.
A second pass lets a removal supersede an older admission and links the material-wall shader at
opening. In the compact patient run, its first cut frame started after 113 ms and took another 12 ms
from submission to the fence. In the matched wide CTRL_1277 cuts, the second pass took 9 ms at p95
from React handoff to viewer admission, 181 ms from viewer installation start to frame start, and
24 ms from submission to fence. Percentiles across stages are not additive. Across the eight
recording-off runs, each pair used the same fixture and engine hashes.

| Case | Viewport | FIELD to cut fence p50/p95 (ms) | Input response p50/p95 (ms) | Fenced FPS |
| --- | --- | --- | --- | --- |
| PTNT_9458 corridor 1 | 1050 × 720 | 96/263 → 84/135 | 75/1059 → 79/835 | 52.4 → 51.0 |
| PTNT_9458 corridor 1 | 1440 × 900 | 77/124 → 62/121 | 71/732 → 76/334 | 45.4 → 44.8 |
| CTRL_1277 | 1050 × 720 | 89/207 → 103/217 | 94/169 → 90/210 | 39.1 → 39.3 |
| CTRL_1277 | 1440 × 900 | 93/217 → 90/212 | 102/226 → 101/197 | 35.0 → 34.7 |

The two-frame target remains open. The full stage, machine load, long-task and stale-frame counts
are in `qc/patient-to-surgery-20261212/v1/field-stage-matrix.json` on the data drive. The new stale
count includes frames that omit both instruments while owed geometry is pending. The earlier
count required an acknowledged view for a frame to register as stale.

A fence can contain the right geometry while the shaft occludes the cut in the operative camera.
The patient recording shows the exposed red floor after withdrawal. It also shows sharp cortical
folds away from the tip. The episode stream updates the pial positions and moved raster together
at a 0.25 s simulated cadence. The live view keeps `brainShiftV1` and `sourceVacancyV1` at its
opening base, so the current source pia and other surfaces can read different state revisions.
The frozen renderer fixture checks the published surface without altering those engine values.
The saved corridor 1 end state (action 156, assembled from its checkpoint) matched all 1,266,600
pixels outside the cut region in each of the two frozen camera views. The changed pixels inside
that region follow the drawn wall and cut opening. The fixed comparison and exact RGBA count are
under `v1/frozen-patient-corridor1-registered/` on the data drive.
On the archived registered corridor 2 state (action 36), both frozen camera comparisons were pixel
identical. In a crease region at the oblique view, hiding the registered pia changed 1,449 of 5,751
pixels and hiding the cavity wall changed zero. In the registered CTRL_1277 frozen state (action
311), the largest changes were confined to two existing wounds in the operative view. Its oblique
view had a maximum channel difference of 8. The registered CTRL_1277 comparison did not achieve
an exact whole-frame match. The archived intermittent grey square remains unattributed.

##### Cortical sample coherence

The PTNT_9458 corridor 1 stream capture was rebuilt in the hidden viewer at
engine revisions 27, 800 and 1799, corresponding to approximately 2, 20 and
45 seconds after live publication started. The incremental stream and a fresh
view at each revision gave identical registered pial positions. At revisions
800 and 1799 the stream still used the opening shift and vacancy, while the
fresh views had advanced the shift to 1.67 and 3.33 mm peak. The cut wall
rows, moved raster and cut transport matched at both instants.

In the 45-second frozen comparison, the fresh shift field alone removed
the remote pale plates, angular creases and dark patches. The fresh vacancy
field alone left those features visible. The recorded pial surface still
has steep local displacement gradients. At 45 seconds one edge outside the
recentred Hex8 box had a 3.26 mm difference between its ends' displacements.
Its unsupported endpoint stays at rest, and the other endpoint follows the
full shift of its neighbouring tumour-rim cells. The 45-second registered
positions of all 270,640 vertices agree with the source-cell shift projection
within 0.0001 mm. That geometry is present in both views and is retained. The jagged lip at
the cut remains visible. The archived corridor 2 grey square was visible
in the video and did not have a saved live stream for a layer attribution.

The episode delivers a [coherent cortical sample](episode-stream-contract.md#coherent-cortical-samples)
on the binary FIELD base. The viewer keeps the current cortical geometry
for an outstanding wall build. When the build is ready it applies the new
pia, shift and clip with the wall in one task. A wall content revision can
remain old even when the sampled wall has been verified at a recent tick.
The age shown in the panel now counts from the coherent sample. See the
[stream tests](../tests/test_surgical_episode_bridge.py) for incremental
delivery, endpoint flush and fresh-view comparison.

The paired captures, field swaps, stream and comparison receipts are under
`qc/patient-to-surgery-20261212/v2/` on the data drive.

The recorded-state replay checked 155 commit IDs and compared the drawn
registered pia, patch, wall, visibility and clipping with a fresh view at
revisions 30, 800, 1659, 1799 and 1959. The vertex and wall-motion arrays
matched, including after the Hex8 patch recentred and the brain shift
advanced.

The dark red polygon beside the patient cut was isolated to the
`source-cavity-wall` mesh in the 26.8-second reconstruction of FIELD
1049. The `pia-clipped-v1` rows list two wholly removed vein cells
(2329524 and 2329525). Their 128 empty samples form a component separate
from the 720-sample cortical cut even with diagonal neighbours. The mesh
draws the removal boundary of both components. Joining them would change
the recorded removal geometry. The matched still, disabled-wall still and
mask traversal receipt are in `v2/cavity-isolation/`.

The registered vessel asset has zero vertices owned by either wound cell
and its closest wall vertex is 14.22 mm from their centre. The lumen view
has no binding to those cells. The display retains the wound boundary
from the row mask. The binary wall lighting uses the posed field normals
with the existing rim, wall positions and clip.

For the cut and revisit check, run the hidden episode harness with
`--episode --stepping r3-40 --cut-revisit --record-ms 1`. It uses the
production controls for the initial CUSA pass, withdrawal, ten simulated
seconds of idle and a return to the latest accepted cutting contact.
During the first pass, if the drawn tip has advanced less than 4 mm along
its initial shaft direction, the operator reverses for at most 200 ms
and spends the balance of that key interval off the depth keys. First-pass
removal matches must span at least ten seconds. The short revisit must
remove additional material. When the tip returns to
empty space the first advance can extend for up to 1.2 s, ending earlier
on drawn removal, 3 mm of observed travel or a stop. Only a matched
removal in a completed frame counts. For a procedurally opened field the
harness uses **Frame operative opening** unless given an explicit tip camera.
Set `RESECTIONLAB_EPISODE_CONTROL_TRACE=1` to replay admitted inputs.
The harness streams the
video to FFmpeg and saves operative and oblique stills at the marked
contact, mid-cut, withdrawal, idle endpoint, revisit and a final withdrawal
to inspect the exposed cut. On the Mac it
records swap and load before starting video and declines the run above
2 GiB of used swap. While the harness takes an oblique photograph it
pauses video capture and restores the operative camera before resuming.
The operative stills must show the same camera through all six moments.
Use `--untimed-cut-revisit` for visual and functional checks under load.
It takes stills alone unless paired with `--record-ms 1`, which also
streams an untimed video. The summary omits performance measurements for
both untimed modes. Add `--stills` for the three views after commit.

The A4 receipt classifies hand commands and keeps the commands behind each timed input. An applied command has
a matched fence. A cancel command names the goal end it caused. An engine refusal retains the engine's reason.
A continuous target is superseded if the engine replaced it before a simulation tick could use it.
A move that completed at an already accepted target without running is recorded as having no effect.
An accepted apply with no visible removal still needs per-command physical outcome evidence. Unexplained input
rows retain their sequence and evidence. The meter retains the original matched-fence latency distribution.

The optional episode latency budget (`RESSECTIONLAB_EPISODE_LATENCY=1`)
joins the trusted input and its first intent to the intent that reached a
matching frame, the dispatched command, mailbox receipt, first consuming tick
and its pacing debt, the effect tick,
publication and IPC, the actual viewer admission, frame submission, and GPU
fence. The JSON summary includes sample count, p50 and p95 for each hop per
operation. POSE and FIELD are timed separately, and a missing hop has zero
samples. Report the first observed physical response for each input and the
first material-removal fence for apply. The latter can arrive after the
controlled tick while the wall is being sampled and installed.

With `started.inputEffects`, the meter requires the engine's sequence- and
hand-attributed control evidence. It classifies a no-effect operation from
the engine's own reason. A positive response requires a matching completed
frame. Sub-cell removal can match an installed wall even when the number
of emptied cells stays the same. A physical effect without a matching
completed frame remains unexplained. See the
[episode stream contract](episode-stream-contract.md#input-effect-evidence).

Large pial changes and material-wall poses run in the source-motion worker. Small pial edits still use their
dirty ranges and update the installed attributes. WebGL frames with released FIELD geometry still pending
omit the instruments and count as unsettled. The wall age in a fence uses its sampled revision and the
newest drawn POSE. A decoded geometry demand reaches the viewer before acknowledgement, including when the
view is queued for admission. The source and exposure scenes reuse immutable episode fields when their
geometry dependencies have identical references.

In paired recording-off captures of the late CTRL_1277 rehearsal, the old pial overlay rebuilt roughly 243,000
rows as base64 in 107.8 ms median at 1440 × 900 and 105.4 ms at 1050 × 720. Binary row decode and merge
each took at most 1 ms for that field. Shared-pia installation reached 93.4 ms at both sizes.
Main-thread wall posing took 13.5 and 12.8 ms median. Cut transport decoding took at most 0.1 ms and
source appearance and traversal took at most 1.7 ms. The frozen registered opening and a later
voxel-rendered cut both gave exact pixel matches across the tested renderers. The generated field sequence
compares the material wall, pial patch, cavity texture and prepared transport with fresh builds.
The compact stage probe (`a4/stage-probe/`) identified native exposure geometry as the largest part
of three slow removal installs, taking 17.9–29.2 ms. Scan removal took 1.9–2.6 ms, exposure-and-bone
in the source scene took 2.9–3.4 ms and the cavity update took 2.1–3.1 ms on those installs.
A trial that reused exposure geometry when changed removals were outside its support still saw native
exposure work of 28.8–30.8 ms, and its joined FIELD p95 rose at both sizes. The trial was dropped.

The paired runs requested 60 seconds at each size, used the same saved CTRL_1277 package and Python export,
and ran with recording disabled. Their receipts are under `qc/patient-to-surgery-20261212/a4/` on the
owner's drive, in `before/` and `after-isolated/`.

| Viewport | Fenced FPS | Binary FIELD p50 / p95 / max (ms) | Chromium long tasks | Matched input response p50 / p95 (ms) |
| --- | ---: | --- | ---: | --- |
| 1440 × 900 | 30.9 → 32.1 | 1.3 / 113.5 / 120.5 → 0.6 / 2.0 / 2.1 | 27 → 0 | 113.9 / 251.4 → 112.4 / 207.6 |
| 1050 × 720 | 34.5 → 35.7 | 1.1 / 112.0 / 134.9 → 0.8 / 2.1 / 2.3 | 22 → 0 | 107.8 / 218.7 → 105.5 / 189.4 |

The after runs measured FIELD flush p95 of 7.8 and 6.2 ms and viewer installation p95 of 5.9 and 6.5 ms.
Joining each FIELD flush with the first viewer installation of its revision gives p50/p95/max of
9.2/32.8/43.8 ms and 8.8/36.7/49.9 ms. Whole-cell removal revisions account for much of the tail.
The 8 ms budget for the complete FIELD application remains open.
There were zero stale fenced frames at either size and 154 and 191 unsettled frames. The after runs matched
88 and 87 of 181 timed inputs. The compact run recorded a completed deactivation without its required
visible fence. The wall publication reached ages of 1,480 and 1,499 POSE ticks, measured separately from
stale acknowledged geometry. The 100 ms input response gate remains open. Whole-session renderer RSS changed by +185 and
−82 MiB on the after runs. With FIELD buffers resident it changed by −108 and −280 MiB. Peaks for retained
typed FIELD buffers were 10.0 and 8.8 MiB and the texture count held at 41 at both sizes.

The follow-up 180-second request at 1050 × 720 (`a4/memory180/`) ran for 195.4 seconds and measured 29.2 fenced FPS, one
Chromium long task of 52 ms, zero stale fenced frames and 195 unsettled frames. It completed the scripted
session with gaps in the physical coverage checks. Its renderer RSS grew by 41 MiB over the full run
(+374 MiB in the earlier 180-second receipt at `36111c93`). Once FIELD buffers were resident, RSS fell
310 MiB, V8 backing storage fell 73 MiB and sampled V8 used heap grew 71 MiB. FIELD bases peaked at
12.5 MiB, and sampled GPU resources went from 414 to 393 geometries with 41 textures throughout the
first and last samples. The long task included 47.5 ms of viewer installation on a removal revision.
This run leaves the sustained 30 FPS and 50 ms long-task gates open.

On December 12 the hidden app passed the full CTRL_1277 control sequence at both window sizes. At 1440 × 900 the
71.04 s recording measured 23.77 ticks/s and 51.15 fenced frames/s, with matched response 116.9 ms p50 and
273.5 ms p95. At 1050 × 720 the 70.24 s recording measured 23.86 ticks/s and 60.67 fenced frames/s, with matched
response 112.8 ms p50 and 229.4 ms p95. These loaded-machine captures used the pia-clipped-v3 mask layout. The
label-net wall is covered separately by the Site B mesh fixtures. The full field ages, memory, unmatched inputs,
long tasks and capture paths are in the the hand-backs archived on the owner's drive (`qc/surgical-sandbox-20261210/round-3-20261212/lead.tar`).

###### Input-to-fence budget and per-hand outcomes (A5, December 12)

Isolated exports used the A4 base `c6d3ef3e` and the A5 changes. The initial measurements below
precede the suction goal parser correction. The standard
sessions requested 60 seconds with recording off. Each capture used the shared
job lock. The raw per-input timestamps, sequence, consuming tick, pacing debt,
effect tick, submitted frame serial and classifications are in
`qc/patient-to-surgery-20261212/a5/` on the owner's drive. The summary prints
the p50/p95 budget and its sample counts by operation.

| Anatomy and viewport | Arm | Response p50/p95, ms | Matched / timed inputs | Fenced FPS | Load average start → end (1/5/15 min) |
| --- | --- | ---: | ---: | ---: | --- |
| CTRL_1277, 1440 × 900 | Before | 112.3/198.1 | 86/181 | 32.75 | 3.12/3.33/3.58 → 3.74/3.46/3.61 |
| CTRL_1277, 1440 × 900 | After | 105.0/282.7 | 89/181 | 33.94 | 4.79/3.95/3.68 → 3.75/3.82/3.65 |
| CTRL_1277, 1050 × 720 | Before | 99.0/198.2 | 88/181 | 36.18 | 3.60/3.64/3.64 → 2.79/3.41/3.56 |
| CTRL_1277, 1050 × 720 | After | 95.4/197.9 | 88/181 | 38.12 | 3.05/2.88/3.26 → 2.50/2.74/3.18 |
| CTRL_1686, 1050 × 720 | After | 102.0/176.5 | 84/180 | 33.13 | 2.32/2.82/3.29 → 2.31/2.75/3.23 |

The wide CTRL_1277 and CTRL_1686 after runs passed all required gesture
observations. The compact CTRL_1277 after run missed the final deactivation
fence. The standard microscope exchange confirmed the new hand card after
a trusted keyboard selection, with zero corresponding physical frames
matched in the microscope. CTRL_1277's after runs counted 2 and 0 stale
frames and 235 and 213 unsettled frames. CTRL_1686 counted 0 stale and 311
unsettled frames. These sessions leave the 100 ms p95 and full-accounting
gates open.

| Anatomy and viewport, after | Applied | Superseded | Cancelled | Refused | No effect by law | Unexplained |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CTRL_1277, 1440 × 900 | 89 | 0 | 58 | 2 | 23 | 9 |
| CTRL_1277, 1050 × 720 | 88 | 1 | 58 | 2 | 27 | 5 |
| CTRL_1686, 1050 × 720 | 84 | 2 | 57 | 2 | 30 | 5 |

The remaining wide CTRL_1277 sequences are right applies 44, 72, 142, 146
and 180, moves 539 and 672, exchange 447 and placement 735. The compact
sequences are right applies 47 and 114, exchange 446, placement 744 and
deactivation 1141. The CTRL_1686 sequences are right moves 141, 247 and 345,
exchange 485 and placement 772. The unexplained apply rows have no retained
liquid change, and their material outcome remains unresolved. The other
rows have explicit engine changes whose physical frame could not be joined.

The first intent for CTRL_1277 moves took about 0.3 ms median at either size.
Later goals sharing that same trusted input explain much of the delay to
the matching intent. POSE publication precedes FIELD preparation and the
viewer applies POSE directly to the tool meshes. Admission takes roughly
0.1 ms with zero interpolation delay. Matched move ticks were typically
already behind the pacing clock, with median debts of 138 and 141 ticks
afterward. Moving the idle wake time could not advance those commands.
The fixed tick schedule and left-to-right control order continued to apply.

Polling the submitted GPU fence between refreshes reduced the measured
move-to-fence hop from 42.8/49.8 to 38.1/44.8 ms at 1440 × 900 and from
36.0/43.0 to 32.1/36.1 ms at 1050 × 720. This is an earlier observation of
the same frame's completion plus an earlier opportunity to submit a successor.
The first confirmed removal for a goal also prompts an immediate wall
sample. On the compact size the effect-to-FIELD hop went from 9.6/449.3 ms
on two baseline matches to 6.9/11.7 ms on five matches. After that publication,
the compact FIELD-apply-to-frame-start hop was 78.9/190.8 ms. It includes
geometry installation and frame admission. The wide p95 response spent
186.1 ms in the activating tick, 38.6 ms waiting for frame start and 40.0 ms
from submission to fence. The compact p95 response spent 83.2 ms in its
move tick, 34.0 ms waiting for frame start and 35.6 ms from submission to
fence. Those are the individual p95-ranked responses. Hop quantiles below
are computed independently. Signed sub-millisecond IPC intervals are within
cross-process clock alignment error. A dash indicates a hop without samples.
The baseline readiness interval for apply starts at FIELD receipt. The after
interval starts at FIELD application, which is timed separately.

A compact control run on the same A5 meter selected both reference paths.
It matched 90/181 inputs at 107.5/187.3 ms, with load average
4.33/3.70/3.50 → 3.97/3.68/3.50. Comparing that run to the compact after
run, effect-to-FIELD publication for first removal was 420.2/946.6 →
6.9/11.7 ms and response for first removal was 697.9/1262.8 →
238.8/345.4 ms (seven and five matches). Submission-to-fence for move was
34.2/42.0 → 32.1/36.1 ms. The overall p95 went from 187.3 to 197.9 ms.

The two 30-second exterior-view exchange probes
(`RESSECTIONLAB_EPISODE_EXCHANGE_EXTERNAL=1`) used the native select's
trusted input. Both engines accepted the new instrument. The hand cards
still showed the prior instrument during the exterior check, and neither
probe matched a physical exchange fence. Exchange therefore has no
input-to-visible quantile at either size. Load average at 1440 × 900 was
7.14/5.20/4.19 → 6.00/5.12/4.19 and at 1050 × 720 was
5.58/5.10/4.21 → 5.19/5.06/4.23.

The final late and wet runs reproduced 77 and 86 commit IDs and the same
number of replay IDs. The late reference selection also reproduced its 77
IDs. The archive matrix reproduced 160 legacy quantum IDs, 85 CTRL_1277
positions, six CTRL_1686 witness positions, 54 deep-carve IDs and 11 positions
in a non-episode revision-2 package. The 800,431-byte ordered snapshot, 36
verified-cache parts and descriptors, and the next action after cold reopen
matched. The first wide app trial saved the accepted endpoint, reopened it
at the same state ID, and continued through the production controls. A
separate replay from its opening checkpoint checked all 172 commit IDs
captured by that live session.

###### Preserving suction revision integers and repeating the captures

The episode goal parser preserves the integer type of the suction shift
and acquisition revision selectors. The generated grip regression first
reproduced the refusal. With the parser correction, its recorded control
matched direct execution and replay, while the engine still refused a
float revision. Both Frazier grips in each prior standard capture had
been refused with the invalid shift revision. The three repeats below
use the corrected parser and recording off.

| Anatomy and viewport | Response p50/p95, ms | Matched / timed inputs | Fenced FPS | Load average start → end (1/5/15 min) |
| --- | ---: | ---: | ---: | --- |
| CTRL_1277, 1440 × 900 | 109.6/214.4 | 91/181 | 34.03 | 3.05/3.92/3.90 → 3.35/3.84/3.87 |
| CTRL_1277, 1050 × 720 | 93.6/186.7 | 92/181 | 38.98 | 2.62/3.27/3.60 → 1.90/2.92/3.45 |
| CTRL_1686, 1050 × 720 | 106.4/162.8 | 86/180 | 33.12 | 5.16/3.44/3.58 → 3.71/3.49/3.60 |

Both Frazier grips and releases were accepted in each repeat. All three
repeats missed the required fence for the final right-hand deactivation.

| Anatomy and viewport | Applied | Superseded | Cancelled | Refused | No effect by law | Unexplained |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CTRL_1277, 1440 × 900 | 91 | 1 | 58 | 0 | 24 | 7 |
| CTRL_1277, 1050 × 720 | 92 | 0 | 57 | 0 | 26 | 6 |
| CTRL_1686, 1050 × 720 | 86 | 2 | 58 | 0 | 27 | 7 |

The remaining unexplained sequences are listed with their recorded controls.

- CTRL_1277, 1440 × 900 had right apply 42, 107, 174, left exchange 432, left move 649, right place 720, right deactivate 1117.
- CTRL_1277, 1050 × 720 had right apply 40, 105, left exchange 423, right move 517, right place 721, right deactivate 1137.
- CTRL_1686, 1050 × 720 had right move 236, 337, 993, left move 453, left exchange 479, right place 768, right deactivate 1526.

The p95-ranked response in each run had the following three largest
intervals. The aggregate response still exceeds the 100 ms gate.

- CTRL_1277, 1440 × 900 measured 91.2 ms waiting for frame start, 71.3 ms in the consuming tick and 16.5 ms from input to matching intent.
- CTRL_1277, 1050 × 720 measured 69.3 ms waiting for frame start, 67.2 ms in the consuming tick and 19.5 ms from input to matching intent.
- CTRL_1686, 1050 × 720 measured 76.9 ms from mailbox to consuming tick, 47.1 ms in the consuming tick and 13.6 ms from submission to fence.

The per-operation budgets below compare the A4 baseline with these
corrected-parser repeats. Apply is the first removal fence. An input
can have both a motion response and a later removal response, so the
operation-specific percentiles can differ from the aggregate.

**1440 × 900, p50/p95 ms before → after**

| Hop | Move / steer | Activate | Deactivate | Apply · first removal | Withdraw | Exchange |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Input → first intent | 0.3/3.3 → 0.3/2.8 | 0.1/0.2 → 0.2/0.3 | 0.2/0.7 → 0.2/0.9 | — → 0.3/1.0 | 0.1/0.2 → 0.1/0.2 | — → — |
| First intent → matching intent | 0.0/52.6 → 20.0/66.6 | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | — → 33.9/258.3 | 0.0/0.0 → 0.0/0.0 | — → — |
| Input → matching intent | 11.5/53.6 → 20.2/66.9 | 0.1/0.2 → 0.2/0.3 | 0.2/0.7 → 0.2/0.9 | — → 34.4/258.6 | 0.1/0.2 → 0.1/0.2 | — → — |
| Matching intent → send | 0.0/0.1 → 0.0/0.1 | 0.0/0.0 → 0.0/0.0 | 0.0/0.1 → 0.0/0.1 | — → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | — → — |
| Send → mailbox | 0.7/3.0 → 0.8/2.4 | 0.7/1.4 → 0.7/1.5 | 0.9/31.6 → 1.0/10.1 | — → 0.6/0.9 | 0.3/0.4 → 0.5/1.7 | — → — |
| Mailbox → consuming tick | 8.2/16.5 → 7.7/17.3 | 9.7/11.5 → 10.6/20.8 | 26.5/82.1 → 16.8/65.1 | — → 11.9/15.0 | 4.7/7.8 → 0.8/13.6 | — → — |
| Consuming tick | 25.5/75.0 → 23.4/78.0 | 76.7/192.6 → 55.1/185.2 | 37.5/99.2 → 36.3/112.2 | — → 74.1/99.0 | 27.8/35.4 → 32.1/36.7 | — → — |
| Consuming tick end → effect | 0.0/15.2 → 0.0/0.0 | 0.0/0.0 → 0.0/34.3 | 0.0/0.0 → 0.0/36.5 | — → 0.0/0.0 | 0.0/0.0 → 0.0/21.8 | — → — |
| Effect → POSE publication | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.1 | 0.0/2.2 → 0.0/1.1 | — → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | — → — |
| Effect → FIELD publication | — → — | — → — | — → — | — → 4.8/12.5 | — → — | — → — |
| Publication → main | 0.1/0.3 → -0.0/2.6 | 0.0/0.1 → -0.1/-0.0 | 0.1/0.8 → 0.0/0.6 | — → -0.1/0.0 | 0.1/0.3 → -0.1/0.4 | — → — |
| Main → renderer | 0.1/5.5 → 0.1/5.3 | 0.0/0.5 → 0.1/0.2 | 0.1/0.2 → 0.1/4.0 | — → 0.4/3.3 | 0.1/0.1 → 0.0/0.1 | — → — |
| Renderer FIELD receipt → apply | — → — | — → — | — → — | — → 1.2/2.1 | — → — | — → — |
| Drawn POSE receipt → admission | 0.1/0.2 → 0.1/0.2 | 0.1/0.1 → 0.0/0.1 | 0.1/0.6 → 0.1/0.7 | — → 0.1/0.2 | 0.0/0.1 → 0.1/0.2 | — → — |
| Interpolation hold | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | — → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | — → — |
| FIELD applied or POSE admitted → frame start | 8.2/35.6 → 7.7/38.1 | 23.7/34.2 → 12.9/30.3 | 11.2/14.0 → 7.4/12.4 | — → 85.4/198.1 | 10.6/26.2 → 2.5/6.1 | — → — |
| Frame start → submission | 2.3/2.6 → 2.4/3.1 | 2.3/2.3 → 2.4/2.5 | 2.1/2.5 → 2.3/2.5 | — → 3.0/3.2 | 2.2/10.4 → 1.9/2.5 | — → — |
| Submission → completed fence | 42.8/49.8 → 38.5/47.1 | 39.5/41.5 → 39.2/43.0 | 23.9/44.4 → 35.4/53.2 | — → 13.0/16.2 | 17.3/46.6 → 13.2/39.7 | — → — |
| Response | 112.3/193.9 → 108.2/196.2 | 167.3/260.2 → 121.5/260.3 | 111.3/252.3 → 111.2/218.1 | — → 294.3/446.5 | 82.3/108.5 → 73.3/100.7 | — → — |
| Samples | 78 → 78 | 3 → 5 | 3 → 5 | 0 → 6 | 2 → 2 | 0 → 0 |

**1050 × 720, p50/p95 ms before → after**

| Hop | Move / steer | Activate | Deactivate | Apply · first removal | Withdraw | Exchange |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Input → first intent | 0.3/3.3 → 0.3/1.7 | 0.2/0.2 → 0.1/0.3 | 0.2/0.6 → 0.2/0.8 | 0.3/0.3 → 0.3/1.7 | 0.1/0.2 → 0.2/0.4 | — → — |
| First intent → matching intent | 0.0/48.8 → 17.6/41.4 | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | 288.0/621.2 → 33.7/636.9 | 0.0/0.0 → 0.0/0.0 | — → — |
| Input → matching intent | 1.3/49.1 → 18.3/42.7 | 0.2/0.2 → 0.1/0.3 | 0.2/0.6 → 0.2/0.8 | 288.3/621.5 → 34.2/637.2 | 0.1/0.2 → 0.2/0.4 | — → — |
| Matching intent → send | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.1 | 0.0/0.1 → 0.0/0.1 | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | — → — |
| Send → mailbox | 0.7/2.2 → 0.7/2.7 | 1.2/2.4 → 0.3/0.7 | 0.7/10.9 → 0.7/9.9 | 0.6/0.7 → 0.4/1.1 | 0.5/0.9 → 0.4/0.4 | — → — |
| Mailbox → consuming tick | 7.2/19.1 → 7.8/17.2 | 17.5/18.8 → 6.0/20.4 | 20.1/59.9 → 16.1/58.5 | 15.7/48.7 → 10.1/27.2 | 5.0/14.8 → 3.5/4.5 | — → — |
| Consuming tick | 27.5/95.7 → 24.4/76.9 | 65.4/150.7 → 48.6/153.2 | 36.6/104.6 → 36.6/102.5 | 82.0/108.4 → 67.2/100.9 | 32.9/37.2 → 27.9/36.8 | — → — |
| Consuming tick end → effect | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/15.3 | 0.0/0.0 → 0.0/16.8 | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | — → — |
| Effect → POSE publication | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | 0.0/1.1 → 0.0/1.1 | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | — → — |
| Effect → FIELD publication | — → — | — → — | — → — | 9.6/449.3 → 4.4/13.3 | — → — | — → — |
| Publication → main | 0.1/0.4 → 0.1/0.5 | 0.0/0.1 → 0.1/0.2 | 0.1/0.9 → 0.1/0.8 | -0.0/0.2 → 0.2/0.3 | 0.0/0.3 → 0.1/0.2 | — → — |
| Main → renderer | 0.0/3.8 → 0.1/3.1 | -0.0/-0.0 → 0.1/4.1 | -0.0/0.2 → 2.2/4.4 | 6.3/7.8 → 0.2/10.6 | -0.1/0.0 → 0.0/1.9 | — → — |
| Renderer FIELD receipt → apply | — → — | — → — | — → — | — → 1.1/2.8 | — → — | — → — |
| Drawn POSE receipt → admission | 0.1/0.2 → 0.1/0.2 | 0.1/0.1 → 0.1/0.1 | 0.1/0.6 → 0.1/0.6 | 0.1/0.1 → 0.1/0.1 | 0.1/0.1 → 0.1/0.1 | — → — |
| Interpolation hold | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | 0.0/0.0 → 0.0/0.0 | — → — |
| FIELD applied or POSE admitted → frame start | 8.8/29.6 → 7.2/27.1 | 9.5/26.9 → 9.6/30.1 | 8.9/13.7 → 10.9/13.4 | 170.8/172.8 → 83.0/188.1 | 12.7/18.9 → 10.9/12.3 | — → — |
| Frame start → submission | 2.3/2.8 → 2.2/2.8 | 2.3/2.5 → 2.3/2.7 | 2.4/2.5 → 2.3/2.5 | 2.7/3.0 → 2.7/3.1 | 1.7/2.1 → 2.0/2.2 | — → — |
| Submission → completed fence | 36.0/43.0 → 31.9/37.3 | 35.4/42.0 → 34.1/36.3 | 13.8/37.3 → 29.8/36.8 | 12.9/15.3 → 12.2/19.3 | 14.4/35.0 → 11.7/31.3 | — → — |
| Response | 96.7/185.8 → 92.7/165.7 | 155.5/219.7 → 114.2/222.0 | 101.9/207.9 → 117.6/200.0 | 619.9/1396.6 → 256.4/872.2 | 82.5/94.5 → 67.7/79.3 | — → — |
| Samples | 79 → 79 | 3 → 5 | 4 → 5 | 2 → 6 | 2 → 2 | 0 → 0 |

The corrected parser matched the same complete archive matrix, including
the ordered snapshot, cache parts and next state after cold reopen. The
corrected wide capture reopened its saved endpoint and continued. Replay
from the opening checkpoint reproduced all 187 IDs of that live session.

###### Fixes after the independent review

Live manipulation runs its controls on the episode clock. Jog and commit, and any action with a path or duration
the live goal cannot express, use the checked action path after the episode endpoint is drawn. Deactivation and
release block later movement of the same hand until the matching goal end and confirming POSE. During a declared
Frazier suction grip, G activates the vacuum, held steering moves under suction, and G-up deactivates. Tissue held
is reported from POSE. The app displays the available operator outcome when a grip fails.

The wall age describes the last complete band actually drawn, and the pending label shows when a newer wall is
known. An exchanged instrument is hidden until its accepted geometry arrives via a slot-only view request. A
terminal endpoint waits for a fence that captured settled geometry. Main stops and drains the episode before
navigation or save prompts, and on loss of the originating document. Its FIELD channel holds one outstanding
record and one latest waiting record. The independent POSE channel continues during that wait.

The verifier correlates each required physical gesture by episode and mailbox sequence. A cavity change can be
credited when the drawn removal capture and wall revisions establish that the affected hand cut during its command.
Ambiguous effects remain unmatched. Report the response percentiles together with input and gesture coverage.
See the the hand-backs archived on the owner's drive (`qc/surgical-sandbox-20261210/round-3-20261212/lead.tar`).

#### Carving, stationary and idle ticks on late CTRL_1277: native coverage and an exact container lookup (December 11)

The carving, stationary-cutter and idle ticks of the persistent episode loop were profiled on the late CTRL_1277 state with the integrated declarations. None of the three targets is met: a carving tick takes 30 to 35 ms (target 25) and 76 ms after the brain shift has settled, a stationary cutter 28 to 34 ms (target 15) and 47 ms after settling, and an idle tick 13.5 to 21 ms (target 5). Between 4 and 14 % of the tick runs inside the project's compiled extensions; the rest is Python. Every tick pays about 5 ms of scene metadata proof and 4 to 8 ms of transition clone before any physics, and the CUSA's narrow substep is the largest stage at 11 to 13 ms.

##### Workload

The probe (`coupling/u3/probe.py` in the round's scratch, archived with it) drives the persistent episode loop (`EpisodeLoop`, unpaced) on the late CTRL_1277 standoff
state. It uses the scenario-4 integrated declarations: removal field 2 with pia-clipped-v3, Hex8 revision 4, CUSA
passive contact, embedded vessels, membranes, fluid law 4 and stepping revision 3. The episode script is:

- cutter exchange and approach;
- five carving moves at 2 mm/s;
- optionally, a retractor hold with a 2 s apply and a carve beside it (`--helper`);
- a 3 s apply in place;
- back out;
- a long idle (`--idle-seconds`);
- optionally, a late carve after the brain shift has settled (`--late-carve`).

Every committed state id is recorded, and the recording is replayed from a fork taken after setup. Stage timers
wrap the engine and world-clock stages. `--profile` writes a cProfile for the carve, the stationary tick and the
idle tick.

##### Native execution coverage (`scripts/live_tick_profile.py --native-coverage`)

`NativeCoverage` observes a run through `sys.monitoring` on its own tool id. It wraps nothing, so the qualified
extension's bindings guard and the kernels' load-time digests are untouched.

- **What it observes.** `CALL` finds calls into `resectionlab._*`. A single site can dispatch to several
  implementations, so it remains monitored. `C_RETURN` and `C_RAISE` close each native call.
- **How time is charged.** `PY_START` and `PY_RETURN` on the stage code objects of the live-tick split keep a
  stage stack. Each native call is charged to the innermost stage and, through the stack, to its parents.
  Python callbacks pause native intervals. The stage registry uses original code objects and warns when shared
  wrapper code makes attribution ambiguous.
- **What it reports, per stage:**
  - wall time, inclusive and exclusive;
  - native time, inclusive and exclusive;
  - Python time, exclusive;
  - entries and native calls.
- **What it reports for the run:**
  - native share of the tick;
  - crossings per world tick;
  - first-argument payload bytes per tick. This is a lower bound: `sys.monitoring` does not see the other
    arguments or the results, and it is not a count of copies;
  - the selection of each native layer, with fallback counter deltas;
  - process RSS growth.

CPython's own C builtins (`marshal`, `json`, NumPy) count as Python, not as native. Tests are in
`tests/test_live_tick_profile.py`: attribution to the innermost stage and its parents on generated functions,
and no state id changed on the generated case.

Late CTRL_1277 at 40 Hz, all four native layers selected, ids unchanged by the instrument (38 commits). Times are
ms per world tick. In this historical table the mixed wrapper stage combines six wrappers that shared one code
object. The original clone-only measurement was 1–1.3 ms. See the [native core plan](native-core-plan.md#decision-and-budget).

| Phase | Ticks | Stage wall | Native | Native share | Crossings | Payload bytes | Largest Python stages (exclusive) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Carving | 101 | 34.5 | 2.63 | 7.6 % | 136 | 46,741 | narrow substep 12.6, metadata proof 5.2, mixed wrapper stage 4.4, Hex8 build 4.5, vessel block 2.3 |
| Stationary cutter (apply) | 121 | 32.2 | 2.24 | 6.9 % | 95 | 173,579 | narrow substep 10.9, metadata proof 5.2, mixed wrapper stage 4.8, Hex8 build 4.0, vessel block 2.6 |
| Idle, settling | 2000 | 16.3 | 1.78 | 11.0 % | 89 | 0 | metadata proof 5.1, mixed wrapper stage 4.2, vessel block 2.6, Hex8 build 1.0 |
| Idle, settled (rest checked) | 120 | 21.2 | 3.00 | 14.2 % | 263 | 0 | mixed wrapper stage 7.6, metadata proof 5.1, vessel block 2.6 |
| Carving after settling | 79 | 76.3 | 3.05 | 4.0 % | 135 | 1,746 | (narrow substep) |
| Stationary after settling | 81 | 47.4 | 2.58 | 5.4 % | 88 | 2,683 | (narrow substep) |

Most native time is in `_geometry_cpp`: `copy_engine_graph` takes 1.1 to 1.7 ms, and `canonical_json_digest` is
called 21 to 242 times per tick. The material lattice (`_material_cpp`) is about 0.04 ms per tick, because its
cube cache answers. The contact kernels run natively, with 162 to 1,088 calls per phase. No geometry fallback
counter moved.

RSS was 866 MB at the start, peaked at 956 MB and ended at 850 MB over about 2,500 ticks, so there was no growth.

##### Fluid container: displaced edited sources without a raster scan

`surgical_fluid_container.table` locates each edited (partial) source cell in the current raster when its
own cell no longer answers it (owner value ≠ source + 1). This happens under brain shift, local deformation or
operative displacement. Until now it called `surgical_removal_field.locations`. That function evaluates the
occupancy of every raster cell, which for a `ShiftedOccupancy` builds its dense value array, and then keeps the
highest cell holding each source, else the first membership listing it.

`source_cells` returns the same mapping but reads only the cells that can hold a source.

- **`MaterialOccupancy`:** the source's own cell and the moved keys owned by it.
- **`ShiftedOccupancy`:**
  - the source's own cell;
  - the shift map's sparse locations owned by it;
  - the shared locations listing it, indexed once per shift map;
  - the moved keys owned by it.

Among those cells the highest one holding the source wins, as in the reference dictionary. The membership
fallback is the reference's own loop, restricted to the sources not yet placed. Any other occupancy type answers
through the scan.

`RESECTIONLAB_REFERENCE_PATHS=fluid-container-locations` restores the scan.

Tests in `tests/test_surgical_fluid_container_speed.py`:

- `test_source_cells_equal_the_full_raster_scan_of_the_removal_field`: randomized material and shifted
  owners, each source alone and in groups. The scenes include shared owners, cleared members, vacated cells and
  unplaced sources. Dropping the membership index, or reading only the own cell, fails 358 and 559 cases.
- `test_source_cells_fall_back_to_the_scan_for_an_unknown_owner_and_under_the_reference`.

None of the CTRL_1277 workloads measured here reached the scan: no edited source was off its own cell. That held
through settling to level 6, the late carve, and the retractor hold with carving beside it. So the change is exact
and dormant on this state; its speed shows only where carved cells are displaced.

###### Where the scan runs and what `source_cells` saves

On the 54-id real-head run (`tip-contact/u7/d_profile.py`, b-v3 recording, CUSA carving deeper), 20 of the 302
container table rebuilds have displaced edited sources (65 sources in all). The reference scan took 3,202 ms over
those 20 calls, about 160 ms each: these are the spikes of the carving tick. `source_cells` answered the same calls
in 12.6 ms in all (0.63 ms each), with no mismatch. Proof of exactness:

- the 54 state ids are equal with and without the reference path;
- the 160-quantum integrated compare is unchanged (it never reaches the container table);
- on the episode probe, 25, 38 and 41 commit ids are equal against the reference, and the recordings replay equal.

##### Rest on the idle tick

The world never rests on this state, for two reasons in turn.

1. **Brain shift is settling.** Onset is at 814.9 s, during the episode. The level steps every 10 s up to 6, so
   `_awake_before_tick` keeps the world awake until onset + 60 s. The level is a step function of time, so a
   rest before the last step would be ended by the next step. A rest that sleeps until the next step time would
   be a law change.
2. **After settling, one model and two ledgers change on every tick.**
   - `vascularGraphV1.boundaryInMm3` and `boundaryOutMm3` grow by 0.0099956 mm3 per tick (0.400 mm3/s). They are
     the cumulative inflow and outflow of a steady perfusion. The declared tolerance is 1e-8 mm3/s, which is
     2.5e-10 per tick at 40 Hz. The flows and storages themselves change by 1.6e-12 and 3.6e-15, within
     tolerance.
   - The ledgers `fluidLawV2.ticks` (+1 per tick) and `vesselBleedingV1.elapsedSeconds` (+0.025 per tick) are
     model clocks. They are not listed in `restLaw.modelClocks`, so they count as ledgers, which must not change.
   - `drillingV2` cooling changes by 6.5e-11 per tick, within its tolerance of 2.5e-5.

Admitting rest would change results. A rest freezes these counters, so after a rested span the state differs
from the awake run: the cumulative throughput and the model clocks stop growing. Admitting it would need a new
rest-law revision. That revision would list the two clocks in `modelClocks` and treat cumulative boundary
throughput as a steady flux owed on wake (flow × rested time). It is a versioned law change, so the declared
law is left unchanged.

##### Measured, not applied: an exact rest snapshot

`_rest_snapshot` deep-copies every field the rest law names, on every awake idle tick after settling. That costs
4.97 ms per tick. Replacing `copy.deepcopy` with a marshal round trip took 1.51 ms per tick.

- The round trip is exact for dict, list, str, int, float, bool, None and tuple, and keeps key order.
- It falls back to `deepcopy` on `ValueError`.
- The ids of 38 commits were equal, including 657 checked rest ticks.
- marshal turns a NumPy scalar into bytes. The hunk therefore keeps the copy only when it compares equal to the
  original, else uses `deepcopy`.
- Reference path name: `rest-snapshot-deepcopy`.

#### Replay scope: one id per committed state, metrics on request, one scene proof per action (December 11)

`surgical_engine.replaying()` is the scope of a replay of recorded actions. It combines three id-preserving
scopes, each with its own reference path:

- `sole_writer()` (`RESECTIONLAB_REFERENCE_PATHS=state-id-memo`): `step` keeps `(state object, id)` of the state it
  commits. While `engine.state` is that same object, `state_id` returns the kept id and the next `step` uses it as
  its before id. A replaced state is a different object and is hashed again. Outside the scope the kept id is never
  read.
- `without_step_metrics()` (`step-metrics`): accepted outcomes leave out `'metrics'`. Refusals keep theirs.
  `engine.metrics()` still answers on request.
- one `surgical_scene.metadata_scope()` across the steps, with `metadata_checkpoint()` at the end of each step
  (`scene-check-scope`). This is the live loop's scheme: one proof per action instead of one at the start and one
  at the end. An edited scene still raises `Source scene changed` before the action commits.

The engine's own `replay`, `branch`, `restore` (when it has no `on_boundary`/`observe` callbacks) and the
surface-format trial use the scope. The live path already had one id per quantum and publish-side metrics
(unit 1).

Measured December 10–11 on the study's loaded CUSA arm (integrated
coupon, 80 timed actions, load average about 2.2):

- median per loaded action: 33.3 ms before, 24.5 ms after;
- mean: 33.9 ms before, 25.1 ms after;
- the harness's own `state_id`: 2.39 ms before, 0 ms after;
- all 80 ids equal.

On the segment bench (B 1184+15, D 1513+15) the ids are equal, and the totals go from 17.77 to 16.85 s (B) and
from 33.65 to 33.16 s (D). Those actions are dominated by physics.

The operator view also gains `declaredModelsV1` (the declarations of embedded vessels and membranes when present), so
the desktop reads them from state; views without those models are unchanged.

### EDEN1277 operative material queries on November 28

Opening moves the scalp, bone flap and dura. The CUSA and suction need to
find the retained anatomy at its current position. The optional C++ extension
now flattens already-rounded working-grid indices and returns each transferred
source identity in its original order, preserving overlapping sources and
excluding removed cells. NumPy still computes sheet and bone transforms and
rounds RAS coordinates to grid cells. The Python engine runs the operative
substep, applies the instruments and owns the accepted history. The NumPy and
Python pair filter handles reference runs, unsupported input types and a
verified build without this entry point. An in-place extension binds its C++
source digests. Rebuild it after updating the header with
`.venv/bin/python setup.py build_ext --inplace --force`.

The recorded EDEN1277 z12 action 602, “Debulk the tumour core and rim”,
removed 5 mm³ of target. At its preceding saved boundary the three bodies
contributed 23,279 moved pairs. All 108 calls during that action entered the
new kernel. The accepted state, action, events and completion fraction
matched the archive with the kernel, with only that kernel disabled, and
with the full numerical backend set to reference. The two C++-selected
paths each made 1,696 existing geometry calls. Alternating 20 warm samples
per path on that boundary gave a median/p95 of 6.48/7.77 ms for the full
`moved()` lookup with the Python pair filter and 3.97/5.88 ms with C++.
These timings cover the material lookup. The separately timed bridge,
display and whole-rehearsal paths have different endpoints.

The local receipts are `native-candidate/action-602.json` and
`native-candidate/action-602-full-reference.json` under
`testcases/outputs/surgical-realism-20261128-continuation/`.

During cranial opening on an EDEN1277 v3 scenario, the local lattice
retained small displacements for three reflected galea cells. Publishing
both coordinate maps placed those cells at both the scalp flap and its
original site. The archived cutter stopped at 3.64% of kerf action 131 on
contact with this duplicated material. With the exposure declaration's
`bodyDisplacementModel` set to `transformed-body-exclusive-v1`, each
transformed body supplies its own cell locations for both collision and
display. Local displacement of unrelated tissue still contributes to both.
The original declaration reproduces the partial action. A controlled replay
of actions 120–131 with exclusive ownership completed the same stroke. Every
boundary agreed across C++ and reference runs for each declaration. See
`native-candidate/kerf-{ownership,stroke,stroke-reference}.json` in the
same directory.

### Merged line on November 26

The lattice tick runs the batched obstacle sweep and the strain-candidate screen beside the current material profiles, vessel coupling and `sparse-ordering` switch. The cached solver keeps its bond list and adds the bond arrays the kernels read. Two current paths keep their own strain limit and do not use the screen: soft vessel contact, which defines its limit with a batched norm, and the opt-in `deformation-scan` feature. Under soft vessel contact, a substep that proves every node stays in its source voxel still skips the sweep.

The engine's current compiled displacement snapshot stays. It is integrity-checked through the backend entry index and takes stock fields of 256 entries or more. The performance branch's separate snapshot binding, which took 64 entries or more inside the executor boundary, is not carried over. The timing trace reports the current entry point under the same `nativeBindings` names. The tissue control's deformation field never exceeds 90 entries, so all 5,888 snapshot checks in its instrumented run took the Python path, with a p95 of 26.7 ms per action. The November 21 candidate reported 7.3 ms for that stage. A scratch replay that admitted fields of 64 entries or more to the current compiled snapshot reproduced every accepted state and cut snapshot time across the 33 actions from 204.9 to 41.8 ms. That threshold is unchanged here.

Mesh workers diffuse display normals with the pass count each layer uses, three by default and ten for the CTA fairing policy, and the surface cache keys prepared normals by that count. Retained fluid and debris keep their resources between accepted updates and keep the blood-origin colour rule; a change of origin rebuilds the fluid component. Wet-capable materials compile with the dry microscope draw, including the exposure walls. Accepted motion is reused for a fresh receipt only when the displacement inputs are unchanged and the volume has no operative vessel walls or retained exposure bodies, which read further view fields.

Measurements on the same Mac14,9 compare a clean build of the merge with a clean build of its parity parent. Both ran hidden at 1440 × 900 with a 1072 × 818 drawing buffer at device pixel ratio 1, where the November 21 runs used ratio 2. Another session's Python process held one CPU core during these runs, so absolute times are higher than on November 21 and vary more between pairs.

| Tissue and wound, 165 accepted inputs per build | Parity parent p50 / p95 / max (ms) | Merged line p50 / p95 / max (ms) |
| --- | ---: | ---: |
| Input to matching GPU fence | 129.7 / 278.3 / 508.2 | 89.9 / 247.1 / 340.3 |
| Main handler to engine response | 32.9 / 221.6 / 253.4 | 27.6 / 194.3 / 246.3 |
| CPU frame submission | 0.8 / 21.4 / 250.9 | 0.7 / 9.4 / 46.2 |

The merged line had the lower p95 in each of the five alternating pairs (298.9 / 268.5, 297.4 / 219.0, 308.7 / 288.3, 248.9 / 236.4 and 236.9 / 210.6 ms). Its median was higher in one pair. At the first action that adds free fluid, median CPU submission fell from 26.1 to 4.2 ms. Both builds produced the same ordered accepted states, and their witness digest `badaf9cd…` equals the November 21 digest.

A headless replay of the frozen November 21 tissue receipt checked every outcome and accepted state on the merged line. Over three alternating rounds after one warm-up, the 33 actions summed to 2,291 ms with the scalar sweep and strain loops, 2,048 ms with the NumPy screens and 1,908 ms with the C++ kernels. The native run made 1,916 sweeps over 689,760 sample points and 646 strain screens over 130,492 edges, refined 1,264 edges with the scalar norm, and recorded no fallback. The instrumented desktop run reported the same counts, with Python dispatch p95 at 199.8 ms and simulation p95 at 193.3 ms.

The sustained tissue verifier completed 359 loaded moves in 180 s on the merged build, two physical ticks each, with input-to-matching-GPU p50 / p95 / maximum of 78.7 / 107.8 / 207.4 ms. All twelve of its checks passed, including burst admission, cancellation after deformation started, held slices, protected-save refusal and the saved log. A fresh process reopened the 371-row history exactly. Settled samples before and after held 40 geometries, 17 textures and 23 programs. Summed working sets went from 732 to 768 MiB and peaked at 992 MiB.

On the merged build, Electron main passed 377 tests, the viewer suite 485, the UI suite 837, and the deformation, occupancy and practice files 58. A wider selection of engine, native and bridge files passed 345 tests and failed 13 on both builds, with identical failing tests. The compact numbers are in the [port record](../artifacts/rehearsal-performance-20261121/port-20261126.json).

The cranial opening control does not open on either build. `SurgicalEngine.parameters` reads `self.tools`, which the cranial exit planner's view namespace does not carry. Its comparison, acquired playback, camera and proposed-tool cadence, recordings, matched stills and the signed package were not repeated on the merged line.

To repeat the merged-line comparison, build the two revisions in separate directories and point the runner at local copies of the fixtures:

```sh
for name in baseline candidate; do git clone --local --no-checkout . "outputs/perf-$name"; done
git -C outputs/perf-baseline checkout --detach f2562cae
git -C outputs/perf-candidate checkout --detach bcf3be83
# In each directory: install or link the Python environment and desktop modules, then
#   .venv/bin/python setup.py build_ext --inplace && (cd desktop && pnpm build)
cd outputs/perf-candidate
node scripts/benchmark_practice_desktop.cjs --baseline ../perf-baseline --baseline-revision f2562cae \
  --fixture-manifest testcases/outputs/port-fixtures.json --case tissue --output "$PWD/testcases/outputs/port-pairs-tissue"
```

The fixture manifest names the tissue source, the cranial source and the paired tissue action file. The `--diagnostics` phase needs the timing trace in both builds, so it summarizes only against a baseline that has it.

### November 21 comparison

The performance branch starts at `a07df309`, which includes the accepted-surface motion and cranial practice changes. The comparison uses a production-built renderer, the ordinary Python sidecar and its verified C++ extension. Both sides run on the same 16 GiB Mac with a 1440 × 900 CSS viewport and a 1072 × 818 microscope canvas. Both generated controls used a 2144 × 1636 WebGL drawing buffer at device pixel ratio 2. A trusted input and the completed GPU fence for its accepted frame share the renderer's monotonic clock. The baseline joins the submitted geometry and fence by source, accepted-state hash, display identity and unique frame serial. The candidate also emits numeric model and surface generations. The action receipt ties that frame to the originating request, branch and position. A separate recording samples compositor delivery. Hidden automation cannot measure physical display presentation.

The [machine-readable comparison](../artifacts/rehearsal-performance-20261121/summary.json) records the environment, fixture identities, per-pair results, stage timings, and signed package. The [local storage ledger](local-storage-ledger.md) points to the complete raw measurements, recordings and saved workspaces on the optional data drive.

Long withdrawals repeatedly checked displaced tissue ownership, swept obstacles and edge strain during the required physical microsteps. The candidate keeps the cached SciPy factorization. It batches the four obstacle samples in C++ for supported axis-permutation affines and refines potential strain extrema with the original scalar norm. Bounded native calls copy finite displacement triples for exact occupancy comparisons. The public state digest, material and collision rules still run. Full traces distinguish this hybrid execution on the tissue control from the existing resident native executor on the cranial control.

The first retained fluid also caused a long CPU frame submission. The dry microscope now installs the shader it will need for wet tissue. Unchanged fluid and debris keep their rendering resources between accepted updates. Eligible display normals run in the existing mesh workers. Disposing a source material also retires its transparent rendering variants. The practice response budget uses the existing conservative size check with streaming fallback.

The baseline profiles put repeated per-substep collision and strain work first. These operations could be qualified against the scalar implementation at their existing call boundaries. The first wet cut and redundant effects rebuilds came next because a single CPU submission stalled an accepted frame. Response sizing was a smaller change with a direct bounded fallback. GPU execution on the generated frames took only a few milliseconds at p95. The evidence favored reusing existing render resources and keeping the current graphics backend. A broader metrics cache would need to survive external state mutation. The stock bounded response check gave a smaller measurable gain without introducing that cache.

### Capture-free committed actions

The five paired runs produced the following input-to-matching-GPU measurements. Percentiles pool accepted actions from those runs and use the nearest rank for p95. The five cranial refusals per build preserved the existing state and are reported separately. The primary result includes command processing, admission of the accepted geometry and completion of the corresponding GPU work.

| Generated workload | Accepted inputs per build | Baseline p50 / p95 / max (ms) | Candidate p50 / p95 / max (ms) | p95 change |
| --- | ---: | ---: | ---: | ---: |
| Tissue and wound | 165 | 63.9 / 252.2 / 281.9 | 48.9 / 190.5 / 223.8 | −24.5% |
| Cranial opening | 70 | 88.7 / 98.5 / 106.9 | 74.2 / 90.4 / 91.3 | −8.2% |

Across the complete action stream, the median sum of individual accepted-input latencies fell from 3.403 to 2.674 s (tissue) and 1.234 to 1.062 s (cranial). Both controls improved in each pair. Tissue p95 still exceeded 150 ms by 40.5 ms. Tissue main-handler-to-engine-response p95 fell from 224.3 to 169.9 ms. At the first wet cut, CPU submission in the matched warm runs fell from 22.0–23.3 ms to 0.7–1.0 ms. The several-hundred-millisecond first-use stalls seen in preliminary baseline runs did not recur in the warm comparison. Cranial CPU submission p95 fell from 23.0 to 14.5 ms. Launch-to-ready microscope medians were 2.068 / 2.103 s (tissue baseline/candidate) and 11.936 / 11.984 s (cranial).

The longest candidate withdrawals still spend most of their time executing the repeated instrument microsteps. The profiles include tool-envelope and capsule queries, material occupancy, contact and field updates. These timings nest. For tissue withdrawal 14 the 51 deformation ticks together fell from 77.2 to 27.2 ms in cProfile. A batched NumPy prototype took 36.1 ms. The solve was already factored and cached. Broader occupancy reuse would also have to preserve public mutations and callbacks between cover queries.

A separate instrumented tissue pair correlated all 33 accepted inputs to Python and Electron request IDs. Python dispatch p95 fell from 225.2 to 172.3 ms. Inside it, simulation p95 fell from 215.7 to 166.3 ms, lattice ticks from 48.0 to 19.8 ms, and displacement snapshots from 26.4 to 7.3 ms. The signed build and unpackaged diagnostics exercised the same guarded tissue sweep and strain path. In the unpackaged run, all 5,573 admitted native displacement snapshots succeeded. Another 315 checks took the reference path before native admission. The cranial diagnostic exercised the existing resident executor on all 15 requests. Its median response-size check fell from 9.2 to 5.6 ms.

The signed ARM64 application executed 1,916 native sweeps over 689,760 sampled points and 646 strain reductions over 130,492 edges on the recorded thermal coupon. It refined 1,264 candidate edges with the original scalar norm. No sweep or strain calls fell back on that workload. A second app and engine process recovered its saved 33-action child, exact endpoint and editable controls. Independent rejection, removed-bone, partial-contact, affine, subnormal and signed-zero probes accompanied the full action checks.


### Acquired playback

Five fresh pairs on the sealed UCSF-PDGM-0004 recording produced 80 measured seeks per build. The archive, recorded branch, action sequence, accepted states, tools, camera and submitted triangle counts matched across arms. The site remained playback-only. Median / p95 / maximum input-to-matching-GPU latency went from **94.5 / 1,618.0 / 1,684.4 ms** to **102.5 / 1,645.8 / 1,702.7 ms**. This acquired workload regressed by 27.8 ms at p95. A separate traced pair found six seeks through the archived reference executor and zero physical strain or sweep calls. The candidate kept 13,584 displacement checks on the reference path because their native preconditions were unmet. IPC p95 fell from 377.3 to 367.9 ms while response-to-fence p95 increased from 1,279.9 to 1,297.7 ms.

The expensive seeks rebuilt a brain surface with about 1.14 million faces, alongside the separately prepared tumor. A frame submitted up to 3,395,660 triangles across its draw calls. For one candidate brain job, extraction took 352 ms, global conditioning 564 ms and final display normals 185 ms. Worker execution keeps normal diffusion off the UI thread, but complete mesh preparation still controls the accepted-frame tail.

The BITE-09 geometry check used one additional fresh pair, with 30 phase samples in each build. Its gray matter contained 805,022 vertices and 1,593,168 triangles, and its skull contained 650,758 vertices and 1,295,140 triangles. Both builds submitted the same geometry, up to 7,209,324 triangles across draw calls. The three observed route states contained exactly 380, 1,847 and 4,741 display cells. This single pair qualifies source and display parity only.

An ordered adjacency prototype on a 176,946-triangle acquired BITE gray-matter crop matched the full normal buffer for both legacy sinc and implicit conditioning. Complete diffusion stayed near 26 ms with either traversal, and cut/undo graph reconstruction raised the median to about 31 ms. Exact local updates took 0.30–0.52 ms when two dirty normals were known and topology stayed fixed. At the UCSF mesh size, keeping both the graph and intermediate passes would add about 57 MB to a roughly 95 MB worker under a 128 MiB budget. Implicit remeshing also invalidated the dirty indices. The production worker retains full diffusion. These measurements gave no basis for introducing Wasm.

### Camera and proposed-tool input

A withdrawn cranial endpoint received 240 trusted pointer moves at 16.67 ms deadlines per four-second loop. Each gesture used one warm-up and three measured loops per build. Both builds received every move and completed every observed fence. The candidate submitted changed camera matrices during orbit and 225 proposed-pose changes per jog loop. No gesture advanced the accepted surgical state.

| Matched GPU completion intervals | Intervals per build | Baseline p50 / p95 / max (ms) | Candidate p50 / p95 / max (ms) | Candidate completions/s |
| --- | ---: | ---: | ---: | ---: |
| Proposed tool | 714 | 16.7 / 25.8 / 35.6 | 16.7 / 25.4 / 33.5 | 59.6–59.9 |
| Camera orbit | 666 | 16.7 / 26.2 / 42.0 | 16.7 / 33.2 / 51.7 | 56.0 |

The proposed tool met the 33 ms p95 objective at the GPU boundary. Camera missed by 0.2 ms and had a worse tail than baseline. Hidden verification supports these completion rates and recorded compositor samples. It cannot certify 60 physically displayed frames per second.

### Sustained tissue practice

The candidate completed 359 loaded tissue moves in 180.002 s. Each move took two physical ticks. Input-to-matching-GPU p50 / p95 / maximum was 80.6 / 112.5 / 131.2 ms. The p95 rose across the three minutes, from 72.2 to 96.6 to 122.6 ms. Median response size rose from 128 to 291 to 454 kB as the append-only history grew. Worker dispatch p95 rose from 36.9 to 70.5 ms while worker queue p95 stayed near 0.07 ms. Simulation p95 held near 14–15 ms. The response-size check rose from 6.2 to 15.8 ms, view assembly from 6.0 to 11.9 ms, snapshots from 2.5 to 5.8 ms, and serialization from 1.8 to 4.2 ms. Current recorded-frame acknowledgements identify sealed timelines. Extending acknowledgements to evolving editable histories would require recovering an exact prefix across undo, branches, refusals and reopen.

All 13 settled samples showed 40 geometries, 17 textures, 23 programs, 15.88 MiB of known graphics allocations and zero pending IPC requests. The run peaked at one outstanding committed step and two sidecar requests during cancellation. Retired surfaces used at most one entry and 43,872 bytes. Summed working sets rose from 681 to 879 MiB, peaking at 932 MiB. The three-minute observation found stable counted graphics resources and growth in process memory. It cannot establish a process-memory plateau or total GPU driver residency.

During a separate 300-tick deformation, 40 trusted pointer moves and 45 changed-camera GPU completions landed inside the bounded execution window. Their GPU intervals had p50 / p95 / max of 16.7 / 25.0 / 27.1 ms. Six burst attempts hit disabled controls while one action was admitted. Cancellation after 59 ticks kept the accepted state and log intact. Four committed slices from a held control remained ordered and stopped on release. Undo, branch return, protected-save refusal, retry and exact fresh-process recovery all passed for the 371-row final history.

### Appearance, recordings and restart

All three 1392 × 1524 cranial microscope crops were pixel-identical. Each of five tissue crops changed two of 2,121,408 pixels, with maximum channel difference 6 on a 0–255 scale. The two changed pixels occupied the same coordinates on the edge of the generated-sinus legend in every tissue crop. Each pair used the same camera, accepted geometry, physical digest and lighting settings. The hull, normals, picking behavior and accepted instrument pose also have separate numeric tests. Fresh processes restored the same 33-action tissue or 14-action cranial child histories and matched both the preceding and final state.

Four original 1440 × 900 recordings preserve elapsed time (about 62 s each). They sample the hidden compositor independently of the capture-free measurements. In the recorded tissue pass, the first sample carrying the matching accepted state had p95 of 323.8 ms at baseline and 1,209.6 ms on the candidate, with 585 and 445 captured frames respectively. The cranial recording had p95 of 200.7 and 197.3 ms. The tissue recording delay is retained in the evidence. This one capture-instrumented pair does not establish the latency of physical display presentation.

The candidate tissue movie had gaps up to 2.51 s between asynchronous captures; temporary JPEGs were written to the external drive. In a matched follow-up, both arms spooled temporary frames on local APFS and retained only their final films on the evidence drive. Each captured 611 samples in 61.9 s. The first recorded matching-state sample had p50 / p95 / max of 152.7 / 283.7 / 303.4 ms at baseline and 130.9 / 292.5 / 300.9 ms on the candidate. Immediate matching viewport readback p95 improved from 269.2 to 234.6 ms. Both the original and repeat films remain available; GPU latency comparisons use the separate capture-free runs.

### Qualification and integration

The final Electron main suite passed all 367 tests, and the viewer suite passed all 372. The focused native suite passed 92 tests, the practice and response-budget suite passed 70, and a final deformation/occupancy/practice check passed 62. The broader UI suite passed 806 of 810. Its four failures also reproduced on the frozen rehearsal base and concerned two ordinary reopen expectations and two microscope-entry expectations. A separate RL wrapper cancellation test also failed on the frozen base during procedure admission. The actual desktop's cancellation, rollback, retry and cold reopen passed on the candidate.

The local ad-hoc signed ARM64 app passed deep strict signature verification before and after use. Its packaged engine ran the ordinary rehearsal with source, action, physical and state hashes checked at each step. Six wall-time movies were probed and hashed. A film, the signed execution proof and the zipped saved state were copied back from the HDD, decoded or CRC-checked, and matched their original hashes.

The rehearsal and vascular lines advanced after the performance base was frozen. The [merged line](#merged-line-on-november-26) resolves the renderer, engine and manual verifier against them and lists its own checks. The manual verifier keeps the single-pixel-ratio option and native build hashes of the current line beside this branch's frame and recording evidence. The November 21 comparison remains reproducible from the pinned performance build `6a001823`.

### Reproduce the manual workload

These commands reproduce the November 21 comparison. Run them from a checkout of the performance build `6a001823`. Prepare two independent desktop builds with the repository's [local development dependencies](../README.md#local-development). Use a fresh directory for the baseline. Commit `91fbb5c5` contains the diagnostic overlay on `a07df309` and precedes all performance changes. Each build needs its own Python environment, C++ extension, Electron modules and production renderer.

```sh
baseline="$PWD/outputs/perf-baseline"
mkdir -p outputs
git clone --local --no-checkout . "$baseline"
git -C "$baseline" checkout --detach 91fbb5c5
# After installing the Python dependencies in each checkout:
for tree in "$PWD" "$baseline"; do
  (cd "$tree" && .venv/bin/python setup.py build_ext --inplace)
  (cd "$tree/desktop" && pnpm install --frozen-lockfile && pnpm build)
done
```

On the evidence Mac, select a fresh output name for each command. The runner verifies the mounted drive and fixture hashes. Each process uses a new profile. For another machine with the same three fixture files, pass `--fixture-manifest` as described by the runner's `--help` and use an ignored local output directory. The generated source workspaces are the original thermal coupon and complete cranial opening. Each fresh child starts at the same verified parent and receives the same ordered commands.

```sh
evidence='/Volumes/shafrir/old coding projects/RessectionLabData/qc/rehearsal-performance-20261121'
mkdir -p testcases/outputs
ln -s "$evidence" testcases/outputs/rehearsal-performance-20261121  # once, after mount verification
node scripts/benchmark_practice_desktop.cjs --baseline "$baseline" --candidate-revision 1574c24657c08d2f24561208648e7cf2aa439e72 --output "$evidence/repeat-pairs"
node scripts/benchmark_practice_desktop.cjs --baseline "$baseline" --candidate-revision 1574c24657c08d2f24561208648e7cf2aa439e72 --diagnostics --output "$evidence/repeat-stages"
node scripts/benchmark_practice_desktop.cjs --baseline "$baseline" --candidate-revision 1574c24657c08d2f24561208648e7cf2aa439e72 --acceptance --output "$evidence/repeat-media"
node scripts/benchmark_practice_desktop.cjs --baseline "$baseline" --candidate-revision 1574c24657c08d2f24561208648e7cf2aa439e72 --recordings --case tissue --output "$evidence/repeat-tissue-films"
```

The capture-free comparison runs one warm-up per arm and workload, followed by five alternating baseline/candidate pairs. Stage runs enable local monotonic timing and actual native execution counters. The recording and still-capture runs use fresh processes. Production state hashing, payload validation and display admission are active in every run.


Build the signed application using the [Electron packaging guide](electron-packaging.md#reproduce-locally). The following checks use the local evidence drive, the verified copies under `testcases/`, and a fresh run name each time. Keep the GPU measurements, package builds and recordings sequential.

```sh
out="$PWD/testcases/outputs/rehearsal-performance-20261121"
inputs="$PWD/testcases/outputs/rehearsal-performance-acquired-inputs"
node scripts/benchmark_acquired_replay.cjs --prepare
node scripts/benchmark_acquired_replay.cjs ucsf "$baseline" "$out/acquired/repeat-ucsf" 5 1
node scripts/benchmark_acquired_replay.cjs bite "$baseline" "$out/acquired/repeat-bite" 1 5
node scripts/benchmark_acquired_replay.cjs ucsf "$baseline" "$out/acquired/repeat-stages" 1 1 --timing
node scripts/benchmark_practice_desktop.cjs --baseline "$baseline" --candidate-revision 1574c24657c08d2f24561208648e7cf2aa439e72 --interactions --case cranial --output "$evidence/repeat-input"
RESSECTIONLAB_REHEARSAL_TIMING=1 desktop/node_modules/.bin/electron desktop/electron/verify-practice-stress.cjs "$inputs/bipolar-thermal-source.ressectionlab" "$out/stress/repeat"
RESSECTIONLAB_REHEARSAL_TIMING=1 desktop/node_modules/.bin/electron desktop/electron/verify-practice-stress.cjs "$inputs/bipolar-thermal-source.ressectionlab" "$out/stress/repeat" --cold
app="$PWD/desktop/release/RessectionLab-darwin-arm64/RessectionLab.app"
PACKAGED_EXPECT_NATIVE_SWEEP=1 node scripts/verify_packaged_manual_practice.cjs "$app" "$inputs/bipolar-thermal-source.ressectionlab" "$inputs/paired-actions.json" "$out/acquired/repeat-signed" "$evidence/repeat-pairs/paired/1/baseline/tissue/benchmark.json"
```

The following reproduces the CPU comparison against the saved accepted actions. Run both variants sequentially. Stage durations from a profiled bridge run include observation overhead and can overlap within the same action.

```sh
receipt="$evidence/repeat-pairs/paired/1/candidate/tissue/benchmark.json"
for variant in numpy production; do
  .venv/bin/python scripts/profile_rehearsal_kernels.py "$receipt" "$out/repeat-$variant.json" --source "$inputs/bipolar-thermal-source.ressectionlab" --variant "$variant" --kernel-counts --profile 4 --profile 7 --profile 11 --profile 14 --profile 19
done
.venv/bin/python -m pytest -q tests/test_surgical_deformation_v2.py tests/test_surgical_occupancy_key.py tests/test_surgical_practice.py
(cd desktop && pnpm test:main && pnpm test:viewer)
```

## Archived replay measurements

The October 20 episode is optional archived research data. [Restore the complete
bundle](../scripts/rehearsal_support/README.md) and select
`RESSECTIONLAB_REHEARSAL_BUNDLE_ROOT` before historical profiler or vascular
benchmark runs. `profile_surgical_replay_prefix.py --check-inputs --bundle-root
/root --baseline /path/to/report.json` reads and verifies profiler inputs with
zero physics actions; measured replay still requires an explicit output run.

The latest [exact polynomial dependency halo](local-surface-filter.md) reduces
changed brain preparation from 1.97 to 1.16 seconds against `84c94507` across
the complete 120-action episode, with all 528 preparations exact. Its raw-cache
lineage, shared memory budget, global work and remaining native latency are
explicit.

The earlier [incremental surface audit](local-surface-audits.md) checks the whole
original 120-action acquired episode, reducing changed brain preparation from
3.17 to 2.12 seconds with exact buffers. Its larger bounded cache and remaining
whole-layer filtering/native latency are explicit.

The current [acquired continuum performance comparison](continuum-performance.md)
profiles actual retraction/resection physics separately from CPU surface work.
It preserves exact state and display buffers, improves headless throughput by
8.9% and changed brain preparation by 2.49×, and retains the remaining
three-second surface latency as an open requirement. The historical results
below concern their separately declared workloads.

Measured October 22, 2026 on an Apple Silicon Mac with 16 GiB RAM,
macOS 26.5.2 and Electron 44.5.1. These are bounded engineering measurements
on the saved sub-06 research case. These performance checks ran no patient RL
training or optimizer updates. Broad Python regression coverage is recorded
separately from this performance scope.

Correction for the overall task: two broad Python regression selections each
ran an existing generated pilot test containing one actual in-memory REINFORCE/
Adam update. That violated the no-RL instruction. No patient fitting or learned
checkpoint resulted. Pilot policy/optimizer tests now require an explicit pytest
opt-in and are skipped by default; the dedicated readiness and performance
receipts retain their stated zero-update scope.

## What changed

* Observed replay records bounded actual fluid/debris transfers outside physical
  state and displays static historical arrows/local markers over the exact
  endpoint. [Recorded field transfers](recorded-field-transfers.md) describes
  provenance, timing, storage fallbacks and the remaining animation work.
* Closed action timelines and provenance disclosures defer their contents.
  The primary timeline mounts zero hidden action buttons; opening it exposes
  all 2,148 recorded actions.
* Physical surface normals use fixed three-dimensional arithmetic without
  allocating arrays and closures for every triangle. Arithmetic order is
  preserved and compared byte for byte with the retained implementation.
* Source indexing uses a rolling window of three half-cell X planes for raster
  triangle soups. Vertex IDs and triangle order remain exact. Arbitrary order
  falls back to the retained indexing implementation. The worker-local lookup
  has a 32 MiB cap and retained 1,920,996 bytes for the measured source.
* Incremental source chunks retain stable vertex IDs rather than triangle soups.
  Only changed chunks perform coordinate lookup. Raster row assembly assigns
  canonical first-appearance IDs, preserving every vertex byte and face index.
  The 128 MiB worker budget includes masks, index rows and the vertex registry;
  exhaustion discards the optimization and rebuilds the complete exact surface.
  Unsupported Float32 half-grid ranges also retain the original path.
* Raw bone surfaces retain exact normals for stable source vertices. Changed
  chunks invalidate both old and new incident vertices; their sums are replayed
  in complete raster face order. Unaffected normals retain their original bits.
  Normal arrays and dirty flags share the existing 128 MiB retained-cache cap.
  If they do not fit, preparation uses the complete exact normal calculation.
  Disposable scratch and transferable output buffers are additional.
* Newly prepared read-only surfaces defer visual-picking BVH construction until
  an actual pick. The first pick uses the exact ordinary raycast while requesting
  acceleration. Source and editable surfaces retain eager admission. Disposing
  a never-picked frame releases its binding.
* Playback uses a wall-clock deadline that includes time already spent fetching
  and preparing preceding observations. Late playback removes idle delay;
  every recorded observation is still requested and displayed in order.
* Automatic replay has a separate FIFO lane with one prefetched compact wire
  receipt, limited to 8 MiB serialized UTF-8 data. JavaScript object overhead is
  additional. Transport overlaps the active frame's preparation; future geometry
  is not prepared until that frame is submitted. Manual commands wait behind
  the in-flight read, while pause discards unadmitted data. Source generations,
  failures and pause/restart leases invalidate stale receipts. Automatic replay
  never enters the coalescing manual-seek queue.
  Full reconstructed-prefix read-only receipts may use the same single slot and
  byte ceiling; their source/branch/authority is checked before buffering.
* A source/branch-bound metadata token avoids sending the complete timeline,
  full-case metadata and stable scene context on every replay frame. The client
  restores resident context before display admission. Unknown or stale tokens
  fail closed.
* Heavy flap-component records can also reuse an explicitly authenticated field
  hash from the observed-frame descriptor. Reuse requires the same source,
  branch, timeline generation and exact field hash. A changed action-boundary
  field is transmitted in full; missing or stale metadata clears the client
  acknowledgment and fails closed. This field optimization was added after the
  rolling-index pass in the table below; the final indexed-chunk pass includes
  it. Its separate field-size diagnostic receipt is also reported.

These changes do not simplify source meshes, interpolate tool/tissue effects,
change physics or skip recorded frames.

## Measured results

The source-only CPU benchmarks use the exact original bone isosurface:
1,384,642 indexed vertices and 2,754,228 triangles. Five balanced samples after
warmup produced:

| CPU component | Retained median | Updated median | Ratio |
| --- | ---: | ---: | ---: |
| Physical normals | 518.23 ms | 68.63 ms | 7.55× |
| Exact source indexing | 499.04 ms | 350.45 ms | 1.42× |

Both benchmarks require byte-identical outputs and unchanged source masks.
They exclude extraction, IPC, browser paint, GPU work and physics.

A later exact-source incremental assembly comparison toggled one real occupied
source cell through six delete/undo rounds, with five balanced samples after
warmup. Canonical positions and triangle indices matched byte for byte in every
state. Stitching triangle soups and re-indexing took **349.56 ms median**;
indexed chunk rows and canonical ID remapping took **65.24 ms** (5.36×).
Changed-chunk extraction and vertex lookup took 10.89 ms median, reported
separately. Resident worker storage fell from 108,607,180 to 84,448,748 bytes.
Initial admission increased from 2.51 to 2.89 seconds. This CPU comparison does
not establish an application playback rate.

A further comparison on the same source reused unaffected raw bone normals.
Canonical positions, indices and normals matched byte for byte on every
delete/undo state. Assembly plus physical normals fell from **157.09 to 92.44 ms
median** (1.70×). Normal-cache residency increased retained storage from
84,448,748 to 111,711,724 bytes, within the same 134,217,728-byte cap. The first
normal-cache fill cost 248.18 ms versus 172.65 ms for a complete calculation;
the benefit applies to subsequent local edits. Conditioned surface smoothing
uses its existing calculation.

A later normal pass avoids scanning faces outside replaced chunks and their
immediate source-grid neighbors. Old and new chunk vertices mark the union;
remaining contributions retain complete raster row/triangle order. Initial
admission, affine changes, lost ownership bookkeeping and uncertain inputs use
the complete scan. The selection bitset adds 37 retained buffer bytes within
the same 128 MiB budget; it does not alter output indexing or picking.

After five complete delete/undo warmup cycles per implementation, eight balanced
paired source states measured extraction plus assembly/normals at
**100.77→92.83 ms median** (7.9% less CPU time). Normal preparation fell
29.63→20.45 ms, with scanned faces reduced from 2,754,216 to 349,396 and identical
incident-face sums. Positions, indices and normals matched byte for byte for
all 19 first-fill/warmup/measured pairs. First fills still use the full scan;
retained buffers measured 111,711,761 bytes. The initial shorter-warmup receipt
is preserved separately with its JIT qualification. This CPU result does not
establish compositor cadence or the full application playback rate.

Actual Electron playback measured action 2, observed frames 0–11, on
`full-primary`. All measured frame state IDs matched the baseline. The global
Python monitoring guard recorded zero public physics-step attempts in the
successful GUI runs. Each run checked pause, the submitted/displayed state,
complete timeline expansion and unchanged native source bytes.

| Actual Electron workload | Baseline | Renderer changes | Metadata/pacing | Rolling index | Indexed chunks/fields | FIFO prefetch | Cached bone normals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Play to paused frame 11, including first-frame admission | 46.14 s | 38.12 s | 30.13 s | 27.90 s | 20.85 s | 18.72 s | 18.61 s |
| Warm replay IPC median | 962 ms | 799 ms | 357 ms | 434 ms | 185 ms | 202 ms | 207 ms |
| Median of last 11 surface preparations | 1,075 ms | 597 ms | 548 ms | 417 ms | 165 ms | 160 ms | 127 ms |
| Warm submitted-state throughput | 0.077× | 0.106× | 0.173× | 0.188× | 0.398× | 0.687× | 0.720× |

Warm throughput is simulated elapsed time divided by wall time between the
first CPU submissions of frames 1 and 11. CPU submission is not compositor
presentation. The 12-frame sequence spans only 2.2 simulated seconds; it is not
a full-case playback benchmark.

The numerical implementation was frozen at the original authenticated cache
version. The metadata/pacing and final passes loaded the current transport
dispatch over that frozen numerical implementation. This explicitly separated
the transport experiment from numerical changes. It does **not** establish
production cache admission for the changed numerical implementation. No cache
fingerprint or verification guard was relaxed.

The final indexed-chunk pass used no field-size or delivery observer. It
submitted all 12 baseline state IDs exactly, paused, expanded all 2,148 timeline
actions, preserved the saved source and recorded zero public physics attempts.
Its final mesh job spent 58.9 ms in canonical assembly and 69.8 ms in physical
normals, with 95.54 MB retained across worker layers. The first observed-frame
handler still took 15.04 seconds. No additional full-case playback was run.

The later prefetch pass CPU-submitted all twelve exact
`(branchId, position, frameIndex, stateId)` identities in order. Explicit tuples
distinguish observations that legitimately share a state hash. The harness
counts submitted frames rather than returned lookahead and clicks the ordinary
pause control synchronously at target frame 11. Warm frames 1→11 covered two
simulated seconds in 2.911 wall seconds (0.687×). There were twelve successful
frame responses plus one later cancelled, unadmitted request during sidecar
shutdown. No patient step was attempted; the saved source stayed unchanged.
The first prefetch GUI attempt failed on an IPC whitelist rejection of an
accidentally forwarded scheduler field; that failure is preserved separately.
The normalized cursor contract and actual-hook regression fixed it before the
successful replacement pass.

The later cached-normal GUI pass used the same twelve tuples and all baseline
state IDs, with zero physics calls and all eight harness checks passing. Warm
frames 1→11 took 2.780 wall seconds (0.720×). The last mesh job took 105.4 ms
and retained 122,806,540 bytes across layers, including normals. Warm replay IPC
still dominated. The nearest-rank p95 of ten warm **CPU-submission state gaps**
was 587.5 ms; this is neither compositor delivery nor a 50 ms frame-interval
qualification. There was one cancelled unadmitted read at sidecar shutdown.

A four-frame field-size diagnostic passed with the authenticated
flap-component protocol. The first complete response was 4,720,182 bytes;
subsequent compact responses were 60,376–61,506 bytes. The 1,064,014-byte
flap-component field was present in the first response and absent from each
compact wire view. The client hydrated it before display admission, and all
four frame state IDs matched the original baseline. The run checked exact
sequence, pause, displayed/submitted identity, complete timeline expansion,
unchanged source bytes and zero physics calls. Extra per-field serialization
makes this a functional/byte diagnostic, excluded from the timing table.

These short GUI passes are individual runs. A separate canonical Python audit
occupied another core during earlier work. It had ended before the final
indexed-chunk microbenchmark and GUI pass. Timings are scoped observations, not
a controlled hardware qualification or a guaranteed speedup.

## Imported endpoint inspection

The current production application also passed a separate import-only GUI
check, without any frozen numerical substitution. The primary saved endpoint
became accepted and visible about **14.11 seconds from launch**. Its backend
`inspectArchive` request took 2.45 seconds. Switching to the vascular endpoint
took 5.08 seconds including accepted display preparation.
The process and application user-data directory were fresh; the OS file cache
was uncontrolled, so this is not a cold-disk measurement.

Both endpoint state IDs matched their saved checkpoints. The UI visibly labeled
them **Imported endpoint · unverified · read only**. Replay, Apply, Preview,
Branch, Undo and Redo were disabled. The check used only `inspectArchive`,
framed the operative field, saved screenshots and recorded zero physics calls.
This is source/checkpoint self-consistency inspection. Full verification is
still required before planning or editing. The separate read-only prefix mode
below can reconstruct saved actions without admitting the complete archive.
Neither inspection nor prefix reconstruction creates RL state.

## Optional close instrument view

With an accepted inserted instrument, choose **Close tool view** in Rehearse.
The camera pins to that exact accepted tip in RAS millimeters, using recorded
effective activation to select the working hand. Its vertical field spans
18–42 mm according to the declared working radius. **Refocus accepted tool**
frames the latest accepted tip; ordinary orbit remains available. The camera
does not follow future frames automatically.

The optional context-transparency control adjusts display alpha by declared
material. It changes no ownership, masks, state, collisions or rewards. Source
slices stay linked to the tip. **Restore previous view** restores the saved
camera, appearance and cursor; an absent camera uses the explicit anatomy-fit
fallback. Switching source object, branch, scene or authority invalidates the
old restore snapshot. Whole-head navigation and the original default playback
camera remain available.

Actual-app qualification used the preserved primary archive at action 2,
observed frame 11. The accepted legacy cranial drill was recognizable at a
42 mm field, with its shaft/fluted end and nearby voxel bone/target visible.
Linked source slices moved to the accepted tip and restored afterwards. Twenty
harness checks passed, including exact state identity, absence of replay
commands during the display controls, and completed settled GPU frames after
close and restore. Before/close/restored PNGs were inspected independently.
The settled before/restore PNG files are byte-identical.
This is an optional close-up check on early drilling; it does not qualify a
complete microscope workflow, all tools, or the complication/recovery sequence.

The first check's 100 ms screenshot delay was shorter than the renderer's
150 ms adaptive interaction period. Its eighteen functional checks passed,
but the coarse restore image did not establish settled appearance. That
receipt remains preserved. The corrected check waits for a noninteractive,
nonadaptive CPU frame and its matching completed GPU fence after each
appearance change, with those listeners added only after primary playback
timing. This is settled GPU completion and captured-pixel evidence, not a
compositor timing measurement.

## Current-production read-only prefix replay

The imported endpoint now offers **Replay from start · read only**. It starts
from the original source and protection contract, executes saved public actions
as requested, and captures their actual substeps. Imported checkpoint state
never seeds this reconstruction. The banner reports the reconstructed prefix
and original action count; the remainder stays unverified. Editing, planning,
branching and RL export remain unavailable in this mode. Explicit full-archive
verification is still a separate operation.

Each request computes at most four new actions. Far seeks stop at the actual
reached boundary and report the budget stop. Actions execute once per owner;
frame reads and retained boundary reads execute no physics. Evicted data becomes
unavailable rather than silently recomputing old actions. Rewinding to zero
creates a new bounded owner. Cancellation or a failed action preserves earlier
committed prefix states and reports the failed index.

The desktop owner retains at most 64 MiB of compressed observations, 16 MiB of
compressed checkpoints and 4 MiB of computed receipts. The original immutable
snapshot is borrowed from the existing loaded bundle, with a separate 128 MiB
input limit. Source anatomy, pure geometry/protection runtime, decoded views
and other transient allocations are additional. Source object, action log,
protection and implementation identities bind the owner; no verified/observed
disk cache or editable surgical session is populated. Even a complete matching
endpoint would retain read-only authority.

Prefix frames have their own display acknowledgment names, `prefixToken` and
`prefixFieldTokens`. Canonical commands and boundary requests reject these
arguments. A private owner nonce binds the generation to the original source,
action log, protection and implementation; the generation changes when the
computed prefix grows. Only an exact generation permits omission of resident
timeline, scene, catalog and protection descriptors. An exact observed
`flapComponents` content hash additionally permits omission before view copying.
Missing, stale or changed acknowledgments receive complete data. Authority and
progress always travel in full. The client checks the raw receipt before
buffering, then restores resident data and rechecks the complete computed
timeline only when that frame is demanded. These tokens grant no engine or RL
authority. Restored private frame/checkpoint state is still hashed and compared
before its checked identity is reused for display, avoiding a second hash.

The first production GUI qualification used the complete unchanged original
archive and current Python code, without frozen numerical substitution. It
reconstructed exactly three original actions and CPU-submitted frames 0–11 of
action 2, with every state ID matching the preserved baseline. Warm reads made
zero physics calls. All fourteen harness checks passed, including read-only
authority, original 2,148-action count, no canonical admission and unchanged
source/Python bytes. Only the three reconstructed timeline entries were shown.

Prefix initialization took 7.00 seconds, advancing to boundary 2 took 3.70
seconds, and preparing action 2 with its observations took 41.77 seconds. Warm
frames 1→11 covered two simulated seconds in 7.361 wall seconds (**0.272×**),
with a 787.7 ms p95 CPU-submission gap. This run exposed eleven prefetched full
responses being discarded and refetched: 24 completed frame responses for
twelve submissions, including one unadmitted lookahead completed at shutdown.
This measurement is a separate production workload from the frozen-numerics
0.720× experiment above.

A matched GUI run then retained those full read-only prefix responses within
the existing single-slot 8 MiB prefetch limit. Duplicate fetches fell **11→0**;
twelve submitted frames required thirteen completed responses, including one
unadmitted shutdown lookahead. Warm throughput improved **0.272→0.524×**
(1.93×), with warm elapsed time falling from 7.361 to 3.814 seconds. All fourteen
checks passed again, with the same original archive, Python source manifest,
harness, exact twelve state IDs and three preparation steps. Warm reads again
made zero physics calls. The warm CPU-submission gap p95 fell to 413.4 ms;
worker preparation median was 115.4 ms and demanded IPC median 301.2 ms.
Cold action-2 preparation remained 42.17 seconds. This fix closes duplicate
fetches, not the 1× or compositor targets.

A subsequent current-source bridge comparison measured the prefix display
stream itself. It reconstructed the same three original actions once, then
made 48 step-free reads: full and compact sequences in both orders, covering
all twelve original frames twice per mode. Restoring compact data reproduced
the complete full response's view, computed timeline, verification, playback,
branch, position and archive metadata exactly. Median handler time fell from
**191.6 to 67.9 ms** (2.82×); median wire size fell from **1,305,570 to 77,113
bytes**. Source files and loaded archive bytes stayed unchanged, with no
canonical admission or learning. This is an IPC diagnostic, not GUI throughput.
It took 70.38 seconds overall, including 49.80 seconds of cold observation
preparation. Field digest creation adds preparation work; warm reuse must not
be presented as eliminating that cold cost.

The subsequent actual Electron prefix-stream pass CPU-submitted all twelve
original frame identities and passed all fourteen checks. Warm frames 1→11
covered two simulated seconds in **1.892 wall seconds (1.057×)**, up from
0.524× on the previous full-response production path. The wider submitted
frame 0→11 window covered 2.2 simulated seconds in 2.1432 wall seconds (1.027×).
Both windows exclude cold action preparation. Median warm IPC fell to **78.5
ms**, with a 101.4 ms p95, and median wire size fell 94.1% to 76,339 bytes.
Worker preparation median remained 116.4 ms. CPU-submission gaps had a 172.2 ms
median and **258.9 ms p95**, not a compositor/delivery measurement. There were
thirteen completed responses for twelve submissions, with no duplicate fetches
and one unadmitted lookahead.

Cold action-2 preparation took **50.22 seconds**, compared with 42.17 seconds
in the previous individual GUI pass. Prefix initialization took 7.11 seconds
and seeking boundary 2 took 3.82 seconds. These cold costs remain an explicit
blocker for sustained operation. The archive stayed read only at 3/2,148
actions, with exactly three preparation steps and zero warm steps. Retained
frames, including stream metadata, totaled 33,609,379 bytes within 64 MiB;
checkpoints and receipts retained their earlier sizes. The whole Python process
peaked at 756,056,064 resident bytes in this run.

The changed Python display transport has a new source manifest, preserved
throughout the run. The harness also changed its post-playback check to count
actual hydrated UI timeline entries against complete prefix progress, because
compact wire responses omit the timeline. Timers, submitted-frame matching,
pause and the strict three-step monitor were unchanged. The short warm-rate
result does not qualify full-operation playback, cold preparation, microscope
readability or the 50 ms compositor target.

Cold capture profiling subsequently isolated Python JSON iteration as a material
cost. A bounded native-fragment encoder preserves insertion order, escaping,
numeric spelling and raw/compressed caps without allocating a complete large
JSON string first. Fragments have a conservative 16 KiB bound and at most 512
entries; large strings use bounded pieces. Unsupported/custom and circular
values retain the standard encoder path. Nine balanced pairs on a saved
checkpoint measured **122.1→54.8 ms** (2.23×), with identical compressed bytes,
JSON bytes and decoded values. The first scalar-only candidate regressed and
remains preserved as a failed performance experiment.

A frozen `1d032b46` versus current-source three-action probe then matched all
**152** observed action-2 frame records, its canonical prefix endpoint and all
outcome statuses exactly. Cold preparation fell **49.43→40.70 seconds**
(1.21×); total evaluation fell 69.95→61.11 seconds. Both runs prepared only
three saved actions and performed zero physics during reads. These receipts
preserve the smaller end-to-end gain separately from pure serialization speed.

Compression callbacks also repeatedly traversed the retained frame graph to
check its memory cap. The owner now retains an exact graph count, refreshed on
publication and every eviction/rebuild. Proposed publication is still measured
as a complete map, including table capacity and shared references; staged data
uses its existing independent admission. A representative generated 152-frame
ownership graph reduced encoding with these callbacks **201.9→54.2 ms** (3.72×),
with identical compressed/JSON bytes and exact fresh ownership checks. This
microbenchmark used copies of one preserved checkpoint, with zero engine
actions; it is separate from actual capture timing.

The final combined encoder/accounting probe reduced the same action-2 cold
preparation **49.43→19.88 seconds** (2.49× over the frozen source, 2.05× over
the encoder-only version). All 152 observed frame records, the canonical prefix
endpoint and outcome statuses remained exact across all three versions.
Overall evaluation, including 48 balanced full/compact reads, fell
69.95→40.34 seconds. Each source version was measured once end to end; these
are not repeated timing trials. The original archive stayed unchanged, only
three saved preparation actions executed, and display reads performed zero
physics steps. Whole-operation and matched headless targets remain separate.

The final current-production Electron check independently measured the same
action's cold handler **50.22→20.22 seconds** (2.48×). Warm frames 1→11 covered
two simulated seconds in 1.891 wall seconds (**1.058×**), essentially unchanged
from the stream-only pass. All twelve original frame identities were submitted
in order; one prefetched frame 12 remained unadmitted. Warm IPC median/p95 was
81.1/112.9 ms, worker preparation median 115.3 ms, and warm CPU-submission gap
p95 252.9 ms. These exclude cold preparation and are not compositor intervals.
The strict guard allowed three original preparation actions and zero read-time
steps; the twenty checks included the separate post-timing close-view QA.
Whole-Python peak RSS was 788,660,224 bytes; private frame/checkpoint/history
retention remained 33,609,379/432,316/268,522 bytes, with 111,442,521 bytes of
immutable input shared separately. Source archive and loaded Python files
remained unchanged. No numerical, cache-admission or RL authority was relaxed.

The owner retained 33,481,180 bytes of frames, 432,316 bytes of checkpoints and
268,522 bytes of receipts. It shared 111,442,521 bytes of existing immutable
input; peak resident memory for the complete Python process was 854,032,384
bytes. These are one-run observations, not a whole-application memory bound.
The matched prefetch run retained the same private bytes and recorded a
792,887,296-byte whole-Python peak RSS.
The earlier 16 MiB-window attempt failed honestly during action 2 and retained
its earlier committed prefix. The bridge's explicit 64 MiB window is within
the replay class's unchanged hard ceiling.

This qualifies a bounded current-production replay path, not the full primary
or vascular operation, a microscope demonstration, compositor timing, or the
remaining playback targets.

## Headless diagnostics and canonical audit

The latest ten warm display intervals totaled 5,019.4 ms. Aligned trace clocks
attribute mean per-interval time to 257.9 ms IPC, 174.7 ms worker preparation,
49.5 ms render CPU and 19.9 ms combined remaining gaps. The 185 ms IPC median
hides two handler tails of 634 and 457 ms. The trace does not isolate GPU fence
completion or split the small remaining preparation gap into hydration, cloning
and modeled-volume work. Playback's requested wait was already clamped to zero.
The implemented bounded prefetch overlaps this serial chain while preserving
FIFO display admission. The older numerical implementation's IPC alone still
averages longer than the 200 ms source interval; overlap cannot remove that cost.

Controlled backend measurements started from authenticated frozen legacy
endpoint states and executed real fresh `inspect` transitions. At the primary
endpoint with 2,148 prior actions, the median fell from **2,677.35 to 244.33 ms**
(10.96×); at the vascular endpoint, 304.22 to 130.11 ms (2.34×). Complete
transition signatures matched in each comparison. These are diagnostic inspect
workloads, not matched resection/field-management policy throughput. Public
`clone()` intentionally retains detached history; engine-internal transactional
steps avoid recopying committed ancestry. Owned-state hashing retains the same
canonical JSON identity and detects public edits.

The frozen optimized implementation also replayed all **73 vascular actions**
canonically in 92.624 seconds. Every complete action trace record equaled the
original canonical trace, including events, partial reasons and conservation
ledgers. The full primary audit reached its 45-minute wall cap at **885 of 2,148
actions**. Every completed trace row matched exactly, but its endpoint was never
verified and no complete cache admission was published. These frozen audit
receipts predate the later current optional-CUSA/RL/display changes. They cannot
qualify the final current implementation's complete patient replay.

A separate **current-source** prefix probe canonically replayed only the
original first three legacy actions in memory, then prepared action 2 in
isolated observed caches. It executed six preparation step calls (three
canonical, two boundary replay, one observed action). Twelve timed display reads
ran under the published no-step monitor, matched all original frame IDs, and
took **98.7 ms median / 99.2 ms mean / 102.8 ms p95**. Total evaluation was
33.02 seconds, including 10.22 seconds canonical preparation and 18.02 seconds
observed-action preparation. It wrote no duplicate patient workspace or source
file. Its shortened archive is not a full-case admission or GUI qualification.

One further genuine original drilling action from an authenticated current
boundary took **6.17 seconds** without a profiler. A separate cProfile execution
produced the exact canonical receipt and endpoint too. In that instrumented
sample, the action called `touched` 8,170 times, including 7,270 bone predicates
inside contact localization, with 7,555 capsule-cover misses. This identifies repeated contact
queries as an engineering target; profiled inclusive times are not uninstrumented
throughput. The failed first diagnostic compared unlike receipt/history shapes;
its failure remains preserved, followed by the corrected exact-history check.

Two subsequent exact optimizations reuse immutable candidate-grid slabs and a
sorted representation of each occupancy object's immutable cleared-cell set.
The spatial cache retains at most 8 MiB of candidate grid/world-center payload
plus its existing 8 MiB of final covers; it caches no occupancy or feasibility.
Every query still computes its own distances and current material membership.
The cleared-set representation has a separate 8 MiB cap per occupancy object;
small queries and unusual or publicly replaced sets retain their prior lookup.

Three matched fresh original action-2 trials measured **5.899 → 4.511 seconds
median** (1.31×). Complete result, history, snapshot and metrics were identical,
including the canonical endpoint hash. Candidate-grid reuse alone measured
5.173 seconds. This single early drilling action does not qualify the requested
10× matched full workload or sustained candidate-policy throughput. Independent
geometry and ownership probes found no mismatches. A subsequent current-source
prefix check again matched all twelve original observed IDs with zero read-time
steps; its wall times overlap the broad regression run and are not a matched
performance comparison.

Evidence: `backend-baseline.json`, `backend-digest-optimized.json`,
`vascular-canonical-after.json`, `vascular-exact-trace-comparison.json`, and
`primary-canonical-after-incomplete.json` in the ignored evidence directory.

A later stock-engine drill contact search reuses one validated occupancy owner
within that pure search. Every new search validates again after its first
geometric query; effects and microsteps never share this lease. Definition-time
method/kernel/helper identities, code and defaults admit only the finite stock
Python query path. Instance/class/body replacements, custom cache/grid/owners
and engine subclasses retain dynamic `touched` dispatch. The first geometric
query still precedes occupancy validation. An independent review caught a
replaceable-kernel gap in the first draft; the corrected guard and stateful
override regressions passed before the patient comparison.

Three balanced original action-2 pairs measured **4.251→3.985 seconds median**
(6.26% less fresh step time). Two separate profiling trials reduced occupancy
calls from 8,770 to 1,800; all 8,170 geometry/material queries and 7,270 bone
queries remained unchanged. All eight complete outcomes, histories, snapshots
and metrics matched the preserved canonical transition exactly, including
endpoint `sha256:3c60100d51b55b4f1a16534e24c338d7fee685f12253eca972a76dca01585788`.
The batch took 55.50 seconds with a 120-second cap. Each trial used a fresh
stock engine/cache from the same authenticated prior-implementation boundary-2
benchmark seed; this granted no current cache authority. Loading (0.859–0.918 s)
and construction/seed restoration (0.049–0.051 s) were reported separately.
This modest single-action gain does not qualify 10× matched full-workload
throughput. Read-only prefix subclasses use the original path, so this result
does not establish another GUI cold-preparation gain. No policy or optimizer ran.

One later diagnostic used a preserved boundary-1,954 primary checkpoint for
exactly its next original CUSA action. The checkpoint omitted prior receipts,
so all 1,954 were reconstructed from the complete canonical publication with
the stock receipt fields; this projection matched all 42 shared-prefix receipts
from the fresh vascular run and three preserved native receipts. This is an
explicit historical diagnostic seed, with no current cache or planning authority.
The one public step accepted 19 removed cells and exactly matched its complete
canonical record and physical endpoint. The first missing-receipt attempt
stopped before any step and remains preserved.

The corrected diagnostic took 43.720 seconds including setup under its
60-second/1.5 GiB bounds. Its **34.364-second profiled step is not normal
transition throughput**. With 414 microsteps, cumulative occupancy cost was
13.058 seconds; the strict integer-type generator visited 103,809,893 ledger
entries and accounted for 7.583 seconds of self time. Thermal updates took
6.786 seconds and rollback checkpoint validation/copying 6.478 seconds. Of the
latter, 6.325 seconds was flat-type validation; actual deepcopy plus native
list/dict copying totaled 0.146 seconds. Thermal cost was mainly repeated cooling
of the retained bone-cell ledger, rather than dose integration. Geometry took only
0.238 seconds. Thus the early drilling profile does not describe late CUSA
costs; large retained ledgers require separate measurement. Source, protection,
action and start/end identities remained unchanged, with zero policy executions
or optimizer updates.

The subsequent optimization moves only strict integer-list validation into
import-bound C iterators. It preserves `type(cell) is int`, order and
short-circuiting; no validation or fresh tuple-key snapshot is skipped. Exact
built-in removed lists use it in occupancy and rollback checkpoint admission.
Occupancy list subclasses keep the original generator; checkpoint subclasses
keep ordinary deepcopy. All flat-map guards, collision/protection checks and
physical laws remain unchanged. The 50,000-ID pure-predicate fixture measured
1.5364→0.7605 ms median, with strict-type, mutation, error and callback checks;
this isolated predicate result is separate from the physical comparison.

Three alternating fresh before/after pairs of the same late CUSA action measured
**15.4605→13.3691 seconds median** (13.53% less step time; 1.1564×). Every complete
outcome/history/snapshot/metrics payload was byte-identical across all six
independent engines. Each also matched the original full canonical row and
physical endpoint. An original standalone full action-1,955 payload was
unavailable; the original comparison does not claim unavailable metrics JSON.
Setup and export timings are recorded separately per trial. The entire batch
took 176.729 seconds within 180; every child stayed below 60 seconds and peak
RSS was 1,124,581,376 bytes, below 1.5 GiB. The 211-file frozen/current manifests
differ only in `surgical_engine.py` and remained unchanged during timing.
This is one late action, not a 10× full-workload or online-decision qualification.
No policy, optimizer, cache publication or editable admission ran.

## Long-operation history and optional idle cooling

A bounded census exposed a separate full-primary storage blocker. Historical
canonical receipt containers alone, excluding actions and all scalar ownership,
require at least 30,805,752 bytes and exceed the prefix owner's 4 MiB history cap
at projected position 174. This is a static layout calculation, not an observed
current replay stopping position. The first census overcounted shared empty
tuples; its corrected version excludes every empty-list cost conservatively.

The prefix owner now compresses complete receipt bodies and row-local display
projections independently. Full actions still borrow the bounded immutable
input. Checksums bind origin, action log, protection, implementation, ordinal
and canonical/display domain. Only the private execution shell uses interned
status/reason rows for the unchanged collision metric; full receipts remain
available immutably. Public engine history is unchanged. Acknowledged warm
frames decode no receipt/display history. Existing whole-history callbacks
still receive complete immutable receipts on explicit demand, under a declared
per-graph materialization ceiling. Decoded, frozen and thawed graphs may coexist;
that ceiling is not a combined process-memory bound.

Checkpoint, frame, history and endpoint proposals now finish before publication.
A generated allocation-failure regression verifies that a failed frame proposal
cannot evict the previously committed checkpoint. The retained history quota
remains **4 MiB**, including both compressed stores, indexes, digests, metric
interning metadata and containers.

The current storage helpers accepted all **2,148 historical projected receipts**
in a guarded, unadmitted scratch calculation: **3,204,279 bytes**, with **990,025
bytes (23.60%) headroom**. Complete bodies and display rows round-tripped exactly,
including float representations. The calculation took 14.663 seconds, peaked at
69,517,312 bytes RSS, and entered no owner constructor, seek, engine constructor
or physics step. It does not qualify current-generated full-primary receipts,
their transient views, or the actual primary playthrough.

An optional native loop implements the unchanged scalar idle-cooling law on
strictly admitted finite, subthreshold, unpowered cell ledgers. Other inputs use
the existing Python loop. It preserves key order, dictionary identity, signed
zero, separate floating operations and sorted sequential energy accumulation.
Watched dictionaries decline before mutation; all replacement floats are staged
before commit. The local build is restricted to **CPython 3.12/macOS arm64** and
binds its C source, recipe, compiler flags, headers, runtime and binary. Selection
is fixed at import. A missing configuration keeps Python mode; invalid configured
builds or later source/binary/configuration drift raise an error. Verified and
observed/prefix identities include the selected implementation. No runtime
compilation, package installation or new dependency is required.

The ignored pure-helper probe measured 9.194 to 1.753 ms median (5.244×), with
exact full-state bits and checked fallbacks. That is not the integrated gain.
Two alternating matched pairs of the actual original late CUSA action measured
**15.2034 to 13.4290 seconds median** (**11.67% lower latency; 1.132×**), including
live identity guards and symmetric entry/return counters. Each native trial
admitted all 414 cooling intervals. All four complete outcome/history/snapshot/
metrics payloads were byte-identical, and the original full canonical row and
physical endpoint matched. The diagnostic historical seed grants no admission;
an original standalone full action payload remains unavailable. Parent wall was
128.625 seconds (<150), maximum child wall 31.231 seconds (<60), and peak child
RSS 906,493,952 bytes (<1.5 GiB). Setup/export are separate. Two samples per mode
do not establish a full-workload or GUI speedup.

The final guarded surgical/full-case/independent-geometry selection passed
**882 tests, with seven pilot tests skipped, in 149.08 seconds**, including the
explicit optional-native generated checks. Two existing Gymnasium advisories
remain. The focused native selection passed 33 tests; the corrected fallback/
history/cache selection passed 140, with 28 optional-native checks skipped.
Its earlier compact/full-wire assertion failure is preserved; the fix restored
acknowledged metadata before comparison. These qualifications ran no learning;
the two earlier fixture updates remain disclosed in the readiness document.

To build an optional local kernel, choose a fresh output directory:

```sh
PYTHONPATH=src .venv/bin/python -m resectionlab.build_surgical_idle_native --output-dir testcases/outputs/native-idle-local
RESSECTIONLAB_IDLE_THERMAL_BUILD="$PWD/testcases/outputs/native-idle-local/build-receipt.json" ./scripts/open_shared_rehearsal.sh --allow-primary-display
```

This selects the development interpreter's explicit build. Packaged sidecars
and other runtimes need separate qualification. Leave the variable unset for
Python mode. Existing caches and the earlier full vascular GUI receipt do not
qualify this later implementation. The separately repeated qualification below
binds the later source and selected native build. Full-primary playback and the
remaining engineering gates stay open.

## Optional native prefix JSON snapshots

A separate optional C writer preserves the exact compact JSON bytes used by
prefix frame, checkpoint and receipt capture. It admits only exact built-in
trees within depth 64, one million expanded nodes and a 16 MiB ASCII ceiling.
Unsupported inputs retain the legacy encoder. Generic encoding callbacks also
retain their previous behavior; the native snapshot is selected explicitly only
for capture-owned trees. State-ID rehashing is unchanged.

The writer takes its complete immutable snapshot before returning to Python
chunking, compression or growth callbacks. It uses captured stock C string and
finite-float formatting helpers and its own signed-int64 decimal conversion.
This avoids the integer signal checks that blocked the earlier whole-tree stock
encoder prototype. The writer checks pending signals before final admission,
then completes source reads without an interpreter callback. The critical write
neither disables signals nor calls Python. Conservative recursion
headroom and strict runtime/helper identity checks bound this private-ABI path.

The revised ignored writer prototype used the same two independently audited
v3 states: **55.884→11.090 ms** early and **63.086→14.003 ms** late, with exact
raw JSON, float bits, order and compressed bytes. Its twelve actual-state
pipelines, 36 small generated pipelines and pending-signal fixture finished in
5.686 seconds with 238,452,736-byte sampled process-tree RSS (<30 s/1 GiB).
The signal fixture kept 200,000 pre-handler floats intact during a 51.282 ms
write; the handler mutated the source only after the snapshot. This is component
evidence, not a fresh-engine or application throughput measurement.

The production build is restricted to **CPython 3.12.12/macOS arm64**. Selection
is fixed at import through `RESSECTIONLAB_PREFIX_JSON_BUILD`; unset means Python
mode. Invalid configuration or subsequent source/build/binary/runtime drift
fails closed. The prefix seal binds the adapter, recipe and selected identity.
Full checks bind runtime image bytes at owner admission and action publication;
warm reads check loaded helpers and file identity metadata. No planning, RL or
canonical authority is granted. The 48 MiB logical native scratch allowance plus
bounded C stack/metadata is separate from input graphs, compression, retained
storage and process RSS. Allocation-error cleanup was source-reviewed, without
allocator fault injection.

The single explicit build took **0.441 seconds** (0.301 s compiler) and produced
a 70,464-byte binary. The final guarded qualification passed **929 tests in
161.32 seconds**, with two existing Gymnasium advisories. The pilot module was
excluded entirely. The parent selected the native JSON codec; generated child
checks covered both optional builds and Python fallbacks. External wall time was
161.721 seconds (<240), sampled process-tree RSS 1,606,320,128 bytes (<3 GiB), and
all 259 bound source/test files stayed unchanged. An earlier focused run passed
139 checks but hit one test-fixture `E2BIG` before launching a child, caused by
an oversized pytest parameter ID; concise IDs fixed the fixture. Its failure is
preserved. These checks selected no learning path; the earlier two fixture
updates remain disclosed above.

Build into a fresh ignored directory, then select its receipt explicitly:

```sh
PYTHONPATH=src .venv/bin/python -m resectionlab.build_surgical_prefix_json_native --output-dir testcases/outputs/prefix-json-local
RESSECTIONLAB_PREFIX_JSON_BUILD="$PWD/testcases/outputs/prefix-json-local/build-receipt.json" ./scripts/open_shared_rehearsal.sh --allow-primary-display
```

The idle-cooling build variable is independent; set both to select both kernels.
Other runtimes and packaged sidecars need separate qualification. The v4 GUI
receipt below predates this codec; the separate v5 receipt qualifies its selected
saved-replay implementation and measures its application result.

## Complete vascular GUI replay

The production application at `cc868257` completed the original **73-action vascular
branch**, from source through its final saved endpoint, with its existing tool
and effect layers active.
All **1,149 fresh observed tuples** were CPU-submitted in order, including 113
legitimate repeated state hashes at distinct action/frame positions. No fetched
observation was duplicated, omitted or left unadmitted. The application stopped
automatically at action 72/frame 2; the complete reconstructed timeline contained
73 entries. This qualifies the full vascular saved-replay path, not the primary
2,148-action operation or an editable planning session.

A separate post-GUI, zero-step process decoded and independently hashed every
fresh state, checked adjacent ancestry, timestamps, effective activation and
heavy-field tokens, and reproduced every complete historical canonical action
record, including fluid/wound/debris accounting. The endpoint matched
`sha256:af496ffbde3ca2ab71477c9226fe9f846f08171efd308362431414584cd3c87e`.
Historical microframe hashes were unavailable: their original count/order and
all 73 canonical boundaries are checked, while fresh microframe identities are
independently checked against the actual CPU submissions. These are CPU
submissions, not compositor presentation measurements.
The receipt binds the complete Python/build manifest. Later source changes
require fresh cache admission; this result does not authorize their cached replay.

| Full vascular measurement | Result |
| --- | ---: |
| Saved simulated duration | 202.569 s |
| Replay command through final CPU submission, including cold reconstruction | 395.930 s / **0.512×** |
| Same-action CPU intervals, excluding gaps between actions | 153.827 s / **1.317×** |
| Guarded Python sidecar wall, including source opening/setup | 413.564 s |
| Separate post-GUI independent audit | 69.123 s |
| 73 cold bridge executions, cumulative / p95 | 230.108 s / 8.210 s |
| 1,076 warm bridge executions, cumulative / p95 | 99.211 s / 116.065 ms |
| Warm CPU-submission interval, median / p95 | 136.3 / 205.5 ms |
| Peak whole Python resident memory during GUI | 805,994,496 bytes |
| Peak retained checkpoints / observations / receipts | 16,757,408 / 67,038,087 / 926,278 bytes |

The retained limits remained 16 MiB for checkpoints, 64 MiB for observations and
4 MiB for receipts. The 10,235,381-byte immutable source record was borrowed from
its private owner within the separate 128 MiB input ceiling. The independent
audit spool held 215,884,624 compressed bytes and an 845,738-byte manifest, below
their 1 GiB/16 MiB caps. Copy/hash/write time was 0.195 seconds and remained
included in GUI timing. Source anatomy, JavaScript/GPU allocations and transient
allocations are additional to the retained graph counts; the whole-process
Python limit was 3 GiB. No canonical engine session, disk replay cache or frame
admission was created, even after the endpoint matched.

The cold path is the largest measured remaining cost. Its bridge timing includes
physical reconstruction, observed-state capture and view preparation; this run
does not separate those internals. Warm IPC totaled 106.334 seconds (p95 125.805
ms), while 464 mesh preparations totaled 52.418 seconds and can overlap backend
work. These totals must not be added as independent wall intervals. The 448 bone
jobs had median/p95 117.6/139.8 ms. Late vascular actions needed no new surface
meshes, leaving backend/IPC/handoff costs visible without remeshing.

A separate no-step capture diagnostic reused two independently audited states
(early drill action 2/frame 76 and final inspect action 72/frame 0). Ten captures
and 14 compressed-state encodes reproduced the retained blobs byte for byte;
source/build identities and the no-step guard remained intact. Total diagnostic
time was 2.285 seconds with 131,923,968-byte peak RSS. Capture medians were
97.19/109.01 ms, including 56.64/64.26 ms encoding and 30.31/34.46 ms state hashing.
Separate component passes measured JSON formatting plus UTF-8 at 51.22/58.11 ms
versus 4.84/5.93 ms compression. These passes repeat unchanged states; they are
not fresh transitions or independent partitions of a GUI interval. Local
monitoring overhead is included, and the small empty-owner stage does not
qualify a 152-frame eviction tail. No production function changed or replay
speedup resulted. That first probe did not split bound validation, traversal and
native encoding.

A subsequent component diagnostic reused the exact 211-file source version of
those audited states. Its first attempt correctly refused the later engine
identity before encoding; both receipts are preserved. The corrected no-step
probe found 146,850/164,960 scalar admission calls per sampled state. Its local
profiler heavily inflated elapsed time, so instrumented fractions are not
ordinary encoder throughput. Repeated failed container-admission scans accounted
for only 0.185/1.430 instrumented ms and failed the declared materiality gate;
that candidate was stopped.

An ignored scalar-admission prototype then measured three balanced unprofiled
pairs per state. Median encoding fell from 56.652 to 53.368 ms early and from
63.994 to 60.908 ms late. All compressed and raw bytes matched, with identical
fragment counts and maxima; direct fragment-list equivalence was checked on
generated cases. Nineteen generated cases covered Unicode, signed zero,
nonfinite/large numbers, subclasses, cycles and small budgets. The probe took
2.271 seconds, peaked at 121,995,264 bytes RSS and executed zero steps. One early
pair regressed. The roughly 3 ms component gain remains unpromoted, with no
full-capture, current-engine admission or replay speedup claimed.

A separate pure idle-cooling NumPy prototype reused the bound 15,238-cell late
ledger. All 30 paired calls preserved complete floating-point bits, key order
and dictionary identities, including fallback fixtures. It was slower after
validation, conversion and writes: 8.024 to 12.280 ms median. The 2.613-second,
128,286,720-byte-RSS experiment executed no engine constructors or steps and
changed no production source. That candidate was rejected.

A separate ignored C structural-admission prototype then admitted complete
strict built-in JSON trees under a conservative 16 MiB ASCII bound, followed by
stock `json.dumps` and the existing compression format. Three balanced pairs
per unchanged audited state measured **54.614 to 14.594 ms** early and **61.974
to 17.749 ms** late, saving 40.020/44.224 ms. Complete raw compact JSON, decoded
floating bits/key order and compressed bytes matched. The single 5.421-second
run peaked at 235,552,768 bytes RSS, compiled once and performed 12 actual-state
encodes plus 36 separate generated-fixture encodes, with no owner/engine
construction or physics. Both declared component gates (10 ms and 20% lower
median latency) passed. This is a material candidate, not a production change:
mutation between admission and encoding, atomic callback behavior and transient
memory need their own proof. The existing idle kernel/build and all production
sources stayed unchanged. Evidence is `native-json-admission-prototype/`.

Production design found a concrete atomicity blocker: the pinned CPython 3.12
integer-to-decimal path can [check Python signals](https://github.com/python/cpython/blob/v3.12.12/Objects/longobject.c)
during the stock whole-tree
encoder. A signal handler could mutate the admitted tree before encoding ends.
The prototype remains valid for its unchanged private inputs, but that design
cannot yet be used as a general bounded production fast path. Signal checks
have not been disabled or bypassed.

A separate exact-source row-enumeration prototype replaced a repeated global
mesh-row sort with bounded raster enumeration. Complete output-buffer hashes
matched across 19 paired states and a forced fallback. Warm assembly improved
79.405 to 74.202 ms (5.204 ms, 6.55%), below its declared 10 ms and 15% gate.
It was stopped without a production change or retry. The single job took
11.239 seconds with 740,425,728-byte sampled Node RSS, 3,056-byte transient
scratch and unchanged 111,711,761-byte retained worker storage. These are CPU
component measurements, not a GUI speedup. Evidence is
`row-enumeration-prototype/{report,analysis}.json`.

The actual endpoint screenshot shows the read-only 73/73 label and enlarged
target/context. Both tools are withdrawn. The optional operative-field camera
stayed pinned to the early accepted tool, leaving its axial slice outside image
support. This is a demonstrated view limitation; full-sequence microscope
readability and an actual-app demonstration remain open.
The existing equivalent-volume fluid/debris glyphs do not qualify the requested
droplet, pooling, irrigation-stream and aspiration visualization.

Evidence is under `desktop-full-vascular-current-v3/`. Two failed attempts remain
preserved: an inert Electron entry-point launch with zero actions, then a
one-action/three-observation run stopped before action two by immutable-record
serialization and lazy subclass-inventory checks. The corrected harness keeps
strict ancestry and inventory guards. A separate no-step audit of that partial
spool verified its first row/states and correctly refused full-run acceptance.
The harness fixes passed 15 generated Python and 11 Node checks and independent
review before the successful retry; no training command or policy ran.

### Repeated full vascular qualification with compressed history/native cooling

The later implementation completed the same **73 actions and 1,149 observations**
with all 15 harness checks passing. Independent review compared the submitted
tuples to the audited tuples in exact order, retaining all 113 repeated hashes.
All 73 complete historical canonical records and the final endpoint matched.
The separate audit executed zero physics steps. All fresh observation IDs also
match the available prior v3 run; original historical microframe hashes remain
unavailable. The native source, adapter, recipe, build receipt and binary bindings
were rehashed after the run and matched. No planning/cache authority was granted.

| Later full vascular measurement | Result |
| --- | ---: |
| Replay command through automatic stop, including cold reconstruction | 410.825 s / **0.493×** |
| Same-action CPU-submission ratio, excluding inter-action gaps | **1.272×** |
| Guarded Python sidecar wall, including source opening/setup | 430.989 s |
| Separate independent audit | 69.725 s |
| 73 cold bridge executions, cumulative / p95 | 239.140 s / 8.518 s |
| 1,076 warm bridge executions, cumulative / p95 | 100.412 s / 124.305 ms |
| Warm CPU-submission interval, median / p95 | 125.8 / 219.9 ms |
| Peak whole Python resident memory | 789,381,120 bytes |
| Peak retained checkpoints / observations / receipts | 16,757,408 / 67,038,087 / 137,061 bytes |

The observed total wall time was **3.76% longer** than the prior 395.930-second
run. Same-action intervals were also slower. Multiple backend changes and
different host runs prevent attributing that difference to a single component;
this is **not a GUI speedup**. Receipt retention fell 85.20% in this workload,
under the unchanged 4 MiB quota. Other retained quotas and the 3 GiB Python limit
passed. The independent spool again held 215,884,624 compressed bytes, below
1 GiB. Copy/hash/write overhead remains included in playback timing.

The endpoint screenshot again shows 73/73 read only and withdrawn tools. Dense
translucent anatomy and a pinned early-tool axial plane outside image support
remain visible limitations. Static effect glyphs do not establish flowing fluid
effects. Full-sequence operative readability, actual compositor timing and the
full primary replay remain open. This run performed no policy or optimizer work;
the two earlier fixture updates remain separately disclosed.

Evidence is under `desktop-full-vascular-native-history-v4/`, with the explicit
native/prelaunch binding in the sibling
`desktop-full-vascular-native-history-v4-binding.json`. This receipt qualifies
that read-only saved replay implementation, not subsequent source versions.

### Full vascular qualification with native JSON snapshots

The next full run selected both explicit native builds and passed all 15 harness
checks. It executed the 73 original actions once, CPU-submitted all 1,149 audited
tuples in order, and preserved all 113 adjacent repeated state IDs. The separate
zero-step audit matched every complete historical canonical record and the saved
endpoint. Available fresh trajectories also matched both v3 and v4 exactly;
original historical all-microframe IDs remain unavailable. All source, renderer,
C/build/binary/helper-image bindings and the original archive stayed unchanged.
No canonical, planning or RL authority was granted.

A separate local `PY_RETURN` observer recorded **1,369 actual native JSON
admissions, zero fallbacks and zero outside-command returns**. Warm reads encoded
zero snapshots. These counts are encoder calls, not frames, and the observer
retains only numeric counters. Its cost is included. The original global
physics-step guard remains separate. Focused qualification passed **28 tests in
1.023 seconds** (1.359 s external wall, 87,244,800-byte process-tree RSS). The first
run's four failures exposed exit cleanup masking the original drift diagnostic;
both context-manager exits now preserve that error while retaining sticky
failure and unconditional cleanup. Original failure evidence is preserved.

| Native JSON full vascular measurement | Result |
| --- | ---: |
| Play command through automatic stop, including cold reconstruction | 388.511 s / **0.5214×** |
| Same-action CPU-submission intervals | 171.944 s / **1.1781×** |
| Guarded Python sidecar / separate zero-step audit | 409.236 / 78.190 s |
| 73 cold bridge executions, cumulative / p95 | 202.633 s / 6.729 s |
| 1,076 warm bridge executions, cumulative / median / p95 | 113.541 s / 108.405 / 151.681 ms |
| Warm CPU-submission gaps, median / p95 | 145.35 / 238.4 ms |
| Peak whole Python resident memory | 751,730,688 bytes |

Play-command wall time was **5.43% lower** than v4, while same-action intervals
were **7.98% longer**. The renderer and JS benchmark were unchanged, but codec,
seal and monitoring changes plus separate host runs prevent isolating causality.
Cold reconstruction improved in this observation; warm reads did not. Neither
1× cold-inclusive playback nor the delivered-frame target passed. Component
measurements must not be substituted for the full-run result.

Retained checkpoint/frame/history/input peaks remained 16,757,408 / 67,038,087 /
137,061 / 10,235,381 bytes, within the unchanged 16/64/4/128 MiB limits. The
215,884,624-byte spool and 845,738-byte manifest stayed within 1 GiB/16 MiB;
0.201 seconds of spool copy/hash/write is included. Python and audit memory and
the separate 600/180-second limits passed. These counters are separate from
whole Electron/GPU memory.

Actual endpoint pixels show 73/73 read only, disabled close-tool view, a large
purple target with static yellow glyphs and dense translucent context. The
pinned axial plane at −369.9 mm is outside image support and blank. This endpoint
does not establish full-sequence readability, flowing effects or compositor
cadence. Full-primary playback remains open. No policy or optimizer ran in this
replay/audit; the earlier two fixture updates remain separately disclosed.

Evidence is `desktop-full-vascular-native-json-v5/{report,analysis,physics-guard,spool-audit}.json`,
with sibling prelaunch/post-run binding receipts. The codec milestone is
`66fe1b18`, and the reviewed qualification monitor is `2e379cc3`.

A subsequent no-step probe reused the same two audited v3 states under both
current native build selections. Exactly 12 decode/full-digest rounds preserved
every expected state ID; no owner, engine or geometry constructor ran.

| Separate warm-read component median | Early state | Late state |
| --- | ---: | ---: |
| Bounded zlib/JSON decode | 9.726 ms | 11.423 ms |
| Complete production state digest | 30.069 ms | 34.863 ms |
| Separate exact admission probe | 17.958 ms | 18.707 ms |
| Separate sorted JSON/UTF-8/SHA probe | 11.778 ms | 15.420 ms |

The two implementation-check seal pairs together measured 18.871 ms median.
These separate probes are not additive timing partitions or complete warm-bridge
attribution; view/metrics, bridge JSON-budget checks and IPC remain unmeasured.
The single probe took 3.790 seconds with 175,947,776-byte sampled process-tree
RSS (<30 s/1 GiB), and 53,869,398-byte logical payload scratch (<64 MiB).
Source, inputs, runtime, both builds and exact state identities stayed unchanged.
Evidence is `warm-read-decomposition-probe/`. It identifies a digest target for
another bounded prototype; it qualifies no further production optimization.

### Exact canonical snapshot hashing

A separate ignored prototype replaced the complete strict state-digest pipeline
with a bounded sorted ASCII snapshot followed by SHA-256 over every byte. Three
balanced pairs per audited state measured **30.185→7.971 ms** early and
**35.204→11.625 ms** late, saving 22.213/23.579 ms (73.59%/66.98%). Complete sorted
JSON bytes, decoded float bits/key order and the original complete state IDs
matched. The run used twelve actual pipelines, 64 fixture pipelines, 36 direct
admission calls and one pending-signal encode: 75 native entries total. All 19
eligible fixtures were required to admit. During a 19.655 ms sorted write, a
1 ms pending signal mutated the input only after the immutable snapshot existed.

The single compile/run took 5.013 seconds with 331,563,008-byte sampled
process-tree RSS (<30 s/1 GiB). No owner/engine constructor, action, policy or
optimizer ran. These component gains do not establish application throughput.
Evidence is `native-canonical-json-prototype/`.

The subsequent implementation adds a separate `try_encode_canonical` entrypoint
to the optional prefix kernel; insertion-order capture remains separate. A
private prefix helper recomputes the full scene/state/protection digest from
decoded state. It retains the original property for custom engine types,
property or attribute-lookup overrides, altered digest/JSON dependencies and
unsupported native inputs. Static descriptor/module guards preserve fallback
side effects. The public engine property and numerical laws remain unchanged;
implementation-bound caches can still invalidate conservatively.

Canonical ordering uses exact Unicode codepoints and an iterative heapsort of
borrowed key/value pairs. A preallocated arena is at most 16 MiB; the canonical
logical scratch allowance is 64 MiB plus bounded C stack/scalar metadata.
Insertion capture retains its 48 MiB allowance and allocates no pair arena.
Both paths retain depth 64, one million expanded nodes, 16 MiB ASCII, strict
runtime/helper identity and immutable completion before Python callbacks.
Allocation cleanup is source-reviewed, without allocator fault injection.
The revised build schema is `surgical-prefix-json-native.v2`; old build receipts
must not be substituted for its fresh explicit build. Production regression and
the subsequent GUI result have separate receipts.

The single revised build took **0.636 seconds** (0.448 s compiler), produced a
71,072-byte binary and emitted no warnings. The guarded regression selection
passed **952 tests in 182.99 seconds**, with two existing Gymnasium advisories.
The pilot module was excluded entirely. Parent mode selected native canonical
JSON; generated subprocess checks covered both explicit native builds and
fallbacks. External wall was 183.462 seconds (<240), sampled process-tree RSS
1,212,989,440 bytes (<3 GiB), and all 259 bound source/test files stayed unchanged.
No learning path was selected. A separate dual-counter qualification passed
34 generated tests in 1.034 seconds (1.423 s external, 89,358,336-byte tree RSS),
retaining the original physics-step guard and distinguishing canonical hashing
from insertion-order capture.

### Full vascular qualification with canonical hashing

The separate v6 application run at `3febf0da` passed all 15 checks. It prepared
the 73 original saved actions once, submitted all 1,149 observation tuples in
order, and retained the 113 adjacent repeated state IDs. Its independent
zero-step audit matched every complete historical canonical record and the
saved endpoint. All fresh tuples also matched v3, v4 and v5 exactly. Historical
all-microframe IDs remain unavailable. All bound source, renderer, build,
binary, helper-image and original archive bytes stayed unchanged.

The two independent local counters observed **1,369 insertion-order native
admissions and 2,741 canonical native admissions**, with zero fallbacks or
outside-command returns. Each of the 1,076 warm reads performed exactly one
complete canonical native hash and zero insertion-order captures. Both monitors
closed without failure. Counts describe encoder calls, not frames; their cost
is included. No canonical/session/cache, planning or RL authority was granted.

| Canonical native JSON full vascular measurement | Result |
| --- | ---: |
| Play command through automatic stop, including cold reconstruction | 318.613 s / **0.6358×** |
| Same-action CPU-submission intervals | 147.550 s / **1.3729×** |
| Guarded Python sidecar / separate zero-step audit | 337.836 / 69.405 s |
| 73 cold bridge executions, cumulative / p95 | 157.918 s / 5.247 s |
| 1,076 warm bridge executions, cumulative / median / p95 | 79.786 s / 74.592 / 108.108 ms |
| Warm IPC, median / p95 | 81.566 / 117.492 ms |
| Warm CPU-submission gaps, median / p95 | 109.0 / 224.6 ms |
| 464 surface preparations, cumulative / median / p95 | 56.266 s / 122.7 / 156.3 ms |
| Peak whole Python resident memory | 707,166,208 bytes |

Cold-inclusive wall time was **17.99% lower** than v5; warm intervals were
14.19% shorter. The renderer and JS harness stayed unchanged, while the codec,
seals and counter guard changed. Separate uncontrolled host runs and slightly
different initial framing prevent isolated causal attribution. This remains
CPU-submission timing, not compositor delivery. Full cold-inclusive playback
still misses 1×, and the delivered-frame target remains unqualified.

The unchanged checkpoint/frame/history/input quotas passed with peaks of
16,757,408 / 67,038,087 / 137,061 / 10,235,381 bytes. The 215,884,624-byte spool,
845,738-byte manifest and 1,036 distinct compressed blobs stayed within their
separate caps; 0.234 seconds of spool copy/hash/write is included. GUI/audit wall
and Python RSS limits passed. These counters exclude whole Electron/GPU memory.

Actual endpoint pixels show 73/73 read only, withdrawn tools, disabled close-tool
view, a purple target/static yellow glyphs, dense translucent context and a blank
axial plane at −370.3 mm. Coronal and sagittal slices are visible. This endpoint
does not qualify full-sequence operative readability, flowing effects or
compositor cadence. No policy or optimizer ran in this replay/audit; the two
earlier fixture updates remain separately disclosed.

Evidence is `desktop-full-vascular-native-json-canonical-v6/{report,analysis,physics-guard,spool-audit}.json`,
with sibling prelaunch/post-run binding receipts. The analysis SHA-256 is
`28cd4092a360d817d3484fa2e329c8ac0f3fd6f78b2947997ecbfb7a29253178`.

## Gates that remain open

* **Fresh cold-inclusive playback still misses 1×.** The latest vascular
  preparation at `df779989` reached 0.708×, with 1.494× for same-action CPU
  intervals. Its separate zero-step prepared-only reopen reached 1.137× over
  all 1,149 observations, with 73 cache loads and unchanged cache bytes. This is
  filesystem-warm repeat playback, not fresh simulation or training throughput;
  see [prepared-prefix-replay.md](prepared-prefix-replay.md). Prior fresh runs
  reached 0.636×/1.373×, 0.521×/1.178×, 0.493×/1.272× and
  0.512×/1.317×. The short
  current-production prefix sample reached 1.058× warm, even with 4× selected,
  while cold preparation of one 30-second action took 20.22 seconds. The
  separate frozen-numerics transport experiment reached 0.720×. Exact source
  surface preparation and replay reconstruction remain material costs.
* **A 50 ms p95 delivered-frame interval is not established.** A separate
  trusted camera-orbit control delivered 42 Electron frames with a 50.99 ms
  nearest-rank p95 interval. This control includes frame-subscription observer
  overhead and is separate from primary playback timing.
* The full final primary GUI playthrough remains unrun. The complete vascular
  saved replay passed; this does not qualify all tool families, modern CUSA
  laws, full-sequence operative readability or primary-case performance.
* New numerical code requires its own canonical verification and observed-frame
  preparation. Old private caches cannot establish new numerical identity.

## Reproducing the checks

The separate [prepared-observation replay mode](prepared-prefix-replay.md)
persists committed read-only observations for later launches. Its preparation
and repeat-play measurements are separate from the fresh v6 result above.
Cached observations are never new transitions or training throughput.

Build and run desktop regressions:

```sh
pnpm --dir desktop test
pnpm --dir desktop build
```

The earlier October 22 normal-scan validation passed 880 desktop tests. The
later prepared-observation implementation passed **899**: 196 main-process,
479 renderer and 224 viewer tests. Build passed with the existing bundle-size
advisory. The separate prepared-mode qualification and resource limits are in
[prepared-prefix-replay.md](prepared-prefix-replay.md).

The earlier exact-list Python qualification passed **832 tests, with seven pilot tests
skipped**, in 119.96 seconds, with two existing Gymnasium advisories. It includes
surgical/full-case tests, independent geometry checks and the read-only prefix
contracts, bounded encoder equivalence and exact retained-frame accounting.
It also checks stock drill query reuse and dynamic fallback for replaced query
dependencies, plus exact-list C-iterator validation and preserved subclass/error
paths. The pilot opt-in was not enabled.

For a bounded current-production imported-endpoint check:

```sh
PLAYBACK_IMPORT_ONLY=1 \
PLAYBACK_OUTPUT="$PWD/testcases/outputs/rehearsal-import-check" \
RESSECTIONLAB_VERIFIED_CACHE_MAX_DISK_BYTES=8589934592 \
RESSECTIONLAB_OBSERVED_CACHE_MAX_DISK_BYTES=8589934592 \
desktop/node_modules/.bin/electron desktop/electron/benchmark-surgical-playback.cjs \
  --case "$PWD/testcases/outputs/full-case-rehearsal-20261020/final/rehearsal.ressectionlab"
```

The harness requires CPython 3.12 and the published no-step monitoring helper.
Import-only and default playback refuse public physics steps before execution.
Default playback mode needs
genuinely authenticated observed frames already available for the chosen
numerical implementation; an unavailable frame fails the check. Do not treat a
cache miss as permission to run a full patient replay. `PLAYBACK_FIELD_SIZES=1`
adds per-field JSON size diagnostics, and `PLAYBACK_ORBIT=1` adds the separate
delivery observer control. Their overhead must be identified in reports.

For the separate bounded current-production prefix qualification, choose a
fresh output directory and allow time for the three cold action preparations:

```sh
PLAYBACK_PREFIX=1 PLAYBACK_MAX_MS=90000 \
PLAYBACK_OUTPUT="$PWD/testcases/outputs/rehearsal-prefix-check" \
desktop/node_modules/.bin/electron desktop/electron/benchmark-surgical-playback.cjs \
  --case "$PWD/testcases/outputs/full-case-rehearsal-20261020/final/rehearsal.ressectionlab"
```

This mode permits exactly the original actions 0 and 1 while seeking boundary 2,
then action 2 while preparing its first observed frame. It refuses unexpected
or additional step attempts before execution. Subsequent frame reads must be
step-free. It rejects frozen Python/bridge substitution and additional timing
observers. The benchmark pauses at CPU-submitted frame 11 and checks private
retention and absence of canonical admission. It does not run the complete
saved operation or any learning.

Add `PLAYBACK_CLOSE_TOOL=1` to that prefix command for the separate post-timing
close/refocus/restore display check. It waits for settled CPU submission and
completed GPU fences, then writes before/close/restored screenshots. This flag
does not change primary playback timers or permit additional physics actions.

For the separate full vascular qualification, use a fresh ignored directory:

```sh
RESSECTIONLAB_PLAYBACK_RECEIPT_OBSERVER=1 \
VASCULAR_FRAME_FIELD=1 \
PLAYBACK_OUTPUT="$PWD/testcases/outputs/rl-readiness-20261022/rehearsal-vascular-check" \
desktop/node_modules/.bin/electron desktop/electron/benchmark-surgical-vascular.cjs \
  --case "$PWD/testcases/outputs/full-case-rehearsal-20261020/final/rehearsal.ressectionlab"
```

This permits exactly 73 original saved steps, once and in order; warm frame
reads must execute none. It has a 600-second GUI watchdog and 3 GiB Python RSS
ceiling, followed by a separate 180-second no-step audit. Do not run other CPU
benchmarks or broad tests concurrently. It refuses frozen-code substitution,
unexpected commands, resumed steps, altered sources and other timing
observers. The explicit receipt observer records a renderer callback before each
frame result resolves to the app; matching requires its timestamp to precede
the first CPU submission on that same renderer clock. Observer cost is included.
`VASCULAR_FRAME_FIELD=1` performs one ordinary display-only operative
field framing after an inserted tool is accepted; the camera then stays pinned.

Local evidence remains under the ignored directory
`testcases/outputs/rl-readiness-20261022/`:

* `desktop-performance-summary.json`: exact per-frame identities, timings,
  throughput definitions and open targets.
* `desktop-baseline/playback-authenticated/report.json`: original successful
  GUI baseline.
* `desktop-final-playback/report.json`: earlier rolling-index split-layer pass.
* `desktop-indexed-chunks-final/report.json`: final indexed-chunk/field-reuse
  split-layer playback pass; `settled.png` is its observed final app state.
* `desktop-prefetch-qualified/report.json`: later FIFO-prefetch pass, with exact
  submitted tuples distinct from fetched/cancelled lookahead.
* `desktop-incremental-normals-qualified/report.json`: latest cached-bone-normal
  GUI pass; `settled.png` shows its accepted final app state.
* `incremental-normals-benchmark.json`, `incremental-normals-full-tests.log`,
  `incremental-normals-build.log`: exact-source CPU and final desktop checks.
* `prefetch-qualified-full-tests.log`, `prefetch-owner-build.log`: final prefetch
  regression/build receipts, including tuple/IPC and source-owner guards.
* `current-prefix-profile/report.json`: bounded current-source transport probe;
  `current-drilling-profile-v2/report.json`: genuine-action profile.
* `candidate-grid-comparison.json`, `candidate-occupancy-comparison.json`:
  matched fresh drilling comparisons with exact complete transition payloads.
* `candidate-occupancy-review.json`: independent old/new ownership comparisons.
* `current-prefix-geometry-optimized/report.json`: final optimized-source
  functional prefix check, with concurrent-regression timing caveat.
* `candidate-final-no-learning-tests.log`: final numerical regression receipt.
* `pure-contact-original-action-comparison/report.json`: bounded eight-step
  matched fresh original-action comparison with complete payload equality.
* `pure-contact-generated-v2/{report.json,qualification.log}` and
  `pure-contact-final-no-learning-tests.log`: focused dynamic-fallback and full
  guarded numerical qualification, with 816 passed and seven pilots skipped.
* `late-cusa-1954-current-profile-v2/`: one exact late original CUSA step,
  historical diagnostic ancestry binding, complete canonical comparison and
  cProfile costs; the first zero-step missing-receipt failure is preserved in
  `late-cusa-1954-current-profile/`.
* `removed-integer-guard-experiment/report.json`,
  `integer-guard-generated-v2/{report.json,qualification.log}`,
  `integer-guard-final-no-learning-tests.log`, and
  `integer-guard-late-cusa-comparison/report.json`: isolated predicate,
  focused/full guarded regressions and six exact fresh late-action comparisons.
  The first focused-test expectation failure is preserved separately; the
  production patch did not change between focused runs.
* `capture-cost-profile/{report,analysis}.json`: two audited states reused for
  bounded, byte-exact no-step capture component diagnostics.
* `capture-json-finer-profile/` and `capture-json-finer-profile-v2/`: preserved
  source-identity refusal and corrected frozen-source component profiling.
* `capture-json-scalar-prototype/{report,analysis}.json`: ignored exact-byte
  scalar-admission prototype with small, noisy component savings; not promoted.
* `idle-thermal-prototype-experiment/report.json`: exact but slower pure NumPy
  cooling prototype; not promoted.
* `desktop-heavy-field-diagnostic/report.json`: later authenticated field-reuse
  functional/byte diagnostic.
* `desktop-import-current/report.json` and branch PNGs: current-production
  import-only observation.
* `desktop-current-prefix-qualified/{report,analysis}.json`: current-production
  read-only prefix GUI pass, including completed shutdown lookahead accounting.
* `desktop-current-prefix-prefetch-qualified/{report,analysis}.json`: matched
  full-prefix prefetch improvement, with no duplicate fetches and exact state IDs.
* `current-prefix-stream-comparison/report.json`: balanced full/compact bridge
  comparison with exact restored payloads and twelve original frame IDs.
* `desktop-current-prefix-stream-qualified/{report,analysis}.json`: current
  production stream GUI pass, including scoped warm rate, wire sizes and cold
  preparation; `settled.png` is the accepted final app view.
* `prefix-encoder-benchmark-v2/report.json`: bounded native JSON fragments with
  exact compressed bytes; the earlier scalar-only regression remains separate.
* `prefix-frame-accounting-benchmark/report.json`: generated private ownership
  microbenchmark, exact retained counts and unchanged encoding/quota caps.
* `current-prefix-capture-{baseline,optimized,accounting}/report.json` and
  `prefix-capture-accounting-comparison.json`: frozen, encoder-only and final
  three-action capture measurements with all 152 frame records compared.
* `desktop-current-prefix-capture-close-qualified/{report,analysis}.json`:
  functional pass with the initial unsettled screenshot limitation retained.
* `desktop-current-prefix-capture-close-settled/{report,analysis}.json` and
  `before-close-tool.png`, `close-tool.png`, `restored-close-tool.png`: corrected
  actual-app close-view qualification after settled GPU completion.
* `desktop-full-vascular-current-v3/{report,analysis,physics-guard,spool-audit}.json`,
  `audited-canonical.actions.jsonl`, `audited-observations.json` and `settled.png`:
  complete current-production vascular replay and independent post-GUI audit.
* `desktop-full-vascular-current/launch-failure.json`,
  `desktop-full-vascular-current-v2/{report,analysis}.json`, and
  `desktop-full-vascular-current-v2-first-row-audit/`: preserved failed launches
  and the separately qualified partial no-step diagnostic.
* `capture-accounting-final-no-learning-tests.log`, `close-tool-{main,renderer,viewer}-tests.log`
  and `close-tool-build.log`: latest guarded regressions and desktop build.
* `normal-face-scan-benchmark-v2.json`, `normal-face-scan-analysis.json`:
  balanced warmed source CPU comparison, exact complete geometry and scoped
  extraction/assembly/normal timings; first JIT diagnostic retained separately.
* `normal-halo-desktop-full-tests.log`, `normal-halo-build.log`: all 880 desktop
  regressions and the production build after the normal scan change.
* `prefix-stream-full-no-learning-tests.log`, `prefix-stream-{main,renderer,viewer}-tests.log`
  and `prefix-stream-build.log`: latest prefix stream regression/build checks.
* `prefix-full-receipt-{renderer,main}-tests.log`, `prefix-viewer-tests.log` and
  `prefix-full-receipt-build.log`: final desktop regression/build checks.
* `current-primary-prefix-replay/report.json`: retained failed 16 MiB-window
  diagnostic; `current-primary-prefix-replay-64m/report.json`: bounded successful
  backend diagnostic of the explicit bridge window.
* `prefix-full-no-learning-tests.log`: 733 passing Python tests and seven
  skipped pilot tests, including prefix ownership and bridge regressions.
* `source-normals-benchmark.json`, `source-index-final-benchmark.json`,
  `source-chunk-assembly-benchmark.json`: exact-source CPU comparisons.
* `indexed-chunks-full-tests.log`, `indexed-chunks-build.log`: final indexed
  chunk regression/build receipts, including memory and transfer behavior.
* `desktop-protocol-full-tests.log`, `desktop-protocol-build.log`: final desktop
  validation, including field-token hydration.

Two earlier failed diagnostic passes are retained separately. Their monitoring guards
prevented physics after a cache-path error and after disposable observed cache
eviction by tests. The tests now isolate cache directories. One missing legacy
action cache was regenerated through its original public engine action from an
authenticated canonical boundary; no full patient replay was used for the GUI
measurements above.

## Fresh declared-skill execution after replay persistence

One generated 12-skill profile identified 944 optional native cooling identity
checks even though the script never drills and its temperature/power maps stay
empty. The checks consumed 432 ms cumulative within 2.308 seconds of profiled
execution. This includes profiler overhead; overlapping costs are not additive.
The Python path now recognizes only an exact empty thermal loop after preserving
its scalar calculations. It reads no dose/cooling fields and performs no kernel
call. Actual native calls and explicit identity reads retain all live guards.
Consequently later native drift is detected on actual use rather than on an
empty no-op; invalid configured builds still fail at import.

A separate bounded three-seed readiness run constructs all 15 declared nominal
skill options from each fresh observation before every prescribed decision.
The same menu and IDs persist through the six-skill snapshot-resumed tail.
Whole 12-request episodes took **0.955–1.102 seconds (10.89–12.57 requests/s)**,
including setup, observations, all options, primitive execution and snapshot
bookkeeping. Whole-decision p95 was **142–165 ms**. All final native/RL snapshots,
complete public skill receipts, cleanup and conservation match the preserved
native baseline exactly. This is a short generated task, with no actor or policy,
and establishes neither sustained patient 10 Hz nor a matched 10× improvement.
See [the readiness contract and per-seed measurements](rl-readiness.md).

Evidence is `readiness-script-hotpath-profile-v1/` and `skill-options-cli-v2/`
under the existing ignored output root. The former preserves an explicit
correction of its copied launcher's zero-action label to 15 generated primitives.
The first CLI attempt preserves a reset-cap failure: restore performs extra
resets, so its diagnostic cap was corrected from eight to eleven without source
changes. The completed job took 9.825 seconds externally with 90.6 MB sampled
tree RSS, under 30 seconds/1 GiB; it recorded zero policy/optimizer/patient work.
Earlier two fixture optimizer updates remain disclosed at the top of this file.

The new Python implementation invalidates previous prepared-prefix packages by
their existing full-source fingerprint. The v7/v8 GUI pair remains evidence for
its recorded `df779989` source; it is not a GUI qualification of this later code.
Final surgical/full-case/geometry regressions passed 1,081 tests in 181.42 seconds,
with the pilot module entirely excluded and two existing Gymnasium advisories.
External wall was 181.853 seconds and peak sampled tree RSS 1,085,046,784 bytes,
within 240 seconds/3 GiB. No desktop source changed in this milestone.

## Operative framing within source imaging

The blank axial pane in v8 was pinned by its explicit framing command during
approach, at vascular action 1/frame 2, state `3ab9aea7…`. The recorded drill tip
was at Z = −369.9433 mm; the original acquired MRI ends at −374.25 mm. Its
220 × 220 × 181 grid and affine therefore put this valid recorded approach tip
**4.3067 mm outside the scan**. This is not a missing image slice or a modified
tool pose. Existing audited compressed bytes and original array headers confirm
the diagnosis; both original archives were rehashed unchanged.

“Frame operative field” now considers inserted tools inside the acquired voxel
grid, then the existing annotation/context center when it belongs to the same
primary source. It uses the inverse RAS affine, including LPS and oblique grids,
rather than an enclosing world-axis box. It does not clamp a recorded pose,
invent an anatomical point or follow automatically. The App updates the active
image cursor; a selected alternate source cannot inherit the primary annotation.
Feedback says annotation rather than claiming a tumor target where only broad
support anatomy exists.

All 481 renderer tests passed in 6.364 seconds; external wall was 6.558 seconds
and sampled tree RSS 805,830,656 bytes, below 90 seconds/1.5 GiB. Type checking
and production build passed in 1.781 seconds externally, with the existing bundle
size advisory. Evidence is `operative-field-source-containment-v1.json` and
`renderer-normals-{renderer,build}-final-framing-v1.{json,log}`. Updated actual-app
pixels and the complete visible-interaction sequence remain unverified.

### Rejected narrower normal invalidation

A separate renderer candidate compared changed triangle ranges within replaced
chunks. It preserved complete canonical position/index/normal buffers and reduced
dirty vertices from 5,754 to 14 in the source-bone delete/undo fixture. Its complete
update-plus-assembly median nevertheless worsened from **103.452 to 108.846 ms**
in six balanced warm pairs against frozen `0b7d38d9`; comparison work outweighed
the saved reduction. The candidate and its dependent test were removed from
production, with exact source and receipts preserved under
`changed-triangle-normals-v1/`. The job stayed within 60 seconds/1 GiB and made
zero simulator, GUI, policy or optimizer calls. A smaller dirty count alone is
not a performance improvement. Complete index/vertex export remains the next
demonstrated mesh bottleneck.

## Stable source IDs for raw bone updates

Incremental, unsmoothed bone snapshots can now retain their worker-owned source
vertex IDs. Current triangles keep the exact raster order and reference the same
position and normal bits, while export copies contiguous rows instead of
compacting and remapping every corner. The initial normal admission, smoothed
meshes and non-admitted caches retain the canonical path. Complete transferable
snapshots are capped at 64 MiB; the existing picking-input and 128 MiB resident
budgets still apply. Historical vertex slots are never recycled. If their
high-water storage reaches the cap, export falls back to canonical compaction.

Each chunk retains its actual active bounds, charged to the resident budget and
discarded first under pressure. Active bounds govern culling, transparent-object
sorting and picking rejection. Explicit camera fitting visits only referenced
vertices, once each, so old slots cannot expand the view. Full GPU uploads remain.

Six balanced source-bone delete/undo pairs against frozen `9355bd15` reduced
median update plus export from **103.135 to 43.709 ms (2.360×)**. Export medians
were 88.701 versus 29.032 ms; every pair improved. Complete indexed corner
position/normal bits, triangle order and active bounds matched. These checks ran
outside the timed scope. Initial construction was slightly slower, 3.264 versus
3.366 seconds. Peak output was 66,282,144 bytes and retained cache storage
111,755,537 bytes. External wall was 11.882 seconds and sampled tree RSS
635,797,504 bytes, below 60 seconds/1 GiB. This component result does not establish
application FPS, compositor timing, fresh replay speed or the matched 10× gate.

Final desktop checks passed **909 tests**: 481 renderer, 232 viewer and 196 main
process tests. Type checking and production build passed with the existing bundle
size advisory. All jobs were serialized and within their external limits. Evidence
is `stable-index-export-component-v1/` and
`stable-index-export-{renderer,viewer,main,build}-final-v1.{json,log}` under the
ignored output root. Independent source and component-evidence review found no
material defect. A new actual-app full vascular measurement is still required;
the previous v7/v8 results describe earlier source and builds.

### Full vascular application qualification on `45c88ec8`

One new actual Electron run started with an absent prepared cache and executed
all 73 saved vascular actions once. All **1,149 ordered observation tuples**,
including 113 adjacent repeated state IDs, match the available v3–v8 trajectories.
The separate no-step audit matched all 73 complete historical canonical action
records and the saved endpoint. All 16 harness gates passed. Post-run checks and
independent review found all 550 bound source, build, script, runtime, native and
original files unchanged. No planning authority, policy or optimizer was used.

| Observed application measure | Earlier fresh v7 | Fresh v9 |
| --- | ---: | ---: |
| Play through automatic stop, including reconstruction | 286.184 s | 291.779 s |
| Simulated time / full wall time | 0.708× | 0.694× |
| Warm same-action submitted intervals | 135.569 s | 119.558 s |
| Simulated time / warm intervals | 1.494× | 1.694× |
| Worker preparation, 464 jobs | 51.480 s | 29.349 s |
| Warm CPU-submission gap p95 | 198.7 ms | 159.9 ms |

All 448 bone jobs actually used stable IDs, with 28.880 seconds preparation,
11.986 seconds assembly including 5.150 seconds normal work, and at most
122,924,273 retained worker bytes. These nested costs must not be added together.
Meanwhile action-start bridge work increased from 138.648 to 158.745 seconds,
and warm bridge median increased from 70.81 to 77.82 ms. Total playback was
**1.95% slower**, despite the worker and warm-interval improvements. These are
separate single-host runs with different source, built assets and explicit
framing. They do not isolate a causal full-application speedup. The full-run 1×
and 50 ms displayed-frame/compositor targets remain open.

The actual endpoint screenshot now contains source MRI data in all three panes:
axial −428.7 mm, coronal 8.0 mm and sagittal −15.9 mm. Feedback correctly says
“Framed supplied annotation.” This confirms the source-contained framing repair.
The 3D view still has dense translucent context, purple annotation and static
yellow glyphs; a single endpoint does not qualify the complete visible sequence,
flowing effects or microscope readability. Full-primary playback remains open.

The guarded Python session took 311.988 seconds with 697,679,872-byte peak RSS;
the subsequent audit took 77.197 seconds with 560,807,936-byte peak RSS, within
600/180 seconds and their 3 GiB caps. It published 73 private prepared packages
with zero loads/misses; this run made no prepared-only throughput claim.
Evidence is `desktop-full-vascular-stable-export-v9/`, its pre/post bindings and
`analysis-v2.json`. The first metadata analysis accidentally filtered `Bone`
instead of the recorded lowercase `bone`; its incorrect zero name-count, source
and explicit correction remain preserved. Both analyses bind identical raw
evidence, and the corrected count is 448. No extra replay was performed.

The same recorded approach tip also exposed a related “Close tool view” issue:
that control previously moved the linked cursor beyond the acquired image. It
now frames the exact accepted 3D tip while retaining the previous slice position
when no source slice exists there, with a visible explanation. Refocusing an
inside-grid tip and restoring the previous view retain their existing behavior.
Both framing commands share the same inverse-RAS containment check. All 482
renderer tests and the type check/build passed; the new regression includes the
actual source affine and approach pose. Its first test attempt omitted a rerender
after changing fixture props; only that setup was corrected and its failed
receipt is preserved. A targeted actual-app control check is pending.

That targeted check subsequently passed all 16 gates on `d35cd2df`. It reopened
only the first two audited v9 packages, with **zero public physics steps**, no
misses, publication or fallback, and unchanged source/runtime/original/cache
bytes. At action 1/frame 2, the accepted drill tip remained outside the MRI while
all three linked slice positions stayed −428.7 / 8.0 / −15.9 mm through close-up
and restore. Actual screenshots show the drill, coverage explanation, visible
MRI panes and restored anatomy view. Exact camera coordinates are inferred from
the bound framing implementation and accepted tip; live camera telemetry was
not recorded. The Python session took 23.238 seconds with 713,687,040-byte peak
RSS, below 90 seconds/3 GiB. Independent byte and pixel review cleared the check.
Evidence is `close-view-source-gui-v1/`; no full replay, FPS or compositor claim
comes from this short control test.

## Native removed-list predicate experiment

The current map-based predicate still scans the entire exact built-in removed
list at every occupancy and rollback query. An ignored prototype uses a bounded
native exact-list/exact-integer scan, holding the GIL without coercion, mutation,
result caching or tuple fusion. Unsupported values retain the legacy predicate.
On the existing 50,162-cell late-action ledger, six balanced warm component pairs
reduced predicate plus unchanged tuple copy from 0.858 to 0.445 ms, including
the complete live identity check (0.312 ms alone). Seventeen edge cases, six
in-place mutations and five lifecycle refusals passed. The build and measurement
took 0.648/2.224 seconds externally, with 79.0/460.6 MB sampled tree RSS.

A separate **two-pair AB/BA comparison** executed exactly four original CUSA
action-1955 steps from the same explicitly historical boundary-1954 seed. Only
two frozen predicate expressions differed. Median fresh-step time fell from
**11.605 to 10.728 seconds (1.082×, 7.56% lower latency)**; both pairs improved.
Each candidate made 2,484 actual native predicate admissions with zero fallback,
including 0.961/1.079 seconds of live guard work in the step clock. Whole-child
median wall fell only from 25.690 to 25.009 seconds (1.027×); setup, export and
validation remain material. All four complete outcome/history/snapshot/metrics
payloads match the preserved native diagnostic bytes, and each full canonical
row, conservation result and physical endpoint matches the original publication.
The standalone original full payload is unavailable and is not claimed.

External batch wall was 108.623 seconds and peak sampled process-tree RSS
1,156,530,176 bytes, within 180 seconds/2 GiB; each child stayed below 60 seconds
and 1.5 GiB. No GUI, policy, optimizer, cache publication or canonical/current-prefix
admission occurred. This historical diagnostic ancestry grants no replay or
learning authority. Two samples per variant establish neither sustained
throughput nor the full-workload 10× gate. Independent source, byte and evidence
review supports careful integration. Evidence is
`native-removed-predicate-prototype/` and
`native-removed-one-action-comparison-v1/`; subsequent production checks follow.

### Production admission and late-action frame capture

The existing optional idle-native kernel now exposes the exact integer-list
predicate. Engine admission starts at **32,768 removed cells**: a separate
balanced threshold probe found that live-guard overhead outweighed the saving
for 1,024, 4,096 and 16,384 cells. Smaller ledgers never enter the optional
predicate API. The native walk has a 1,048,576-item ceiling and returns `None`
for unsupported values, preserving the original Python predicate. Tuple-based
occupancy invalidation, rollback copies, alias ownership and physics are unchanged.

Admission checks both the actual caller builtin mapping and module globals.
Independent review found that identity comparisons alone could trust a
replacement installed before import; literal type anchors and recognized C
function/type provenance now reject those captures without invoking them.
Focused tests cover pre/post-import result and exception dispatch, in-place
mutation, unusual containers/integers, and native entrypoint/cap drift. The new
entry and cap are included in the existing live build checks and full/light
implementation seals. This changes the selected native binary and invalidates
older prepared packages; it introduces no automatic build or cache exception.

The final focused selection passed **232 tests, skipped two inapplicable
builtin-alias parameter rows, in 52.74 seconds**. The external guard recorded
53.140 seconds and 200,097,792-byte sampled process-tree RSS, below 90 seconds
and 1.5 GiB. Independent static review cleared the corrected admission.

One production-engine action-1955 diagnostic then included the actual
`_PrefixEngine`/`_FrameStage` five-Hz capture and production retention methods.
It executed exactly one original action from the explicitly historical
boundary-1954 seed. All **21 complete captured states** independently rehashed
to their recorded IDs, with **10,734,255 retained bytes** including the owning
map, plus 73 bytes of stream metadata, within the unchanged 64 MiB frame limit.
Every state also passed the unchanged 64 MiB decoded-JSON limit. No replay owner,
cache publication or planning/learning authority was created.

The action and capture took **11.712 seconds**; the complete outcome, full
history, native snapshot and metrics payload matched the preserved diagnostic
bytes, and the full canonical row, conservation and endpoint matched the
original publication. All 2,484 predicate calls admitted native work, with zero
fallback; all 414 idle calls also admitted native work. The external run took
30.263 seconds with 1,045,053,440-byte sampled tree RSS, below 60 seconds and
1.5 GiB. This is one late-action capacity check, not a full-primary replay or a
matched timing comparison with the earlier no-capture trials. Evidence is
`native-integer-production-late-v1/` and
`native-integer-{integer-focused-v2,late-production-v1}.{json,log}`.

The complete surgical/full-case/shared-guard/geometry Python selection then
passed **1,152 tests, skipped the same two inapplicable alias rows, in 187.51
seconds**, with two existing Gymnasium space advisories. The whole pilot module
was excluded. External wall was 187.937 seconds and sampled process-tree RSS
1,483,866,112 bytes, below 240 seconds and 3 GiB. Evidence is
`native-integer-python-full-v1.{json,log}`. Subsequent full vascular application
checks with the new implementation/native identity follow below.

### V10 clock-association failure and observer repair

The fresh v10 application run on `ee62a5b9` reached the exact saved endpoint and
independently audited all 73 complete canonical rows and 1,149 observed states.
It published 73 prepared packages, with no loads, misses, forbidden steps or
authority promotion. All 552 bound files remained unchanged during the run.
Nevertheless, **the original GUI qualification remains failed/inconclusive**:
two submission gates rejected 101 receipt associations.

Independent metadata analysis found all 1,149 raw renderer, completed-IPC and
audited tuples in the same order, without missing entries or duplicates. The
matcher estimated main-minus-renderer clock offset from a main sample taken
before an asynchronous renderer sample. That lower bound produced conservative
false negatives of 0.006–14.168 ms; a later bound differed by 18.975 ms. No
tolerance or retrospective pass was applied. The three rate fields derived
from those incomplete associations remain `null` and unavailable.

The recorded main-process wall was 296.874 seconds for 202.569 simulated seconds
(0.682×), which still misses the fresh 1× target. The Python session/audit took
318.742/76.080 seconds with 713,375,744/568,410,112-byte peak RSS, within their
600/180-second and 3 GiB caps. Endpoint pixels retain all three source MRI panes,
but dense translucent context and glyphs still leave operative readability open.
Raw evidence, independent clock diagnosis and the explicit failed summary remain
under `desktop-full-vascular-integer-native-v10/`.

The repaired harness uses an explicit benchmark-only preload callback. The
callback records `performance.now()` in the renderer before the invoke result
resolves onward to the app. Unique completed-IPC, renderer-receipt and CPU tuples
must agree, and receipt time must be no later than first CPU submission. Missing,
duplicate, backward or late proofs fail. Normal preload invocation retains its
original promise when the startup flag is absent. This uses the callback bridge
described in the [Electron contextBridge documentation](https://www.electronjs.org/docs/latest/api/context-bridge).

All **230 Electron main tests** passed in 1.166 seconds; external wall was
2.015 seconds with 695,156,736-byte sampled process-tree RSS, below 90 seconds
and 1.5 GiB. Independent static review cleared observer ordering, identity,
lifecycle and fallback behavior. Receipt:
`native-integer-main-receipt-v1.{json,log}`. The subsequent fresh v11 qualification
with the corrected observer follows; v10 is preserved unchanged.

### Fresh vascular qualification with same-clock receipt proof

One fresh-cache v11 run on `3d4d73d7` passed **all 17 gates**, including the new
receipt proof. It reconstructed exactly 73 original saved actions, published 73
private packages and loaded none. All **1,149 unique IPC/receipt/renderer tuples**
matched the separate audited observations in order, including 113 adjacent
repeated state IDs. Every receipt strictly preceded its first raw CPU submission
on the same renderer clock: minimum 3.3 ms, median 23.8 ms and p95 120 ms. The
full 73 canonical records and saved endpoint match; audit and warm reads made
zero public steps. No planning or learning authority was granted.

| V11 application measurement | Recorded result |
| --- | ---: |
| Fresh play through automatic stop | 286.515 s |
| Simulated time / full wall time | 0.707× |
| Warm same-action submitted intervals | 116.581 s / 1.738× |
| Warm CPU-submission gap p95 | 152.2 ms |
| Action-start bridge execution, cumulative | 156.986 s |
| Warm bridge execution, median / p95 | 77.40 / 96.70 ms |
| Worker preparation, 464 jobs | 28.623 s |

All 448 bone jobs used the bounded stable-ID export; peak retained worker
storage remained 122,924,273 bytes. These nested/overlapping component costs
must not be added. The full wall time was 1.8% lower than the separate v9 run,
but source/native/harness and observer differences prevent a causal speedup
claim. Fresh 1×, delivered-frame 50 ms, full-primary playback, matched headless
10× and sustained patient/actor 10 Hz remain open.

The Python session/audit took 306.030/76.533 seconds with
790,609,920/567,836,672-byte peak RSS, within 600/180 seconds and 3 GiB. All **553
bound files** stayed unchanged. The spool retained 215,884,624 bytes and 1,036
unique compressed blobs; the fresh cache held 234,497,551 bytes in 73 packages.
Independent byte, ordered-tuple, same-clock, resource and actual-pixel review
found no material defect. The actual endpoint keeps all three MRI panes visible
at −428.7 / 8.0 / −15.9 mm, with read-only 73/73 feedback. Dense translucent 3D
context and static glyphs still leave full-sequence readability and flowing
effects unqualified. Evidence is `desktop-full-vascular-renderer-receipts-v11/`,
its sibling pre/post bindings and `analysis.json`; no RL ran in these checks.

### Recorded field-transfer display and current vascular qualification

`6cee0ff2` adds [bounded historical field-transfer records and static
glyphs](recorded-field-transfers.md). The first v12 GUI attempt stopped at its
first observation because compact prefetch had omitted immutable scene context.
It remains failed and preserved. `282525c3` repairs wire validation using the
same owner's request-time timeline token and resident scene without hydrating
future fields or changing stream acknowledgments. No Python or physical-law
change was needed for that repair.

One fresh v13 run then passed **all 18 transport/authority/audit checks**: 73
fresh original actions, 73 private cache publications, no loads/misses and 1,149
unique exact IPC/renderer-receipt/submission/audited tuples. All 73 full historical
canonical rows and the saved endpoint match. Available v3–v11 observed
trajectories also match; original historical all-microframe IDs remain
unavailable. Warm reads and the separate audit made no public steps. All **556
bound source/build/script/native/runtime/original files** stayed unchanged.

The 1,149 intervals retain 1,456 sampled operations: 473 wound-fluid releases,
468 mixed-fluid neighbor transfers, 13 mixed-fluid escapes, 244 irrigation
deposits and 258 mixed-fluid uptake writes. One interval is marked truncated;
maximum storage was 256 operations / 49,148 encoded bytes. All intervals had
metadata, including 1,064 empty intervals. No debris operations occurred in
this patient trace; generated tests cover debris transport and uptake.
These counts describe sampled writes, not particle mass or separately tracked
blood species. Complete field and vascular ledgers remain authoritative.

| V13 application measurement | Recorded result |
| --- | ---: |
| Fresh play through automatic stop | 297.107 s / 0.682× |
| Warm same-action CPU-submission intervals | 121.414 s / 1.668× |
| Warm CPU-submission gap p95 | 158.4 ms |
| Action-start bridge execution, cumulative / p95 | 162.309 s / 5.490 s |
| Warm bridge / IPC p95 | 105.858 / 115.597 ms |
| Whole guarded Python session / separate audit | 317.472 / 76.892 s |
| Python session / audit peak RSS | 750,649,344 / 568,803,328 bytes |

These are CPU-submission measurements, not compositor delivery. Relative to
the separate v11 run, full wall time was 3.70% higher; source, harness, display
work, screenshot overhead and host timing differ, so this is not a controlled
estimate of recorder cost or a speedup. All 448 bone worker jobs still used
bounded stable-ID export. State spool bytes remain 215,884,624; metadata uses
1,670,398 bytes, within the unchanged 1 GiB / 16 MiB limits. The new cache holds
235,158,950 bytes in 73 packages. Peak checkpoint/frame/history storage remains
within 16 MiB / 64 MiB / 4 MiB; full input remains within 128 MiB.

The intermediate screenshot has the same observed tuple, state, interval and
two submitted local glyph instances before/after capture. Root and independent
review inspected its actual pixels and the endpoint: all three MRI panes are
visible, but dense purple/pink anatomy and yellow/gray columns obscure the
individual small transfer glyphs at this framing. The transfer panel is below
the captured fold. The capture establishes bounded, source-bound display
integration, not recognizable blood/flow animation or operative readability.
Those gates, full-primary playback, fresh 1×, delivered-frame 50 ms, matched
headless 10× and sustained patient decisions remain open.

Generated checks passed 1,173 Python tests with two intentional alias skips and
two existing Gymnasium advisories, excluding the entire pilot module. Focused
recording/cache checks passed 166; 722 renderer/viewer and 231 Electron tests
and the production build passed. Full Python external wall/RSS were
200.060 seconds / 1,612,644,352 bytes, below 240 seconds / 3 GiB. Independent
static review checked the rounded-clock, provenance, screenshot-race and compact
wire repairs. New GUI/audit/analysis checks ran no policy or optimizer. The
overall task's two earlier fixture updates remain disclosed above.

Evidence is under `testcases/outputs/rl-readiness-20261022/`: the v13 directory,
its sibling pre/post bindings, `analysis.json`, pixel reviews, static review and
`recorded-flow-*` regression receipts. Metadata analysis repeated no state
decodes or physical steps (0.558 s / 88,293,376-byte RSS). The v12 failure remains
separate and unchanged. No full visual or RL-readiness claim follows from this
engineering milestone.

### Pinned local operative cutaway

`f969ee9a` extends **Close tool view** with an optional local anatomy window.
It pins a bounded world-space box and a view-facing plane to the exact accepted
tip. Orbiting or receiving another replay state does not move that window;
**Refocus accepted tool** explicitly chooses the new tip. Turning the window
off restores the original clipping, and **Restore previous view** restores the
saved camera, appearance and linked cursor. Complete instrument geometry stays
outside clipping. Historical field points, cut lines/faces and transfer glyphs
follow 3D clipping; source MRI images remain available in the linked panes.

The prepared-only `local-cutaway-gui-v2/` probe passed 17 controls/integrity
checks at vascular action49/frame1, with 50 authenticated package loads, zero
steps, misses or publications, in 40.701 seconds / 798,982,144-byte Python RSS.
All source/cache bindings stayed unchanged. Cutaway on/off/on and full restore
used ordinary DOM controls; on/on and before/restored PNGs are byte-identical.
Root and independent actual-pixel review found the local metal working end,
pink vessel estimate and nearby red/blue markers distinguishable with the
window enabled. The vessel remains visibly faceted; the tool/local cluster is
poorly visible in the cutaway-off image, and the flow legend stays below the
fold. This is one static close-view improvement, not an animation or all-tool
recognizability result. The earlier v1 harness timing failure is preserved:
repeated slider events preceded React's accepted-state commit; no physics or
cache mutation occurred. The corrected harness waits for the exact panel state
and settled timeline before the next request.

All 727 renderer/viewer tests and the production build passed. These frontend
changes remain unchanged through the following Python-only optimization.

### Conservative prefix JSON budget check and historical v14 qualification

Current-source profiling identified the streaming display-size check as a
substantial retained-read cost. `8b4964b7` adds a conservative ASCII JSON size
proof for exact builtin graphs, enabled only for prefix results. A successful
proof establishes that the existing byte limit fits without a second serialized
string. Uncertain, oversized, cyclic, deep, custom or malformed values retain
the original streaming encoder and its errors. Custom encoder methods/defaults,
scalar hooks and constrained recursion also retain that path. No byte, retained
memory, physics, identity or authority limit is relaxed. Full/light seals hash
all package Python files: v13 packages are historical after this change, and
v14 started with a new absent cache under ordinary admission.

The focused prefix/cache/flow/native and budget selection passed 252 tests;
the final helper/integration selection passed 65, including the additional
builtin-bool regression. These selections overlap and are not additive. External
wall/RSS were 53.740 seconds / 193,347,584 bytes and 2.810 seconds /
187,219,968 bytes, below 120 seconds / 3 GiB. No pilot module was selected.
The earlier 1,173-test full run belongs to the recorded-transfer milestone;
it was not repeated for this transport-only change. Independent static review
identified and checked fixes for mutable encoder defaults, finite-value checking
and builtin type bindings before qualification.

Fresh v14 passed all 18 application/transport/audit checks: 73 original actions,
73 fresh prepared publications, zero loads/misses and 1,149 exact ordered
observations. All full canonical records, endpoint, prior observed trajectories
and all v13 transfer blocks match. Warm reads and the separate audit made zero
public steps. All **557 bound files** remained unchanged.

| V14 application measurement | Recorded result |
| --- | ---: |
| Fresh play through automatic stop | 293.698 s / 0.690× |
| Warm same-action CPU-submission intervals | 119.119 s / 1.701× |
| Warm CPU-submission gap p95 | 158.1 ms |
| Warm bridge / IPC p95 | 103.953 / 112.185 ms |
| Whole guarded Python session / separate audit | 314.336 / 76.974 s |
| Python session / audit peak RSS | 741,851,136 / 569,131,008 bytes |

The full wall time is 1.15% below the separate v13 run; this alone does not
establish a causal application speedup. The harness matches, while source/dist
and host timing differ. The same 16/64/4 MiB retained limits, 128 MiB input limit,
1 GiB spool, 16 MiB manifest and 512 MiB cache caps hold. Cache size remains
235,158,950 bytes / 73 packages. All 448 bone jobs use bounded stable-ID export.

The matched prepared-only handler diagnostic used action49/frame1, one excluded
full warmup, 12 acknowledged hot reads and one separate profiled read. Complete
view/metrics/ordered-manifest/flow hashes match before/after; each run also
requires complete detached-response equality after only documented transport
omissions. Across versions, implementation identities and owner tokens differ.
No steps, publications, cache misses or binding changes occurred.

| Matched diagnostic | Before | After |
| --- | ---: | ---: |
| Median hot handler | 81.935 ms | 75.726 ms |
| Maximum of 12 hot reads | 88.986 ms | 80.592 ms |
| Median final protocol JSON encoding | 2.969 ms | 2.996 ms |
| Separate profiled handler | 157.431 ms | 115.345 ms |
| Budget check, profiled inclusive | 56.409 ms | 13.949 ms |

The unprofiled median is 7.58% lower on this bounded repeated-read workload,
not a production p95, compositor, fresh-transition or whole-operation guarantee.
Profiler overhead is excluded from those latency samples; inclusive component
times overlap. The actual shortcut ran once in the profiled result check.
Normal identity/source checks remain the largest profiled group (47.983 ms);
view construction still spends 10.206 ms building the scene descriptor that a
compact response discards. These are measured remaining costs, not permission
to weaken identity checks.

Evidence lives under `testcases/outputs/rl-readiness-20261022/`: the v14 run and
pre/post bindings, `warm-prefix-cost-v1/`, `warm-prefix-cost-v2/`, cutaway probes,
pixel/static reviews and regression receipts. The v14 metadata analysis used
0.601 seconds / 101,122,048 bytes with zero state decodes or steps. Actual full-run
pixels still show dense context obscuring small glyphs; the optional close view
was not activated during that timing run. Full-primary completion, fresh 1×,
delivered-frame 50 ms, animation, matched headless 10× and sustained patient
decisions remain open. No policy or optimizer ran in this continuation; the two
earlier fixture updates remain disclosed above. RL readiness is not complete.

### Fresh observed field tokens and v15 qualification

`44beb257` reduces repeated display-field serialization during fresh capture.
Each `flapComponents` token still hashes the complete current value. Proven
stock JSON dispatch can use the already selected bounded native canonical
encoder; unsupported values or an unconfigured optional encoder retain the
previous JSON expression and its callbacks/errors. Native identity errors
propagate. Capture reads the field once, with no value/token cache, omitted
validation or changed physical law. The native raw ceiling remains 16 MiB,
further limited by the existing owner ceiling; native scratch, frame/history,
publication and source/full/light identity checks remain unchanged. Ordinary
JSON replacements installed before capture are conservatively declined too.

The root first profiled three fresh original actions on frozen `853a3efb`.
The corrected v2 diagnostic passed in 25.110 seconds / 868,171,776 bytes of
aggregate process RSS, below 90 seconds / 3 GiB. It made three public steps,
three publications and zero prepared loads/misses. All 307 compressed state
hashes/lengths, complete receipts, descriptors, field tokens, flow blocks and
ordered audited tuples match v14. Only action2 was profiled, once. The initial
v1 harness stopped before any step because it confused protection metadata
locations; its failure and zero-step evidence remain preserved.

The profile includes impossible cross-thread caller edges and overlapping
watcher waits. Its explicit outer action2 timer is 14.744 seconds, but component
timings cannot establish an exact CPU breakdown, additive savings or unprofiled
throughput. See `fresh-action2-profile-static-review-v1.md`; no watcher-time
subtraction or percentage-derived speed claim is appropriate.

A separate unprofiled paired check decoded one preserved audited frame only as
JSON, then compared legacy and candidate token serialization. It constructed no
engine and made zero physics attempts. Twelve alternating rounds of five calls
per path, plus excluded warmup, used the same **1,064,014-byte** field. Every
complete token matched; all 61 actual native calls were admitted with zero
fallbacks. Median cost was **10.061 → 6.937 ms per token**, 31.05% lower / a
1.4503× factor for this field workload. Stock dispatch, live native checks and
fresh complete hashing are included. External wall/RSS were 1.815 seconds /
116,916,224 bytes, below 30 seconds / 1 GiB; all bound bytes stayed unchanged.
This is a serialization measurement, not fresh decisions, IPC or full-case speed.

The focused budget/prefix/cache/flow/native selection passed **274 tests in
53.39 seconds**, excluding the whole pilot module. External wall/RSS were
53.774 seconds / 204,210,176 bytes, below 120 seconds / 3 GiB. The first attempt
exposed a test that changed CPython JSON constructor dispatch after teardown;
the constructor probe now runs in a bounded child. The second passed 273 tests
and failed that child's test callback signature; the final correction passed
the full selection. Both failures remain preserved; production was unchanged
between these attempts. No desktop source changed, so the previously qualified
built assets were byte-bound rather than rebuilt.

Fresh v15 passed all 18 application/transport/audit gates: **73 original public
actions, 73 publications, zero prepared loads/misses and 1,149 observations**.
The separate zero-step audit checks all full canonical records and the saved
endpoint. Metadata comparison also requires every v14 complete public receipt,
frame descriptor, field token, flow block and compressed physical-state SHA-256
plus length to match exactly. All earlier available audited trajectories match;
113 adjacent repeated state IDs remain separate observations. All **557 bound
files** stayed unchanged, with no canonical, editable, planning or RL promotion.

| V15 application measurement | Recorded result |
| --- | ---: |
| Fresh play through automatic stop | 287.457 s / 0.705× |
| Warm same-action CPU-submission intervals | 117.656 s / 1.722× |
| Warm CPU-submission gap p95 | 157.2 ms |
| Warm bridge / IPC p95 | 97.425 / 105.765 ms |
| Fresh action-start bridge requests, sum / p95 | 156.507 / 5.333 s |
| Whole guarded Python session / separate audit | 307.662 / 76.947 s |
| Python session / audit peak RSS | 753,729,536 / 569,147,392 bytes |

Full wall time is 2.12% below the separate v14 run. The harness, desktop source,
built assets and native builds match; Python source and host timing differ.
This single comparison does not establish a causal whole-case gain. The fresh
1× target remains unmet. Retained peaks remain within 16/64/4 MiB plus 128 MiB
immutable input; the spool is 215,884,624 bytes and the new cache is 235,158,950
bytes / 73 packages. All 448 bone jobs retain bounded stable-ID export.

Root inspected the actual intermediate and settled images with original detail
requested: read-only 48/73 and 73/73, with all three MRI panes at -428.7/8.0/-15.9 mm. Dense
purple/pink faceted anatomy and yellow/gray columns still obscure small recorded
transfer indicators. The close-window checkbox is selected, but the local
Close tool window was not activated in this timing run; the legend remains
below the captured fold. These images do not qualify motion, visibility or
compositor delivery. The separate static close-view evidence remains scoped.

Evidence is under `testcases/outputs/rl-readiness-20261022/`:
`fresh-vascular-action2-profile-v1/` and `-v2/`, `field-token-benchmark-v1/`,
`recorded-flow-python-budget-field-token-v{1,2,3}`, v15 pre/post bindings,
`desktop-full-vascular-field-token-v15/analysis.json`, pixel reviews and the
independent v15 review. V14 and v15 packages require their historical Python source;
the historical v15 launch is recorded in
[prepared replay](prepared-prefix-replay.md).

Full-primary playback, delivered-frame/input targets, moving tools/field effects,
patient decision throughput, remaining mechanics/planning and RL prerequisites
remain open. No policy execution, optimizer update or pilot ran in this
continuation; the two earlier unintended fixture updates remain disclosed in
[RL readiness](rl-readiness.md).

### Producer/consumer pipeline foundation

The next implementation is opt-in through `RESSECTIONLAB_PREFIX_PIPELINE=1` in
the development app. Its default remains the ordinary single-worker path. It
overlaps fresh production of the next saved action with complete decode/hash
and display reads of resident observations. Publication and first package loads
are serialized because the unchanged signed store uses a nonblocking lock.
The consumer has a fixed prepared-only startup role and cannot execute physics,
switch roles or recover a missing package through reconstruction. Both workers
derive the complete normal source/binding/native identities independently.

The coordinator bounds two live workers, one action of lookahead and two pending
display requests. Existing per-worker memory/raw limits and the shared
512 MiB cache remain. Source image IDs survive worker replacement through one
hash-checked 512 MiB retained registry; repeated IDs/content share storage.
Source/branch transitions, cancellation and failures invalidate epochs. Both
actual exits must complete before replacement. A sampled watchdog covers both
Python process trees under one 3 GiB RSS cap and a common wall deadline.

The final explicit Python prefix/bridge/cache/native/JSON selection passed
**376 tests in 70.85 seconds** (71.247 seconds external, 204,324,864-byte sampled
tree RSS). All **284 Electron main-process tests** passed (7.204 seconds external,
243,613,696-byte tree RSS). These totals overlap earlier focused runs. The
selections exclude training/optimizer tests and the entire pilot module. Main
syntax and diff checks pass; renderer assets and native builds are unchanged.

The first 38-check foundation attempt exposed macOS `/var` versus `/private/var`
path handling in the retained-asset helper; canonical paths fixed it. Review
also found and fixed abandoned no-ID lease rejections, stale startup continuations,
same-source restart image cleanup and existing-package publication accounting.
The final regressions exercise cancellation/failure at these boundaries, actual
child exit after ignored shutdown/SIGTERM, counter regressions and signed-package
reuse following another fresh scripted activation. Failures remain preserved.

The real generated CLI smoke checks source arrays, role flags, signed sharing,
complete compressed frames/descriptors and endpoint identity through actual
Sidecars. Its scoped receipts are under
`testcases/outputs/rl-readiness-20261022/generated-prefix-pipeline-smoke-v{1,2,3}/`.
The final v3 run passes two explicit same-cache activations: four producer public
steps, zero consumer/ordinary steps, ten delivered observations (five per
activation), eleven preserved initial image IDs, exact compressed frames and
complete frame descriptors, and the saved endpoint. Each producer accepts two
packages; actual new writes are two on the first activation and zero on the
second. Six process lifetimes have at most two alive and all actually exit.
All 328 bound files stay unchanged; external wall/RSS are 6.193 seconds /
322,682,880 bytes for Node plus Python, below 120 seconds / 3 GiB. The last
activation's sampled aggregate Python peak is 251,150,336 bytes. These tiny-case
times are integrity evidence, not throughput measurements.

V2 completes the first activation, then its harness requests archive inspection
on a generated fixture without full-case metadata. Ordinary inspection attempts
replay; the probe guard blocks entry before that step executes. The corrected
v3 harness explicitly cancels and restarts instead. V2 failure, its one blocked
ordinary step attempt, clean exits and zero consumer steps remain preserved.
The smoke observer covers public steps and named learning/pilot/training source
files; its workload is constrained by exact scripted commands. The frame
comparison does not replace a complete action-receipt audit.

This foundation does not establish patient playback speed, full action-receipt
audit, renderer/compositor delivery or the original broad readiness gates. The
next patient trial needs separate producer/consumer evidence, one bounded audit
spool and a single post-exit numerical audit. Its click-to-completion timer must
include pipeline startup and preparation of action zero.

The new Python role changes the ordinary implementation fingerprint, so v15's
full patient evidence remains historical to `44beb257`. No policy, optimizer or
pilot ran in this pipeline work; the earlier two unintended fixture updates stay
disclosed. Full-primary playback, 1× fresh playback, responsive visual tools and
effects, sustained decisions, mechanics/planning and RL prerequisites remain open.

### Fresh origin admission and pipeline audit guard

Static renderer inspection found that its explicit prepared-only check rejected
the fresh pipeline's truthful consumer `only` response. Trusted main now creates
one source/scene/branch-bound origin with a fresh activation UUID after validated
startup. Every admitted consumer result/event receives a detached copy; worker
origin fields cannot replace it. Interruption clears it. The renderer validates
its exact schema, UUID, archive hash, source, branch and scene, and pins its
identity before hydrating compact frames. Explicit restarts may change origin;
warm drift/loss and fresh/prepared-only substitutions still fail. Consumer mode,
loads, zero publications and read-only/planning restrictions remain unchanged.
The panel describes reconstruction during playback without exposing worker
details or future producer progress.

All **734 frontend/viewer checks** pass (12.561 seconds external /
823,361,536-byte process-tree RSS, below 120 seconds / 1.5 GiB). All **286 Electron
main checks** pass (7.168 seconds / 242,450,432 bytes, below 120 seconds / 3 GiB).
The production build passes (2.006 seconds / 626,819,072 bytes) with its existing
large-bundle advisory. All 584 bound input files stay unchanged during each job;
the focused 39 frontend / 16 main checks overlap those totals. No native or
engine-package source changes were needed for this origin repair.

The v4 real CLI probe passes the same two explicit generated activations,
four scripted producer steps, zero consumer/ordinary steps and ten exact
observations. Eleven original image IDs survive, origin is detached and stable
per activation, and the two activation IDs differ. All six process lifetimes
actually exit with at most two alive. The 329 bound files remain unchanged.
External wall/RSS are 6.101 seconds / 314,540,032 bytes for Node plus Python;
the last activation's sampled Python aggregate peak is 245,760,000 bytes.
This adds protocol integrity evidence, not a patient speed measurement.

`vascular_pipeline_monitor.py` supplies the next full patient qualification's
separate normal/producer/consumer guards and one post-exit audit coordinator.
It requires 73 actual fresh producer publications, zero consumer/ordinary steps,
73 consumer loads, matching source/implementation/native identities and actual
worker/parent PID bindings. Producer manifests contain complete receipts,
descriptors and compressed hashes/lengths; only the consumer writes the 1 GiB
binary spool. Fixed 6+6 MiB action and 4 MiB combined control budgets total
16 MiB. Parent scheduling/exit/renderer proof precedes one existing prepared-only
consumer numerical audit, then complete producer/consumer/v15 metadata joins
inside the same 180-second audit allowance. Generated controls exercise tampering;
the actual parent collector and GUI run are still required.

Evidence is under `testcases/outputs/rl-readiness-20261022/`:
`prefix-origin-{frontend-all,node-all,build}-v1.{json,log}`,
`generated-prefix-pipeline-smoke-v4/`, and
`prefix-origin-independent-static-review-v1.md`. All current checks use scripted
workloads and exclude policy/optimizer/pilot execution. Full vascular/primary
GUI, speed, presentation, visual interactions, mechanics/planning and the broad
RL readiness goal remain open.

### Complete patient producer/consumer run, October 23

The v17 run at `8a2b121e` completed all 73 fresh vascular actions and delivered
all 1,149 ordered observations to the renderer, with no missing or duplicate
receipts. Click-to-completion time was **277.770 s for 202.569 simulated s
(0.7293×)**. Sampled aggregate Python memory peaked at **1.209 GiB**. CPU-submission
gaps had median/p95 116.3/651.1 ms and maximum 5.492 s; compositor presentation
was not measured. The real-time fresh target remains unmet.

The original audit failure is preserved. A separate 82.154 s, zero-step re-audit
verified every physical descriptor, complete public receipt, recorded flow
operation and compressed state SHA/length. It also proved that the prepared
publisher's metadata limit omitted **304 empty, untruncated display envelopes**
in two actions. Raw full-descriptor equality therefore remains false. The audit
only admits this reproduced whole-action empty-envelope fallback; missing
operations, truncation, context drift or physical differences still fail.

Producer/consumer/queue counters were 180.619/147.070/87.865 s; these overlap.
Surface preparation totaled 30.661 s. Preparation and consumer processing remain
the largest measured paths, but this run does not isolate their internal physics,
hashing, serialization and disk costs. This bounded experiment closes the actual
pipeline-run requirement and moves product work forward without a further
backend optimization sweep. The original reports remain unchanged; supplemental
results and exact reproduction commands are in
`testcases/outputs/rl-readiness-20261022/desktop-full-vascular-pipeline-v17-reaudit-empty-envelope-v1/`.

### Free Sandbox session (December 13)

`--sandbox --session` runs a free Sandbox session of minutes on the production controls and judges it against the owner's gates. It extends the
`--sandbox` check (`live-episode-session.cjs sandboxSession`, beside `sandbox()`), reuses the `--episode` meter (`EpisodeResponseMeter`: input-to-fence
matching, the six-class input accounting, stale geometry) and the live-scenario helpers, and writes `live.json` and `session-trace.json`.

```
RESSECTIONLAB_REQUIRE_WARM_OPEN=1 RESSECTIONLAB_REHEARSAL_TIMING=1 \
desktop/node_modules/.bin/electron desktop/electron/verify-live-practice.cjs PACKAGE OUT \
  --sandbox --session --stepping r3-40 --size 1440x900 --duration 300 [--seed N] [--record] [--steps b,c,...,x]
node desktop/scripts/summarize-live-practice.mjs --text OUT
```

Run it through `scripts/dev_job.py run --kind capture`; the app stays hidden. `--duration` is the programme time after the field runs (30 to 1800 s).
`--seed` defaults to 20261203. `--record` writes one normal-speed `session.mp4` of the window (JPEG captures at 100 ms into `ffmpeg`, no frame
dumps) and marks the run as recorded: its timings are never qualifying and it is not mixed with a timed run. `--steps` runs only the named steps of each
cycle (a development aid; every step left out is reported as not reached). `--steps m` adds free moves of the right hand away from
tissue after idle, for the fixed path of a move ([A4](#first-visible-response-and-geometry-with-its-pose-a4-december-15)); it is never part of the programme.

**Input.** Only trusted mouse and keyboard events on the production controls: tray clicks, Tab, Space, G, W/S, the arrows, drags, the Pause and Reset
buttons and the Reset confirmation. Hands are placed with F (Bring to the working point), the keys K, X and F and one wheel gesture are driven too, and targets come from the poses the engine accepted: site A is the cutter's accepted tip, site B a seeded 6 to 10 mm away
in the plane of the arrow keys, found by measuring what short arrow presses do. A pose counts as current once it has consumed the newest input sent, so an
engine that is behind is waited for (at most 6 to 8 s per read), never trusted stale. The seeded programme (`sandboxProgramme`) varies stroke
directions, depths and dwell and repeats in cycles until the duration ends:

| Step | What is driven (December 13, after the pace change) | Booked under |
| --- | --- | --- |
| a | idle 3 to 4 s, nothing pressed | idle |
| b | CUSA at A: the tray change back to the cutter when needed, one wheel-depth gesture (every cycle), one stroke (Space held, advance, lateral sweep, back out) | cut |
| c | Tab, left hand: the retractor (the tray change brings it to the working point; F if it is still outside), W held until the depth cue says touching, then a G hold; if nothing is held, the Frazier grip (G held, same approach) | hold, exchange |
| d | right hand cuts again at A with the hold retained, **deeper than the cavity**: W held with Space off until the cue says touching at the cavity floor, then W and Space held a further 1 to 2 mm (1.8 to 2.4 s), a sweep and the back-out; judged on the engine's removal counters | hold-cut |
| e | irrigation, then Frazier aspiration, by the tray (automatic withdraw then exchange), then the CUSA again | fluid, exchange |
| f | to site B (6 to 10 mm along the band) by F over its pixel and one stroke there | cut |
| g | back to A by F over its pixel and a deeper cut as in d | cut |
| h | bipolar from the tray, Space once | bipolar, exchange |
| i | Pause with the K key (every cycle), 2 s, Resume (K); once per session also leave to Anatomy and return (Resume by its button) | pause |
| j | Reset by its button and confirmation, by the plan below | reset |
| x | every cycle, after step g: the left hand releases its hold, takes the tumor forceps through the tray, advances to touching, G grasps and, when it holds something, X extracts. With nothing held X is not sent and the cycle records *not applicable* with the reason (the card's own words) | hold, exchange |

**Pace** (`live-scenario.SESSION_PACE`, `cycleEstimateS`). A full cycle a to j, with its tray changes (about 6.7 s each on the product), views (3.4 s) and Reset, is sized for at most 150 s of wall time, so a 300 s session completes at least one full cycle with its Resets and a 600 s session three. The coverage is the table above; the dwell and stroke counts were cut (one stroke at A and at B, two for the 85 % back-out, idle 3 to 4 s, bipolar and fluid dwell about 1 s, the persistence view after the further cut only in the first cycle). The unit tests bound the expected cycle of 60 seeds at 150 s; a run reports the wall seconds of every cycle (`PACE` in the summary).

**Deeper cuts** (`deepStroke`, `judgeDeepCut`). A cut at the depth of the cavity that is already there removes almost nothing (the m4h run, step d). The deeper stroke advances with W held (the cue read every 120 ms) until it says touching or inside, then cuts a further 1 to 2 mm with W and Space held (one more try when the engine reported nothing), and is judged on the engine's own removal counters, which the app dispatches as `surgical-episode-removal` in harness mode from the `inputEffects` rows, never on the drawn frame.

**The end of the session and the replay.** The session stops the last episode through its own run (not paused first: `live_tick_profile.py --recorded` refuses a trace that holds a `pauseEpisode` or `resumeEpisode` command, so only an episode without a Pause step, in practice the one after the last Reset, can be replayed), so the terminal summary reaches the page before `live.json` is written. `live.json` carries `sandboxSession.ends` (every episode, with `summary.controlTrace` when `RESECTIONLAB_EPISODE_CONTROL_TRACE=1` and `summary.publicationProfile` when `RESECTIONLAB_EPISODE_PUBLICATION_PROFILE=1`), `episode.ends` (the last episode only, which starts from the prepared start: the field `scripts/live_tick_profile.py --recorded` reads, the same as the `--episode` session) and one `control-trace-N.json` per episode. Replay the last episode with `scripts/live_tick_profile.py START.ressectionlab --recorded OUT/live.json --mode stages --out PROFILE.json`; it compares every installed commit id with the app's.

A tool change ends with the app bringing the new tool to the working point (the stand-off where the old one was working; Bring, F). The session uses F, never its own arrow-key servo, for every hand placement: after a change a hand still outside the field is brought by F with the pointer parked outside the 3D field (the hand's last tip, the other hand's tip or the prepared site); site B is reached by F with the pointer over the surface at the seeded distance from A in the image plane, and the return to A by F with the pointer over A's pixel. Hold attempts advance with W until the hand's depth cue says touching (or inside), then G. Once per session the programme also drives the K key (Pause and Resume of the first cycle's step i), X (step x) and one wheel-depth gesture (step b of the first cycle). The other hand is withdrawn first when it holds nothing, because an inserted tool can block the other hand's way out (the card says so in words: *Withdraw the left hand first*). A step that cuts (b, d, f, g) is recorded when it ends and judged again at the end of the session on the engine's own effect rows (a step with no engine-reported removal is a failure), because the removal the drawn frame shows can be seconds behind an engine that is behind. A full cycle takes about four minutes at the present pace of the product, so the two Resets in five minutes are met only when the product is faster; the programme row says how many Resets ran and how many were required (one per 150 s).

**Resets** (`live-scenario.resetPlan`, changed December 13). Every session of 180 s or more does two Resets in a row at about 45 % of the duration and one more at about 85 %; a session shorter than 180 s does one at 60 %. A Reset is taken at the first step boundary after its time (before a, and after g, h and i; December 14: no longer after b, c, d and e, which wiped the removal, hold and liquid that the revisit reads back), never between b and g (the cut, hold, fluid and A to B to A block). Fail-by-omission is unchanged: a planned Reset not taken is `N of M Resets` in the programme row. The rule replaces the earlier one (a Reset at the end of every second cycle and after 100 or 150 s).

**The gate table and the view windows.** `node desktop/scripts/summarize-live-practice.mjs --text OUT` prints, per size, a compact gate table (gate, target, measured, PASS, FAIL or NOT MEASURED) that can be pasted into the status page, and under it, for each FAIL with a per-window measure (simulation rate, backlog, frames, input latency, input accounting, stale geometry), the three worst 10 s windows with their phase (`live-scenario.sessionGateTable`, `worstWindows`). The persistence views fork the engine and are asked only at step boundaries where the hand is idle; their windows are marked (`windows[].probe`, phase `probe`) and `sandboxSession.gatesWithoutProbe` recomputes every gate without them, which the table shows as one more column.

**Meters**, per 10 s window, per phase and for the early, middle and late third, all over running time (Pause, the visit to Anatomy and a Reset until the
field runs again are left out): ticks per second and simulated over wall time from the accepted poses (counted between the first and last pose of a
range); owed ticks (the pose's `lagS` at 40 Hz) and the engine's `behindTicks`; tick milliseconds from the engine's one-second rate rows; GPU-fenced frames per
second; input-to-visible response p50, p95 and maximum over matched inputs with the six classes (applied, superseded, cancelled, refused by law, no effect by
law, unexplained; a refusal by the mailbox counts as lost); stale-geometry frames by the meter's rule; renderer long tasks; memory of renderer, GPU, main and
sidecar every 5 s with a least-squares slope in MiB/min excluding the first 30 s; launch to a running field; every Reset click to a running field. Load
average and swap are recorded at start and end; with more than 2 GiB of swap or a 1-minute load above 4 at the start the summary says
*indicative (machine not quiet)*.

**Persistence** is read from the engine through the episode's `requestView` command (fields `removed`, `holds`, `fluid`, `cusaV4`), not from pixels:
when A is left, on arrival back at A after B, after cutting further at A, and after every Reset. Rows: the removal at A is still present (sub-samples and
cells not fewer, the same cells), the hold is still retained, the liquid is present at both ends, cutting adds removal, and after each Reset the state
id is the baseline's, removal is zero, no hold remains and the clock is under 6 s. Nothing more is interpreted. Each request forks the engine and builds the
view in a separate process, so it is booked as the phase `probe`.

**Gates** (`evaluateSessionGates`, one row per gate, per size, in `live.json` `sandboxSession.gates` and the summary): ticks per second at least 39.6 and
simulated over wall at least 0.99 (a 1% timing tolerance), for the session and every 10 s window with at least 2 s of running time; owed ticks not growing
(slope above 1 tick/min together with a rise above 2 ticks from the first to the last third); at least 30 fenced frames per second, session and worst window;
p95 input-to-visible response under 100 ms over at least 20 matched inputs; no unexplained and no lost input; zero stale-geometry frames; memory slope at most
10 MiB/min per process over at least 120 s; the programme row; and the persistence rows. A measurement outside its bound is FAIL. A measurement inside it
counts as PASS only when the programme ran in full (every step, the Resets it needs, the leave and return, the revisit, the whole duration); otherwise it
is NOT MEASURED. A step that ran and failed makes the programme row FAIL, a session that ended early is never PASS, and nothing measured is never PASS.

#### Native cut through the desktop (December 14)

With `RESSECTIONLAB_EPISODE_LATENCY=1`, `session-trace.json` includes input hops, receipts, FIELD application, renderer and band
work, native tick families and publisher queue, encode, row and byte counts. For PTNT_9458, seed 20261203, `--steps a,b --duration 60`,
three idle and CUSA cycles exhaust the programme after about 40 s. No blunt plunge or recording. These shared-machine runs
under `sandbox-20261214/a1/` are indicative only. Use the median of three runs, with raw tick samples in cut intervals.
For the slowest 5% of matched cut inputs (two removals per run) the baseline medians in ms were as follows.
Stage medians need not add. Clock alignment between processes makes short hops approximate.

| Input to intent | Send to mailbox | Wait for tick | Tick | Tick end to first covering FIELD applied | Applied to settled frame start | CPU | Submit to fence | Total |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4.3 | 5.5 | 23.0 | 32.0 | 18.7 | 3,121 | 3.3 | 12.0 | 3,214 |

Intent to send and sampled tick to effect took zero additional time. One baseline trace missed the final 41 tick rows at stop,
corrected by harvesting rates again at END. During one removal revision 461 was applied after 68 ms and superseded until
revision 593 settled. Waiting for a settled native FIELD fence before acknowledging it cut median application-to-fence
time from 2,305 to 347 ms. The independent POSE lane kept running.

| Change (1440 × 900 unless noted) | Load range | Tick p95 ms | FPS / worst window | Input p50 / p95 ms | Stale / fenced |
| --- | --- | ---: | ---: | ---: | ---: |
| Baseline | 1.88–5.10 | 31.7 | 31.4 / 27.4 | 98 / 3,043 | 640 / 943 |
| Settled FIELD acknowledgement | 3.66–4.09 | 29.2 | 39.8 / 32.9 | 87 / 1,552 | 435 / 1,169 |
| Bounded binary lattice fill | 4.42–8.43 | 29.9 | 40.2 / 34.2 | 81 / 1,063 | 391 / 1,176 |
| Native cortical prefetch, 1440 × 900 | 3.93–9.68 | 44.5 | 40.7 / 32.8 | 98 / 975 | 368 / 1,191 |
| Native cortical prefetch, 1050 × 720 | 3.08–4.83 | 31.9 | 39.3 / 32.5 | 82 / 930 | 320 / 1,163 |

A change of lattice size rebuilt over 6.2 million nodes. Bounding the binary extension and blur by the carved cells
and their reach reduced median resize lattice time from 656 to 80 ms and the whole resize job from 759 to 185 ms.
The first experiment set a flag at worker creation and missed an existing worker (623 ms lattice, input p95 6,284 ms,
load 3.12–5.59). Carrying the flag on each edit worked. Timings include simultaneous changes to native cutting code
in the shared checkout. No stale build override was used.

On edits that also remeshed the tumour rim, the first send per band digest moved from 323 to 4.8 ms after FIELD flush
began. The worker prepared it while the modeled surface was pending and held it for the matching install.
No duplicate band jobs appeared in the final six runs. The next large display cost was whole-rim smoothing,
156 and 146 ms at the two sizes, despite typically remeshing one chunk. POSE and FIELD encoding p95 stayed below 2 ms.

At 1440 × 900 and 1050 × 720 the cut ran at 35.04 and 39.96 Hz (0.88× and 1.00×), with 38 matched, one unexplained
and zero lost of 45 inputs at each size, and zero skipped publisher frames. Two large runs accumulated backlog.
Swap was 1,357 MiB throughout. The cutting family p95 varied from 5.4 to 57 ms across the large runs and soft tissue
from 15.6 to 21.2 ms across all six. In the same-build pair large-3 and small-1 both ran at 39.96 Hz with zero
unexplained inputs, but p95 response remained 975 and 1,027 ms. The small session did not exercise the retractor.
All steps a and b finished and all stops were clean. The filtered programme still fails the full evidence check.

##### Native continuous cut, V1 (December 14)

Same PTNT_9458 programme, harness and seed as A1 above. Each size ran three times with the rebuilt
native engine, without a stale-source override. These are indicative cut intervals under shared load.
The engine also includes the revised cutting law. A1 means the last prefetch runs above. V1 keeps
a smoothed tumour boundary clipped at the actual cut, keeps unaffected wall pieces resident and
installs only a matching digest. See the [viewer contract](../desktop/src/viewer/README.md#material-band-under-pia-clipped-v3-the-lamp-shadow-and-wall-normals-december-11).
The worker still rebuilds the common weld when an opening changes. The head sheets use their full
build. The filtered a,b programme cannot pass the complete session evidence check.

Medians of per-run medians for the slowest 5% of matched inputs, in ms. The stages need not sum.

| Run | Input to intent | Send to mailbox | Wait for tick | Tick | Tick end to FIELD applied | Applied to frame start | CPU | Submit to fence | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A1 1440 × 900 | 3.8 | 0.68 | 42.47 | 39.37 | 325.38 | 499.4 | 3.55 | 60.25 | 976.05 |
| A1 1050 × 720 | 2 | 0.83 | 28.37 | 34.07 | 318.34 | 503.1 | 3.65 | 56 | 1069.5 |
| V1 1440 × 900 | 1.05 | 0.61 | 46.92 | 43.16 | 75.17 | 57.1 | 23.15 | 14.45 | 287.55 |
| V1 1050 × 720 | 1.15 | 0.57 | 30.79 | 34.52 | 83.49 | 61.5 | 4.4 | 11.8 | 215.9 |

Medians over runs. FIELD to fence starts at the first applied wall revision covering each matched removal (15 per run, nearest-rank percentiles as in the meter). The fence must show the corresponding settled geometry. FPS covers completed cut frames and the lowest full 10 s window. Stale and fenced counts are separate medians. Renderer peak is the largest sampled process reading in each run before taking the median.

| Run | FIELD to fence p50 / p95 ms | Input p50 / p95 ms | Stale / fenced | Stale % | FPS / worst 10 s | Renderer peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A1 1440 × 900 | 228.4 / 822.5 | 98.2 / 974.5 | 368 / 1191 | 30.5 | 40.7 / 32.8 | 2987 |
| A1 1050 × 720 | 236.5 / 882.3 | 82.4 / 930.2 | 320 / 1163 | 27.5 | 39.3 / 32.5 | 2938 |
| V1 1440 × 900 | 51.6 / 120.8 | 65.0 / 232.3 | 142 / 1360 | 10.4 | 46.7 / 32.8 | 2467 |
| V1 1050 × 720 | 55.1 / 113.6 | 59.4 / 204.8 | 145 / 1395 | 10.4 | 48.0 / 32.7 | 2428 |

One-minute system load and used swap in MiB at the start and end of each run. Each cell gives load followed by swap.

| Run | 1 | 2 | 3 |
| --- | ---: | ---: | ---: |
| A1 1440 × 900 | 4.07→4.11, 1357→1357 | 9.68→7.14, 1357→1357 | 3.93→4.15, 1357→1357 |
| A1 1050 × 720 | 4.73→4.67, 1357→1357 | 3.08→4.83, 1357→1357 | 3.68→4.34, 1357→1357 |
| V1 1440 × 900 | 6.99→5.26, 1669→1669 | 4.70→4.01, 1669→1669 | 4.45→4.74, 1669→1669 |
| V1 1050 × 720 | 4.51→4.62, 1669→1669 | 4.31→4.06, 1669→1669 | 3.62→4.36, 1669→1669 |

All six runs finished a and b. Each matched 38 of 45 inputs, with one unexplained. The remaining
six were cancellations or no effect by law. No publisher skips, missing tick rows or band jobs
marked superseded were observed. The backlog grew in large runs 2 and 3 and small runs 1 and 3.
One of the two slowest matches in small run 3 was a move, so only the other contributed to the
two FIELD columns. Sampled simultaneous peaks across renderer, sidecar, GPU, main and utility
were 4,012 and 3,907 MiB. These include working sets and RSS and cannot qualify physical footprint.

Both sizes missed the 50/100 ms FIELD target, the 5% stale limit and the input p95 target.
The longest remaining interval for slow inputs is waiting for the first covering FIELD.
The publisher waits for the previous settled fence. At the large size 73.6 ms elapsed between
effect and FIELD publication and 1.7 ms from publication to application. A separate cost is
getting the next settled frame started. Band worker p50/p95 was 13.0/36.1 and 19.0/46.3 ms,
and the accepted surface update 11.9/15.0 and 11.1/15.1 ms. These can overlap. Total tick p95
was 34.3 and 31.3 ms. The median cut rate was 40 Hz at each size.

Separate hidden captures used the same controls with a tip close-up during the third stroke,
a further 2.2 s withdrawal and the Inspect cut key. They are outside the timing sample.
Both sizes had a visible opening after withdrawal where A1 showed a pale spot. The tool and
distance label hide much of the wall at the tip. The normal view shows two dark lobes at 1440
and a split opening at 1050. At neither size can I reliably identify the floor. In Inspect cut,
the wall and bright interior separate, but the lip is jagged and the highlights read as bulges.
The 1050 image has a narrow bridge between two openings. This fails the visual goal.

On the intact start with [D1 edits](../tests/fixtures/native-head-cuts.json) both oblique views
show a round inner bore with distinct layers and a straight kerf with a dark base. The outer
sheet intersection still scallops, especially on the right. The incision is a thin bright slit.
The dural and brain views have a clearer wall than the former steps but a faceted lip and glossy
floor. These oblique views differ in angle and crop from D1. Only the small head fixture ran
after a concurrent soft-tissue rebuild (binary SHA-256 prefix `612a68c8`, all V1 timing runs,
CUSA stills and large fixture `75fa14df`). No capture used a stale-source override.

Local stills under `testcases/outputs/sandbox-20261214/v1/{1440x900,1050x720}/` are
`tip.png`, `operative.png`, `inspect.png`, `burr.png`, `kerf.png`, `incision.png`, `dura.png`
and `brain.png`. The paired intact Python views `python-before.png` and `python-after.png`
differ only at four bottom-corner pixels of the pane at each size (maximum channel change 4
of 255). That comparison covers the intact view. The desktop suite passed all 2,269 tests,
including the existing band checks. The worst sphere vertex error was 0.01865 mm over 9,128
vertices and the worst bore error was 0.01152 mm or less. Grid, world, cutting and episode
tests gave 68 passes, one opt-in timing skip and one failure. In the blunt probe test no tear
occurred at strain 0.6 in 60 ticks. The failure repeated after the shared rebuild.

##### Native rim and FIELD pacing, V2 (December 14)

The native wall and clipped sheet now keep the signed samples outside the rest mask, and
a wall vertex carried by the source sheet keeps its own cut gradient. The lamp suppresses
the facing floor's specular return after clear coat. The [band contract](../desktop/src/viewer/README.md#material-band-under-pia-clipped-v3-the-lamp-shadow-and-wall-normals-december-11)
describes the locality limit. A change rebuilds its entire overlapping opening group.
Disjoint pial welds and head clips stay resident. A changed rim still copies the combined
rim arrays. The curved sphere and capsule tests gave maximum wall-to-sheet gaps of
0.00000095 and 0.00000106 mm. Maximum analytic cut residuals were 0.012013 and 0.013650 mm
and the sheet height error stayed below 0.00112 mm. The minimum normal component toward
the removed side over 20,890 referenced vertices was 0.9623. These tests use smooth
analytic solids. They do not establish that the live cutter supplies a smooth front.

The serial wait wakes at publication. Its timeout serves the mailbox during idle periods.
The old 250 ms metadata did not set a sampling timer. At 40 Hz the grid samples every
25 ms of simulation time. In V1 the publisher waited for the previous settled-frame
acknowledgement. Of the 75.2 ms large-run delay to application, 73.6 ms preceded
publication. A trace of the V1 reader wait alone was unavailable. V2 sends a changed wall
even with a FIELD outstanding and reads waiting acknowledgements before the next encode.
See the [reader contract](episode-stream-contract.md#preparation-and-reader-backpressure).
One admitted view finishes, and the newest complete successor replaces earlier queued
views. A queued demand still marks a frame stale. A first trial acknowledged motion as
well as cuts on admission, on an earlier native build with cutting stalls. Stale frames ranged from 40.7 to 47.7% in four loaded runs.
The measured version acknowledges cuts on consumption and keeps motion-only backpressure.
The native wall is ready before installation, and pial positions install in the same turn.

Same warmed PTNT_9458 prepared start, seed 20261203, 60 s request, filtered a,b programme,
r3-40 and hidden app as V1. All numbers are indicative under shared load. V1 and V2 used
different native engines. V2 includes gravity and concurrent attachment work. A separate
large V1-renderer run after gravity was added already showed a 6,780 ms cutting-family
spike, p95 input 4,795 ms, and load 3.49→4.95 with swap 1,661→3,820 MiB. No stale-build
override was used. The filtered session cannot pass the full evidence check.

Medians of per-run medians for the slowest 5% of distinct matched inputs, in ms.
The two FIELD columns cover removals only. A first covering FIELD can be followed
by more changes before a settled frame. The stages need not sum.

| Run | Input to intent | Send to mailbox | Wait for tick | Tick | Tick end to FIELD applied | Applied to frame start | CPU | Submit to fence | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| V1 1440 × 900 | 1.05 | 0.61 | 46.92 | 43.16 | 75.17 | 57.1 | 23.15 | 14.45 | 287.55 |
| V1 1050 × 720 | 1.15 | 0.57 | 30.79 | 34.52 | 83.49 | 61.5 | 4.4 | 11.8 | 215.9 |
| V2 1440 × 900 | 4.05 | 1.36 | 45.69 | 28.68 | 73.93 | 324.50 | 9.05 | 16.90 | 688.95 |
| V2 1050 × 720 | 11.35 | 2.00 | 47.42 | 39.18 | 73.95 | 207.20 | 28.35 | 14.00 | 444.30 |

First wall publication covering the removal, same slow inputs, in ms. Wake is measured
from the runner epoch. Ingestion and encoding are inside tick end to publish. The next
column includes IPC, coalescing, renderer scheduling and merging the first applied FIELD
that covers the effect. No change to what qualifies as stale or settled in the meter.

| V2 | Wake | Ingest | Encode | Tick end to publish | Publish to applied | Tick end to applied, all cuts p50 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1440 × 900 | 0.66 | 3.35 | 1.80 | 7.09 | 69.84 | 17.68 |
| 1050 × 720 | 1.26 | 2.11 | 1.76 | 5.32 | 69.54 | 18.17 |

Medians of per-run percentiles and counts. The first applied wall covering each removal
starts the FIELD timer. The first non-stale fence covering that removal stops it.
Percentiles use nearest rank. The lowest full 10 s window can include idle time.

| Run | FIELD to fence p50 / p95 ms | Input p50 / p95 ms | Stale / fenced | Stale % | Cut FPS / worst 10 s | Tick Hz |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| V1 1440 × 900 | 51.6 / 120.8 | 65.0 / 232.3 | 142 / 1360 | 10.4 | 46.7 / 32.8 | 40 |
| V1 1050 × 720 | 55.1 / 113.6 | 59.4 / 204.8 | 145 / 1395 | 10.4 | 48.0 / 32.7 | 40 |
| V2 1440 × 900 | 117.4 / 630.0 | 76.3 / 388.2 | 582 / 1287 | 45.1 | 45.3 / 48.4 | 39.98 |
| V2 1050 × 720 | 157.7 / 404.4 | 67.9 / 388.5 | 515 / 1294 | 39.8 | 45.8 / 46.3 | 40.00 |

Native runner timings during the cut, p50 / p95 in ms, medians across runs. Worker
and accepted-surface times are separate desktop measurements.

| Stage | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: |
| Total tick | 15.646 / 36.194 | 13.915 / 37.337 |
| Soft | 9.485 / 21.428 | 8.805 / 23.599 |
| Contact | 3.150 / 8.732 | 3.054 / 8.249 |
| Cutting | 0.816 / 5.120 | 0.109 / 4.961 |
| Attach | 0.001 / 3.832 | 0.001 / 3.648 |
| Native publish | 0.760 / 1.446 | 0.705 / 1.274 |
| Grasp | 0.002 / 0.004 | 0.002 / 0.004 |
| Hands | 0.003 / 0.005 | 0.003 / 0.005 |
| Material grid | 0.001 / 0.002 | 0.001 / 0.002 |
| Rigid | 0.001 / 0.002 | 0.001 / 0.002 |
| Band worker | 14.700 / 35.500 | 17.300 / 42.600 |
| Band installation | 2.000 / 4.300 | 2.400 / 4.900 |
| Accepted surfaces | 11.300 / 17.800 | 11.000 / 16.100 |
| Queued view wait | 12.600 / 26.900 | 12.200 / 32.000 |

One-minute load and used swap in MiB at session start and end, by run. V1 load
and swap are in the preceding table for that version.

| V2 | 1 | 2 | 3 |
| --- | ---: | ---: | ---: |
| 1440 × 900 | 6.81→7.34, 4720→4947 | 6.33→6.49, 4047→4116 | 6.04→5.36, 4065→4992 |
| 1050 × 720 | 6.32→5.52, 3803→3944 | 6.05→6.63, 4168→4080 | 4.97→5.28, 3479→4871 |

All six runs used binary SHA-256 prefix `f5b20ff0`. All three repetitions of both a and b
finished in each run. Matched inputs were 39/45, 36/42 and 37/45 at 1440 and 39/45, 35/42
and 39/45 at 1050. The corresponding removal samples were 15, 15, 14 and 15, 14, 15.
One unexplained input occurred in large run 3 and one in small run 2. No inputs were lost.
Backlog grew in large run 2 only. The publisher skipped one frame in small run 1. All tick
rows were present. One slow input in large run 3 was a move, excluded from the FIELD columns.
Stale and fenced counts and the ratios are independent medians.

**Result — failed.** None of the 2,442 cut-phase frames with a wall revision equal to
the tick was held for acknowledgement. The publisher sent the first covering FIELD
quickly. That did not translate into a faster settled frame. Input p95, FIELD p95 and
staleness all regressed against V1. Large and small median FIELD messages were 282,248
and 249,272 bytes. The band worker completed a median 147 and 126 jobs per cut phase.
Individual views can install while a newer demand is outstanding. The strict first
non-stale frame then waits through successive installations. The largest measured
interval for slow removals is now applied FIELD to settled frame start. The next
experiment should overlap preparation of the successor with the current frame and
reduce repeated surface installation and IPC work. Preserve the stale-frame marker
and measure the complete sequence again. The earlier multi-second cutting stalls
did not recur in this six-run series. The largest tick was 154.2 ms.

**Stills outside the timed runs.** I opened the V1 and V2 field crops at both sizes.
Files are under `testcases/outputs/sandbox-20261214/v2/{1440x900,1050x720}/`.
These use the third stroke, an additional 2.2 s withdrawal, the Inspect control and
an oblique view. The head series uses the same [intact edits](../tests/fixtures/native-head-cuts.json)
with reconstructed microscope angles and crops. The captures are not frame-registered.
The native binary prefixes were `130ca4a8` for the large head and `f5b20ff0` for the
small head and live stills.

| Still | 1440 × 900 | 1050 × 720 |
| --- | --- | --- |
| `tip.png` | The shaft hides most of the floor. The exposed edges are jagged. | More wall is visible left of the tip, with a bright sliver and notches. Depth is unclear. |
| `operative.png` | The joined lobes are dark after withdrawal. The lip is uneven and the floor hard to distinguish. | A narrower connection to the right opening and a dark base. Too small to judge depth. |
| `inspect.png`, default light | The white domes have gone. Dark recessed lobes still look flat in the centre and the lower edge has teeth. | Three dark lobes with a thin bridge and an angular outline. The label overlaps the lower edge. |
| `profile.png` | The wall stands out above the darker base. The near edge still has teeth. | The left wall and a pale strip are visible. The right lobe is partly outside the frame. |
| `burr.png` | Round inner recess with a darker base. The outer skin-to-skull transition still scallops on the right. | Similar scalloping and softer focus at the bottom of the bore. |
| `kerf.png` | Straight edges and dark recessed base. The ends remain square because this cut is a box. | The same box, with less distinct end walls. The capsule test exercises rounded ends separately. |
| `incision.png` | A narrow darker slit with straight edges. No distinct floor. | The same narrow slit, no discernible depth. |
| `dura.png` | Smooth inner ring and a dark pit, with a faint glint along one side. | Similar pit, with a stepped peripheral band outside the ring. |
| `brain.png` | Smooth circular lip and recessed, matte centre. A small glint persists near the edge. | The lip is round and the central highlight has gone. Detail is low in the dark base. |

The live CUSA rim still fails the visual goal. In the two Inspect captures the wall had
281 and 291 sheet-bound vertices respectively, matching the clipped loops. For each vertex
I inspected the four nodes of the rest-space Kuhn tetrahedron in the received rows. All
four had a stored cut distance for only 18 and 4 vertices, and none did for 192 and 242.
Most unavailable samples belonged to label 6 rows without an uncut distance. The fallback
projects from labelled material on discrete inward rays. A common edge can still be jagged.
A measured intersection there needs the per-tissue swept signed distance in the same rest
frame through the entire label-to-sheet gap, on both sides of the sheet, independent of
the retained mask of adjacent layers. The viewer cannot recover those samples exactly.

The intact Python-engine field crops `python-before.png` and `python-after.png` were
pixel-identical at both sizes (zero changed RGBA pixels). This comparison covers the
intact view only. The desktop build and 2,277 desktop tests passed, including the
existing Python band checks, reversed sheet and bounded bridge tests, as did the
36 native episode and grid tests. The focused Python tests passed again on
the timing binary `f5b20ff0`. Captures and tests used no stale-source override.

##### Native soft tick on a recorded session, S3 (December 14)

With `RESECTIONLAB_NATIVE_RECORD_DIR=DIR` the native episode keeps itself when it ends (scene inputs, hands, baseline
snapshot, command log with revisions, final digest); `scripts/native_tick_trace.py DIR/RUN --out R.json --replay
[--repeat 5] [--workers N] [--permute] [--restore-at T]` replays it unpaced, times each family as the runner does and
reports the soft family per region and stage, and exits 1 unless the recorded digest comes back. One 60 s cut session
(1440 × 900, 1,397 ticks, 890 commands) is the frozen workload. Its replay reproduced the app's digest. Where the soft
family's time went: the brain (1,020 elements, 5 levels) solved on 1,092 ticks (inactive tool rows and the 20 s Prony
branch keep it from rest; 26 iterations, 4.1 ms p50), and the dura (59 one-cell elements, 70 MPa) on 1,228. Two
unsupported one-cell dura flecks fall h²g = 6.1 mm in their first tick, beyond their anatomy rows' 0.5 mm reach, sink
up to 13 mm into the tumour and rattle there at about 100 mm/s. That costs 8 contact rounds, 132 iterations and 3.6 ms
per tick, plus 2.4 to 12 ms of row search, and it pads the cutting family's gather by up to 45 mm (its 42 ms p95).
The ring-by-ring row search (same bytes) and the eight-node smoother bound from four levels give, medians of five
replays at load 3.9–4.2: tick p50/p95/max 13.5/62.8/569 → 11.7/57.1/343 ms; soft 9.7/23.9/453 → 8.3/17.5/80 ms;
idle soft p95 13.9 → 10.0 ms; cutting soft p50/p95 12.4/28.6 → 9.4/21.3 ms; ticks over 25 ms 301 → 266. Workers
1, 2 and 4, a reversed task order and restores at ticks 300, 740 and 1,372 give one digest. The targets (idle soft p95
3 ms, cutting 8/15 ms, no tick over 25 ms, real time in the app) are not met. The app at 1440 × 900 ran at 0.77x (load
3.7–4.3) and 1050 × 720 at 0.47x while swap grew to 8.9 GiB. Open: the flecks (an extended reach and swept rows did
not let a one-cell cube rest on a voxel staircase; owning them by the parked flap body or making free stiff pieces
rigid are the options), the cutting gather's global padding, and the brain's cut-tick contact rounds (4 to 9 rounds,
60 to 160 iterations). A two-pass rank-revealing warm start (brain 26 → 12 iterations) flips a chaotic intact-start
incision test and is kept out (`testcases/outputs/sandbox-20261214/s3/warm-start-rank-revealing.patch`).

##### Native real-time defects, S4 (December 14)

The defects S3 found are fixed on the same workload; `native_tick_trace.py --replay` now compares the final archive
family by family and `--rebaseline REASON` records a new expected state with its commit beside the recorded one
(`expected.json` in the recording; the chain is 1c8909f9 at HEAD, 487b5005 after the flecks, a42d946b after the warm
start, e905a817 after rest). Pieces the start left unsupported become rigid bodies when their region activates
(the two dura flecks: bodies at tick 334, asleep by 337; seven more islands at 1,370, asleep by 1,373); the rigid
family's collision work is budgeted (a fleck jittering on a pia-clipped staircase took 88,000 conservative advances
and 1.3 s per tick); the warm start is rank-revealing (brain 26 → 12 iterations); a region rests unless something
acts, and its settle is the dynamic law's quiescent state (the brain's first step after its settle had rebounded
0.043 mm and relaxed for 20 s; resting and full solves from the same state now agree to 1.2e-11 mm on the brain);
the cutting gather is bounded per element (same digest); a runner activates and settles before its first tick.
Five replays at load 3.6–4.1 (4.7–4.0 before): tick p50/p95/max 11.6/57.1/268 → 5.7/18.5/49.8 ms, ticks over 25 ms
268 → 7, soft 8.3/17.7/78 → 2.4/9.3/37 ms (idle p95 2.7), cutting p95 32 → 1.9 ms, rigid max 2.7 ms; workers 1, 2
and 4, a reversed task order and restores at ticks 300, 740 and 1,372 give one digest. Two hidden app runs of the
same programme (indicative, load 3.8–5.2) ran at 1.00x with flat backlogs; the worst 10 s windows were 0.97x and
0.96x (first cutting window), cutting tick p95 44 and 65 ms; their recordings replay to their digests and showed a
dura flicker (two rows alternating each tick, 37 ms per tick), now taken as rest. What remains above 25 ms: the
brain's cut ticks with a topology change (4–8 contact rounds, most of them 3-iteration predictor restarts, each with
its own setup) and dura islands entering through anatomy rows.

##### The session programme on the native world (N2, December 14)

`--sandbox --session` now runs every step of the programme above (a to j and x) on the native world through the production controls
(`RESECTIONLAB_SANDBOX_WORLD=native`; the episode summary says `engine: native`, and a run that fell back to Python is void). What it took, in the
order of the programme: a hand holding with a retractor changes tool from the tray with no release and no withdrawal (the instrument stays a hold,
the card says so, choosing it again takes it back); a move or withdrawal that the hand's force cap holds in one place for 1.5 s is stopped by the
desktop and told as a refusal (without it the sequence waited for its 90 s watchdog and the tray change never finished); the irrigator's `flowMm3PerSecond`
is the native family's `irrigationMlPerMin` (1 mm³/s = 0.06 mL/min; before it an irrigation Space was an honest `NOT_YET_NATIVE`); the persistence views
(`removed`, `holds`, `fluid`, `cusaV4`, `nativeWorldV1`) read a copy of the native world made at a tick boundary, so *removal kept at A*, *hold kept*,
*liquid ledger* and *cut adds removal* are measured on the engine that ran, and a Reset is judged by the world's baseline digest (identical after
every one of the {13} Resets of this record) beside zero removal, no hold and the clock; the runner joins the outcomes and goal events of a frame a slow
reader skipped to the next frame (a goal end lost this way left a tray change waiting for 90 s and counted as an unexplained input). Defects
found on the way and fixed in the harness: the hold check read the pose before the pose that carries the hold (`poseAtLeast`), a goal that
names a closing-stroke `pose` is not a path (`holdGoalWithoutPath` compared against `pose`, and failed on the Python engine too), a control behind the sticky hand
band at 1050 × 720 (the tray's Brain retractor, the same on the Python engine) is scrolled to the first alignment at which it is clickable, and a Reset is no longer
taken between b and f (it wiped what the revisit reads back). New options: `--reset-cycles N` (the same short cut, a Reset and a footprint reading of every
process by cycle, cycle 0 a warm-up), `footprints` (macOS `footprint` of every process every 30 s in `live.json`).

Two sessions, seed 20261203, 300 s, hidden, `RESECTIONLAB_NATIVE_RECORD_DIR` set, a build matching its sources without the stale-sources switch, the machine
never quiet (the table says *indicative*): 1440 × 900 started at load 2.64 and ended at 5.51 (swap 2.65 GiB), 1050 × 720 started at 3.57 and ended at 7.22
(swap 2.1 GiB). Both programmes ran a, b, c, d, e, f, h, i, j and x and failed g (the return to A by F stopped 4.5 mm from it, the bound is 3 mm: probably
because the engine's site search keeps `siteSeparationMm` = 6 mm from the other hand's tip and the hold is taken 6 mm from A; not isolated), so the programme row is FAIL and every measurement inside its bound is
NOT MEASURED. Recordings replay to their final digests (`native_tick_trace.py --replay`, all eight episodes); the longest episode of each size replays at
whole-tick p50/p95 25.9/41.7 ms (idle 25.4/34.3: soft 13.6 ms and contact 8.6 ms of it, a retractor loaded on tissue) and 5,439 ticks at 1050 × 720 (idle 20.3/26.5).

1440 × 900:

| Gate | Target | Measured | Result | Without the view windows |
|---|---|---|---|---|
| Programme | every step, Resets, leave/return, full duration | a✓ b✓ c✓ d✓ e✓ f✓ g✗ h✓ i✓ j✓ x✓ · resets 2/3 · hold: brain_retractor | FAIL | FAIL |
| Simulation rate | ≥ 39.6 ticks/s, ≥ 0.99× (session and every 10 s) | session 37.03 ticks/s, 0.93x; worst window 12.62 ticks/s, 0.32x | FAIL | FAIL |
| Backlog | owed ticks not growing | owed ticks mean 216.6, p95 672, max 858; slope -69.73 ticks/min, last third − first third -243.65 | NOT MEASURED | NOT MEASURED |
| Frames | ≥ 30 fenced fps (session and worst 10 s) | session 35.82 fps; worst window 23.1 fps | FAIL | FAIL |
| Input latency | p95 < 100 ms, ≥ 20 matched | 79 matched inputs: p50 81.8, p95 568.1, max 771.4 ms | FAIL | FAIL |
| Input accounting | no lost, no unexplained | 189 inputs: applied 79, superseded 2, cancelled 32, refused 1, no-effect-by-law 6, unexplained 69, lost 0 | FAIL | FAIL |
| Stale geometry | zero frames | 2106 of 10396 frames | FAIL | FAIL |
| Memory | ≤ 10 MiB/min per process, ≥ 120 s | 271.48 s: renderer 126.87 MiB/min (2178.75 → 2623.25); gpu 7.17 MiB/min (331.2 → 350.61); main 3.1 MiB/min (238.27 → 223.61); sidecar -19.02 MiB/min (685.36 → 405.22) | FAIL | FAIL |
| Removal kept at A | count and cells not fewer | leaving A 16799 sub-samples / 611 cells; back at A 16884 / 611; the cells of A are all still removed | PASS | PASS |
| Hold kept | same hold cells | left hand 1 cells leaving, 1 on return | PASS | PASS |
| Liquid ledger | present at both ends | liquid 0.000 mm³ leaving A, 0.000 mm³ back at A | PASS | PASS |
| Cut adds removal | count grows | no cut after the return to A | NOT MEASURED | NOT MEASURED |
| Reset | baseline state, no removal, no holds, clock < 6 s | 2 resets | PASS | PASS |

1050 × 720:

| Gate | Target | Measured | Result | Without the view windows |
|---|---|---|---|---|
| Programme | every step, Resets, leave/return, full duration | a✓ b✓ c✓ d✓ e✓ f✓ g✗ h✓ i✓ j✓ x✓ · resets 2/3 · hold: brain_retractor | FAIL | FAIL |
| Simulation rate | ≥ 39.6 ticks/s, ≥ 0.99× (session and every 10 s) | session 36.98 ticks/s, 0.92x; worst window 15.12 ticks/s, 0.38x | FAIL | FAIL |
| Backlog | owed ticks not growing | owed ticks mean 253.83, p95 697, max 880; slope -90.83 ticks/min, last third − first third -335.58 | NOT MEASURED | NOT MEASURED |
| Frames | ≥ 30 fenced fps (session and worst 10 s) | session 36.64 fps; worst window 15.3 fps | FAIL | FAIL |
| Input latency | p95 < 100 ms, ≥ 20 matched | 78 matched inputs: p50 92.8, p95 483.9, max 3409.2 ms | FAIL | FAIL |
| Input accounting | no lost, no unexplained | 193 inputs: applied 78, superseded 2, cancelled 38, refused 1, no-effect-by-law 4, unexplained 70, lost 0 | FAIL | FAIL |
| Stale geometry | zero frames | 2150 of 10733 frames | FAIL | FAIL |
| Memory | ≤ 10 MiB/min per process, ≥ 120 s | 274.87 s: renderer 48.4 MiB/min (1318.64 → 1427.41); gpu 1.7 MiB/min (293.11 → 305.81); main 2.02 MiB/min (167.91 → 152.75); sidecar 6.8 MiB/min (191.53 → 173.86) | FAIL | FAIL |
| Removal kept at A | count and cells not fewer | leaving A 14370 sub-samples / 618 cells; back at A 14714 / 618; the cells of A are all still removed | PASS | PASS |
| Hold kept | same hold cells | left hand 1 cells leaving, 1 on return | PASS | PASS |
| Liquid ledger | present at both ends | liquid 0.000 mm³ leaving A, 0.000 mm³ back at A | PASS | PASS |
| Cut adds removal | count grows | no cut after the return to A | NOT MEASURED | NOT MEASURED |
| Reset | baseline state, no removal, no holds, clock < 6 s | 2 resets | PASS | PASS |

**Footprint.** Physical footprint (`footprint`, app plus engine) peaks over the two sessions: 1440 × 900 sidecar 1,189 MiB, renderer 2,562, GPU 1,180, main 144,
sum 4,610 MiB; 1050 × 720 sidecar 1,124, renderer 2,505, GPU 1,029, main 218, sum 4,284 MiB; the owner's bound is 8 GiB (met). Working-set peaks (the
earlier tables' measure) were 2,688 and 1,674 MiB for the renderer. **Ten warmed resets** (`--reset-cycles 10`, 1440 × 900, load 3.68 at the start): after the warm-up
reset the footprint sum was 4,139 MiB and after the tenth 4,078 MiB (−61 MiB; sidecar 711 → 691, GPU 1,123 → 1,120, main 112 → 105, renderer 2,186 → 2,155), but the
series is a sawtooth in the renderer (1,792 to 2,200 MiB, a +300 MiB step at reset 6) and from reset 1 to reset 10 it grows 373 MiB (renderer +336, sidecar +41, slope
5 MiB per reset). The 100 MiB bound is met against the warm-up and not shown against reset 1: renderer collections hide the engine's own growth, and a clean verdict
needs a forced collection between readings. Every Reset returned 600 emptied cells, zero removed sub-samples, no hold and one baseline digest. **Reset-to-visible**: median
1.08 s, but two of the ten took 5.9 s (resets 4 and 5, the world's running field itself 5.9 s later), so the 2 s bound fails at its maximum (the other eight: 0.99 to 1.11 s;
the two long ones fell in a load of 4 to 6). **Native gate in the real session** (`RESECTIONLAB_NATIVE_TICK_TRACE=1`, 220 s, four episodes of the full programme: loaded,
cutting, irrigating): Python calls on the tick thread 0, the tick thread's OS id belongs to no Python thread, `pythonEntries` 0, in every episode. The publisher thread made
about 1.1 million Python calls per long episode (I/O and encoding, never the tick). **Why the programme still fails**: g (above); the world's tick with a loaded retractor is
over its 25 ms budget (p50 about 26 ms), so the rate gate fails in every phase that has the hold, and the owed-tick backlog and stale frames follow it; 49 to 70 inputs of
about 190 are unexplained (the meter's *engine reported an effect without a matching completed frame*, mostly the tray changes' place, withdraw and move goals while the
engine was 10 to 20 s behind); the right hand's way to A is often stopped at contact by the retractor's shaft (the video `n2/runs/video/session.mp4`, the card says *Touching ·
contact limit reached*). Recordings, videos and stills are under `testcases/outputs/sandbox-20261214/n2/` (and on the owner's drive when mounted).

##### Loaded hold tick, S5 (December 14)

Workloads: the two longest N2 episodes of each size (`s5/recordings/`, copied from the owner's drive and replayed to their digests before
any change) and S4's cut session. `native_tick_trace.py --replay` now splits ticks by situation: `hold` (a placed or holding instrument) or
`none`, then what the other tools do (`still`, `free`, `indent`, `cut`, `irrigate`). Diagnosis on the longest 1440 × 900 episode (5,579 ticks,
4,395 with the retractor loaded, HEAD `6e8493d7`, load 4.2–5.1): with the hold and nothing else moving the tick took 24.3/35.4 ms p50/p95
(soft 14.0, contact 8.1); the brain solved on every hold tick and never rested (7 contact rounds, six 3-iteration predictor restarts, 40
iterations, setup 2.7 and CG 9.8 ms); the contact family regathered 29,754 candidate samples a tick for a tool that did not move (6.7 ms);
the grasp family cost 0.001 ms. Cause: the blade (six 0.54 mm capsules) sits inside tissue and gave 4,105 rows; P2a's 1,024-row budget merged
them per cell into 322 means whose membership and normals followed the field, a contact limit cycle (with persistent planes alone, an exact
two-tick cycle of 0.083 mm). Fixes, each remeasured: the merge budget 16,384 and a still tool's contact plane kept per sample within 0.01 mm
(contact version 2; `contact-p2a-rows` keeps P2a's rows): the brain relaxes in one round of 0–10 iterations; rest under acting rows that come
back unchanged (soft version 7) and, on entry, the rows of the rest field taken once (version 9): a 180 s probe of that hold rests after 122 s
at soft p95 0.01 ms and 1.75 ms per tick, 2 ms of soft while the 20 s branch relaxes; exact caches with the same bytes (scan and rows of a
still tool, the gather in fixed chunks on the soft workers, the cover's unchanged inputs, emptiness per element, marked window and labelled
elements, the attach check's word-level local flood): contact on cut ticks 6.3 → 4.5 ms, cover 3.8 → 0.86 ms, attach 2.8 → 0.05 ms; and the
cover's emptiness now ignores cells owned by a body, as the pieces are sampled (a moved flap re-declared scalp and dura every four ticks).
Two materially different attempts at the cut ticks' 3-iteration restarts (the initial active set at the step's warm start; the predictor's
first test at iteration 6) changed nothing measurable and are not kept. Medians of five against the pre-S5 build in the same period
(load 5.4–7.1): longest 1440 × 900 tick p50/p95/max 24.8/41.5/118 → 11.0/27.0/84.9 ms, ticks over 25 ms 2,662 → 324, soft 14.3/21.9 →
4.5/14.3, contact 8.3/14.2 → 5.3/10.1, brain rounds p50 7 → 1; by situation: hold and still 8.0/14.5, beside the hold free 12.8/18.4,
indenting 21.0/30.5, cutting 22.9/35.2, cutting without it 23.4/39.5 ms (236 ticks over 25 ms). Longest 1050 × 720 8.4/25.1/81.4 ms;
S4's cut session 6.4/19.8/64.7 → 6.5/16.2/54.2 ms (over 25 ms 23 → 6). Workers 1, 2 and 4, a reversed task order and restores at three ticks
give one digest on both. Re-baselines (each its own commit, `expected.json` of each recording): `d714aa86` (planes, budget, rest under rows),
`864c2a9f` (soft and fluid archive versions; the sessions declare no CSF, only those sections change), `3a2be460` (soft version 9).
Reset: the session keeps the scene and the settled baseline; ten resets through the bridge 217/234 ms median/max (rebuilt 389/443).
The brain follows its fluid (soft version 8, fluid version 2): synthetic skull, dura and brain drained at the lowest point, immersed fraction
1 → 0.161 and the brain −0.019 → −0.428 mm along gravity; through the top, no change; the real start labels no CSF and keeps its immersion.
App, full programme, hidden, `ac108bff`, indicative (load 2.6 → 4.6 and 1.5 → 8.9, swap 3.1–3.4 GiB, engine native): 1440 × 900 1.00x,
worst window 0.78x, 39.2 FPS (worst 22.4), input p95 1,057 ms, 47 unexplained of 198, resets 9.1, 0.8 and 1.0 s (the 9.1 s one with the
desktop's *renderer did not consume an episode FIELD*), no hold formed (the retractor's route to the site met stiff anatomy at the hand's
10 N cap and the desktop withdrew it, so `hold` was refused `TOOL_NOT_INSERTED`); 1050 × 720 1.00x, worst 0.69x, 29.4 FPS (worst 8.0 at
load 8.9), input p95 727 ms, resets 0.9 to 1.1 s, g failed as in N2. What remains above budget: cutting ticks (3–4 contact rounds, the
soft solve 9–14 ms with the suction tube or the CUSA's 1,000–2,000 unmerged rows) and the first seconds of a placed hold.

##### Over-budget ticks, S6 (December 15)

`scripts/native_tick_trace.py RUN --out R.json --replay --repeat 3`, four workers, default linear law.
Use S4's `s3/recordings/workload` (the two app captures in `s4/recordings` already differ in C1),
`s5/recordings/t1440-a` and A4 full1050 episode `d816655b` on the owner's drive. The
[gate table](current-status.md#sandbox-december-13-2026) uses the median-p95 pass of each triple,
so every count and excess can be traced to the same ticks. In `s6/before/`, `classified.json`
joins the family, region, round and contact reports to a separate timer build by recording and tick.
On the 350 slow unheld cuts with a topology change and no install, V-cycles took 2,758 of 3,770 ms
of CG (probe loads 2.94, 3.98, 4.42). Later rounds already start from the preceding solution.

At A4 tick 938 the retractor advanced 0.26 mm yet the stiff sweep took 705 substeps and gathered
69,353 samples. `f8bdb89e` shares a half-millimetre candidate skin within that hand's sweep, invalidated
by endpoint travel; each chunk recomputes its exact mask in order. First burst (ticks 921–960,
over 100 substeps): stiff median 101.05 → 29.85 ms at loads 3.67 → 4.08. `34cdec73` schedules
products with at least 4,096 blocks in 64-row tasks, including coarse levels formerly serial below
600 nodes. Reduction order and convergence tests stay fixed. Select the old paths independently with
`RESECTIONLAB_REFERENCE_PATHS=contact-fresh-sweep,soft-serial-coarse-products`.

Ticks over 25 ms / summed excess ms (rounded independently). Installs take precedence, then the
trace situation; edit means a region reported topology change. Stage assigns the excess to the
largest family then its largest measured part, not a counterfactual saving. No fluid-dominant ticks.
Loads (cut, programme, app): 3.86/3.81/3.67 → 3.67/4.09/4.08 → 3.42/4.59/3.16.

| Situation | Baseline | Sweep | Products | Main stage |
| --- | ---: | ---: | ---: | --- |
| Moving without soft rows | 100/4154 | 96/1106 | 88/1020 | Stiff sweep |
| Cut, edit | 350/2153 | 344/2158 | 321/1847 | CG, cutting |
| Region install | 48/1318 | 48/1169 | 47/1019 | CG |
| Hold + cut, edit | 46/368 | 45/371 | 42/332 | CG |
| Hold + free motion | 27/260 | 17/206 | 17/172 | CG |
| Still, no hold | 5/242 | 3/39 | 3/38 | Stiff sweep, other soft |
| Hold alone | 15/148 | 12/96 | 12/73 | CG |
| Hold + indent | 8/55 | 7/21 | 6/17 | CG |
| Indent | 6/52 | 6/53 | 5/39 | CG |
| Hold + cut, no edit | 14/38 | 13/39 | 14/33 | CG, cutting |
| Cut, no edit | 6/19 | 7/22 | 4/14 | CG |
| Total | 625/8807 | 598/5278 | 559/4603 | Stiff sweep → CG |

Over-budget counts by recording: 39/348/238 → 38/327/233 → 32/314/213. All 27 digests match.
Summed component iterations / region rounds remain 27,260/1,699, 140,053/7,929 and 171,520/5,999.
On the same 772 unheld edited cuts without installation, total CG time was 6,495 → 6,473 → 6,044 ms.
The remaining costs include repeated clearance probes within each sweep and V-cycles on changing
pressure sets. Replay excludes desktop contention; the live rate and tick gates remain FAIL.

See the [December 20 qualification report](../artifacts/native-sandbox-20261220/RESULT.md)
for the combined build, paired sessions, host pressure and regression results.

##### Native replay budget (December 20)

Use the six [S9 recordings](#over-budget-ticks-s9-december-15) under
`testcases/outputs/sandbox-20261214/lead/clean2/recordings/full*` on a local
M2 Pro with 16 GiB. The [A–E case definitions](../manifests/physics-reference-cases-v1.json)
and solver 1 remain fixed. Keep the recorded expectations and use one
speed pass per file. Run expensive commands serially through
`scripts/dev_job.py run --kind replay --wait --name NAME -- COMMAND`.

```sh
.venv/bin/python scripts/native_tick_trace.py RECORDING --replay --workers 4 --out REPORT.json
.venv/bin/python scripts/native_replay_budget.py REPORT.json OTHER.json.gz > budget.json
.venv/bin/python -m pytest tests/test_native_replay_budget.py -q
```

The [analyzer](../scripts/native_replay_budget.py) requires the original
digest and all sections, a common build, worker count and task order.
Keep permutation, restore, repeats and penetration audits in separate runs.
The replay receipt records the clock and solver revision on new runs.
For older receipts verify the assumed 40 Hz and revision 1 separately.
Unpaced throughput divides tick count by summed native tick time including
publication. Applying commands, draining publication, inspecting the state
and writing the report are outside that clock.

Release tick *i* at 25*i* ms from zero, starting it only after its predecessor
has completed. `modeledWorstRolling10sTicksPerSecond` reproduces the S9
completion-aligned estimate. `modeledWorstAny10sTicksPerSecond` also checks
the first full window and every instant a completion leaves the open-left
window. A full 10 s stall can give zero even when the first estimate is
positive. Both are serial cost models. Actual pace, GPU completions and
input latency require the hidden app.

Install takes precedence over the hold and activity classes. A cut is
an edit when soft topology changed. The over-budget subset is fixed at
ticks above 25 ms. Excess sums only the amount above 25 ms. Stage times
use the entire duration of those ticks. Soft setup includes assembly.
Do not add inclusive region step, settlement or trial timers to the
breakdown. The thermal timer separates diffusion and cooling from the
cutting family, excluding publication. Older receipts report this as
unknown. Each Amdahl limit is 1/(1−share) assuming only that stage becomes
free. It does not predict a tail percentile.

**Clean reference.** Built the native world and desktop from an archive
of `12421993` on the M2 Pro, independent of the working directory's
uncommitted changes. Binary `8dfd5dab` had zero Python symbols in its
physics objects. The separate 243-tick native trace counted zero Python
entries. The local inputs, SHA-256 list and timing receipts are in
`testcases/outputs/sandbox-20261220/{frozen.sha256,six,head-six2.log}`.
The 1-minute load at replay completion ranged from 5.62 to 8.54. Swap
was 1,143–1,151 MiB. These are single, loaded runs. No speed comparison
to a quieter historical run can be inferred.

| Recorded episode | Native ticks/s | Tick p95 ms | Over 25 ms | S9 worst 10 s Hz |
|---|---:|---:|---:|---:|
| 02d3d177 | 106.09 | 31.99 | 400 | 31.2 |
| 4c1647b9 | 69.88 | 54.50 | 1,023 | 8.1 |
| 94347450 | 325.31 | 9.74 | 7 | 39.9 |
| afa3872c | 216.76 | 23.94 | 375 | 30.3 |
| bda8d72f | 204.63 | 21.33 | 204 | 39.2 |
| cea67453 | 155.51 | 25.70 | 238 | 39.0 |

All six original digests matched. Across 31,686 ticks the pooled rate
was 133.18 native ticks/s and p95 was 29.50 ms. 2,247 ticks incurred
43.76 s of excess. Held cuts with edits incurred 15.97 s, held
indentation 8.63 s, installs 6.15 s and unheld cuts with edits 4.90 s.
Slow held edits averaged 6.2 reported rounds and 151 component
iterations. CG took 32.75% of all time and 42.77% of slow tick time,
limiting isolated speedups to 1.49× and 1.75× respectively. The next
largest slow tick shares were cutting 21.08%, contact 13.57%, soft
setup 7.41% and publication 5.00%. The old binary cannot isolate heat.

##### Hidden native session budget (December 20)

Use the hidden Sandbox session harness at 1440 × 900 and 1050 × 720
with `--sandbox --session --stepping r3-40 --duration 480 --seed 20261203`.
Leave recording off. Enable `RESSECTIONLAB_EPISODE_LATENCY=1` before
launch to save native tick rows and display fences. Keep each run in a
new directory. As for unpaced replay, serialize large trace checks through
`scripts/dev_job.py`.

```sh
.venv/bin/python scripts/native_session_budget.py RUN_DIR [OTHER_RUN_DIR ...]
.venv/bin/python -m pytest tests/test_native_session_budget.py -q
```

The [analyzer](../scripts/native_session_budget.py) aligns the native
clock with renderer time. It matches every episode with its terminal
tick count and checks contiguous revisions, including the paged tail.
A missing or conflicting row cannot yield a passing simulation rate.
Active time excludes the intervals recorded by the harness for operations
such as Reset. The minimum rate checks every half-open 10-second
window wholly inside an active span. It includes intervening stalls and
counts completed GPU fences. Session rate must also stay in 39.6–40.4 Hz.

Use **A4** for the first drawn physical response attributed to the input.
A tip entering the frustum and a later physical effect can occur well
after a command was applied. The card and engine-response meters remain
separate. Visibility here is measured at the GPU fence. OS presentation
and pixel-level occlusion are unmeasured. Retain unexplained inputs,
including a release without a visible change. Metered stale frames can
include a coherent old pair held for newer geometry. Review the drawn
wall against its actual POSE separately.

Memory slopes use the four process series in the harness, after warm-up
and for at least 120 seconds. The sampled app peak sums simultaneous
working sets including Chromium utilities. Shared pages may be counted
more than once. Physical footprint, allocations and swap are distinct.
The status covers just the measured gates in this directory. Multiple
paired runs, warmed resets, persistence and physics qualification require
additional evidence.

##### Compact thermal diffusion (December 20)

The [thermal step](../src/resectionlab/physics/thermal_box.cpp) scatters
from the ordered dose map into reusable contiguous storage. It preserves
the order of sources, each source's six subtractions, the addition of
the centre contribution and the ascending inventory pass. A substep
cannot propagate heat from a newly reached cell. The box caches the
occupancy of individual cells, invalidated by grid edits and completely
invalidated on journal overflow or restore. It holds no authoritative
state. With fewer than 128 cells, over 524,288 slots or more than 16
slots per tracked cell, the ordered merge handles the step. Active
scratch payload is bounded by 4.5 MiB per box, excluding allocator
capacity. Use `RESECTIONLAB_REFERENCE_PATHS=cutting-stream-heat` for the
prior merge or `cutting-map-heat` for the earlier ordered reduction.

Run [thermal differential tests](../tests/test_physics_thermal_box.py)
and the [native replay checks](#native-replay-budget-december-20).
The same four-worker clean build with this change and stage timing
(`f453f1fe`) matched all six frozen expectations. Across 31,686 ticks
the hand, removal and situation reports agreed. Across 95,058 regional
reports convergence, counts, residuals, round iteration lists, contact
counts, peak displacement and topology flags agreed. No unconverged
region was reported. The native trace counted zero Python calls.

| Episode | Native ticks/s | Tick p95 ms | Over 25 ms | Worst sliding 10 s Hz, modeled |
|---|---:|---:|---:|---:|
| 02d3d177 | 148.48 | 22.86 | 166 | 39.2 |
| 4c1647b9 | 89.58 | 39.58 | 706 | 8.8 |
| 94347450 | 403.78 | 7.31 | 2 | 39.9 |
| afa3872c | 248.32 | 20.56 | 273 | 35.1 |
| bda8d72f | 194.64 | 22.53 | 255 | 38.4 |
| cea67453 | 164.57 | 23.56 | 181 | 38.6 |

Pooled throughput was 157.91 ticks/s, p95 24.992 ms with 1,583 overruns
and 27.29 s excess. The loaded sessions still **FAIL**. Only one
recording met both timing thresholds. CG took 33.78% of all time and
46.52% of over-budget time (isolated speedup bounds 1.51× and 1.87×).
Heat took 1.02% and 0.79% respectively. Load ranged from 4.57 to 10.19
and swap from 3,106 to 3,154 MiB. Run order and pressure differ from
the initial reference. One replay even slowed down (bda8d72f).

An interleaved box / merge / merge / box pass over 4c1647b9 ticks
4,660–4,839 gave byte-identical end snapshots and mean thermal costs
of 0.400 / 4.062 / 3.813 / 0.398 ms. Mean complete ticks were 108.49 /
105.26 / 91.80 / 90.25 ms with 1-minute load 8.64–12.86. The stage
saving is repeatable. The whole-session effect is confounded. See
local `testcases/outputs/sandbox-20261220/{candidate,heat-diff.log,sessions-a.log}`.

##### Solver and hardware evidence (December 20)

Keep solver 1 and the portable CPU implementation. No experimental kernel shipped. A change to the initial guess can alter the sequence of unilateral contact sets. Check the full nodal and contact force histories, including rejected sets, before considering a numerical revision.

**Source facts and bounded A/B tests.** No third-party solver entered the tree. Reviewed code carries copyleft licenses ([SOFA asynchronous factor](https://github.com/sofa-framework/sofa/blob/master/Sofa/Component/LinearSolver/Direct/src/sofa/component/linearsolver/direct/AsyncSparseLDLSolver.inl) LGPL 2.1 or later, [CHOLMOD update implementation](https://github.com/DrTimothyAldenDavis/SuiteSparse/blob/dev/CHOLMOD/Modify/cholmod_updown.c) GPL 2.0 or later). Untested candidates require bounded solver-1 comparisons.

| Method | Bounded comparison with solver 1 |
|---|---|
| [AMPS](https://arxiv.org/abs/1811.00328) and [progressive Cholesky](https://www.tiantianliu.cn/papers/li21chol/li21chol.html) | Count changed rows and tree ancestors after edits, comparing full factor time against update, ordering, wait, and extra memory. |
| [Localized Schur complement](https://pmc.ncbi.nlm.nih.gov/articles/PMC6485523/) | Hold contact sets fixed on 4c1647b9 edits, counting reached columns, solves, and dense storage while noting S11's 1,408-row stall. |
| [MAS-PNCG](https://arxiv.org/html/2604.19892v1) | Test local Woodbury preconditioning on an 8–32 node patch with the existing outer operator, contact tests, and stopping criterion. |
| [POD-augmented CG](https://arxiv.org/abs/1512.05820) | Compare four stored solutions with up to eight directions on unchanged topology, rejecting when projection costs exceed saved iterations. |

**Local experimental evidence.** All Metal, SIMD, and allocation experiments used private local S13–S14 kernels before the heat change. Logs sit under `testcases/outputs/sandbox-20261220/{probe,capture.log,metal.log,metal-app.log,products2.log,reuse.log,cortical2.log}`.

*Metal V-cycle (`probe.mm`, `kernels.metal`).* The prototype ran a resident FP32 preconditioner inside an FP64 CPU outer solve with a recomputed true relative residual. It used matrices from tick 4,660 of 4c1647b9 on M2 Pro (8 warmups, 100 repeats). Metal wall includes encode, launch, wait, and readback, and CPU medians group FP64 V-cycles. Three repeats measured contention with the 1440 × 900 app (load 5.35–5.93, swap 3,097.88 MiB). Reject Metal because isolated GPU exceeded CPU time on all sizes, tails reached 2,881.75 µs, and full-episode parity stays **NOT MEASURED**.

| Nodes | CPU µs | GPU µs (isolated) | Metal wall µs (isolated) | Refresh µs (isolated) | Contention wall µs (p95) | Resident MiB | Iters | True rel |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 3,591 | 178.94 | 766.25 | 951.04 | 114.83 | 914.75–942.58 (1,501.00–2,881.75) | 4.27 | 34 | 9.41e−9 |
| 3,818 | 183.02 | 757.38 | 940.71 | 117.46 | 1,000.96–1,041.33 (1,667.38–1,718.38) | 4.56 | 38 | 9.53e−9 |
| 363 | 43.79 | 437.33 | 591.96 | 11.29 | 603.79–673.92 (990.42–1,009.12) | 0.46 | 42 | 9.12e−9 |

*CPU block-SpMV (`products2.log`).* Symmetric `0, 1, 2, 2, 1, 0` on ticks 4,660–4,839 compared `vld3q_f64` (`PRODUCT=0`), `vld1q_f64`/`vpaddq_f64` (`PRODUCT=1`), and repacked `L.packed` (`PRODUCT=2`). Digest-identical tick sums were 12,660.0 and 11,387.1 ms (`PRODUCT=0`), 13,322.4 and 11,295.2 ms (`PRODUCT=1`), and 11,629.3 and 11,458.5 ms (`PRODUCT=2`). Host load fluctuated between 6.22 and 7.64 (swap 3,097.88 MiB). The second `PRODUCT=0` (11.42 s) matched or beat `PRODUCT=2` (11.66, 11.49 s), and `PRODUCT=2` added repack cost (7.52, 7.42 vs 6.03–7.24 ms) and buffer memory.

*Experimental scratch reuse (`reuse.log`).* ABBA runs (`fresh`, `reuse`, `reuse2`, `fresh2`, 2,565 solves) kept digest parity while cutting `solve` allocations from 50,758 (245.2 MiB) and 48,698 (231.0 MiB) to 13,279 (108.1 MiB) and 12,625 (116.1 MiB), and `cg` allocations from 37,205 (32.6 MiB) and 35,417 (25.1 MiB) to 5,518 (19.5 MiB) and 4,457 (20.6 MiB). Setup stayed at 146,603–155,382 (468.3–476.0 MiB), and tick sums showed no consistent improvement (11,648.5, 11,637.2 ms fresh vs 12,818.6, 11,601.8 ms reuse, load 3.74–5.84, swap 3,153.94 MiB).

*Cortical sliver prebinding (`cortical2.log`).* Alternating A/B over 880 wire units (686 `protect()`, 3,005 corrections) matched `RESECTIONLAB_REFERENCE_PATHS=cortical-motion-bindings` bit-for-bit. `BoundCorner` saved 115.24 ms across 459 steady updates (269.39 vs 384.63 ms) yet added 190.75 ms across 227 cold rebuilds (387.66 vs 196.91 ms), ending 75.51 ms (13.0%) slower (657.05 vs 581.54 ms).

**Validation limits.** Retraction [pressure histories](https://pubmed.ncbi.nlm.nih.gov/3806207/)
and [ex vivo relaxation](https://pubmed.ncbi.nlm.nih.gov/28756040/)
motivate comparing force and displacement over a hold and after release.
The [wire cutting study](https://arxiv.org/abs/2102.11268) motivates
checking force, fracture work and the resulting separation. For
[ultrasonic aspiration](https://pubmed.ncbi.nlm.nih.gov/8701547/),
compare the cut, debris, fluid and heat accounts through contact and
withdrawal. A matching simulation cannot establish human intraoperative
relaxation, scalpel toughness or a CUSA removal rate. The [frozen
qualification cases](simulator-qualification.md#sandbox-reference-cases-a-to-e-frozen-december-14-2026)
retain their own gates and missing measurements.

##### Reducing repeated Sandbox work (December 20)

Select the original paths by listing the names below in `RESECTIONLAB_REFERENCE_PATHS`.
The timings describe individual stages. Hidden session gates are measured separately.
Local receipts are in `testcases/outputs/sandbox-20261220/` under `publish-sol/verify.log`,
`verify-peak-nodes-r2.log`, `solcpu/attach/focus.log` and `contact-sol/mixed-ab.log`.

In [soft.cpp](../src/resectionlab/physics/soft.cpp), `Soft::publish` replaces per-tick `std::map` builds for `sourcePialBoundaryV1` and `deformation` with `SoftPublicationRows`, stably merging key-sorted region runs via `std::inplace_merge` (`soft-publication-map` in [reference_paths.py](../src/resectionlab/reference_paths.py)). Four focused checks in [soft tests](../tests/test_physics_soft.py) passed and all 60 tick snapshots and native deltas matched across a restore and full publication. For the 58 incremental ticks, publication p50 fell from 2.99–3.01 ms to 1.47 ms and p95 from 3.45–3.71 ms to 1.89–1.91 ms. Instrumented `operator new` calls fell from 1,208,381 to 11,686 while requested bytes fell from 347.91 to 333.84 MB.

In [physics_episode.py](../src/resectionlab/physics_episode.py), `_coagulation_rows` merges ascending `coagulationV1` upserts via `np.searchsorted` while keeping retained snapshot arrays immutable (`episode-coagulation-merge`). Over 30 archived ticks, coagulation-ingest p50/p95 fell from 3.69/3.97 ms to 0.67/0.74 ms, with [episode tests](../tests/test_physics_episode.py) verifying `KEYED`/`FULL` bytes, NaN payloads, and `EPISODE_FIELD_KEY` bounds.

In [attach.cpp](../src/resectionlab/physics/attach.cpp), start-state queries and supported components (`far` or `tied`) skip building the cell map after traversal (`attach-materialize-supported`), matching 6 detachment fixtures using [gravity tests](../tests/test_physics_gravity.py) across 20 global floods while reducing materialized maps from 20 to 7 and map-node allocations from 2,188 to 1,345 (untimed).

In [contact.cpp](../src/resectionlab/physics/contact.cpp), the stiff sweep cell cover skips voxels overlapping the prior station box before sorting labelled cells (`contact-repeated-cover-cells`), with [contact tests](../tests/test_physics_contact.py) checking identical `stiffSamples`, `substeps`, and snapshots across 49 ticks with clears and restores.
Consecutive boxes visit the same immutable labels in their intersection. The final
sort and unique pass handles overlaps with all earlier boxes. The 4,469-tick
cea67453 comparison retained all 423,216 stiff samples and 28,891 sweep substeps.
The stiff stage took 1,062 ms versus 1,814 ms with the repeated reads.
A separate 937-tick interleaved test improved this stage by 38% with no
consistent improvement in overall p95.

##### Over-budget ticks, S11 (December 18)

**Solver revision 3 stays opt-in.** The [qualification and decision](simulator-qualification.md#s11-solver-qualification-december-18)
fail even though the recorded steps converge. On the hard recording the cut
trajectory diverges and penetration increases. B1 also fails. The timing tables
measure the cost of these different trajectories. They cannot establish a speedup
at equivalent accuracy.

**Sources and implementation.** S11 follows the dynamic tangent (5), free motion and
contact correction (10–14), preconditioner (16–18) and approximate compliance
(19–21 and Algorithm 1) in [Courtecuisse et al., Medical Image Analysis, 2014](https://pmc.ncbi.nlm.nih.gov/articles/PMC6485523/).
Here the unknown is displacement. Form the existing corotated, linear Hex8
effective tangent A including mass/dt², damping, the effective Prony stiffness
and bilateral springs. Eliminate prescribed degrees of freedom. Factor a previous
A as LLᵀ and use forward and backward substitution as the preconditioner for CG
on today's operator. `soft_factor.cpp` recursively separates each connected lattice
component along its longest axis, eliminates the interior of each side, then
eliminates the shared separator. It retains dense Cholesky panels. The CPU path
uses the unwarped factor. There is no GPU solve or explicit inverse.

[SOFA's asynchronous solver](https://sofa-framework.github.io/doc/components/linearsolver/direct/asyncsparseldlsolver/)
and its [implementation](https://github.com/sofa-framework/sofa/blob/master/Sofa/Component/LinearSolver/Direct/src/sofa/component/linearsolver/direct/AsyncSparseLDLSolver.inl)
informed the separation of assembly, background factorization, exchange and
structure reset. In S11 each region numbers committed dynamic solves from zero.
On the first linear round of steps 0, 8, 16, … an async job takes an immutable
copy. At steps 4, 12, 20, … the solve must use that factor, waiting if necessary.
The previous factor remains live until exchange. The first four steps use
multigrid. Idle time, static settlement and provisional layer solves do not
advance the schedule. Pending and live tangent block values, fixed masks and
phase enter Soft archive 14. Restore rebuilds the graph from the ordered pieces
and relaunches the required jobs. Readiness, wait times and thread count never
enter the state.

An edit to the region's pieces, sub-cell occupancy, anchors or fixed mask
invalidates both inputs. Cancel and join any pending build and restart at step
zero with full multigrid on the changed region. An unchanged install preserves
the schedule. This implements the fallback option for cuts. Section 6's local
low-rank update remains untested. A nonpositive pivot, a front wider than
8,192 or panels exceeding 1 GiB per factor also select multigrid. These guards
leave the active domain intact. [StiffGIPC](https://kemenghuang.github.io/img/stiff_gipc.pdf)
§4 and supplementary §2 describe connectivity-aware multilevel Schwarz.
The factor already respects the separated pieces. No Schwarz hierarchy or
partitioner was added.

**Contact and acceptance.** Solve A u_free = b with the available factor.
J maps nodal displacement to the normal gaps of the existing embedded tool,
hold and anatomy rows, including layer rows on the committed solve. Use the
archived displacement to reconstruct near contact on the new candidates.
Include active rows and those at gap ≤ 0.0001 mm, retaining additions throughout
the solve. There is no cross-tick dependence on a cache of row indices.
Compute Z = L⁻¹Jᵀ through reached panels, omit unreachable degrees of freedom
in W = ZᵀZ, and set M = W + K⁻¹ for the existing positive row stiffnesses K.
With q = g₀ + J u_free, seek λ ≥ 0 and s = q + Mλ ≥ 0 with λᵀs = 0.
Projected Gauss–Seidel updates λᵢ ← max(0, λᵢ − sᵢ/Mᵢᵢ) in row order until
maxᵢ Mᵢᵢ |Δλᵢ| ≤ tolerance or 64 predictor sweeps. Apply L⁻ᵀZ Δλ. On another
projection subtract the prior reaction's compliance from the gap first.

The predictor cannot accept the step. For active rows S solve the **current**
(A + JₛᵀKₛJₛ) u = b − JₛᵀKₛg₀ₛ with preconditioner
L⁻ᵀ(I − Zₛ Mₛₛ⁻¹ Zₛᵀ)L⁻¹. Reapply the current operator and check the worst
component's relative residual on free degrees of freedom against 10⁻⁸.
Check the signs on **all** candidates. An outside violation enlarges the set
and repeats projection. Inside it, wrong signs select the next semismooth
active set directly and require another current solve. This uses the active-set
idea in [Kratos contact](https://github.com/KratosMultiphysics/Kratos/tree/master/applications/ContactStructuralMechanicsApplication)
with the existing gap derivative. It does not implement mortar integration.
The reported complementarity defect is the largest positive active gap or
negated inactive gap, in mm, with the existing floating-fragment roundoff
exception. The force remains −k min(g,0). Tangential, attachment and tool laws
retain their previous meaning.

Without a usable factor, with floating modes, after a failed free solve or when
n(d + 2n) exceeds 2²⁶ doubles for n rows and d degrees of freedom, use the full
primal row loop. The scratch check is on this estimate alone.
Exhaustion of the existing round or CG limits remains flagged. The old path
is selectable via `RESECTIONLAB_REFERENCE_PATHS=soft-contact-rounds`.
[IPC Toolkit distance routines](https://github.com/ipc-sim/ipc-toolkit/tree/main/src/ipc/distance)
provided the independent point–edge convention for the translated coupon test.
No external code, headers, numerical library or runtime dependency were added
to the final solver. In particular SOFA's LGPL code was only read.

**Two attempts.** With system dense kernels and repeated stale projection
(build `383c6018`), the app window disagreed on restore at tick 4331 (load
3.22 → 1.97). On the hard replay the altered worker order changed the digest
and 11 region reports failed convergence, reaching the 24-round limit (load
3.41). Repeated triangular operations also differed in low bits. The second
attempt uses fixed-order tile reductions and the current sign correction above.
It restored agreement. The remaining failures below are the stopping point.

**Reproduction.** Select `soft.solverRevision=3` in the native scene or
`RESECTIONLAB_NATIVE_SOFT_SOLVER=3` at episode creation, linear regions only.
`world.set_solver_revision(3)` pairs Soft 14 with Contact 5. The default stays 1.
Use `scripts/native_tick_trace.py RUN --replay --law-override solver-3 --out R.json`
on the recorded start, retaining the clock even when resumed. Establish
`expected-solver-3.json` with `--rebaseline REASON` separately from the original.
Omit the override for the original. Time `--repeat 3` separately from
`--audit-penetration`. For the audit enable `RESECTIONLAB_REFERENCE_PATHS=soft-audit-residual`
to reapply the original operator as well. All heavy jobs used
`scripts/dev_job.py run --kind replay --wait` on the M2 Pro. The local evidence
is under `testcases/outputs/sandbox-20261214/s11/`. `bench.sh` drives the
six `lead/clean2/recordings/full*` episodes. `accuracy.py` runs both worlds
in lockstep and `audit-table.py` checks both endpoints against the separate
audits. Matching native builds `e7e94641` and `9ec37d3c` span a shared change
to wall publication. The solver is identical. No stale-source bypass was used.
All loads are one-minute averages, either start → end or the replay report's sample.

**Accuracy before timing.** Use S8's 10⁻⁵ mm nodal and 10⁻⁶ N force bands.
Maxima are over every tick. Compare displacement vectors in lattice order.
When the lattices differ, only unique common sites can be paired. The resulting
maximum is a lower bound. Hand force is the norm of the difference between
soft reaction vectors. For diagnosis also compare equal-length arrays of row
forces by index and sums of scalar row forces per region. Changed contacts can
invalidate index correspondence and the scalar sum is not a resultant.

| Episode | Load | Max Δu mm | Max Δhand N | Δrow / Δsum N | Region steps with different lattices / row counts |
| --- | --- | ---: | ---: | ---: | ---: |
| `4c1647b9` | 1.63–3.59 | 3.3135 | 10.842 | 0.20129 / 222.93 | 2735 / 2048 |
| `02d3d177` | 1.41–3.49 | 7.9406e-05 | 1.7287e-09 | 9.7348e-10 / 1.4633e-09 | 0 / 0 |
| `cea67453` | 4.00–4.07 | 2.8982e-05 | 2.0312e-09 | 4.8537e-10 / 2.2686e-09 | 0 / 0 |
| `afa3872c` | 3.05–4.31 | 1.3309e-06 | 3.6832e-10 | 1.5455e-10 / 1.1812e-10 | 0 / 0 |
| `bda8d72f` | 3.97–4.98 | 5.4043e-05 | 1.2144e-09 | 5.1902e-10 / 1.7996e-09 | 0 / 0 |
| `94347450` | 2.14–2.53 | 8.3417e-08 | 1.5458e-11 | 2.1044e-11 / 6.8561e-11 | 0 / 0 |

At load 1.63 → 3.59 the hard episode's maximum hand difference occurs at tick
4631 and displacement at 4632. Only two episodes pass both bands. All region
reports in the six pairs are converged. The soft overlap audit measures
retained samples after motion, independently of contact-plane complementarity.

| Episode | Solver | Load | Unconverged ticks | True residual, accepted / all | Sign defect mm, accepted / all | Worst soft / stiff overlap mm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `4c1647b9` | 1 | 3.63 | 0 | 9.9994e-09 / 9.9994e-09 | 0 / 0 | 0.5067279 / 0.1638637 |
| `4c1647b9` | 3 | 2.92 | 0 | 9.9992e-09 / 9.9992e-09 | 0 / 0 | 0.5368061 / 0.1638637 |
| `02d3d177` | 1 | 4.09 | 0 | 9.9999e-09 / 9.9999e-09 | 0 / 0 | 0.0385271 / 0.0472309 |
| `02d3d177` | 3 | 3.71 | 0 | 9.9999e-09 / 9.9999e-09 | 0 / 0 | 0.0385271 / 0.0472309 |
| `cea67453` | 1 | 2.72 | 0 | 9.9996e-09 / 9.9996e-09 | 0 / 0 | 0.0385286 / 0.0499606 |
| `cea67453` | 3 | 4.55 | 0 | 9.9983e-09 / 9.9983e-09 | 0 / 0 | 0.0385286 / 0.0499606 |
| `afa3872c` | 1 | 3.65 | 0 | 9.9998e-09 / 9.9998e-09 | 0 / 0 | 0.0385152 / 0.0499998 |
| `afa3872c` | 3 | 3.18 | 0 | 9.9992e-09 / 9.9992e-09 | 0 / 0 | 0.0385152 / 0.0499998 |
| `bda8d72f` | 1 | 3.64 | 0 | 9.9997e-09 / 9.9997e-09 | 0 / 0 | 0.0385046 / 0.0499899 |
| `bda8d72f` | 3 | 3.14 | 0 | 9.9986e-09 / 9.9986e-09 | 0 / 0 | 0.0385046 / 0.0499899 |
| `94347450` | 1 | 2.65 | 0 | 9.9948e-09 / 9.9948e-09 | 0 / 0 | 0.0345502 / 0.0312356 |
| `94347450` | 3 | 2.16 | 0 | 9.9999e-09 / 9.9999e-09 | 0 / 0 | 0.0345502 / 0.0312356 |

**Unpaced whole ticks.** Build `9ec37d3c`, four workers, three runs each.
Use the median of each statistic over runs. As in S9, schedule tick i from
zero at max(25i ms, previous finish), add its measured duration, and count
finishes in each trailing 10 s window ending at a finish. The minimum count
divided by ten models the paced rate. The replay itself never sleeps or drops
a step. `tables.py` uses S9's classifier and window function. Counts are
per tick over all regions. Rounds count current primal round attempts,
CG sums component iterations including free motion, dual counts constraint
passes including sign corrections, and PGS counts predictor sweeps.

| Episode | Solver | Load | Ticks | p50 / p95 / max ms | Over 25 ms | Mean rounds / CG / dual / PGS | Worst ticks/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `4c1647b9` | 1 | 3.47 | 6,313 | 3.61 / 43.56 / 201.25 | 794 | 1.59 / 37.90 / 0.00 / 0.00 | 9.0 |
| `4c1647b9` | 3 | 3.06 | 6,313 | 4.61 / 61.85 / 4098.36 | 1,055 | 1.34 / 31.03 / 0.69 / 16.53 | 0.3 |
| `02d3d177` | 1 | 3.58 | 4,546 | 4.04 / 22.41 / 51.50 | 141 | 1.35 / 27.68 / 0.00 / 0.00 | 39.4 |
| `02d3d177` | 3 | 5.55 | 4,546 | 5.89 / 29.77 / 266.37 | 473 | 1.35 / 25.19 / 0.49 / 13.39 | 25.3 |
| `cea67453` | 1 | 3.72 | 4,469 | 2.68 / 21.77 / 73.07 | 143 | 1.25 / 28.01 / 0.00 / 0.00 | 39.3 |
| `cea67453` | 3 | 4.08 | 4,469 | 2.84 / 29.39 / 197.70 | 329 | 1.24 / 25.62 / 0.53 / 18.87 | 36.7 |
| `afa3872c` | 1 | 3.62 | 8,227 | 2.17 / 19.75 / 59.61 | 245 | 1.08 / 22.83 / 0.00 / 0.00 | 36.3 |
| `afa3872c` | 3 | 2.96 | 8,227 | 1.73 / 29.70 / 162.02 | 504 | 0.97 / 11.60 / 0.17 / 2.81 | 9.7 |
| `bda8d72f` | 1 | 3.27 | 7,194 | 2.68 / 19.82 / 58.04 | 157 | 1.13 / 20.63 / 0.00 / 0.00 | 39.5 |
| `bda8d72f` | 3 | 3.00 | 7,194 | 2.71 / 29.74 / 188.49 | 747 | 1.09 / 16.50 / 0.06 / 1.82 | 36.4 |
| `94347450` | 1 | 2.86 | 937 | 1.47 / 6.37 / 23.67 | 0 | 0.65 / 12.67 / 0.00 / 0.00 | 40.0 |
| `94347450` | 3 | 2.56 | 937 | 0.87 / 7.55 / 23.89 | 0 | 0.64 / 7.44 / 0.23 / 1.23 | 40.0 |

**Per solve.** Divide summed component iterations by round attempts plus
one free solve per region step using the dual. This includes early restarts.
The last column restricts both numerator and denominator to dual region steps.
A lower count can still be slower because of factor traffic and dense work.

| Episode | Load 1 / 3 | CG per solve 1 / 3 | CG per solve 3, dual steps |
| --- | --- | ---: | ---: |
| `4c1647b9` | 3.47 / 3.06 | 23.85 / 15.88 | 10.76 |
| `02d3d177` | 3.58 / 5.55 | 20.51 / 14.04 | 7.25 |
| `cea67453` | 3.72 / 4.08 | 22.42 / 14.79 | 6.26 |
| `afa3872c` | 3.62 / 2.96 | 21.12 / 11.30 | 4.36 |
| `bda8d72f` | 3.27 / 3.00 | 18.19 / 14.43 | 7.92 |
| `94347450` | 2.86 / 2.56 | 19.59 / 8.58 | 4.66 |

**Where time went.** Entries are ticks / over 25 ms / summed excess ms /
p95 ms. Loads span the episode samples in the headings. Classify installs
first, then split cuts by topology change. The four “All” rows include installs
and overlap the main table. The changed trajectories alter class membership.
Medians of pooled counts need not sum across rows.

| Situation | Solver 1, load 2.86–3.72 | Solver 3, load 2.56–5.55 |
| --- | ---: | ---: |
| hold/cut edit | 905 / 482 / 10,529 / 89.89 | 850 / 601 / 15,750 / 82.25 |
| hold/cut stable | 300 / 79 / 1,578 / 53.73 | 303 / 109 / 3,685 / 50.76 |
| hold/free | 2,350 / 50 / 592 / 19.26 | 2,352 / 98 / 1,195 / 23.06 |
| hold/indent | 1,490 / 259 / 5,547 / 41.62 | 1,550 / 613 / 119,706 / 262.35 |
| hold/irrigate | 109 / 0 / 0 / 11.58 | 114 / 46 / 555 / 36.01 |
| hold/still | 1,845 / 5 / 25 / 17.66 | 1,844 / 11 / 42 / 20.25 |
| install | 325 / 159 / 4,767 / 97.33 | 311 / 154 / 4,705 / 97.31 |
| none/cut edit | 1,414 / 339 / 2,346 / 35.80 | 1,414 / 724 / 9,630 / 62.19 |
| none/cut stable | 316 / 20 / 95 / 26.36 | 316 / 42 / 878 / 43.51 |
| none/free | 6,112 / 32 / 144 / 6.40 | 6,112 / 112 / 4,562 / 6.43 |
| none/indent | 3,476 / 25 / 117 / 12.02 | 3,475 / 139 / 3,017 / 22.85 |
| none/irrigate | 124 / 0 / 0 / 2.60 | 124 / 0 / 0 / 6.15 |
| none/still | 12,920 / 32 / 113 / 3.66 | 12,921 / 459 / 6,419 / 18.37 |
| total | 31,686 / 1,479 / 25,863 / 24.32 | 31,686 / 3,112 / 170,066 / 34.19 |
| All hold/cut +edit | 961 / 538 / 12,900 / 97.96 | 889 / 640 / 17,719 / 93.45 |
| All hold/cut -edit | 300 / 79 / 1,578 / 53.73 | 303 / 109 / 3,685 / 50.76 |
| All hold/indent +edit | 346 / 102 / 2,953 / 75.22 | 372 / 174 / 7,499 / 100.15 |
| All hold/indent -edit | 1,168 / 179 / 3,360 / 34.77 | 1,206 / 471 / 113,141 / 706.02 |

**Factor and contact work, solver 3.** Factor time is elapsed helper work
observed on swap or cancellation, summed per reporting region step. A job
still pending at the end has no completion time. This work can overlap ticks.
Wait counts are ticks with at least one unfinished job at join, including
discard. Wait duration sums those joins. Compliance time includes building
columns and the dense matrix, projection and active preconditioning setup.
Rows and sweeps are p50 / p95 / max of the largest selected set and total
sweeps per region step with a constraint pass. Repeats count region steps
needing more than one pass. Time statistics and waits are medians of three.
Peak live MiB sums reported panel entries and indices across touched regions
in a tick. This excludes sleeping regions, pending factors, tangent copies,
fronts and contact scratch.

| Episode | Load | Launch / discard | Factor p50 / p95 ms | Σ factor / compliance ms | Wait ticks / Σ ms | Peak live MiB | Dual steps / repeats | Rows | Sweeps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `4c1647b9` | 3.06 | 1115 / 596 | 24.36 / 140.81 | 45,112 / 49,231 | 474 / 6066.1 | 53.2 | 3885 / 259 | 3 / 67 / 1408 | 21 / 64 / 256 |
| `02d3d177` | 5.55 | 1094 / 714 | 19.83 / 46.45 | 22,240 / 7,746 | 626 / 2694.8 | 26.4 | 2025 / 133 | 43 / 56 / 380 | 28 / 64 / 128 |
| `cea67453` | 4.08 | 957 / 624 | 16.75 / 43.50 | 18,257 / 3,335 | 568 / 2450.2 | 22.7 | 2209 / 73 | 16 / 24 / 463 | 41 / 64 / 128 |
| `afa3872c` | 2.96 | 1184 / 633 | 25.63 / 39.06 | 24,773 / 16,320 | 795 / 6205.5 | 19.3 | 458 / 278 | 267 / 486 / 486 | 64 / 64 / 128 |
| `bda8d72f` | 3.00 | 1341 / 757 | 30.79 / 41.59 | 35,960 / 820 | 1135 / 13885.7 | 23.7 | 377 / 32 | 22 / 56 / 100 | 29 / 64 / 145 |
| `94347450` | 2.56 | 80 / 13 | 2.78 / 13.44 | 509 / 84 | 3 / 0.6 | 5.6 | 210 / 2 | 1 / 3 / 25 | 2 / 11 / 119 |

Peak replay RSS across the timed jobs was 1,060.9 MiB for solver 3 on
`4c1647b9` (load 3.06) and 764.1 MiB for 1 on `afa3872c` (3.62).
The 8 GiB whole-app limit remains unmeasured here.

**Hard interval.** For ticks 4300–4800 (loads 3.47 / 3.06), brain took
1,848 → 1,455 rounds and 33,170 → 44,287 component iterations over 501 steps.
Only 228 steps used the dual, with 321 passes. On those steps the free solve
took 25 iterations at the median and 361 at maximum. The mean correction
took 35.77 iterations. The under-ten target fails here. Dura went from 2,075
rounds over 215 steps to 1,203 over 210, with 304 passes on 126 dual steps.
At tick 4717 the original brain needed six 3-iteration predictors followed by
69, 57, 36 and 37 iterations. The changed trajectory used a primal 3 and 24.
Dura at that tick took 8 free and 2 correction iterations on 120 selected rows.

The worst tick in all three solver-3 runs was **4820**, a held indentation.
In the representative run (load 3.06) dura had 33 tool and 2,048 anatomy rows.
The selected set reached 1,408 rows. One free solve took 12 iterations,
64 sweeps predicted pressure and eight corrections took 5, 5, 4, 4, 4, 3, 4
and 2 iterations. Compliance alone took 3,967.1 ms of 4,098.4 ms with zero
factor wait. The repeated dense construction dominates this stall. Faster
factorization alone cannot meet the gate. The next comparisons worth isolating
are a fixed-trajectory cut and blade audit, reuse of reached columns and
principal submatrices during sign changes, and the paper's local topology
update and rotation warping. A different contact discretization such as mortar
would need its own physical validation. No further tuning or default change
was made.

**Replay identities.** Each of the three endpoints matched its own expected
digest. All six original expectations were left intact. Each revision 3 run
also matched the reverse-order two-worker replay with midpoint restore.
The two right columns give full SHA-256 values.

| Episode | Load 1 / 3 | Original | Separate solver-3 expectation |
| --- | --- | --- | --- |
| `4c1647b9` | 3.47 / 3.06 | `93f1938e8ba7f29100bd2dc36eb643122e5591ac7ebc584576947ababc235756` | `5caa40144287440f57fb5b95133615ffd4a3b063837b7db6a91fd6baee22b505` |
| `02d3d177` | 3.58 / 5.55 | `1e624a95ac47c8861fa4b5c9fb29a65f08460eea793c8ba786b2c793e9085378` | `3ce967f15506e8eeddb4b6a3f81ad562bb09de9e9520e6641fad449f763766fd` |
| `cea67453` | 3.72 / 4.08 | `1f0512dce9a7129230459a45dd807380621756152739d4c4cffa65adbcc1543e` | `1724a0640b2ef146e47d886a432aaeb923daffa01d1f743577c74a16c70620e7` |
| `afa3872c` | 3.62 / 2.96 | `c2a73c18a9fb9a969cb0e1b8a33b47bd771122146cc57bb9eb091d148cf68481` | `0ab0ac237711ad5be1e48730f7dadf18a9407707bfbc8ecdc1de121ab06c4346` |
| `bda8d72f` | 3.27 / 3.00 | `3b1edce23661638714451bc9cb2b27ffb26bb2c97d065be03fb48d444c14452e` | `4d85c965459cb83563ebee7251e8d831cff5de4ccede4d99c9881bb649c50c53` |
| `94347450` | 2.86 / 2.56 | `c7b0d883a4bf9c6ab773213d186faa3ec995c1bc68013d6a167bb1a1224002e8` | `42fca1c9a4e47e5d251567def674d555782198fa33fd3dec7a3de4c525a6ebd2` |

##### Over-budget ticks, S10 (December 16)

**Which rows change.** Before changing contact, a scratch copy of the native build
(`7971a742`, one-minute load 1.79 → 3.08, no timings inferred) traced every committed
active-set update and each row's embedding on ticks 4,300–4,800 inclusive. The unpaced
`4c1647b9` replay matched its recorded digest. Per-tick rows and round vectors are in
`s10/probe/stats.json` beside the ordinary replay (`0s` left, `3s` right, `i` interior,
`-1s` anatomy). Counts are for solves only, excluding resting reports.

| Region and source | Posed | Active at solution | Median posed / active on ticks present |
| --- | ---: | ---: | ---: |
| Brain, left placed retractor | 87,079 | 3,749 | 175 / 8 |
| Brain, right surface | 381,929 | 22,285 | 1,146 / 47 |
| Brain, right interior | 5,861 | 1,522 | 2 / 1 |
| Dura, right surface | 9,456 | 242 | 51 / 1 |
| Dura, right interior | 65 | 17 | 3 / 0 |
| Dura, static anatomy | 137,560 | 25,606 | 335 / 73 |

On the brain, right surface samples cluster at 28.9 per nearest corner (largest
Hex8 weight, ties in corner order), 16.2 per element piece, medians of per-tick ratios.
They touch 166 distinct nodes at the median. A row has 0.01621875 N/mm on brain,
437.5 N/mm on dura. Against a full cube of maximum instantaneous modulus the ratios
are 3.125 and 6.25 (25 s/h). Against each occupied piece's equilibrium E h,
E = 9 K μ / (3 K + μ) from its volume-weighted moduli, they span 7.81–4,794 and
6.25–400. These ratios measure stiffness scales only.

Brain had 1,347 changing rounds in 1,848 (median 3 rounds per tick, p95 8).
73 of 95 changes after the six predictors affected at most three rows. Tick 4,716
used irrigation beside the hold. Its 2,394 brain rows included 246
interior rows and 333 active rows overall. Changes by round were
429, 189, 72, 29, 17, 12, 3, 3, 0 and iterations were six threes then 60, 55, 28.
Tick 4,717 changed 272, 114, 60, 25, 13, 10, 2, 2, 1, 2, 0 with six threes then
69, 57, 36, 37, 37. In contrast, tick 4,400's bipolar changed just one row then
none (3, 27 iterations). Dura had 1,860 changing rounds in 2,075 on 215 solves,
median 9 rounds. Its anatomy rows already sample only the corners of source cells.
Reducing tool rows alone cannot remove that cost.

**Decision — FAIL, default unchanged.** [Contact revision 4](simulator-qualification.md#s10-contact-qualification-december-16)
preserves the 20 s hold load but regresses B1 and four tests in the opt-in suite,
still misses mesh refinement and exceeds 0.1 mm soft overlap on five recordings.
After the minimum and area designs failed, work stopped at the comparison.
The area revision is opt-in only. In particular, a change in where the blade
loads tissue changes what gets cut, so a faster trajectory can represent
different work.

**Method.** Native build `1ed5775b`, four workers, same six clean recordings
as S9, serial unpaced `scripts/dev_job.py run --kind replay --wait` jobs.
Run `scripts/native_tick_trace.py RECORDING --replay --repeat 3 --out R.json`
with and without `--law-override contact-4`. The audit passes used
`--audit-penetration` separately. Each speed statistic is the median of three,
using S9's interpolated NumPy percentiles on each `tickMsByRun` series
(the runner's compact summary uses nearest rank). The window is S9's 25 ms
paced model with backlog and no discarded ticks, minimum completions in a
rolling 10 s divided by ten. The model estimates throughput from unpaced execution.
One-minute load is sampled at the end of the three passes. Rounds and CG
iterations are means per tick, summed over regions including idle zeros.

| Episode | Law | Load | Ticks | Tick p50 / p95 / max ms | Over 25 ms | Rounds / CG | Worst ticks/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `4c1647b9` | 1 | 4.37 | 6,313 | 3.81 / 46.76 / 224.57 | 880 | 1.59 / 37.90 | 8.5 |
| `4c1647b9` | 4 | 4.00 | 6,313 | 4.13 / 38.68 / 209.63 | 796 | 1.54 / 35.40 | 15.1 |
| `02d3d177` | 1 | 3.63 | 4,546 | 4.15 / 23.42 / 56.05 | 165 | 1.35 / 27.68 | 39.2 |
| `02d3d177` | 4 | 5.12 | 4,546 | 4.61 / 24.40 / 72.02 | 200 | 1.32 / 31.90 | 38.8 |
| `cea67453` | 1 | 4.79 | 4,469 | 2.78 / 22.34 / 73.24 | 159 | 1.25 / 28.01 | 39.2 |
| `cea67453` | 4 | 4.69 | 4,469 | 2.98 / 22.95 / 73.25 | 159 | 1.23 / 33.44 | 39.4 |
| `afa3872c` | 1 | 3.41 | 8,227 | 2.16 / 19.81 / 60.84 | 246 | 1.08 / 22.83 | 36.3 |
| `afa3872c` | 4 | 3.50 | 8,227 | 2.04 / 20.17 / 57.36 | 272 | 1.03 / 24.99 | 35.0 |
| `bda8d72f` | 1 | 3.30 | 7,194 | 2.70 / 20.29 / 57.25 | 167 | 1.13 / 20.63 | 39.4 |
| `bda8d72f` | 4 | 4.13 | 7,194 | 2.46 / 19.76 / 54.98 | 163 | 0.94 / 19.89 | 39.5 |
| `94347450` | 1 | 3.78 | 937 | 1.51 / 6.42 / 24.02 | 0 | 0.65 / 12.67 | 40.0 |
| `94347450` | 4 | 4.84 | 937 | 1.57 / 7.52 / 25.20 | 1 | 0.66 / 13.60 | 40.0 |

**Classes.** Each entry gives ticks / over 25 ms / total excess ms / p95 ms.
Loads 3.30–4.79 on law 1 and 3.50–5.12 on law 4 apply to this and the decision
table. S9 takes installs first and splits cut by topology change in any region.
The last four rows regroup all held cuts and indents, including installs, by
that same topology flag. Medians of separate totals need not add.

| Class | Law 1 | Law 4 |
| --- | --- | --- |
| hold/cut edit | 905 / 512 / 11,987 / 98.00 | 855 / 487 / 7,500 / 57.73 |
| hold/cut stable | 300 / 82 / 1,841 / 60.74 | 303 / 81 / 776 / 39.64 |
| hold/free | 2,350 / 59 / 751 / 20.44 | 2,341 / 31 / 463 / 18.97 |
| hold/indent | 1,490 / 297 / 6,488 / 44.56 | 1,565 / 332 / 6,884 / 50.66 |
| hold/irrigate | 109 / 0 / 0 / 11.94 | 113 / 4 / 97 / 15.68 |
| hold/still | 1,845 / 13 / 45 / 18.38 | 1,854 / 4 / 51 / 17.69 |
| install | 325 / 162 / 5,240 / 103.15 | 293 / 132 / 2,841 / 70.71 |
| none/cut edit | 1,414 / 363 / 2,597 / 36.65 | 1,409 / 363 / 2,338 / 35.33 |
| none/cut stable | 316 / 24 / 106 / 27.44 | 305 / 22 / 101 / 27.44 |
| none/free | 6,112 / 33 / 145 / 6.49 | 6,111 / 37 / 440 / 6.49 |
| none/indent | 3,476 / 28 / 134 / 12.38 | 3,493 / 38 / 191 / 13.61 |
| none/irrigate | 124 / 0 / 0 / 2.62 | 124 / 0 / 0 / 2.63 |
| none/still | 12,920 / 32 / 111 / 3.92 | 12,920 / 42 / 260 / 4.17 |
| total | 31,686 / 1,624 / 29,678 / 25.29 | 31,686 / 1,580 / 21,856 / 24.98 |
| All hold/cut +edit | 961 / 568 / 14,602 / 106.52 | 878 / 510 / 8,262 / 58.77 |
| All hold/cut -edit | 300 / 82 / 1,841 / 60.74 | 303 / 81 / 776 / 39.64 |
| All hold/indent +edit | 346 / 109 / 3,319 / 79.85 | 340 / 101 / 1,505 / 49.98 |
| All hold/indent -edit | 1,168 / 213 / 4,017 / 38.44 | 1,253 / 259 / 6,131 / 51.56 |

| Gate | Law 1 | Law 4 | Decision |
| --- | --- | --- | --- |
| Every rolling window ≥39.6 ticks/s | 1/6 episodes | 1/6 | FAIL |
| Whole-tick p95 ≤25 ms per episode | 5/6 | 5/6 | FAIL |
| Hold + indent / cut without topology change, zero over budget | 213 / 82 | 259 / 81 | FAIL |
| Hold + indent / cut with topology change, p95 ≤25 ms | 79.85 / 106.52 | 49.98 / 58.77 | FAIL |
| Preserve all original digests, separate repeatable new baselines | 6/6 | 6/6 | PASS |
| No accuracy regression | [original checks](simulator-qualification.md#s10-contact-qualification-december-16) | B1 and other regressions | FAIL |

**What changed.** In `4c1647b9` at loads 4.37 / 4.00, ticks 4,300–4,800,
only 26,187 of 498,169 right-hand candidates reaching the patch stage merged
away (5.3%). Neither hand hit the row budget. Curved and interior support
often stays pointwise. The retractor merged none. The changed motion and
cut field produced *more* brain rows at the median, 873 → 1,086. Brain
rounds fell from 3 / 8 to 2 / 6 (median / p95) and iterations from 49 / 206
to 35 / 118. Dura solved on 215 → 232 ticks and rose from 9 / 18.3 rounds to
12 / 19, with median iterations 190 → 308.5. These comparisons cannot isolate
the predictor from a changed trajectory.

Across all six at the class loads, 162 → 132 installs exceeded budget, with
5,240 → 2,841 ms excess. For 288 → 269 dura installs, median / p95 rounds
were 5 / 11 → 5 / 8. In the median-p95 runs, over-budget installs still spent
a median 25.13 → 21.56 ms in Soft and 10.81 → 10.68 ms in Contact. CG
dominated 121 revision 4 install overruns and 293 held indentation overruns.
Cutting dominated 48 unedited held cut overruns. Reducing tool rows alone
cannot pay for all three.

**Temperature.** In separate audit passes on the last 100 ticks of
`4c1647b9` (loads 3.61 / 3.20), the actual thermal writer into an empty
scratch publication took 0.339 / 0.353 ms on law 1 and 0.347 / 0.360 ms
on law 4 (p50 / p95), at median field sizes 30,967 and 31,078 cells.
The whole native publish stage was 3.772 / 3.962 and 3.775 / 4.002 ms.
The isolated measurement includes row assembly and replacement, excludes
downstream delivery and runs outside the timed tick. It does not establish
the savings from deltas. No publication path changed.

**Baselines.** Every original SHA-256 matched the recorded final bytes on
all three passes. The opt-in baselines in `expected-contact-4.json` also matched
a separate two-worker, reversed-order replay with midpoint restore for each
episode. The original expectations are untouched. `4c1647b9` resumes at world
tick 4,469, so the override preserves its actual clock, deformation and history
and switches future contact only. Tick labels above are relative to replay start.

| Recording | Load 1 / 4 | Original | Contact 4 |
| --- | --- | --- | --- |
| `4c1647b9` | 4.37 / 4.00 | `93f1938e8ba7f29100bd2dc36eb643122e5591ac7ebc584576947ababc235756` | `3f124530ee51952b04a2a8eab965f1cb5578fb768a6744804b5db1edf1f4255d` |
| `02d3d177` | 3.63 / 5.12 | `1e624a95ac47c8861fa4b5c9fb29a65f08460eea793c8ba786b2c793e9085378` | `846383ef5afa14c8be540ec19372561144df16040471619a3f3241f84d6322a7` |
| `cea67453` | 4.79 / 4.69 | `1f0512dce9a7129230459a45dd807380621756152739d4c4cffa65adbcc1543e` | `d4c562b0af4cd99fbfd24320332f0cf51c7bb2f45135e5dae73ff6481abd15a1` |
| `afa3872c` | 3.41 / 3.50 | `c2a73c18a9fb9a969cb0e1b8a33b47bd771122146cc57bb9eb091d148cf68481` | `a3e95e96f5ee0a78a7b9a5c64aa313cd7b28911e0cdc7887bec56eef50880298` |
| `bda8d72f` | 3.30 / 4.13 | `3b1edce23661638714451bc9cb2b27ffb26bb2c97d065be03fb48d444c14452e` | `dd92b908b7c158b1762c501b59775b2676640596cacdf6e4c1324296ecfeae1d` |
| `94347450` | 3.78 / 4.84 | `c7b0d883a4bf9c6ab773213d186faa3ec995c1bc68013d6a167bb1a1224002e8` | `689f14975fd95ef3b4751656b5a2545df4be0a2f72f58c525f0840d990d68f40` |

The local `s10/` output under `testcases/outputs/sandbox-20261214/` has
`speed-1/`, `speed-4/`, the matching `audit-*` data, `tables.py` (imports
S9's classifier and windows), `stages.py` and `heat.py`. Options for a future
unit are to integrate only the compressed part of a moving footprint with
the same force and moment on the mesh, and to solve the dura's anatomy
constraints separately in a coupled preconditioner. Test on identical
prescribed paths first, including the blade stroke and force cap. Profile
cutting and end-to-end thermal delivery independently.

##### Over-budget ticks, S9 (December 15)

**Benchmark rule.** Measure the tick gate on recordings made with the current default laws. Earlier recordings replay
under the law revisions they recorded, so they predate Cutting revisions 7–9, Attach 3 and Grasp 5. Keep them only
to check that digests are preserved. From S9, the benchmark is the lead's clean session of December 15
(`lead/clean2/recordings/`): six episodes of 937 to 8,227 ticks at 1440 × 900 and 1050 × 720. One unpaced pass per
episode was used.

**What ran under a placed hold.** From the retractor's placement at tick 3,940 of `4c1647b9`, every tick was slow.
The cost was the cutting family's tissue heat field, `Thermal::advance`, not failure or separation evaluation:

| Cutting-family step, ticks 4,000 to 6,313 | Total (s) | p50 (ms) |
| --- | ---: | ---: |
| Heat field | 26.6 | 12.9 |
| Failure, including 1.9 s of puncture | 2.3 | 0.07 |
| Fragmentation | 1.0 | — |

The bipolar heats tissue. The diffusion follows every cell to 1e-5 K above ambient, and the cells cool with a
50 s time constant, so the warm field grew from 8,400 cells at tick 4,500 to 31,263 at tick 6,300. Each cell paid
seven ordered-map insertions per tick, about 0.32 µs per warm cell.

**Heat field fix (`c549a400`).** Each face offset's contributions arrive already sorted by target cell. A seven-way merge
therefore adds each cell's contributions in source order, which is the map's order, and walks the keys in ascending
order. Sums, running totals and maxima are the same doubles. The cutting family fell to 9.4 ms at tick 6,000
(18.7 before).

The law, not the solve, keeps the remaining cost proportional to the warm cells. A coarser tracking threshold or a
sparse-to-dense switch would be a declared revision. The temperature publication also rewrites every warm cell each tick
(about 7 ms of publish at tick 6,300); a delta publication belongs to the publication path.

**Spikes.**

- **Attach, ticks 4,586 and 4,716 (238 and 119 ms).** A dura edit beside the hold flooded 137,000 sub-samples
  globally to prove the pieces still reach the far field. Nothing was freed. The global flood visited one sample at a
  time, with a hash lookup per sample and face. `c549a400` keeps the same traversal and early stop, with each cell's
  lookups made once per cell: 238 → 33 ms and 119 → 21 ms. A word-level global flood would not be byte-identical:
  floods share their `seen` set, and an early stop leaves it order-dependent.
- **Cutting at 550 and 204 ms, with publish 101 ms (ticks 6,310 and 6,311).** These do not reproduce in replay:
  19–20 ms before, 10 ms after. Every family was slow at once in the lead's run, so the cause was the machine.
- **Soft beside the hold.** Tick 4,400 had 1,167 rows, 972 of them from the bipolar. Ticks 4,716 and 4,717 had
  2,570 elements, 9–11 rounds and 60–69-iteration full rounds. This is the linear solve, unchanged. S7 and S8 found
  no byte-identical lever there, and S8's solver revision 2 was not faster.

**Class table.** Ticks over 25 ms / summed excess ms over the six episodes, one pass each. Before used the old paths
(`cutting-map-heat,attach-hash-flood`) on the same build. Loads were 3.8–5.1 before and 3.3–6.1 after. All 12 digests
are exact.

| Situation | Before | After | Stage |
| --- | ---: | ---: | --- |
| Hold + cut, edit | 508/12,761 | 519/12,477 | CG (cutting 2,832 → 1,537, attach 318 → 36) |
| Hold + indent | 395/7,492 | 271/6,242 | CG |
| Region install | 165/5,398 | 166/5,196 | CG |
| Cut, edit | 399/3,045 | 362/2,729 | CG, cutting |
| Hold + cut, no edit | 85/2,101 | 87/1,763 | CG |
| Hold + free motion | 189/1,389 | 80/786 | CG (was cutting) |
| Hold alone | 148/359 | 13/64 | — |
| Other | 122/559 | 119/616 | CG |
| Total | 2,011/33,105 | 1,617/29,872 | CG |

| Episode | Ticks | Before: p50/p95/max ms, over 25 | After: p50/p95/max ms, over 25 | Worst paced rolling 10 s |
| --- | ---: | --- | --- | --- |
| `4c1647b9` | 6,313 | 3.6/51.9/291, 1,231 | 4.0/47.1/241, 853 | 8.5 → 8.3/s |
| `02d3d177` | 4,546 | 4.4/23.2/59, 172 | 4.3/23.6/60, 182 | 38.8 → 39.1/s |
| `cea67453` | 4,469 | 2.7/22.0/73, 152 | 2.9/22.8/75, 166 | 39.3 → 39.1/s |
| `afa3872c` | 8,227 | 2.2/20.0/60, 258 | 2.2/20.1/63, 259 | 36.2 → 35.3/s |
| `bda8d72f` | 7,194 | 2.7/20.9/67, 198 | 2.7/19.7/58, 157 | 39.3 → 39.4/s |
| `94347450` | 937 | 1.5/6.7/25, 0 | 1.5/6.4/24, 0 | 40/s |

`test_restore_at_every_tick_of_a_recorded_session` now also spans the hold's placement (`4c1647b9` ticks 3,925–3,965,
solver revisions 1 and 2): 49 passed. Cutting, fluid, grasp, gravity, bone, contact and reference tests: 223 passed.

**Remaining over budget.** The worst window of `4c1647b9` (8.3/s) is the soft solve beside the hold. A cut or the
bipolar works next to it with 1,000 to 2,400 contact rows, 6 to 11 rounds and 50 to 70 iterations per full round on
2,500 elements. Hold at rest, in the heat field, is no longer a class.

Options for the remaining cost:

1. Fewer contact rounds for the bipolar's many rows, which is a declared law or solver change.
2. A faster contraction per iteration (S8), also a declared revision.
3. A thermal tracking threshold, a declared Cutting revision.
4. A delta temperature publication, in the publication path.

##### Over-budget ticks, S8 (December 15)

Same recordings, runner and median-p95 convention as S7; scratch in `s8/`.

**Restore at any tick (stage 0).** A replay that restores before every tick differed first at tick 4,345 of the A4
full1050 episode, in the fluid family only. The fluid's tissue intrusion (the capacity displaced tissue takes from each
liquid cell) was not archived and a restore cleared it. The next tick then saw the intrusion change, woke the pool and
settled cells the uninterrupted run left alone. `370e3b16` archives it as fluid version 3, written only while it is not
empty, so every recorded digest is unchanged.

Every tick's archive is identical across S4 cut, S5 programme ticks 800–1,400 and A4 for both tested restores:
restore before the tick, and a discarded tick followed by a restore. Recorded final digests are reproduced.
`test_restore_at_every_tick_of_a_recorded_session` covers cut ticks 320–420 and A4 ticks 4,330–4,360 under both solver
revisions.

**Cutting family (stage 2).** On the programme's 249 over-budget cut ticks with an edit, the family took 1,361 ms:

| Step | ms |
| --- | ---: |
| `failure()` | 1,262 |
| jaws and fragmentation | 52 |
| bridges | 47 |
| thermal | 0 |
| readout | 0.2 |

`failure()` computed a polar decomposition, strain and eigenvalues for every piece of each region. Its tear test reads
only pieces under a contact row, so the same commit computes only those
(`RESECTIONLAB_REFERENCE_PATHS=cutting-all-strains` restores the former path). Cutting-family totals fell
6,337 → 3,732 ms on the programme, 2,748 → 1,881 on A4 and 2,648 → 2,114 on the cut. Cut ticks with an edit fell
3,049 → 2,666 ms on the programme: removal and kerf booking remain. All digests are unchanged.

**Solver revision 2 (stage 1).** `solverRevision` is a soft parameter (archive version 12, linear law only). It is
declared through the scene input (`RESECTIONLAB_NATIVE_SOFT_SOLVER=2` in `physics_world.soft_input`) and replayed with
`native_tick_trace.py --law-override solver-2`, whose separate baseline is `expected-solver-2.json`.

Revision 1 archives, recordings and digests are unchanged. A rest state is kept when only the solver changes.

Revision 2 has two parts:

- **(a) Deciding rounds.** A probe recorded, in every contact round, the residual at which the round's final set change
  first became visible. Converged full rounds whose set then changed held 8,077 programme iterations and 14,142 A4 iterations.
  Breaking at 1e-3 would save up to 6,606 and 9,295 iterations, with 49 and 26 false alarms. Testing at every decade
  instead was worse (+12 % iterations, +81 % rounds on 500 cut ticks). So rounds without the fixed-iteration predictor
  test their set once, at a relative residual of 1e-3. The step still ends only on a solve converged to 1e-8 whose set
  `update(true)` leaves unchanged; otherwise it is flagged as before.
- **(c) Single-precision V-cycle.** Float copies of the non-coarsest level blocks are summed in double. Outer CG,
  residuals and convergence tests remain double.
- **(b) Krylov recycling: not built.** After a round's set change, the residual is local to the changed rows. The
  previous round's Krylov space was built for another residual, and the [3, 3, 3, 22] pattern leaves 9 short
  predictor directions for most edit ticks.

`soft-solver2-exact-rounds` and `soft-solver2-double-cycle` in `RESECTIONLAB_REFERENCE_PATHS` remove (a) or (c).

Ticks over 25 ms / summed excess ms. Revision 1 and (a)+(c) are median-p95 of three; single parts are one pass. Real-start tests under revision 2 used `RESECTIONLAB_NATIVE_SOFT_SOLVER=2`; synthetic coupons stay on revision 1.
Loads (cut, programme, A4):

- revision 1: 7.73/5.92/4.52
- (a)+(c): 4.75/5.04/4.94
- (a): 6.21/6.48/5.68
- (c): 4.11/3.61/3.17

| Situation | Revision 1 | (a)+(c) | (a) | (c) |
| --- | ---: | ---: | ---: | ---: |
| Cut, edit | 315/1721 | 366/2618 | 316/1746 | 333/2081 |
| Region install | 46/995 | 48/1136 | 48/1032 | 47/1083 |
| Hold + cut, edit | 42/310 | 44/402 | 42/332 | 42/363 |
| Moving without soft rows | 58/296 | 63/380 | 59/322 | 59/381 |
| Hold + free motion | 18/182 | 18/251 | 16/171 | 18/231 |
| Other | 40/190 | 55/264 | 40/186 | 46/240 |
| Total | 519/3694 | 594/5053 | 521/3788 | 545/4379 |

Per recording, p50/p95/max ms and ticks over 25 ms:

| Recording | Revision 1 | (a)+(c) | (a) |
| --- | --- | --- | --- |
| Cut | 4.34/21.54/49.78, 31 | 4.58/22.84/68.37, 44 | 4.43/22.02/50.15, 36 |
| Programme | 7.62/25.72/77.21, 308 | 7.95/27.17/116.41, 348 | 7.74/25.88/80.84, 303 |
| A4 | 2.80/17.58/85.02, 180 | 2.92/18.42/96.36, 202 | 2.82/17.59/93.13, 182 |

CG iterations:

| Recording | Revision 1 | (a)+(c) | (a) |
| --- | ---: | ---: | ---: |
| Cut | 27,260 | 28,122 | 27,275 |
| Programme | 140,053 | 138,457 | 135,729 |
| A4 | 171,520 | 175,283 | 171,393 |

Brain cut ticks with an edit averaged 74.1 → 78.0 → 74.0 iterations and 3.68 → 3.71 → 3.71 rounds on the programme.
The paced A4 model's worst rolling 10 s window was 387 ticks (38.7/s) under revision 1 and 381 (38.1/s) under (a)+(c),
both ending at tick 410.

**Accuracy evidence (revision 2, two worlds in lockstep on every tick).**

| Recording | Max displacement difference (largest displacement) | Max row-force difference (largest force) |
| --- | --- | --- |
| Cut | 3.0e-7 mm (6.44 mm) | 1.4e-10 N |
| Programme | 1.6e-6 mm (5.54 mm) | 1.8e-10 N (2.9e-3 N) |
| A4 | 2.9e-6 mm (5.94 mm) | 1.7e-10 N (2.7e-3 N) |

- Declared band: 1e-5 mm and 1e-6 N, well below one sub-sample (0.17 mm) and the force resolution of the rows.
- The contact rows were identical on every tick.
- Every revision 1 and revision 2 solve reached the declared 1e-8 relative residual (worst 9.9997e-9 and 9.9998e-9).
  The step-acceptance criterion applies unchanged, with zero unconverged ticks under both revisions.
- Revision 2 gives one digest across three passes, two workers, reversed task order and a mid-session restore on each
  recording.

**Decision.** Revision 2 should not become the default:

| Row | Result |
| --- | --- |
| Accuracy in the band | PASS |
| Determinism (1–4 workers, order, restore) | PASS |
| Every-tick restore | PASS |
| Tests under revision 2 | FAIL: 153 passed, 1 failed (`test_intact_start_off_plan_scalp_incisions_pass_by_pass[120.0-2.79]`: the second scalpel pass ends 1.8 mm shallower than the first; it passes under revision 1) |
| Edit tick toward an ordinary tick (about 12 iterations, one round) | FAIL: 74 → 78 (a+c), 74 (a) |
| Excess at most half of 4,006 ms | FAIL: 5,053 (a+c), 3,788 (a) |
| Programme p95 ≤ 25 ms | FAIL: 27.17 (a+c), 25.88 (a) |
| No paced rolling window below 39.6/s | FAIL: 38.1/s |

(a) is neutral: 3 % fewer iterations on the programme only. (c) alone (545/4,379; iterations 28,176, 142,781 and 175,381; worst rolling window 38.6/s) is a net loss: per-round float copies and conversion cost
more than the halved block traffic saves; blocks of these regions stay cache-resident.

**Installs (stage 3).** Under (a) the dura's install ticks are unchanged (48/1,032 against 46/995 ms). Its full rounds
mostly change their set only at the converged end, where no earlier test can see the change. The 79 ms first settle is
unchanged.

**Remaining over budget, with options:**

- Brain cut ticks with an edit: about 74 iterations over 3.7 rounds on the programme, and the cutting family's remaining
  removal step.
- Installs.
- Hold ticks.

All are CG time per iteration × iterations. A faster contraction is left (S7 measured 0.59 per iteration):

- a stronger smoother, such as Chebyshev degree 3–4 or one Gauss-Seidel sweep on the finest level;
- exact level-1 Galerkin products in place of the rotated reference projections.

Each of these would itself be a declared revision measured by `--law-override`.

##### Over-budget ticks, S7 (December 15)

Same recordings, runner and median-p95 convention as S6; scratch in `s7/`. The S6 baseline reran on `cd536c9c`
at loads 4.33/4.82/5.03 to 573 ticks over 25 ms and 4,760 excess ms (S6: 559/4,603), with all digests equal.

**Cut with a topology change.** A probe build timed each V-cycle level and setup part on these ticks (S5 programme,
257 ticks, 9,313 iterations). The preconditioner is not weaker after an edit:

- The contraction per iteration matches ordinary single-round solves (log10 −0.23 to −0.25 against −0.22 to −0.24).
- So does the cost: about 0.31 ms per iteration at 3,300 nodes. Level-0 products already stream their blocks at about 165 GB/s.
- The Chebyshev bound 8 lies 12 % above λmax(D⁻¹A) = 7.14 (60 power steps). A rigorous block-Gershgorin bound exceeds 8 on every level.
- One worker costs 1.4–2.2× more per iteration, so synchronisation is not the cost either.

An edit tick costs more because its solve starts further from the solution: initial relative residual 0.04–0.7
after the warm start against 1e-4 to 1e-5. It also runs more rounds: about 4 per tick, of which about 3 are three-iteration predictor
restarts, then one or two full solves of 16–41 iterations. That is about 36 iterations per tick, against 12 on an ordinary tick.
Fewer iterations would change the bytes and need a declared solver revision; see options below.

What an edit tick spent outside the solve was the soft-row scan: 4.8 ms per tick (1,245 ms over 257 ticks). Any edit
inside the active elements' box, and any tool motion, rescanned the whole box. `f0b068e4` visits only the voxel box of the
capsules' reach (the eight corners of each capsule's RAS box, plus one cell), with the same cells in the same order.

**Moving without soft rows.** `f0b068e4` also culls each sweep substep's admissibility test exactly:

- Clearance is 1-Lipschitz, and a pose is a rigid image of a reference pose. A sample can therefore fail only once the tool's
  motion bound |dx| + θ(|p − x_R| + |dx|) reaches its slack at the reference (CULL_EPS_MM = 1e-6).
- Only 3.5 % of sample tests still need a clearance evaluation. The reference is renewed when more than a quarter do.

What remained was fresh gathers (about 950 of 1,055 ms). A tool sliding within a chunk of its target gathered afresh
for every chunk. S6's cover is exact for any travel up to a chunk, and `332348bd` reads it on every chunk after the first.
Substep and sample counts are unchanged.

Old paths: `RESECTIONLAB_REFERENCE_PATHS=contact-full-scan,contact-full-admissible,contact-long-cover` (the app episode
with all three replays to its digest).

Ticks over 25 ms / summed excess ms, median-p95 pass. Loads (cut, programme, app):
4.33/4.82/5.03 → 4.19/3.73/3.55 → 2.68/4.27/3.87 → 4.39/4.17/4.45.

| Situation | Baseline | Scan | Sweep cull | Cover | Main stage |
| --- | ---: | ---: | ---: | ---: | --- |
| Cut, edit | 329/1963 | 329/1792 | 321/1737 | 326/1766 | CG, cutting |
| Region install | 45/1012 | 45/1005 | 46/979 | 45/1187 | CG (dura rounds), dura first settle |
| Moving without soft rows | 88/995 | 88/1001 | 83/657 | 61/366 | Stiff sweep, CG |
| Hold + cut, edit | 42/333 | 42/319 | 42/311 | 44/332 | CG |
| Hold + free motion | 24/247 | 17/156 | 16/158 | 16/163 | CG |
| Hold alone | 12/71 | 12/63 | 11/61 | 12/70 | CG |
| Other | 33/139 | 28/133 | 28/111 | 30/123 | CG |
| Total | 573/4760 | 561/4469 | 547/4013 | 534/4006 | CG |

Over 25 ms by recording: 34/331/208 → 38/309/187. Summed iterations and rounds are unchanged; all 12 digests match.
The install row's last column includes one noisy 226 ms instance of tick 917. The paced model of the app episode
misses the first fixed 10 s window by one tick (395). Its worst rolling window holds 387 ticks (38.7/s), ending at tick 410:
302 of 369 excess ms are brain cut ticks with a topology change.

**Remaining over budget, with options:**

- **Cut ticks with a topology change (CG, cutting family 7 ms):** cutting is outside this unit. Solver options all need a
  declared, opt-in solver revision replayed by override:
  - a single-precision copy of the level matrices for the V-cycle (about 72 % of CG streams them);
  - Krylov recycling across contact rounds (round systems differ by a few rank terms);
  - inexact solves of the full rounds until the active set settles, with a final round to 1e-8.
- **Installs:** the dura's 6–10 full contact rounds of about 45 iterations on 200–300 elements, and its first settle
  (79 ms on two ticks).
- **Holds:** CG.

##### Native frame delivery, A2 (December 14)

With `RESSECTIONLAB_EPISODE_LATENCY=1`, the [stream record](episode-stream-contract.md#preparation-and-reader-backpressure)
now separates record encoding, queue wait, binary writes, Electron relay, renderer receipt and fence.
Add `--cpu-profile` to a hidden Sandbox session to save `profile-session.cpuprofile` at a 4 ms sampling interval.
The renderer time at profile start is in `live.json` under `profile.startedRenderer`. Garbage collection
estimates below use sampled time. Long tasks and stage spans overlap.

In S5's first 1440 × 900 Reset the renderer did not consume a FIELD. Electron's delivery timeout is
5,000 ms. The renderer's detach cleared a pending FIELD before its scheduled flush, and the flush then
returned without releasing it. This prevented sending the terminal FIELD and END while the renderer
waited for the episode result. The regression test delivers a FIELD, detaches before that task, then
delivers another. Only the second was released before the repair. A native owner discarding its display
now also releases queued and in-flight deliveries in main. END, JSON outcomes and the stop result
still drain. The historic trace lacks the discarded sequence and cannot apportion the remaining
4.1 s of that Reset.

**Before the display changes**

The hidden 1440 × 900 baseline exercised a–g and x (120 s requested, 129.5 active, no Reset).
Indicative after three retries, load 5.61, swap 3,839 MiB. The engine was native. The fluid and
return steps failed. Of 110 inputs, 30 matched, 50 were unexplained and none lost. Slow intervals
are the union of the slowest 5% of matches, two removals at 311 and 324 ms. The first two columns
are the lowest FPS and most stale ten seconds. Times below are p95 ms unless marked otherwise.

| Stage | Hold 30–40 s | Hold 20–30 s | Slow inputs |
| --- | ---: | ---: | ---: |
| Fenced fps / stale frames | 25.7 / 89 | 32.7 / 279 | — |
| Tick / publisher ingest / FIELD encode | 113.6 / 10.5 / 6.9 | 97.8 / 5.6 / 4.9 | 68.4 / 3.4 / 11.3 |
| Deformation / wall / pia encode | 2.83 / 5.87 / 0.13 | 2.44 / 2.58 / 0.08 | 3.90 / 6.81 / 0.23 |
| Deformation / wall / pia bytes | 519816 / 40368 / 33456 | 490752 / 16328 / 36784 | 303488 / 15176 / 41888 |
| Writer depth / wait / write | 3 / 136 / 3.98 | 0 / 2.09 / 2.00 | 0 / 0.32 / 1.36 |
| Relay wait / synchronous send | 0.01 / 0.23 | 9.68 / 0.22 | 22.64 / 0.25 |
| FIELD flush / deformation overlay / wall merge | 6.2 / 2.9 / 1.2 | 6.5 / 3.4 / 0.7 | 5.2 / 2.6 / 1.7 |
| Install / accepted surfaces (field build) | 70.1 / 31.4 (15.2) | 56.1 / 25.4 (13.5) | 62.9 / 18.4 (9.6) |
| Native deformation / sheets / cavity | 7.0 / 17.7 / 3.9 | 5.1 / 15.3 / 6.2 | 3.2 / 14.8 / 9.0 |
| Band worker / wall / weld / pia | 69.7 / 48 / 0 / 0 | 37.9 / 24.5 / 1.1 / 6.7 | 35.9 / 14.2 / 1.1 / 6.8 |
| Frame CPU / submit to fence | 8.6 / 109.4 | 6.8 / 60.5 | 71.9 / 59.1 |
| Long tasks (overlap install) / sampled GC ms total | 32 (18) / 174 | 24 (23) / 236 | 2 (2) / 5 |

Across the run 54 ticks skipped publication, 2,509 FIELD ticks coalesced, 1,311 FIELDs were
relayed and 232 band and 834 pose builds applied, none rejected as stale. No head cut rebuild
was observed. Body transport, films and liquid surface/floor took 0.3, 0.8 and 0.1 ms p95.
Record decode was 0.1 ms p95. The writer peaked at depth 19 and a 1,272 ms write.
For the two slow inputs, mailbox to tick took 58–100 ms, tick 30–68, effect to FIELD 6–143,
FIELD to apply 2–8, ready to frame start 74–77, frame CPU 5 and fence 10–12.
The last two rows of the table cover all frames/tasks during those waits, including unrelated work.

**Native displacement application**

In that baseline 983 head poses moved between one and 489 vertices per pose but scanned every sheet,
including both bone surfaces. The head pass took 13.44 s and the independent registered-surface
pass 11.23 s of 33.08 s installing views. The [native viewer](../desktop/src/viewer/README.md#native-world-liquid-wounds-bodies-and-deforming-sheets-unit-d2)
now shares the numeric displacement keys between these passes, restores disappearing support and
visits head bins with a full normal stencil. Registered surfaces evaluate residuals on demand.
The native sheet test checks every float32 position and normal against a full pass across seams,
changes of support, inherited geometry and reset. The registered-surface test compares all displayed
attributes and bounds with the ordinary path through a changing rigid guard and removal ledger.

**Native publisher and pipe**

The baseline had a 19-frame writer queue during a 1.27 s binary write. A separate delivery
queue per native episode now supersedes only unsent snapshots, with one POSE and one cumulative
FIELD waiting at most. END drains both. A blocked writer test offers 101 poses and 100 fields,
then verifies both latest samples in publication order and the exact counts superseded.
Stable keyed columns now pass unchanged through ingest and encoding. A 60-revision test with
replacements, sparse updates, signed zeros, additions and erasures compares every record byte
with the full key join and checks that retained snapshots never change.

**Input accounting**

The original S5 archives have the first effect but no individual fenced hands. Every one
of the 47 / 59 unexplained inputs at 1440 / 1050 falls in these groups. The counts do not
retroactively credit any of them.

| S5 first evidence | 1440 | 1050 | What the original rule could miss |
| --- | ---: | ---: | --- |
| Accepted place | 15 | 18 | Placement had motion but no tool-state flag |
| Exchange | 14 | 14 | Withdrawn hand first visible after the next goal |
| Activate / deactivate | 4 | 2 | Accepted latch without an explicit tool-state flag |
| Apply, liquid changed | 2 | 2 | No liquid test |
| Apply, motion without removal or liquid | 2 | 4 | No motion test on apply |
| Hold / grasp with removal | 0 | 3 | Removal checked only on cutting goals |
| Grasp with motion, release | 0 | 2 | No visible motion or release established |
| Move with motion | 8 | 8 | No eligible fenced change established |
| Move or withdraw at zero reported displacement | 0 | 5 | Insertion or rotation unknown |
| Force-limited withdraw at zero displacement | 0 | 1 | No stationary cap test |
| Move and cancel without an effect at harvest | 2 | 0 | Key-up was read before final outcomes drained |

A2's first trace has the fences. All 50 unexplained inputs had an effect row. In their windows,
38 had only invisible hands (25 moves, five placements, four withdrawals, two exchanges, one
release, one liquid apply) and one move had no fence. The other 11 are meter candidates. Three
placements were visible, four exchanges first appeared after placement, one move was first
drawn after completion, one hold removed material and one hold and one apply moved without
removal. The baseline cannot distinguish a parked mesh from an off-screen tip or certify a
pending instrument's mesh. Some of these are real display misses even with perfect accounting.

The [native effect record](episode-stream-contract.md#input-effect-evidence) now lets the meter
verify a pose retained through cancellation. A later move cannot supply the earlier input's effect.
Native placement and activation still require a changed, visible hand. A withdrawn exchange waits
for a matching visible mesh and expires at the next exchange. Any removal needs its own settled
wall and liquid needs a changed drawing. The end harvest waits for the terminal events. A cap
with motion, a hidden hand or a missing fence stays unexplained without evidence of another effect.

**Synchronous depth probes**

In the baseline 9.46 s of CPU profile samples had `firstSurfaceHit` on the stack.
Ten of the 32 long tasks in the slowest window overlapped no install or flush and were
dominated by depth probes. Most sampled intersections came through ordinary Three meshes.
The native-only [picking path](../desktop/src/viewer/README.md#native-world-liquid-wounds-bodies-and-deforming-sheets-unit-d2)
now rejects runs of faces outside the ray and records the entire call as `native-surface-ray`.
The picking test compares the complete ordered hits, including coincident objects, after a
position change, an index change, a layer change and a custom raycast.

**Preparing the next wall during a fence**

In the 1440 baseline 221 of 232 worker builds had been queued. In 217 the previous install
had already returned on receipt. Queue wait for these 221 was 14.2 / 44.2 ms median / p95.
An experiment started the next native band during that interval and recorded
`queued-band-prefetch`. Newer demand counted as stale immediately. In the second short
run 142 of 157 such builds were superseded, taking 1,425 worker ms. Fourteen installed
builds could overlap at most 94 ms of queue time in total. One request has no separate
completion in the trace. The experiment was removed before confirmation. The newest
complete successor waits until admission as before. Superseded builds remain instrumented.

**Session teardown**

In the first follow-up the native run ended cleanly but the Sandbox restarted its idle
episode during the terminal harvest. The hidden session now clears the run intent when
stopping the last native episode and waits for the renderer to finish processing its endpoint
before teardown. This sends no pause command and changes no measured window or Reset.

**Registered surface follow-up**

In the first follow-up the CPU profile attributed 13.0 s to registered surfaces, including 6.1 s
in the rest sampler and its cell lookup. Caching all eight corners plus six weights per touched
vertex was a poor trade. On a 12,800-vertex sheet with 35,200 rows the raw pass went from 0.95
to 1.28 ms and the moving pass from 6.88 to 5.74 ms (median over 50 iterations). That cache was
discarded. The retained native path checks the per-view cache first, avoids enumerating two
large deformation dictionaries to establish that they differ and skips unused work on raw vertices.

**Late prefetch replies**

A delayed worker test reproduced a held slot left occupied after a newer result arrived
following admission. The successor inherits all pending native edits, and the superseded build
is now logged and its slot freed. The test compares the tile attributes, indices, visibility and
clip with a fresh installation before checking that another prefetch can start.

**Liquid in the second follow-up**

The second short run retained 31.5 mm³ of liquid after the return, where the first retained none.
In its lowest-FPS window (100–110 s, 21.1 FPS) all 54 long tasks overlapped installation. The
liquid and floor stage alone took 57.2 ms p95. The CPU profile attributed 6.1 s to the film
builder and its two probe helpers. Native tiled floors now probe the same cells before copying
triangle records for the coat. The complete wall still counts against the pre-existing limit,
the supported film still receives the whole floor and no filtered result is cached across ledgers.

**Indexed film corners**

The first full 1440 × 900 confirmation still spent 33.7 sampled CPU seconds in the wet coat,
9.8 in its decimal position key. The native reader now shares indexed corners within a tile
and computes that key once per vertex. A synthetic wet 8,450-triangle floor went from
43.4 ms to 19.8 ms (ten warm samples, upper median). The test compares the resulting colours,
normals, positions and attached cells with the ordinary full-floor reader.

**Repeat measurements**

All runs were hidden on the prepared Sandbox start at 40 Hz, seed 20261203, with the
episode latency trace and a renderer CPU profile. The Reset-only run omitted the CPU
profile. Commands use the [N2 protocol](#the-session-programme-on-the-native-world-n2-december-14) with
`RESECTIONLAB_SANDBOX_WORLD=native`. The three short runs requested 120 s and
`--steps a,b,c,d,e,f,g,x`. Full runs requested 300 s without a step filter. No native
confirmation used the stale-source override. The harness's “unrecorded” label concerns
the separate `--record` option. The native recorder wrote the scene, baseline, commands and
final state for each full-programme episode. Replays used the exact extension from their respective
sessions. No digest was rebaselined.

All measurements are **indicative**. Load or swap remained above the quiet limits after
three retries. Compare individual costs with care. The shared solver changed between
iterations and the real controls reached different holds, liquid states and camera views.
Each programme followed the states the engine reached.

| 1440 × 900 short session | Baseline | First follow-up | Second follow-up |
| --- | ---: | ---: | ---: |
| Initial load / swap MiB | 5.61 / 3839 | 4.50 / 4752 | 3.21 / 4637 |
| Ingest / FIELD encode p95 ms | 3.83 / 4.11 | 1.34 / 2.07 | 0.97 / 1.67 |
| Deformation / wall encode p95 ms | 1.79 / 3.52 | 0.36 / 1.99 | 0.59 / 1.28 |
| Native deformation / sheets p95 ms | 4.2 / 15.2 | 0.2 / 0.7 | 0.2 / 1.0 |
| Registered surfaces / field build p95 ms | 22.7 / 11.1 | 14.1 / 2.4 | 11.3 / 2.0 |
| Total install / fence p95 ms | 51.3 / 52.3 | 21.5 / 27.1 | 66.0 / 32.2 |
| Depth probe sampled seconds | 9.46 | 12.73 | 1.08 |
| Completed FPS / lowest window | 35.33 / 25.7 | 45.61 / 26.4 | 38.77 / 21.1 |
| Matched p50 / p95 ms | 77 / 311 | 72 / 384 | 73 / 413 |
| Unexplained / inputs (none lost) | 50 / 110 | 32 / 95 | 6 / 99 |
| Stale / completed | 1035 / 4647 | 1640 / 5536 | 847 / 4981 |

The first follow-up replaced 26 POSEs and 14 FIELDs before writing. More work reached
the renderer, with 271 field deliveries and 114 installs in the 20–30 s window versus
201 and 86 before. Stale frames rose there from 279 to 382. The second run used the
faster probe, the registered-surface follow-up and the speculative build experiment.
It failed to form a hold but reached liquid. Only one long task was attributed to a probe.

**Full programmes before sharing film corners**

Both sizes missed the return to site A. Neither lost an input. The 1440 and 1050 runs
included four and five native episodes. All 11,945 and 11,509 ticks respectively were
joined to replay by episode and revision. All nine digests matched exactly.

| Measure | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: |
| Initial load / swap MiB | 6.52 / 3263 | 4.79 / 3760 |
| Replay initial load / swap MiB | 4.05 / 3752 | 4.36 / 3736 |
| Live tick p50 / p95 ms | 5.37 / 28.71 | 10.48 / 33.83 |
| Replay tick p50 / p95 ms | 4.79 / 25.53 | 9.62 / 30.15 |
| Simulation rate / worst window | 1.00 / 0.85 | 1.00 / 0.78 |
| FPS / worst window | 45.87 / 30.6 | 43.02 / 22.9 |
| Input p50 / p95 ms | 177.9 / 2033.2 | 75.9 / 835.8 |
| Unexplained / inputs | 88 / 251 | 17 / 213 |
| Stale / completed | 3009 / 13762 | 2948 / 12412 |
| Reset to visible ms | 855, 721 | 912, 699, 1062 |
| Renderer working set slope MiB/min | +160.98 | +84.30 |
| Liquid and floor p95 ms, session / worst FPS window | 28.2 / 58.3 | 28.6 / 48.6 |

Of the unexplained inputs, 60 / 8 had an off-screen tip, 24 / 5 a hidden mesh,
two / one no matching pose change, one / two a fence without the requested change,
one / zero no eligible fence and zero / one a mismatch between installed and accepted
hands. The 1440 low-FPS window had replay p95 21.37 ms and install p95 90.3 ms.
Its low-rate window had replay p95 42.88 ms, including soft mechanics p95 36.21 ms.
At 1050 the worst FPS window had replay p95 28.31 ms and install p95 67.4 ms.

**Ten warmed Resets**

At 1440 × 900, load 4.90 and swap 3760 MiB, `--reset-cycles 10` ran one warm-up and
ten identical cut and Reset cycles. The eleven checks each showed 600 initially empty
cells, zero removed sub-samples, no holds and the same baseline digest. Warm-up took
898 ms. Subsequent visible times in ms were 752, 780, 827, 819, 803, 741, 754, 781,
855 and 791. The median was 786 ms, maximum 855 ms. All twelve episodes were native.
The fixed cycles finished after 144 s. The separate full-session duration check reported
incomplete against the 300 s budget and the harness exited nonzero. These measurements
use the completed cycle rows only.

Total physical footprint grew from 4140.3 to 4173.2 MiB after warm-up (+32.9 MiB),
including renderer 2214 to 2236 MiB. Relative to cycle one, growth was 104.9 MiB.
The warm-up comparison is inside the 100 MiB target but that alternative starting
point is outside it. Renderer working-set slope was −86.78 MiB/min over 113.18 s,
shorter than the 120 s required for the memory gate.

**Final native confirmations**

The two hidden 300 s programmes used the same binary. The figures below use the
summariser's actual windows including probes. “NOT MEASURED” remains the recorded
status where a qualifying run was absent. The input counts follow the order applied,
superseded, cancelled, refused, no effect by law, unexplained and lost. The linearly interpolated raw tick
percentiles pool every tick across the recorded episodes. The rate report instead
aggregates one-second summaries. The replay columns cover the same revisions unpaced.

| Measure | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: |
| Initial load / swap MiB | 8.17 / 3696 | 9.29 / 3680 |
| Replay initial load / swap MiB | 6.43 / 3656 | 5.73 / 3616 |
| Episodes / replayed ticks | 5 / 11903 | 4 / 12559 |
| Programme | a✓ b✓ c✓ d✓ e✓ f✓ g✗ h✓ i✓ j✓ x✓ / resets 3/3 / hold brain_retractor · FAIL | a✓ b✓ c✓ d✓ e✓ f✓ g✗ h✓ i✓ j✓ x✓ / resets 2/3 / hold brain_retractor · FAIL |
| Session ticks/s / rate / minimum rate | 40.06 / 1 / 0.73 · FAIL | 40.05 / 1 / 0.8 · FAIL |
| Live p50 / p95 ms, raw ticks | 11.63 / 37.21 | 4.93 / 33.56 |
| Live p95 ms, rate summaries | 53.58 | 54.03 |
| Replay p50 / p95 ms | 11.34 / 33.8 | 4.52 / 30.07 |
| Owed ticks p95 / max / slope per min | 128 / 153 / 5.49 · FAIL | 48 / 192 / 5.25 · FAIL |
| Completed FPS / worst | 41.26 / 23.2 · FAIL | 40.57 / 28.7 · FAIL |
| Input p50 / p95 / max ms | 77.8 / 1271.3 / 3432.7 · FAIL | 89.8 / 753 / 3406.8 · FAIL |
| Input counts | 145 / 4 / 39 / 2 / 4 / 15 / 0 · FAIL | 181 / 3 / 44 / 1 / 3 / 17 / 0 · FAIL |
| Stale / completed | 3297 / 12321 · FAIL | 2577 / 12796 · FAIL |
| MiB/min renderer / GPU / main / sidecar | 74.68 / 0.57 / 9.44 / 11.67 · FAIL | -2.17 / -35.67 / -9.39 / -8.92 · NOT MEASURED |
| Removal / hold / liquid / further cut | PASS / PASS / PASS / NOT MEASURED | PASS / PASS / PASS / NOT MEASURED |
| Reset baseline and visible times in ms | 817, 766, 1099 · PASS | 869, 790 · PASS |

**Reading the misses**

Each final episode reached a clean stop. Both runs used the native writer and matched the
recorded digest exactly for each episode. A health ping after teardown logged “Local research
engine is not running” after saving the results. No extra idle episode started. The 1440 run
missed site A by 3.6 and 8.2 mm on its two returns. At 1050 those distances were 3.6 and 6.0 mm.
The second size reached two of the three scheduled Resets. A return cut was not assessed at
either size. The three completed Resets at 1440 and two at 1050 each passed the baseline check.

Every one of the 15 / 17 unexplained inputs had an engine effect. None were lost or silently
credited as superseded. The counts below are by the last unmet condition in the frame matcher.

| Missing visible evidence | 1440 | 1050 |
| --- | ---: | ---: |
| Placement with tip off screen | 6 | 8 |
| Mesh hidden on move | 2 | 2 |
| Mesh hidden on activation, deactivation or release | 3 | 3 |
| Mesh hidden on withdrawal | 1 | 0 |
| Mounted instrument did not agree with the accepted placement | 1 | 1 |
| Apply with `NOT_YET_NATIVE` and motion below 0.001 mm | 1 | 1 |
| Accepted move with zero reported displacement and no qualifying pose change | 1 | 2 |

The first five rows are display misses under the visibility rule. The last two have no
demonstrable visible response. A motion flag without a visible change and a zero displacement
without an explicit disposition both stay unexplained.

At 1440 the slowest eight matches comprised four exchanges, three moves and a withdrawal.
For all seven exchanges and moves, every earlier eligible frame had a hidden mesh or an
off-screen tip. Before the 3,433 ms withdrawal there were 134 visible frames following an
initial force limit. First POSE publication took at most 1.1 ms after the effect, yet reaching
the pose that was visibly drawn took up to 3,363 ms. At 1050 the slowest ten matches were
two withdrawals, two exchanges and six removals. The 3,407 ms withdrawal began at a force
limit, with 196 intervening visible frames. The exchanges waited for visibility. For the
removals, the longest consumption-to-effect interval was 1,864 ms and the longest
effect-to-FIELD interval 846 ms. FIELD to apply took at most 4.1 ms in that group.

The publisher coalesced 5,329 / 6,315 FIELD ticks and skipped one publication per size.
The writer superseded 37 / 95 unsent POSEs and 6 / 15 FIELDs. No completed band was
superseded in either final session. The native head sheet, body and wet-film stages run on
the renderer thread. Head, pia, wall and weld entries in the band row refer to worker
phases. A missing phase cannot be timed. The final wet stage reached 20.8 / 19.3 ms p95
after the earlier 28.2 / 28.6 ms. Changing workloads preclude attributing that entire
difference to corner sharing.

In the 1440 hold window at 110–120 s both sides missed their budgets. Replay p95
was 40.06 ms, with soft mechanics at 23.13 ms. Viewer installation took 52 ms,
including the wet stage at 30.5 ms, and submission to fence took 70.1 ms. At 280–290 s,
the most stale window, 266 FIELD deliveries led to 120 viewer installs. Worker p95
was 36 ms and replay p95 39.55 ms. Neither the newest complete field nor its fence
could routinely finish within a 25 ms interval.

At 1050 the lowest-FPS window (210–220 s) was display limited. Replay p95 was
19.10 ms but the band worker took 82.8 ms, the view waited 138.5 ms and submission
to fence took 36.8 ms. At 60–70 s, the most stale window, 290 FIELD deliveries and
76 viewer installs coincided with a 50.4 ms fence p95. Replay p95 was 27.37 ms.
The slowest simulation window (250–260 s) was engine limited, with replay p95
63.07 ms and contact p95 42.26 ms. Further work on visible response needs to
distinguish hand visibility and contact-limited motion from waiting for the
complete wall and film. Faster binary writes alone cannot address those delays.

**Per-stage record**

The first window is the lowest FPS and the second has the most stale frames. Slow inputs
combine the intervals of the slowest 5% of matched inputs, counting a shared interval
once. Durations are p95 ms at each stage, including the main-to-renderer wait, and
are not additive. The stage tables use nearest-rank percentiles. For each named field the five values are encode ms, wire bytes,
decode ms, merge ms and overlay ms. A dash means no sample. Rounded zero denotes
work below the tracing resolution. Counts use each stage's own clock, so receipt or
installation can cross a window boundary. Viewer installs include pose-only reapplications.
The synchronous send includes Electron's clone cost. Long-task attribution uses the
largest overlapping measured stage, then the sampled stack. GC is sampled total ms.

**Baseline including per-field wire costs**

| Stage | Session | hold 30–40 s | hold 20–30 s | Slow inputs |
| --- | ---: | ---: | ---: | ---: |
| Publisher samples / skipped / waiting for ack | 5271 / 54 / 2509 | 187 / 0 / 76 | 206 / 0 / 0 | 23 / 0 / 12 |
| FIELD built / relayed / received / viewer installs | 1436 / 1311 / 1307 / 1010 | 111 / 87 / 86 / 64 | 206 / 200 / 201 / 86 | 11 / 12 / 12 / 6 |
| Tick / publisher ingest / FIELD encode | 52.75 / 3.83 / 4.11 | 113.6 / 10.49 / 6.88 | 97.79 / 5.57 / 4.86 | 68.39 / 3.42 / 11.33 |
| FIELD bytes / pending / mailbox depth | 532224 / 2 / 0 | 564392 / 7 / 0 | 519504 / 2 / 0 | 361040 / 1 / 0 |
| Writer depth / wait / write | 0 / 0.65 / 0.53 | 3 / 136.08 / 3.98 | 0 / 2.09 / 2.0 | 0 / 0.32 / 1.35 |
| Relay wait / send / main receipt to renderer | 0.01 / 0.15 / 46.17 | 0.01 / 0.23 / 47.8 | 9.68 / 0.22 / 43.63 | 22.64 / 0.25 / 109.88 |
| FIELD flush / view queue | 5.4 / 65.1 | 6.2 / 44.8 | 6.5 / 43.4 | 5.2 / 23.3 |
| Install / accepted surfaces / field build | 51.3 / 22.7 / 11.1 | 70.1 / 31.4 / 15.2 | 56.1 / 25.4 / 13.5 | 62.9 / 18.4 / 9.6 |
| Native deformation / sheets / cavity | 4.2 / 15.2 / 4.7 | 7 / 17.7 / 3.9 | 5.1 / 15.3 / 6.2 | 3.2 / 14.8 / 9 |
| Body pose / films / liquid record / floor | 0.3 / 0.8 / 0.1 / 0.1 | 0.5 / 1.1 / 0.1 / 0.2 | 0.5 / 0.5 / 0.1 / 0.1 | 0.3 / 0.2 / 0.1 / 0.1 |
| Shared pia / wall rows / depth probe | 1.6 / 2.2 / — | 1.4 / 3.2 / — | 1.4 / 3.2 / — | 1.5 / 1.3 / — |
| Band / superseded / reposed / speculative (counts) | 232 / 0 / 834 / 0 | 32 / 0 / 32 / 0 | 86 / 0 / 10 / 0 | 6 / 0 / 2 / 0 |
| Band / wall / weld / head / pia / tissue | 86.1 / 44.2 / 4.8 / — / 22.9 / 11.8 | 69.7 / 48 / 0 / — / 0 / 9.0 | 37.9 / 24.5 / 1.1 / — / 6.7 / 7.3 | 35.9 / 14.2 / 1.1 / — / 6.8 / 7.2 |
| Frame CPU / submit to fence | 5.9 / 52.3 | 8.6 / 109.4 | 6.8 / 60.5 | 71.9 / 59.1 |
| Long tasks / install / probe / sampled GC ms | 221 / 73 / 46 / 1010 | 32 / 18 / 10 / 174 | 24 / 23 / 0 / 236 | 2 / 2 / 0 / 5 |
| sourcePialBoundaryV1 | 0.09 / 52880 / 0.1 / 0.1 / 0 | 0.13 / 33456 / 0.1 / 0 / 0 | 0.08 / 36784 / 0.1 / 0.1 / 0 | 0.23 / 41888 / 0.1 / 0.1 / 0 |
| removed | 0.32 / 56 / 0.1 / 0.1 / 0 | — | 0.07 / 56 / 0 / 0 / 0 | 0.08 / 56 / 0 / 0 / 0 |
| moved | — | — | — | — |
| deformation | 1.79 / 519816 / 0.1 / 0.1 / 2.3 | 2.83 / 519816 / 0.1 / 0.2 / 2.9 | 2.44 / 490752 / 0.1 / 0.1 / 3.4 | 3.89 / 303488 / 0.3 / 0.2 / 2.6 |
| fluid | 0.01 / 48 / 0 / 0 / 0 | — | — | — |
| materialBoundaryV1 | 3.52 / 28136 / 0.1 / 0.8 / 0 | 5.87 / 40368 / 0.1 / 1.2 / 0 | 2.57 / 16328 / 0.1 / 0.7 / 0 | 6.81 / 15176 / 0.1 / 1.7 / 0 |
| fluidSpeciesV1 | 0.0 / 48 / 0 / 0 / 0 | — | — | — |
| woundsV1 | 0.0 / 48 / 0 / 0 / 0 | — | — | — |
| coagulationV1 | 0.02 / 48 / 0 / 0.1 / 0.1 | — | — | — |
| rigidBodies | 0.08 / 264 / 0.1 / 0.1 / 0 | — | 0.05 / 264 / 0 / 0 / 0 | — |
| detachedCells | 1.13 / 112 / 0 / 0 / 0 | — | 1.13 / 96 / 0 / 0 / 0 | — |
| temperatureV1 | 0.0 / 48 / 0 / 0 / 0 | — | — | — |


**1440 × 900**

| Stage | Session | hold 110–120 s | hold 280–290 s | Slow inputs |
| --- | ---: | ---: | ---: | ---: |
| Publisher samples / skipped / waiting for ack | 11912 / 1 / 5329 | 290 / 0 / 34 | 300 / 0 / 35 | 465 / 0 / 260 |
| FIELD built / relayed / received / viewer installs | 4960 / 4827 / 4823 / 3269 | 256 / 232 / 232 / 56 | 265 / 265 / 266 / 120 | 205 / 205 / 207 / 217 |
| Tick / publisher ingest / FIELD encode | 37.22 / 1.22 / 1.79 | 47.07 / 1.89 / 2.25 | 48.74 / 1.41 / 2.51 | 19.49 / 0.85 / 0.32 |
| FIELD bytes / pending / mailbox depth | 594784 / 1 / 0 | 591088 / 2 / 0 | 599784 / 1 / 0 | 362304 / 1 / 0 |
| Writer depth / wait / write | 0 / 0.13 / 0.29 | 0 / 0.17 / 0.46 | 0 / 0.24 / 0.49 | 0 / 0.11 / 0.21 |
| Relay wait / send / main receipt to renderer | 0.01 / 0.17 / 22.92 | 14.06 / 0.21 / 70.55 | 0.01 / 0.22 / 21.31 | 0.0 / 0.13 / 4.74 |
| FIELD flush / view queue | 5.5 / 45.9 | 9.3 / 35.4 | 4.5 / 35.4 | 3.9 / 27.6 |
| Install / accepted surfaces / field build | 39.1 / 12.2 / 2.5 | 52 / 12.3 / 2.6 | 21.4 / 12.9 / 2.6 | 14.5 / 8.6 / 1.4 |
| Native deformation / sheets / cavity | 0.3 / 0.9 / 4.6 | 0.3 / 0.5 / 35.2 | 0.3 / 0.3 / 3.6 | 0.2 / 0.6 / 0.7 |
| Body pose / films / liquid record / floor | 0.1 / 0.5 / 2.9 / 20.8 | 0.2 / 0.5 / 3.2 / 30.5 | 0.1 / 0.6 / 0.1 / 0.1 | 0.1 / — / 2.6 / 0.2 |
| Shared pia / wall rows / depth probe | 1.3 / 0.7 / 17.2 | 1.4 / 3.6 / — | 1.1 / 0.3 / — | 1.1 / 0 / — |
| Band / superseded / reposed / speculative (counts) | 834 / 0 / 2605 / 0 | 48 / 0 / 8 / 0 | 110 / 0 / 11 / 0 | 0 / 0 / 209 / 0 |
| Band / wall / weld / head / pia / tissue | 42.3 / 24.0 / 2.4 / — / 12.7 / 7.4 | 40.3 / 29.6 / 0 / — / 0 / 8.5 | 36 / 25.6 / 0 / — / 0 / 6.2 | — / — / — / — / — / — |
| Frame CPU / submit to fence | 4.5 / 32.5 | 25.8 / 70.1 | 4.4 / 34.5 | 3.8 / 27.4 |
| Long tasks / install / probe / sampled GC ms | 64 / 27 / 8 / 3776 | 18 / 18 / 0 / 246 | 1 / 1 / 0 / 220 | 0 / 0 / 0 / 107 |
| sourcePialBoundaryV1 | 0.08 / 47280 / 0.1 / 0.1 / 0 | 0.04 / 40960 / 0 / 0 / 0 | 0.05 / 36992 / 0 / 0 / 0 | 0.06 / 32672 / 0 / 0 / 0 |
| removed | 0.09 / 2448 / 0 / 0.1 / 0.1 | — | — | — |
| moved | — | — | — | — |
| deformation | 0.43 / 575336 / 0.1 / 0.1 / 1.9 | 0.23 / 573128 / 0.2 / 0.2 / 2.1 | 0.22 / 575336 / 0.1 / 0.1 / 2.7 | 0.13 / 328768 / 0.1 / 0.1 / 1.2 |
| fluid | 0.09 / 1056 / 0 / 0 / 0.1 | 0.15 / 1080 / 0 / 0.1 / 0.1 | — | 0.03 / 928 / 0 / 0 / 0.1 |
| materialBoundaryV1 | 1.6 / 13584 / 0.1 / 0.7 / 0 | 1.68 / 14888 / 0.1 / 0.7 / 0 | 2.24 / 13736 / 0.1 / 0.8 / 0 | — |
| fluidSpeciesV1 | 0.06 / 2400 / 0 / 0 / 0 | 0.11 / 2456 / 0 / 0 / 0 | — | 0.02 / 2096 / 0 / 0 / 0 |
| woundsV1 | 0.0 / 48 / 0 / 0 / 0 | — | — | — |
| coagulationV1 | 0.13 / 4080 / 0.1 / 0.1 / 0 | — | — | — |
| rigidBodies | 0.05 / 1024 / 0 / 0 / 0 | — | — | — |
| detachedCells | 0.05 / 224 / 0 / 0.1 / 0.1 | — | — | — |
| temperatureV1 | 0.09 / 9456 / 0 / 0 / 0 | — | — | — |


**1050 × 720**

| Stage | Session | bipolar 210–220 s | hold-cut 60–70 s | Slow inputs |
| --- | ---: | ---: | ---: | ---: |
| Publisher samples / skipped / waiting for ack | 12568 / 1 / 6315 | 402 / 0 / 267 | 401 / 0 / 71 | 517 / 0 / 286 |
| FIELD built / relayed / received / viewer installs | 4731 / 4501 / 4498 / 3441 | 135 / 131 / 132 / 108 | 330 / 290 / 290 / 76 | 231 / 220 / 220 / 185 |
| Tick / publisher ingest / FIELD encode | 33.57 / 1.18 / 1.84 | 22.21 / 0.98 / 1.45 | 29.18 / 2.37 / 2.02 | 35.68 / 1.25 / 1.97 |
| FIELD bytes / pending / mailbox depth | 548792 / 1 / 0 | 291368 / 2 / 0 | 512184 / 3 / 0 | 404832 / 1 / 0 |
| Writer depth / wait / write | 0 / 0.14 / 0.26 | 1 / 0.21 / 0.19 | 0 / 0.14 / 0.3 | 0 / 0.11 / 0.26 |
| Relay wait / send / main receipt to renderer | 0.01 / 0.14 / 35.27 | 0.01 / 0.11 / 33.26 | 0.01 / 0.19 / 71.55 | 0.01 / 0.13 / 43.95 |
| FIELD flush / view queue | 5.9 / 53.5 | 4.8 / 138.5 | 3.7 / 53.7 | 6.8 / 75.3 |
| Install / accepted surfaces / field build | 33.3 / 10.6 / 2.2 | 27.4 / 8.1 / 1.1 | 37.1 / 12.3 / 2.1 | 32.1 / 9.5 / 1.5 |
| Native deformation / sheets / cavity | 0.2 / 1 / 10.8 | 0.2 / 0.7 / 13.6 | 0.2 / 0.6 / 6.3 | 0.2 / 1 / 17.4 |
| Body pose / films / liquid record / floor | 0.1 / 0.6 / 4.1 / 19.3 | 0.1 / 0.2 / 1.5 / 12.7 | 0.2 / 0.2 / 0.1 / 0.1 | 0.1 / 0.4 / 4.2 / 14 |
| Shared pia / wall rows / depth probe | 1.3 / 1.4 / 17.4 | 1.3 / 1.9 / 14.1 | 1.2 / 1.4 / 13.8 | 1.3 / 2.4 / 16.2 |
| Band / superseded / reposed / speculative (counts) | 527 / 0 / 2805 / 0 | 8 / 0 / 100 / 0 | 54 / 0 / 25 / 0 | 18 / 0 / 178 / 0 |
| Band / wall / weld / head / pia / tissue | 60.4 / 27.9 / 6.4 / 14.7 / 25.9 / 7.0 | 82.8 / 35.0 / 5.7 / — / 26.2 / 8.2 | 26.5 / 18.9 / 0.9 / — / 3 / 5.9 | 68.3 / 25.8 / 9.3 / — / 34.5 / 9.8 |
| Frame CPU / submit to fence | 21.8 / 33.9 | 23.2 / 36.8 | 36.8 / 50.4 | 22.6 / 34.7 |
| Long tasks / install / probe / sampled GC ms | 66 / 35 / 2 / 4037 | 0 / 0 / 0 / 160 | 1 / 1 / 0 / 124 | 5 / 5 / 0 / 111 |
| sourcePialBoundaryV1 | 0.07 / 41888 / 0.1 / 0.1 / 0 | 0.05 / 40784 / 0.1 / 0.1 / 0 | 0.06 / 41568 / 0.1 / 0.1 / 0 | 0.07 / 40160 / 0.1 / 0.1 / 0 |
| removed | 0.09 / 56 / 0 / 0.1 / 0.1 | — | 0.09 / 56 / 0 / 0.1 / 0 | 0.07 / 56 / 0.1 / 0 / 0 |
| moved | — | — | — | — |
| deformation | 0.53 / 508840 / 0.1 / 0.1 / 1.7 | 0.14 / 235840 / 0.1 / 0.1 / 0.9 | 0.89 / 480056 / 0.1 / 0.1 / 1.7 | 0.23 / 348144 / 0.1 / 0.1 / 1.4 |
| fluid | 0.12 / 2016 / 0.1 / 0.1 / 0.1 | 0.09 / 1992 / 0.1 / 0.1 / 0.1 | — | 0.11 / 2152 / 0 / 0.1 / 0.1 |
| materialBoundaryV1 | 1.56 / 14448 / 0 / 0.7 / 0 | 1.57 / 14160 / 0 / 0.6 / 0 | 1.13 / 13448 / 0 / 0.6 / 0 | 2.06 / 13448 / 0 / 0.7 / 0 |
| fluidSpeciesV1 | 0.09 / 4640 / 0 / 0.1 / 0.1 | 0.08 / 4584 / 0 / 0.1 / 0.1 | — | 0.09 / 4952 / 0 / 0.1 / 0.1 |
| woundsV1 | 0.0 / 48 / 0 / 0 / 0 | — | — | — |
| coagulationV1 | 0.16 / 3768 / 0.2 / 0.1 / 0.1 | — | — | — |
| rigidBodies | 0.05 / 264 / 0 / 0.1 / 0 | — | 0.04 / 264 / 0 / 0 / 0 | — |
| detachedCells | 0.53 / 688 / 0.1 / 0 / 0.1 | — | 0.03 / 64 / 0 / 0 / 0 | — |
| temperatureV1 | 0.13 / 8728 / 0 / 0 / 0 | — | — | — |

**Reproduction and scope**

The hidden session summaries, retry logs, individual input classifications and live-to-replay
joins are in `testcases/outputs/sandbox-20261214/a2/`. The run names are `baseline`,
`local`, `ray`, `final1440` and `final1050` (before corner sharing), `resets`, then `coat1440`
and `coat1050` (final). The corresponding trace and profile in `runs/`, engine recordings in
`recordings/`, per-tick reports in `replays/` and build snapshots in `ext/` are under
`qc/sandbox-20261214/a2/` on the owner's data drive. Reproduction on the matching native
build uses `scripts/native_tick_trace.py RECORDING --out R.json --replay` for each episode.
Load, swap and process working sets are properties of the measurement machine. The renderer
slope includes profiling and retained evidence. It does not by itself identify a leak.

The Python-engine episode keeps its FIFO and normal acknowledgement. Native display paths
require the native view or record, and the meter's new matches require the native engine.
The shared unchanged-key branch is covered by byte comparisons with a fresh join. The
viewer checks compare geometry, shading attributes, clip, picks and film attachments.
The full desktop checks passed 457 main-process, 1,059 renderer and 788 viewer tests.
The native episode, world and stream checks passed 62 tests. TypeScript and Vite built
successfully. These are software checks on a research prototype.

##### Native FIELD delivery and visible response, A3 (December 15)

Hidden PTNT_9458, 1440 × 900, seed 20261203, 120 s requested, steps a–g and x.
All runs here are indicative. Use the one-minute load and swap in each row for all
measurements with that run name. The programme missed removal at B in all three runs.
The return failed in first. None qualifies.

| Run | Load start → end | Swap MiB start → end | Matched / inputs | p50 / p95 ms | Stale / fenced | Older wall at POSE / compared | Worst 10 s FPS |
| --- | --- | --- | --- | --- | --- | --- | --- |
| before | 2.32 → 3.87 | 1965 → 1965 | 94 / 128 | 79.5 / 900.6 | 801 / 4952 | 569 / 4951 | 23.3 |
| first | 6.18 → 3.21 | 1957 → 1957 | 89 / 126 | 75.4 / 557.5 | 402 / 5497 | 438 / 5496 | 32.8 |
| second | 2.96 → 3.31 | 1941 → 1941 | 93 / 126 | 90.2 / 557.6 | 396 / 5063 | 675 / 5062 | 28.4 |

With an uninterrupted stream of superseding cuts the accepted wall could reach a
fence but already owe another edit. The first covering publication took 2.5 ms p95
for cuts before, the gap to the settled sample 1090.5 ms. With [one outstanding
sample](episode-stream-contract.md#preparation-and-reader-backpressure), the same
spans were 71.1 and 0 ms. First-run exchanges still waited for insertion and
projection into view. The longest exchange mounted the right mesh at 96 ms, inserted
at 181 ms and entered view at 1220 ms. The camera, placements, goal speeds,
physics, liquid and visibility criteria are unchanged. The new wall check compares
the native wall revision at the drawn POSE even before FIELD receipt. It detected
9 older walls without a stale marker before, 286 in first and 503 in second.
Both checks fail. Backpressure alone shifts some waiting upstream.

Second keeps the wet coat program and shares interpolation work within each
native FIELD. Wall pose across all traced updates took 6.5/7.8 ms vs 13.5/15.2
before. Profile samples in getProgramInfoLog fell from 5938 to 223 ms total.
Of the five slowest visible responses, four were exchanges. For the slowest,
six candidate frames had a hidden mesh and 27 an offscreen tip. Match p95
still fails. There were four unexplained inputs and none lost. The worst
window ran at 30.29 ticks/s. A further experiment could build surfaces in
parallel with tick publication, keyed to the corresponding POSE, and test
a visible approach with the operators. Neither hiding a wall mismatch nor
counting an unseen tip would answer these gates.

The session summarizer reads the adjacent latency trace. Values below are nearest-rank
p50/p95 ms per winning input, including waits for later POSE or FIELD. Class n is
the number of responses. Encode is within publication, worker and install overlap
other spans, and missing timings have no value. Small negative cross-clock spans
are alignment error. Each row uses the machine readings above.

| Run, class, n | Intent | IPC | Mailbox | Tick | Effect | First publish | Later FIELD | Later POSE | Encode | Pipe | Relay | Apply or admit | Worker | Install | Ready to frame | Submit | Fence | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| before move 53 | 3.1/138.6 | -1.4/0.1 | 10.4/25.4 | 5.5/21.8 | 0/0 | -0.7/0.1 | — | 0/399.2 | 0.1/0.1 | 1.9/2.8 | 0.3/5.9 | 0.1/0.2 | — | — | 6.5/20.5 | 3.4/22 | 21.9/47.4 | 62.8/459.3 |
| before cut 13 | 16.4/91.4 | -0.8/-0.1 | 11.3/84.2 | 30.9/68.7 | 0/0 | 1.3/2.5 | 107.0/1090.5 | — | 0.9/1.4 | 1.4/2.6 | 0.3/89.3 | 2.2/4.6 | 10.9/59.4 | 49.8/53.5 | 81.1/177.2 | 21.9/55.1 | 20.9/27.2 | 375.2/1371.9 |
| before exchange 6 | 0/0 | -1.4/-0.4 | 13.9/21.2 | 3/4.2 | 0/0 | -0.9/0.5 | — | 528.3/1174.2 | 0.0/0.1 | 1.6/2.7 | 0.1/1.7 | 0.1/0.2 | — | — | 8.4/21.4 | 11.1/12.1 | 21.5/36.6 | 584.7/1239.8 |
| before place 9 | 0/0 | -1.1/-0.2 | 18.6/25.9 | 3/6.0 | 0/0 | -0.7/0.5 | — | 0/29.4 | 0.0/0.1 | 1.6/3.0 | 1.1/5.3 | 0.1/0.2 | — | — | 8/22.1 | 4.5/12.1 | 21.5/24.1 | 68/80.9 |
| before withdraw 11 | 0/0 | -1.3/-0.3 | 30.3/102.4 | 14/99.4 | 0/0 | -0.4/0.2 | — | 0/45.8 | 0.1/0.1 | 1.8/3.0 | 0.8/17.8 | 0.1/0.2 | — | — | 2.9/51.5 | 3.4/22.9 | 22/64.2 | 149.8/296.2 |
| before hold 1 | 0.4/0.4 | -0.8/-0.8 | 36.4/36.4 | 17.7/17.7 | 20.9/20.9 | 1.9/1.9 | 254.7/254.7 | — | 0.5/0.5 | 1.1/1.1 | 0.2/0.2 | 0.7/0.7 | — | 24.2/24.2 | 97.2/97.2 | 3.5/3.5 | 20.9/20.9 | 454.8/454.8 |
| before irrigate 1 | 0.3/0.3 | -1.1/-1.1 | 25.6/25.6 | 9.2/9.2 | 0/0 | 31.9/31.9 | 0/0 | — | 0.4/0.4 | 1.5/1.5 | 1.4/1.4 | 4.9/4.9 | — | 46.3/46.3 | 50.5/50.5 | 25.9/25.9 | 21.9/21.9 | 172/172 |
| before all 94 | 0.4/65.7 | -1.3/0.0 | 12.8/84.2 | 6.0/68.7 | 0/0 | -0.6/2.0 | 107.0/1090.5 | 0/551.8 | 0.1/0.9 | 1.7/2.9 | 0.3/7.1 | 0.1/3.6 | 10.9/59.4 | 46.3/53.5 | 8.4/140.4 | 3.6/45.4 | 21.5/43.2 | 79.5/900.6 |
| first move 55 | 6.5/43.7 | -1.4/-0.0 | 7.3/27.1 | 3.9/22.0 | 0/0 | -0.8/0.1 | — | 0/405.5 | 0.1/0.1 | 1.9/3.0 | 0.2/6.3 | 0.1/0.2 | — | — | 10.1/21.6 | 3.3/6 | 20.9/31.7 | 68.5/460.5 |
| first cut 8 | 0.9/94.5 | -0.9/-0.0 | 19.3/69.0 | 23.3/46.8 | 0/0 | 35.4/71.1 | 0/0 | — | 1.5/1.9 | 0.8/2.5 | 0.7/4.7 | 1.7/3.6 | 21.9/87.2 | 30.1/47 | 61.7/126.3 | 4.5/52.2 | 20.3/21.6 | 213.1/307.9 |
| first exchange 6 | 0/0 | -1.4/-0.4 | 14.8/26.7 | 2.9/4.5 | 0/0 | -0.8/0.6 | — | 501.9/1175.9 | 0.1/0.1 | 1.6/8.4 | 0.1/8.7 | 0.1/0.1 | — | — | 11.9/19.4 | 4.2/12.6 | 20.9/22.5 | 557.5/1243 |
| first place 8 | 0/0 | -1.2/-0.3 | 20.6/28.3 | 2.9/5.5 | 0/0 | -0.7/0.4 | — | 0/25.0 | 0.0/0.1 | 1.5/2.9 | 0.2/16.8 | 0.1/0.2 | — | — | 6/19.4 | 3.6/12.6 | 20.7/27.5 | 61.5/86.4 |
| first withdraw 10 | 0/0 | -1.3/-0.4 | 15.6/99.7 | 6.7/98.6 | 0/0 | -0.5/0.1 | — | 0/29.7 | 0.1/0.1 | 1.6/2.9 | 0.1/12.7 | 0/0.1 | — | — | 7/24.1 | 3.2/3.7 | 21.5/45.8 | 75.4/237.8 |
| first hold 1 | 0.4/0.4 | -0.8/-0.8 | 8.5/8.5 | 39.1/39.1 | 0/0 | 1.9/1.9 | 0/0 | — | 1.2/1.2 | 1.2/1.2 | 0.6/0.6 | 1.4/1.4 | 38.2/38.2 | 26.1/26.1 | 66.8/66.8 | 4.3/4.3 | 21.3/21.3 | 144.6/144.6 |
| first irrigate 1 | 1.1/1.1 | -1.1/-1.1 | 1.9/1.9 | 4.9/4.9 | 0/0 | 34.5/34.5 | 0/0 | — | 0.2/0.2 | 2.2/2.2 | 3.5/3.5 | 3.7/3.7 | — | 48.9/48.9 | 53.8/53.8 | 26.4/26.4 | 21.9/21.9 | 152.7/152.7 |
| first all 89 | 0.3/42.3 | -1.2/-0.0 | 12.1/48.1 | 4.9/38.6 | 0/0 | -0.6/35.4 | 0/0 | 0/505.6 | 0.1/1.5 | 1.7/3.0 | 0.2/7.7 | 0.1/2.1 | 28.7/87.2 | 30.1/48.9 | 10.6/66.8 | 3.4/12.6 | 20.9/34.6 | 75.4/557.5 |
| second move 54 | 3.5/60.4 | 1.0/1.4 | 10.2/26.6 | 6.2/42.5 | 0/0 | 1.1/1.8 | — | 0/398.2 | 0.1/0.1 | -0.5/0.1 | 0.2/14.8 | 0.1/0.2 | — | — | 7.3/41.6 | 3.3/4.5 | 21.7/49.5 | 81.4/467.3 |
| second cut 13 | 1.1/80 | 0.7/1.3 | 29.6/72.1 | 28.9/83.9 | 0/0 | 86.1/245.3 | 0/0 | — | 1.5/2.4 | -0.2/0.1 | 0.4/3.7 | 2/11.5 | 43.3/72.4 | 41.3/63 | 76.4/121.5 | 39.7/69.6 | 20.9/25.1 | 308.6/503.7 |
| second exchange 6 | 0/0 | 0.8/1.4 | 11.6/20.4 | 3.5/4.4 | 0/0 | 0.9/1.6 | — | 502.0/1145.2 | 0.0/0.1 | -0.6/0.1 | 1.6/19.3 | 0.1/0.2 | — | — | 2.6/19.7 | 4.1/12.7 | 21.4/45.9 | 557.6/1232.5 |
| second place 8 | 0/0 | 0.7/1.4 | 16.0/32.1 | 1.6/6.2 | 0/0 | 0.8/1.3 | — | 0/20.8 | 0.0/0.1 | -0.5/0.1 | 1.2/15.7 | 0.1/0.2 | — | — | 5.6/18.7 | 3.3/12.7 | 21/41.9 | 63.2/77.4 |
| second withdraw 10 | 0/0 | 0.8/1.4 | 4.3/28.4 | 8.0/35.8 | 0/0 | 1.2/1.5 | — | 0/35.3 | 0.0/0.1 | -0.4/-0.1 | 0.1/5.8 | 0/0.2 | — | — | 8.7/20.4 | 3.1/4.4 | 20.6/52.6 | 56.2/133.1 |
| second hold 1 | 0.4/0.4 | 0.6/0.6 | 0.8/0.8 | 11.6/11.6 | 16.8/16.8 | 36.0/36.0 | 0/0 | — | 1.2/1.2 | -0.2/-0.2 | 0.2/0.2 | 1.4/1.4 | 19.9/19.9 | 21.6/21.6 | 43.8/43.8 | 3.7/3.7 | 15.3/15.3 | 130.3/130.3 |
| second irrigate 1 | 1.2/1.2 | 0.8/0.8 | 8.9/8.9 | 10.2/10.2 | 0/0 | 77.6/77.6 | 0/0 | — | 0.2/0.2 | -0.4/-0.4 | 0.3/0.3 | 2.9/2.9 | — | 45.6/45.6 | 53.2/53.2 | 24.4/24.4 | 22.1/22.1 | 201.1/201.1 |
| second all 93 | 0.3/59 | 0.9/1.4 | 12.0/41.5 | 6.5/45.7 | 0/0 | 1.2/116.9 | 0/0 | 0/506.6 | 0.1/1.9 | -0.5/0.1 | 0.3/15.0 | 0.1/4.2 | 35.1/72.4 | 41.3/63 | 12.9/81.4 | 3.4/46.1 | 21.5/45.9 | 90.2/557.6 |

**Deep contact.** The earlier V5 commands and load readings were unavailable.
In a new hidden 1440 × 900 comparison the same steering script advanced at
1.5 mm/s into the last of three cuts for a 12 s window and continued for
a separate instrumented sample. The baseline Vite build read the two viewer
modules from d1fee395. Both builds used the same native binary and FIELD rule.
No pass, surface, material detail or sample was removed. Frame rate counts GPU
completions. The stale column separately counts flags at submission. All deep
submissions had contact. Times in this table are p50/p95 ms. The first run is
indicative. This path does not reproduce the much slower V5 baseline.

| Sample | 1 min load | Swap MiB | Submitted, flagged | Worst 10 s FPS | Frame interval | Render CPU | Wall pose | Viewer install |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| depthBase | 2.23 → 3.09 | 1941 | 526, 115 | 42.3 | 13.9/59.2 | 2.2/3.2 | 8.9/18.2 | 31.4/50.5 |
| depth1 | 2.28 → 2.77 | 1941 | 582, 124 | 47.0 | 14.2/50.4 | 2.2/3.1 | 4.4/7.4 | 23.3/40.3 |

Both runs ended with an unmatched opening (one wall loop, none welded).
They establish throughput under this load, not successful closure of the rim.

**Memory.** The hidden session was retaining the action verifier's separate
practicePerformance scene history alongside the session meter. No session
gate reads that history. Native sessions stop the duplicate recorder after
startup. The episode meter still receives every frame, GPU fence and input.
To reproduce the separate diagnostic use `--duration 240 --reset-cycles 3
--heap-snapshots`. This snapshots the renderer after the warm-up and final
cycle, forces collection and marks the result indicative. Read the physical
footprints from the run without snapshots. A fixed cycle count can finish
before the requested duration and fail the full-programme check.

At load 2.66 → 2.63, swap 1941 MiB (heap), retained snapshot self-size rose
860.24 → 867.41 MiB. There were 2048 additional copies each of the verifier
frame, camera, resource, draw and allocation records. ArrayBuffer backing
bytes stayed exactly 719544116. Field-stage and input traces are intentional
session evidence and also grow. At each settled Reset there were 811 WebGL
geometries, 39 textures and two decoded bases, 1017 KiB. Worker tissue
columns peaked at 844428 bytes and returned to zero. The publisher's shared
columns peaked at 4074816 bytes and finished at 1040924. Main process heap
ranged from 7.3 to 29.9 MiB. This comparison cannot attribute all changes
in process working sets to live JS objects.

The local native row deletion test also found a stored projection surviving
a dropped pia-only row on the older ray path. Deletion now retires the
projection and dependent tiles. An empty rebuilt rim releases its tissue
columns. The test checks the worker's front, rim and tissue counts after all
rows retire. This was separate from the live gap-row path.

**Final contact and withdrawn stills.** Hidden native PTNT_9458, same
prepared field and world clock, three CUSA tracks to 10 mm from the start
along the tool axis. The first two join. The last advances under a 0.55 mm/s
steering request. Each size has a separate 12 s contact window and a 3 s
draw diagnostic. There was no reduction in anatomy, pass count or resolution.
An earlier axial camera looked into the shaft and a lateral view hit the skull.
The results below use the visible approach at 24° and azimuth 75°.
The load and swap in the column heading apply to every entry, times in ms
p50/p95. The smaller size is indicative.

| Contact measure | 1440 × 900, load 2.87 → 2.97, swap 1941 MiB | 1050 × 720, load 3.24 → 3.68, swap 1941 MiB |
| --- | --- | --- |
| Contact / submitted, stale flag | 627 / 627, 106 | 633 / 633, 107 |
| Worst 10 s completed FPS | 46.9 | 47.5 |
| Frame interval | 15.1/41.3 | 14.9/41.0 |
| Viewer install, wall pose | 23.5/27.5, 6.5/8.0 | 23.7/28.5, 6.5/8.5 |
| Render CPU, whole-frame GPU | 2.4/3.3, 7.19/10.22 | 2.4/3.3, 7.01/9.81 |
| Wall draws CPU, GPU | 0.2/0.3, 8.81/13.17 | 0.2/0.4, 6.97/9.14 |
| Rim | 0/0.1, 4.14/6.08 | 0/0, 3.32/4.75 |
| Pial patch | 0/0.1, 1.04/1.35 | 0/0.1, 0.69/0.94 |
| Pial source | 0/0, 3.64/6.17 | 0/0, 2.91/4.05 |
| Shadow | 0.1/0.2, 0.55/0.80 | 0.1/0.2, 0.52/0.96 |
| Transmission | No transmitting draws | No transmitting draws |
| Orthographic post to screen | 0/0.1, 4.77/7.14 | 0/0.1, 3.53/6.38 |
| Other draws | 1/1.2, 8.92/10.81 | 1/1.3, 6.31/8.75 |
| Deep vertices, inverted faces | 24913, 0 | 24913, 0 |
| Missing rim samples, welded loops | 0/275, 2/2 | 0/275, 2/2 |

Draw CPU covers renderBufferDirect. GPU elapsed queries rotate one category
per sampled frame over consecutive draw groups. Timers perturb GPU scheduling
and can include overlapping work. Even one group can exceed the uninterrupted
whole-frame measurement. Do not sum them. CPU zeros are below timer precision.
The throughput result includes stale frames. Frame freshness still fails.

The saved stills are under `testcases/outputs/sandbox-20261214/a3/{1440x900,1050x720}/`.
Both withdrawn states have inserted and contact false. In both sizes, compared
with the corresponding V4 stills, `inspect.png` still reads as red-pink floor
inside tan edges, smoother and lighter here, with a scalloped left edge.
In `profile.png` the shaded wall descends to a red floor as before, with visible
terracing on the left. In `deep.png` the grey shaft enters the right opening
and hides its own tip. It is difficult to judge depth from that image alone.

The original V5 trajectory was unavailable. These captures cannot verify the
exact historical failures. A synthetic displacement kink inverted a weld with
altitude 6% of its longest edge. The normal test now protects it and the 12%
case while leaving a correctly oriented 15% case unchanged. The incomplete-row
test keeps the original distance misses visible and tests nearby signed support
for shading. It does not manufacture signed distances.

**Ten warmed Resets and the repeat diagnostic.** An engine check before
the first accepted pose was too early. The second snapshot run (load
3.62 → 5.92, swap 1941 MiB) still added 2104 copies of the scene metrics.
The first ten-Reset run (4.34 → 3.80, swap 1941 MiB) confirmed the unwanted
trace was still recording. Its last sample had over 7500 frames. Moving
the check to the first accepted pose held that count at 50 in the repeat
diagnostic (3.93 → 3.86, swap 1941 MiB). Snapshot self-size rose from
859.04 to 862.85 MiB, about half the previous growth. Backing stores
stayed at 719548912 bytes. These profiles are indicative.

The final `--reset-cycles 10` check used normal collection and no snapshots.
1440 × 900, load 2.62 → 3.84, swap 1941 MiB throughout, indicative.
All twelve episodes were native. Each return showed the baseline digest,
600 initially empty cells, zero removed sub-samples and no holds. The
action verifier stayed at 49 startup frames. None of the session inputs
was unexplained or lost. Total includes main and utility. Delta is against
the warm-up, all memory in MiB.

| Cycle | Visible ms | Renderer | GPU | Sidecar | Total | Delta |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | 833 | 2352 | 1243 | 1150 | 4870.2 | 0.0 |
| 1 | 794 | 1959 | 1255 | 1047 | 4363.2 | -507.0 |
| 2 | 706 | 1926 | 1245 | 834 | 4105.2 | -765.0 |
| 3 | 726 | 2225 | 1240 | 844 | 4409.1 | -461.1 |
| 4 | 728 | 1992 | 1241 | 849 | 4185.1 | -685.1 |
| 5 | 773 | 1913 | 1255 | 731 | 4001.1 | -869.1 |
| 6 | 766 | 2105 | 1244 | 734 | 4184.1 | -686.1 |
| 7 | 746 | 2015 | 1240 | 735 | 4092.1 | -778.1 |
| 8 | 723 | 1879 | 1251 | 737 | 3973.1 | -897.1 |
| 9 | 732 | 1748 | 1253 | 745 | 3853.1 | -1017.1 |
| 10 | 759 | 2048 | 1243 | 751 | 4147.1 | -723.1 |

The largest Reset after warm-up was 794 ms. Total fell by 723.1 MiB
from warm-up and 216.1 MiB from cycle one. The job ended after its fixed
cycles at 143.3 s. The generic 300 s completion check failed. Its working-set
slope window was only 112.58 s, with renderer +51.6, GPU +2.08, main +10.13
and engine −69.07 MiB/min. This is distinct from the retained footprint
check. The worker released all its tissue columns (peak 907348 bytes),
publisher field columns fell from a peak of 4091912 bytes to 1040924,
and decoded fields finished at two bases and 1017 KiB. The main process
heap ranged from 7.2 to 40.2 MiB.

**Five-minute confirmations.** Both hidden sessions completed a–j and x,
including leave and return. Each recorded five native episodes. The summary's
video recording flag was off. The one-minute load exceeded 3 at least once
in each pair of readings. Both sessions are indicative, and neither is the
owner's quiet ten-minute qualification. Use the load and swap in the headings
for every measurement in the column.

| Gate or diagnostic | 1440 × 900, load 2.82 → 3.53, swap 1941 MiB | 1050 × 720, load 4.11 → 4.00, swap 1941 MiB |
| --- | --- | --- |
| Programme, seconds | PASS 307.1 | PASS 306.0 |
| Tick/s, session and worst 10 s | FAIL 40.00 / 38.52 | FAIL 40.06 / 31.66 |
| Backlog slope, ticks/min | PASS +0.08 | PASS −0.23 |
| Fenced FPS, session and worst 10 s | PASS 42.82 / 31.5 | PASS 44.44 / 34.3 |
| Matched / total, visible p50/p95 ms | FAIL 187/254, 67.7/554.1 | FAIL 193/267, 73.5/724.1 |
| Lost / unexplained | FAIL 0 / 8 | FAIL 0 / 8 |
| Stale / fenced | FAIL 890/12688 | FAIL 934/13138 |
| Wall older than POSE / compared, of which unflagged | 1438/12685, 1017 | 1565/13110, 1124 |
| Peak physical MiB | PASS 4545.1 | PASS 4717.2 |
| Renderer, GPU, main, sidecar slopes MiB/min | PASS −40.47, −23.87, +2.65, −59.45 | PASS −38.03, −21.76, +0.28, −106.75 |
| Removal, hold and liquid on return | PASS all | PASS all |
| Further removal at A, sub-samples | FAIL 8058 → 8058 | PASS 5163 → 6365 |
| Baseline Resets, slowest ms | PASS 3/3, 949 | PASS 3/3, 888 |

For exchange the later POSE p95 was 849.6 and 1396.3 ms respectively.
The longest hold delays were already present at effect, 1084.3 and
1553.4 ms. Cut p95 was 334.2 and 579 ms, with no wait for a later FIELD.
Inspect hold acquisition and the revisit contact in the recorded worlds.
The smaller run also has about 19 ms of offset between clocks, visible as
negative pipe times. Use the renderer's end-to-end time for the gate.

The native sources changed between the two builds in the shared checkout
(Cutting v7). These are independent confirmations. They do not isolate
the effect of window size. Native extension SHA-256, in column order,
`749f19486b54a20c0fae47b4c001cf32cdf8a1c8a8af0eb7a71bf89c7327bbf6`
and `58b22d63113c8c01dd356dd1ba7428a232f73ee4aedf453d39142dc1c7748f3d`.
The drive's `qc/sandbox-20261214/a3/` contains the corresponding
`ext/full1440.tgz` and `ext/full1050.tgz`, recording folders, raw traces,
replays and methods. Rebuilds and the TypeScript and Vite builds preceded
the captures. Desktop checks passed (457 main, 1067 renderer, 809 viewer).
The episode, world and grid suites passed 68 tests including the Python
endpoint comparison after the concurrent grid archive fix in `43815539`.

**Replays.** Each episode replayed against the native build used to
record it. The recorded, expected and replayed digests matched exactly.
No rebaseline. Rows follow the app's episode order. The one-minute loads
are from before replay and at digest collection. Loads above 3 are
indicative. Swap is in MiB.

| Width | Episode | Ticks | Load | Swap | Digest |
| --- | --- | --- | --- | --- | --- |
| 1440 | 1 | 5955 | 3.59 → 3.63 | 1941 | `sha256:97f3ce796495a050e8af6d7b1f963938252af8194d63a7bb8e3fe1f4dbac3dd0` |
| 1440 | 2 | 1 | 3.42 → 3.42 | 1941 | `sha256:1833b130274cfd562f5000f16d6bbea1034f296d290f409990e15cc80c3824aa` |
| 1440 | 3 | 8 | 3.42 → 3.42 | 1941 | `sha256:b077d38411a02f677ff457d3d34f981e3918c121405013784c851565516d641d` |
| 1440 | 4 | 4434 | 3.42 → 3.49 | 1941 | `sha256:14e0fcc75799db576def173a41bb2d6ac2305d67b41e83a6aeb68b451029b399` |
| 1440 | 5 | 1411 | 3.29 → 3.53 | 1941 | `sha256:62c1193cd3af17a50e82b547a008929d115e7e83691d94130028d376f1d0be7c` |
| 1050 | 1 | 5006 | 3.71 → 4.33 | 1941 | `sha256:c2abe101b18bcf3f82d6cae94d812c843d65c95555950077b5692e56261cac8e` |
| 1050 | 2 | 3958 | 3.99 → 3.92 | 1941 | `sha256:c49e073293191c110cfd5e45e6fb73286bf4dc4e1f08cdc7719b4e783c38c3af` |
| 1050 | 3 | 5 | 3.69 → 3.69 | 1941 | `sha256:00771c246cbc05576c5a4e85b435a052f89e42acb000e1fbb208fe3b41431f9d` |
| 1050 | 4 | 905 | 3.69 → 3.69 | 1941 | `sha256:95d835eb89263125063a9478cc3f9d54af7a198c2c4625a59d34d354b538deb1` |
| 1050 | 5 | 1901 | 3.69 → 3.29 | 1941 | `sha256:bff3af28b6ebad34a4758695296219eec9265d70fce17899051daf2ca7ab72b8` |

##### The session programme completes on the native world, N3 (December 14)

N2 left the programme failing in every 5-minute session at the return to A (step g: the right hand stopped 4.5 mm from A, bound 3 mm). The reported causes
(a working-site search that keeps 6 mm clear of the other hand's tip, and a way to A stopped by the placed retractor's shaft) were not what happened.
Recordings of the N2, S5 and N3 sessions replayed to the moment of each failure, and the hidden harness now records every F: the pointer, the engine's
answer, the plan and its result (`brings[].plan` in `live.json`), and every aim (`aims`).

**What failed, as measured.** (1) *g, the site.* The Python site search puts every registered site with no vessel estimate before any with one, at any
distance up to its 12 mm reach. Every site near A carries an estimate (16 to 208 voxels on its axis); the nearest vessel-free one was 3.5 to 4.5 mm from
A's, and the engine's 15 degree lean away from the other tip (always applied while the other hand is in the field) moved the stand-off another 1 mm. In the N2
recording the retractor was not in the way: at the failing pose the cutter stood 36 mm from the retractor's tip and 6.8 mm from its blade. (2) *g, the pointer.* The
harness pointed at the pixel of the cutter's tip, which lies 4 mm above the tissue it works, so the surface under it is up to 4 mm times the tangent of
the angle between camera and shaft away; after two deep cuts the surface under A's pixel is the floor of the cavity, 10 mm lower, and the registered pial
sites nearest to that point are not those above A. (3) *The ways that stop at contact* (the 11 s "stopped 2 to 11 mm short" of N2 and of the first
N3 sessions) are the stiff rim of the opening, not a tool: a cutter stalled at the force cap sat 0.86 mm into 13 bone samples of the rim (the prepared
stand-off lies 0.35 mm into the grid's samples and is not stopped); and after a tray change the right hand's way was aimed at the retractor's handle,
because with no pixel the pointer picks the displayed surface under the corner and a tool drawn there is a surface. (4) *c, the hold.* The depth cue
stayed at "2.4 mm above the surface" while the blade went on 30 to 40 mm into the tissue (the holds of N2 were taken at z = 62 against a surface at
z = 97); the engine's own contact flag in the POSE stream says touching 0.5 s after the key goes down. The retractor's way to a hold site six millimetres
to the left of A stalls against the rim (stiff, 10 N) in every cycle, and the desktop then withdrew it, after which the hold command was refused as "tool
not inserted". (5) *The ledger check* passed vacuously at 0 mm³ at both ends, and a forceps grasp that the extraction refused ("still attached") stayed in
the field at A through the next cycles and blocked the right hand's way there.

**What changed.** `physics_clearance.py` (new, read-only, no C++): `choose_site` answers the working-site question of the sidecar from a copy of the
world made at a tick boundary (`NativeEpisodeRunner.working_site`, 8 to 24 ms to restore, 1 to 9 ms to answer). It reads `World.hands()` and
`World.posed_tool`, `Grasp.placed()` (every instrument left holding tissue), `Scene.posed_tool` (the asking hand's instrument at each candidate stand-off)
and, for a hand in the field, the material grid's `samples_inside` and `sample_centre` along its straight line. Candidate sites are the registered pial
sites of the Python search, now also looked for above the point along the corridor's axis. A way costs the site's distance from the point across the
corridor, 0.1 mm per degree of lean and 1 mm for a withdrawal first; it is clear when the instrument, swept back 90 mm in 6 mm steps, keeps 1.5 mm from
every other tool and (for a hand in the field) its straight line goes no deeper into the rim than it started. No fixed separation from the other tip, no
vessel preference (the estimate goes back with the answer and the card says it). When nothing is clear the card says what is in the way and nothing
moves; a way that still stops at contact is tried once more from outside. The Python engine's rule is unchanged (tests, and the same request). Harness:
the pointer is placed by the app's own surface pick (two probes and a Newton step) at the tissue A works, the retractor is advanced to the engine's contact
flag, a stopped hold is re-planned once to the other side of A and otherwise stops with the reason, a forceps grasp is let go before the forceps are
withdrawn, the ledger row is NOT MEASURED when no liquid was held when A was left, and a placement, withdrawal or exchange whose accepted POSE and
installed hand agree and that the viewer itself says lies outside the frame (`tip off screen`) is counted as `outside-view` (never as a measured
response; a mesh the viewer failed to draw stays unexplained).
**Confirmation.** Two hidden sessions, seed 20261203, 300 s, `RESECTIONLAB_NATIVE_RECORD_DIR` set, on a rebuilt native world without the stale-sources switch,
through the production controls (`n3/c2-1440`, `n3/c2-1050`, `n3/runs/*/live.json`). The machine was never quiet, so every row is **indicative**: 1440 × 900
started at load 4.50 and ended at 6.02 (swap 8.0 GiB at the start, 9.0 at the end); 1050 × 720 started at 4.98 and ended at 3.31 (swap 7.3 GiB, 8.1 at the end).
Programme: both sessions ran a, b, c, d, e, f, g, x, h, i and j in three cycles with 3 of 3 Resets, a hold of the brain retractor in every cycle, the return to A
and a further cut there in every cycle (g 2 of 2 at each size).

**1440 × 900**

| Gate | Target | Measured | Result | Without the view windows |
|---|---|---|---|---|
| Programme | every step, Resets, leave/return, full duration | a✓ b✓ c✓ d✓ e✓ f✓ g✓ h✓ i✓ j✓ x✓ · resets 3/3 · hold: brain_retractor | PASS | PASS |
| Simulation rate | ≥ 39.6 ticks/s, ≥ 0.99× (session and every 10 s) | session 40.08 ticks/s, 1x; worst window 34.91 ticks/s, 0.87x | FAIL | FAIL |
| Backlog | owed ticks not growing | owed ticks mean 2.86, p95 22, max 92; slope -1.02 ticks/min, last third − first third -4.42 | PASS | PASS |
| Frames | ≥ 30 fenced fps (session and worst 10 s) | session 43.37 fps; worst window 28.1 fps | FAIL | FAIL |
| Input latency | p95 < 100 ms, ≥ 20 matched | 153 matched inputs: p50 83.6, p95 2430.2, max 8791.9 ms | FAIL | FAIL |
| Input accounting | no lost, no unexplained | 251 inputs: applied 153, superseded 4, cancelled 42, refused 1, no-effect-by-law 5, outside-view 16, unexplained 30, lost 0 | FAIL | FAIL |
| Stale geometry | zero frames | 1870 of 13121 frames | FAIL | FAIL |
| Memory | ≤ 10 MiB/min per process, ≥ 120 s | 284.27 s: renderer 4.59 MiB/min (473.11 → 424.13); gpu 19.05 MiB/min (128.38 → 191.69); main 0.58 MiB/min (113.69 → 100.06); sidecar -1.59 MiB/min (85.67 → 34.81) | FAIL | FAIL |
| Removal kept at A | count and cells not fewer | [1] PASS: leaving A 3931 sub-samples / 609 cells; back at A 4249 / 610; the cells of A are all still removed / [2] PASS: leaving A 7729 sub-samples / 622 cells; back at A 9810 / 627; the cells of A are all still removed | PASS | PASS |
| Hold kept | same hold cells | [1] PASS: left hand 1 cells leaving, 1 on return / [2] PASS: left hand 1 cells leaving, 1 on return | PASS | PASS |
| Liquid ledger | present at both ends | [1] PASS: liquid 31.000 mm³ leaving A, 31.000 mm³ back at A / [2] PASS: liquid 28.597 mm³ leaving A, 28.368 mm³ back at A | PASS | PASS |
| Cut adds removal | count grows | [1] PASS: 4249 sub-samples / 610 cells on return, 5526 / 617 after cutting further | PASS | PASS |
| Reset | baseline state, no removal, no holds, clock < 6 s | 3 resets | PASS | PASS |

**1050 × 720**

| Gate | Target | Measured | Result | Without the view windows |
|---|---|---|---|---|
| Programme | every step, Resets, leave/return, full duration | a✓ b✓ c✓ d✓ e✓ f✓ g✓ h✓ i✓ j✓ x✓ · resets 3/3 · hold: brain_retractor | PASS | PASS |
| Simulation rate | ≥ 39.6 ticks/s, ≥ 0.99× (session and every 10 s) | session 40.06 ticks/s, 1x; worst window 38.06 ticks/s, 0.95x | FAIL | FAIL |
| Backlog | owed ticks not growing | owed ticks mean 3.17, p95 21, max 147; slope -0.68 ticks/min, last third − first third -2.19 | PASS | PASS |
| Frames | ≥ 30 fenced fps (session and worst 10 s) | session 41.96 fps; worst window 24.1 fps | FAIL | FAIL |
| Input latency | p95 < 100 ms, ≥ 20 matched | 176 matched inputs: p50 87.9, p95 1233.3, max 2210.7 ms | FAIL | FAIL |
| Input accounting | no lost, no unexplained | 257 inputs: applied 176, superseded 5, cancelled 46, refused 2, no-effect-by-law 4, outside-view 11, unexplained 13, lost 0 | FAIL | FAIL |
| Stale geometry | zero frames | 2073 of 12187 frames | FAIL | FAIL |
| Memory | ≤ 10 MiB/min per process, ≥ 120 s | 271.07 s: renderer 44.29 MiB/min (420.7 → 978.89); gpu -5.06 MiB/min (254.31 → 247.42); main 7.99 MiB/min (115.84 → 145.08); sidecar 18.85 MiB/min (111.23 → 141.36) | FAIL | FAIL |
| Removal kept at A | count and cells not fewer | [1] PASS: leaving A 4698 sub-samples / 622 cells; back at A 4698 / 622; the cells of A are all still removed / [2] PASS: leaving A 7483 sub-samples / 640 cells; back at A 8996 / 645; the cells of A are all still removed | PASS | PASS |
| Hold kept | same hold cells | [1] PASS: left hand 1 cells leaving, 1 on return / [2] PASS: left hand 1 cells leaving, 1 on return | PASS | PASS |
| Liquid ledger | present at both ends | [1] PASS: liquid 32.000 mm³ leaving A, 32.000 mm³ back at A / [2] PASS: liquid 42.067 mm³ leaving A, 42.067 mm³ back at A | PASS | PASS |
| Cut adds removal | count grows | [1] PASS: 4698 sub-samples / 622 cells on return, 5793 / 629 after cutting further | PASS | PASS |
| Reset | baseline state, no removal, no holds, clock < 6 s | 3 resets | PASS | PASS |

**Input accounting** (lost 0 in both). 1440 × 900: 251 inputs, applied 153, superseded 4, cancelled 42, refused 1, no-effect-by-law 5, outside-view 16, unexplained
30 (a `move` whose tip is off screen 17, a `withdraw` with a hidden mesh 5, an `apply` without a matching fenced pose or a liquid or removal change 7, a `release` with
a hidden mesh 1). 1050 × 720: 257 inputs, applied 176, superseded 5, cancelled 46, refused 2, no-effect-by-law 4, outside-view 11, unexplained 13 (`move` tip off
screen 3, `withdraw` hidden mesh 3, `move` or `release` with no requested change in the fenced pose 3, `release` hidden mesh 1, `apply` 2, `place` 1). N2 had 69 and 70 of about 190; the
off-screen placements and exchanges (16 and 11 here) are counted as `outside-view`; the unexplained ones that remain are display facts or missing mappings of
the viewer (a withdrawn tool's mesh hidden when the outcome arrives) and the late arrival of a move on a machine at load 4.5 to 6 with 7 to 9 GiB of swap
(inputs 1,200 to 2,400 ms behind at p95), so the zero target is not met. Option: count a `move` whose accepted POSE and installed hand agree and whose
tip the viewer marks off screen as `outside-view` too (the 20 `move` rows of the two sessions are of this kind); the withdrawn tool's hidden mesh is the
viewer's own (`presentParkedTools`).

**Replays.** `scripts/native_tick_trace.py RECORDING --out R.json --replay` of every episode of both sessions (five each, load 5.8 to 8.1, swap 8.6 to 9.1 GiB,
indicative) reproduces its recorded final digest: all ten episodes match (`n3/replay-c2-summary.json`; whole-tick p50 1.5 to 5.4 ms and p95 8 to 33 ms over the long episodes). No digest was rebaselined.

**Python engine.** Unchanged by construction and by test: `sandboxWorkingSite` without `slot` takes the Python search exactly as before (`lifts = (0,)`, the 3D
reach, the vessel-first choice); the native clearance is selected only when the episode's engine is `native`; `siteQuestion`, `siteOutcome`, `bringToStandoff` and
`arrivalText` take the old paths for it (`desktop/tests/sandbox-standoff.test.mjs`); the meter's `outside-view` is native only. The desktop suites (457, 1,065 and
804 tests), `tests/test_physics_episode.py`, `test_physics_world.py` and `test_physics_clearance.py` (52) and
`tests/test_surgical_episode_bridge.py` (41) pass. The plain Python-engine `--sandbox` check (`n3/py-1440.log`, 1440 × 900) ran 60 steps ok and
4 FAILED (`holdCardIsHonest`: a hold that ended at the tube contact limit, `trayWithdrawsThenExchanges`: a trailing `withdraw` after the bring, `noEffectReasonOnTheCard`,
`graspCardIsHonest`); the December 13 run of the same check (`sandbox-20261213/msA/s1440.log`) had three other failures. A run of the same check on the tree as it was when the unit began
(`git archive f4ff567d`) was queued for the baseline and cancelled unrun at the time box, so those four are not attributed by measurement; the requests of the Python path are
the same as before the unit.

**Disk.** The exploratory and confirmation sessions' recordings (0.9 GiB), `session-trace.json` files (0.6 GiB) and full replay reports (0.3 GiB) were moved to the owner's drive (`qc/sandbox-20261214/n3/`, byte-compared)
and removed locally; `n3/RESTORE.md` says how to bring one back.

##### Plain Sandbox check and tray coverage (X1, December 15)

The plain `--sandbox` check is distinct from `--sandbox --session`. The four Python failures in N3's
`n3/runs/py-1440/live.json` are explained by the earlier controls and checks:

* `holdCardIsHonest`: the stroke stopped at the tube contact limit without a hold. The card correctly said
  “Nothing was held: tube contact limit.” (`84f8cc24`). The check looks for lowercase `nothing was held`
  or `Refused`, case sensitive.
* `trayWithdrawsThenExchanges`: the goals were withdraw, exchange, place, move, **withdraw**. The first
  pair is the exchange. `bringWithApproaches` (`5bf32c59`, `67c9a21f`) withdraws after even the last failed approach;
  the check counts that withdrawal too.
* `noEffectReasonOnTheCard` and `graspCardIsHonest`: stills `10-bipolar-space` and `11b-grasp` show
  the failed bring messages (retained tissue collision and unsupported tissue respectively).
  `handCardModel` (`5bf32c59`) suppresses the last effect while a stop message is present. The bipolar
  effect row says “No compatible structure intersected by the working tip”; the grasp ended without a grip.

The checks date to `bbe0bcec` and `fdbd9027`. In `4e01b580` through `b0154a7a` the new pointer and hold sequences belong to the session programme;
the plain checks above did not change. The Python request still asks for 6 mm separation when the other
tool is inserted, and the bridge uses the original 3D reach and vessel-first ranking. Only native
episodes ask for clearance, route via the exterior or retry the registered approach. No N3 leak found.

**Initial decision before P6: keep Python as the default.** The tray is `toolGroups(view.catalog)` from the episode's
`started.instruments`, including the scene's navigation pointer. `test_native_tray_outcomes` on
PTNT_9458 exchanged and placed all 22 tools, then applied each for 0.1 s in air at RAS (1, 2, 300) mm
with the catalogue defaults and `handKeys` jaw closure. An accepted exchange, movement or a `done`
goal is not evidence of the advertised action. **NYN** means `NOT_YET_NATIVE` in the effect rows;
17 Space actions gave it at X1. The same code covers both absent actions and laws that report no reason in air.
P6 supplied nine actions. The remaining eight now report the family's own result on the input's tick,
including the energy delivered by the electrodes. The test requires the NYN set to be empty.

| Tray instrument | Space in air | Other native outcome or missing family |
| --- | --- | --- |
| CUSA, scalpel, micro scissors, dural scissors | `NO_TISSUE_IN_CUTTING_REGION` | No tissue within cutting reach. The app also cut with the CUSA. |
| Irrigation | Liquid changed | `flowMm3PerSecond` already maps to mL/min. |
| Cranial drill, craniotome | `NO_CUTTER_FEED` | Rotary removal with feed: 12,392 and 6,576 sub-samples on synthetic coupons. |
| Brain retractor | `NO_TISSUE_WITHIN_REACH` | G placed the arm, release accepted. Moving contact and retained hold differ from stationary Space. |
| Frazier suction | `NO_LIQUID_AT_MOUTH` | G activated, mouth unsealed (`MOUTH_UNSEALED`), deactivation accepted. Aspiration with liquid present on the coupon. |
| Bipolar forceps | `NO_ELECTRODE_HEAT_DELIVERED` | Heat on contact (0.25 J on the coupon); `electricalJ` reports heat, not proof of coagulation. |
| Tumor forceps, bone flap holder, membrane forceps | `NO_MATERIAL_BETWEEN_JAWS` | G: no material between jaws. Extract: not grasping. Release: not holding. These are native refusals, not retained grasps inferred from Space. |
| Dissector, periosteal elevator | P6: `NO_INTERFACE_SWEPT` | `bluntSeparation` after the hand pays for the swept interface; below threshold `BELOW_SEPARATION_WORK`. |
| Cortical and subcortical probes | P6: mapping readout | Native tip, contact classes and retained cells; publisher uses supplied probe/site evidence first, then declared model estimates, otherwise unknown. New sensing profiles have zero coagulation power. |
| Navigation pointer | P6: navigation readout | Actual tip in patient RAS, contact classes and cells, registered preoperative image position and assumed registration error. No shift compensation. |
| Raney clip applier | P6: `NO_OPPOSED_PURCHASE` | A placed clamp follows two scalp samples at a free edge. Its jaw pressure contributes to local wound back-pressure until purchase is lost. |
| Dressing forceps | P6: `NO_COVERED_SURFACE` | A rigid pad subject to gravity and contact. No absorption or automatic hemostasis. |
| Needle driver | P6: `NO_OPPOSED_PURCHASE` | A tensile thread joins opposed active margins across an opening. It fails on overload or loss of an anchor. |
| Fixation driver | P6: `NO_FIXED_PURCHASE` | A locked joint fixes a detached bone body to retained bone. It fails on overload or loss of purchase. |

P6: `INTERFACE_ENERGY_N_PER_MM` in `physics_world.py` declares assumed-research values only:
scalp (pericranial proxy)–bone 0.1, dura–bone 0.05, membrane–brain and membrane–dura 0.002,
tumour–brain 0.001 N/mm. Replace with rate-matched hydrated peel work per released area after
subtracting friction and bending. No label pair means no interface law. The discretisation opens
a one-sample kerf rather than a zero-thickness split; the interface normal is the original grid
face normal. On a 1 mm edge the 0.025 and 0.1 N/mm coupons opened at 102% of predicted force,
not at 98%, with hand work within 5%. Both tray tips opened the compliant side only.

Closure (`CLOSURE_DEVICES`, assumed-research): fixation reach 3 mm per side, failure at
10 N joint reaction; thread bite reach 2 mm, stiffness 0.1 N/mm, slack length half the initial
span, failure at 1 N. The closure tests use weaker bonds to exercise overload. The clip's
0.2 N over a circular pad of radius 1 mm contributes 63.66 kPa inside the jaw cylinder;
the synthetic wound stops flowing and resumes on anchor loss. This is pressure, not a permanent
thermal seal. The 1.9 × 1.9 × 0.4 mm dressing weighs 1 mg. These are lumped devices, without
screw insertion, needle passage or pad chemistry. Replace assumptions with pull-out tests,
force–extension curves, measured jaw force and contact area, and pad dimensions and mass.

The additional measurements used unpaced native `Runner` goals with the operative tool profiles
(`x1/coupons.py`, `native-base.txt`, `electrodes.txt`). Rotary: 4 mm at 4 mm/s on a 3 mm
`test_physics_bone.SYNTH` specimen. Electrical: four ticks with the tip at z = 3.5 mm on
`test_physics_fluid.cavity_block`; subcortical 0 J. Suction: the same block filled with irrigant.
These are software observations, not calibrated responses. A cumulative electrical ledger cannot
attribute heat to a particular hand or input. Converting a momentary apply to a retained hold or
grasp would change its semantics. None of the absent actions has an equivalent command to rename.

**Commands.** `setGoal` covers exchange, place, apply, activate, deactivate, hold, grasp, release
and extract above. The native mailbox/pose test also advances a move, steers the other hand, cancels
it (`cancelGoal`) and withdraws. The native episode tests and hidden check exercise `episodeAck`
(advance the FIELD base), `requestView` (slots and persistence from the native state), `pauseEpisode`
(clock frozen, goals ended), `resumeEpisode` (no catch-up), `stopEpisode` (final FIELD and END),
and Reset (`resetPractice`, new episode at baseline). `saveEpisode` is outside Sandbox and refused
with `EPISODE_SAVE_NOT_NATIVE`. The first tray run's entire `unsupportedFields` was
`{fluidLedgerV1: 5, injuryV1: 1}`. Both now travel unchanged as [keyed FIELD records](episode-stream-contract.md#native-wet-field-fields-p5a);
the tray test and all eight finished native episodes below reported `{}`. Unknown fields are still counted.

**After the switch** (`x1/switched/`, selector unset, hidden, `RESECTIONLAB_NATIVE_TICK_TRACE=1`).
`sandboxEngine` now checks the status label and the engine in every completed episode summary.
All eight were native with no unsupported fields and no Python entries on the tick thread.
`default1440` passed 64/65 checks (load 1.44 → 2.90, swap 1933 MiB); `default1050` passed
64/65 (2.45 → 2.69, swap 1933 MiB). Both passed every check the native selector passed below.

* `holdCardIsHonest` exposed a display defect. The failed Bring left the instrument withdrawn,
  and its stop message hid the subsequent G refusal. The native hand now shows the newer outcome:
  “Refused: the instrument is withdrawn. Bring it to the working point first (F).” Both checks pass.
  Neither run took that hold.
* `graspGoalAcceptedByTheEngine` still fails. It requires a non-refused goal end, not a particular
  wording. The command reached the engine. At 1440 the hand was withdrawn (`TOOL_NOT_INSERTED`,
  same card as above); at 1050 the jaws closed on nothing (`NO_MATERIAL_BETWEEN_JAWS`, “Refused:
  no material between jaws.”). The card and extraction guard both passed. Unlike a Python
  `done` without purchase, these are explicit refusals. The scripted approach did not prove a grasp.
* The bipolar rows in these runs recorded no delivered heat alongside slight tool movement.
  The card used the old default “Coagulated tissue.” It now also reads `noRemovalReason` when
  motion is present, rather than inferring a thermal effect from the instrument name.

**Confirmation after the card fix** (same options, still no selector). Both runs showed
“Running · real time · C++ engine” and “Nothing happened: the electrodes delivered no heat.”
Each passed 64/65 checks, including `holdCardIsHonest` and every check the selector-set native
baseline passed. Each failed only `graspGoalAcceptedByTheEngine`: the forceps were withdrawn
(`TOOL_NOT_INSERTED`). The engine refused and the card said so. No extraction was sent.

| Run | Native ticks by ended episode | Hold card | One-minute load / used swap MiB |
| --- | --- | --- | --- |
| `confirm1440` | 4587, 920, 480, 112 | Refused: the instrument is withdrawn. Bring it to the working point first (F). | 2.35 → 3.37 / 1925 |
| `confirm1050` | 2540, 440, 457, 100 | Holding tissue · Hold taken. The retractor stayed in the field after exchange. | 2.52 → 2.92 / 1925 |

All eight ended episodes reported `unsupportedFields: {}` and passed the per-thread Native gate.
The separate `--native` trace (`gate.json`, load 3.91, swap 1933 MiB) counted 0 tick-thread
Python calls in 242 ticks, 14,668 on the publisher and 51 on the mailbox; the committed
practice endpoint was unchanged. The Python baseline before the switch (`x1/idle.json`,
`x1/cut.json`) passed 0/80 idle ticks and 0/245 ticks in the cutting scenario.

**Before the switch** (`x1/` under `testcases/outputs/sandbox-20261214`, `windowShown: false`, 64 checks,
one-minute load and used swap in MiB at start → finish). No check was relaxed.

| Engine | Size | Passed | Load / swap | Failures |
| --- | --- | ---: | --- | --- |
| Python, selector unset | 1440 × 900 | 60 | 7.82 / 6296 → 7.72 / 7893 | Same four as N3 above: tube limit, trailing withdrawal, no bipolar effect text, no grasp effect text (`Grasp tissue first (G), then X extracts it.`). |
| Python, selector unset | 1050 × 720 | 63 | 4.97 / 7797 → 5.54 / 6026 | `holdCardIsHonest`: contact limit, no hold or effect line; card shows retained tissue collision. |
| Native, selector set | 1440 × 900 | 62 | 3.92 / 1989 → 3.68 / 1989 | `holdCardIsHonest`: hold refused, effect line absent; card says “The left instrument stopped 2 mm short of the working point at contact.” `graspGoalAcceptedByTheEngine`: “Refused: no material between jaws.” |
| Native, selector set | 1050 × 720 | 62 | 2.81 / 1981 → 2.60 / 1965 | Same two failures and messages. |

Each native check's bipolar Space also recorded NYN (input 4264 / 4502). An earlier native launch with
the old renderer (`index-DV_Xasaq.js`) ended after one tick: `sessionCompleted`, “Timed out waiting for
viewer settled” (1.40 / 2045 → 1.26 / 1989). The complete runs used the rebuilt reader and writer.
See the [Native tick gate](current-status.md#sandbox-december-13-2026) for the separate traces.

##### First visible response and geometry with its pose, A4 (December 15)

**Definitions, written before any change.** The owner's gate is input to the first visible
response. The meter's time is always the input's key or pointer event to the completed GPU fence
of a presented frame; the frame must draw the engine's accepted state for that input (never a
locally predicted pose, a ghost or any cosmetic echo). Per input class:

| Class | The presented frame counted as the first visible response | The physically caused change it shows | What A3's meter counted |
| --- | --- | --- | --- |
| move (steer, drag, wheel) | the first fenced frame whose drawn POSE is the accepted pose of a tick that sampled the input, in which the tool has moved toward the requested pose, and in which some vertex of the drawn tool mesh lies inside the view (or did in the frame before: the move took it out of view) | the tool's drawn pose changed by the engine's motion | the same frame, but only once the tool's **tip** projected inside the view; a tool whose shaft was in view and whose tip was off screen waited for the tip (A3: about 400 ms of the move p95) |
| cut (apply with removal) | the first fenced frame whose drawn wall (or removal) revision is at least the tick that removed material for the input, with a POSE at least that tick | removed material drawn | unchanged |
| irrigate, aspirate (liquid) | the first fenced frame whose drawn liquid revision covers the tick that changed the liquid for the input and whose drawn liquid differs from before | liquid drawn | unchanged |
| exchange | the first fenced frame whose drawn hand carries the requested instrument (the engine's exchange began at that tick) and in which the change is on screen: the hand's tool is in view now, or it was in view in the frame before (the old tool leaving the field) | the commanded change beginning: the old tool gone, the new tool mounted | only a frame with the **new** tool's tip in view, after its approach (A3 p95 1,233 ms) |
| place, withdraw | as exchange: the first frame with the accepted insertion or withdrawal drawn and on screen (now or in the frame before) | the tool starting its placement or withdrawal | the same, with the tip test |
| hold, grasp, release, activate | the first frame with the accepted tool state drawn (activation, jaw, insertion or motion toward the hold) and on screen | the commanded change beginning | the same, with the tip test; a hold's acquisition after an approach was counted at the effect tick |

A3's quantity stays in every summary under its own name (`tip in view`) beside the first visible
response. The hand card is not counted: it is drawn by the DOM outside the fenced frame. A frame
that draws a POSE newer than its geometry is never a response (rule below).

**Runs.** All runs are hidden, PTNT_9458, seed 20261203, 1440 × 900, native world, one at a time through
`scripts/dev_job.py`. Each row gives the one-minute load at start → end and used swap in MiB. Loads above 3 are
indicative. Summaries are under `testcases/outputs/sandbox-20261214/a4/`.

| Run | What | Load, swap |
| --- | --- | --- |
| moveBefore | `--steps m` (new development step: the right hand drawn back, then 250 ms arrow presses away from tissue), 75 s, `RESECTIONLAB_REFERENCE_PATHS=episode-pose-geometry-hold` (A3 presentation) | 10.07 → 5.71, 1933 (indicative) |
| moveAfter | the same with the presentation rule | 4.02 → 1.97, 1933 (indicative at start) |
| prog1 | steps a–g and x, 120 s, presentation rule | 2.18 → 2.65, 1933 |
| prog2 | prog1 with `episode-field-coalescing` (attempt 1) | 2.63 → 1.14, 1933 |
| prog3 | prog1 with the FIELD acknowledged at decode instead of at the drawn fence (attempt 2, reverted) | 2.71 → 3.52, 1933 (indicative at end) |

**Fixed path of a move.** First visible response of a move with nothing else happening, p50 / p95 / max ms
by hop (`FIRST VISIBLE RESPONSE BY CLASS` of the summariser; spans overlap, small negative cross-clock spans
are alignment error). The publisher already waits on the runner's frame serial (`wait_serial`), so its wake
costs the publication column, not a cadence. The input that arrives just after a tick waits for the next
tick (the mailbox column), as the 40 Hz law requires.

| Hop | moveBefore (114 inputs) | moveAfter (115 inputs) |
| --- | --- | --- |
| key event to goal | 0.4 / 22.1 / 42.7 | 0.5 / 23.0 / 48.4 |
| IPC to mailbox | 1.1 / 1.6 / 3.7 | 1.1 / 1.6 / 3.7 |
| mailbox to tick start | 3.6 / 19.6 / 22.3 | 5.8 / 20.5 / 23.6 |
| tick | 1.5 / 2.1 / 19.9 | 1.4 / 2.0 / 3.0 |
| tick end to POSE published | 0.6 / 1.0 / 5.4 | 0.6 / 1.0 / 1.1 |
| main to renderer | 0.2 / 3.7 / 5.8 | 0.2 / 3.3 / 14.3 |
| receipt to installed (includes any hold) | 0.1 / 0.2 / 0.2 | 0.1 / 0.2 / 15.5 |
| installed to frame start | 9.1 / 19.2 / 20.7 | 7.8 / 19.0 / 21.2 |
| frame CPU | 3.9 / 5.0 / 5.7 | 3.9 / 4.9 / 5.5 |
| submit to GPU fence | 20.4 / 22.5 / 23.6 | 20.4 / 22.0 / 24.3 |
| **total** | **45.5 / 72.3 / 74.0** | **46.0 / 70.6 / 81.2** |

With nothing else happening, the move meets the target (p50 at most 50 ms, p95 under 100 ms) before and
after. Both meters agree here because the right tool stays in view. The largest fixed hops are the GPU
frame (about 20 ms) and the wait for the next animation frame. In free moves, deformation and pial rows
still changed in 33 FIELDs while the tool left tissue. This held 62 of 3,743 frames in moveAfter (released
waits 35 / 72 / 96 ms).

**Presentation rule.** A native POSE names the newest field revision of its tick. The viewer installs it only
over a drawn FIELD of at least that revision. Otherwise it holds the older pose and geometry together and counts
the hold ([contract](episode-stream-contract.md#pose-and-geometry-of-one-tick-a4), [viewer](../desktop/src/viewer/README.md#pose-and-geometry-of-one-tick-a4-december-15)).
Both A3 meters are unchanged. The original flag counts fenced frames drawn while a received FIELD newer than
the drawn geometry waited for more than one frame. The revision check counts frames whose drawn wall is older
than the wall the publisher had ingested at the drawn POSE.

| 120 s programme | Original stale flag | Wall older than POSE / compared (unflagged) | Held frames / fenced | Hold wait p50 / p95 / max ms |
| --- | --- | --- | --- | --- |
| A3 second (load 2.96 → 3.31, same steps) | 396 / 5063 | 675 / 5062 (503) | not held | not held |
| prog1, presentation rule | 354 / 5418 | **0 / 5417** | 3410 / 5438 | 69 / 228 / 694 |
| prog3, attempt 2 | 2973 / 5506 | 0 / 5506 | 3437 / 5524 | 60 / 249 / 1298 |

No presented frame drew a pose newer than its geometry. The rule creates holds whenever tissue moves. During
contact, deformation and pial rows change on most ticks. A pose then waits for the FIELD that covers it. In
prog1 the covering FIELD was published 30.1 / 170.3 ms (p50 / p95) after the tick, behind the one
outstanding acknowledged FIELD. The view install began 3.8 ms after receipt and took 31.8 / 40.8 ms of main
thread time. The release came 0.7 ms after install. The original flag still counts frames in which a newer
FIELD waits behind the build, so it is not zero.

Two attempts to shorten the hold both failed:

1. **Attempt 1:** send every changed FIELD at once (`episode-field-coalescing`, prog2). The desktop still
   acknowledges at the drawn fence. The FIELD base fell 64 messages behind in 10 s. The stream failed with
   `EPISODE_STREAM_BASE`, and the session ended after 411 ticks.
2. **Attempt 2:** acknowledge each FIELD when decoded, while drawing one view at a time (prog3). The covering FIELD
   left 1.6 / 34.1 ms after its tick. The hold changed from 69 / 228 to 60 / 249 ms. The original stale
   flag rose from 354 to 2,973 frames, and cut first visible worsened from 231 / 579 to 375 / 1,261 ms.
   This attempt was reverted.

The remaining cost is the per-FIELD view install on the main thread. Each view runs `cavity-update`
(9.5 ms), `wall-pose` (6.4 ms) and the accepted surfaces before its frame and fence. Options include installing
pial and deformation rows without the full view, or moving the band pose off the main thread. Both are open.

**First visible response by class in prog1** (p50 / p95 / max ms; A3 meter beside it)

| Class, n | First visible | A3 meter (tip in view) | Largest stages |
| --- | --- | --- | --- |
| move 52 | 126.5 / 1020.7 / 1829.3 | 126.5 / 1444.4 | hold 35.3 / 53.7; tail is the left tool approaching from above with no vertex in view (`inView` false) for up to 1.8 s |
| cut 14 | 231.3 / 578.7 / 578.7 | 239.7 / 578.7 | FIELD publication 72.7 / 323.9, worker 33.6 / 61.9, install 40.8 / 60.2 |
| exchange 6 | 642.8 / 2041.7 | 642.8 / 8186.7 | the exchanged tool is parked (not inserted) and hidden until the hand inserts it |
| place 6 | 95.5 / 173.7 | same | hold 37.1 / 82.6 |
| withdraw 11 | 137.7 / 274.8 | same | hold 39.1 / 50.7 |
| hold 1, grasp 1 | 140.9, 239.7 | 140.9, — | hold, tick |
| irrigate 1 | 146.9 | 146.9 | install 34.1 |
| all 93 / 91 | 150.6 / 1004.4 / 2041.7 | 150.6 / 927.9 / 8186.7 | |

The first visible response lowered the exchange tail (8.2 s to 2.0 s) and explained two inputs: 6 of
128 remained unexplained versus 8 under the A3 meter. The rule made moves in contact slower than A3's
81 ms p50, because the tool now waits for tissue drawn in the same tick. A tool approaching from above can
stay wholly outside the view volume for about a second, and an exchanged tool is parked and hidden until
inserted. Both are drawing facts, not delivery delays: drawing parked tools in the surgeon view, or
an approach path and framing that keep the tool in view, are decisions for the owner. This unit did not
change either.

**Five-minute confirmations.** Hidden sessions, recorded native episodes, 300 s, steps a–j and x, the same native
build at both sizes (`_physics_cpp` SHA-256 `d3c9fce86f1b3292e8fb2cc7b8baa1c2c249426bdf49bd93196b0e9d89232d65`)
and the presentation rule. Each column uses its heading's load and swap. Loads at or above 3 are indicative. Neither
session is the owner's quiet ten-minute qualification.

| Gate or diagnostic | 1440 × 900, load 2.56 → 2.79, swap 1925 MiB | 1050 × 720, load 1.99 → 3.16, swap 1925 MiB |
| --- | --- | --- |
| Programme | NOT MEASURED: a–j and x ran, but only 2 of 3 Resets fit in 305.6 s | PASS, 3 of 3 Resets, 307.4 s |
| Tick/s, session and worst 10 s | FAIL 40.00 / 37.13 | FAIL 40.05 / 35.85 |
| Backlog | not growing (slope −0.02 ticks/min; NOT MEASURED with the programme) | PASS +0.07 |
| Fenced FPS, session and worst 10 s | FAIL 39.67 / 28.9 | PASS 46.32 / 33.8 |
| First visible, matched, p50 / p95 / max ms | FAIL 189, 152.2 / 630.1 / 1038.6 | FAIL 177, 106.7 / 630.1 / 2557.2 |
| A3 tip in view, matched, p50 / p95 / max ms | FAIL 189, 153.0 / 638.3 / 2609.2 | FAIL 173, 110.1 / 711.1 / 3217.8 |
| Unexplained (first visible / A3 meter), lost | FAIL 17 / 17, 0 | FAIL 15 / 18, 0 |
| Original stale flag / fenced | FAIL 886 / 11717 | FAIL 910 / 13737 |
| Wall older than POSE / compared | **0 / 11717** | **0 / 13737** |
| Held frames, hold wait p50 / p95 / max ms | 7140 of 11858, 58.1 / 273.0 / 1319.5 | 6474 of 13893, 45.1 / 152.3 / 638.6 |
| Memory slope, renderer MiB/min | FAIL +36.95 | FAIL +195.66 |
| Removal, hold, liquid kept on return | PASS | PASS |
| Cut adds removal | PASS | FAIL 4755 → 4755 |
| Resets, slowest settled ms | PASS 2, 933 | PASS 3, 985 |

The renderer footprint samples move up and down by up to 900 MiB (1050: 1,604 at 18 s, 3,000 at 178 s,
2,336 at 219 s, 2,470 at 319 s). This is not a monotonic climb, but the gate FAILs. A3 measured −40 and −38
MiB/min. This unit did not isolate whether the held POSE copies or the meter contribute. First visible by class,
p50 / p95 / max ms (hold is the receipt-to-install span of the drawn POSE):

| Class | 1440 × 900 | 1050 × 720 |
| --- | --- | --- |
| move | 97: 120.7 / 331.2 / 803.3 (hold 31.0 / 81.5) | 90: 89.7 / 562.3 / 2122.6 (hold 19.6 / 48.8) |
| cut | 35: 265.2 / 421.1 / 537.4 | 30: 195.2 / 347.7 / 536.0 |
| exchange | 15: 630.1 / 1038.6 | 13: 604.3 / 2557.2 |
| place | 14: 80.5 / 155.2 | 14: 76.2 / 131.9 |
| withdraw | 22: 89.3 / 181.9 / 215.8 | 23: 88.8 / 267.1 / 335.1 |
| hold, grasp | 3: 155.0 / 183.6; 1: 170.4 | 2: 72.3 / 87.3; 2: 151.7 / 246.9 |
| irrigate | 2: 122.0 / 154.3 | 2: 97.3 / 119.0 |

**Unexplained inputs, classified from the session records** (`testcases/outputs/sandbox-20261214/a4/tools/unexplained.py`):

| Cause | 1440 | 1050 | Fixed |
| --- | --- | --- | --- |
| Placement drawn inserted and visible 102–218 ms after the input. The frame carries the next move's POSE because the move was sent 4–68 ms later and the placement's own held POSE was superseded before it could be drawn. | 7 | 7 | Meter, after the confirmations: an insertion or withdrawal persists through later moves until the next place, withdraw or exchange of that hand (test `A4 first visible response of a placement survives a superseded POSE`). Two of the 14 were drawn with the tool wholly out of view and stay unexplained. |
| Move accepted with 0 mm, no rotation and no reason | 3 | 0 | No. The native outcome needs a no-effect reason. This is a command-mapping hunk owned by the other unit. |
| Accepted motion below the meter's 0.001 mm toward the target (apply 0.00002–0.0003 mm, moves 0.04–0.08 mm away from the target direction) | 4 | 2 | No. Nothing visible changed, and the engine gave no reason. |
| A goal replaced by the hand's next goal within 0–19 ms, before its POSE could be drawn | 2 | 3 | No. |
| Released or withdrawn tool parked and hidden (`hidden mesh`) | 1 | 3 | No. Parked tools are hidden in the surgeon view. Drawing them is the owner's decision. |

**Replays.** Every recorded episode replayed (`scripts/native_tick_trace.py --replay`, the frozen build above)
to its recorded digest, with no rebaseline. Replay loads were 2.61 → 3.59 and 2.53 → 3.33, with swap at 1925 MiB.

| Size | Ticks | Digest |
| --- | --- | --- |
| 1440 | 4758 | `sha256:df879e00f4b2e4b0bc1957e30b557c5ee8844c8bfe70e096047d8fa052106512` |
| 1440 | 3957 | `sha256:de6faaa1033ff1bd840b95af897aa7472e09dbaaf2494b8a36a94b1e9906bf59` |
| 1440 | 8 | `sha256:324d5eb9549715325cf75ef0847653e4788cb4c4fe5d08d9cd85418e1cd9d50a` |
| 1440 | 3065 | `sha256:273c817012ed01c6083138c72b26f644f043cb30184a587bd776976ca5ca6acf` |
| 1050 | 6073 | `sha256:c6900f40eac56d8fbd5f61bd121d1580ea8da97c98b43c6f25832602077b1c4d` |
| 1050 | 1 | `sha256:393d9de0a8763e4fc15cf7c28786ae4fb6f3c84a4b964ef13d109449b24899d6` |
| 1050 | 8 | `sha256:324d5eb9549715325cf75ef0847653e4788cb4c4fe5d08d9cd85418e1cd9d50a` |
| 1050 | 4538 | `sha256:9567089a9850bb968c74adf9ab2aa5b7bc069eb8c2747c5a4a0050b5b4430e00` |
| 1050 | 1205 | `sha256:c749bb66a6a25d61295e9979286e4d009045ce9505cf36f6a3a7cf94ebff8984` |

Runs, recordings, the frozen build, replays and methods are under the drive's `qc/sandbox-20261214/a4/`,
verified by checksum. The pointers and summaries are in `testcases/outputs/sandbox-20261214/a4/`.

**What still fails and why.** The input gate fails at both sizes. Its p95 comes from three causes, none of
them the fixed path. First, the left tool approaches from above wholly outside the view volume for up to
1.8 s, and the meter counts it only once some vertex is in view. Second, an exchanged tool stays parked and
hidden until the hand inserts it, 0.6–2.6 s later. Third, the presentation rule holds a POSE for the FIELD
of its tick: the median wait is 45–58 ms and the p95 is 152–273 ms. Each FIELD's view install takes 32 ms of
main thread before its frame and fence. A cut's first visible response still includes 34 ms of worker build
and 41 ms of install. A move with nothing else happening meets the target. The original stale flag still
counts frames in which a newer FIELD waits behind the build. No presented frame drew a pose newer than its
geometry.

##### Native cutting strokes and grasp approach, N4 (December 15)

The plain check previously exchanged the loaded retractor, leaving it in the field.
The working-site answer named both that blade and the right bipolar as blockers
of every approach from the last tip. The exchange ended, no placement began
and G returned `TOOL_NOT_INSERTED` (64/65 at 1440 × 900, load 2.37 → 3.33,
swap 1893 MiB). After the retained-hold, swap and leave/return checks the
native script now takes the left hand with Tab and releases the retractor with G
before the idle bipolar’s Withdraw button takes keyboard focus. It requires
the replacement forceps to be inserted. The old line then gave
`NO_MATERIAL_BETWEEN_JAWS` at 1050 × 720 (load 3.10 → 3.45, swap 1885 MiB).
The check steers beside the cavity before the full advance, grasp and
extraction checks. The receipt keeps the site decisions and hand poses in
`twoHands.graspApproach`. A grasp accepted with purchase may lose it again.
On native poses the card now retires “Grasp taken” when neither grip nor hold
remains. This preserves the original fade time and the engine’s event.

**Plain check.** All windows stayed hidden. These were independent fresh native
builds in the shared checkout. Loads here and below are the one-minute average
at start and finish, with swap used in MiB. Results include concurrent light
checks from the solver work and are indicative.

| Window | Load / swap | Checks | Grasp |
| --- | --- | --- | --- |
| 1440 × 900 | 3.81 → 5.91 / 1885 | 65/65 | Arrived, accepted, then lost the grip. X sent nothing. |
| 1050 × 720 | 4.55 → 4.50 / 1885 | 35/37 before stop | Initial drag registered no travel. The replacement stopped 3 mm short and was withdrawn. The insertion assertion stopped the check. |
| 1050 × 720, identical repeat | 3.35 → 4.67 / 2739 | 64/65 | Arrived. G returned `NO_MATERIAL_BETWEEN_JAWS` and the card said so. X sent nothing. |

The smaller window still fails. The same lateral key press moved the open
jaws about 0.9 mm on the repeat and 3 mm in the larger window (loads and
swap above). Both the original line after clearing the field and its neighbour
missed at the smaller size. A next option is to check retained samples in the
closing jaw gap at a candidate pose before steering to it. The CUSA query
does not predict jaw purchase.

**Stroke selection.** The [native Space control](desktop-workflow.md#sandbox-open-a-prepared-patient-and-operate)
uses `sandboxWorkingSite` with `slot` and `stroke` (amplitude and aspiration).
`physics_clearance.choose_stroke(scene, world, slot, labels, parameters, outward=None)`
reads the restored world and the immutable label volume. It excludes detached
owners, transports retained grid samples through active soft regions and tests
the face against the material's positive fragmentation rate and the mouth and
rim reach. A vessel limits travel. The check sweeps the turn and feed against
the other hand, placed tools and stiff anatomy using the existing penetration
criterion. The search follows the shaft first, then 5°, 10° and 15° rings
inside the corridor. It returns a target within the checked 20 mm or a reason.
A face already touching material can work without translating. The query
does not simulate deformation during the stroke. No binding or law changed.

The programme tries the image-right hold first, preserving the opposite-side
retry. With a blade held it aims B across the line to A at the seeded radius.
The original powered intervals start after the answer and extend if needed.
On return a pixel can pick the cavity wall. The programme now corrects the
lateral error with arrow keys from the accepted pose before advancing, then
checks the actual return against the original distance gate.

**Input accounting.** A held direction used to create a new pose target on
each display refresh, even while a hand was held at contact. Native translations
now keep one velocity until the input changes. The advance into a deep cut
continues into the Space request. A direction release stops the feed immediately
and waits one tick before issuing a stationary apply if Space is still down.
This avoids sending a dwell between W-up and the next sweep. Adjacent poses
and the native fluid result supply the [stationary reasons](episode-stream-contract.md).
The response meters, drawing and programme verdict rules are unchanged.

**Recorded programmes.** Hidden Electron, prepared start, default native
world, 300 s requested, seed 20261203, native command recording on and
screen recording off. The table headers give load and swap for every
measurement in that column. NM means NOT MEASURED. These do not qualify
the ten-minute Sessions gate.

| Measure | 1440 × 900 · load 3.72 → 2.97 · swap 2715 | 1050 × 720 · load 3.21 → 3.71 · swap 2715 → 2707 |
| --- | --- | --- |
| Programme | NM, 313.9 s, all step IDs succeeded at least once, 2/3 resets | NM, 308 s, all step IDs succeeded at least once, 2/3 resets |
| Removal kept at A, sub-samples | PASS, 5559 → 7225 and 10918 → 13937 | PASS, 4907 → 4907 and 12180 → 15692 |
| Hold kept, liquid ledger, reset state | PASS, PASS, PASS | PASS, PASS, PASS |
| Cut adds removal, sub-samples / cells | PASS, 7225 / 632 → 8703 / 646 | PASS, 4907 / 633 → 6371 / 640 |
| Requests that removed / refused / approach failed before Space | 10 / 0 / 0 | 8 / 1 / 1 |
| Query ms, min / median / max, plus median restore | 57.2 / 63.4 / 124.4 + 16.0 | 55.1 / 62.7 / 172.1 + 14.4 |
| Engine removal by b, d, f, g in cycle order, sub-samples plus cells | 4058, 850, 1426, 1436 then 1807, 11, 2926, 1561 then 3778, 795 | 3844, 503, no approach, 1450 then 2166, 3203, 2748, 998 then 3557, refused |
| First visible, applied / superseded / cancelled / refused / no effect / outside view / unexplained / lost | FAIL, 202 / 0 / 45 / 1 / 0 / 0 / 5 / 0 of 253 | FAIL, 199 / 0 / 41 / 2 / 2 / 0 / 3 / 0 of 247 |
| Tip in view, same order | FAIL, 197 / 0 / 45 / 1 / 0 / 5 / 5 / 0 | FAIL, 188 / 0 / 41 / 2 / 2 / 8 / 6 / 0 |
| First visible / tip in view / cut phase p95 ms | FAIL, 1173.2 / 1027.5 / 520.3 | FAIL, 1057.5 / 906.7 / 665.4 |
| Speed ticks/s, session / worst window, backlog | FAIL, 40.05 / 39.26, backlog NM | FAIL, 40.05 / 39.01, backlog NM |
| Fenced fps, session / worst window | FAIL, 43.45 / 24.9 | FAIL, 46.29 / 28.4 |
| Stale geometry, renderer MiB/min | FAIL, 1402/13237, +101.96 | FAIL, 1528/13819, +146.63 |

For the larger window, a 10° neighbour reached material before the blade
limited travel on the second d. In the last partial cycle neither the
retractor nor suction acquired a hold. The cut removed material but d failed
its retained-hold requirement. For the smaller window the first f ended
without an inserted cutter. The bring result said success on its second
approach, but the pose check found the tool out. The step failed
before Space. The next B stroke removed tissue. The last d was blocked by
the left retractor and sent no powered stroke.
A next check would correlate the bring result with the hand's subsequent
withdrawal revision and test the full inward feed at hold placement.

Of the larger window's unexplained first-visible inputs, one was a release
with a hidden mesh, two were suction at a dry mouth, and two were bipolar
applications (one initial no-heat result, one with electrical energy).
The dry mouth result now reaches the stream but the accepted pose also
moved slightly. The meter still requires visible evidence. At the smaller
window two had hidden meshes (a move during the B approach and a release)
and one was an in-view forceps release with an engine state change but no
matching visible change. None of these were reclassified.

The earlier 1440 programme before lateral correction and the dry suction
mapping (load 3.10 → 3.11, swap 1885 MiB) passed the programme with 3/3
resets. A vessel blocked the first return, so cut adds removal was NM.
The other 11 requests removed tissue. That run had 6 unexplained and
0 lost of 266 inputs. The corrected run above is the reported result.

**Replay.** Each episode ran through `scripts/native_tick_trace.py --replay`
with its capture's frozen native build. Every recorded digest and every
state section matched without rebaselining. The SHA-256 prefixes are in
episode order.

| Run | Replay load / swap MiB | Ticks | Matching SHA-256 prefixes |
| --- | --- | --- | --- |
| 1440 | 2.25 → 2.66 / 2691 | 12142 | `b02b8f933bd4`, `85f14ccb56da`, `4d338bdb4c5c`, `9cd65f7d69c3` |
| 1050 | 3.04 → 2.80 / 2560 | 11905 | `3f9177e34238`, `c953b8da626c`, `4d338bdb4c5c`, `100f55938bbb` |
| Earlier 1440 | 2.66 → 3.60 / 2691 | 11598 | `9bc8e2ec6970`, `84e64b537e70`, `4d338bdb4c5c`, `52b0ef949141`, `4703d0bf154f` |

Local summaries, `digests.txt` and checksum lists are in
`testcases/outputs/sandbox-20261214/n4/`. The owner's drive holds the
captures, native recordings, frozen builds and replay reports under
`qc/sandbox-20261214/n4/`. No stale-source override was used.
The desktop build and all 2349 desktop tests passed (load 4.79 → 5.33,
swap 2739 → 2715 MiB). The 66 focused Python tests passed (load 3.65 →
2.00, swap 2707 → 2699 MiB), including the working-site result without
a native episode. Rehearse and Python Sandbox keep the existing controls.

### Tick cost on the recorded Sandbox session (December 13)

Workload: the app session recorded on the amended Sandbox start (`sandbox-20261213/m4h2/lead-prof-1440/live.json`, 1,322 ticks: idle, then
CUSA strokes on the production controls), replayed with `scripts/live_tick_profile.py START --recorded live.json --mode wall|stages`. Every
change below keeps all 76 app commit ids, the start's 12 recorded ids from source and its replaced path under a reference switch.

| Change (switch) | What it removes |
| --- | --- |
| `occupancy-rounded-key` | rebuilding the shifted occupancy owner when only the displacement field changed (an idle tick after a cut moves the lattice by fractions of a cell; the rounded raster pairs, which the owner reads, are the same) |
| `shifted-material-ids-batch` | the per-cell Python loop of `ShiftedOccupancy.material_ids` for cells that are neither overridden, moved nor shared, and `np.unique` of an already strictly increasing cover |
| `cut-transport-sorted-cover` | `np.intersect1d` of the cut patch with a sorted capsule cover |
| `cut-transport-reject` | the motion-widened cover (a new radius each tick, never cached) when no patch cell centre is within reach plus a half diagonal |
| `shifted-overlay-soft-replace` | full rebuilds of the shifted overlay (35-80 ms) when the rounded soft pairs change away from the operative targets |

Wall mode, same machine, load average about 2 (two runs each):

| | HEAD `2c8a334c` | after |
| --- | --- | --- |
| session tick p50 / p95 / max (ms) | 26.5, 26.0 / 77.9, 78.6 / 966, 961 | 14.9, 14.9 / 62.0, 61.1 / 957, 957 |
| ticks over 25 ms | 55.1 %, 54.3 % | 26.2 %, 26.4 % |
| idle p50 / p95 (ms) | 9.7, 9.4 / 62.7, 64.8 | 8.6, 8.6 / 46.4, 45.9 |
| `right:apply` p50 / p95 (ms) | 58.9, 57.7 / 122.1, 119.7 | 45.0, 44.9 / 92.6, 93.0 |
| simulated over wall | 0.73, 0.74 | 0.97, 0.97 |

Not met: idle p95 15 ms (every tenth idle tick carries the 4 Hz cortex sample of the field publisher, 40-70 ms, mostly `moved_pairs` and its
raster on the writer thread), `right:apply` p50 25 ms and session p95 40 ms. Largest remaining exclusive stages (stage mode): `hex8Tick`,
`touched`, `fieldPublisher`, `hex8Solve`, `keyedOccupancy`. The carve-tick spikes come from the per-scene pial table's cold cells
(`materialPiaNearest`); removing them exactly means warming that table ahead of the cut.

##### Native field installation, A5 (December 15)

Hidden PTNT_9458, 1440 × 900, steps a–e for 70 s with CPU profiling,
native, load 3.21 → 5.48, swap 1909 MiB throughout (indicative for this
whole table). Two installs at the median of their classes, in ms. Bytes
are logical payloads from counts and attribute widths, not driver traffic.
Stages nest. See the session trace in `sandbox-20261214/a5/runs/profile`.

| Main thread | Motion 1422 | Cut with rim 1514 |
| --- | ---: | ---: |
| Flush, bytes | 0.5, 91,952 | 1.5, 241,440 |
| Accepted surfaces including guarded raster sampling, displacement rows | 4.8, 2487 | 7.0, 7291 |
| Shared pia including packet, rings, indexed normals, position + normal bytes | 2.1, 43,140 | 3.4, 69,000 |
| Sliver protection | 1.1 | 2.6 |
| Repose retained tiles, previous live count | 1.2, 33 | 1.3, 45 |
| Total wall vertices including rim, pose scratch bytes | 8659, 346,360 | 12211, 488,440 |
| Changed tile keys, patch vertices | 0, 379 | 32, 822 |
| Cavity including pia, protection, tiles and patch | 4.6 | 10.1 |
| Other native sheets, vertices | 0.8, 390 | 1.0, 527 |
| Source appearance | 1.1 | 1.1 |
| Effects | 1.6 | 1.6 |
| Entire viewer install | 13.2 | 21.5 |

Motion replaces zero wall geometries and materials but allocates current
position, offset and normal arrays for each piece. It uploads changed
offsets and normals, the patch attributes and changed sheet ranges. The
patch box and sphere are recomputed. The cut replaces the rim and patch,
builds buffers and bounds for nonempty changed tiles and reuses the wall
material. Picking materializes a posed mesh on query. Neither install
rebuilds a shadow mesh. The worker welds affected opening groups.
Across 793 unchanged bands, 55 rim edits and 25 tile edits the respective
install p50/p95 were 13.2/30.1, 21.5/39.9 and 22.2/36.8 ms. The first
class includes wet frames (liquid surface and floor 0/13.2 ms).

For an exact deformation-only comparison, join the session's FIELD rows
to the viewer stages by episode and revision. Require only fields 1 and 4
(pial positions and displacement). The cut class includes field 6 and
excludes the initial complete packet. The profile above then gives
409 motion installs at 10.1/14.8 ms and 78 cut installs at 21.6/39.4 ms
(load 3.21 → 5.48, swap 1909 MiB, indicative).

The first attempt moved V5 evaluation to a resident texture while retaining
eager CPU mirrors. Hidden native 1440 × 900, steps a–d, 65 s, load
2.64 → 2.48, swap 1909 MiB throughout. Motion upload preparation took
0.2/0.3 ms. The full install took 10.6/12.9 ms over 1059 samples. Cut
installs took 22.6/37.6 ms over 44. Held 1628/3422 frames, wait
35/114.8/425.7 ms. Cut response 173.3/298.1 ms over five matches.
The programme did not reach the deep cut in this budget.

For image comparison the hidden app paused with a hold and again with
the tool in the opening. A temporary switch selected the CPU V5
attribute path and the texture shader on exactly the same installed
geometry and camera, checking the state id at each capture. The first
attempt reused a cached program with a sampler error and was discarded.
The repeated comparisons below used fresh programs and had zero GL
errors. I inspected the paired PNGs under `sandbox-20261214/a5/stills`
(CPU left, texture right). These compare pose evaluation, including
normals, within the revised viewer. The later worker edits have separate
byte comparisons. Each image is the harness's operative pane crop.

| Native hidden pair, load and swap MiB (both indicative) | Paused ticks, hold / cut | Retractor, changed pixels | Cavity, changed pixels |
| --- | --- | --- | --- |
| 1440 × 900, 3.06 → 4.41, 1901 | 1587 / 1768 | `retractor-1440x900.png` 3 of 1424 × 1556 | `cavity-1440x900.png` 0 |
| 1050 × 720, 4.58 → 4.32, 1901 | 1626 / 1814 | `retractor-1050x720.png` 6 of 958 × 1196 | `cavity-1050x720.png` 0 |

Each changed RGB channel differed by one level. There is no visible
change in the boundary, shading or tool contact in these pairs.

The second attempt caches corner stencils, delays CPU interior tile
mirrors until the floor or picker needs them and reuses unchanged effects.
Hidden native 1440 × 900, steps a–e, 70 s requested, load 3.58 → 3.15,
swap 1901 MiB (indicative for the following table and paragraph).
Two representative installs at the median, ms and logical bytes.

| Stage | Displacement only 1254 | Cut 1673 |
| --- | ---: | ---: |
| Flush, bytes | 0.2, 24304 | 1.2, 218288 |
| Accepted build, rows | 0.2, 611 | 0.9, 6341 |
| Pia, changed positions | 0.9, 528 | 2.5, 2809 |
| Sliver guard, wall vertices | 0.7, 8696 | 2.2, 13139 |
| Prior tiles, changed keys, patch vertices | 29, 0, 348 | 43, 29, 964 |
| Texture preparation, upload spans in bytes | 0.3, 206160 | 0.4, 613088 |
| Cavity including the above geometry | 2.1 | 8.3 |
| Other native sheets, changed vertices | 0, 1 | 0.4, 159 |
| Viewer install | 6.6 | 16.8 |

Across 450 motion and 95 cut installs the p50/p95 were 6.6/11.9 and
16.8/57 ms. Texture preparation was 0.2/0.3 and 0.4/0.7 ms. No wall
or patch buffer or material replacement on motion. Held 1976 of 3544
frames, wait 46.8/340.9/1780.9 ms. **FAIL** on install and hold after
both attempts. Accepted surfaces alone cost 2.8/6.7 ms on motion.
Remaining options include moving the registered signal guard and indexed
normal update to the worker, preserving the unknown mask, and caching
the wet floor's candidate triangles (14.5/16.6 ms for liquid and floor
on 258 wet installs). The cut's first visible p50/p95 was 181.2/1609.6
ms including 29.4/402.4 waiting for publication, 17.5/64.9 worker and
20.7/51.8 install. Stage quantiles do not add.

###### Cut worker and acknowledgement experiments

With a two-cell tile and the existing two-node gradient support, the
worker now compares the crossing list and stencil inputs before marching
a candidate. It sends erasures only for previously occupied tiles. The
weld retains ring-relative triangle indices for loop pairs in identical
order at identical positions. Normals are still evaluated and only an
exactly unchanged group can keep all its drawable buffers. The native
rim test changes one interior sample inside the opening's halo and
compares the retained plus edited meshes with a fresh build.

Hidden native 1440 × 900, a–e, 70 s requested, ms p50/p95, swap 1901
MiB throughout. These are separate live strokes. Load above 3 is
indicative. The initial worker experiment used the same extension as
the preceding resident run. The next experiment rebuilt the shared
physics sources while the contact implementation was changing.

| Trial | Load | Changed tile keys on rim edits | First visible cut | Wait for publication | Worker | Viewer install on matched cuts | Stale | Older wall at POSE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Resident before worker edit | 3.58 → 3.15 | 50/86 | 181.2/1609.6 | 29.4/402.4 | 17.5/64.9 | 20.7/51.8 | 325/3523 | 0/3523 |
| Worker, completion ack | 3.25 → 3.07 | 11/25 | 180.3/446.1 | 53/238.2 | 14.5/61.6 | 21.2/37.2 | 287/3302 | 0/3302 |
| Worker, submission ack (rejected) | 2.43 → 3.01 | 10/27 | 281.8/1648.7 | 108.9/2275.1 | 28.1/60.7 | 19.1/56.0 | 1189/3535 | 0/3535 |

The second attempt acknowledged only the exact admitted sample after
successful fence submission and GL flush. One successor could arrive
before GPU completion. The application still waited for the completed
fence to release its display slot. Both runs finished a–e, with nine
and ten measured cuts. The submission run has impossible tail timings
(publication exceeds the whole response). Do not infer a causal delay
from that clock breakdown. It also had more flagged stale frames and
did not meet the response target. **FAIL** after two attempts. Keep
the completed-fence acknowledgement. Further work could put worker
preparation on an independent preview of the acknowledged base, with
a byte comparison before reuse, and trace the two clocks at publication.

###### Allocation diagnosis

The session now records DevTools `Runtime.getHeapUsage` at memory samples
and warmed resets without collecting. Its backing storage and used heap
are separate from process footprint. A separate diagnostic used allocation
sampling every 256 KiB including objects collected during the run. Totals
below are sampled cumulative allocations, not retained memory.

In `alloc` (native, hidden 1440 × 900, 85 s requested a–e, load
3.32 → 3.16, swap 1901 MiB, indicative, hold not formed, experimental
submission ack), the renderer working set ranged 1671–2401 MiB. Used
heap ranged 166–522 MiB and backing storage 705–1241 MiB. The live
consumer buffers represented just 1.0–4.2 MiB of rows. Sliver protection
accounted for approximately 3799 MiB plus 973 MiB in its Map insertions.
The guard rebuilt a displacement map and vectors for every sliver corner
at every install. The registered-surface pass, effect owner enumeration
and FIELD overlay also allocated repeatedly. This identifies allocation
pressure, not the owners of every retained byte.

The first memory change reuses sliver sample vectors and retry storage,
keeps keyed arrays at their live length and avoids repeated body filtering
and allocation of unused signal displacements. In `alloc2` (same setup,
completion ack, load 3.36 → 3.19, swap 1901 MiB, indicative) the sliver
read site accounted for 278 MiB. Renderer 1746–2426 MiB, used heap
192–495, backing 706–1047, consumer rows 1.0–3.8. The run reached
irrigation, where the coating alone accounted for 5169 MiB plus colour
parsing. The next change probes with scalar coordinates and updates
a resident draw buffer. The full-floor comparison checks every position,
normal, colour, cell and the dry case.

For Python Sandbox, two ordinary running screenshots showed different
times and clearance labels. To remove that ambiguity the hidden harness
requested Pause at matching ticks in separate builds. Vite read the old
renderer sources from `29781d37` and the new ones from the primary checkout.
The Python engine was shown in both controls. The settled operative
crops at pose 520 / FIELD 521 and pose 640 / FIELD 641 are bit identical
(0 changed RGB pixels out of 1424 × 1556 each). I inspected
`stills/python520-1440x900.png` and `stills/python640-1440x900.png`.
Before load 3.83 → 3.22 (indicative), after 2.75 → 2.75, swap 1901 MiB.
The first pause missed the requested tick in one build and is excluded.

###### Ten warmed resets with resident coating

Native 1440 × 900, `--reset-cycles 10`, normal collection, no snapshots.
Load 2.30 → 3.62, swap 1901 MiB throughout (indicative for this table).
All twelve episodes reported native. Cycle zero is warm-up. Every reset
returned to the same baseline digest, 600 removed cells, zero removed
sub-samples and no holds. Total includes the main and utility processes.
Memory in MiB, measured by process footprint.

| Cycle | Visible ms | Renderer | GPU | Sidecar | Total | Since warm-up |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 739 | 2088 | 1254 | 1147 | 4605.3 | 0.0 |
| 1 | 693 | 1982 | 1268 | 1168 | 4519.3 | -86.0 |
| 2 | 683 | 1877 | 1265 | 1181 | 4428.4 | -176.9 |
| 3 | 727 | 2129 | 1250 | 1203 | 4684.3 | 79.0 |
| 4 | 709 | 2031 | 1252 | 996 | 4380.3 | -225.0 |
| 5 | 704 | 1876 | 1262 | 679 | 3924.3 | -681.0 |
| 6 | 715 | 2196 | 1249 | 701 | 4249.3 | -356.0 |
| 7 | 711 | 2053 | 1253 | 704 | 4116.3 | -489.0 |
| 8 | 706 | 1854 | 1263 | 705 | 3930.2 | -675.1 |
| 9 | 723 | 2155 | 1267 | 707 | 4239.2 | -366.1 |
| 10 | 715 | 1978 | 1255 | 708 | 4052.2 | -553.1 |

**PASS** on reset latency (maximum 727 ms after warm-up), total growth
(−553.1 MiB at the tenth reset, peak +79 MiB) and sampled footprint
(maximum 4684.3 MiB). The renderer alone ended 110 MiB below warm-up.
The separate working-set slope still **FAILS** at +34.65 MiB/min for
the renderer over the 112.06 s measured interval. The full programme
is the longer test of this gate.

Checks after the coating change on the shared checkout (load 3.41 →
3.87, swap 1901 MiB, indicative): 457 main, 1071 renderer and 812
viewer tests passed. TypeScript and Vite production build passed. The
focused physics episode, world and grid suites passed all 69 tests.

###### Confirmation of native presentation, A5

The coating follow-up (`alloc3`, hidden native 1440 × 900, steps a–e,
85 s requested, allocation sampling on, load 2.75 → 3.00, swap 1901
MiB) attributed 536 MiB of allocations to the coating update and
316 MiB to sliver reads. Renderer working set still ranged 1650–2246
MiB, used heap 193–575, backing 706–875 and consumer rows 1.0–2.6.
These are different live sessions. No zero-allocation claim follows.
Seam keys, accepted-surface sampling, floor triangles, mask copies
and overlay dictionaries still allocate. Worker layout, physics,
presentation and response meters were unchanged for confirmation.

Hidden native 1440 × 900, 120 s requested for each short run.
These step filters are not full programmes. Passing an individual
threshold here does not qualify a session.

* `move`, `--steps m`, load 2.22 → 1.31, swap 1901 MiB. Both meters
  gave 53.2/73.7/77.2 ms (p50/p95/max, 188 matches, 188 cancellations,
  no loss or unexplained input). The p50/p95 hops were 0.6/26.5 to
  intent, 3.6/17.6 in mailbox, 1.5/1.9 tick, 1.3/2.3 publication,
  0.1/0.2 admission, 11.3/19.8 to frame, 4.1/5 CPU and 20.9/22.4
  fence. Worst 10 s 39.99 ticks/s and 39.8 fenced FPS. Held 69/5504
  frames for 30.1/63.1/87.3 ms. Stale flag 9/5479, older wall 0/5479.
  No owed ticks. Renderer slope +119.74 MiB/min over 89.31 s.
* `contact`, `--steps a,b,c,d,e,f,g,x`, load 2.94 → 3.28, swap 1901
  MiB (indicative). Steps f and g failed to remove more tissue. Removal,
  hold and liquid persisted. Worst 10 s 39.98 ticks/s and 35.3 fenced
  FPS. First visible 132.4/649.1 ms, A3 128.7/649.1, unexplained 4/5,
  lost 0. Stale 425/5264, older wall 0/5264. Held 3466/5311 frames,
  wait 52.1/328.3/1275.6 ms. Renderer slope +300.57 MiB/min over
  89.28 s. This run had 502 displacement-only installs at 4.8/7.6 ms
  including accepted surfaces 1/2.8, pia 0.9/1.6, sliver guard 0.6/0.7,
  texture 0.3/0.3 and no eager tile pose. Cut installs 15.3/35.7 ms
  (91), wet installs 19.1/22.6 ms (636). **FAIL** on the 2 ms target.

Matched first-visible stages, p50/p95 ms, same 120 s step filter.
A4 prog1 load 2.18 → 2.65, swap 1933 MiB. A5 contact load 2.94 →
3.28, swap 1901 MiB (indicative). Inputs and physical paths vary.

| Class | Intent | Mailbox | Tick | Publication | Later POSE or cut worker | POSE admission or cut install | Ready to frame | CPU | Fence | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A4 move, 52 | 7.7/105.4 | 10.5/25 | 5/21.8 | 1.4/1.8 | 0/957.7 | 35.3/53.7 | 0/11.1 | 3.3/4.4 | 20.5/22.5 | 126.5/1020.7 |
| A5 move, 37 | 7.4/199.9 | 8.9/20.5 | 4.6/7.3 | 1.4/2.1 | 0/202.4 | 18.5/85.8 | 0/8.7 | 3.3/11.9 | 21.5/23 | 101.8/349.8 |
| A4 cut, 14 | 1.8/71.8 | 21.3/56 | 24.3/54.3 | 72.7/323.9 | 33.6/61.9 | 40.8/60.2 | 65.1/151.7 | 4.3/65.2 | 19/22.5 | 231.3/578.7 |
| A5 cut, 10 | 16.7/37.3 | 12.6/28.4 | 19.9/29.9 | 28.7/425.2 | 10/70.5 | 15.6/32.7 | 49.3/228.5 | 3.7/37.1 | 14.8/22.8 | 160.6/728.6 |

Steady contact is a separate diagnostic. Use the last 700 ms before
the hold check only when all eight 100 ms probes and the final sample
report both hold and contact. Count the ordinary held frames and fences
in the interval, and released waits by release time. In `contact`
(load 2.94 → 3.28, swap 1901 MiB, indicative) this gave 15/28 held,
38.1/65 ms over 28 releases. **FAIL** against 5% and one frame.

**Full five-minute programmes.** The native selector was unset and both
captures rebuilt the extension. All five episodes per size were native.
Both used desktop `d1aaef1d` and the same shared native build, SHA-256
`cd536c9cfbd0d1365b4307ad7151bf2ccf64c4b5e5f7f0531e80f134ba18d3d2`.
The extension included concurrent soft-solver work. The frozen extension,
sources and recordings are under `qc/sandbox-20261214/a5` on the owner's
drive. These are recorded, indicative sessions, not a quiet ten-minute
qualification. Environment in the headers applies to all rows.
NM means the official meter returned NOT MEASURED.

| Gate or diagnostic | 1440 × 900, load 2.68 → 3.27, swap 1901 MiB | 1050 × 720, load 3.76 → 3.14, swap 1901 MiB |
| --- | --- | --- |
| Programme | FAIL f, 3/3 resets, 300.3 s | PASS a–j and x, 3/3 resets, 301.3 s |
| Simulation ticks/s, all / worst 10 s | FAIL 40.01 / 38.84 | FAIL 40.01 / 37.47 |
| Backlog slope, ticks/min, peak, owed at every end | NM +0.17, 46, 0 | PASS +0.01, 40, 0 |
| Fenced FPS, all / worst 10 s | NM 45.35 / 32.6 | PASS 48.44 / 39.5 |
| First visible, matches, p50/p95/max ms | FAIL 203, 119.7/679.9/1681.5 | FAIL 190, 113.9/1023.2/1968.3 |
| Tip in view (A3), matches, p50/p95/max ms | FAIL 190, 118.9/706.5/2503.5 | FAIL 179, 113.3/702.6/2113 |
| Input count, unexplained first / A3, lost | FAIL 262, 3/9, 0 | FAIL 252, 6/10, 0 |
| Original stale flag | FAIL 1203/13115 | FAIL 1215/14013 |
| Wall older than drawn POSE | 0/13088 | 0/13972 |
| Held frames, released wait p50/p95/max ms | 7638/13309, 47/241.4/1313.1 | 8041/14241, 44.4/170.5/1331 |
| Steady contact, held, wait p50/p95 ms, three probe intervals | FAIL 61/92, 34.8/65.7 | FAIL 61/101, 41.6/71.9 |
| Memory slopes, renderer / GPU / main / sidecar, MiB/min | FAIL +220.35/+1.77/+12.19/+36.98 | FAIL +200.05/+7.66/+1.42/+27.56 |
| Renderer working-set range, used heap, backing storage, MiB | 1527–2719, 170–707, 705–1475 | 1465–2673, 185–653, 706–1293 |
| Peak sampled total physical footprint, MiB | 4681.2 | 4646.2 |
| Removal, hold and liquid persisted | PASS all three | PASS all three |
| Further cutting added removal, sub-samples | PASS 6096 → 7463 | PASS 4699 → 6379 |
| Resets, visible ms | PASS 828, 669, 704 | PASS 916, 648, 659 |

At 1440 the first visit to B removed nothing and the second reached
3.8 mm from A, short of the 6–10 mm requested. This disqualifies
the programme even though the raw frame rate cleared the threshold.
The renderer slopes are worse than A4. Sampled estimated geometry
storage was 251–288 MiB at both sizes and consumer rows never exceeded
3 MiB, far smaller than the working-set swing. Distinguishing temporary
masked volumes, superseded views, worker ownership and capacity retained
by V8 needs a separate heap retention trace across the return and reset.
The reset result alone does not settle the session memory gate.

| Stage p50/p95 ms or input count | 1440 × 900, load 2.68 → 3.27, swap 1901 MiB | 1050 × 720, load 3.76 → 3.14, swap 1901 MiB |
| --- | --- | --- |
| Deformation-only install, texture prep | 1344, 5.7/11.8, 0.3/0.4 | 1510, 5.4/11.8, 0.3/0.5 |
| All cut installs | 340, 22.3/48.2 | 307, 24.5/50.1 |
| Wet installs | 1569, 18.3/27.7 | 1396, 21.3/25.8 |
| Move first visible | 99, 95.2/332.2 | 94, 88.2/721.3 |
| Move wait for later POSE, receipt to admission | 0/275, 19.7/66.7 | 0/671, 22.7/48 |
| Cut first visible | 41, 196.8/611.4 | 31, 215.6/343.5 |
| Cut intent, mailbox, tick | 2.4/42.4, 13/42.6, 22.5/48.9 | 11.2/48.3, 13.4/54.9, 22.3/44 |
| Cut publication, decode | 34.2/161.1, 3/5.4 | 34/120.3, 3.4/7.6 |
| Cut worker, matched install | 13.6/43.6, 26.8/47.9 | 32.4/86.3, 33.2/64.4 |
| Cut ready to frame, CPU, fence | 45.6/86.9, 3.8/54, 15.6/23.9 | 62/130.9, 4.2/69, 17.6/20.5 |
| Responses ≥100 ms, parked only / off screen only / both | 130, 10/14/4 | 110, 12/14/2 |
| Remaining first-visible p50/p95, diagnostic only | 175, 110.7/270.2 | 162, 101.3/266.2 |

Tail attribution uses only matched first-visible inputs. Between command
dispatch and its matching frame, inspect completed frames at or beyond
the effect revision. Count a hidden uninserted exchanged hand as parked
and a tip off screen with `inView === false` as outside. Exclude liquid
and removal effects from both labels. Their union overlaps 28/130 and
28/110 slow responses. A frame can also be held, so this is not a
causal partition. No parked-tool display, framing or meter was changed.

**Replay.** All five episodes per size matched the native episode IDs,
tick counts and exact final SHA-256 digests from the original recordings.
No rebaseline or law override was used. In session order, the replays
covered 11,554 ticks at 1440 (load 2.70 → 3.98) and 11,585 at 1050
(load 3.83 → 4.01). Swap was 1901 MiB throughout. Timing under load
above 3 is indicative.

| Capture width | Ticks | Replay load at end | Exact recorded SHA-256 |
| --- | ---: | ---: | --- |
| 1440 | 4960 | 3.22 | `sha256:2745b239824ceacbd471b3fd77698c86f751d2b2ea90b128197281e59a425cc5` |
| 1440 | 4014 | 3.65 | `sha256:1184820f3f070dab67f4a034f2f1ebe062a83c49640b8f831c4203eadca136c9` |
| 1440 | 5 | 3.76 | `sha256:4d338bdb4c5cb1b85186085d4b2ce903b057411cdb2d33dbb03a9c011b029b2e` |
| 1440 | 907 | 3.76 | `sha256:a846f368bc5b111aed2d256c1e1a5ab21e443c1f3d41805f09bc468f064c1d66` |
| 1440 | 1668 | 3.98 | `sha256:0aa40a9dfdb308f33a81b9c032d5c4e015b38f83169a170ff6de7676df87c9f1` |
| 1050 | 4925 | 3.79 | `sha256:1731721a8a5005b420eb23b3a7c0e01de9409d4471dab135a426c4403d81cabe` |
| 1050 | 4416 | 4.41 | `sha256:ab1422a116887059af0161ea2fc45f3c93b20443606d5fbb94d821e3ba0a78eb` |
| 1050 | 5 | 4.41 | `sha256:4d338bdb4c5cb1b85186085d4b2ce903b057411cdb2d33dbb03a9c011b029b2e` |
| 1050 | 823 | 4.3 | `sha256:55c64ef797b2a9efce814bccb97348daf56c1493bbccf89d846e35020e8db195` |
| 1050 | 1416 | 4.01 | `sha256:b4d3c12091fffa87cececea461f36e540ea7bfe57bad584c891071bb6f0d8d2a` |

##### Native tick units, A6 (December 15)

**Protocol check.** Hidden native PTNT_9458 at 1440 × 900, steps a–e,
76 s requested, load 3.97 → 2.40, swap 1901 MiB throughout (indicative).
In the same steady-contact interval as A5 (eight positive probes and the
final positive sample, last 700 ms) all 28 ticks changed fields. The
publisher sent 13 FIELDs, 18.57/s against 40 ticks/s. Mean 2.15 changed
ticks per message, p50/p95 2/3. On 15 ticks it waited for an ack. The
viewer held 15 of 28 frames and released waits of 37.3/44 ms.

Join by episode and FIELD revision. The new latency-only credits array
gives revision, mailbox arrival and publisher handling in epoch ms.
From send to mailbox arrival, p50/p95 was 41.97/67.83 ms over the 13
messages. Send to renderer was within clock error at the median (−0.31
ms, p95 0.69). Scheduling 0/1, flush 0.8/1, wait for viewer 2.4/3.1,
install 11.2/11.6, wait for frame 1.7/2.3, frame CPU 3.3/3.6, fence
21.7/22.4, return 1.08/26.77. A further 7.28/13.29 ms passed before
the publisher handled the ack. Quantiles do not add. Even at the median
the round trip outlasted a tick. Over the run there were 1123 sends
in 3418 ticks, with 1967 frames blocked and a 39.9/133.19 ms round trip.

The earlier A5 1440 × 900 control failure (load 2.68 → 3.27, swap
1901 MiB, indicative) was `step f: the engine reported no removal for
its strokes; reached 3.8 mm from A, not 6 to 10`. The programme is unchanged.

###### Install credits and ordered units

The [contract](episode-stream-contract.md#ordered-native-tick-units-a6)
applies to real-time native binary desktop episodes. A serial wait and an
independent field drain could mix a frame with the following tick's edits.
The runner now offers a paired read. The binary writer passes UNIT through
its FIFO. Only the publisher coalesces, before send. Electron and the
renderer preserve the sent base. The install callback checks the same
settled geometry as A4, independently of completed-frame publication.
The summary uses the recorded native tick end to fill missing stage spans
when a coalesced tick has no separate pose timestamp. Input membership,
matches and the completed frame timestamp do not change.

Hidden native 1440 × 900, steps a–e, 76 s requested, swap 1901 MiB throughout.
The following tables share these environments. Load over 3 is indicative.
The same extension served all three window sizes. Live strokes differ,
including which move first removes tissue. Hz uses running wall time. The
baseline counts FIELDs other than the terminal flush. Occupancy counts
publication decisions at each depth from zero to full, before sending.
Wait is p50/p95/max ms. Move and cut are first-visible p50/p95 ms.

| Run | Load | Sends/s | Ticks/send | Occupancy | Held | Wait | Stale | Older wall | Move | Cut |
| --- | --- | ---: | ---: | --- | --- | --- | --- | --- | --- | --- |
| baseline | 3.97 → 2.4 | 13.13 | 3.046 | — | 2312/3847 | 44.7/245/1148.1 | 304/3823 | 0/3823 | 105.2/244.4 | 197.3/1177.8 |
| w1 | 5.14 → 4.46 | 30.44 | 1.314 | 2386/750 | 449/3468 | 12/28.7/116.5 | 449/3448 | 0/3448 | 66.3/144.3 | 137.5/193.2 |
| w2 | 2.9 → 2.99 | 36.05 | 1.11 | 2316/563/315 | 546/3567 | 9.8/48.5/316.7 | 546/3543 | 0/3543 | 51.9/140.2 | 294.4/1601.9 |
| w3 | 5.21 → 6.79 | 35.44 | 1.129 | 1576/180/1021/358 | 1282/3445 | 13.6/82.9/190 | 1282/3423 | 0/3423 | 67/182.7 | 1547.8/3448.7 |

Matched cut stages, p50/p95 ms, including the wait for a later field when
the first covering one could not be counted by the settled-frame meter.

| Run | Tick | Consumed to effect | Publication | Later field | Worker | Install | Ready to frame | Fence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 19.8/50.4 | 0/0 | 52.8/450.6 | 0/500.1 | 12.2/62.1 | 29.8/51.5 | 58.9/168.8 | 22.1/25.9 |
| w1 | 23/46.1 | 0/0 | 3.1/69.7 | 0/0 | 8.3/58 | 14/29.4 | 24.5/94.5 | 21.6/24.2 |
| w2 | 21.3/36.8 | 0/1462.7 | 22.1/126.4 | 51/349.9 | 13.4/19.1 | 14/30.9 | 57/158.4 | 22.8/71.8 |
| w3 | 27.4/32.1 | 0/0 | 3.3/32.2 | 1356.4/3282.7 | 9.6/9.6 | 11.4/11.8 | 34.7/60.6 | 31.8/70.8 |

In steady contact w1 sent 28 units in 700 ms, all single ticks,
with zero holds in 27 fenced frames and 12.5/14.6 ms released waits.
The 14.11/16.43 ms send-to-credit delay ended before the GPU fence.
The w2 hold had no sustained contact and gives no steady interval.
Its full-run queued waits were 25.1/78.2 ms over 169 samples. In w3
there were 28 steady sends in 700 ms and no holds in 28 frames,
13.3/14.1 ms released waits. Over its run 1045 queued samples waited
23.9/74.2 ms. The higher windows often had another FIELD waiting when
the frame started, so the ordinary stale check fired even when no wall
was older than the drawn pose. Most of w3's cut tail was the wait for a
later settled FIELD. In w2 one cut took 1462.7 ms from command consumption
until removal. Use **one install credit** by default. It minimizes the
queue and had the shortest cut p95. All windows fail the move and cut
targets. These short runs are diagnostic.

###### Synchronous motion and retained cut rows

A second admission experiment forced React to install every incoming
head unit in its IPC task. Hidden native 1440 × 900, steps a–e,
76 s requested, one credit, load 2.94 → 3.75, swap 1901 MiB (indicative).
30.52 sends/s, mean 1.311 ticks/send, occupancy 2430/755. Held
177/3395 frames, wait 12.1/29.6/167.4 ms p50/p95/max, steady 0/28,
13.1/13.7 ms. Stale 176/3372, older wall 0/3372. Move 62.6/80.8 ms.
Cut 177.3/1625.3 ms, including 0/1481.5 to effect, 27.6/169.5 to
publication, 22.4/58.4 worker and 14.8/31.3 install. The worst complete
fluid window fell to 26.6 FPS. Leave liquid, topology, launch, empty
samples and dequeued work asynchronous. Keep immediate React admission
only for updates to resident pial, deformation or rigid-body rows.
The unchanged viewer and completed-frame checks still decide readiness.

For the separate retention diagnostic add `--heap-snapshots` to the
hidden session with `--steps a,b,c,d,e,f,g,j --duration 145` and no
`--reset-cycles`. At the first baseline, leaving A, back at A and
after Reset probes the verifier records Runtime.getHeapUsage before
and after a renderer heap snapshot. These stop the renderer and force
garbage collection. The session marks them as heap diagnostics.
Do not use their timing or working-set slopes as gates.

A native keyed wall delta keeps a lazy full-row getter for a late
reader. That getter shared a V8 closure context with the comparison
against the previous wall. Each previous wall contained its own
getter. The resulting chain kept whole typed wall columns alive
across hundreds of edits. A regression test marks twelve superseded
buffers by prototype and counts reachable instances with V8, after
two further edits clear the consumer bases. All twelve survived
before the fix, zero after. The getter now closes over just the
current buffer, static metadata, digest and its own row cache.

Hidden native traces, 1440 × 900. Each cell gives used JS heap and
backing storage after collection in MiB. Both runs are indicative.
The repeat includes immediate admission for motion. Stroke outcomes
can vary. This is a check of reachability across a return and Reset.

| Run | Load / swap MiB | Baseline | Leaving A | Back at A | After Reset |
| --- | --- | --- | --- | --- | --- |
| retain | 4.10 → 3.59 / 1901 | 144 / 669 | 221 / 913 | 225 / 916 | 240 / 980 |
| fixed | 3.43 → 5.15 / 1893 | 144 / 669 | 184 / 724 | 188 / 724 | 192 / 746 |

For these same runs, trace one shortest strong path to each
`JSArrayBufferData` larger than 0.15 MiB. Count paths containing both
the rows getter and a Uint32Array data field in their last 25 edges.
At the return there were 190 buffers (184.4 MiB) before and none
after. Following Reset there were 227 (222.7 MiB) before and one
(1.0 MiB) after. This is application retention. The units and held
pose arrays exclusively retained under 0.01 MiB in either graph.
Removing named harness, log, meter and stage-record references
disconnected 22.5 and 23.9 MiB at the return. That estimate excludes
shared objects. Transient JS allocations are substantial too. The
return probe collected 592 → 225 and 676 → 188 MiB of used JS heap.
These renderer snapshots do not measure worker heaps or GPU memory.

###### Confirmation of native delivery, A6

The desktop checks passed (458 Electron, 1074 renderer, 812 viewer,
TypeScript and Vite, load 2.72 → 7.12, swap 1893 MiB). The episode,
world and grid suites passed (72, load 7.12 → 3.25, swap 1893 MiB).
Timing under load above 3 is indicative throughout.

**Python engine.** Hidden 1440 × 900, `RESECTIONLAB_SANDBOX_WORLD=python`.
The controls showed “Paused · Python engine”. Use the A5 pause procedure
and compare against A5's final field images at tick/revision 520/521
and 640/641. I inspected both pairs. Each had zero different RGB pixels
out of 1424 × 1556. Load 2.75 → 2.75, swap 1901 MiB before, and
2.97 → 2.80, swap 1893 MiB after. Exclude the first target because
A5 missed the requested tick. The comparisons are in
`testcases/outputs/sandbox-20261214/a6/stills/python{520,640}-1440x900.png`.

**Short sessions.** Hidden native 1440 × 900, 120 s requested.
Filtered steps only. The gates for a complete programme still require
the complete programme.

* `move` (`--steps m`, load 1.96 → 2.42, swap 1893 MiB). Both
  meters gave 44.7/66.6/84.4 ms (p50/p95/max) for 189 matches,
  189 cancellations and no loss or unexplained outcome. p50/p95 ms
  0.5/24.5 intent, 4.2/18.4 mailbox, 1.2/1.4 tick, 0.6/0.9
  publication, 0.1/0.2 admission, 8.6/18.9 to frame, 3.3/3.7 CPU,
  20.4/22.6 fence. Worst 10 s 39.98 ticks/s and 42 fenced FPS.
  39.33 units/s, mean 1.017 ticks/unit, window occupied at 83/4900
  publisher samples, zero owed. Held 0/5729, released waits
  7.6/8.6/76.9 ms. Stale 0/5707, older wall 0/5707. Renderer slope
  −277.81 MiB/min over just 89.55 s.
* `contact` (`--steps a,b,c,d,e,f,g,x`, load 3.67 → 2.27, swap 1893
  MiB, indicative). Native 29.65 units/s, 1.350 ticks/unit, occupied
  at 1267/4895 decisions, zero owed at end. Worst 10 s 39.95 ticks/s,
  30.2 fenced FPS. First visible 82.6/554.4 ms, A3 82.2/581.3 ms.
  Of 108 inputs both meters had 3 unexplained, zero lost. Steps f
  and g each reported “the engine reported no removal for its strokes”.
  The parked-only / outside-only / both counts were 4/4/1 among 30
  matches ≥100 ms. Renderer slope −263.29 MiB/min over only 89.42 s.
  Displacement-only installs 4.6/9.8 ms (877, texture 0.3/0.4),
  cuts 13.8/34.6 (225), wet revisions 17.2/23.1 (956).
  Stale 454/4883, older wall 0/4883. Held 460/4905, released waits
  18.4/27.8/160.9 ms. In the A5 steady interval all 28 ticks changed
  fields, all 28 sent at 40 Hz, none blocked. Round trip 14.9/16.31 ms,
  installed 14.2/15.3 ms from receipt, fence 21.4/25.9 ms from
  submission. Held 0/28 and waits 13.2/14.4/14.9 ms.

First-visible p50/p95 ms for that contact filter. A5 load 2.94 → 3.28,
swap 1901 MiB. A6 load 3.67 → 2.27, swap 1893 MiB. Both indicative.
The stage spans overlap. One A6 action waited 1511.7 ms for removal
after consumption. The worker did not account for this delay.

| Class | Intent | Mailbox | Tick | Publication | Later POSE or cut worker | POSE admission or cut install | Ready to frame | CPU | Fence | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A5 move, 37 | 7.4/199.9 | 8.9/20.5 | 4.6/7.3 | 1.4/2.1 | 0/202.4 | 18.5/85.8 | 0/8.7 | 3.3/11.9 | 21.5/23 | 101.8/349.8 |
| A6 move, 41 | 2.6/59.4 | 10.9/24.5 | 4.7/9.4 | 1.4/29 | 0/0 | 13.1/26.1 | 1.7/10.9 | 3.3/4.4 | 21.7/36.8 | 72.2/252.7 |
| A5 cut, 10 | 16.7/37.3 | 12.6/28.4 | 19.9/29.9 | 28.7/425.2 | 10/70.5 | 15.6/32.7 | 49.3/228.5 | 3.7/37.1 | 14.8/22.8 | 160.6/728.6 |
| A6 cut, 11 | 0.8/51.1 | 18.6/47.2 | 21.1/37.7 | 3.1/51 | 13.8/67.1 | 16.1/43.3 | 40.3/93.3 | 3.7/48.2 | 21.9/43.9 | 149.5/1662.4 |

**Ten warmed resets.** Hidden native 1440 × 900, `--reset-cycles 10`,
normal collection, load 2.71 → 3.51, swap 1893 MiB (indicative).
Twelve native episodes, clean stop. Every Reset restored the same
baseline digest, 600 removed cells, zero removed sub-samples and no
holds. The initial cycle warms up. **PASS** on the Reset criteria.
The harness exits 2 for incomplete programme evidence on this filtered
run. The per-process totals below include main and utilities in the sum.
These are physical footprints in MiB.

| Cycle | Visible ms | Renderer | GPU | Sidecar | Total | Since warm-up |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 766 | 2203 | 1268 | 1149 | 4723.3 | 0.0 |
| 1 | 703 | 2012 | 1267 | 1011 | 4394.3 | -329.0 |
| 2 | 700 | 2008 | 1271 | 829 | 4221.3 | -502.0 |
| 3 | 720 | 1971 | 1268 | 835 | 4177.2 | -546.1 |
| 4 | 726 | 1902 | 1264 | 836 | 4105.3 | -618.0 |
| 5 | 724 | 2306 | 1270 | 839 | 4521.3 | -202.0 |
| 6 | 730 | 2257 | 1266 | 840 | 4470.3 | -253.0 |
| 7 | 730 | 2224 | 1274 | 841 | 4445.3 | -278.0 |
| 8 | 721 | 2138 | 1268 | 732 | 4248.2 | -475.1 |
| 9 | 721 | 2127 | 1273 | 743 | 4254.2 | -469.1 |
| 10 | 715 | 1986 | 1266 | 745 | 4106.2 | -617.1 |

**Recorded programmes after releasing superseded walls.** Hidden, native
selector unset. Rebuilt immediately before each capture, desktop
`1241d1e0`. Four episodes per size, each reported native and both
sessions stopped cleanly. Concurrent native contact work changed between
builds. At 1440 the other implementer's contact tests and rebuild also
ran during the session. The already loaded extension was captured at
launch. These are live strokes on shared builds, not paired inputs.
Environments in column headers apply throughout. NM means NOT MEASURED
on the official gate. Both runs are indicative.

| Gate or diagnostic | 1440 × 900, load 4.55 → 2.30, swap 1893 MiB | 1050 × 720, load 2.71 → 3.53, swap 1893 MiB |
| --- | --- | --- |
| Programme | FAIL f, 2/3 resets, 300.35 s | NM all steps reached, 2/3 resets, 307.2 s |
| Simulation ticks/s, all / worst 10 s | NM 40.05 / 39.84 | FAIL 40.05 / 38.89 |
| Owed ticks slope/min, peak, end | NM +0.11, 42, 0 | NM −0.05, 35, 0 |
| Fenced FPS, all / worst 10 s | FAIL 39.35 / 27.7 | NM 46.25 / 33.2 |
| Units, units/s, ticks/unit | 8443, 29.15, 1.372 | 9042, 30.57, 1.309 |
| Window free / occupied, % occupied | 8441/3139, 27.1% | 9040/2789, 23.6% |
| Send to install credit p50/p95 ms | 13.73/35.02 | 12.52/36.21 |
| First visible, matches, p50/p95/max ms | FAIL 195, 90/559/1085.9 | FAIL 167, 91/1945.3/8936.1 |
| Tip in view (A3), matches, p50/p95/max ms | FAIL 189, 86.7/559/1228.6 | FAIL 141, 84.5/746.1/19555.3 |
| Input count, unexplained first / A3, lost | FAIL 247, 6/7, 0 | FAIL 266, 34/49, 0 |
| Original stale flag | FAIL 983/11440 | FAIL 1277/13714 |
| Wall older than drawn POSE | 0/11440 | 0/13670 |
| Held frames, wait p50/p95/max ms | 997/11574, 19.3/32.9/996.4 | 1408/13873, 13.2/33.2/1711.8 |
| Steady contact, held, wait p50/p95 ms | PASS 1/72, 13/31 | PASS 3/104, 11.2/14.8 |
| Steady contact units/s, ticks/unit | 33.81, 1.183 | 40, 1 |
| Memory slopes, renderer / GPU / main / sidecar, MiB/min | FAIL +215.72/+9.06/+10.18/+11.98 | FAIL +47.07/−2.94/+2.17/−96.72 |
| Renderer working-set range, used heap, backing storage, MiB | 1233–2934, 176–911, 705–1333 | 1840–2850, 203–770, 704–1223 |
| Peak sampled total physical footprint, MiB | 4478.1 | 4428.1 |
| Removal, hold and liquid persisted | PASS all three | PASS all three |
| Further cutting at A, sub-samples | FAIL 4510 → 4510 | PASS 5519 → 6854 |
| Completed resets, visible ms | PASS 807, 655 | PASS 791, 747 |

One install credit in both. Unit totals include the pause flushes.
Occupancy counts non-control publication decisions. Each steady sample
covers three intervals identified with the same A5 probes. The 5% limit
applies to held frames. The wait p95 at 1440 still exceeded a refresh.
All episodes ended with zero ticks owed. The programme did not qualify
the backlog gate. At 1440 the exact failure was `step f: the engine
reported no removal for its strokes` on both visits. One step g also
had that reason. The receipt takes precedence over the progress log.
All steps succeeded at least once at 1050. The programme is unchanged.

The A3 command and first-visible command for a single input can differ.
For the latter breakdown join the exact episode, hand, input time and
winning first-visible duration. Use that winner's sequence throughout.
This recovers six of the 167 matches at 1050 omitted by a join on
the A3 sequence. Neither gate, duration nor classification changes.

| Stage p50/p95 ms or input count | 1440 × 900, load 4.55 → 2.30, swap 1893 MiB | 1050 × 720, load 2.71 → 3.53, swap 1893 MiB |
| --- | --- | --- |
| Displacement-only install, texture prep | 2722, 6.9/19.7, 0.3/0.7 | 2062, 5.6/15.3, 0.2/0.4 |
| All cut installs | 479, 15.4/35.3 | 535, 23/45.5 |
| Wet installs | 1964, 20.2/25.5 | 1226, 18.5/26.4 |
| Move first visible | 101, 71.3/316.8 | 80, 69.9/839.8 |
| Later POSE, receipt to admission | 0/247.9, 13.8/31.4 | 0/524.7, 13.2/30.1 |
| Cut first visible | 26, 168.5/286.9 | 34, 200.8/335.4 |
| Cut intent, mailbox, tick | 2/63.7, 19.8/45.3, 22.1/57 | 4.9/113.7, 23.9/76.4, 23.3/63.9 |
| Cut publication, decode | 20.6/97, 2/3.9 | 3.9/100.2, 2.4/4.3 |
| Cut worker, matched install | 15.7/63.2, 24.5/35.9 | 11.4/66.9, 26.8/48.8 |
| Cut ready to frame, CPU, fence | 51/93.2, 3.8/41, 22.2/84.1 | 47.7/102.1, 3.2/54.7, 16.3/45.8 |
| ≥100 ms, parked only / outside only / both | 83, 11/12/3 | 78, 6/18/6 |
| Remaining first-visible, diagnostic | 169, 77.3/226.5 | 137, 75.1/304.2 |

A5's attribution rule identifies overlap with 26/83 and 30/78
slow matches. Display and camera choices remain unchanged. Used JS
heap slopes after the first 30 s were +47.14/+23.46 MiB/min, total
V8 heap +59.63/+35.67 and backing storage +2.33/+32.00. The renderer
working set includes more than the collector's live bytes. It still
failed after removal of the wall chain.

**Moves in contact.** Join a matched move to its exact effect revision
in the digest-matched replay. A positive native contact row count on
the moving hand identifies contact. All such moves in these four sessions
also had contact on the preceding tick. Report the broader either-hand
subset separately, since a retained hold on the other hand also loads
the solver. The small moving-hand subsets make their p95 the maximum.
Do not use all moves in a contact programme as a substitute for this test.

| Capture | Load / swap MiB | Moving hand, n and p50/p95 ms | Either hand, n and p50/p95 ms |
| --- | --- | --- | --- |
| A5 1440 | 2.68 → 3.27 / 1901 | 9, 84/154.3 | 55, 116.6/270.2 |
| A5 1050 | 3.76 → 3.14 / 1901 | 2, 73.4/111.5 | 45, 109.2/187.3 |
| A6 1440 | 4.55 → 2.30 / 1893 | 6, 82.1/174.3 | 51, 94/174.3 |
| A6 1050 | 2.71 → 3.53 / 1893 | 7, 113.1/1149.7 | 33, 74.5/155.9 |

**Replay.** The saved extension hashes start with `0a4b302a1a2fd4f8`
and `e2efd66b17fb6cab`. All episode IDs, tick counts and exact final
digests matched the recordings with no rebaseline or law override.
Replay load 2.85 → 3.21 and 3.72 → 4.26, swap 1893 MiB throughout
(indicative). Run directories `full1440` and `full1050` under
`qc/sandbox-20261214/a6` on the owner's drive. The six summariser tests
passed at load 3.21 → 2.94, swap 1893 MiB.

| Width | Ticks | Replay load at end | Exact recorded SHA-256 |
| --- | ---: | ---: | --- |
| 1440 | 5116 | 3.26 | `sha256:6283a739239069faf691d1de4fed512cc1a2e7120da798f86356b269db03ffec` |
| 1440 | 1 | 3.08 | `sha256:68123fcac483d7f8f69e35609650f7577be0a8dd7ad7cadd12bbc336e5f03560` |
| 1440 | 9 | 3.08 | `sha256:00456019fcc2cca31c1cf432fa154e90c66115175494126cca787f990bd77bad` |
| 1440 | 6458 | 3.4 | `sha256:fd2d35144b615e7036568aa049124e0049a1af39d169813802585af516f15d2e` |
| 1050 | 4803 | 3.69 | `sha256:4a78b7c1cbfb02df0847071aec5b396047b0175c23301d57de84d85ffd0d67cd` |
| 1050 | 3965 | 4.42 | `sha256:97062b3fc46d2dbb622d474d357f615340a3ee44a9af8404c7fa1cd4a2d705a6` |
| 1050 | 6 | 4.23 | `sha256:dbadc434be5b74d0c6f8ff40fcfa5b56a04627764e780f1a614fc6a99d826e05` |
| 1050 | 3062 | 4.26 | `sha256:b2a3a95eb04d8b14493a2e4b20bf36a06a63d1c081cd3d88d0219a3830702b45` |

###### Allocation pressure after native delivery

Sample renderer allocations every 256 KiB with the debugger's heap
profiler, including objects collected by minor and major GC. Hidden native
1440 × 900, steps a–g and j, 145 s requested, through the return and Reset.
These are sampled cumulative allocations over different live sessions.
Only the ordinary sessions qualify the working-set gate.

| Diagnostic | Load / swap MiB | Wall s, units / fences | Total MiB | Volume key | Map constructor insertions | Working set MiB |
| --- | --- | --- | ---: | ---: | ---: | --- |
| allocBefore | 3.89 → 3.29 / 1893 | 153.7, 4605/6002 | 36336.8 | 2506 | 2059 | 2057–2980 |
| allocAfter | 2.62 → 3.15 / 1893 | 146.7, 4626/6470 | 28955.8 | 17 | 278 | 1911–2692 |

The first run attributed 806 MiB just to insertions in the geometry
counter's Set. The second change tags current uploads by generation
with weak keys. It still reads every attribute on every instrumented
frame. The native episode also indexes each immutable moved-cell array
once for the registered surface, wet floor and surgical effect readers.
The volume memo uses the inputs to the raster key so motion alone no
longer serializes the entire raster on every tick. The repeat still
attributed 2869 MiB to coating updates, 2067 MiB to accepted surface
motion, 1253 MiB to its rest stencil and 1200 MiB to field overlays.
Both profiles are indicative. The profiler measures churn. It cannot
ascribe the working-set slope to the harness.

Desktop checks after this change (load 4.26 → 8.20, swap 1893 MiB,
indicative) passed 458 Electron, 1074 renderer and 814 viewer tests,
TypeScript and the Vite production build. Tests cover shared interleaved
uploads, replaced attributes and isolation of the immutable native index.

###### Final A6 programmes and replay

Desktop `ed0296b1`, hidden app, selector unset, one installation credit.
No sampler or forced collection. The Python-engine repeat at 1440 × 900
(load 2.81 → 2.66, swap 1893 MiB) used the same A5 stills (load 2.75,
swap 1901 MiB). I inspected both `stillsFinal/python{520,640}-1440x900.png`
pairs in the local A6 directory. At both matching tick/revision pairs,
four of 1424 × 1556 pixels differed, max channel delta 3. They are the
outer two pixels of each rounded bottom corner, on the final two rows.
Every interior pixel matched. Neither build hit the first pause target.

**Reset check.** Hidden 1440 × 900, load 2.25 → 3.92, swap 1893 MiB
(indicative). Twelve native episodes. Same baseline digest, 600 removed
cells, zero removed sub-samples, no holds after every Reset. Cycle 0
warms up. Peak physical footprint 4463.3 MiB, maximum subsequent
Reset-to-visible 742 ms. The tenth total was 331.1 MiB below warm-up
while the renderer component was 150 MiB above. **PASS** on the Reset
criteria for the whole app. This filtered run still reports incomplete
programme evidence (exit 2). All memory columns are MiB.

| Cycle | Visible ms | Renderer | GPU | Sidecar | Total | Since warm-up |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 747 | 2131 | 1070 | 1151 | 4463.3 | 0.0 |
| 1 | 705 | 1958 | 1053 | 1172 | 4293.3 | -170.0 |
| 2 | 742 | 1966 | 1060 | 1193 | 4323.4 | -139.9 |
| 3 | 722 | 1909 | 1060 | 1202 | 4272.2 | -191.1 |
| 4 | 728 | 2336 | 1053 | 665 | 4157.2 | -306.1 |
| 5 | 706 | 2165 | 1053 | 666 | 3991.2 | -472.1 |
| 6 | 712 | 2100 | 1052 | 668 | 3924.2 | -539.1 |
| 7 | 712 | 2081 | 1065 | 670 | 3923.2 | -540.1 |
| 8 | 720 | 2021 | 1060 | 676 | 3864.2 | -599.1 |
| 9 | 712 | 1924 | 1065 | 682 | 3783.2 | -680.1 |
| 10 | 719 | 2281 | 1055 | 689 | 4132.2 | -331.1 |

**Filtered steps, 120 s requested at 1440 × 900.** With `--steps m`,
load 1.98 → 1.30, swap 1893 MiB, 189 matches on both meters at
46.8/67.3/74 ms p50/p95/max, 189 cancelled, none lost or unexplained.
Worst 10 s 39.97 ticks/s and 42 fenced FPS. Sent 39.38 units/s,
1.016 ticks/unit, 77/4899 occupied, no owed ticks. Held 0/5774,
released waits 6.7/7.7/74.6 ms. Stale 0/5751, older wall 0/5751.

With `--steps a,b,c,d,e,f,g,x`, load 4.54 → 3.12, swap 1893 MiB
(indicative), 31.52 units/s, 1.269 ticks/unit, 1166/5505 occupied,
zero owed at end. Worst 10 s 38.77 ticks/s and 33.2 fenced FPS.
First visible 73.2/579.6 ms, A3 71.6/566.3, both 4 unexplained and
zero lost. Step f reported no removal. Stale 522/5667, older wall
0/5667, held 523/5690, released waits 15.3/31.6/127.2 ms. Renderer
+96.7 MiB/min over 104.67 s. Of 36 slow matches the parked only,
outside only and both counts were 4/8/2. Displacement-only installs
6.6/16 ms (1748, texture 0.3/0.6), cut installs 14.2/34.7 (276),
wet 16.2/19.8 (1091). In steady contact, 28 changed ticks at 40 Hz,
27 sends at 38.57 Hz, 1.037 ticks/send. Install-credit round trip
12.78/15.22 ms, GPU fence 21.6/33.3 ms. Held 0/27, released waits
11.4/13/13.4 ms.

| Same contact run, p50/p95 ms | Intent | Mailbox | Tick | Publication | Later POSE or cut worker | POSE admission or cut install | Ready to frame | CPU | Fence | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Move, 50 | 1.4/37.2 | 12.6/27.8 | 3.8/19.5 | 1.3/1.9 | 0/272.4 | 11.9/25.4 | 2.5/21.3 | 3.1/4.2 | 21.4/38.5 | 68/345.1 |
| Cut, 16 | 2/50.3 | 20.4/110.7 | 20.3/59.4 | 2.9/59.9 | 8.4/58.6 | 20.6/41 | 32.6/91.8 | 3.5/45.8 | 21.8/29.6 | 138.9/254.5 |

**Five-minute programmes.** Both used native extension
`e2efd66b17fb6cab00d9f0d0c7ec6b0bc267abaebdc53381939c53d8ae966d12`.
All episodes were native and both sessions stopped cleanly. Both
environments are indicative. NM means NOT MEASURED. The harness
requires three Resets for the programme. At each size one of two
visits to B had the reason `step f: the engine reported no removal
for its strokes` and the other succeeded. No change to step f.

| Gate or diagnostic | 1440 × 900, load 3.43 → 3.66, swap 1893 MiB | 1050 × 720, load 3.36 → 2.70, swap 1893 MiB |
| --- | --- | --- |
| Programme | PASS a–j and x, 3/3 resets, 303.75 s | NM a–j and x, 2/3 resets, 300.96 s |
| Simulation ticks/s, all / worst 10 s | FAIL 40.01 / 39.41 | FAIL 40 / 38.92 |
| Owed ticks slope/min, peak, end | PASS +0.12, 37, 0 | NM −0.05, 36, 0 |
| Fenced FPS, all / worst 10 s | FAIL 44.78 / 14.47 | FAIL 43.36 / 27.29 |
| Worst window start, active s and frames | 120, 2.14, 31 (pause) | 220, 8.17, 223 (cut) |
| Units, units/s, mean ticks/unit | 8915, 30.55, 1.310 | 8835, 30.47, 1.313 |
| Window free / occupied, % occupied | 8914/2761, 23.6% | 8834/2764, 23.8% |
| First visible, matches, p50/p95/max ms | FAIL 194, 85.9/1147.2/8324.1 | FAIL 193, 86.7/590.6/1295.5 |
| Tip in view (A3), matches, p50/p95/max ms | FAIL 181, 90.8/561.9/9046.5 | FAIL 188, 86.7/656.8/1449.3 |
| Input count, unexplained first / A3, lost | FAIL 252, 7/9, 0 | FAIL 256, 7/7, 0 |
| Original stale flag | FAIL 1034/13073 | FAIL 999/12613 |
| Wall older than drawn POSE | 0/13073 | 0/12578 |
| Held frames, wait p50/p95/max ms | 1068/13273, 14.7/32.5/1663.3 | 1044/12742, 14.6/32.8/1734.9 |
| Steady contact, held, wait p50/p95 ms | PASS 0/85, 12.4/22.3 | PASS 1/84, 11.1/22.1 |
| Memory slopes, renderer / GPU / main / sidecar, MiB/min | FAIL +187.36/−4.67/+11.34/+33.45 | FAIL +31.10/−19.23/+12.91/−54.06 |
| Renderer working set, used heap, backing storage ranges, MiB | 1584–3090, 190–797, 704–1415 | 2077–2802, 201–774, 704–1245 |
| Peak sampled total physical footprint, MiB | PASS 5169.1 | PASS 4604.1 |
| Removal, hold and liquid persisted | PASS all three | PASS all three |
| Further cutting at A, sub-samples | PASS 4634 → 6059 | PASS 4104 → 5334 |
| Completed resets, visible ms | PASS 830, 958, 649 | PASS 817, 632 |

The worst official window includes the active portion around Pause at
1440. The next worst had 305 frames in 10 s. At 1050 the next worst had
282 in 10 s. These windows still count. The queue never exceeded the
one-credit limit and all episodes ended at zero owed ticks. The 5% hold
criterion is met in steady contact only. It covers the three A5 probe
intervals per size. For the full session the held shares were 8.0% and
8.2%. The original stale flag still catches frames while work is pending.

| First-visible stages p50/p95 ms or input count | 1440 × 900, load 3.43 → 3.66, swap 1893 MiB | 1050 × 720, load 3.36 → 2.70, swap 1893 MiB |
| --- | --- | --- |
| All moves | 95, 67.9/1095.7 | 93, 65.9/533.2 |
| Later POSE, receipt to admission | 0/1053.9, 13.1/28.4 | 0/475.9, 15.4/32.3 |
| Cuts | 31, 157.2/291.2 | 30, 176.7/290 |
| Cut intent, mailbox, tick | 1.2/61.4, 22.3/43.5, 23.4/60.4 | 1.1/40.1, 24.3/55.8, 24.4/60.2 |
| Consumption to removal, publication, later FIELD | 0/0, 3.6/59.1, 0/0 | 0/0, 32.1/101.4, 0/0 |
| Cut decode, worker, matched install | 2.1/4.1, 12.5/62.3, 23.6/42.1 | 2.8/4.1, 11.6/58.1, 25.3/47.3 |
| Cut ready to frame, CPU, fence | 35.1/105.4, 3/47.1, 18.4/40.9 | 45.9/82.5, 4/53.1, 19/44.3 |
| ≥100 ms, parked only / outside only / both | 78, 12/14/2 | 81, 13/10/2 |
| Remaining matches, diagnostic only | 166, 71.8/175.7 | 168, 71.1/240.1 |
| Moving hand in contact, input count and p50/p95 | 6, 95.3/155.2 | 5, 97.1/155.5 |
| Either hand in contact | 52, 89/162.7 | 46, 88.7/144.5 |
| Install credit RTT over run | 14.2/34.4 | 11.81/34.63 |
| Steady units/s, mean ticks/unit, occupied | 34.76, 1.137, 11/84 | 26.67, 1.518, 28/84 |
| Steady install credit RTT | 14.01/26.57 | 12.31/26.9 |
| Displacement-only installs, texture prep | 4053, 8.8/18.3, 0.4/0.6 | 2795, 7.3/17, 0.3/0.7 |
| All cut installs | 607, 21.5/39.3 | 461, 24/43.6 |
| Wet installs | 1915, 17.7/23.2 | 1938, 18.8/25.9 |

Use the capture environments above for this breakdown. The steady
intervals use send time for rate and the revision gap to the preceding
send for ticks/unit, even if it was just outside the interval. For
the contact split the moving hand had native contact rows both at
the effect and on the immediately preceding tick. These small subsets
have p95 equal to the maximum. The slowest such move at 1440 took
37.7 ms to the matched intent, 61.1 ms for the tick, 25.3 ms for
pose admission and 16.6 ms for the fence. At 1050 those spans were
45.5, 54.8, 25.5 and 19.9 ms. The parked and off-screen overlap
was 28/78 and 25/81 of the slow tail. Most slow responses remain
outside those labels. Their diagnostic exclusion still misses 100 ms.

After the retention and allocation changes, the working-set gate
still **fails**. The matched working-set interval gave used JS heap
slopes +7.35/+18.14, heap capacity +58.13/+66.56 and backing storage
+13.01/+27.96 MiB/min. The deleted wall chain and the meter's temporary
sets were real costs. Neither explains the remaining process growth.
A next measurement could separate worker heaps, resident mapped pages
and allocator capacity in a process trace across a Reset. For latency,
separate repeated intent dispatch from long contact ticks, then measure
the time between worker completion and the next eligible settled frame.
The credit return itself can also wait nearly a tick for the publisher
to service it. The parked-tool and camera choices remain open.

**Final replay.** From the recorded builds `again1440` and `again1050`
on the owner's drive, all nine episodes matched the original episode IDs,
tick counts and final digests. No rebaseline, stale build or law override.
The replay totals were 11677 ticks at load 2.69 → 3.88 and 11603 at
4.06 → 4.64, swap 1893 MiB throughout (indicative). Local summaries and
checksums are under `testcases/outputs/sandbox-20261214/a6`.

| Width | Ticks | Replay load at end | Exact recorded SHA-256 |
| --- | ---: | ---: | --- |
| 1440 | 4786 | 3.25 | `sha256:4c70445e65d1d0fcef6661fd731c4f602d8ef381f135b531a00862f7a86ea333` |
| 1440 | 4337 | 3.94 | `sha256:7dcfe6433ff6d09c03954ec24024a8b2eb7977436df4b43645da60e61672a99e` |
| 1440 | 5 | 3.86 | `sha256:4d338bdb4c5cb1b85186085d4b2ce903b057411cdb2d33dbb03a9c011b029b2e` |
| 1440 | 1160 | 3.86 | `sha256:4cfb9e6583e8fc35bfa245ea94b3bc647f50f1ee8062f3b20c7420214a2f3972` |
| 1440 | 1389 | 3.96 | `sha256:d1e0d2ccba3dd30a9845455349698b49bb340725056ada4bc310784c2f3e730f` |
| 1050 | 4885 | 4.79 | `sha256:7dfc736c9162605e59401692a0eff33cc6afe6db830f2cc3f1a2420b202ab66c` |
| 1050 | 3900 | 5.28 | `sha256:cd3875570c329ea242aabfdd8f433356b176a7adc3e88803ac720b2fa9552de2` |
| 1050 | 5 | 5.28 | `sha256:4d338bdb4c5cb1b85186085d4b2ce903b057411cdb2d33dbb03a9c011b029b2e` |
| 1050 | 2813 | 5.04 | `sha256:8c38ecd4a520bd00254befbaa5e8551a0fe020b6afe6c837ab9477da589db6e1` |

##### Frames and visible response (A7, December 15)

A6 reanalysis from the archived traces. Times below are milliseconds,
median/p95. Both columns are indicative (one-minute load above 3).
Frame time after submission is an upper bound to the successful fence
poll. A6 did not capture individual GPU passes or GC pauses.

| Worst fixed window, excluding pause and Reset as before | 1440 × 900, load 3.43 → 3.66, swap 1893 MiB | 1050 × 720, load 3.36 → 2.70, swap 1893 MiB |
| --- | ---: | ---: |
| Offset s, active s, completed FPS | 120, 2.14, 14.47 | 220, 8.17, 27.29 |
| Programme | i → a, idle on Resume | g, return cut → j → x |
| Native ticks, units sent/s | 83, 5.1 | 327, 18.8 |
| Viewer installs, cost | 11, 1.9/142.8 | 162, 26.2/34.3 |
| Inter-fence gaps containing multiple installs | 0/30 | 4/222 |
| Band builds, worker time | 1, 195.2 | 36, 11.3/66.7 |
| Submission CPU, fence wait (episode frames) | 3.4/214.3, 11.2/48.2 | 4.1/5.0, 31.4/48.5 |
| Wet floor and liquid | 0.1/14.4 | 11.4/12.4 |

The first unit after returning from Anatomy took 1668 ms at 1440
(load 3.43 → 3.66, swap 1893 MiB, indicative). The wall and tumour rim
were being rebuilt. The native window of one precludes a burst of
queued successors. The hidden CPU profile with N4 controls and steps
a,b,c,d,e,i at 1440 (load 2.76 → 3.86, swap 104 MiB, indicative)
reproduced 8.5 FPS in the first two seconds after Resume. Nine consecutive
153–155 ms tasks coincided with the depth probe's full mesh traversal
(272 profile samples under surfaceAlong, longest main-thread GC slice
1.79 ms). The same run spanned four stroke queries of 76–92 ms including
12–24 ms restore. The publisher woke within 0.41 ms across all four.
It sent 0/4, 4/4, 1/3 and 2/3 units per tick respectively. Every miss
was blocked on credit. The query uses a separate view lock and stays
on its existing path.

The viewer now uses its native ray accelerator even while the first native
wall is pending. The probe still intersects the displayed meshes. The wet
floor reads guarded position offsets without computing inverse-transpose
normals that it never uses. The same steps after those changes (1440,
load 3.13 → 4.27, swap 96 MiB, indicative) reached 35.5 FPS over the
first two seconds on return. One 209 ms task remained. CPU p95 for
install, anatomy and slices was 0/3.7/0.2 ms with maxima 134.7/72.4/0.2.
An instrumented build split the asynchronous GPU query into consecutive
install, anatomy and slices intervals (p95 0.12/11.65/7.48 ms, only
available queries). Longest GC slice in that interval was 1.63 ms.
Across the filtered runs, wet-floor p95 on wet units was 10.2 ms before
(load 2.76 → 3.86, swap 104 MiB) and 9.3 ms after (3.13 → 4.27, swap
96 MiB). Both are indicative and include CPU and allocation sampling.

###### The first cut and the install credit

The original `readyToFrame` starts at FIELD **decoder apply** and includes
worker preparation and installation. The new `installedToFrame` starts
at the end of the matched unit's install span, counting zero intervening
wait when installation finishes within its own frame. On A6 the latter
p95 was 1.5 ms (1440, load 3.43 → 3.66, swap 1893 MiB) and 1.2 ms
(1050, load 3.36 → 2.70, swap 1893 MiB), both indicative. There was
little to win by changing the frame scheduler.

For the native worker the pial clip of a source face depends on its
lattice neighbourhood. An unchanged rim lattice now carries one map of
face clips forward, invalidated by the bounding box of all changed
signed samples with a further halo for crease interpolation. Crossing,
weld and tile order stay the same. A fresh build is the test oracle.

Publication has two intervals with the default single credit. A6 p95
time from first removal tick to the preceding install credit was 37.2
and 83.6 ms, then 26.8 and 27.4 ms from credit or tick end (whichever
was later) to first covering unit. Same indicative environments as above.
The publisher was sleeping until the next tick or mailbox poll even with
a complete waiting unit. It now checks for credit while blocked and can
release the last complete sample before another tick. No part of a
newer sample can enter that unit. The control query is unchanged.

A hidden 120 s a,b,c,d,e,f,g,x check at 1440 with N4 (load 3.72 → 3.95,
swap 88 MiB, indicative) gave 4.0 ms p95 for the post-credit interval.
But a cut waited 374.8 ms for credit. Gaps between sends began 5, 30361,
60387 and 90382 ms into the session and lasted 365–420 ms. The harness
started physical footprint sampling at 0, 30364, 60371 and 90377 ms
relative to its initial sample. It ran macOS footprint synchronously in
Electron main, blocking the state relay. Acquisition is now asynchronous
and serialized. The processes, sampling period, Reset waits and final
sample remain in place. Step g in the original run failed with “a vessel
blocks the cutter before it can reach tissue it can fragment”. No
programme, control or drawing choice changed.

The repeat with asynchronous sampling (same filter at 1440, load 3.41 →
5.17, swap 1503 → 1852 MiB, indicative) took six physical samples,
including the final sample, with no gap between active sends over
250 ms. Cut p95 was still 1064.4 ms with 912.1 ms from consumption to
first removal. Publication p95 was 55.1 ms (53.5 awaiting credit,
4.5 after), worker 71.5, install 32.9, installed to frame 2.1, submit
37.9, fence 27.2, removal to fence 145.8. Percentiles overlap and do not
add. Worst window 28.6 FPS. Step f timed out waiting for native stroke
answer, g reported the same vessel. Neither the interaction nor cut
latency gate passed. A next experiment would partition changing rim
loops before surface extraction. Shorter physical travel to the first
cut is a controls question and would change the experiment.

###### Motion during contact with N4

The same 120 s recorded cut check (1440, load 3.72 → 3.95, swap 88
MiB, indicative) yielded only four A4 moves with contact rows for the
moving hand both at the effect tick and one tick earlier. Join by
episode and revision to the exact replay. Their p95 was 72.6 ms,
including 2.0 to intent, 0.6 IPC, 28.4 mailbox, 6.6 tick and 35.0
effect to fence (13.6 decode to pose admission, 3.2 submission and
15.7 fence). The sample is small. It gives no basis for changing the
control law. Replay reproduced all 4908 ticks, digest
`eb1e195c9964c323a80a9c24428f0b6843ad24f24606afaf92ee44da6ea5930b`
(replay launch load 3.77, sampled 9.29, swap 88 → 185 MiB, indicative).

###### Field or card and the two renderer sizes

The additional A7 row uses [committed hand and depth evidence](episode-stream-contract.md#presented-hand-and-depth-evidence-a7).
For motion outside the field it can count changed depth, for a parked
exchange a changed mounted tool, and for insertion, withdrawal or power
a changed hand state. These are the only visible responses available
before the instrument enters the field. In-view commands (even with only
the shaft in view), removal, liquid and hold keep A4. A3 and A4 remain
separate gates. In particular an exchange requested while the previous
tool is still visible keeps A4 even if the exchange later finishes at
the tray. The card subscribes to native accepted poses. A new sequence
outside the view also samples depth without waiting for the periodic
ray. The meter requires changed committed text, matching episode, pose
revision and applied sequence, an engine effect and the frame fence.

The A6 recordings have process samples and resource counts, without
allocation stacks. Their renderer working-set slopes at 1440 and 1050
were +187.36 and +31.10 MiB/min. Corresponding known targets occupied
84–85 and 57 MiB and geometry 251–287 MiB in both (load 3.43 → 3.66
and 3.36 → 2.70, swap 1893 MiB, indicative). Re-profile the same
a,b,c,d,e,i filter for 110 s at each size with CPU and allocation
sampling, including reclaimed objects. The table counts cumulative
MiB, with self allocations in the two wet loops. Targets include
known render attachments. The session takes no regular image readbacks.

| Profile | Load / swap MiB | Units / frames sampled | Target changes | Total MiB | Floor | Coat |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| mem1440 | 3.91 → 4.08 / 2635 → 2619 | 3538 / 4588 | 2 | 38726 | 3921 | 3403 |
| mem1050 | 2.91 → 4.17 / 1766 → 2299 | 3419 / 4608 | 1 | 39420 | 4466 | 2239 |
| wet1440 after reuse | 2.06 → 2.77 / 2323 → 2315 | 3615 / 4677 | 2 | 34138 | 2548 | 2723 |

A second pair at 1440 without profilers used normal instrumentation
and then disabled the latency batches, field observer and expensive
frame detail. The latter is diagnostic only. Both kept the same
programme, process sampling, drawn content and fences. These short
windows and all four elevated-load runs are indicative.

| Run | Launch load / swap MiB | Session load / swap MiB | Trace MiB | Fit s | Renderer MiB/min | Physical renderer MiB/min over all samples |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| normal | 3.93 / 2115 | 4.88 → 4.95 / 2107 → 2651 | 40.44 | 99.9 | −5.52 | +135.19 |
| reduced | 3.97 / 2531 | 4.29 → 5.85 / 2515 → 2483 | 0.42 | 88.8 | +225.53 | +98.60 |

Detailed recording does consume memory. Positive slopes persist without
it. Neither recording nor render-target size explains the difference
between sessions. Physical and resident trends can even disagree under
swap. No forced collection or adjustment to the memory gate was used.


The app now borrows corner and triangle storage for one synchronous
native coat update and reuses the winning ledger cell instead of
probing twice. On the same filter, cumulative allocation under
refreshCoat fell from 10589 MiB (mem1440) to 7342 MiB (wet1440),
with the environments in the table. The latter short working-set
slope was −49.74 MiB/min. Counts and load differed, so use the full
sessions for the gate. The full-floor test compares position, normal
and colour arrays on successive ledgers including a dry cavity.

###### Confirmation of frames and visible response (A7)

Hidden sessions at 1440 × 900 requested 120 s each with the normal meters.
The guard admitted Electron only below load four. The harness measures its
own start after loading the case. Load is the one-minute average throughout,
swap is used MiB. Any reading above three makes a run indicative. The
filtered steps do not qualify the programme gate. Times are ms, p95.

| Steps | Launch load / swap | Session load / swap | Wall s | Worst FPS / ticks per s | A3 / A4 / A7 | Stale / checked | Older wall / checked | Held / presented | Held p95 |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- | ---: |
| m | 2.74 / 2315 | 3.00 → 3.14 / 2315 → 2291 | 120.4 | 42.8 / 39.97 | 67.8 / 67.8 / 67.8 | 0/5741 | 0/5741 | 1/5766 | 8.2 |
| a–g,x | 3.81 / 2043 | 5.16 → 5.92 / 2933 → 3285 | 121.5 | 28.9 / 39.87 | 1006.3 / 996.3 / 785.8 | 553/4934 | 0/4884 | 553/4962 | 38.3 |
| a–e | 3.57 / 3241 | 3.89 → 4.55 / 3241 → 3246 | 124.2 | 32.3 / 39.26 | 742.7 / 593.8 / 568.5 | 502/5403 | 0/5362 | 503/5427 | 35.1 |

In a–g,x steady contact had zero holds over 63 completed frames. Step f
reported “Timed out waiting for native stroke answer”. In a–e, cut
p95 was 1294.1, including a 1138.5 p95 interval from command tick to
first removal. From removal to fence it was 174.6. Environments as in
the table. The earlier a,b filter ran out of programme after four cycles
and 56.6 s (launch 3.42 / 3269, session 3.22 → 4.55 / 3269 → 3261,
indicative). Its 743.9 ms cut p95 is excluded from the 120 s results.
No change was made to the programme.

Both main programmes requested 420 s on the same rebuilt native extension
(`daf884579915`), using N4 controls and the ordinary single credit.
`RESECTIONLAB_NATIVE_RECORD_DIR` recorded every episode. The harness
header's “unrecorded” refers to its separate optional session recording.
The original IDs, ticks and digests are checked against the native logs
below. These live results are indicative. Each column gives session
load and swap MiB, also for the following breakdowns unless labelled A6.

| Gate or check | 1440 × 900, 2.99 → 4.58 / 3261 → 3249 | 1050 × 720, 5.71 → 3.86 / 3238 → 4158 |
| --- | --- | --- |
| Load and swap at Electron launch | 3.09 / 3261 | 3.75 / 3238 |
| Programme, wall s and Resets | PASS 422.9, 3/3 | PASS 430.1, 3/3 |
| Session / worst 10 s ticks per second | PASS 40.01 / 39.78 | FAIL 40.02 / 37.24 |
| Tick p50/p95 ms | 4.16/40 | 2.85/40.73 |
| Backlog slope per min, owed at every end | PASS −0.02, zero | PASS −0.02, zero |
| Units/s, ticks per unit, full credit decisions | 31.74, 1.261, 53.8% | 33.02, 1.211, 46.1% |
| Session / worst 10 s fenced FPS | FAIL 43.11 / 24.96 | FAIL 43.19 / 26.2 |
| A3 / A4 / A7 p95 ms | FAIL 919.2 / 1058.7 / 649 | FAIL 1222.5 / 1319.3 / 636.6 |
| Inputs, lost in any meter, unexplained A3 / A4 / A7 | FAIL 349, 0, 8 / 6 / 6 | FAIL 271, 0, 9 / 6 / 5 |
| Original stale | FAIL 1714/17539 | FAIL 1106/17919 |
| Older wall at drawn pose | PASS 0/17353 | PASS 0/17772 |
| All holds, wait p50/p95/max ms | 1936/17811, 14.5/41.8/1055.4 | 1244/18163, 16.5/41.8/801.7 |
| Steady contact holds, wait p95 ms | FAIL 7/115 (6.1%), 28.5 | PASS 0/57, 21.5 |
| Peak sampled physical MiB | PASS 4664.2 | PASS 5013.2 |
| MiB/min renderer, GPU, main, sidecar | FAIL +37.72, −3.05, +0.82, +0.92 | FAIL +190.21, +2.93, +10.48, +28.54 |
| Slowest settled Reset ms | 1892.8 | 1027 |
| Removal, hold, liquid, further cutting, Reset persistence | all PASS | all PASS |

The programme requires a successful instance of each step. At 1050 one
of three c attempts failed with the exchange timeout for the brain
retractor followed by suction gripping nothing. Two d attempts failed,
once for no retained hold and once for the left retractor blocking the
stroke. All f attempts passed in both full sessions. Of A7's unresolved
inputs at 1440, three were releases and three applied tools without a
verified visible change. At 1050 two were releases, two motion commands
and one apply. None was counted as a response.

Both worst windows now cover the return cut. At 1440 the window at
210 s had 8.69 active seconds before Reset, 101 installs (p50/p95
34.5/57.7 ms), 53 band builds (30.7/58.7) and a 981 ms long task.
At 1050 the window at 390 s included f and g, 168 installs (26.9/42.3),
56 builds (7.9/56.4) and a 533 ms long task. Only 1/216 and 2/261
successive fence intervals contained two installs. CPU p95 for cavity
update was 33.8/32.5 ms and for a surface ray 20.9/17 ms. No evidence
for solving this with a larger queue. The original short Resume stall
improved, while the whole-session FPS gate still fails.

| Input p95 ms | 1440 A3 | A4 | A7 | 1050 A3 | A4 | A7 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Move or steer | 475.8 | 377.2 | 147.3 | 995.5 | 830.4 | 141.4 |
| Cut | 945.1 | 945.1 | 945.1 | 1131.3 | 1131.3 | 1131.3 |
| Exchange | 2272.5 | 1930.4 | 649 | 2462.3 | 3603 | 764.3 |
| Place | 116.2 | 1697.9 | 448.1 | 113 | 1656.1 | 656.9 |
| Withdraw | 117.3 | 117.3 | 117.3 | 518.3 | 321.6 | 321.6 |
| Activate | — | — | — | 51.5 | 51.5 | 51.5 |
| Deactivate | — | — | — | 47.1 | 47.1 | 47.1 |
| Hold | 1235.5 | 919.2 | 919.2 | 2063.3 | 73.8 | 73.8 |
| Grasp | 121 | 121 | 121 | 101.7 | 101.7 | 101.7 |
| Irrigate | 159.2 | 159.2 | 159.2 | 145.8 | 145.8 | 145.8 |
| Apply | 173.7 | 173.7 | 173.7 | 132.6 | 132.6 | 132.6 |
| All matched n | 268 | 278 | 278 | 201 | 212 | 213 |

Use A7 for the operator response, with the per-class eligibility above.
A4 remains 409.7/682.7 ms worse at p95. At input, 32 parked and 5 other
out-of-frame hands accounted for 37/148 A4 responses of at least 100 ms
at 1440, and 23 plus 4 for 27/123 at 1050. Under A6's distinct test
of visibility *between effect and response*, parked-only / off-screen-only /
both account for 21/14/3 and 12/14/5. Excluding those A6 subsets still
gives 557.6 and 518.3 ms p95. No such exclusion is used in a gate.

| Cut p95 ms | A6 1440, 3.43 → 3.66 / 1893 | A7 1440 | A6 1050, 3.36 → 2.70 / 1893 | A7 1050 |
| --- | ---: | ---: | ---: | ---: |
| Matched inputs | 31 | 66 | 30 | 56 |
| Intent / mailbox / tick | 61.4/43.5/60.4 | 106.4/24.6/38.8 | 40.1/55.8/60.2 | 126.1/36.2/62.3 |
| Consumption to removal | 0 | 837.5 | 0 | 935.9 |
| Publication | 59.1 | 76.4 | 101.4 | 107 |
| Of which waiting for prior credit / time after | 37.2/26.8 | 73.4/4.5 | 83.6/27.4 | 103.5/5.4 |
| Decode / worker / install | 4.1/62.3/42.1 | 4.3/85.4/56.2 | 4.1/58.1/47.3 | 5.4/74/48.2 |
| Decoder apply to frame / installed to frame | 105.4/1.5 | 120/2.9 | 82.5/1.2 | 101/1.8 |
| Submission / fence | 47.1/40.9 | 61.5/38 | 53.1/44.3 | 56.5/48.8 |
| Removal to fence | — | 235.9 | — | 255.9 |
| Input to first visible cut | 291.2 | 945.1 | 290 | 1131.3 |

These spans overlap. A6 preceded N4's held velocity. An input can now
start well before its first removal. This is a different distribution
of actions, so the increase cannot be attributed solely to the viewer.
Even measuring from the first physical removal leaves the target unmet.

The smaller window now has the larger renderer slope. Used V8 heap,
heap capacity and backing-store slopes were +24.63/+28.77/+9.07 and
+15.52/+35.07/+15.01 MiB/min. Renderer physical footprint slopes
over all samples were +74.86 and +110.83 MiB/min. The process growth
remains unresolved. A next measurement would separate mapped and
compressed pages, worker heaps and native allocation capacity while
replaying the same stream at both sizes. The next latency tests would
partition the changing wall and rim in the worker, and build a
refittable spatial index for surface rays using the displayed positions.

At 1440, six A4 moves had contact rows for their own hand in the
effect tick and five also in the preceding tick. The actual p95
steady sample took 132.2 ms. It spent 4.1 ms to intent, 1.3 in IPC,
10.8 waiting for the tick and 6.7 in that tick. Delivery from the
tick's end took 109.2 ms including 29.4 from receipt to admission,
3.0 submission and 33.5 to the fence. Delivery alone missed the gate.
The 1050 recording had **no qualifying move** at the effect tick.
The input can begin before contact under N4. Neither the preceding
short run nor an arbitrary move with the other hand holding tissue
can substitute for the missing measurement. A6 steady p95 was
155.2/155.5 ms (same A6 environments as the cut table).

Every episode replayed to its exact recorded digest, without a
rebaseline, stale build, worker change or model override. Replay
load is launch → sampled at completion, swap MiB at launch.
The archive under `qc/sandbox-20261214/a7` on the owner's drive
holds the recordings, frozen native builds, runs and replays. Local
summaries and SHA-256 lists are under `testcases/outputs/sandbox-20261214/a7`.

| Width | Ticks | Replay load / swap MiB | Recorded and reproduced SHA-256 |
| --- | ---: | --- | --- |
| 1440 | 4438 | 3.66 → 4.5 / 4150 | `9b49ac9514a5de47350f7204f2898df5803364a1e42ec53f2d5a5a7551228969` |
| 1440 | 4013 | 3.95 → 3.89 / 4142 | `892e08afe3b0fc46463ea6a58a84505f4cb32db211eafb7cbf65559cc8cea949` |
| 1440 | 6 | 3.66 → 3.66 / 4142 | `dbadc434be5b74d0c6f8ff40fcfa5b56a04627764e780f1a614fc6a99d826e05` |
| 1440 | 5481 | 3.66 → 5.28 / 4142 | `d89af575ae01f8b1b507452404d1850efbec2d7a392a08fcdafebdfab4564425` |
| 1440 | 2380 | 3.89 → 4.39 / 4142 | `18bf6365ad134211a2fdd2ce752e66f53d932c0763ecbf21d516e7937db315ff` |
| 1050 | 7960 | 2.98 → 3.34 / 4134 | `9e538f1320745ffbc1fe4496178863d1229af7f4e03e6b6ae6b99f02b15b3b7e` |
| 1050 | 1 | 3.24 → 3.24 / 4118 | `2ef321bbd3f0915053c9ba3da678fb48d1f3a5e525ffc27908aaa7faf872a803` |
| 1050 | 16 | 3.24 → 3.24 / 4118 | `a79b717a2fccb0690f7aade182cb878fe8c714b1c3c862328eb9eb377b5a3924` |
| 1050 | 7764 | 3.24 → 3.91 / 4118 | `e79dc823485b1a72504b62c5606c372cafd6262c8e2f5e3619da201e42f22cb4` |
| 1050 | 943 | 3.60 → 3.6 / 4110 | `65359daa6e9e625f3cdd908159a3af6a5da663d188e7da73642561193104a52b` |

**Checks.** The Python engine still used separate pose and field delivery.
The archived Python capture was double the current login's capture scale,
so Vite read the changed renderer modules from `370e3b16` in memory
for a same-scale reference, then rebuilt the current renderer. Both
runs reported the Python engine paused at ticks 520 and 640, revisions
521 and 641. Both 712 × 778 RGB field pairs have zero differing pixels,
maximum channel difference zero, inspected side by side at 1440 × 900.
The reference ran at load 3.13 → 2.87, swap 4006 → 3990 MiB (indicative),
and A7 at load 2.43 → 2.45, swap 4102 MiB. Local pairs are
`a7/stills/python520-1440x900.png` and `a7/stills/python640-1440x900.png`.

After updating the panel hook fixture for card state, all tests passed.
Launch load / swap MiB was 3.52 / 4070 for 458 Electron tests,
3.48 / 4070 for 1080 renderer tests, 3.95 / 4038 for 815 viewer tests
and 3.94 / 4014 for TypeScript and the production build. The 76 tests
in `test_physics_episode.py`, `test_physics_world.py` and
`test_physics_grid.py` passed at load 2.74 → 3.78, swap 4006 MiB.
All test environments are indicative.

##### Native session memory (M1, December 15)

**Sidecar writer.** The normal native pipe accumulated one Python dictionary per
frame until END. Only a traced native episode uses that history. Send 16,800
64-byte UNITs through `StreamWriter.native_delivery` to the null device,
flushing every 400. Count the list, dictionaries and numeric payloads with
`sys.getsizeof`, excluding shared keys, kind, depth and length. Load 6.66
before and 6.13 → 6.04 after, swap 4640 MiB throughout, indicative.

| Writer history | Start bytes | End bytes | MiB/min at 40 Hz | Scales with |
| --- | ---: | ---: | ---: | --- |
| Untraced, before | 56 | 4,034,232 | 0.55 | Units |
| Untraced, after | 56 | 56 | 0 | Constant |
| Latency trace, both | 56 | 6,386,232 | 0.87 | Units |

The writer now skips unused native samples. The latency trace still gets all
16,800 rows and ordinary live-loop timing reports remain available. This
small allocation cannot explain the lead's sidecar RSS slope. App runs with
`RESSECTIONLAB_EPISODE_LATENCY=1` include its full cost even with native
recording off. See `tests/test_physics_episode.py -k writer`.

###### What grew in the hidden app

Hidden native 1440 × 900 sessions on the prepared start, recording off,
240 s requested. C repeated a and b (idle, then cut), I placed a retractor
with a and c and then waited, D repeated a and b without detailed renderer
records, P repeated a and b with the new disk-backed recorder. C alone
took heap snapshots. They stop the renderer, collect garbage and allocate
temporary memory. C ran 251 s and its RSS and timings cannot qualify. The
others used ordinary collection. All are indicative. The load and swap
columns here apply to the corresponding measurements below.

| Run | Load / swap MiB | Fit seconds | Renderer RSS MiB | Renderer / GPU / main / sidecar MiB/min | Peak total footprint MiB |
| --- | --- | ---: | --- | --- | ---: |
| C, snapshot diagnostic | 3.61 → 5.95 / 3593 → 5216 | 219 | 1430 → 2826 | +169.19 / −11.89 / −22.67 / −19.19 | 6806 |
| I, idle with hold | 4.11 → 7.81 / 4752 → 4688 | 210 | 1184 → 454 | −35.46 / +0.19 / −3.75 / −11.52 | 4069 |
| D, records disabled | 3.76 → 4.97 / 4664 → 4592 | 210 | 1278 → 1276 | +8.84 / +2.75 / −9.67 / −5.06 | 4281 |
| P, paged records | 5.10 → 4.54 / 4609 → 3948 | 211 | 1280 → 1313 | +16.33 / +3.42 / +2.78 / +3.72 | 4262 |

Sample every 10 s from session start. Each cell below gives first → last
MiB and the least-squares slope in MiB/min over those samples. The gate
above uses the ordinary five-second process samples after 30 s. V8's
debugger reports used heap and backing storage in the page and each
attached worker. The sandboxed renderer and workers have no Node
`process.memoryUsage`. The page's `performance.memory` reading does not
separate external storage. The main process additionally reports Node
memory. Owner rows count visible and hidden scene attributes and reachable
data textures once by object, including indices and shared interleaved
storage. They overlap V8 storage. Do not sum them or interpret a CPU
attribute as a measurement of physical GPU pages.

| Component | C | I | P | What it followed |
| --- | --- | --- | --- | --- |
| Renderer V8 used | 194 → 235, +55.7 | 225 → 272, −36.0 | 259 → 359, +18.6 | Collection and trace volume |
| Renderer backing | 705 → 735, +12.6 | 706 → 699, −11.8 | 706 → 810, +9.7 | Raster and geometry updates |
| Material worker heap | 20 → 32, −0.6 | 20 → 18, −0.9 | 20 → 43, −1.0 | Temporary mesh work |
| Material worker backing | 296 → 304, +1.9 | 296 → 297, −0.8 | 296 → 307, +2.5 | Cut extent |
| Picking worker heap / backing | 48 → 0.6, −2.7 / 41 → 0.2, −2.4 | 48 → 0.6, −5.1 / 41 → 0.2, −4.4 | 48 → 0.6, −5.1 / 41 → 0.2, −4.4 | Startup |
| Incremental surface worker heap / backing | 0.7 → 0.7, 0 / 93 → 27, −7.1 | 1.3 → 0.7, −0.1 / 93 → 27, −7.1 | 0.7 → 0.7, 0 / 93 → 27, −7.1 | Startup |
| Wall / rim | 0 → 3.55, +0.59 / 0.01 → 0.08, +0.01 | 0 → 0.27, +0.03 / 0.01 → 0.03, 0 | 0 → 5.38, +1.19 / 0.01 → 0.13, +0.03 | Drawn surface |
| Pial sheet / bodies | 18.58 / 2.18, flat | same | same | Fixed |
| Displacement texture | 9.27, flat | 9.27, flat | 9.27 → 18.53, +2.69 | Capacity doubled once |
| Liquid / coat | 0 / 0 | 0 / 0 | 0 / 0 | No wet step in these filters |
| Remaining scene | 254 → 264, +0.54 | 254 → 264, +0.52 | 254 → 264, +0.53 | First edit |
| Stream decoder / publisher | 0.99 → 2.64, +0.15 / 0.99 → 2.59, +0.14 | both 0.99 → 1.07, +0.01 | 0.99 → 2.82, +0.12 / 0.99 → 1.62, +0.03 | Current rows |
| Main heap / external | 8 → 7, 0 / 3 → 3, −1.4 | 9 → 13, +1.6 / 96 → 3, −5.4 | 8 → 7, −0.2 / 96 → 19, −6.2 | Transfer and startup |

The decoder had two bases, at most one installing unit and zero early
units. Peak decoder rows C/I/P were 24,270 / 14,106 / 25,606. Three.js
geometry / texture / program counts went from 794 / 40 / 69 to
924 / 42 / 72, 822 / 41 / 74 and 942 / 42 / 72 respectively. P ended with
1,484 wall attributes, 14 rim, five pia, 73 body and 3,515 other attributes,
one displacement and ten other data textures. The last persistence views
of C, D and P reported 15,032, 16,594 and 16,693 removed sub-samples.
The hold control recorded 112 removed on entry and then no further
removal. It still produced 229,404 field-stage entries in memory.

**Retaining paths.** C snapshots at 0, 127 and 237 s totalled 822.28,
946.67 and 975.56 MiB. ArrayBuffer backing was 666.78, 731.71 and
730.40 MiB. It reached a plateau. Object elements were 46.85, 57.68
and 61.52 MiB, plain objects 5.27, 14.14 and 20.34, heap numbers
19.10, 27.15 and 32.21. Compare reachability from the root with and
without named property edges, ignoring weak edges. The verifier's
`__episodeHarness.fieldStages` retained 0.26 → 22.97 → 41.37 MiB
(+10.41 MiB/min). The run's log and meter retained 0.17 → 11.05 →
19.60 MiB (+4.92). Across the measured verifier paths that was 0.44
→ 34.62 → 62.16 MiB (+15.62), the largest continuing growth identified.
Only three large wall buffers were reachable through lazy getters at
the end. Offline snapshot analysis ran at load 6.61 → 5.06, swap 5096 MiB.

**Changed ownership.** Every two seconds the native verifier saves
append-only histories under the run output. It keeps in-flight submissions
until their fences, active command objects and the stream bases in place.
After sampling ends, the original meter reconstructs each episode in
order through its latest harvest. Late rate rows at Reset, first-visible
matches, wall timing, per-input evidence, stale, held and completed frames
survive. The relay saves timing and byte counts, never the binary frames.
The Python-engine verifier keeps its existing path. P sampled a maximum
of 2,845 stage rows, 105 frames, 72 poses and 44 stale times in the page
(C finished at 271,860, 8,280, 6,816 and 606). P's final trace includes
304,207 stages, 9,825 fences, 7,593 poses and 792 stale times. All 9,776
native ticks are accounted for. See the split-fence and Reset tests in
`desktop/tests/surgical-episode.test.mjs`.

**Unattributed bytes.** D stopped the renderer's per-tick and per-frame
meter and trace arrays after launch. Control events, removal counters,
process samples and main relay timings remained. The bounded production
command list can roll over during an idle step, so D's goal-count and
response gates are invalid. D and P are separate observations. P's
WebGL probe counted 121,048 new buffers and 119,406 deletes, 561 MiB
allocated and 15.9 MiB still live among those uploads. It observed
13.6 GiB of sub-data updates, no reallocation of an existing buffer by
`bufferData`, 599 texture creates, 597 deletes and no pixel readbacks.
Those counts do not establish driver residency. P's fit interval
had used heap −0.69, backing −2.44 and committed V8 heap +23.73 MiB/min.
Process residency varies independently. For example, in P between minutes
one and four, vmmap tag 255 went from 745 to 885 MiB dirty resident and
465 to 355 MiB swapped. In the lead's recorded 1440 run (load 3.95 → 3.86,
swap 3814 → 501 MiB), main RSS rose 167 → 413 MiB while physical footprint
fell 115 → 85 MiB. These measurements cannot assign the original
+418 MiB/min renderer RSS slope to live objects. Neither swap nor
instrumentation is subtracted from a gate.

The short recorded session at 1440 (launch load 3.93 → 5.05, swap
4584 → 4609 MiB) included a pause check that failed. Only the replay
is used here. Every digest matched the recording with its captured build.

| Ticks | Replay load / swap MiB | SHA-256 |
| ---: | --- | --- |
| 571 | 3.79 → 3.88 / 3924 | `37771ca035f1bdca3406bf2201945d2fc51aad826d1ae87f94670c5c8ce60755` |
| 558 | 3.88 → 3.97 / 3924 → 3908 | `efe857a80dee345901c2a330879206a8e4d3cb62afa6f3a1eeb987df169f47d1` |
| 572 | 3.97 → 3.89 / 3908 | `9237eac7ed5239eceaec0010e3b4d9425b546904b0bb80f602f965cd710f42ab` |

###### Programme after paging the verifier

Full programme, 420 s requested, no step filters, engine native throughout.
The lead pair had recording enabled. M1 disabled it. Each cell gives first
and last RSS in MiB and fitted MiB/min after 30 s. The one-minute load
and used swap in each row also apply to its measurements below.

| Run | Load / swap MiB | Fit s | Renderer | GPU | Main | Sidecar |
| --- | --- | ---: | --- | --- | --- | --- |
| Lead 1440 | 3.95 → 3.86 / 3814 → 501 | 394 | 1170 → 3408, +418.23 | 279 → 326, +11.81 | 167 → 413, +45.43 | 144 → 474, +70.65 |
| Lead 1050 | 2.53 → 5.34 / 501 → 493 | 390 | 2319 → 3563, +176.19 | 421 → 376, −11.44 | 242 → 371, +18.75 | 783 → 927, +29.53 |
| M1 1440 | 4.91 → 5.46 / 3900 → 5046 | 394 | 1119 → 1741, **+85.55** | 275 → 259, −0.90 | 187 → 144, +4.41 | 148 → 180, +3.59 |
| M1 1050 | 3.32 → 3.76 / 5022 → 4910 | 392 | 1573 → 1388, −11.31 | 294 → 192, −19.44 | 231 → 153, −11.87 | 352 → 130, −1.10 |

**FAIL** at 1440 × 900. All steps ran but only two of three Resets
fit. Peak physical footprint was 4615.1 MiB. At 1050 × 720 peak was
4192.3 MiB and the numeric slopes were within bounds. The verifier
reports NOT MEASURED on the loaded machine. The retractor exchange
timed out in both cycles, so c and d failed. Both builds passed live
source checks with no stale override. The native extension changed
between launches (`be49c2c2` → `9c556704`, SHA-256 prefixes).
These workloads and swap histories differ. They cannot measure the
benefit of disabling recording in isolation.

The two M1 fits gave page V8 used +5.80 / −8.65, backing +8.30 /
+1.37, embedded heap +4.11 / +5.61 and main process external −1.54 /
−0.93 MiB/min. At 1440 the largest sampled removal reached 12,132
sub-samples, at 1050 it reached 9,951. The smaller window had more
poses (15,066 vs 12,785) and more fenced frames (20,270 vs 17,091).
Simple counts of received units or completed frames do not explain
the difference in process growth.

**Ten warmed Resets.** Native, 1440 × 900, recording off, load
3.61 → 5.68 and swap 4694 → 4779 MiB. Same short cut each time,
2.5 s settling delay. Physical totals include utility. Cycle zero is
warm-up. The end-to-warm change was +96.0 MiB, within 100 MiB, with
an excursion to +107.0 at cycle nine. Every reply returned the
baseline state id, the same native baseline digest, zero removed
sub-samples and no hold. The live digest includes any ticks since Reset.

| Cycle | Visible ms | Renderer | GPU | Main | Sidecar | Total MiB | From warm-up |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 812.5 | 2241 | 1150 | 134 | 629 | 4161.3 | +0.0 |
| 1 | 837.5 | 2115 | 1152 | 130 | 627 | 4031.3 | -130.0 |
| 2 | 836.9 | 2232 | 1159 | 108 | 669 | 4175.3 | +14.0 |
| 3 | 834.8 | 2247 | 1154 | 107 | 714 | 4229.2 | +67.9 |
| 4 | 1021.6 | 2253 | 1151 | 104 | 730 | 4245.2 | +83.9 |
| 5 | 760.8 | 2074 | 1155 | 101 | 635 | 3972.2 | -189.1 |
| 6 | 808.2 | 2134 | 1159 | 106 | 754 | 4160.2 | -1.1 |
| 7 | 880.1 | 2169 | 1159 | 96 | 783 | 4214.2 | +52.9 |
| 8 | 890.8 | 2184 | 1165 | 116 | 757 | 4229.3 | +68.0 |
| 9 | 750.5 | 2247 | 1165 | 100 | 749 | 4268.3 | +107.0 |
| 10 | 929.4 | 2275 | 1160 | 103 | 712 | 4257.3 | +96.0 |

Visible median 837.2 ms, maximum 1021.6 ms. Change from cycle one +226.0 MiB.

**Python Sandbox control.** Paused the hidden 1440 × 900 view at
tick 520, field revision 521, before and after the writer and verifier
changes. Every RGB channel of the 712 × 778 field crop matched (load
3.82 → 3.80 / 3.78 → 3.96, swap 2076 → 3604 / 4739 → 4723 MiB).
Other target ticks were not equal and are excluded. Rehearse shares
no native verifier path.

Desktop suites passed 458 main, 1082 renderer and 815 viewer tests (load
3.81 → 11.79, swap 4715 → 4683 MiB). Desktop build passed at 11.79,
4683 MiB. Python episode and world tests passed 54/54 (11.79 → 6.74,
4683 MiB).

###### Wet-floor allocations

The full programme also visits Anatomy. Run W sampled the page allocation
stack every 512 KiB including objects collected by ordinary minor and
major collections, through 400 s. Recording was off. W used the paged
verifier and the pre-change wet floor. At 1440 × 900, load 5.18 → 3.88
and swap 4870 → 4710 MiB, page backing rose from 764 MiB at 110 s to
1190 MiB at 140 s, then dropped to 744 MiB at 160 s. The material worker
was replaced. The probes saw only one at a time. The worker's heap plus
backing was 320 → 349 → 340 MiB at those samples. The GL buffer tally
grew from 16 to 157 MiB during re-entry and reached 159 MiB at the end,
including the second scene's initial uploads. The probe starts after
the first scene loads and cannot count resources freed by context
destruction. The coat itself reached 2.55 MiB. The RSS fit was −19.94
MiB/min with peak total footprint 4416 MiB. W missed the required
distance at B. Neither profiled run qualifies the gate.

The largest allocation path was the native wet floor. Out of 109,182 MiB
of sampled cumulative allocations in W, 28,429 were under `refreshCoat`
including 22,220 under `fluidFloorGeometry`. The cortical fold guard
accounted for 10,039 and accepted surface motion for 12,303 MiB. These
are allocation estimates, not retained sizes.

For each immutable native tile, keep the two offsets along the mean
owner normal in a weak map under its geometry (six doubles per triangle).
Form the same float32 display sums once per vertex in a reusable buffer
sized to the largest tile, doubling capacity when needed. On every
read, take the current three displayed points and both ledger samples.
The earlier probe still wins a tie. No camera, resolution, light,
triangle, update or anatomy change.

A synthetic control repeatedly sampled 96 tiles of 392 faces each,
moving a third of the tiles and testing the same sparse wet region.
After 50 warm-ups, 300 updates returned 3,450,300 triangles in both
versions. Sampling every 8 KiB in Node gave 3387.3 → 114.3 MiB of
cumulative allocations, 7.60 → 3.59 ms/update (one run each, load
3.84 → 3.77 / 4.48 → 4.48, swap 4723 / 4659 MiB). Concatenated live
position, normal and colour arrays for the first twelve states had the
same SHA-256 `dd73d1a44d79e27b2f8858065a1caf8cf54df68dcb4ccf6f6821b13ee5b4c48d`.
See the wet probe and full-floor comparisons in
`desktop/src/viewer/materialBoundarySurface.test.mjs`.

The follow-up allocation profile W2 ran at load 4.40 → 3.48, swap
5709 → 5501 MiB. Its renderer fit was +18.44 MiB/min and peak physical
total 4503 MiB. W2 completed each step but only two Resets.
W and W2 saw 12,248 / 11,717 poses, 17,106 / 16,949 fences and
15,183 / 15,202 removed sub-samples at the largest sampled cavity.
The workloads differed, so use the synthetic control to isolate cost.

| Measured path | W | W2 | Basis |
| --- | ---: | ---: | --- |
| All page allocations | 109,182 | 87,784 | MiB sampled through 400 s, cumulative |
| Coat refresh including floor | 28,429 | 15,487 | same |
| Wet floor | 22,220 | 5,182 | same, including 4455 in W2 for current motion offsets |
| Motion of accepted surfaces | 12,303 | 12,023 | same |
| Fold guard | 10,039 | 5,392 | same |
| Page used | 275 → 368, +5.39 | 214 → 324, +4.74 | MiB and MiB/min, 10 s samples |
| Page backing | 706 → 901, +3.99 | 706 → 868, +4.77 | same |
| Material worker backing | 296 → 317, −0.19 | 296 → 317, +2.75 | same |
| Visible and hidden wall buffers | 0 → 4.66, +0.30 | 0 → 4.81, +0.31 | same |
| Wet coat | 0 → 2.55, +0.31 | 0 → 2.68, +0.34 | same |
| Stream decoder | 0.99 → 1.55, +0.04 | 0.99 → 1.58, +0.03 | same |
| Publisher columns | 0.99 → 1.53, +0.09 | 0.99 → 1.56, +0.01 | same, latest observed rate |

GL measured zero reissues and readbacks in both profiles. W2 created
161,572 buffers and explicitly deleted 159,276, allocated 852 MiB of
which 160 MiB remained in the tally, updated 18.8 GiB in place, and
created / deleted 6933 / 6928 textures. As in W, those totals include
initial uploads after the visit to Anatomy. The main heap fit in W2
was −0.09 and external −0.36 MiB/min.

###### Final M1 memory gate

Hidden native Sandbox. Both sessions requested 420 s of the complete
programme, no step filters, native recording disabled, the same checked
extension (`9c556704` SHA-256 prefix), no stale override. Cell format is
first → last RSS in MiB, slope in MiB/min after 30 s. Peak is the sampled
total physical footprint with utility. The load and swap in these rows
apply to each run below.

| Size | Load / swap MiB | Fit s | Renderer | GPU | Main | Sidecar | Peak MiB |
| --- | --- | ---: | --- | --- | --- | --- | ---: |
| 1440 × 900 | 4.29 → 6.60 / 5018 → 5717 | 394.92 | 1317 → 1453, **+24.78** | 288 → 192, −13.54 | 195 → 165, −1.34 | 210 → 152, −4.60 | 4656.1 |
| 1050 × 720 | 3.55 → 3.88 / 5461 → 5403 | 396.96 | 1354 → 1068, −52.96 | 277 → 248, −7.13 | 191 → 165, −10.29 | 184 → 123, −4.04 | 4574.2 |

**FAIL** at 1440, all steps and a placed retractor, two of three scheduled
Resets. At 1050 all slopes were within target but the verifier reports
**NOT MEASURED** under load. The left-hand retractor exchange timed out
as in the lead run, so c and d failed. All three Resets ran. Lost inputs
were zero at both sizes, unexplained six and one. Maximum sampled removal
was 14,562 and 9,675 sub-samples. The 1050 session saw more poses
(15,158 vs 12,933) and completed frames (20,295 vs 17,660).

| Component | 1440 × 900 | 1050 × 720 | What is measured |
| --- | --- | --- | --- |
| V8 used | 252 → 520, +6.50 | 489 → 467, −1.84 | Current heap, including temporary objects |
| V8 total | 537 → 727, +22.13 | 601 → 537, +0.06 | Allocator capacity |
| V8 backing | 788 → 1036, +5.92 | 773 → 781, +1.20 | Includes transient buffers |
| Main heap | 8.36 → 8.09, −0.22 | 7.86 → 8.77, 0 | Commands and timing rows |
| Main external | 22.66 → 16.48, +0.24 | 4.61 → 10.76, −0.46 | Transfer and startup |

The V8 capacity fit is now close to the 1440 RSS fit, with much less
growth in used heap. These counters overlap, and RSS also includes
workers and mapped pages. A similar fit does not establish causality.
After paging histories and reusing the wet probes the gate still fails.
Next isolate committed and resident V8 pages and Chromium's native
allocator by region across identical input and collection cycles.
Profile remaining accepted-surface motion, guarded offsets and coat
seam maps against the same recorded wall revisions. Distinguish
repeated allocation from live retention before changing those paths.

In the recorded lead pair (load 3.95 → 3.86 / 2.53 → 5.34, swap
3814 → 501 / 501 → 493 MiB), main heap fits were +3.21 / +4.97 and external +1.23 /
+0.30 MiB/min. Sidecar physical footprint at the first post-start
sample and the last was 752 → 728 / 720 → 864 MiB. The native runner
logs applied commands even when no recording is exported. Enabling
recording also retains the scene inputs for export. All four / five
serialized command and settings files together were 98,633 / 77,230
bytes. They cannot explain tens of MiB per minute. In P, sidecar
large malloc regions had 33 / 430 MiB dirty resident / swapped at one
minute and 36 / 430 at four minutes. The publisher holds current bases. The verifier pages relay timings.
The writer keeps its per-unit timings only when measurement needs them. Neither the main nor sidecar gate failed in either
final session.

**Final ten warmed Resets, FAIL.** Same 1440 × 900 short-cut protocol
with recording off and extension checked. Load 3.78 → 5.04, swap
5403 → 5364 MiB. Cycle zero is warm-up. All starting state ids and
baseline digests matched, with zero removed sub-samples and no holds
after each Reset. Total physical footprint includes utility.

| Cycle | Visible ms | Renderer | GPU | Main | Sidecar | Total MiB | From warm-up |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 851.1 | 2158 | 1151 | 126 | 671 | 4113.3 | +0.0 |
| 1 | 1051.2 | 2111 | 1153 | 125 | 673 | 4069.3 | -44.0 |
| 2 | 865.5 | 2204 | 1155 | 123 | 672 | 4161.3 | +48.0 |
| 3 | 908.1 | 2243 | 1154 | 120 | 714 | 4238.2 | +124.9 |
| 4 | 1057.7 | 2244 | 1154 | 118 | 676 | 4199.2 | +85.9 |
| 5 | 802.4 | 2083 | 1159 | 119 | 682 | 4050.2 | -63.1 |
| 6 | 832.1 | 2182 | 1163 | 115 | 755 | 4222.2 | +108.9 |
| 7 | 844.5 | 2228 | 1156 | 116 | 757 | 4264.2 | +150.9 |
| 8 | 763.1 | 2259 | 1164 | 118 | 738 | 4286.2 | +172.9 |
| 9 | 703.7 | 2315 | 1156 | 123 | 733 | 4334.2 | +220.9 |
| 10 | 786.7 | 2345 | 1158 | 122 | 756 | 4388.2 | +274.9 |

Visible median 838.3 ms, maximum 1057.7 ms. Change from cycle one +318.9 MiB.

Renderer +187, sidecar +85, GPU +7 and main −4 MiB. Every sampled
Reset returned exactly 297,098,687 bytes of scene geometry and 1,041,340
bytes of decoder columns. Between warm-up and the last sample, page
used heap rose 292 → 449 MiB, committed heap 401 → 590 and backing
853 → 1044. Backing fell 1033 → 926 MiB between cycles four and five
then rose again. The fixed run ended before a 120 s post-start fit.
Use it only for the Reset gate. No forced collection was requested.

**Same Reset check repeated.** Load 3.75 → 3.15, swap 5024 → 5156 MiB.
Same start, size, recording off, no changes. Baselines matched and
removal and hold results were identical. Footprint dropped at cycle
four and ended 70.1 MiB below warm-up. The failed run above stands.

| Cycle | Visible ms | Renderer | GPU | Main | Sidecar | Total MiB | From warm-up |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 826.1 | 2258 | 1162 | 103 | 690 | 4220.3 | +0.0 |
| 1 | 820.4 | 2138 | 1171 | 94 | 732 | 4142.3 | -78.0 |
| 2 | 824.3 | 2226 | 1175 | 98 | 698 | 4204.3 | -16.0 |
| 3 | 851.7 | 2268 | 1168 | 98 | 684 | 4225.2 | +4.9 |
| 4 | 826.3 | 1889 | 1164 | 90 | 702 | 3852.2 | -368.1 |
| 5 | 849.1 | 1944 | 1166 | 86 | 691 | 3894.2 | -326.1 |
| 6 | 792.4 | 1968 | 1169 | 86 | 646 | 3876.3 | -344.0 |
| 7 | 955.1 | 2002 | 1161 | 87 | 736 | 3993.2 | -227.1 |
| 8 | 811 | 2108 | 1170 | 88 | 692 | 4065.2 | -155.1 |
| 9 | 725.5 | 2107 | 1180 | 93 | 742 | 4129.2 | -91.1 |
| 10 | 714.4 | 2153 | 1178 | 119 | 693 | 4150.2 | -70.1 |

Visible median 822.3 ms, maximum 955.1 ms. Change from cycle one +7.9 MiB.

**Final Python-engine check.** At 1440 × 900 the field at tick 520
and revision 521 still matched the original, 0 / 553,936 pixels
different, maximum channel difference zero. Load 3.82 → 3.80 before
and 3.98 → 6.28 after, swap 2076 → 3604 and 5052 → 5048 MiB. Both
captures remained hidden. Tick 400 and revision 401 also matched.

**Recorded replay.** One hidden 1440 × 900 native episode with a, b
and e, 91.4 s, load 5.47 → 4.10, swap 6833 → 3310 MiB. Native replay
recording uses `RESECTIONLAB_NATIVE_RECORD_DIR`. The harness's separate
`--record` option was off throughout. All 3754 ticks replayed to the
original digest with the captured build, load 10.50 → 8.78, swap
3054 → 3038 MiB. No rebaseline or law override.
`sha256:ad042ae59d7c17c3aa3340756fb432197fd995c54aa7678b6327d1921bf60890`.

**Evidence accounting.** In the two final programme runs under the
conditions in the final gate table, relay headers serialized to 1.79 /
2.09 MiB for 1427 / 1518 MiB passed through. The lead's recorded runs
(3.95 → 3.86 / 2.53 → 5.34, swap 3814 → 501 / 501 → 493 MiB) had
1.69 / 2.07 MiB for 1841 / 1531 MiB. The relay kept timing rows, no
binary payloads. The publisher's largest reported array sets were 3.34 /
2.86 MiB after, 6.85 / 2.84 MiB before, at most two sent bases. The
final traces include 523,621 / 516,719 field stages and 16,398 / 16,610
ticks, matching the terminal counts of the harvested runs. A separate
one-tick start at 1050 ended without publishing a pose or reaching a
harvest. It is visible in the terminal summaries.

**Checks.** Desktop main 458, renderer 1082 and viewer 816 passed (load
8.78 → 11.62, swap 3038 MiB). Build passed at 11.62 → 11.57, 3038 MiB.
One Python run passed 53 and failed the paced-idle test (initial load
11.57, swap 3038 MiB). The frame and subsequent stats read reported
120 and 121 ticks with no overruns.
The unchanged episode and world suites then passed 54/54 at load
2.90 → 3.89, swap 2902 → 2894 MiB.

**Evidence location.** Under `testcases/outputs/sandbox-20261214/m1/`,
`coat1440` and `coat1050` are the final sessions, `coatReset` and
`repeatReset` the warmed checks, `wet` and `wetAfter` the profiles.
`RESTORE.txt` points to the [HDD archive](local-storage-ledger.md).
All 427 files passed SHA-256 verification and one file per set was
restored and compared. Local results occupy 10.85 MiB after offload,
archive 2.75 GiB allocated (2,840,857,702 payload bytes).

##### Native renderer allocations and warmed Resets (M2, December 15)

**The apparent window-size effect.** Re-fitting the original M1 page
samples at the gate cadence (5 s, first 30 s excluded) separates the
capacity V8 committed from objects in use. Each rate is MiB/min. Backing
stores are outside that heap. The working set counts resident pages.
These counters overlap and cannot be added to recover residency.

| M1 recording off | Load / swap MiB | Working set | V8 committed | Used | Backing | Embedded heap used | Draw target estimate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1440 × 900 | 4.29 → 6.60 / 5018 → 5717 | +24.78 | +22.13 | +6.50 | +5.92 | +2.05 | +0.05 |
| 1050 × 720 | 3.55 → 3.88 / 5461 → 5403 | −52.96 | +0.06 | −1.84 | +1.20 | +6.82 | +0.06 |

**Matched diagnostics.** Hidden native Sandbox, paged histories, no
recording. Same prepared start, seed 20261203, 240 s, steps a,b,e.
The programme repeats the seeded cuts until timeout. Timing changes
the actual strokes, presented frames and final cavity. No placed hold
in this diagnostic. Both baseline launches used native build 9c556704
(SHA-256 prefix).

Chromium memory-infra detailed dumps every 20 s from 0 through 240 s
with deterministic collection off. Electron's sandboxed preload
cannot import node:v8. The dumps expose committed and occupied bytes
for each heap space of the page and each worker isolate. Runtime.getHeapUsage
on each target supplies used, total, backing and embedder memory.
Electron process.getProcessMemoryInfo measures private and shared bytes,
webFrame.getResourceUsage the resource cache, and app.getAppMetrics
the working set. Each table cell is start → end in MiB and least-squares
MiB/min over the 13 dumps. This series includes startup and samples a
different part of the allocation cycle than the unchanged gate.

Before the change load / swap MiB was 4.35 → 3.06 / 2566 → 2558 at
1440 × 900 and 6.04 → 4.74 / 2558 → 2430 at 1050 × 720. Drawing buffers
stayed at 1072 × 818 and 724 × 638. The larger cut reached 10,226 and
the smaller window's cut 11,061 removed sub-samples at 240 s. Through
the end, 11,446 / 11,486 fences issued, outstanding at most one at the
sample points. At most two timer queries and one extra framebuffer.
No capture, readPixels or bufferData reissue. One or zero units
installing, none queued early. Both windows kept two stream bases.
The shared mapping step follows the GPU transfer buffer (both reach
32.1 MiB of transfer capacity) with less than 0.4 MiB of effective
shared-memory ownership at 240 s.

On the 5 s gate samples after warm-up the page committed +24.22 /
+30.34 MiB/min, used +11.78 / +13.03, backing +6.92 / +3.28 and
estimated draw targets +0.74 / −0.26. Renderer working set +17.01 /
−51.71 with physical footprint +10.78 / +11.76 (30 s samples after
warm-up). The bulk growth is V8 old space and Blink's committed
capacity. Blink's live objects fall between bursts of line layout,
grid sizing and event handlers. The working set alone gives a
misleading size effect. For example, from 180 to 240 s at 1440 the
macOS vmmap tag 255 resident set fell 945 → 450 MiB while its swapped
pages rose 461 → 763 MiB. V8 committed 591 → 605 MiB over that interval.
The OS tags include allocations beyond the JavaScript heap.

After the change the same sizes had load / swap MiB 4.80 → 6.87 / 1807 → 2216 and
3.64 → 4.29 / 3331 → 4277. The first post-change 1050 run filled the tracing buffer
before the 240 s dump (load / swap MiB 3.90 → 4.59 / 2266 → 3055).
The repeat increased only the diagnostic tracing buffer to 256 MiB.
The original recording-off gate fit for that first attempt, working set
+44.26 MiB/min at 1050, remains in the evidence.

| MiB unless noted | Before 1440 | Before 1050 | After 1440 | After 1050 |
| --- | ---: | ---: | ---: | ---: |
| Renderer working set | 1253.1 → 781.6, +27.18 | 1639.4 → 1135.4, -77.38 | 916.4 → 732.4, +55.34 | 1658.6 → 1389.2, +60.69 |
| Private | 1928.2 → 2103.1, +37.95 | 1890.5 → 2103.9, +70.19 | 1968.8 → 2132.3, +38.08 | 1947.8 → 2093.1, +7.29 |
| Shared | 17.5 → 10.8, -0.62 | 17.5 → 11.5, -1.73 | 11.0 → 3.3, -0.77 | 17.5 → 18.1, +1.89 |
| Web resources | 10.8 → 10.8, +0.00 | 10.8 → 10.8, +0.00 | 10.8 → 10.8, +0.00 | 10.8 → 10.8, +0.00 |
| V8 used | 213.0 → 455.5, +24.86 | 178.6 → 205.1, +5.34 | 242.9 → 358.7, +15.82 | 267.0 → 474.7, +12.79 |
| V8 committed | 428.7 → 605.2, +39.81 | 339.9 → 614.1, +55.35 | 386.5 → 514.5, +25.03 | 386.1 → 539.7, +10.01 |
| Old space | 314.5 → 479.5, +41.41 | 242.0 → 500.8, +57.42 | 270.5 → 387.8, +23.70 | 271.5 → 348.5, +7.59 |
| Large object space | 35.0 → 31.9, -3.25 | 18.7 → 22.1, -3.10 | 36.5 → 31.6, -0.75 | 35.2 → 97.7, +1.02 |
| Backing | 705.7 → 831.7, +14.82 | 704.9 → 745.7, -1.01 | 705.6 → 785.4, +12.74 | 705.7 → 878.4, +13.15 |
| Worker heaps | 144.4 → 22.5, -14.29 | 143.4 → 96.2, -6.46 | 143.7 → 93.6, -2.97 | 144.0 → 22.0, -10.42 |
| Material heap | 61.2 → 20.2, -6.26 | 60.5 → 94.2, +1.58 | 60.9 → 91.7, +5.03 | 60.4 → 20.2, -2.34 |
| Material backing | 296.2 → 300.3, -0.46 | 296.2 → 306.0, -0.19 | 296.2 → 303.7, +0.01 | 296.2 → 300.7, +0.13 |
| Picking heap | 77.2 → 1.8, -7.47 | 76.8 → 1.5, -7.44 | 76.8 → 1.5, -7.45 | 77.5 → 1.5, -7.52 |
| Picking backing | 41.4 → 0.2, -4.08 | 41.4 → 0.2, -4.07 | 41.4 → 0.2, -4.08 | 41.4 → 0.2, -4.08 |
| Surface heap | 6.0 → 1.2, -0.47 | 6.5 → 1.2, -0.52 | 6.0 → 1.2, -0.47 | 6.2 → 1.0, -0.52 |
| Surface backing | 93.2 → 26.6, -6.60 | 93.2 → 26.6, -6.59 | 93.2 → 26.6, -6.60 | 93.2 → 26.6, -6.59 |
| PartitionAlloc | 1240.5 → 1225.5, +2.36 | 1239.5 → 1154.4, -8.11 | 1239.7 → 1197.0, +1.33 | 1239.5 → 1273.5, +0.39 |
| AB partition | 1149.9 → 1197.2, +9.00 | 1149.0 → 1133.2, -0.87 | 1149.1 → 1165.1, +7.03 | 1149.0 → 1244.0, +6.80 |
| AB objects | 1145.9 → 1175.5, +5.93 | 1144.9 → 1091.9, -8.08 | 1145.8 → 1131.7, +2.67 | 1145.8 → 1224.2, +2.10 |
| AB discardable | 0.7 → 5.8, +1.11 | 1.1 → 10.5, +1.45 | 0.6 → 6.9, +0.36 | 0.6 → 3.4, +1.00 |
| malloc | 114.0 → 153.8, +2.58 | 115.9 → 132.0, +0.93 | 114.1 → 158.4, +6.45 | 113.8 → 154.3, +2.41 |
| GPU client | 22.5 → 38.2, +1.43 | 24.2 → 38.2, +1.38 | 24.2 → 38.2, +1.39 | 22.5 → 38.2, +1.56 |
| Command | 2.1 → 2.1, +0.00 | 2.1 → 2.1, +0.00 | 2.1 → 2.1, +0.00 | 2.1 → 2.1, +0.00 |
| Transfer | 16.4 → 32.1, +1.43 | 18.1 → 32.1, +1.38 | 18.1 → 32.1, +1.39 | 16.4 → 32.1, +1.56 |
| Mapped | 4.0 → 4.0, +0.00 | 4.0 → 4.0, +0.00 | 4.0 → 4.0, +0.00 | 4.0 → 4.0, +0.00 |
| WebGL | 249.0 → 266.1, +2.14 | 231.3 → 247.8, +2.51 | 249.0 → 265.7, +2.00 | 231.3 → 247.5, +2.41 |
| Shared mappings | 23.1 → 39.0, +1.46 | 24.9 → 39.0, +1.40 | 24.9 → 39.0, +1.43 | 23.1 → 39.0, +1.61 |
| Shared effective | 0.3 → 0.4, +0.01 | 0.3 → 0.4, +0.02 | 0.3 → 0.4, +0.01 | 0.3 → 0.4, +0.02 |
| Skia | 0.2 → 0.2, +0.00 | 0.2 → 0.2, +0.00 | 0.2 → 0.2, +0.00 | 0.2 → 0.2, +0.00 |
| Compositor | 27.9 → 31.8, +0.95 | 16.2 → 18.6, +0.43 | 28.3 → 29.0, -0.24 | 16.2 → 18.1, +0.35 |
| Canvas | 0.1 → 0.1, +0.00 | 0.1 → 0.1, +0.00 | 0.1 → 0.1, +0.00 | 0.1 → 0.1, +0.00 |
| Blink GC | 19.8 → 162.6, +26.21 | 19.5 → 156.0, +25.11 | 18.9 → 216.5, +39.47 | 20.0 → 188.1, +28.58 |
| Blink objects | 14.9 → 99.8, +4.75 | 14.7 → 26.6, -2.76 | 14.3 → 140.2, +16.40 | 15.1 → 119.3, +8.28 |
| Removed sub-samples | 0.0 → 10226.0, +2188.40 | 0.0 → 11061.0, +2372.58 | 0.0 → 10817.0, +2289.69 | 0.0 → 10833.0, +2350.95 |
| Tick | 76.0 → 9683.0, +2400.11 | 76.0 → 9685.0, +2399.33 | 83.0 → 9691.0, +2399.97 | 76.0 → 9684.0, +2399.46 |

The old-space slopes fell at both sizes, but Blink retained more capacity.
The matched diagnostic exceeded the renderer working-set gate after
the change. The gate-cadence rates in each traced run were as follows.
Rates in MiB/min, loads and swap as above. Neither the dumps nor the
allocation profilers are enabled for confirmation.

| Run | Renderer | GPU | Main | Sidecar | Long tasks | Worst ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Before 1440 | +17.01 | +3.35 | +4.15 | +1.75 | 19 | 1465 |
| Before 1050 | -51.71 | -0.74 | -11.49 | -8.47 | 34 | 888 |
| After 1440 | +102.50 | +5.12 | +16.24 | +8.56 | 11 | 1024 |
| After 1050 | +170.15 | +10.26 | +19.38 | +11.35 | 21 | 831 |

**Allocation sampling.** At 1440 × 900, same a,b,e programme, first
120 s of a 125 s request. DevTools HeapProfiler sampled the page at
256 KiB intervals including objects reclaimed by ordinary collections.
Vite source maps attribute self bytes to call paths. This measures
allocation traffic, including short-lived objects. The top ten paths
in each run follow, in estimated MiB.

| Rank | Before, load 3.49 → 4.51, swap 2622 → 2590 MiB | MiB | After, load 3.94 → 4.31, swap 1755 → 1747 MiB | MiB |
| ---: | --- | ---: | --- | ---: |
| 1 | NativeCoat.update | 2209.6 | applyAcceptedSurfaceMotion | 1231.0 |
| 2 | applyAcceptedSurfaceMotion | 1311.7 | NativeCoat.update | 964.3 |
| 3 | sampleRest | 722.3 | episodeViewFields | 762.8 |
| 4 | episodeViewFields | 670.6 | nativeProbeHits | 550.0 |
| 5 | Source color setStyle → RegExp.exec | 592.3 | NativeCorticalMotion.offsets | 522.3 |
| 6 | NativeCorticalMotion.offsets | 515.3 | protect → read | 456.0 |
| 7 | sampleRest → residualAt | 501.6 | sampleRest | 448.5 |
| 8 | protect → read | 433.0 | Lucide buildLucideIconNode | 371.8 |
| 9 | NativeCoat.update → Map.set | 409.3 | poseVertex | 356.3 |
| 10 | Source color setStyle | 400.5 | NativeCoat.update → hypot | 290.3 |

Total 20,568.7 → 17,490.4 MiB, 4,883 / 4,886 tick at last sample,
6,332 / 6,920 removed sub-samples and 5,976 / 6,065 fences.
Long tasks in the same first 120 seconds were 4 → 6, 2006 → 2955 ms
total and 805 → 865 ms worst. The latter run included a 795 ms idle
task. The largest tasks overlap fluid/tool exchange, or sampling near
the start and minute mark. The data do not establish a pause reduction
or attribute each long task to GC.

The sampled wet floor now shares a reusable numeric seam table across
updates, preserving decimal ties, signed near-zero and draw order.
The full-precision floor fallback retains string keys. Reuse guarded
surface residuals by source owner, reinitializing on any field change
including an older view. Restore changed vertices and compute the
union of upload ranges in the same traversal. Share parsed native
colors within one pass. Refill native depth-probe boxes on pose
changes and avoid temporary vectors and index triples during cut
inspection. Inclusive allocations for fluidCoat fell 2924 → 1258,
accepted surface motion 2726 → 1931 and appearance 1881 → 490 MiB.
Probe hit processing rose 236 → 752 MiB. Reusing the float bounds
does not eliminate the allocation cost of Three's intersections.
No change to physical inputs, drawn resolution, passes or meters.

**Why M1's Resets disagreed.** Same step b and prepared baseline,
followed by Reset and the same 2.5 s settling interval. The cuts varied
slightly (613–622 emptied cells in each series). In the failing run
(load 3.78 → 5.04, swap 5403 → 5364 MiB), cycles five to ten added
262 MiB of renderer footprint (2083 → 2345), with page backing
926 → 1044, committed heap 470 → 590 and used 393 → 449 MiB. The
sidecar added 74 MiB over those cycles. Over warm-up to ten, renderer
+187 and sidecar +85 accounted for most of the +274.9 MiB total.
The repeat (3.75 → 3.15, 5024 → 5156 MiB) dropped 369 MiB of renderer
footprint at cycle four with backing 1021 → 725 and used heap
458 → 193 MiB. It ended −70.1 MiB overall despite rising again in
cycles five to ten. This is sensitive to when the allocator releases
storage and to the sidecar's footprint at the sample, even after the
same script.

A separate per-cycle Chromium trace at 1440 × 900 (load 3.49 → 4.66,
swap 2430 MiB) caught the same effect. Geometry stayed 297,098,687
bytes, the decoder 1,041,340 bytes and the material worker's backing
296.2 MiB. All 27 shared-memory mappings together used 39 MiB. The
Mojo queue and discardable freelist reported zero at every cycle.
Weak references to delivered binary units saw 3913 buffers totalling
445 MiB through cycle ten. Nine, together 0.3 MiB, still had wrappers
at that sample. Consumed units can await ordinary collection after
credit. No evidence of a cumulative IPC mapping or old episode queue.
The table uses MiB, with renderer footprint measured before each dump.

| Cycle | Renderer | Page used | Committed | Old | Large objects | Page backing | ArrayBuffer partition | Workers committed | Blink | malloc | WebGL | GPU client | cc |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 2250 | 333.5 | 432.3 | 296.0 | 47.8 | 881.3 | 1350.0 | 148.1 | 54.0 | 135.7 | 265.5 | 38.2 | 39.4 |
| 1 | 2234 | 413.9 | 512.9 | 346.8 | 76.4 | 993.0 | 1359.4 | 68.4 | 68.7 | 146.5 | 266.0 | 38.2 | 43.1 |
| 2 | 2204 | 299.3 | 590.7 | 428.2 | 72.7 | 867.9 | 1251.6 | 70.7 | 83.2 | 133.4 | 266.0 | 38.2 | 42.6 |
| 3 | 2077 | 345.3 | 528.2 | 359.5 | 79.5 | 897.7 | 1259.7 | 69.3 | 83.2 | 132.1 | 269.7 | 38.2 | 39.4 |
| 4 | 2135 | 372.0 | 529.7 | 363.8 | 76.2 | 908.0 | 1273.8 | 67.4 | 83.2 | 126.8 | 266.0 | 38.2 | 39.4 |
| 5 | 2210 | 380.1 | 537.9 | 355.8 | 91.4 | 946.8 | 1307.0 | 72.0 | 83.3 | 135.2 | 269.7 | 38.2 | 42.1 |
| 6 | 2272 | 423.9 | 564.0 | 352.8 | 120.3 | 983.7 | 1345.3 | 70.1 | 83.3 | 131.0 | 266.5 | 38.2 | 39.9 |
| 7 | 2293 | 430.2 | 543.3 | 356.0 | 98.1 | 1007.1 | 1378.2 | 69.9 | 83.2 | 137.4 | 266.5 | 38.2 | 38.7 |
| 8 | 1849 | 205.5 | 466.0 | 356.0 | 23.0 | 720.3 | 1081.0 | 63.8 | 83.2 | 129.8 | 262.9 | 38.2 | 38.7 |
| 9 | 2052 | 259.7 | 475.2 | 341.5 | 46.2 | 826.5 | 1206.2 | 67.1 | 83.2 | 122.4 | 266.5 | 38.2 | 40.3 |
| 10 | 2096 | 296.5 | 485.8 | 352.2 | 45.5 | 866.2 | 1234.4 | 70.7 | 83.2 | 131.2 | 266.5 | 38.2 | 40.3 |

A separate allocation trace wrapped page typed-array constructors
and slices of at least 64 KiB and tracked the buffers weakly. Load
3.72 → 3.82, swap 2430 MiB. First warm-up through ten repeated cuts
allocated 1045 MiB in keyed merges and 929 MiB copying changed
compartment masks. From cycle four to five their surviving backing
fell 73.6 → 2.8 and 102.2 → 17.8 MiB. Page backing fell 1056 → 760
and heap used 467 → 199 MiB. These superseded buffers are collectible.
The immutable acknowledged bases, late wall readers and rendered
mask snapshots still need their own coherent values.

The desktop suites passed 458 main, 1082 renderer and 819 viewer
tests (load 3.84 → 9.06, swap 1723 MiB). Build passed at 9.06,
1723 MiB. In the first Python run 53 passed and one paused-Reset
assertion read the preceding position (initial load 9.06, swap
1723 MiB). See the publisher check below for the rerun.

**Native publisher lifetime.** One of the instrumented 1440 × 900
checks ended +116.7 MiB overall even though the renderer fell 100 MiB
(load 5.95 → 3.73, swap 2422 → 1755 MiB). Sidecar +131 MiB, utility
+79.7 MiB with memory tracing active. These runs are diagnostics.

Repeated the same ten warmed Resets with Chromium tracing off and
weak references to each Python mailbox and publication, with the
viewer changes installed in both runs. Before, six starts (7–12)
still had the preceding publication, including its read-only view
world. The mailbox held the publisher and the publisher held its
owner. Closing the episode now releases the mailbox's reference in
the outer finally block before signalling completion. An active
query retains its own local reference. The prepared scene, baseline
and continuation snapshot still belong to the session.

| Native 1440 × 900 | Load / swap MiB | Prior publishers on 11 restarts | Sidecar median MiB across 11 samples | App plus engine from warm-up |
| --- | --- | ---: | ---: | ---: |
| Before | 3.69 → 3.83 / 1739 → 1723 | 6 | 753 | +17.9 MiB |
| After | 3.83 → 3.85 / 2208 → 2282 | 0 | 682 | −180.2 MiB |

The lifetime change is directly observed. The footprint differences
also include allocation timing, GPU and system load. The existing
ten-Reset Python test now holds the stopped mailbox and checks that
its publisher has already gone without collecting garbage. Both episode
and world suites passed 54/54 (load 3.72 → 6.07, swap 2208 MiB).

**First confirmation.** Viewer and publisher changes. The recording-off
runs use the ordinary hidden verifier, with no tracing or allocation
profiling. Both requests ran the full programme for 420 s, with seed
20261203, paged records, no step filter, native build 9c556704.
Process columns give the gate working set in MiB at the first and
last sample after warm-up and the fitted change in MiB/min. Peak
is the largest sampled total physical footprint including utilities.
Reset columns give total change and each process's contribution in
MiB. Each series started from its own warm-up. Every baseline state
and digest matched, with zero removed sub-samples and no holds.

| Session | Load / swap MiB | Fit s | Renderer | GPU | Main | Sidecar | Peak total MiB | Long tasks / worst ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full1440 | 4.03 → 5.27 / 3023 → 3347 | 392.35 | 1208 → 1558, +20.41 | 262 → 252, -3.41 | 177 → 144, -3.75 | 150 → 171, -2.38 | 4631.2 | 86 / 768 |
| full1050 | 4.15 → 3.79 / 4253 → 4045 | 396.65 | 1441 → 1515, +70.65 | 292 → 279, +3.25 | 197 → 260, +7.42 | 279 → 262, +19.89 | 4469.3 | 5 / 566 |

| Ten warmed Resets | Load / swap MiB | Median / max ms | Warm → end MiB | Change | Renderer | GPU | Main | Sidecar | Peak MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| reset1 | 3.75 → 5.99 / 4029 → 4005 | 755.2 / 1001.4 | 4651.3 → 4654.3 | +3.0 | -40.0 | +18.0 | -24.0 | +49.0 | 4709.2 |
| reset2 | 3.94 → 3.03 / 3941 → 3917 | 714.3 / 966.2 | 4639.3 → 4680.3 | +41.0 | -1.0 | +14.0 | -12.0 | +40.0 | 4719.2 |
| reset3 | 2.81 → 3.89 / 3917 → 3909 | 722.6 / 879.9 | 4685.3 → 4567.3 | -118.0 | -138.0 | +14.0 | -36.0 | +42.0 | 4719.2 |

Both renderer slopes and the smaller window's sidecar failed. At
1440 all step kinds ran with a hold, but only two of three Resets
fit. At 1050 no hold formed, steps c, d and x failed and only two
Resets fit. The last ping at shutdown reported that the engine had
already exited after writing the result. No missing run was treated
as a pass. The page's committed / used / backing slopes were
+11.82 / +2.95 / +5.13 and +10.01 / +0.06 / +1.36 MiB/min
respectively. The sidecar's physical footprint rose 6.6 MiB/min at
1050 (1150 → 1188 MiB). Its working set had a positive fitted slope
even though the last sample was below the first. All three dedicated
Reset checks passed the limits on this build.

The recorded native check used RESECTIONLAB_NATIVE_RECORD_DIR
(3777 ticks, load 3.92 → 2.75, swap 3909 MiB). Its replay against
the saved build matched the original digest
`sha256:91b7ee70a778993474ca331bc30608357bb51cf9cfa5f5afa781d1eae6129332`
(load 2.85 → 3.24, swap 3909 MiB). The verifier's own command
recording remained off. The Python-engine field at paused revision
521 had zero changed pixels out of 712 × 778, maximum channel
difference zero. Before, load 3.13 → 3.38, swap 2558 MiB. After,
3.24 → 2.96, 3909 MiB. Desktop 458 + 1082 + 819 passed (load
2.96 → 6.92, swap 3909 MiB), build passed (6.92, 3909 MiB), Python
episode and world tests 54/54 (6.92 → 5.45, 3909 → 1484 MiB).

##### Ordered native stream storage (M2, December 15)

**Second change.** In ordered native delivery a KEYED wall previously
allocated every 35-word row again on each cut. The late full-wall
getter still needed those bytes. Now each published mask has a row
index with direct references to immutable decoded rows. A sparse
update replaces only edited entries. The worker still gets the same
sparse set and drop. The decoder can reuse the typed payload of a
retired base, with geometric growth. At most the named base, the
current buffer and one spare, all included in the meter. A FULL
deformation record already has private columns detached from the IPC
packet. Adopt them and share only identical triples between consecutive
views. Python and older deliveries keep their original ownership rules.
See the [stream contract](episode-stream-contract.md#preparation-and-reader-backpressure).

The 65 focused tests and type check passed (load 5.49, swap 1476 MiB).
The ordered mask test compares retained views with independent full
decodes across growth, shrinkage, replacement and deletion. It also
checks refusal of malformed updates and accounting for unused capacity.

Repeated the typed-array trace across ten warmed Resets at
1440 × 900. Load spiked after launch to 21.01 → 11.71, swap
1388 → 4613 MiB. This is an allocation diagnostic under heavy load.
Large KEYED allocations fell from 1045.3 MiB to 139.4 MiB (86.3
growth and 53.1 fresh). The extra 307 MiB copy after decoding a
large FULL record disappeared. The runs differed in work. Before,
load 3.72 → 3.82, swap 2430 MiB, 3816 units carrying 423 MiB to
cycle ten. After, 3759 carrying 342 MiB. Changed compartment masks
still allocated 577.6 MiB. These snapshots remain immutable for
older frames. See the confirmation below for uninstrumented runs.

**Final page allocation sample.** Same sampling protocol at
1440 × 900, load 3.49 → 6.48, swap 2886 → 3561 MiB. The 120 s
window ended at tick 4885, 6402 removed sub-samples, 5953 fenced
frames. Self bytes for the ten largest sampled call paths follow.
The [first table](#native-renderer-allocations-and-warmed-resets-m2-december-15)
lists the baseline and viewer-only results.

| Rank | Final site | Estimated MiB |
| ---: | --- | ---: |
| 1 | nativeProbeHits | 1524.3 |
| 2 | applyAcceptedSurfaceMotion | 1414.8 |
| 3 | NativeCoat.update | 1259.1 |
| 4 | episodeViewFields | 750.1 |
| 5 | NativeCorticalMotion.protect | 695.3 |
| 6 | NativeCorticalMotion.offsets | 486.5 |
| 7 | sampleRest | 469.0 |
| 8 | Lucide buildLucideIconNode | 362.8 |
| 9 | NativeCoat.update → hypot | 322.0 |
| 10 | poseVertex | 275.5 |

Total 18,965.7 MiB sampled. Eight long tasks, 2202 ms combined,
840 ms worst. Native probe cost varied enough to erase much of the
viewer gain. Sharing unchanged deformation triples had little impact
on episodeViewFields. The sampling profiler estimates JS allocation
traffic separately from typed-array backing. Fewer backing allocations
do not imply fewer long tasks.

**Final matched memory-infra traces.** Same a,b,e steps, duration,
seed, native world, paged records and recording off. The detailed
trace buffer was 256 MiB. Same first 13 dump points. Load and swap
MiB by column follow.

| Run | Load / swap MiB |
| --- | --- |
| Before 1440 | 4.35 → 3.06 / 2566 → 2558 |
| Before 1050 | 6.04 → 4.74 / 2558 → 2430 |
| Final 1440 | 4.33 → 4.01 / 3537 → 3712 |
| Final 1050 | 4.64 → 3.48 / 3712 → 5004 |

Start → end MiB and MiB/min. Other units are named in the first
column. These categories overlap. Per-isolate and per-space values
are in each run's `.infra.json` and `.table`, and in `spaces.tsv`.
Worker names were matched to isolate ids by the distinct initial
heap totals from DevTools. In the instrumented Reset run a replaced
material worker was identified by the two unchanged worker ids.

| Component | Before 1440 | Before 1050 | Final 1440 | Final 1050 |
| --- | ---: | ---: | ---: | ---: |
| Renderer working set | 1253.1 → 781.6, +27.18 | 1639.4 → 1135.4, -77.38 | 1318.8 → 802.9, -25.31 | 1739.8 → 1064.5, -199.08 |
| Private | 1928.2 → 2103.1, +37.95 | 1890.5 → 2103.9, +70.19 | 1967.4 → 2350.8, +115.08 | 1970.8 → 2190.3, +44.36 |
| Shared | 17.5 → 10.8, -0.62 | 17.5 → 11.5, -1.73 | 14.5 → 10.9, -1.17 | 17.6 → 11.1, -1.63 |
| Web resources | 10.8 → 10.8, +0.00 | 10.8 → 10.8, +0.00 | 10.8 → 10.8, +0.00 | 10.8 → 10.8, +0.00 |
| V8 used | 213.0 → 455.5, +24.86 | 178.6 → 205.1, +5.34 | 285.7 → 499.0, +32.30 | 260.7 → 267.5, -5.01 |
| V8 committed | 428.7 → 605.2, +39.81 | 339.9 → 614.1, +55.35 | 354.1 → 599.7, +58.17 | 368.0 → 508.7, +12.06 |
| Old space | 314.5 → 479.5, +41.41 | 242.0 → 500.8, +57.42 | 239.2 → 436.0, +51.54 | 254.0 → 394.0, +19.11 |
| Large object space | 35.0 → 31.9, -3.25 | 18.7 → 22.1, -3.10 | 35.1 → 68.2, +3.93 | 34.6 → 22.0, -8.57 |
| Backing | 705.7 → 831.7, +14.82 | 704.9 → 745.7, -1.01 | 705.8 → 904.7, +33.88 | 705.6 → 769.5, +7.36 |
| Worker heaps | 144.4 → 22.5, -14.29 | 143.4 → 96.2, -6.46 | 141.8 → 94.3, -6.75 | 148.5 → 95.2, -5.12 |
| Material heap | 61.2 → 20.2, -6.26 | 60.5 → 94.2, +1.58 | 59.5 → 92.4, +1.25 | 66.2 → 93.2, +2.82 |
| Material backing | 296.2 → 300.3, -0.46 | 296.2 → 306.0, -0.19 | 296.2 → 310.3, +0.51 | 296.2 → 317.9, +3.85 |
| Picking heap | 77.2 → 1.8, -7.47 | 76.8 → 1.5, -7.44 | 76.0 → 1.5, -7.37 | 76.2 → 1.5, -7.39 |
| Picking backing | 41.4 → 0.2, -4.08 | 41.4 → 0.2, -4.07 | 41.4 → 0.2, -4.08 | 41.4 → 0.2, -4.08 |
| Surface heap | 6.0 → 1.2, -0.47 | 6.5 → 1.2, -0.52 | 6.5 → 1.2, -0.52 | 6.0 → 1.0, -0.49 |
| Surface backing | 93.2 → 26.6, -6.60 | 93.2 → 26.6, -6.59 | 93.2 → 26.6, -6.59 | 93.2 → 26.6, -6.59 |
| PartitionAlloc | 1240.5 → 1225.5, +2.36 | 1239.5 → 1154.4, -8.11 | 1239.8 → 1307.9, +23.12 | 1239.5 → 1189.8, +0.36 |
| AB partition | 1149.9 → 1197.2, +9.00 | 1149.0 → 1133.2, -0.87 | 1149.1 → 1273.3, +28.43 | 1149.0 → 1166.2, +7.29 |
| AB objects | 1145.9 → 1175.5, +5.93 | 1144.9 → 1091.9, -8.08 | 1145.9 → 1265.7, +27.20 | 1145.7 → 1129.2, +2.08 |
| AB discardable | 0.7 → 5.8, +1.11 | 1.1 → 10.5, +1.45 | 0.7 → 1.4, +0.50 | 0.7 → 6.5, +0.81 |
| malloc | 114.0 → 153.8, +2.58 | 115.9 → 132.0, +0.93 | 112.7 → 175.6, +6.28 | 113.1 → 136.4, +1.39 |
| GPU client | 22.5 → 38.2, +1.43 | 24.2 → 38.2, +1.38 | 22.5 → 38.2, +1.56 | 22.5 → 38.2, +1.56 |
| Command | 2.1 → 2.1, +0.00 | 2.1 → 2.1, +0.00 | 2.1 → 2.1, +0.00 | 2.1 → 2.1, +0.00 |
| Transfer | 16.4 → 32.1, +1.43 | 18.1 → 32.1, +1.38 | 16.4 → 32.1, +1.56 | 16.4 → 32.1, +1.56 |
| Mapped | 4.0 → 4.0, +0.00 | 4.0 → 4.0, +0.00 | 4.0 → 4.0, +0.00 | 4.0 → 4.0, +0.00 |
| WebGL | 249.0 → 266.1, +2.14 | 231.3 → 247.8, +2.51 | 249.0 → 268.5, +2.83 | 229.6 → 248.0, +2.73 |
| Shared mappings | 23.1 → 39.0, +1.46 | 24.9 → 39.0, +1.40 | 23.1 → 39.0, +1.57 | 23.1 → 39.1, +1.58 |
| Shared effective | 0.3 → 0.4, +0.01 | 0.3 → 0.4, +0.02 | 0.3 → 0.4, +0.01 | 0.3 → 0.5, +0.03 |
| Skia | 0.2 → 0.2, +0.00 | 0.2 → 0.2, +0.00 | 0.2 → 0.2, +0.00 | 0.2 → 0.2, +0.00 |
| Compositor | 27.9 → 31.8, +0.95 | 16.2 → 18.6, +0.43 | 30.0 → 30.2, -0.29 | 16.2 → 19.9, +0.78 |
| Canvas | 0.1 → 0.1, +0.00 | 0.1 → 0.1, +0.00 | 0.1 → 0.1, +0.00 | 0.1 → 0.1, +0.00 |
| Blink GC | 19.8 → 162.6, +26.21 | 19.5 → 156.0, +25.11 | 19.0 → 217.0, +51.02 | 19.1 → 218.0, +35.17 |
| Blink objects | 14.9 → 99.8, +4.75 | 14.7 → 26.6, -2.76 | 14.4 → 164.9, +13.42 | 14.6 → 55.1, +4.33 |
| Removed sub-samples | 0.0 → 10226.0, +2188.40 | 0.0 → 11061.0, +2372.58 | 0.0 → 10093.0, +2118.61 | 0.0 → 10991.0, +2413.19 |
| Tick | 76.0 → 9683.0, +2400.11 | 76.0 → 9685.0, +2399.33 | 82.0 → 9692.0, +2399.51 | 76.0 → 9684.0, +2399.46 |

Old space and Blink again hold most of the committed growth. At
1440 the backing partition's objects also grew. These samples start
before the first cut and catch different phases of collection.
During the smaller run the two largest macOS allocation tags (253
and 255) together went from 1630 to 1002 MiB resident and from 362
to 1284 MiB swapped in vmmap. In the larger run the same tags went
from 831 to 894 MiB resident and 1154 to 1376 MiB swapped. The
window-size difference in working set is therefore not a measure of
the difference in retained app objects. The tags are broader than
the JS heap. No exact decomposition of resident pages by owner is
available from the overlapping counters.

On the unchanged 5 s gate samples after warm-up, renderer / GPU /
main / sidecar MiB/min were −2.52 / −0.47 / −7.15 / −12.45 at
1440 and −114.02 / −7.20 / −25.65 / −16.68 at 1050. The sampled
renderer physical footprints still rose +88.12 and +17.62 MiB/min.
The exposed V8 heap, backing and embedded heap all returned to
lower levels during each series. Estimated draw-target slopes were
0.00 and −0.45. Zero captures or readbacks, 11,120 and 11,764
fences, all deleted by the end. No outstanding growth in timer
queries. Each run had one additional framebuffer at the end.
Long tasks 17 and 25, worst 909 and 879 ms. These traced sessions
do not replace the uninstrumented full programme.

##### Final M2 memory gate

Recording off, no profiler or extra diagnostics, native build
9c556704. Both full 420 s programmes (seed 20261203) completed
every step, formed a brain retractor hold, took all three Resets
and left and returned. No inputs lost. Same gate fit and units as
the first confirmation. The maximum total includes utility processes.

| Session | Load / swap MiB | Fit s | Renderer | GPU | Main | Sidecar | Peak total MiB | Long tasks / worst ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| stream1440 | 4.02 → 4.71 / 5004 → 4788 | 390.1 | 1551 → 1423, -39.17 | 297 → 291, -3.05 | 207 → 181, -7.08 | 313 → 126, -7.70 | 4452.3 | 84 / 746 |
| stream1050 | 3.91 → 4.53 / 4748 → 4548 | 391.07 | 1185 → 1558, +77.12 | 269 → 199, -20.15 | 191 → 232, +4.97 | 158 → 353, +22.09 | 4278.2 | 72 / 798 |

| Ten warmed Resets | Load / swap MiB | Median / max ms | Warm → end MiB | Change | Renderer | GPU | Main | Sidecar | Peak MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| streamReset1 | 3.88 → 4.36 / 4548 → 4540 | 720.2 / 802.9 | 4597.3 → 4022.1 | -575.2 | -100.0 | +8.0 | -40.0 | -443.0 | 4597.3 |
| streamReset2 | 3.94 → 4.08 / 4540 → 4516 | 764.9 / 803.3 | 4579.4 → 3858.3 | -721.1 | -248.0 | +11.0 | -29.0 | -455.0 | 4754.3 |
| streamReset3 | 3.93 → 6.63 / 4508 → 4460 | 765.5 / 846.4 | 4587.3 → 3990.1 | -597.2 | -166.0 | +8.0 | -38.0 | -401.0 | 4587.3 |

**Memory FAIL.** All four working-set slopes pass at 1440 × 900.
At 1050 × 720 the renderer and sidecar fail. Main and GPU pass at
both sizes. The smaller window's renderer added 77.12 MiB/min of
residency even as its page heap shrank. At both sizes the physical
footprint of the renderer rose and that of the sidecar fell.
The table uses the same loads and swap as the two session rows above. Page
columns use the 5 s gate cadence, physical footprint the 30 s
process samples and terminal sample, all after the first 30 s.

| MiB/min | Page committed | Used | Backing | Embedder | Geometry | Targets | Renderer physical | Sidecar physical | Total physical |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1440 × 900 | +5.38 | +0.85 | +4.82 | +1.62 | −5.06 | +0.03 | +45.21 | −53.38 | −19.04 |
| 1050 × 720 | −8.46 | −7.97 | +13.96 | −6.92 | −6.24 | 0.00 | +48.28 | −47.39 | −0.87 |

At 1440 × 900 each 30 s renderer footprint sample paired with the
nearest page sample gave a correlation of 0.80 with page backing
and 0.73 with heap used. At 1050 × 720 those correlations were 0.64
and 0.40. The corresponding working-set correlations were 0.41 /
0.24 and 0.59 / 0.06. These are descriptive measurements with 15
pairs each including the terminal sample, which is close to the
last periodic sample. They do not identify the owner of every page.

**Warmed Reset checks.** The same script and 2.5 s settling period
at 1440 × 900 with the final decoder. Times below are for the field
to become visible. The sum includes utility processes. Each column
uses the environment of its corresponding run above.

| Cycle | First MiB / ms | Second MiB / ms | Third MiB / ms |
| ---: | ---: | ---: | ---: |
| 0 | 4597.3 / 810.0 | 4579.4 / 776.7 | 4587.3 / 808.3 |
| 1 | 3976.3 / 711.8 | 4413.4 / 742.7 | 4436.3 / 767.6 |
| 2 | 3890.3 / 787.6 | 4398.4 / 773.8 | 4410.3 / 746.8 |
| 3 | 3818.2 / 746.3 | 4333.3 / 787.4 | 4337.2 / 763.4 |
| 4 | 3794.2 / 802.9 | 4754.3 / 803.3 | 4336.2 / 846.4 |
| 5 | 4179.2 / 723.2 | 4282.3 / 768.9 | 4062.2 / 784.7 |
| 6 | 4050.1 / 760.0 | 3932.3 / 715.5 | 4081.2 / 785.4 |
| 7 | 4019.1 / 717.3 | 3955.3 / 718.9 | 4029.2 / 719.7 |
| 8 | 4042.1 / 699.0 | 3988.2 / 776.9 | 3989.2 / 742.6 |
| 9 | 4026.1 / 697.5 | 3981.3 / 727.8 | 4003.1 / 767.9 |
| 10 | 4022.1 / 700.5 | 3858.3 / 760.9 | 3990.1 / 709.8 |

**Reset PASS.** Every baseline state id and digest matched. Each
restored field had zero removed sub-samples and no holds. The
observed reduction includes a 401–455 MiB fall in sidecar footprint
in each series, larger than in the first confirmation. The renderer
also fell in all three. The gate compares the end with warm-up.
Transient peaks remain, including cycle four of the second series.

**Replay and parity.** The final 1440 × 900 native recording
(`RESECTIONLAB_NATIVE_RECORD_DIR`, seed 20261203, a,b,e, 3737 ticks,
load 3.76 → 4.20, swap 4452 MiB) replayed on its captured build
with `matches` and `exactDigest` true, load 4.11 → 5.14, swap
4452 MiB. Digest
`sha256:2bb82ab6c7683bca4e27bee99b641455546fae7a9bf1db82ec510706aa3fd656`.
The harness's separate record flag stayed off. The hidden 1440 × 900
Python Sandbox still at paused revision 521 matched in all 712 × 778
field pixels, maximum RGB difference zero. Before, load 3.13 → 3.38,
swap 2558 MiB. Final, 3.79 → 3.17, 4452 → 4444 MiB.

Desktop main 458, renderer 1085, viewer 819 tests passed, no skips
(load 3.17 → 9.54, swap 4444 MiB). Type check and production build
passed (9.54, 4444 MiB), with a bundle size warning. Python episode
and world suites passed 54/54 (9.54 → 5.26, 4444 MiB).

**Residency cross-check.** Repeated the full 420 s programmes
with only an asynchronous `vmmap -summary` of the renderer and
sidecar every 10 s added. Same seed, recording off, same build.
Forty pairs after warm-up per size. The table gives MiB/min for
resident / swapped memory in the largest renderer regions and the
sidecar's non-empty large malloc regions. Working set in the last
two columns uses the usual 5 s cadence.

| Size | Load / swap MiB | Renderer tag 253 | Renderer tag 255 | Sidecar MALLOC_LARGE | Renderer gate | Sidecar gate |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1440 × 900 | 3.90 → 4.15 / 3971 → 1497 | +5.16 / +7.82 | −33.65 / +44.92 | +1.55 / −1.77 | −25.41 | +2.72 |
| 1050 × 720 | 3.67 → 4.39 / 4436 → 3971 | −17.21 / +24.71 | −11.67 / +45.22 | −2.73 / +3.30 | −34.02 | −13.05 |

Both runs formed a retractor hold. The smaller run fit two of
three Resets. Renderer physical footprint still grew +22.72 and
+40.51 MiB/min. Both runs show changes in residency without a
growing IPC mapping. Neither reproduced the positive working-set
slopes in the failed 1050 run. No per-region vmmap was running in
that confirmation. Its unexplained working-set growth remains open.

**Remaining work.** Viewer reuse and stream reuse reduced allocation
traffic but did not establish the per-process bound. Next, pair allocator
events for Blink layout and listener churn with React commits, count
native probe intersections per input and reuse their temporary
storage, and give changed compartment masks immutable page-level
sharing or an explicit reader lifetime. The last option needs a
coherent full mask for every delayed worker and display reader.
Measure the sidecar's large malloc regions and resident page faults
alongside the renderer on a quiet host. Keep the original working-set
and footprint meters and all failed runs.

**Evidence location.** Under `testcases/outputs/sandbox-20261214/m2/`,
`stream1440` and `stream1050` are the final sessions, `streamReset1`
through `streamReset3` the warmed series, `cutBefore`, `cutAfter`
and `cutStream` the allocation samples, `spaces.tsv` the isolated
heap spaces and `vm1440` and `vm1050` the mapping diagnostics.
`RESTORE.txt` points to the [HDD archive](local-storage-ledger.md).
All 606 files passed SHA-256 verification. A sample from each set
was restored and compared. Local results occupy 23.22 MiB after
offload. The archive occupies 3.67 GiB (3,772,769,723 payload bytes).

##### Native renderer tasks and first response (A8, December 16)

Hidden PTNT_9458, seed 20261203. Load is the one-minute average at
start and end. Swap is used MiB. A load above 3 makes a run indicative.
Both 120 s baseline runs used 1440 × 900, recording off, the renderer
long-task observer and the DevTools CPU profiler. C ran a,b,e,f,g
(load 2.78 → 3.76, swap 1224), H ran a,b,c,x,h,i,j (2.96 → 2.63,
1216). Join samples by profile end and renderer stop time, sorting
the signed cumulative sample deltas before assigning time. Resolve
bundle positions with the matching production source map. Offsets
start at the programme, including the pause, excluding launch.

| Run, offset s | Task ms | Trigger | Dominant renderer stack |
| --- | ---: | --- | --- |
| H 52.52 | 3391 | Paused return from Anatomy | render → commitModelStage → setSurgical → refreshSourceScene → updateVesselLumens → outside → evaluate |
| C 114.05 | 787 | Return cut g | enter → inspectCutMicroscope → blocked → hits |
| C 73.64 | 662 | Exchange during fluid e | Same inspection search |
| C 63.66 | 605 | Cut b | Same inspection search |
| H 51.20 | 548 | Return to Sandbox | React effect → installAcceptedSurgicalState → buildSourceScene → OperativeSourceScene |
| H 51.98 | 538 | Second admission on return | Same source construction |
| H 76.94 | 475 | Exchange during hold c | Same inspection search |
| H 95.53 | 396 | Grasp x | Same inspection search |
| C 50.27 | 372 | Return cut g | Same inspection search |
| H 42.11 | 335 | Exchange during bipolar h | Same inspection search |

The seven searches are the automatic inspection after the selected
tip leaves the cavity. The timer waits for a settled display. In C at
114.05 s the ray tests alone occupied about 676 ms. The harness took
no stills. All ten stacks led into application work. Native inspection
now snapshots the exact displayed attributes for a dedicated worker,
including displacement, tile indices and transforms. The same camera
search still tests the floor against the wall, patch and pia. A later
gesture or episode invalidates a pending flight. Python continues to
compute the result synchronously. The focused inspection tests include
a clone with a moved, tiled floor and posed normals.

**Vessel updates during cutting.** For a fixed registered owner grid,
`vesselWallOwner` returns null for every non-vessel cell. With the same
vessel regions, lumen declaration and exterior mode, a native cut or
restoration changing only those cells cannot change any wall owner.
Check the difference in both directions before building a plan or
turning every centreline, radius and support list into JSON again.
The source-surface tests check the separate stock exterior owner,
restoration of a station and replacement of the grid or region set.

| 120 s CPU profile | Load / swap MiB | Tasks / max ms | Cut / exchange / fluid | Vessel updates >1 ms during cutting / total, max ms | Worst 10 s FPS |
| --- | --- | --- | --- | --- | ---: |
| C before | 2.78 → 3.76 / 1224 | 24 / 787 | 22 / 2 / 2 | 75 / 1600, 8.7 | 30.1 |
| C after worker and vessel check | 2.53 → 3.42 / 1200 | 2 / 53 | 2 / 0 / 0 | 0 / 1652, 0.1 | 31.7 |

Phase ranges overlap. Idle and probe had zero in both. Both remaining
tasks (50 and 53 ms) ran `commitModelStage → setSurgical` on step f,
including the changing wall, exposure and wet floor. The 50 ms goal
still fails. The 120 s filters cannot qualify the programme.

**Return from Anatomy.** While the original anatomy is visible the viewer
detaches the native source group. A return to the same episode, source
asset and mapping can reattach it at commit. A different episode or grid
cannot claim it. Cancellation of one prospective commit leaves the
detached group available for the next. Episode end or renderer disposal
releases it. The existing surgical renderer suite exercises these rules.

| 120 s CPU profile | Load / swap MiB | Active tasks / max ms | Idle / cut / exchange / hold / bipolar | Pause max ms | Reset max ms | Worst 10 s FPS |
| --- | --- | --- | --- | ---: | ---: | ---: |
| H before | 2.96 → 2.63 / 1216 | 5 / 475 | 1 / 0 / 2 / 2 / 2 | 3391 | 146 | 37.30 |
| H after worker, vessel check and reuse | 2.72 → 2.30 / 1200 | 1 / 75 | 0 / 0 / 0 / 0 / 1 | 0 | 146 | 43.53 |

Probe had zero in both. The one active task left was bipolar shader
first use (`getProgramInfoLog`). Reset still had a 146 ms IPC handler
and a 68 ms model commit. Both sessions left and returned. These are
filtered programmes with different episode lengths. The paused return
no longer ran the two scene constructors or the multi-second vessel
rebuild in a long task.

**Slowest inputs in the lead's clean sessions.** The union of the
slowest 5% of matched inputs under each of A4 and A7, rounding the
count up within each session. Times since programme start identify
episodes even when sequence numbers restart. The fourth column names
the field change, or the eventual insertion change on the card when
the field never showed it. A dash is a miss. The last column is the
first evidence in the retained record, in ms from input to fence.
Widths 1440 and 1050 stand for 1440 × 900 (load 2.48 → 3.49,
indicative, swap 1385 MiB) and 1050 × 720 (2.81 → 2.82, swap
1385 → 1337 MiB). Both were recording off, 420 s, in
`lead/clean3/runs/full{1440,1050}`.

| Width | Offset s / sequence | Goal | Change | A4 ms | A7 ms | Earliest candidate ms |
| --- | --- | --- | --- | ---: | ---: | --- |
| 1440 | 79.52 / 2847 | exchange | instrument | 1987.9 | 48.5 | tool 48.5 |
| 1440 | 138.04 / 638 | exchange | instrument | 1661.8 | 63.7 | tool 63.7 |
| 1440 | 322.34 / 4050 | exchange | instrument | 1661.1 | 68.8 | tool 68.8 |
| 1440 | 79.92 / 2865 | place | instrument | 1592.6 | 45.6 | state 45.6 |
| 1440 | 79.98 / 2867 | move | move | 1534.3 | 168.2 | depth 168.2 |
| 1440 | 259.14 / 1930 | place | instrument | 1473.8 | 63.5 | state 63.5 |
| 1440 | 138.24 / 645 | place | instrument | 1462.7 | 122.6 | state 122.6 |
| 1440 | 259.18 / 1933 | move | move | 1428.5 | 74.7 | depth 74.7 |
| 1440 | 138.31 / 648 | move | move | 1395.7 | 111.1 | depth 111.1 |
| 1440 | 343.24 / 4855 | steer | removal | 1246.3 | 1246.3 | motion 40.9 |
| 1440 | 198.34 / 2614 | apply | removal | 1212.7 | 1212.7 | removal 1212.7 |
| 1440 | 322.81 / 4071 | place | instrument | 1192.4 | 67.7 | state 67.7 |
| 1440 | 322.87 / 4074 | move | move | 1126.0 | 91.0 | depth 91.0 |
| 1440 | 171.74 / 1799 | steer | removal | 1108.8 | 1108.8 | motion 72.8 |
| 1440 | 197.81 / 2610 | steer | removal | 1093.3 | 1093.3 | removal 1093.3 |
| 1440 | 49.17 / 1883 | steer | removal | 1023.6 | 1023.6 | depth 104.5 |
| 1440 | 226.80 / 818 | steer | removal | 907.1 | 907.1 | motion 25.1 |
| 1440 | 261.38 / 2022 | steer | removal | 830.6 | 830.6 | motion 65.4 |
| 1440 | 162.12 / 1465 | steer | removal | 811.3 | 811.3 | motion 101.8 |
| 1440 | 62.37 / 2396 | move | removal | 767.6 | 767.6 | motion 148.1 |
| 1440 | 168.44 / 1664 | exchange | instrument | 760.8 | 760.8 | tool 76.5 |
| 1440 | 5.50 / 300 | steer | removal | 752.7 | 752.7 | motion 53.4 |
| 1440 | 412.01 / 7273 | move | removal | 699.9 | 699.9 | motion 178.5 |
| 1440 | 71.83 / 2669 | move | removal | 689.4 | 689.4 | motion 197.0 |
| 1440 | 296.09 / 3295 | exchange | instrument | 588.7 | 588.7 | tool 52.8 |
| 1050 | 305.35 / 2996 | place | instrument | 3824.4 | 37.4 | state 37.4 |
| 1050 | 355.68 / 5034 | exchange | instrument | 3061.8 | 43.7 | tool 43.7 |
| 1050 | 325.92 / 3831 | exchange | instrument | 2990.2 | 22.0 | tool 22.0 |
| 1050 | 326.27 / 3846 | place | instrument | 2638.0 | 74.6 | state 74.6 |
| 1050 | 299.46 / 2763 | exchange | instrument | 2331.4 | 56.3 | tool 56.3 |
| 1050 | 299.88 / 2773 | place | instrument | 1912.0 | 36.2 | state 36.2 |
| 1050 | 170.26 / 1591 | place | instrument | 1908.7 | 75.6 | state 75.6 |
| 1050 | 299.92 / 2777 | move | move | 1871.6 | 626.7 | depth 626.7 |
| 1050 | 170.31 / 1594 | move | move | 1853.3 | 103.6 | depth 103.6 |
| 1050 | 404.45 / 672 | exchange | instrument | 1539.0 | 44.5 | tool 44.5 |
| 1050 | 246.49 / 700 | exchange | instrument | 1513.9 | 38.3 | tool 38.3 |
| 1050 | 289.03 / 2343 | withdraw | instrument | — | 3392.7 | depth 273.4 |
| 1050 | 270.25 / 1585 | withdraw | instrument | — | 3392.1 | depth 188.2 |
| 1050 | 295.33 / 2598 | withdraw | instrument | — | 3389.7 | depth 270.7 |
| 1050 | 275.73 / 1807 | withdraw | instrument | — | 3387.1 | depth 183.6 |
| 1050 | 352.29 / 4897 | withdraw | instrument | — | 3386.6 | depth 32.6 |
| 1050 | 343.71 / 4550 | withdraw | instrument | — | 3383.6 | depth 335.4 |
| 1050 | 337.31 / 4293 | withdraw | instrument | — | 3378.1 | depth 196.5 |
| 1050 | 71.75 / 2602 | steer | removal | 1425.7 | 1425.7 | motion 436.4 |
| 1050 | 185.61 / 2144 | steer | removal | 1226.8 | 1226.8 | motion 86.7 |
| 1050 | 154.92 / 1108 | withdraw | instrument | 1119.1 | 1119.1 | instrument 1119.1 |
| 1050 | 407.43 / 796 | steer | removal | 911.8 | 911.8 | motion 30.4 |
| 1050 | 218.47 / 3169 | move | removal | 873.8 | 873.8 | removal 873.8 |
| 1050 | 21.66 / 831 | steer | removal | 867.7 | 867.7 | motion 78.2 |

A candidate is a changed, stamped engine label, insertion state or
depth, or an on-screen pose matching the command's first accepted
hand. The old trace kept only first and last effects per command.
An intermediate depth or position therefore cannot always be proved
against that tick's effect. These candidates explain where to look.
Only the new runs with all effects contribute A8 measurements.

* Exchange and placement often landed promptly. A7 used a card only
  for a parked or completely off-screen tool. For example the label
  at 168.44 s changed after 76.5 ms, while the field took 760.8 ms.
  At 1050 the seven long withdrawals changed depth before the
  insertion state changed at about 3.4 s. A8 checks the committed
  tool and insertion text regardless of prior visibility and also
  checks the depth sampled on the moving hand.
* Powered translations (`steer` and directed `move`) can advance
  before they remove. A8 takes the earlier of visible movement or
  depth and the drawn removal or liquid change. An applied sequence,
  hand, accepted tick and matching presentation are required. A
  stationary apply waits for the effect. The 198.34 s example does
  not establish any earlier travel. Keep A4 cut latency as input to
  removal, including physical approach time.
* Hold and grasp did not make either tail. At 1440 the three matched
  holds took 52, 116 and 128 ms to show travel, while the A3 median
  was 530 ms. One grasp was refused. The stationary placed hold at
  sequence 5899 had no proved visible change. A8 can measure approach
  and keeps the existing visible hand evidence. There is no
  independently stamped jaw closure here. Acquisition and mere
  receipt of the command cannot establish a displayed change.
* Ordinary motion, activation, deactivation and release keep the
  visible field and verified card evidence. Refusals, cancellations,
  superseded goals and missing responses retain separate accounting.
  There is no credit for a predicted change. In the clean runs the
  overall p95 was 1066 / 1709 ms for A3, 1093 / 1514 for A4 and
  575 / 868 for A7. Every quantity still has its own gate row.

A hold with incidental removal stays in the hold class even if A8
finds its approach earlier. At 1440 × 900 the 120 s hold check with
the revised meter (load 2.84 → 2.91, swap 1192 MiB) had two such
holds, 54.4 / 150.1 ms median / p95, and 16 cuts, 102.2 / 284.0 ms
to first response and 186.8 / 1137.2 ms to removal.

**Delivery.** The first worker change replaces maps of tiny typed
arrays with scratch for one 16³ native tile. Every crossing is at
least two nodes from the edge. Keep the two rounds to Float32 and
the original order of all 27 additions. The direct comparison against
the general calculation checks the complete normal arrays on cuts
and restoration. No wall triangle, weld or material sample changes.

For the 29 matched cuts in C after inspection and vessel reuse
(1440, load 2.53 → 3.42, swap 1200 MiB, indicative), decoder apply
to frame start took 54.4 / 73.8 ms median / p95. Time to worker send
was 0.4 / 0.7, worker 29.7 / 51.9, dispatch and transfer remainder
0.7 / 12.2, receipt to frame 19.4 / 29.2. The remainder subtracts
worker, held time and main apply from send to completion. It includes
waiting for the main thread to service the message. The part of
viewer install before frame start took 19.1 / 28.6, the part inside
submission 0 / 40.2. Installed to frame was 0.3 / 1.4. The prior
credit wait (20.4 / 100.3) occurs before publication. These percentiles
overlap and cannot be summed. The publisher still waits for install.

The depth ray took 14.7 / 17.6 ms during C after inspection and vessel
reuse (same environment above). The profile showed
`clipNativeSurface → SourcePickingBvh.install`'s fallback calling
the full Three triangle test. This fallback and triangle-aligned
subranges now use the native run bounds. The clip still receives all
intersections. A test includes a nearer rejected hit, a position
change, a pending BVH and the original finite draw range.

With both changes, a 120 s 1440 check with h added to C, CPU
profiling, listener and DOM counters (load 2.67 → 3.61, swap 1192 MiB,
indicative) gave 9.1 / 10.6 ms for the ray. Zero long tasks,
worst 10 s 34.7 FPS. The filter omitted pause and Reset. On 22 cuts
worker 19.4 / 56.3, install 20.8 / 28.5, decoder apply to frame
48.3 / 86.1, prior credit 6.9 / 60.0 and publication 10.2 / 63.8 ms.
The workload changed and the worker tail still exceeds a frame.

**Reset transport.** In H the complete result used to cross both the
generic operation event and the request promise. Returning the view
as one JSON string on the promise still left 147 ms in a renderer IPC
handler (load 2.84 → 2.91, swap 1192 MiB). It began before the
promise reply, at the generic event. Routing only the terminal identity
to the progress listener for this native request removed that task.
In the repeat H profile (load 2.97 → 2.91, swap 1192 MiB), Reset
passed. Its longest task was 75 ms in the model commit and first use
of a shader. Worst 10 s 39.5 FPS, no pause tasks. The only active
task was 73 ms in bipolar, still waiting for a shader.

**Cards on restart.** In the two H checks just above, the first
post-Reset unit took 789 and 788 ms to install. Before linking the card
to the running native episode the first exchange waited 756 ms for
a mesh and had no eligible prior card. With the running subscription
35 early card frames fenced in the second check. The exchange
still took 738 ms. The card displayed it, but the first unit held
the credit needed for a pose showing the exchanged instrument.
A pending wall cannot be mistaken for a field response. The card tests
include a previous episode and a card-only fence. Keep one native
shortcut listener per running episode and refresh its handler after
each React commit.

**Instrument programs.** During the 120 s C plus h check above,
38 shader sources were submitted. An instrument exchange disposed
the last owner of a program. Holding variant materials on the native
microscope pass and calling Three’s asynchronous compile once reduced
this to 16 with none after 3.1 s (repeat load 2.62 → 2.83, swap
1192 MiB). No long tasks in either. In the full H filter with a
Reset (load 2.52 → 3.20, swap 1192 → 1176, indicative), a different
draw still issued five pairs in bipolar at 100.28 s. That task
took 77 ms, including 64 in first-use getProgramInfoLog. Reset
took 71 ms at worst. The 50 ms objective remains open for these
variants. No synchronous warm-up draw or readback was added.

**Reset and first credit.** The initial baseline wall rebuilt its
registered pia index on every native Reset. While that request was
outstanding the first new native unit could not submit its wall.
Reuse the idle worker only for a verified Reset in the same cortical
scene, removing the displayed wall and forgetting row bases. Compare
a full baseline and its subsequent native carve with a fresh scene
in the surface tests. In H with both this and the program change
(load 2.52 → 3.20, swap 1192 → 1176 MiB, indicative), the first
post-Reset install fell to 62 ms. The first exchange took 50 ms
and placement 24 ms, both on the accepted card.

**Memory attribution.** The clean sessions' main-process working set
rose without a corresponding increase in live JS. Slopes after 30 s
in MiB/min from the 5 s samples, with recording off.

| Width | Load / swap MiB | RSS | V8 used | V8 capacity | External | ArrayBuffers |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1440 | 2.48 → 3.49 / 1385 | +21.58 | −0.01 | +0.35 | −0.16 | 0 |
| 1050 | 2.81 → 2.82 / 1385 → 1337 | +28.63 | +0.09 | +0.76 | +2.30 | 0 |

An additional instrumented 180 s at 1050 (load 2.65 → 2.85,
swap 1200 MiB) enumerated listeners, handles, trace records and DOM
counters. It also ran asynchronous vmmap on main and renderer every
10 s. Both processes paused during map acquisition, with long tasks
on those boundaries. The hold failed and these timings cannot qualify
a gate. After warm-up the main IPC emitter had one listener, the window
had 25, and active handles ranged from five to nine. The relay held
1–67 timing rows between writes. Only five rehearsal IPC records
survived to the end. No retained error log. UNIT payloads go directly
to the owner. The session trace splices its timing rows and closes
each file synchronously. Main used heap fell 0.73 MiB/min, external
fell 7.27, heap capacity grew 11.04. Across 16 paired maps the
resident slopes in main were +20.66 for memory tag 253 and +16.87
for tag 255, with dirty slopes −8.37 and +10.60 respectively. No
increase in swap for either. The same tags in the renderer grew
+6.40 and +70.34 resident. The tags establish which mappings stay
resident. They cannot identify an allocating object. No evidence
of an accumulating main-process stream queue, listener set or page
handle. The unassigned residency remains a risk.

A disposable hidden harness counted EventTarget registrations, DOM
attribute mutations, property setters and DevTools DOM counters. The
main timing gates use the ordinary harness. Each diagnostic ran for
120 s at 1440, with CPU profiling, leaving less than the required
120 s after warm-up. A listener count that falls after normal collection
is evidence of churn. It does not establish a leak.

| Filter | Load / swap MiB | Keydown adds / removes | Tray click setter writes | Peak JS listeners | Last listeners / nodes |
| --- | --- | ---: | ---: | ---: | ---: |
| C plus h | 2.67 → 3.61 / 1192 | 6391 / 6391 | — | 186787 | 140415 / 3424 |
| Same, stable native key listener | 2.62 → 2.83 / 1192 | 1 / 1 | — | 181370 | 51092 / 2537 |
| H, grouped by panel | 2.52 → 3.20 / 1192 → 1176 | 7 / 7 | 160565 | 187396 | 7382 / 2095 |
| H, reuse native tray buttons | 2.89 → 3.53 / 1168 | 7 / 7 | 1138 | 193660 | 13497 / 2210 |

The tray depends on the selected hand, catalogue, instrument, block
state and reason. A click calls the latest committed command. Changing
controllers without changing those buttons is covered by the panel test.
Both interventions removed repeated writes but neither bounded the
listener count. In the first H check the general anatomy panel also
rewrote the same input type 304785 times. The next experiment would
isolate that panel from pose-only app renders, then compare native
allocation stacks in the renderer and main against the map slopes.
No forced collection or teardown. Keep the memory gate open.

**A8 recording-off confirmation.** Full default native programmes,
480 s requested, four hidden episodes each at revision `840d88c2`,
seed 20261203, rebuilt extension, no stale-source override. The two
columns below and all follow-up tables use the same runs and conditions.
Both are indicative. The load check before launching Electron was
below 4, but the smaller run was already above 4 at programme start.
The larger run ended under much greater memory pressure. No quiet
qualification is inferred from these runs.

| Gate | 1440 × 900, load 2.28 → 6.17, swap 1168 → 3777 MiB | 1050 × 720, load 4.14 → 3.04, swap 3364 → 3951 MiB |
| --- | --- | --- |
| Programme, every step at least once | PASS 480.1 s, left and returned | PASS 485 s, left and returned |
| Simulation, overall / worst 10 s ticks/s | FAIL 40 / 31.17 | FAIL 40.01 / 39.41 |
| Backlog, owed p95 / max / slope per min | PASS 2 / 93 / +0.83 | PASS 0 / 65 / +0.17 |
| Fenced FPS, overall / worst 10 s | FAIL 38.15 / 25.8 | FAIL 39.27 / 25 |
| A8 first response, median / p95 / max ms | FAIL 77.7 / 313.7 / 529.5 | FAIL 78.6 / 240.1 / 537.3 |
| A7 field or card | FAIL 87 / 594.7 / 1054.1 | FAIL 81.7 / 374.4 / 1191.6 |
| A4 field | FAIL 103.2 / 726.3 / 1054.1 | FAIL 100.9 / 984.6 / 1531.6 |
| A3 tip in view | FAIL 111.2 / 918 / 1402.5 | FAIL 100.3 / 994.1 / 1624.1 |
| A8 applied / cancelled / refused / no effect by law / unexplained / lost | FAIL 238 / 55 / 2 / 1 / 5 / 0 of 301 | FAIL 306 / 68 / 4 / 1 / 6 / 0 of 385 |
| A7 and A4 accounting | FAIL 240 applied, 3 unexplained each | FAIL 309 applied, 3 unexplained each |
| A3 accounting | FAIL 231 applied, 9 outside, 3 unexplained | FAIL 299 applied, 10 outside, 3 unexplained |
| Original stale geometry | FAIL 1374 / 18190 | FAIL 1600 / 18907 |
| Wall older than drawn pose | 0 / 18078 compared | 0 / 18718 compared |
| Memory MiB/min, renderer / GPU / main / sidecar | PASS by slope only −250.38 / −28.22 / −32.90 / −123.11 | FAIL +11.67 / −1.69 / −6.29 / +4.91 |
| Removal, retained hold, liquid ledger, further cut at A | All four PASS | All four PASS |
| Reset, seconds to running | PASS 3/3, 0.9 / 0.5 / 1.2 | PASS 3/3, 1 / 0.5 / 0.8 |

No superseded inputs or losses in any accounting. At 1440 the unmatched
inputs were three stationary applications, one hidden release and
one hidden steer. At 1050 they were four applications and two hidden
releases.
The applications reported no liquid at the mouth or no electrode
heat on the first tick. Older meters credited some incidental movement.
Retain the misses. The overall programme rule can pass despite a failed
attempt in a later cycle. At 1440 left release 2929 completed at
the first site, exchange 2949 succeeded, then G requested another
release (3072 at 84.08 s) which returned `NOT_HOLDING`. The failed
transition blocked withdrawal in the next cycle, losing the hold and
its cut until Reset. Compare the card's retained tissue and the hand's
current grip when choosing the G command. Preserve the refusal.
At 1050 a later hold and its cut failed, contact stopped a return to
the working point and a vessel blocked a later stroke. These runs
do not cover the separate ten-minute mixed-operation target.

**Response by class.** Count, median / p95 ms. Same conditions as
the table above. A dash means no match. The A4 value for each cut row
is also the separate time to removal.

| Width | Class | A3 tip | A4 field | A7 field or card | A8 first response |
| --- | --- | --- | --- | --- | --- |
| 1440 | move | 99, 77.6/319.5 | 99, 77.6/247.2 | 99, 72.1/154.1 | 99, 72.1/154.1 |
| 1440 | cut | 64, 247.2/980.3 | 64, 247.2/980.3 | 64, 247.2/980.3 | 64, 151/365.6 |
| 1440 | exchange | 19, 549.5/1172.2 | 19, 548.7/929.2 | 19, 67/929.2 | 19, 57.6/107.6 |
| 1440 | place | 18, 56.8/111.8 | 27, 72.4/399.9 | 27, 56.4/186.8 | 27, 56.4/186.8 |
| 1440 | withdraw | 23, 66.9/396.2 | 23, 66.9/396.2 | 23, 66.9/396.2 | 23, 66.9/396.2 |
| 1440 | hold | 2, 1188.1/1402.5 | 2, 66.3/89.9 | 2, 66.3/89.9 | 2, 66.3/89.9 |
| 1440 | irrigate | 2, 94.2/111.2 | 2, 94.2/111.2 | 2, 94.2/111.2 | 2, 94.2/111.2 |
| 1440 | apply | 2, 138.1/598.1 | 2, 138.1/598.1 | 2, 138.1/598.1 | — |
| 1440 | grasp | 2, 70/111.2 | 2, 70/111.2 | 2, 70/111.2 | 2, 70/111.2 |
| 1440 | all | 231, 111.2/918 | 240, 103.2/726.3 | 240, 87/594.7 | 238, 77.7/313.7 |
| 1050 | move | 132, 73.1/659.5 | 132, 72.5/535.4 | 132, 70.1/139.5 | 132, 70.1/139.5 |
| 1050 | cut | 70, 216/994.1 | 70, 216/994.1 | 70, 216/994.1 | 70, 174.3/374.4 |
| 1050 | exchange | 28, 561/1587.6 | 28, 560.6/1514.1 | 28, 62.1/89.8 | 28, 62.1/89.8 |
| 1050 | place | 24, 55.6/92.4 | 34, 65.1/1249.2 | 34, 60.2/153.3 | 34, 60.2/143.5 |
| 1050 | withdraw | 31, 83.2/137.1 | 31, 83.2/137.1 | 31, 83.2/137.1 | 31, 83.2/136.3 |
| 1050 | hold | 3, 1370/1437.4 | 3, 34.3/105.8 | 3, 34.3/105.8 | 3, 34.3/105.8 |
| 1050 | irrigate | 4, 88.7/122.7 | 4, 88.7/122.7 | 4, 88.7/122.7 | 4, 88.7/122.7 |
| 1050 | apply | 3, 108.2/152.3 | 3, 108.2/152.3 | 3, 108.2/152.3 | — |
| 1050 | activate | 1, 116.7/116.7 | 1, 116.7/116.7 | 1, 116.7/116.7 | 1, 116.7/116.7 |
| 1050 | deactivate | 1, 131.1/131.1 | 1, 131.1/131.1 | 1, 131.1/131.1 | 1, 131.1/131.1 |
| 1050 | grasp | 2, 46.8/72.9 | 2, 46.8/72.9 | 2, 46.8/72.9 | 2, 46.8/72.9 |
| 1050 | all | 299, 100.3/994.1 | 309, 100.9/984.6 | 309, 81.7/374.4 | 306, 78.6/240.1 |

**Long tasks by phase.** Count / maximum ms by task start in the
programme, including Pause and Reset outside the active timer.
Same load and swap as the confirmation table. The earlier clean runs used load 2.48 → 3.49, swap 1385 MiB
and load 2.81 → 2.82, swap 1385 → 1337 MiB.

| Phase | 1440 | 1050 |
| --- | ---: | ---: |
| Idle, exchange, fluid, probe, pause | 0 each | 0 each |
| Cut | 2 / 67 | 35 / 68 |
| Hold | 0 | 1 / 63 |
| Hold-cut | 3 / 103 | 11 / 61 |
| Bipolar | 1 / 75 | 1 / 82 |
| Reset | 3 / 115 | 2 / 82 |
| Between phases | 0 | 1 / 54 |
| Active total | 6 / 103 | 49 / 82 |
| Programme total | 9 / 115 | 51 / 82 |

The clean runs had 48 / 982 and 33 / 955 during cuts. The time
limit of 50 ms in cuts still fails at both sizes. The 100 ms
programme limit fails at 1440. The harness also spends time after
the programme collecting and serializing results. Those tasks are
outside both totals.

Neither worst 10 s FPS window contained a long task. The 1440
window at 240 s ran 39.9 ticks/s and completed 258 frames. At 1050
the window at 190 s ran 40.1 ticks/s and completed 250. Median /
p95 frame start spacing was 37.7 / 58.9 and 37.2 / 62.0 ms.
Submission took 4.0 / 5.5 and 4.2 / 5.2 ms. Fence observation took
another 32.1 / 50.3 and 33.0 / 58.4 ms, including the wait for
polling. These are not GPU timings. Viewer installs occupied 5527
and 5665 ms by start in these windows. Nested cavity updates used
2190 and 2042 ms, wet floor and liquid 1143 and 1852 ms, accepted
surfaces 1581 and 1166 ms. The next targets are incremental cavity
and liquid updates for unchanged spatial regions. Removing the
second-long stalls by itself did not meet the worst-window gate.

**Delivery to the first drawn removal.** All matched cuts, median /
p95 ms. Old rows are the 420 s clean runs. Use only within-clock spans
for attribution. Clock offset makes raw IPC and pipe legs unreliable
in isolation. The worker, installation and fence spans overlap.

| Width and load / swap MiB | Cuts | Physical effect | Publication (prior credit) | Worker | Install | Decoder apply to frame | Installed to frame | Input to removal |
| --- | ---: | --- | --- | --- | --- | --- | --- | --- |
| 1440 old 2.48 → 3.49 / 1385 | 66 | 0/837.7 | 16.6/79.8 (14/76.7) | 28.3/89.1 | 23.1/48.6 | 55.1/111.5 | 0.3/1.7 | 231.4/1093.3 |
| 1440 A8 2.28 → 6.17 / 1168 → 3777 | 64 | 0/883.9 | 11.6/59.1 (4.9/57.4) | 18.6/62.1 | 19.8/37.6 | 48.1/90.5 | 0.4/6.3 | 247.2/980.3 |
| 1050 old 2.81 → 2.82 / 1385 → 1337 | 45 | 0/834.3 | 21.2/133.7 (17.8/128.8) | 32.9/58.9 | 22.5/45.4 | 59/93 | 0.3/1.1 | 241.2/911.8 |
| 1050 A8 4.14 → 3.04 / 3364 → 3951 | 70 | 0/860.8 | 16.5/90.7 (14.1/87.6) | 22.5/67.7 | 23.8/46.2 | 50.3/95.7 | 0.3/1.7 | 216/994.1 |

Joining to applied wall records by episode and field revision yielded
63 and 69 cuts. Time before send was 0.6/1 and 0.5/1.4 ms. The
residual between send and receipt after worker compute was 1/18.1
and 1.5/23.4 ms, including queueing and transfer. From receipt
to frame start was 21.1/33.6 and 22.3/38.7 ms. Publication after
credit was 3.1/13.2 and 2.8/5.4 ms over all cuts. Keep one credit
on install. The smaller session still has a worse worker tail, and
the comparison cannot isolate the changes from machine pressure.

The 1440 memory PASS depends on the late fall in resident pages
as swap grew. For seconds 30–240 of that same run, renderer slope
was +56.63 and main +29.45 MiB/min. Main used heap grew 0.01 and
external fell 2.91. At 1050 the full main used heap slope was +0.19,
external −0.01, ArrayBuffers zero at both sizes. These results do
not clear the earlier memory failure.

**Regression checks.** The three desktop test commands passed 459
main, 1093 renderer and 825 viewer tests, no skips. Load 2.26 → 9.74,
swap 1168 MiB. Used the package's Node commands directly because pnpm
was absent from PATH. TypeScript and the production Vite build passed
(load 9.74 → 9.74, same swap). The physics episode and world suites
passed all 54 (load 9.74 → 5.40, same swap). These are correctness
checks under load, with no timing claim.

The same hidden 1440 × 900 Python-engine Sandbox at accepted revision
641, paused in Operate, showed zero RGB differences across 712 × 778
field pixels, maximum channel difference zero. Both original field
PNGs have SHA-256
`a721e2f2eef01aca5582c30bb8a87c0befc4a0a2200be2ba47d1acdb82fd4f79`.
Before load 1.68 → 3.27, swap 1216 MiB, after 2.53 → 2.43, swap
1168 MiB. The harness paused at a requested tick and waited for
the committed view before capture. Other offsets also matched pixels
but differed by one or more accepted revisions.

**Native replay.** A separate hidden 1440 × 900 run with a,b,e,f,g,
75 s requested, ran 87.1 s and stopped cleanly at 3581 ticks.
Load 3.67 → 7.57, swap 5282 → 6176 MiB. The return was 5.8 mm
from A and step g failed. No timings from this run qualify. The
summary's recording flag describes the harness recorder, which was
off. The engine wrote its own native recording under
`RESECTIONLAB_NATIVE_RECORD_DIR`. Replaying it through
`scripts/native_tick_trace.py --replay` with the captured extension
(load 3.99 → 4.50, swap 5840 → 5824 MiB) matched the original
digest exactly, without rebaseline or differing or extra sections.

`sha256:af5ac44427deb3d8df9c795d10431c80d974407d64e22028ef34e236d25dbf3e`

Local summaries, run scripts and SHA-256 manifests are in
`testcases/outputs/sandbox-20261214/a8/`. The owner's drive holds
the verified runs, profiles, renderer source maps, original recording,
captured extension and replay in `qc/sandbox-20261214/a8/` relative
to the marked data root. Each manifest uses paths relative to that
folder.

The archive check covered 157 files in 24 manifests, including
a restore sample from each. After checking the copies again and
removing the local duplicates, the A8 evidence directories grew
by 916.75 MiB on the drive and 2.14 MiB locally (allocated space,
excluding Git and shared build products). Verification environment
load 3.54 → 9.64, swap 1065 → 1057 MiB.

##### Changed native blocks and pose updates (A9, December 18)

The hidden 120 s diagnostics use a,b,e,f,g to cut, irrigate and revisit
without the loaded retractor. Recording off, seed 20261203. Each triple
gives the worst fixed ten-second window, second worst and first 120 s
combined. At 1440 before the change the second window tied with the
one at 100 s. Times are indicative. Load is the one-minute average,
swap is used MiB, both at programme start → end. Before and after use
the same isolated native tree from 6539d35e, with only A9 grid packing
added after. Both builds passed the binary and source receipt checks.
This excludes concurrent solver edits. No stale override. The initial
launch that selected Python was discarded.

The [worker and viewer](../desktop/src/viewer/README.md)
keep the existing draws and retain crossings, clip decisions, mask
texels and film probes inside them. Count **rebuilt / changed** at
the worker output, including rows it could reuse internally but still
sent. The final four rows give the raw counts for vertices and
triangles. Transfer sizes are decimal kB per applied band.

| Diagnostic | 1440 before | 1440 after | 1050 before | 1050 after |
| --- | ---: | ---: | ---: | ---: |
| Load / swap | 2.52 → 6.66 / 1129 → 1121 | 3.71 → 3.57 / 969 → 969 | 3.82 → 2.96 / 1097 → 1097 | 3.91 → 3.17 / 969 → 969 |
| Window start s | 110, 50, all | 110, 100, all | 110, 100, all | 110, 100, all |
| Fenced fps | 27.5, 34.9, 44.77 | 31.8, 32.2, 44.94 | 33.1, 34.5, 47.67 | 33.4, 35.2, 47.2 |
| Draws, median | 277, 223, 227 | 266, 256, 229 | 267, 259, 211 | 244, 227, 204 |
| Script ms/frame | 33.06, 24.93, 16.87 | 28.48, 27.64, 16.39 | 26.91, 25.4, 15.81 | 26.92, 24.87, 15.34 |
| Of which React stacks | 11.44, 10.9, 7.6 | 10.56, 12.03, 5.86 | 11.03, 11.34, 7.26 | 6.88, 8.93, 4.68 |
| Three needsUpdate, self | 2.70, 2.29, 2.20 | 2.79, 2.68, 2.23 | 2.43, 2.32, 1.79 | 2.71, 2.65, 1.98 |
| Wet floor cell, self | 1.55, 0.70, 0.47 | 0.88, 0.97, 0.34 | 1.15, 1.13, 0.49 | 1.02, 1.00, 0.38 |
| sampleRest, self | 1.44, 0.91, 0.55 | 0.95, 0.82, 0.54 | 0.96, 1.04, 0.55 | 0.88, 0.77, 0.52 |
| React commits/s | 42.3, 47.5, 80.98 | 46.2, 45.4, 59.37 | 43.4, 44.8, 84.17 | 34.4, 43.5, 56.15 |
| App renders/s | 28.5, 30.6, 66.06 | 33.4, 29.1, 32.35 | 32.8, 28.3, 68.69 | 20.3, 26.2, 23.11 |
| Anatomy renders/s | 26.8, 29.4, 44.53 | 0.1, 0.0, 0.02 | 32.5, 27.7, 46.43 | 0.0, 0.0, 0.01 |
| Controls renders/s | 31.0, 31.7, 48.54 | 36.9, 32.1, 30.48 | 33.9, 30.7, 50.04 | 22.3, 28.1, 24.1 |
| Viewer install p95 ms | 36.7, 30.2, 25.6 | 30.2, 31.4, 24.6 | 30.3, 30.7, 23.4 | 33, 29.9, 24 |
| Surface ray p95 ms | 13.6, 10.2, 12.1 | 12.7, 12.7, 12 | 12.7, 12.1, 11.7 | 12.8, 12.1, 12 |
| Liquid derivation p95 ms | 2.6, 2.6, 2.7 | 0.5, 0.6, 0.5 | 1.7, 1.7, 2.5 | 0.4, 0.5, 0.4 |
| Surface and floor p95 ms | 8.2, 4.8, 7.7 | 7.2, 8.4, 7 | 8, 7.7, 7.3 | 8.1, 8.4, 7.6 |
| Matched liquid revisions | 101, 117, 1138 | 240, 230, 1975 | 223, 232, 1854 | 148, 183, 1372 |
| Derivation on these p95 ms | 2.6, 2.7, 2.8 | 0.5, 0.6, 0.5 | 1.7, 1.7, 2.6 | 0.4, 1.3, 0.5 |
| Surface and floor on these p95 ms | 8.3, 5.2, 8 | 7.2, 8.4, 7.5 | 8, 7.7, 7.5 | 8.7, 8.6, 8.1 |
| Paired total p95 ms | 10.8, 6.0, 10.5 | 7.5, 8.9, 8.0 | 9.8, 9.8, 9.2 | 9.2, 9.2, 8.6 |
| GPU shadow median ms | 1.69, 1.47, 0.98 | 1.65, 1.62, 1.02 | 1.69, 1.67, 0.98 | 1.73, 1.62, 1.0 |
| GPU interior median ms | 11.0, 9.44, 9.39 | 11.23, 11.02, 9.42 | 11.54, 10.85, 7.13 | 9.04, 8.24, 7.0 |
| GPU rim median ms | 4.83, 4.24, 4.22 | 4.89, 4.74, 4.14 | 5.09, 4.73, 3.12 | 4.2, 3.47, 3.05 |
| GPU patch median ms | 2.89, 2.83, 2.62 | 2.86, 2.97, 2.64 | 2.51, 2.47, 1.9 | 2.01, 1.99, 1.81 |
| GPU pia median ms | 4.78, 4.91, 4.7 | 4.77, 4.99, 4.71 | 4.05, 4.29, 3.12 | 3.1, 3.1, 3.03 |
| GPU post median ms | 7.5, 6.24, 6.37 | 7.7, 10.87, 6.35 | 6.89, 10.38, 5.47 | 6.31, 7.98, 4.56 |
| GPU other median ms | 22.1, 19.45, 13.84 | 22.4, 22.04, 14.94 | 19.46, 19.37, 12.85 | 18.75, 17.87, 11.64 |
| Applied bands | 99, 84, 483 | 94, 71, 494 | 84, 59, 498 | 64, 63, 499 |
| Transfer p95 kB | 1104.0, 1095.1, 1356.9 | 1147.2, 1727.2, 1419.4 | 1255.7, 1392.5, 1326.4 | 1343.8, 1418.9, 1334.3 |
| Worker total p95 ms | 20.5, 40.8, 41.3 | 29.6, 37.1, 34.7 | 37.1, 54.4, 42.2 | 43.1, 42.2, 36.4 |
| Worker wall p95 ms | 8.8, 9.5, 14 | 6.2, 10.9, 10.8 | 9.2, 21.8, 16.8 | 10.9, 12.0, 13.0 |
| Worker pia p95 ms | 0, 11.9, 7.8 | 4.1, 7.1, 6.8 | 5.4, 13.9, 10.5 | 14.9, 6.8, 9 |
| Worker weld p95 ms | 0, 3.8, 3.8 | 2.8, 5.3, 3.8 | 4.2, 5.7, 3.9 | 5.5, 5.1, 3.6 |
| Worker tissue p95 ms | 6.6, 5.2, 7.1 | 2.2, 4.0, 3.3 | 7.4, 8.1, 7.4 | 3.0, 3.4, 3.3 |
| Interior vertices | 2.06×, 2.26×, 2.05× | 2.4×, 1.94×, 2.07× | 2.59×, 1.71×, 2.08× | 2.09×, 1.87×, 2.0× |
| Interior triangles | 1.95×, 2.13×, 1.96× | 2.22×, 1.85×, 1.97× | 2.42×, 1.65×, 1.98× | 1.96×, 1.8×, 1.9× |
| Rim vertices | 54.13×, 8.84×, 6.67× | 12.93×, 9.27×, 7.01× | 18.48×, 8.24×, 7.4× | 16.15×, 9.02×, 7.1× |
| Rim triangles | 33.75×, 7.65×, 5.73× | 11.72×, 7.83×, 6.04× | 15.82×, 7.3×, 6.37× | 15.52×, 8.42×, 6.07× |
| 120 s interior V | 1457542/711699 | 1472415/710632 | 1465553/702940 | 1562765/782574 |
| 120 s interior T | 2553471/1305298 | 2576044/1308140 | 2571537/1300301 | 2740346/1445953 |
| 120 s rim V | 500511/75080 | 551711/78704 | 610315/82469 | 586093/82493 |
| 120 s rim T | 557113/97204 | 610428/101033 | 687126/107895 | 619318/102040 |

A vertex changes when its rest position and normal pair was absent
from the previous piece. A triangle changes when its ordered triple
of those pairs was absent. A deleted primitive has no new buffer row.
Counts include the weld and exclude the separate indexed sheet.
Comparing output rows adds work outside the worker timer. Script time
is sampled CPU per fenced frame excluding idle and program samples.
React stacks include calls into the viewer. Self times are exclusive.
As in A3, rotate an asynchronous elapsed query over draw groups on
alternate frames. GPU timings overlap and include scheduling. Do
not add them. The ordinary runs omit all three diagnostics.

**Residual work.** Neither attempt got output near 1×. Fewer edge
and tissue samples helped the build, but a changed tile still sends
its packed rows. When openings join, stitching still walks complete
ordered loops. Changing attribute length allocates new buffers. The
next option is to assign stable slots to lattice edges and separate
loop spans with bounded index edits across a shared border. Test
growth and shrinkage against the same recorded inputs. Extra draw
calls alone are expensive given the measured per-frame program checks.

The first liquid pass retained cell slabs, mask domains and wet probes.
It reduced level derivation to 0.4 ms p95 at both widths but surface
and floor rose to 9.6 and 8 ms (load 3.80 → 4.26 and 3.37 → 2.48,
swap 969 MiB). A second pass cached repeated cell reads by exact id.
The table shows the mixed result across all displayed field updates.
The matched rows isolate revisions with a changed fluid or species
record and both timers, paired by episode and revision. The paired
total sums just those two costs within each revision. A moved wall
can invalidate probes without changing any fluid cells.
Shared seam colours and gravity extrema still span blocks. A change of
mask extent rebuilds the domain. Next measure a reverse map from cells
to wet faces with separate seam dependencies.

The mounted renderer can accept an ordered motion update directly
when the displayed controls are unchanged. Counts include other
subscribers, changed controls, queued units, topology, fluid and
clock updates. Anatomy almost disappeared from the profile. The
whole run used less scripting per frame at both widths, but App and
controls still rendered often in the slowest cuts. The motion path
uses the same display ticket and installation credit. Image settings
and passes are unchanged.

**Crossing and seam check.** The new native walker retains edge
intersections within the existing 8³ fine-cube draws. In a changed
opening, re-clip only source triangles whose interpolation stencil
can reach a changed sample. The full ordered loop still participates
in stitching, and changing a connected region’s bounds discards its
local edge table. The [border test](../desktop/src/viewer/nativeRim.test.mjs)
compares the bits on both sides, matching by source edge independently
of the measured positions, during growth and shrinkage.

The three-cavity capture supplied 223 native worker inputs. At each
state, install tombstones and replacements, order by tile id with the
rim first, hash the typed arrays including the source patch, tissue,
depth, ownership and interpolation weights, then hash the 223 hex
digests in order. Original incremental, original fresh rebuild from
the complete row ledger, and the first A9 variant agreed at every state,
combined SHA-256
`0ee1866467e93fbbf2b1aef2ef739259ff0525b49a5beff762f212bcb9f0b8c4`.
This offline Node check excludes initialisation and hashing from
timing. Original p50/p95 9.34/22.09 ms (load 2.28 → 2.28, swap
1065 MiB), fresh 52.36/87.36 (2.49 → 2.26, 1065), first edge cache
9.54/21.36 (2.28 → 2.26, 1065). The second pass combined adjacent
dirty runs and loaded all five tissue classes from one block per
probe corner. It matched the same digest at 8.09/18.45 ms (load
2.39 → 2.39, swap 985 MiB). These isolated numbers do not measure the
app's worker or any delivery gate.

**Native publication.** The grid packs each 64-byte sample row
directly on little-endian machines. The publisher merges monotone
upserts once, recording changed row indices against weak references
to both predecessor arrays. An encoder with a different base
compares full snapshots. No wire or credit change. See [sparse wall
records](episode-stream-contract.md#1-material-wall-field-record) and the
[direct and skipped-base test](../tests/test_surgical_state_stream.py).

Re-encode the 223 captured inputs after sheet projection, including
the initial FULL. One-minute load 1.72 → 1.72, swap 969 → 969 MiB.
Across the following 222 edits, p95 merge and comparison fell from
0.331 to 0.126 ms and wall encode from 0.938 to 0.018 ms. Paired
total fell from 1.251 to 0.143 ms. In an offline check withholding
every third send to exercise older bases, total p95 was 1.229 → 1.008 ms.
Both checks reproduced the original sequence of wire bytes and
equality decisions. This isolates the wall portion of publication.
Waiting for earlier units to install is measured separately below.

**Still comparisons.** I opened the RGB field images under
`testcases/outputs/sandbox-20261214/a9/runs/<run>/stills/<name>-field-<size>.png`.
At width W, compare `refcWa` with `postcW` for the three CUSA strokes
and `prehW` with `posthW` for the intact-head setup (the head cuts
fixture with D2 irrigant). Compare `prepy` with `postpy` for the
Python Sandbox. Size is `1440x900` or `1050x720`. Each cell gives
accepted revision before → after, differing field pixels and maximum
absolute channel difference (0–255), then one-minute load before →
after. Swap before was 1089 MiB except the 1440 head setup at 1097.
Swap after was 969 MiB throughout. No image alignment or masking.

| Name | 1440 × 900 (553,936 pixels) | 1050 × 720 (286,442 pixels) |
| --- | --- | --- |
| deep, CUSA in place | 804 → 806, 5274 / 172, 3.46 → 3.83 | 806 → 803, 760 / 173, 3.51 → 3.80 |
| inspect, withdrawn above | 1252 → 1263, 10 / 1, 3.85 → 3.61 | 1251 → 1248, 47 / 28, 3.41 → 3.58 |
| profile, withdrawn at 24° | 1403 → 1405, 43 / 1, 3.54 → 3.40 | 1399 → 1395, 47 / 11, 3.22 → 3.29 |
| burr | 300 → 302, 2 / 4, 3.67 → 2.99 | 301 → 301, 0 / 0, 2.84 → 2.98 |
| kerf | 443 → 444, 0 / 0, 3.67 → 2.75 | 440 → 440, 0 / 0, 2.85 → 2.98 |
| pool | 576 → 577, 0 / 0, 3.45 → 2.69 | 569 → 569, 0 / 0, 2.85 → 2.82 |
| python640 | 641 → 641, 0 / 0, 2.19 → 2.79 | — |

The two adjoining excavations and separate round cut, dark rim,
exposed floor, kerf edge and pool reflection looked continuous.
The oblique angle keeps the skull out of the line of sight. The
live trajectories did **not** produce identical screenshots. Both
in-place peaks land on the clock. The central 80% in each dimension
still differed at 834 and 503 pixels, respectively, with maxima
75 and 61. There were small differences along the cut with the
instrument withdrawn too. Separate live goals reached different
ticks. Use the identical-input differential above for mesh equality.

**Cut delivery.** First physical cuts matched to frames, the same A8
stage definitions. The probes include diagnostic overhead. Cut and
programme rows use ordinary hidden runs. Each statistic is a separate
quantile. The worker here includes the handoff. The build in the
first table times just the worker function across applied bands.

| Cuts, p95 ms | n | Load / swap | Publication | Prior credit | After credit | Encode | Decode | Worker | Install | Decoder to frame | Install to frame | Submit | Fence |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1440 probe before | 29 | 2.52 → 6.66 / 1129 → 1121 | 55.2 | 51.9 | 3.9 | 2.7 | 4.5 | 48.3 | 41.7 | 90.9 | 1.4 | 45.9 | 55.4 |
| 1440 probe after | 30 | 3.71 → 3.57 / 969 → 969 | 104.9 | 102.7 | 4 | 2.1 | 2.2 | 43.3 | 44.1 | 86.8 | 5.5 | 49.2 | 43.5 |
| 1050 probe before | 29 | 3.82 → 2.96 / 1097 → 1097 | 82.1 | 79.1 | 4.1 | 2.1 | 4.3 | 58.4 | 37.1 | 97 | 1.2 | 41.5 | 41.4 |
| 1050 probe after | 29 | 3.91 → 3.17 / 969 → 969 | 67.5 | 63 | 4.4 | 2 | 2.2 | 43.2 | 40.7 | 88.8 | 1 | 40.3 | 39.3 |
| 1440 cut | 29 | 3.57 → 3.16 / 969 → 969 | 57.5 | 54.4 | 4.5 | 2 | 3.6 | 48 | 41.8 | 74.6 | 1.7 | 46.1 | 55.7 |
| 1050 cut | 29 | 3.83 → 3.11 / 969 → 969 | 92.3 | 89 | 4.2 | 2.3 | 2.1 | 67.9 | 39.4 | 87.8 | 1.8 | 44.8 | 38.3 |
| 1440 programme | 66 | 2.81 → 2.94 / 969 → 961 | 69.2 | 65.7 | 4.8 | 2.3 | 2.4 | 52.4 | 43.4 | 83 | 1.4 | 53.6 | 43.2 |
| 1050 programme | 71 | 3.35 → 2.71 / 961 → 961 | 67 | 62.6 | 4.4 | 2.1 | 2.4 | 52.7 | 36.2 | 79.3 | 1.4 | 39.9 | 42.1 |

**FAIL** for worker under 20 ms and decoder to frame under 33 ms.
Encode medians for the instrumented cuts dropped from 1.2 to 0.3 ms
at both sizes, but full publication did not consistently shorten.
The tail is predominantly the wait for prior install credit. A8's
programme values for publication / worker / decoder to frame were
59.1 / 62.1 / 90.5 ms at 1440 (load 2.28 → 6.17, swap 1168 → 3777)
and 90.7 / 67.7 / 95.7 ms at 1050 (4.14 → 3.04, 3364 → 3951).
These are different trajectories and machine conditions. Avoid
interpreting cross-process clock offsets as transit times. For
example, the 1050 programme reported median IPC −30.6 ms and pipe
31.1 ms. The next place to reduce the credit wait is installation,
including the repeated surface ray and film work on moving geometry.
Keep ordered installation and the exact credit boundary.

**Recording-off gates.** In order, two 120 s cutting subsets and two
480 s complete programmes. Every episode ran native with hidden
windows, no recording, seed 20261203. The launcher waited for load
below four and serialised work through the developer job lock. The
harness called all four quiet. Treat the comparisons as indicative.
Only the programmes cover a complete cycle. NM is NOT MEASURED.
Accounting is total / applied / cancelled / refused / no effect by law /
outside / unexplained / lost. Superseded was zero. Memory is the
harness slope after excluding 30 s. Keep short-run failures but the
measured spans there are too short to qualify. Long tasks give
count / maximum ms. Active uses the harness intervals, wall includes
the entire elapsed session and phases can overlap. All four Electron
logs include a late `research:ping` after sidecar shutdown, also
seen before A9. No load assertion or programme error was reported.

| Gate | cut1440 | cut1050 | full1440 | full1050 |
| --- | --- | --- | --- | --- |
| Load / swap | 3.57 → 3.16 / 969 → 969 | 3.83 → 3.11 / 969 → 969 | 2.81 → 2.94 / 969 → 961 | 3.35 → 2.71 / 961 → 961 |
| Programme, seconds | NM 120.1 | NM 120.1 | PASS 482.3 | PASS 481.9 |
| Simulation ticks/s, all / worst | FAIL 39.99 / 39.46 | FAIL 39.99 / 38.8 | FAIL 40 / 38.37 | FAIL 40 / 39.41 |
| Owed p95 / max / slope per min | NM 13 / 77 / -1.14 | NM 3 / 37 / -0.47 | PASS 0 / 14 / 0.01 | PASS 0 / 26 / -0.01 |
| Fenced fps, all / worst | FAIL 42.58 / 29.5 | FAIL 40.35 / 27.5 | FAIL 43.09 / 26.4 | FAIL 42.46 / 27.1 |
| Worst start s, phase, long tasks | 110, cut, 0 | 110, cut, 3 | 410, cut, 2 | 170, cut, 7 |
| A3 tip, p50 / p95 / max ms | FAIL 91.4 / 527.2 / 1190.2 | FAIL 105.1 / 756.2 / 1245.6 | FAIL 89.9 / 905.9 / 1815.7 | FAIL 95.1 / 928.3 / 3565.9 |
| A4 field, p50 / p95 / max ms | FAIL 90.9 / 527.2 / 1190.2 | FAIL 108.5 / 753.8 / 1245.6 | FAIL 87.5 / 703.8 / 1762.3 | FAIL 95.7 / 898.2 / 2128.2 |
| A7 field or card, p50 / p95 / max ms | FAIL 76.5 / 501.1 / 1190.2 | FAIL 86.6 / 753.8 / 1245.6 | FAIL 81.4 / 585.4 / 1605.1 | FAIL 82.7 / 598.7 / 1641.5 |
| A8 engine response, p50 / p95 / max ms | FAIL 71.1 / 262.5 / 326.2 | FAIL 82.1 / 248.6 / 321.6 | FAIL 76 / 242.7 / 395.7 | FAIL 77.4 / 253 / 1641.5 |
| A8 accounting | FAIL 110 / 89 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 112 / 90 / 21 / 0 / 0 / 0 / 1 / 0 | FAIL 393 / 313 / 68 / 2 / 3 / 0 / 7 / 0 | FAIL 372 / 293 / 65 / 3 / 3 / 0 / 8 / 0 |
| A4 accounting | NM 110 / 90 / 20 / 0 / 0 / 0 / 0 / 0 | FAIL 112 / 90 / 21 / 0 / 0 / 0 / 1 / 0 | FAIL 393 / 317 / 68 / 2 / 3 / 0 / 3 / 0 | FAIL 372 / 297 / 65 / 3 / 3 / 0 / 4 / 0 |
| A7 accounting | NM 110 / 90 / 20 / 0 / 0 / 0 / 0 / 0 | FAIL 112 / 90 / 21 / 0 / 0 / 0 / 1 / 0 | FAIL 393 / 317 / 68 / 2 / 3 / 0 / 3 / 0 | FAIL 372 / 297 / 65 / 3 / 3 / 0 / 4 / 0 |
| A3 accounting | NM 110 / 90 / 20 / 0 / 0 / 0 / 0 / 0 | FAIL 112 / 87 / 21 / 0 / 0 / 3 / 1 / 0 | FAIL 393 / 303 / 68 / 2 / 3 / 11 / 6 / 0 | FAIL 372 / 285 / 65 / 3 / 3 / 10 / 6 / 0 |
| Original stale | FAIL 430 / 5245 | FAIL 381 / 4972 | FAIL 1737 / 20572 | FAIL 1573 / 20268 |
| Wall older / compared | 0 / 5204 | 0 / 4935 | 0 / 20437 | 0 / 20010 |
| Memory span s | 90.05 | 90.09 | 452.22 | 451.95 |
| Renderer / GPU / main / sidecar MiB/min | FAIL 254.03 / 6.4 / 54.93 / -149.32 | FAIL 261.5 / 7.34 / 58.64 / 31.56 | FAIL 127.67 / 0.07 / 26.46 / -18.77 | FAIL 88.25 / 0.82 / 16.23 / 2.04 |
| Removal / hold / liquid / further cut | PASS / NM / PASS / PASS | PASS / NM / PASS / PASS | PASS / PASS / PASS / PASS | PASS / PASS / PASS / PASS |
| Reset | NM | NM | PASS | PASS |
| Long tasks, active | 2/57 | 5/52 | 19/80 | 13/76 |
| Long tasks, idle | 0 | 0 | 0 | 0 |
| Long tasks, cut | 2/57 | 5/52 | 18/69 | 12/67 |
| Long tasks, exchange | 0 | 0 | 0 | 0 |
| Long tasks, fluid | 0 | 0 | 0 | 0 |
| Long tasks, probe | 0 | 0 | 0 | 0 |
| Long tasks, wall | 2/57 | 5/52 | 21/80 | 15/76 |
| Long tasks, hold | — | — | 0 | 0 |
| Long tasks, hold-cut | — | — | 0 | 0 |
| Long tasks, bipolar | — | — | 1/80 | 1/76 |
| Long tasks, pause | — | — | 0 | 0 |
| Long tasks, reset | — | — | 0 | 0 |

The minimum in each short run was a cut with no view probe. Those
windows had 40.03 and 40.12 ticks/s and 0 and 154 ms of long tasks.
The programme minima both included view probes, with 40.09 and
39.94 ticks/s and 123 and 376 ms of long tasks. The adjacent windows
without probes at 400 and 160 s still fell to 27.9 and 29.2 fps.
Neither bursts nor a slow physics clock explain the entire shortfall.
The profiles show repeated picking, wet surfaces, worker traffic
and draw submission even when most of the wall is unchanged.
The original stale measure still fails. The independent wall
comparison found no older wall on a comparable frame. The renderer
and main process exceeded the memory slope limit in both programmes.
Separate retained caches from successive reset allocations before
attributing the growth.

All steps succeeded at least once. Both programmes left and returned,
retained the hold and passed all three resets. Seconds to running
were 0.8 / 0.6 / 0.8 and 0.9 / 0.6 / 0.8. Two attempts at D per size
were blocked by the left retractor, and one F stroke at 1440 timed
out. At 1050 the engine accepted left release 6298 at 180.86 s
(hidden mesh, no credited response), then exchange 6317. After
placement and motion without another grip, release 6463 at 186.05 s
was refused with `NOT_HOLDING`. No such refusal at 1440. Both runs
also refused a grasp and extraction. Three hidden releases at each
size plus four and five applications account for the A8 unexplained
inputs. No change to hold logic. Neither programme covers the
ten-minute mixed-operation gate.

**Checks and replay.** The desktop suites passed 459 Electron, 1094
renderer and 829 viewer tests, plus typecheck and production build
(load 2.79 → 8.64, swap 969 MiB). The Python episode, world, grid
and state stream suites passed 101 tests (8.71 → 3.76, 969 MiB).
A separate 1440 run with a,b,e and native recording enabled ran
60.1 s (2.85 → 2.62, 961 → 953). The session summary's unrecorded
flag refers to the desktop recorder. The sidecar's native recording
matched the episode id and all 2506 ticks. Unpaced replay with
`scripts/native_tick_trace.py --replay` matched every section and
the original digest (2.57 → 2.89, 953 MiB)
`sha256:4ef8b314e141bffb516037eb78a0f86efed8909b9d2e0524d41e9c55a3b9e1fb`.

The local evidence directory `testcases/outputs/sandbox-20261214/a9/`
grew by 43.13 MiB, including summaries, stills, manifests and restore
instructions. On the marked owner volume, `qc/sandbox-20261214/a9/`
grew by 842.75 MiB. Verified all 32 archive entries by SHA-256 and
compared a restored file from each before removing local duplicates.
Net evidence growth 885.88 MiB in allocated space. No recording,
binary, trace or still in Git.

##### Sixteen milliseconds of scripting per frame (A10, December 18)

**Where the time goes.** A9's two slow *cutting* windows include worker
installs and simultaneous field changes. Isolate the terms on the same
prepared start, 1440 × 900, hidden Electron, recording off, same A9
native build (binary SHA-256 `1eb09198964140a911e72d986d413d9616fb77096947e6581a05d9026f654748`,
separate source receipt to isolate concurrent solver development, no
stale override). All timings here are indicative. Tables give one-minute
load at start and end and swap used in MiB. Each column is a separate
app launch, 60 s CDP CPU profile at 800 µs sampling divided by actual
completed fences. Script includes GC and work outside render, excludes
idle and program samples. Self ranks are exclusive, frame ranks inclusive
from VolumeRenderer.render, in ms per completed frame. Parent and child
times overlap. Names include source-map line numbers, viewer = VolumeRenderer,
source = operativeSourceScene, motion = acceptedSurfaceMotion, cortex =
nativeCorticalMotion, episode = surgical-episode, Three and core = Three.js
module and core. A minified or anonymous function retains its mapped line.

The second sample in each launch disables just the live-session and
live-render harness anatomy listeners for 15 s. Their frame counter stayed
at zero while a separate sampler continued counting fences. This is a
diagnostic only. The ordinary gate keeps **all** listeners. An isolated 10 s
sample rotates WebGL elapsed queries by draw group on alternate frames.
GPU values are medians in ms of sums within a sampled group, including
scheduling and pipeline waits. Different groups sample different frames,
and on this driver the intervals include overlapping pipeline time.
They cannot be added to infer frame time. Other includes instruments,
source anatomy and vessel passes. Zero means a measured zero, dash
means no result. The draw probe wrapper in CPU stacks forwards calls to
Three without issuing these queries. Last, a 3 s call-count sample
instruments selected functions. Each table's load and swap cover these
adjacent samples too.

Idle left both hands at rest. Free motion swept the right CUSA ±1 mm
at 1.2 mm/s after retracting 3 mm. Contact moved the switched-off
CUSA 5 mm along its shaft and held it, the other hand parked. Every
submitted contact frame reported contact. Only pia and deformation
changed, with the same 600 removed cells throughout. A preliminary
continuous steer that also changed removal was excluded.

| Idle | Before | After |
| --- | --- | --- |
| Load / swap MiB | 2.39 → 2.18 / 945 | 3.74 → 2.06 / 1528 → 1496 |
| Fences / fps | 3029 / 50.48 | 3082 / 51.36 |
| Script / frame callback ms | 6.09 / 3.08 | 4.08 / 2.28 |
| Observers / script with observers off | 0.24 / 6.41 | 0.18 / 4.78 |
| Draws median / objects / meshes | 388 / 1218 / 1152 | 388 / 1218 / 1152 |
| Submitted / contact / distinct positions | 3029 / 0 / 1 | 3082 / 0 / 1 |
| Units / pia / deformation / wall | 2402 / 0 / 0 / 0 | 2401 / 0 / 0 / 0 |
| GPU shadow / pia / patch / rim / wall / post / other | 1.19 / 4.66 / 0.00 / 0.00 / — / 10.15 / 24.50 | 1.23 / 4.74 / 0.00 / 0.00 / — / 10.26 / 24.01 |
| Call count frames / field update / source summary | 126 / 120 / 246 | 132 / 120 / 252 |
| Self 1 | Three:1759:needsUpdate 0.454 | Three:1759:needsUpdate 0.413 |
| Self 2 | postMessage 0.424 | postMessage 0.205 |
| Self 3 | Three:17233:renderBufferDirect 0.359 | Three:17233:Yb.renderBufferDirect 0.173 |
| Self 4 | source:4399:appearance 0.264 | setTimeout 0.154 |
| Self 5 | clientWaitSync 0.237 | tick 0.140 |
| Self 6 | viewer:2323:applySourceAppearance 0.203 | clientWaitSync 0.135 |
| Self 7 | checkVisibility 0.134 | viewer:3899:anon 0.125 |
| Self 8 | viewer:3867:anon 0.133 | core:12972:traverse 0.119 |
| Self 9 | Three:15043:refreshMaterialUniforms 0.128 | Three:1623:setup 0.119 |
| Self 10 | Three:18407:setProgram 0.126 | checkVisibility 0.095 |
| Self 11 | Three:1623:setup 0.125 | bindVertexArray 0.088 |
| Self 12 | materialBoundarySurface.ts:2058:materialBoundaryOf 0.120 | source:4639:anon 0.071 |
| Self 13 | setTimeout 0.114 | anon 0.066 |
| Self 14 | core:12972:traverse 0.114 | Three:5064:arraysEqual 0.058 |
| Self 15 | viewer:4172:U 0.095 | Three:9569:renderObject 0.058 |
| Self 16 | source:4584:anon 0.093 | viewer:4204:U 0.058 |
| Self 17 | Three:6123:upload 0.092 | Three:18407:setProgram 0.056 |
| Self 18 | bindVertexArray 0.081 | core:25925:intersectsObject 0.056 |
| Self 19 | sourcePickingBvh.ts:225:probe 0.080 | Three:17897:projectObject 0.055 |
| Self 20 | materialBoundarySurface.ts:44:tP 0.076 | sourcePickingBvh.ts:244:probe 0.050 |
| Frame 1 | viewer:3974:render 3.082 | viewer:4006:render 2.284 |
| Frame 2 | Three:17674:render 2.355 | Three:17674:Yb.render 1.653 |
| Frame 3 | microscopeOptics.ts:137:render 2.242 | microscopeOptics.ts:137:render 1.470 |
| Frame 4 | vesselSlabContext.ts:96:renderAnatomyScene 2.224 | vesselSlabContext.ts:96:renderAnatomyScene 1.456 |
| Frame 5 | draw probe wrapper 2.013 | draw probe wrapper 1.335 |
| Frame 6 | Three:17233:renderBufferDirect 1.983 | Three:17233:Yb.renderBufferDirect 1.307 |
| Frame 7 | Three:18015:renderScene 1.873 | Three:18015:renderScene 1.144 |
| Frame 8 | Three:18165:renderObjects 1.866 | Three:18165:renderObjects 1.140 |
| Frame 9 | Three:18192:renderObject 1.853 | Three:18192:renderObject 1.129 |
| Frame 10 | Three:18407:setProgram 0.860 | Three:1623:setup 0.642 |

| Free motion | Before | After |
| --- | --- | --- |
| Load / swap MiB | 2.18 → 1.95 / 945 | 2.06 → 0.95 / 1496 → 1472 |
| Fences / fps | 3024 / 50.40 | 3076 / 51.26 |
| Script / frame callback ms | 6.35 / 3.12 | 4.49 / 2.45 |
| Observers / script with observers off | 0.24 / 6.62 | 0.19 / 4.96 |
| Draws median / objects / meshes | 408 / 1218 / 1152 | 408 / 1218 / 1152 |
| Submitted / contact / distinct positions | 3024 / 0 / 134 | 3076 / 0 / 134 |
| Units / pia / deformation / wall | 2401 / 0 / 0 / 0 | 2401 / 0 / 0 / 0 |
| GPU shadow / pia / patch / rim / wall / post / other | 1.19 / 4.61 / 0.00 / 0.00 / — / 10.02 / 24.55 | 1.19 / 4.63 / 0.00 / 0.00 / — / 10.22 / 25.59 |
| Call count frames / field update / source summary | 129 / 121 / 250 | 130 / 121 / 251 |
| Self 1 | Three:1759:needsUpdate 0.447 | Three:1759:needsUpdate 0.385 |
| Self 2 | postMessage 0.412 | viewer:3899:anon 0.210 |
| Self 3 | Three:17233:renderBufferDirect 0.346 | postMessage 0.209 |
| Self 4 | clientWaitSync 0.230 | Three:17233:Yb.renderBufferDirect 0.191 |
| Self 5 | source:4399:appearance 0.223 | core:12972:traverse 0.168 |
| Self 6 | materialBoundarySurface.ts:2058:materialBoundaryOf 0.178 | setTimeout 0.161 |
| Self 7 | checkVisibility 0.133 | tick 0.122 |
| Self 8 | sourcePickingBvh.ts:225:probe 0.125 | clientWaitSync 0.120 |
| Self 9 | Three:18407:setProgram 0.124 | checkVisibility 0.104 |
| Self 10 | Three:15043:refreshMaterialUniforms 0.123 | Three:1623:setup 0.103 |
| Self 11 | Three:1623:setup 0.122 | anon 0.084 |
| Self 12 | setTimeout 0.119 | sourcePickingBvh.ts:244:probe 0.081 |
| Self 13 | viewer:2323:applySourceAppearance 0.113 | source:4639:anon 0.068 |
| Self 14 | materialBoundarySurface.ts:44:tP 0.108 | Three:18407:setProgram 0.067 |
| Self 15 | viewer:3867:anon 0.102 | core:25925:intersectsObject 0.065 |
| Self 16 | core:12972:traverse 0.100 | bindVertexArray 0.060 |
| Self 17 | Three:6123:upload 0.095 | Three:17897:projectObject 0.060 |
| Self 18 | viewer:4172:U 0.095 | Three:5064:arraysEqual 0.058 |
| Self 19 | anon 0.094 | Three:6123:upload 0.054 |
| Self 20 | source:4584:anon 0.086 | Three:9569:renderObject 0.054 |
| Frame 1 | viewer:3974:render 3.119 | viewer:4006:render 2.452 |
| Frame 2 | Three:17674:render 2.430 | Three:17674:Yb.render 1.707 |
| Frame 3 | microscopeOptics.ts:137:render 2.346 | microscopeOptics.ts:137:render 1.633 |
| Frame 4 | vesselSlabContext.ts:96:renderAnatomyScene 2.317 | vesselSlabContext.ts:96:renderAnatomyScene 1.625 |
| Frame 5 | draw probe wrapper 2.090 | draw probe wrapper 1.389 |
| Frame 6 | Three:17233:renderBufferDirect 2.063 | Three:17233:Yb.renderBufferDirect 1.365 |
| Frame 7 | Three:18015:renderScene 2.035 | Three:18015:renderScene 1.311 |
| Frame 8 | Three:18165:renderObjects 2.029 | Three:18165:renderObjects 1.304 |
| Frame 9 | Three:18192:renderObject 2.014 | Three:18192:renderObject 1.297 |
| Frame 10 | Three:18407:setProgram 0.973 | Three:1623:setup 0.574 |

| Contact | Before | After |
| --- | --- | --- |
| Load / swap MiB | 3.91 → 3.25 / 945 | 1.03 → 2.21 / 1472 |
| Fences / fps | 2623 / 43.71 | 2853 / 47.55 |
| Script / frame callback ms | 13.62 / 3.31 | 9.59 / 2.62 |
| Observers / script with observers off | 0.10 / 13.99 | 0.08 / 10.28 |
| Draws median / objects / meshes | 514 / 1228 / 1162 | 514 / 1228 / 1162 |
| Submitted / contact / distinct positions | 2623 / 2623 / 2391 | 2853 / 2853 / 2338 |
| Units / pia / deformation / wall | 2401 / 2401 / 2401 / 0 | 2401 / 2401 / 2401 / 0 |
| GPU shadow / pia / patch / rim / wall / post / other | 1.79 / 4.73 / 1.97 / 9.12 / 18.48 / 10.17 / 30.22 | 1.79 / 4.82 / 2.18 / 8.87 / 17.98 / 10.28 / 29.20 |
| Call count frames / field update / source summary | 119 / 119 / 238 | 123 / 120 / 243 |
| Self 1 | motion:216:sampleRest 2.298 | motion:279:sampleRest 1.437 |
| Self 2 | sourcePickingBvh.ts:195:probeBounds 0.663 | Three:1759:needsUpdate 0.719 |
| Self 3 | motion:74:constructor 0.644 | episode:1169:episodeViewFields 0.515 |
| Self 4 | Three:1759:needsUpdate 0.589 | motion:410:applyAcceptedSurfaceMotion 0.497 |
| Self 5 | episode:1169:episodeViewFields 0.548 | cortex:175:sample 0.280 |
| Self 6 | motion:345:applyAcceptedSurfaceMotion 0.534 | cortex:137:update 0.229 |
| Self 7 | incrementalVertexUpdate.ts:56:applyMovedVertices 0.372 | cortex:230:protect 0.227 |
| Self 8 | Three:17233:renderBufferDirect 0.344 | Three:17233:Yb.renderBufferDirect 0.188 |
| Self 9 | cortex:175:sample 0.292 | incrementalVertexUpdate.ts:60:applyMovedVertices 0.182 |
| Self 10 | cortex:137:update 0.257 | (garbage collector) 0.176 |
| Self 11 | cortex:230:protect 0.253 | source:3461:poseMaterialBand 0.155 |
| Self 12 | source:4399:appearance 0.248 | motion:87:SJ 0.150 |
| Self 13 | cortex:279:sheet 0.228 | Three:17897:projectObject 0.136 |
| Self 14 | (garbage collector) 0.213 | viewer:2393:updateAcceptedSurfaces 0.136 |
| Self 15 | viewer:2323:applySourceAppearance 0.203 | Three:1623:setup 0.122 |
| Self 16 | source:3415:poseMaterialBand 0.179 | core:25925:intersectsObject 0.119 |
| Self 17 | postMessage 0.172 | postMessage 0.116 |
| Self 18 | Three:1623:setup 0.170 | nativeWorld.ts:283:at 0.106 |
| Self 19 | viewer:2370:updateAcceptedSurfaces 0.145 | source:4639:anon 0.097 |
| Self 20 | Three:17897:projectObject 0.142 | setTimeout 0.093 |
| Frame 1 | viewer:3974:render 3.309 | viewer:4006:render 2.618 |
| Frame 2 | Three:17674:render 2.976 | Three:17674:Yb.render 2.281 |
| Frame 3 | microscopeOptics.ts:137:render 2.417 | draw probe wrapper 1.711 |
| Frame 4 | vesselSlabContext.ts:96:renderAnatomyScene 2.394 | Three:17233:Yb.renderBufferDirect 1.677 |
| Frame 5 | draw probe wrapper 2.324 | microscopeOptics.ts:137:render 1.605 |
| Frame 6 | Three:17233:renderBufferDirect 2.279 | vesselSlabContext.ts:96:renderAnatomyScene 1.573 |
| Frame 7 | Three:18015:renderScene 1.999 | Three:18015:renderScene 1.381 |
| Frame 8 | Three:18165:renderObjects 1.996 | Three:18165:renderObjects 1.376 |
| Frame 9 | Three:18192:renderObject 1.989 | Three:18192:renderObject 1.368 |
| Frame 10 | Three:18407:setProgram 0.963 | Three:1623:setup 0.968 |

Before A10 the frame callback used about half of idle scripting. The count interval
found shadow-camera fitting, surgical animation, fading, section cap,
vessel-depth setup, camera readback, vessel evidence, allocation census
and a scene matrix walk once per frame in all three states. A second
source summary ran per install. Field optics updated once per unit,
including idle. The liquid floor itself was lazy. The tool depth cue
already runs off the render callback every 140 ms, but contact still
spent 1.09 ms per completed frame in the ray, 0.66 refitting bounds.
Pose-only units ran source appearance on every install (inclusive
0.58 / 0.42 ms per idle / moving frame). Three's needsUpdate checks
the attributes bound to a program on each draw. No layout routine
made the top twenty, and disabling harness listeners did not reproduce
a drop in script time. The timings above are from the corresponding
load and swap rows. Only 174 objects had matrixAutoUpdate in each
state. The pressure run acquired ten initial wall tiles, then no new
wall revisions.

In the final build, scripting time fell by 33%, 29% and 30%.
**FAIL** at 4.08 / 4.49 / 9.59 ms against 4 / 4 / 8. Of that,
2.28 / 2.45 / 2.62 ms was in the frame callback. All 2401 contact
units in the measured interval still updated the sheet and deformation.
The pressure install p95 fell from 8.5 to 5.9 ms. The rest stencil
still took 1.44 ms self per completed frame. The listeners-off samples
were slower in every state. Listener cost alone cannot explain the gap.
The final counts still show animation, fading, section cap, vessel
depth, camera readback, vessel evidence, allocation census and a
matrix walk every frame. Lamp fit is entered each frame but can
return on equal inputs. Fixed roots leave 172 objects on automatic
matrices. Frame and per-unit summaries and optical admission remain,
including the measurements required by the harness. Reusing the
expensive parts preserves current pose, optics and meter timestamps.
Numbers here use the before and after environments above.

The same native unit stream played through the pre-A9 desktop
(a6b02fc6) and A9 (1eb4bc04). Both had 1,264 objects, 1,198 meshes,
46 wall tiles and 974 vessel pieces at each stop. The grouped draws
below use renderer.info at capture, including the shadow pass. A9
changed what a tile retains, without multiplying the number of
scene objects. Counting scene nodes alone overstates the drawing
cost because the field of view culls most vessels.

| Build and window | Load / swap MiB | Deep, revision 655 | Inspect, revision 979 | Profile, revision 979 |
| --- | --- | ---: | ---: | ---: |
| Before A9, 1440 | 3.70 → 3.22 / 945 → 937 | 217 | 189 | 222 |
| A9, 1440 | 2.32 → 1.96 / 945 | 217 | 189 | 222 |
| Before A9, 1050 | 3.22 → 3.05 / 937 | 212 | 185 | 215 |
| A9, 1050 | 2.12 → 2.33 / 945 | 212 | 185 | 215 |

**Two passes on steady work.** The first makes source appearance,
visibility, owner binding, camera fit, level uniforms and sheet ray
bounds follow changes to their inputs. Fixed roots stop forcing a
world-matrix multiply down the source tree. Native sheet normals
still sum triangles in face order. The depth cue and cursor use
the same accelerated ray path. The existing 140 ms cue interval,
motion-triggered probes and all draw passes remain. The first
native fence poll is at 10 ms, then retries as before. Only a
successful WebGL poll completes a frame.

The second shares identical vessel materials without changing per-path
visibility or picking. It precomputes interpolation weights when the
same active displacement cells recur, with exact id and shape checks.
Every draw still visits visible geometry and sets per-object transforms.
See the [invalidation rules](../desktop/src/viewer/README.md).
Same steady runs as above. Script is ms per completed frame, viewer
install and native probe are p95 ms per call.

| Pass | State | Load / swap MiB | Script | Frame callback | Viewer install | Probe | Draws | Materials |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| pre | idle | 2.39 → 2.18 / 945 | 6.09 | 3.08 | 1.4 | 2.4 | 388 | 1091 |
| pre | free | 2.18 → 1.95 / 945 | 6.35 | 3.12 | 1.3 | 2.6 | 408 | 1091 |
| pre | press | 3.91 → 3.25 / 945 | 13.62 | 3.31 | 8.5 | 7.2 | 514 | 1091 |
| first | idle | 2.24 → 2.04 / 937 | 4.66 | 2.82 | 0.5 | 1.9 | 388 | 1091 |
| first | free | 2.04 → 1.72 / 937 | 5.06 | 3.03 | 0.5 | 1.8 | 408 | 1091 |
| first | press | 1.72 → 2.11 / 937 | 10.39 | 3.26 | 5.9 | 3.2 | 514 | 1091 |
| second | idle | 2.89 → 2.14 / 897 | 4.07 | 2.26 | 0.5 | 2.1 | 388 | 123 |
| second | free | 2.14 → 1.45 / 897 | 4.37 | 2.33 | 0.4 | 1.9 | 408 | 123 |
| second | press | 1.45 → 1.94 / 897 | 16.48 | 2.87 | 12.6 | 3.1 | 514 | 123 |

The 4 / 4 / 8 ms targets remain **FAIL** after two attempts.
Pressure regressed on the second attempt. The bound-weight sampler
alone took 7.52 ms self per frame, compared with 1.52 ms for the
first pass's sampler. The checked-in combination keeps shared
materials and the first pass's much smaller table of corner
**addresses** only.
A different approach would be to drive accepted surface motion from
a resident field rather than resample every affected vertex on the CPU.
Batching vessel draws would also need a depth-order comparison.

Focused viewer tests and type check passed for both experiments
(71 tests, 2.27 → 2.24 / 937, then 103, 2.45 → 2.89 / 897).

**Stable rim slots and local welds.** The [worker and reader](../desktop/src/viewer/README.md)
use separate slot tables for vertex payloads and ordered triangles.
A region can split, merge or change numbering without resending its
other edge payloads. A greedy weld can now resume at an unmodified
bridge. Previous decisions are reusable only while both candidate
edges and both current endpoints match exactly. Globally constrained
walks and forced tails are still solved as a whole.

Replayed A9's frozen 223 requests (initial build then 222 updates),
comparing each reconstructed result to an independent fresh build.
The SHA-256 covers canonical rim and tile arrays, ordered by key,
including tissue, depth, hidden faces and patch columns. All 223
hashes match individually. SHA-256 of their concatenated hex strings
is `0ee1866467e93fbbf2b1aef2ef739259ff0525b49a5beff762f212bcb9f0b8c4`.
The cross-block seam test and transfer, contraction, clearing and
retained-view tests passed with 151 focused tests and type check
(load 2.04 → 2.13, swap 889 MiB).

| Worker core, excluding initial build | Load / swap MiB | p50 / p95 ms | Rim vertex writes / changed | Ordered triangle writes / changed | Bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| Before | 2.72 → 2.66 / 937 | 8.35 / 18.90 | 93673 / 26285 (3.56×) | 101177 / 34505 (2.93×) | 11868040 |
| Slots | 2.13 → 2.04 / 889 | 8.41 / 19.19 | 26285 / 26285 (1.00×) | 34505 / 34505 (1.00×) | 5647680 |

As in A9, changed means absent from the previous set of
position-and-normal tuples, or ordered triples of those tuples.
Bytes cover the vertex, node and triangle columns and both order
vectors, excluding unchanged protocol overhead, hidden and patch
columns. The slots run reused 15,687 steps in partial strips and
expanded the result on the reader in 0.61 ms p95 at the same load.
This is an output and transfer saving. The worker still visits the
candidate region to pair loops and compare rows. The reader still
materializes all 93,673 vertices to keep held results immutable. The
offline worker stayed just under 20 ms p95 without getting faster.
The earlier 7× figure was from particular live windows.

**Live cost of rim slots.** Two recording-off 120 s diagnostics used
a,b,e,f,g with CDP sampling and an extra worker-side reader for the
A9 change counter. Timing of the worker core excludes that counter,
delivery includes it. The ratio compares actual payload writes against
new tuples. Candidate tuples are listed separately. The two extra
writes at 1050 reflect the stricter word comparison. Times are
indicative. The ordinary uninstrumented runs are the gate.

| Run | Load / swap MiB | Candidate rim vertices | Vertex writes / changed | Triangle writes / changed | Core p95 ms | Worst fenced 10 s / start | Script ms/frame there |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| 1440 | 2.52 → 2.50 / 889 | 555020 | 81783 / 81783 | 105255 / 105255 | 36.1 | 28.9 fps / 110 s | 30.05 |
| 1050 | 2.57 → 2.99 / 889 | 597467 | 83858 / 83856 | 109626 / 109626 | 35.3 | 34.0 fps / 100 s | 25.67 |

In those two windows the largest exclusive costs were Three's VAO
attribute checks (2.82 / 2.77 ms per frame), accepted rest sampling
(1.77 / 1.04), cortical motion sampling (1.37 / 1.16) and wet-floor
cell queries (1.28 / 1.38). Native ray p95 was 11.1 / 11.2 ms per
query, install p95 36.5 / 30.0 ms. Live worker p95 **FAIL**.
An option is to keep even the candidate rows in independent tile
storage, so a change to the vote pairing loops need only revisit
changed positions and frontier edges. The ordered digest would still
have to match after re-indexing.

**Install credit.** Repeated the A6 comparison at 1440 × 900,
steps a–e, 76 s requested, recording off. Values are p50/p95 ms.
Both tables share the indicated loads and swap. The first groups
publication to credit arrival by the sent unit's payload. Band
includes a wall change or applied band build. Pose includes empty
fields and units with only deformation, sheet or rigid-body fields.
Worker is build time for applied bands. The last column times receipt
to the publisher's next mailbox drain. The second table uses A4's
winning command for each applied input. For a window of width w,
blocked time ends at credit for send i−w, clamped to zero if that
credit arrived before the effect tick ended. The normal summarizer's
immediately preceding send measures this only at width one.

| Run | Load / swap MiB | Sends/s | All | Band | Pose or deformation | Other | Worker | Ack to retirement |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| credit1 | 2.9 → 3.69 / 889 → 889 | 37.0 | 11.7/35.7 | 28.1/88.2 | 6.6/15.7 | 13.9/20.2 | 6.3/27.6 | 11.3/24.5 |
| credit2 | 3.34 → 3.89 / 889 → 889 | 37.6 | 12.5/70.3 | 47.7/127.2 | 8.0/25.4 | 14.8/28.0 | 6.6/27 | 11.5/24.0 |
| credit3 | 3.78 → 3.42 / 889 → 889 | 37.9 | 12.1/102.6 | 71.2/164.3 | 7.7/38.3 | 13.8/36.5 | 7/26.4 | 12.0/23.8 |

| Run | Prior band / pose / other | Publication | Blocked | Later field | First visible cut | Move | A8 p95 | Stale | Older wall |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| credit1 | 9 / 6 / 4 | 7.8/55.4 | 4.9/53.1 | 0.0/56.3 | 175.2/974.7 | 54.5/101.4 | 217.8 | 288 of 3784 | 0 of 3773 |
| credit2 | 10 / 5 / 3 | 1.9/88.3 | 0/86.1 | 250.2/2231.5 | 476.1/2473 | 60.2/88.1 | 222.5 | 591 of 3716 | 0 of 3710 |
| credit3 | 9 / 7 / 2 | 2.1/78.1 | 0/74.2 | 268.0/3007.4 | 513.8/3130.9 | 58.5/87.8 | 311 | 690 of 3739 | 0 of 3729 |

**Keep one credit at install.** At width one the nine cuts following
a band spent 33.5/53.1 ms blocked. All six cuts following a pose or
deformation unit spent zero. At widths two and three the corresponding
pose p95s were 0.3 and 0 ms. Early acknowledgement of deformation
cannot remove the observed tail. Greater concurrency increased the
wait for a settled field and the original stale count. Every wall
comparison still passes. The base remains the previous ordered send,
and the viewer still acknowledges only after installing that revision.
These runs include a loaded hold, with different strokes and different
delays to the first removal. They do not establish a causal difference
between individual input latencies.

**Memory by component.** Refit A9's ordinary programme samples with
the same first 30 s excluded. At load 2.81 → 2.94 / swap 969 → 961
and 3.35 → 2.71 / 961, respectively, main grew +26.46 / +16.23
MiB/min. Main JS used slopes rounded to 0.00 / 0.00 and external
−0.46 / +0.23. Renderer grew +127.67 / +88.25, JS used +13.44 /
+7.33, backing +18.33 / +17.52, known draw storage −3.54 / −3.40
and retained field buffers −0.01 / −0.21. Neither the retained
worker rows nor a growing main JS heap accounts for this difference.

Bounded native worker depth and exterior query caches by current
tile count plus halo. Empty tiles already dropped crossing, stencil,
tissue and draw storage. The last freed wall and patch now also
return any grown displacement texture to its sheet allocation.
Live slots stay put. Large contractions trim spare wet coat draw
buffers, pooled triangles, vertices and seam storage. The dry ledger
can release the resident coat. [Lifetime tests](../desktop/src/viewer/README.md)
include an empty bound rim and a shrinking coat. 153 tests and type
check passed at 2.22 → 2.44 / 881. The same 223 digest comparison
passed, worker 19.43 ms p95 at 2.15 → 2.22 / 881.

Repeated the M1/M2 memory-infra probe before and after those bounds.
Hidden 1440 × 900, recording off, 180 s a,b,e,f,g, no forced
collection or teardown, zero captures or readbacks. Eight detailed
samples every 20 s after warm-up, seconds 40–180. Start → end MiB,
least-squares MiB/min, except the named final counts, sizes and
the independent gate fit from all 5 s samples. The private and
resident counters cover different pages. Categories overlap.
These are separate live strokes. In the repeat, the last return
step encountered an obstruction after two successful cycles.
An intervening run went from 2.41 / 881 to 8.80 / 2809, peaked
above load 25 during unrelated activity and missed its return.
Its 5 s slopes were +137.24 / +14.76 / −54.19 / +1.83 for renderer /
main / GPU / sidecar. It is kept separately as mem2.

| Component | Before | After |
| --- | ---: | ---: |
| Load / swap MiB | 1.96 → 2.53 / 881 → 881 | 3.26 → 3.2 / 1568.62 → 1528.62 |
| Renderer working set | 2238.4 → 2284.7, -3.99 | 2349.9 → 2851.9, +199.84 |
| Renderer private | 1913.6 → 1963.4, +37.20 | 1890.6 → 2027.0, +47.55 |
| Renderer traced private | 1893.6 → 1945.6, +29.81 | 1877.4 → 2025.3, +53.91 |
| Page JS committed | 298.3 → 305.1, +42.22 | 457.3 → 546.5, +68.50 |
| Page JS used | 175.4 → 200.4, +49.89 | 186.5 → 244.0, +36.76 |
| v8/main/heap/old_space | 190.0 → 194.2, +36.18 | 343.2 → 431.0, +68.20 |
| Page backing | 735.8 → 754.6, +19.96 | 734.9 → 760.3, -7.31 |
| blink_gc | 137.9 → 174.1, +14.43 | 132.5 → 170.1, +13.48 |
| blink_objects | 6.5 → 13.8, +16.70 | 31.7 → 57.3, +23.05 |
| v8/workers/heap | 63.6 → 24.7, -38.54 | 65.7 → 38.7, -25.33 |
| Band worker JS used | 18.8 → 20.7, +1.50 | 18.8 → 24.4, -4.74 |
| Band worker backing | 309.4 → 319.9, -3.96 | 308.7 → 325.1, +1.50 |
| partition_alloc/partitions/array_buffer | 1137.1 → 1177.8, +15.27 | 1134.4 → 1203.7, +3.13 |
| malloc | 138.0 → 121.2, +2.08 | 140.2 → 139.8, +5.03 |
| webgl | 263.8 → 268.1, +1.74 | 263.8 → 268.1, +1.80 |
| Compositor | 32.3 → 29.0, -0.26 | 32.0 → 30.6, -0.70 |
| Renderer GPU allocator | 38.2 → 38.2, -0.00 | 38.2 → 38.2, +0.86 |
| Main working set | 362.3 → 472.7, +40.96 | 361.3 → 482.2, +41.81 |
| Main traced private | 88.0 → 64.5, -11.05 | 82.4 → 63.9, -13.24 |
| Main JS used | 9.7 → 8.6, -0.54 | 9.0 → 9.1, -1.42 |
| Main external | 14.0 → 2.7, -5.80 | 12.9 → 9.0, -7.60 |
| Tiles / vertices / rim vertices | 140 / 36530 / 4220 | 141 / 37073 / 3625 |
| Atlas bindings / MiB | 141 / 18.53 | 142 / 18.53 |
| Tissue tiles / MiB | 141 / 1.81 | 142 / 1.86 |
| GL buffers in use, MiB | 15.91 | 15.87 |
| Removed samples / ticks | 14543 / 7287 | 14430 / 7335 |
| 5 s fit, renderer / main / GPU / sidecar | 24.08 / 44.15 / -32.68 / -48.22 | 221.68 / 46.17 / 7.72 / 22.62 |

The repeat ended with 141 live interior tiles and 141 crossing
tables, 1166 depth nodes and 1119 exterior samples. The atlas grew
once to 18.53 MiB in both runs. Active tissue columns took under
2 MiB. The renderer's page old space and Blink grew while the workers'
combined heap fell. Main working set rose in both runs even though
its private footprint fell. In vmmap from 60 to 180 s, main tag
253 resident pages increased 237.1 → 295.1 and 152.3 → 192.3 MiB,
while dirty pages decreased 63.6 → 35.1 and 44.9 → 37.8 MiB. Tag
255 residency rose 37.2 → 43.2 and 121.6 → 157.7 MiB. These broad
allocator tags do not identify a single owning object. The bounds
address retention on contraction. They did not cure the working-set
gate. A next comparison could measure the renderer's live allocations
by call site and age between identical warmed resets, isolating the
IPC and harness allocations from the geometry.

**Recording-off confirmation.** The first three runs are 120 s
subsets a,b,e,f,g. The last two are 480 s programmes. Width 1440
means 1440 × 900 and 1050 means 1050 × 720. Native, hidden, seed
20261203, same pinned build as the profiles. All five met the
harness's quiet-machine check. These are single live runs on a
shared machine. Timings are indicative. NM means NOT MEASURED.
The frame meter requires a complete programme. Accounting is total /
applied / cancelled / refused / no effect by law / outside view /
unexplained / lost, with zero superseded. Long tasks are count /
maximum ms, active and by phase, and over the whole elapsed session
including excluded time. Short memory spans cannot qualify.

| Gate | cut1440 | cut1050 | repeatcut1050 | full1440 | full1050 |
| --- | --- | --- | --- | --- | --- |
| Load / swap | 3.39 → 4.42 / 1432.62 → 1424.62 | 3.97 → 2.98 / 1424.62 → 1392.62 | 2.91 → 3.17 / 1336.62 → 1289.12 | 2.96 → 3.34 / 1392.62 → 1344.62 | 3.28 → 3.09 / 1336.62 → 1336.62 |
| Programme, seconds | NM 120.0 | FAIL 125.2 | NM 120.8 | PASS 484.2 | PASS 480.1 |
| Simulation ticks/s, all / worst | FAIL 39.99 / 39.4 | FAIL 40 / 38.84 | FAIL 40 / 39.44 | FAIL 39.52 / 21.26 | FAIL 40 / 39.45 |
| Owed p95 / max / slope per min | NM 6 / 94 / -1.07 | NM 2 / 33 / -0.44 | FAIL 23 / 83 / 2.47 | PASS 1 / 274 / 0.71 | PASS 0 / 32 / -0.07 |
| Fenced fps, all / worst | NM 45.07 / 33.8 | NM 43.48 / 33.5 | FAIL 45.53 / 29.3 | FAIL 42.41 / 17.6 | FAIL 44.61 / 29.6 |
| Worst start s, phase, long tasks | 100, cut, 2 | 90, cut, 1 | 110, cut, 2 | 280, cut, 23 | 190, cut, 7 |
| A3 tip, p50 / p95 / max ms | FAIL 81.2 / 706.3 / 2302.8 | FAIL 88.7 / 832.5 / 1162 | FAIL 78.4 / 530.9 / 1224.7 | FAIL 90.9 / 907.7 / 2314.5 | FAIL 83.1 / 1048.2 / 4179.6 |
| A4 field, p50 / p95 / max ms | FAIL 81.2 / 706.3 / 2302.8 | FAIL 86.5 / 633.3 / 1162 | FAIL 78.4 / 530.9 / 1224.7 | FAIL 90.4 / 907.7 / 1806.7 | FAIL 83.6 / 1359.7 / 2217.1 |
| A7 field or card, p50 / p95 / max ms | FAIL 78.7 / 706.3 / 2302.8 | FAIL 73.5 / 513.9 / 1162 | FAIL 76.2 / 530.9 / 1224.7 | FAIL 78.9 / 524.7 / 1223.8 | FAIL 75.9 / 667.8 / 1483.5 |
| A8 engine response, p50 / p95 / max ms | FAIL 64.2 / 217.6 / 325.2 | FAIL 68.4 / 209.2 / 320.6 | FAIL 62.3 / 240.8 / 330.2 | FAIL 72.8 / 215.9 / 872.7 | FAIL 68.7 / 240.6 / 1483.5 |
| A8 accounting | FAIL 107 / 86 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 125 / 101 / 23 / 0 / 0 / 0 / 1 / 0 | FAIL 107 / 86 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 394 / 309 / 70 / 3 / 2 / 0 / 10 / 0 | FAIL 386 / 305 / 68 / 1 / 1 / 0 / 11 / 0 |
| A4 accounting | NM 107 / 87 / 20 / 0 / 0 / 0 / 0 / 0 | NM 125 / 102 / 23 / 0 / 0 / 0 / 0 / 0 | FAIL 107 / 86 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 394 / 315 / 70 / 3 / 2 / 0 / 4 / 0 | FAIL 386 / 308 / 68 / 1 / 1 / 0 / 8 / 0 |
| A7 accounting | NM 107 / 87 / 20 / 0 / 0 / 0 / 0 / 0 | NM 125 / 102 / 23 / 0 / 0 / 0 / 0 / 0 | FAIL 107 / 86 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 394 / 315 / 70 / 3 / 2 / 0 / 4 / 0 | FAIL 386 / 308 / 68 / 1 / 1 / 0 / 8 / 0 |
| A3 accounting | NM 107 / 87 / 20 / 0 / 0 / 0 / 0 / 0 | NM 125 / 99 / 23 / 0 / 0 / 3 / 0 / 0 | FAIL 107 / 86 / 20 / 0 / 0 / 0 / 1 / 0 | FAIL 394 / 305 / 70 / 3 / 2 / 9 / 5 / 0 | FAIL 386 / 291 / 68 / 1 / 1 / 11 / 14 / 0 |
| Original stale | FAIL 432 / 5530 | FAIL 319 / 5569 | FAIL 460 / 5617 | FAIL 1812 / 20323 | FAIL 1487 / 21226 |
| Wall older / compared | 0 / 5506 | 0 / 5530 | 0 / 5588 | 0 / 20156 | 0 / 21046 |
| Memory span s | 90.02 | 95.19 | 90.73 | 454.21 | 450.09 |
| Renderer / GPU / main / sidecar MiB/min | FAIL 252.54 / 4.47 / 64.71 / -48.13 | FAIL 177.65 / 4.18 / 69.26 / 34.22 | FAIL 229.97 / 5.15 / 70.95 / -56.34 | FAIL 116.38 / 0.13 / 29.97 / 1.99 | FAIL 82.53 / 0.37 / 33.54 / 4.87 |
| Removal / hold / liquid / further cut | PASS / NM / PASS / PASS | PASS / NM / PASS / NM | PASS / NM / PASS / PASS | PASS / PASS / PASS / PASS | PASS / PASS / PASS / PASS |
| Reset | NM | NM | NM | PASS | PASS |
| Long tasks, active | 3/58 | 1/50 | 2/53 | 67/145 | 32/76 |
| Long tasks, idle | 0 | 0 | 0 | 0 | 0 |
| Long tasks, cut | 3/58 | 1/50 | 2/53 | 65/145 | 30/62 |
| Long tasks, exchange | 0 | 0 | 0 | 0 | 0 |
| Long tasks, fluid | 0 | 0 | 0 | 0 | 0 |
| Long tasks, probe | 0 | 0 | 0 | 0 | 0 |
| Long tasks, wall | 3/58 | 1/50 | 2/53 | 71/145 | 37/95 |
| Long tasks, hold | — | — | — | 0 | 0 |
| Long tasks, hold-cut | — | — | — | 1/52 | 1/52 |
| Long tasks, bipolar | — | — | — | 1/79 | 1/76 |
| Long tasks, pause | — | — | — | 0 | 0 |
| Long tasks, reset | — | — | — | 0 | 0 |

The first two short runs stayed above 30 fps. Both minima included
a view probe. Neither programme minimum included one. In the first
small run a vessel blocked the cutter at step g in both cycles.
I repeated the same small run without changing code or controls.
Both returns then worked. That run missed the frame target at
29.3 fps in the last full window. Both small runs are retained.

Both complete programmes passed all steps and three resets in
aggregate. At 1440 a later stroke f timed out beside a hold, g
missed A by 3.3 mm, and on a later cycle the left retractor blocked
d. Removal grew from 20,321 to 49,616 sub-samples during the
stroke that timed out. No step failed at 1050. Neither programme trace contained
`NOT_HOLDING`. The refusals were two empty grips and one extraction
of attached tissue at 1440 and one such extraction at 1050. The
second hold command at 1050 (920) had no effect by law. Some
releases still lacked visible evidence. No control changes. Both
programmes, cut1440 and the short repeat logged a late `research:ping` after the
session report was written. Neither 480 s run qualifies ten minutes.

**Slowest windows.** Each row uses the corresponding load and swap
above. Times are ms. Bands are applied wall builds. Apply is just
the main-thread band work. Install is the whole viewer update,
including pose-only updates. Count starts in the 10 s wall interval
and include their entire duration. Count band completions in the
same interval. The last column counts all wall-time long tasks
starting there and how many overlapped an install. This includes
one excluded task at 290 s. Overlap does not assign all the task
time to the install.

| Run | s / step | fps | Ticks/s | Tick p95 | Bands | Worker p95 | Apply p95 | Installs | Install p95 | Total install ms | Long / overlapping install |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cut1440 | 100 f/g | 33.8 | 39.94 | 38.85 | 80 | 40.7 | 16.5 | 275 | 28.9 | 5691 | 2 / 2 |
| cut1050 | 90 f/g | 33.5 | 39.98 | 42.68 | 69 | 53.1 | 15.4 | 275 | 29.9 | 5317 | 1 / 1 |
| repeatcut1050 | 110 g | 29.3 | 40.01 | 72.9 | 151 | 26.7 | 14.4 | 244 | 37 | 5314 | 2 / 2 |
| full1440 | 280 f/g | 17.6 | 35.52 | 55.81 | 140 | 9.5 | 17.1 | 178 | 49 | 5677 | 23 / 23 |
| full1440 | 290 g/j | 19.87 | 21.26 | 154.33 | 40 | 152.5 | 119.6 | 57 | 129.4 | 4104 | 36 / 35 |
| full1440 | 240 c/d/e | 28.2 | 39.89 | 35.13 | 90 | 25.5 | 12.9 | 266 | 27.1 | 5650 | 0 / 0 |
| full1050 | 190 g/x | 29.6 | 40.05 | 67.92 | 95 | 28.5 | 24 | 240 | 37 | 6054 | 7 / 7 |
| full1050 | 140 b/d | 30.2 | 40.59 | 42.62 | 97 | 37.9 | 23.1 | 256 | 41.1 | 5727 | 5 / 5 |
| full1050 | 180 f/g | 31.9 | 39.95 | 53.07 | 66 | 38.8 | 26.3 | 260 | 39.8 | 5984 | 9 / 9 |

In the two slowest programme windows at each size, viewer installs
occupied more than half the window except at 290 s. At 280 s all
23 long tasks overlapped an install. The worker was relatively fast
in that window. The next window also had slow builds and physics
ticks, and owed ticks reached 274. At 1050 the slowest window
maintained the motion rate with seven long tasks, all overlapping
installs. Standalone pose costs do not explain these tails. The
install is the place to separate the accepted sheet, rays, film
and wall work on a replay of the large held stroke.

**Cut delivery.** A4 applied removals, p95 ms. The command path
intervals overlap. Their percentiles cannot be added. As in A9, separate
process clocks can shift apparent transit times. The smaller short
run had a median pipe interval of −25.9 ms. Publication through
credit uses the publisher clock and the decoder to frame interval
uses the renderer clock.

| Cuts, p95 ms | n | Load / swap | Publication | Prior credit | After credit | Encode | Decode | Worker | Install | Decoder to frame | Install to frame | Submit | Fence |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cut1440 | 30 | 3.39 → 4.42 / 1432.62 → 1424.62 | 37.7 | 33.6 | 4.2 | 2 | 2.4 | 41.7 | 38.5 | 66.5 | 1 | 42.4 | 59.9 |
| cut1050 | 25 | 3.97 → 2.98 / 1424.62 → 1392.62 | 89.7 | 85.9 | 22 | 2 | 2.1 | 55.1 | 33.7 | 84.3 | 1.7 | 3.9 | 39 |
| repeatcut1050 | 29 | 2.91 → 3.17 / 1336.62 → 1289.12 | 82.6 | 81.6 | 3.3 | 2.1 | 2.3 | 52.5 | 31.5 | 84.9 | 2.2 | 34.5 | 34.9 |
| full1440 | 71 | 2.96 → 3.34 / 1392.62 → 1344.62 | 82 | 78.3 | 4.3 | 2.2 | 3.5 | 56.6 | 41.2 | 83.3 | 1.5 | 46.7 | 44.7 |
| full1050 | 83 | 3.28 → 3.09 / 1336.62 → 1336.62 | 63.7 | 59 | 4.7 | 1.9 | 2.3 | 45.7 | 39.8 | 79.7 | 1.5 | 42.1 | 41.9 |

Across **all** applied bands the worker took 42.8 / 35.3 ms p95
in the programmes. Publication to acknowledgement p95 for all units
was 46.4 / 41.4 ms, for bands 105.6 / 97.9 and for pose or deformation
28.4 / 18.3. The 33 / 43 cuts following a band waited 93.7 / 75 ms
p95 for its credit. The 15 / 13 following pose or deformation
waited 4.4 / 0 ms p95. These use the full1440 / full1050 environments
in the delivery table. Keep ordered install credit. Both worker
and decoder to frame remain **FAIL**.

**Ordinary memory samples.** Same 30 s exclusion as the gate,
start → end in MiB and fitted slope in MiB/min. Geometry and
texture counts use objects. Components can overlap.

| MiB, slope/min | A9full1440 | A9full1050 | full1440 | full1050 |
| --- | ---: | ---: | ---: | ---: |
| Load / swap MiB | 2.81 → 2.94 / 969 → 961 | 3.35 → 2.71 / 961 → 961 | 2.96 → 3.34 / 1392.62 → 1344.62 | 3.28 → 3.09 / 1336.62 → 1336.62 |
| renderer | 2413.8 → 3152.2, +127.67 | 2426.3 → 3160.8, +88.25 | 2464.5 → 3406.9, +116.38 | 2475.1 → 3065.7, +82.53 |
| main | 293.6 → 529.2, +26.46 | 276.8 → 450.9, +16.23 | 276.2 → 579.7, +29.97 | 313.5 → 563.7, +33.54 |
| gpu | 424.2 → 420.7, +0.07 | 423.9 → 427.7, +0.82 | 424.8 → 428.3, +0.13 | 426.0 → 416.5, +0.37 |
| sidecar | 991.5 → 855.6, -18.77 | 805.9 → 829.8, +2.04 | 967.8 → 864.0, +1.99 | 804.9 → 843.7, +4.87 |
| Renderer totalSize | 492.7 → 559.6, +18.05 | 505.2 → 573.8, +4.78 | 520.4 → 726.0, +23.66 | 472.8 → 538.1, -0.73 |
| Renderer usedSize | 210.0 → 438.3, +13.44 | 263.7 → 494.3, +7.33 | 297.9 → 648.4, +20.85 | 330.0 → 330.3, +1.22 |
| Renderer backingStorageSize | 756.2 → 859.1, +18.33 | 786.0 → 1069.2, +17.52 | 813.6 → 1074.6, +20.69 | 800.7 → 817.6, +11.85 |
| Renderer embedderHeapUsedSize | 7.5 → 66.3, -0.49 | 13.7 → 44.8, +1.08 | 20.7 → 88.3, +1.13 | 29.5 → 49.9, +1.33 |
| Main heapTotal | 15.9 → 17.6, -0.13 | 17.6 → 13.2, +0.28 | 15.6 → 46.4, +2.01 | 12.4 → 19.6, -0.04 |
| Main heapUsed | 8.2 → 7.8, +0.00 | 9.3 → 8.1, +0.00 | 8.3 → 12.9, -0.06 | 8.4 → 9.5, -0.34 |
| Main external | 14.8 → 7.0, -0.46 | 25.7 → 14.5, +0.23 | 16.9 → 36.7, +1.66 | 22.0 → 26.1, -1.32 |
| geometryBytes | 285.7 → 253.6, -3.66 | 285.7 → 253.6, -3.49 | 285.9 → 255.0, -3.81 | 286.4 → 253.6, -4.29 |
| textureBytes | 35.5 → 35.5, -0.00 | 35.5 → 35.5, +0.00 | 35.5 → 35.5, -0.00 | 35.5 → 35.5, -0.00 |
| totalKnownBytes | 405.1 → 374.3, -3.54 | 378.1 → 347.1, -3.40 | 405.3 → 375.7, -3.55 | 379.3 → 346.5, -4.29 |
| geometries | 864.0 → 862.0, +1.73 | 857.0 → 864.0, -3.81 | 868.0 → 887.0, -4.29 | 880.0 → 856.0, -7.04 |
| textures | 41.0 → 44.0, +0.19 | 41.0 → 44.0, +0.27 | 41.0 → 45.0, +0.48 | 42.0 → 44.0, +0.18 |
| Field buffers | 3.7 → 4.3, -0.01 | 4.8 → 3.3, -0.21 | 4.8 → 4.5, -0.03 | 2.8 → 4.3, -0.11 |

Both renderer slopes were somewhat lower than A9 and both main
slopes higher. Draw storage fell in all four programmes. The
main process's JS and external allocations do not track its
resident increase. Neither comparison establishes a causal
working-set improvement. **FAIL** on both processes.

**Same-revision images.** The image-only fixture replays the actual
ordered unit bytes, rewriting just the episode id. It waits for each
install credit, then pauses at the requested revision. I checked
both the installed and drawn revisions and opened the pairs at
both sizes. No change was apparent in the shaft over the cavities,
the two overlapping cavities and the third separate cavity, their
side walls, the round burr opening, the narrow kerf or the faint
pooled liquid. The image check uses the A9 and final viewer bundles
`index-Cdm7emuX` and `index-BycRCY_C`. The latter includes the
storage changes in both comparisons. This fixture supplies no
performance measurements.

| Size and view group | Before, load / swap MiB | After | Before repeat | After repeat |
| --- | --- | --- | --- | --- |
| 1440 c | 2.32 → 1.96 / 945 | 3.93 → 2.59 / 1624 → 1608 | 2.43 → 2.63 / 1472 | 2.88 → 3.56 / 1464 |
| 1440 h | 1.96 → 2.12 / 945 | 2.59 → 2.55 / 1608 → 1592 | 2.63 → 2.40 / 1472 → 1464 | 3.56 → 3.18 / 1464 |
| 1050 c | 2.12 → 2.33 / 945 | 2.55 → 2.16 / 1592 → 1584 | 2.40 → 2.86 / 1464 | 3.18 → 2.86 / 1464 → 1456 |
| 1050 h | 2.33 → 2.02 / 945 | 2.16 → 2.00 / 1584 → 1576 | 2.86 → 2.87 / 1464 | 2.86 → 2.18 / 1456 |
| 1440 Python | 2.02 → 2.88 / 945 | 2.00 → 2.70 / 1576 | — | — |

Each entry below counts different pixels in the field crop, its
repeat, then the repeat's full WebGL canvas on a new draw before
compositing. Field crops are 712 × 778 and 479 × 598, canvases
1072 × 818 and 724 × 638. Within each pair the draw counts match.
The environment rows above apply by group and size.

| Group and still | Revision | 1440 × 900 | 1050 × 720 |
| --- | ---: | ---: | ---: |
| c deep | 655 | 1 / 0 / 0 | 0 / 1 / 0 |
| c inspect | 979 | 0 / 0 / 0 | 0 / 0 / 3 |
| c profile | 979 | 0 / 0 / 0 | 0 / 0 / 0 |
| h burr | 105 | 1 / 1 / 0 | 1 / 0 / 0 |
| h kerf | 105 | 1 / 1 / 0 | 1 / 1 / 0 |
| h pool | 105 | 2 / 1 / 0 | 0 / 0 / 0 |

The first field differences are all outside the central 80%,
at most four channel levels. Repeating **the same build** also
changed up to two field pixels by up to four levels. In the raw
canvas comparison, three pixels at (169,370), (171,372) and
(172,372) in the smaller inspect image changed by up to two levels.

To check those three pixels, I opened five additional redraws per
build at the same paused revision 979. A9 itself produced both
variants. Its first four redraws match all five A10 redraws exactly.
Its fifth matches the earlier A9 image exactly. Load / swap MiB
2.57 → 2.52 / 1337 before, 2.52 → 2.82 / 1337 after. No systematic
difference was visible. Strict bit identity across arbitrary draws
is unproven.

The files are under `a10/runs/{pre,post,dupold,dupnew}{c,h}{1440,1050}/stills/`,
named `{deep,inspect,profile,burr,kerf,pool}-field-{1440x900,1050x720}.png`.
Replace `field` with `canvas` for the raw repeat. The five additional
redraws are `cycle{old,new}c1050/stills/inspect-canvas-{0..4}-1050x720.png`.
I also opened the Python pairs. At revision 641
`{pre,post}py/stills/python640-field-1440x900.png` had zero changed
pixels. The other two Python crops matched but stopped at different
revisions and are excluded from this comparison.

**Replay and checks.** Separate 1440 × 900 recording, a,b,e,
60 s requested, one native episode, 3,125 ticks (load 2.86 → 2.51,
swap 1337 MiB). The unpaced four-worker replay on the same build
(2.51 → 2.85 / 1337) matched all sections and the recorded digest
`sha256:a42207db78d446a12d1fb2b9575d8b418e92e68c64cb6ce6ece07ce01d813bcf`.
No rebaseline. This checks the recorded short session only.

Desktop suites passed 459 Electron, 1,094 client and 838 viewer tests
(load 2.18 → 8.92 / swap 1457 → 1433 MiB). Type check and production
build passed (8.92 / 1433, chunk size warning). On the checkout's
native build, the episode, world, grid and state-stream Python tests
initially passed 100 of 101. The paced idle test read frame 120 then
stats 121 from the running thread. Load 8.92 → 3.22 / swap 1433 MiB,
using the next job's start sample for the end.
The unchanged suite passed all 101 on repeat (2.82 → 2.25 / 1337).

Evidence under `testcases/outputs/sandbox-20261214/a10/` includes
the summaries, stills, replay summary and restore instructions.
The larger inputs, traces, native build, recording and replay are
on the marked drive under `qc/sandbox-20261214/a10/evidence.tar`.
The original frozen band input remains in the A9 archive.
Verified the archive SHA-256 and restored all 810 payload files
against their original hashes. The archive excludes one macOS
AppleDouble metadata file. Net evidence growth on disk was
119.15 MiB locally and 1,656.25 MiB on the drive after removing
verified duplicates (archive and restore load 2.04 → 3.61, swap
1265 MiB).
