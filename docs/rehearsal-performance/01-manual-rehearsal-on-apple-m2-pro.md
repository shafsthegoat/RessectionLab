# Rehearsal performance · Manual rehearsal on Apple M2 Pro

Part of [Rehearsal performance](../rehearsal-performance.md).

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
Same-case timing evidence (local file `testcases/outputs/surgical-realism-20261128-continuation/timeline/2026-11-28-06-material-solids-and-source-lumens/measurements/interaction/same-case/index.json`).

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
Matched release measurements (local file `testcases/outputs/surgical-realism-20261128-continuation/interaction-06-combined-same-case/balanced-combined-z12-result.json`)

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
experiments use different requests. [Local raw evidence](../local-storage-ledger.md)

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
Original and clean timing evidence (local file `testcases/outputs/surgical-realism-20261128-continuation/interaction/focal-owner-optimization/same-case-focal-clean-result.json`)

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
the [iteration 05 drive archive](../local-storage-ledger.md).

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
