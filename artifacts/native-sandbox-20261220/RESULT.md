# Native Sandbox on M2 Pro, December 20

**FAIL — real-time qualification remains open.** The native tick runs without
Python and the tested paths preserve recorded state. Long held cuts still
miss the 25 ms budget. First physical response, completed frames, input
accounting and sustained process growth also miss their gates. Keep solver 1.
No numerical revision or GPU path was promoted.

## Gate summary for the combined build

None of the six B sessions qualified. The last 1440 × 900 run met both
the tick p95 and completed FPS thresholds but dropped to 36.8 ticks/s
over ten seconds. All six worst-rate windows occurred during cuts.
The harness marked every run indicative because of load or swap. The
observed failures stand, but these timings cannot isolate build effects.

| Gate | PASS | FAIL | NOT MEASURED |
|---|---:|---:|---:|
| Hidden, recording off | 6 | 0 | 0 |
| Session rate and every active 10 s | 0 | 6 | 0 |
| Tick p95 | 1 | 4 | 1 |
| No growing backlog | 5 | 0 | 1 |
| Completed FPS, session and every active 10 s | 1 | 5 | 0 |
| First physical response p95 | 0 | 6 | 0 |
| All inputs accounted for | 0 | 6 | 0 |
| No stale geometry | 0 | 6 | 0 |
| Per-process RSS slopes, over 450–458 s | 2 | 4 | 0 |
| Sampled simultaneous RSS ≤8 GiB | 5 | 0 | 1 |

- Across 2,137 candidate inputs, zero were classified lost and 32
  remained unexplained. First-visible p95 ranged from 579.8 to 1,316.4 ms.
- The meter marked 8,728 of 97,527 candidate frames stale. No comparable
  frame showed a wall different from its drawn pose, but some comparisons
  lacked revision evidence. A FIELD revision difference alone does not
  prove a different shape. The all-frame geometry guarantee remains open.
- **A → B → A hold persistence FAIL.** In pair 3 at 1050 × 720 the third
  departure showed nine held cells on the left. None remained on return
  after the B stroke, before Reset. The cause is unresolved. The removal,
  liquid and normal Reset checks passed on all six B runs. Further cutting
  at A was **NOT MEASURED** in pair 1 at 1050 and pair 2 at 1440. Neither
  run made a qualifying cut after returning. Control tests alone cannot
  establish complete state preservation in the app.
- The reference wrapper for pair 3 at 1440 exited with a command error
  during post-run collection. The original in-session environment, all
  terminal tick counts and the complete trace were present for analysis.
  The interrupted session from before the pause and the early screening
  variants are excluded.

## Reproduction and scope

The reference was a clean source export of `12421993`. The combined build
used the runtime sources in `e0378936` and `5bc6bc39` on top of `deb15de4`,
`2f1a91bc`, `4b444d86` and `2370cd09`. The shared checkout had separate
uncommitted work. The paired runs excluded that work. Build identity is the
native binary hash plus desktop sources. Both app arms used the same hidden
480-second programme at 40 Hz, seed 20261203, with recording off. Different
wall timings can produce different operator trajectories. Only frozen replay
and held-out command comparisons check identical trajectories.

Use the [unpaced replay protocol](../../docs/rehearsal-performance.md#native-replay-budget-december-20)
and [hidden app protocol](../../docs/rehearsal-performance.md#hidden-native-session-budget-december-20).
The [thermal sweep](../../docs/rehearsal-performance.md#compact-thermal-diffusion-december-20),
[contact, attachment and publication](../../docs/rehearsal-performance.md#reducing-repeated-sandbox-work-december-20)
and [viewer](../../desktop/src/viewer/README.md#native-wet-floor-bounds-and-texture-ownership)
have selectable original paths. The IPC buffer comparison uses
`RESECTIONLAB_REFERENCE_PATHS=episode-unit-allocations`.
Local receipt paths below are relative to `testcases/outputs/sandbox-20261220/`.
The build and replay logs are under `combined/.qualification/`. TypeScript and
Vite passed. The equivalent Node suites ran directly because this shell lacked
pnpm. All 463 Electron, 848 viewer and 96 focused renderer tests passed.

## Native qualification

On an M2 Pro with 16 GiB, the fresh combined arm64 build `1f7ebe69` used solver 1. Its physics objects referenced zero Python symbols. A separate 242-tick native trace entered Python zero times. The combined build passed all 21 selected control tests in 142.94 s and reproduced all 12 recorded engine action IDs in 3.308 s of action time.

The [frozen reference suite](../../docs/simulator-qualification.md#sandbox-reference-cases-a-to-e-frozen-december-14-2026) yielded 11 PASS, 8 FAIL, 5 NOT MEASURED and 1 NOT GATEABLE across 25 rows. All 20 fast-test statuses matched trial build `f453f1fe`. All seven [S11 solver-1](../../docs/simulator-qualification.md#s11-solver-qualification-december-18) rows matched field for field apart from timing. Relative to historical Q1, B1 changed from FAIL to PASS and E4b from FAIL to NOT GATEABLE. D1 still failed at 1.3759 N, and IND failed refinement at 17.899%. The core, A2b/A5, D1, IND and A1d jobs took 242.6, 177.0, 349.5, 29.4 and 1,230.8 s. A1d, A2b and A5 used abbreviated S11 protocols. See `regress/ae/results.md` and `regress/compare-reference.log`.

Two 180-tick held-out schedules matched trial archive digests and node-audited hashes, including hand and contact forces, overlap, peak temperature, heat ledger and topology. Peak hand load was 10 N. Soft/stiff overlap reached 0.50673/0.04998 mm, with topology edits on 124 and 120 ticks. Maximum relative heat balance error was 5.40 × 10⁻¹⁴. Physical temperature and injury validation remain open. Raw restore diagnostics differed in five and two regional displacement reports, first showing 0 versus 5.881 × 10⁻⁵ mm at tick 4,765. The restored nodes gave the latter value. See `combined-held-out.log` and `combined-compare-trial.log`.

All six four-worker unpaced replays matched recorded digests and trial mechanics across 31,686 ticks. Worst 10 s rates below are fully sliding serial models. Pooled throughput was 157.33 native ticks/s. The pooled p95 was 25.39 ms, with 1,651 overruns and 34.23 s excess. One episode met both timing gates.

| Recording | Ticks/s | p95 ms | Ticks >25 ms | Worst 10 s Hz |
| --- | ---: | ---: | ---: | ---: |
| 02d3d177 | 146.09 | 23.57 | 189 | 39.2 |
| 4c1647b9 | 89.76 | 43.58 | 694 | 8.3 |
| 94347450 | 394.56 | 8.23 | 3 | 39.8 |
| afa3872c | 223.32 | 22.88 | 356 | 23.8 |
| bda8d72f | 203.76 | 21.37 | 226 | 33.9 |
| cea67453 | 175.78 | 23.24 | 183 | 38.5 |

CG used 37.91% of all tick time and 49.59% of slow-tick time, with isolated Amdahl ceilings of 1.61× and 1.98×. Nonthermal cutting and contact accounted for 15.62% and 12.14% of slow-tick time, respectively. Heat used 0.99% overall and 0.76% on slow ticks, with a 1.01× ceiling in each. See `combined-frozen.log`.

The separate S11 opt-in comparison on `8dfd5dab` matched solver 3’s own frozen digest and reproduced it under permutation, two workers and restore. Solver 1 and 3 measured 69.88 and 30.18 ticks/s, p95 54.52 and 66.05 ms, and worst modeled 10 s rates of 8.0 and 0.2 Hz. This comparison uses nearest-rank p95. The 4,600 ms stall included 4,467 ms of dura compliance work. At tick 4,624 the removal counts differed, 10 versus 7 sub-samples. These were single runs under different machine load. See `s11-analysis/summary.json`.

## What the timings can explain

- The previous thermal candidate already had 8,018 nonempty resting regional
  reports on 4c1647b9. All 5,472 active solve rounds on its 706 slow ticks
  performed iterations. The observed holds include ongoing relaxation.
  Dropping those rounds would change the state. Skipping one product with
  zero prescribed displacement saved about 0.15 ms per tick in isolation,
  with no reproducible whole-tick gain. See `solcpu/audit.txt` and
  `solcpu/lift.log`.
- Eliminating repeated allocations and searches helped specific stages. The
  first combined replay spent 4.87% of native time publishing, down from
  9.53% in the preceding thermal run. System swap usage rose from 2,740 to
  8,906 MiB during the combined run. The two pooled p95 values, 24.99 and
  25.39 ms, do not establish a whole-episode improvement.
- The slowest first-visible events on the reference waited for an actual
  removal or a later pose visible in the field. Engine response, card
  updates and a submitted frame cannot establish that physical effect.
  A GPU fence confirms completion of submitted work. Compositor scanout
  and pixel visibility are **NOT MEASURED**.
- In pair 1 at 1440, the median submit-to-successful-fence-poll interval
  was 92.4 ms on the candidate and 19.9 ms on the reference. Candidate
  CPU frame submission was 2.8 ms median. At 1050 the same build went
  from a 94 ms median fence interval early to 12 ms after 340 s. The
  receipt cannot separate GPU execution, compositor scheduling and poll
  delay. Swap is a confounder. See `display-fence-attribution.log`.
- Pair 1 candidate renderer physical footprint rose 40.5 and 22.0 MiB/min
  at 1440 and 1050, respectively. RSS and physical footprint can move in
  opposite directions. In five initial runs the ordered decoder held at
  most two bases and 8.5 MiB of buffers, while estimated viewer geometry,
  texture and render-target allocations declined. The source of the
  remaining growth is **NOT MEASURED**. See `display-sol/memory.md`.

The [solver and hardware screens](../../docs/rehearsal-performance.md#solver-and-hardware-evidence-december-20)
explain why Metal, reordered products and cortical binding caches stayed
out of the release. The controls, anatomy, recording expectations and
solver defaults were unchanged.

## Paired hidden native sessions

A used HEAD `12421993`. B used the combined native binary `1f7ebe69`, with renderer manifest `b5551578`. Pair 1 reused the archived A sessions and paired them with B. Pair 2 ran B then A within each size. Pair 3 ran A then B. Each session requested 480 seconds at 40 Hz on the same prepared start and seed 20261203, with the app hidden, recording off, and the same controls. Complete native coverage and zero tick-thread Python calls are checked per run. The rolling rates use every fully active 10-second window and exclude the harness-declared pause and Reset intervals. A4 is the first visible physical field response and A8 is the first matching engine response. The table includes the observed metrics for incomplete programmes. A measurement within the limit does not qualify when the required programme was incomplete.

| Pair, arm, width | Overall | Programme | Resets | 1 min load start → end | Swap MiB start → end | Indicative | Tick p95 ms | Mean / worst tick Hz | Mean / worst GPU FPS | A4 p95 ms | A8 p95 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 A 1440 | FAIL | PASS | 3/3 | 7.48 → 6.04 | 1318.12 → 2854.31 | yes | 31.93 | 39.94 / 31.4 | 40.75 / 25.6 | 808.5 | 254.3 |
| 1 B 1440 | FAIL | FAIL | 3/3 | 6.60 → 5.56 | 10470.62 → 11384.94 | yes | 21.96 | 40.00 / 37.2 | 12.04 / 9.8 | 831.6 | 357.9 |
| 1 A 1050 | FAIL | PASS | 3/3 | 7.23 → 6.06 | 2774.31 → 3161.94 | yes | 30.29 | 39.79 / 32.4 | 40.59 / 20.0 | 732.4 | 257.0 |
| 1 B 1050 | FAIL | PASS | 3/3 | 8.36 → 7.61 | 11208.81 → 3339.44 | yes | 28.55 | 39.10 / 13.3 | 23.19 / 8.2 | 838.2 | 359.9 |
| 2 B 1440 | FAIL | PASS | 3/3 | 4.45 → 6.30 | 2891.44 → 2755.44 | yes | 28.94 | 40.00 / 34.0 | 40.10 / 23.9 | 1184.5 | 278.2 |
| 2 A 1440 | FAIL | NOT MEASURED | 2/3 | 5.08 → 6.09 | 2643.38 → 2427.19 | yes | 25.41 | 40.00 / 37.3 | 42.21 / 27.2 | 1811.4 | 250.7 |
| 2 B 1050 | FAIL | PASS | 3/3 | 4.38 → 5.36 | 2427.19 → 2371.19 | yes | 32.19 | 39.94 / 22.8 | 42.01 / 14.3 | 1316.4 | 271.0 |
| 2 A 1050 | FAIL | PASS | 3/3 | 4.79 → 4.85 | 1607.31 → 1599.31 | yes | 29.85 | 40.00 / 34.5 | 44.34 / 27.9 | 1185.8 | 280.7 |
| 3 A 1440 | FAIL | PASS | 3/3 | 4.23 → 3.69 | 1591.31 → 1583.31 | yes | 29.58 | 40.00 / 17.1 | 40.90 / 11.9 | 854.3 | 255.1 |
| 3 B 1440 | FAIL | PASS | 3/3 | 4.08 → 5.83 | 1583.31 → 1583.31 | yes | 23.40 | 40.00 / 36.8 | 42.62 / 31.1 | 579.8 | 299.9 |
| 3 A 1050 | FAIL | PASS | 3/3 | 6.00 → 4.67 | 1583.31 → 1583.31 | yes | 28.88 | 40.00 / 35.8 | 45.18 / 28.8 | 1060.5 | 286.5 |
| 3 B 1050 | FAIL | PASS | 3/3 | 4.98 → 3.74 | 1583.31 → 1583.31 | yes | 27.30 | 40.00 / 31.9 | 44.75 / 27.3 | 1245.7 | 260.4 |

| Pair, arm, width | A4 lost/unexplained | A8 lost/unexplained | Stale / metered | Wall matched/changed/unknown | Field matched/changed/unknown | Debt slope ticks/min / rise ticks | RSS slopes renderer/GPU/main/sidecar MiB/min | Peak sampled RSS MiB |
|---|---|---|---|---|---|---|---|---|
| 1 A 1440 | 0/4 | 0/6 | 1687/19433 | 19219/0/214 | 17699/12/1722 | -0.09 / -0.96 | 15.4/-1.2/-1.9/0.7 | 2138.4 |
| 1 B 1440 | 0/6 | 0/6 | 474/5813 | 5798/0/15 | 5335/4/474 | 0.02 / 0.15 | 53.1/-1.3/2.5/7.2 | 1676.0 |
| 1 A 1050 | 0/10 | 0/6 | 1974/19416 | 19252/0/164 | 17402/10/2004 | 0.45 / 2.91 | -73.4/-7.3/-14.5/-8.1 | 2559.5 |
| 1 B 1050 | 0/5 | 0/7 | 1159/11041 | 10976/0/65 | 9881/1/1159 | 1.70 / 1.18 | 109.3/0.1/4.9/16.6 | 2340.2 |
| 2 B 1440 | 0/4 | 0/7 | 2252/19057 | 18883/0/174 | 16684/91/2282 | 0.02 / 0.34 | -53.7/-5.8/-6.9/-75.6 | 3889.7 |
| 2 A 1440 | 0/37 | 0/16 | 2569/20142 | 19922/0/220 | 17541/2/2599 | 0.00 / -0.10 | -65.9/-7.0/-3.5/-54.9 | 3511.5 |
| 2 B 1050 | 0/6 | 0/9 | 1651/19970 | 19777/0/193 | 18272/7/1691 | -0.77 / 0.30 | 1.8/-3.2/2.6/-4.4 | 3549.8 |
| 2 A 1050 | 0/7 | 0/8 | 1887/21688 | 21508/0/180 | 19759/5/1924 | 0.37 / 2.37 | -34.7/-1.1/8.3/-27.8 | 3990.6 |
| 3 A 1440 | 0/5 | 0/9 | 2436/19622 | 19472/0/150 | 17148/9/2465 | 0.39 / 0.22 | -85.9/-6.8/-8.1/-46.8 | 3708.5 |
| 3 B 1440 | 0/3 | 0/4 | 1422/20313 | 20230/0/83 | 18849/13/1451 | 0.00 / -0.07 | 34.9/-0.5/0.8/14.5 | 3502.3 |
| 3 A 1050 | 0/10 | 0/8 | 1329/21492 | 21341/0/151 | 20122/7/1363 | -0.33 / -1.68 | 47.0/3.0/9.6/32.0 | 3256.7 |
| 3 B 1050 | 0/8 | 0/10 | 1770/21333 | 21133/0/200 | 19518/9/1806 | -0.20 / -0.61 | -11.6/0.6/18.3/-19.0 | 3599.2 |

The wall and field comparisons pair each completed frame with the native revision drawn. Unknown comparisons lack one of the required revisions. The stale-frame gate also detects drawing older geometry than the engine had delivered. Peak sampled RSS sums simultaneous renderer, GPU, main, sidecar, and utility working sets. The limits are a tick p95 of 25 ms, a minimum rolling rate of 39.6 ticks/s, at least 30 completed frames/s, A4 p95 below 100 ms, zero lost or unexplained A4 inputs, zero stale frames, no growing backlog, RSS growth at most 10 MiB/min for each fitted process, and peak sampled RSS at most 8 GiB. Swap changed substantially during pair 1, limiting attribution of the render and process-memory differences to the build. Load and swap are in-session readings from the harness. It marks runs indicative when launch load exceeds 4 or swap exceeds 2 GiB at the in-session start. Pair 3 A at 1440 completed the prescribed session and preserved both readings and the full terminal trace. An edit to the local deadline wrapper interrupted only its post-run log collection.

| Pair, arm, width | Programme note | Individual gates not measured |
|---|---|---|
| 1 B 1440 | d (the stroke is blocked by the left instrument (brain retractor), there was no retained hold) | tickP95, backlog, sampledAppRss |
| 2 A 1440 | 2 of 3 Resets | backlog, memorySlopes, sampledAppRss |

| Combined run | Worst tick-rate phase | Worst GPU-rate phase | Largest share of excess | Excess above 25 ms in seconds | Top stage seconds on missed ticks |
|---|---|---|---|---|---|
| 1 B 1440 | cut | cut | cut (89%) | 6.09 | soft 10.98, cutting 7.15, contact 4.29 |
| 1 B 1050 | cut | cut | cut (85%) | 19.66 | soft 29.45, cutting 11.53, contact 8.95 |
| 2 B 1440 | cut | cut | cut (72%) | 14.10 | soft 24.91, cutting 13.92, contact 8.37 |
| 2 B 1050 | cut | cut | cut (80%) | 23.46 | soft 43.31, contact 13.37, cutting 11.40 |
| 3 B 1440 | cut | cut | cut (79%) | 7.69 | soft 13.04, cutting 7.85, contact 5.77 |
| 3 B 1050 | cut | cut | cut (79%) | 12.14 | soft 21.73, cutting 10.57, contact 8.27 |

Stage seconds sum the full contribution on ticks over 25 ms. They can exceed the total excess above budget.

Local evidence under `testcases/outputs/sandbox-20261220/app-continue` includes `pair-{1,2,3}-budget.json` and the corresponding rolling and phase audits. Exact binary and renderer hashes are in the parent output directory's `aligned-preflight.log`.

## Ten warmed Resets

The dedicated runs used one warm-up followed by ten cut and Reset cycles. The first matching GPU completion had the drawn pose, field and wall revisions aligned. The physical footprint sums sampled process footprints from macOS, while working set sums the app process RSS. Growth compares the last sample with the warm-up. The warmed Reset gates use 2 seconds to settle and 100 MiB maximum physical growth.

| Viewport | Verified measured cycles | Median / max visible ms | Matching GPU cycles | Max matching GPU ms | Physical warm → end MiB | Physical change MiB | Working set warm → end MiB | Working set change MiB | Load start → end | Swap MiB start → end | Persistence gate | Settle gate | Physical growth gate |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1440 × 900 | 10/10 | 816.9 / 1239.4 | 10/10 | 1255.8 | 4449.3 → 3713.2 | -736.1 | 3985.7 → 2831.2 | -1154.5 | 3.5 → 4.2 | 1575.3 → 1575.3 | PASS | PASS | PASS |
| 1050 × 720 | 10/10 | 804.6 / 847.0 | 10/10 | 965.3 | 4266.3 → 3721.2 | -545.1 | 3672.4 → 3387.9 | -284.5 | 4.2 → 5.0 | 1575.3 → 1575.3 | PASS | PASS | PASS |

Local evidence is in `app-continue/warm-aligned-summary.json`. Raw traces are in `warm1440-aligned` and `warm1050-aligned` under the parent output directory.

All 20 measured resets matched the baseline reply ID, native baseline
digest, removal counts and holds. Both dedicated runs exited the Electron
harness with its general evidence check failed. They stopped at the end
of the reset sequence. The full session programme was **NOT MEASURED**
in those runs and latency, stale frames and memory slope still failed.
The reset-specific results above are assessed separately.

## Committed tree as one build (December 20, 05:43)

The paired runs above excluded the S12 to S14 work of December 19, which
was uncommitted. It is now committed (`ab1dfd84`, `db5a8344`, `c19ce1a3`)
and the tree was verified as one build: native binary `153063a3`, 587
Python checks passed with 9 skipped and 10 expected failures, 469 main,
1,097 renderer and 853 viewer desktop tests passed, and type checking and
the desktop build were clean. All six frozen recordings reproduced their
digests with solver 1 at four replay workers, one replay at a time. The
1-minute load was 3.1 at the start and 8.3 at the end; swap fell from
1,535 to 927 MiB. These are single runs and the app was **NOT MEASURED**
on this build.

| Recording | Ticks/s | p95 ms | Ticks >25 ms | Worst any 10 s Hz |
| --- | ---: | ---: | ---: | ---: |
| 02d3d177 | 232.82 | 12.77 | 20 | 39.8 |
| 4c1647b9 | 142.51 | 24.49 | 305 | 11.8 |
| 94347450 | 595.81 | 4.75 | 0 | 39.9 |
| afa3872c | 374.74 | 13.06 | 75 | 39.7 |
| bda8d72f | 320.36 | 12.10 | 22 | 39.7 |
| cea67453 | 262.93 | 12.94 | 35 | 39.7 |

Pooled over 31,686 ticks: 249.88 native ticks/s, p95 14.68 ms, 457 ticks
over 25 ms with 11.93 s of excess, of which 11.17 s is in 4c1647b9 (a cut
beside a loaded retractor, maximum tick 152.93 ms). Five recordings model
at least 39.7 ticks/s in every 10-second window against the 39.6 limit;
4c1647b9 **fails** at 11.8. The serial model does not include the app.
Local receipts: `testcases/outputs/sandbox-20261220/lead/tree-verify/`.
