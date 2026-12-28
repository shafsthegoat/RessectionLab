# Rehearsal performance · Native renderer allocations and warmed Resets (M2, December 15)

Part of [Rehearsal performance](../rehearsal-performance.md).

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
See the [stream contract](../episode-stream-contract.md#preparation-and-reader-backpressure).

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
`RESTORE.txt` points to the [HDD archive](../local-storage-ledger.md).
All 606 files passed SHA-256 verification. A sample from each set
was restored and compared. Local results occupy 23.22 MiB after
offload. The archive occupies 3.67 GiB (3,772,769,723 payload bytes).
