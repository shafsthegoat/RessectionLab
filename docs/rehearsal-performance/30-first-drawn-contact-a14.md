# Rehearsal performance · First drawn contact (A14, December 20)

Part of [Rehearsal performance](../rehearsal-performance.md).

### First drawn contact (A14, December 20)

For each native cut the first draw already has the registered cortical
rim, signed interior crossings, head openings, liquid and grip, and
the geometry of the wet film and coat. Only a secondary wall colour
probe can follow. [Construction and comparisons](../../desktop/src/viewer/README.md)
cover the same physical snapshot with no prediction. All prior CPU
and worker paths remain selectable. A4 still requires a matching
physical change in a completed frame. The two additional delivery
columns time the synchronous first surface and pose. As with the
worker and install, these overlap the apply-to-frame interval.

**First frame.** Export `fff1274b`, native SHA-256
`89e7c568516bfb44bc97c508289d43abdb588e8ad22420fd4db71b89c9b6deed`,
120 gravity and rigid checks, build load 10.69 → 5.91, swap 2125 MiB.
Hidden mixed, no recording, one credit. The first probe ran the earlier
complete builder and ordered pose locally. At 1440 × 900 over 160 s
with CPU profiling, load 5.91 → 6.80, swap 2125 → 2125 MiB, indicative,
45.5 fps, worst active 10 s 33.8. Over 46.5 s of cut and hold-cut
phases the page spent 703 ms/s busy, including 104 in building,
119 in the pose solver (59 guard), 132 in scene install and 175
submitting frames. The trace field named worker in that probe was
the synchronous build. The 725 changed-wall installs took 5.3/15.5 ms
p50/p95. Counting synchronous build and pose as well gives 19/50 ms.
From completing the build to starting the pose took another 5.1/33.9 ms.
A wall revision had no completed frame of its own 23 times. In 7,256
comparable completed frames the wall matched the pose. Contact
cut effect to fence was 89/176 ms (14 inputs), first contact p95
655 ms (13). The scissors step timed out waiting for outflow.

The second build uses a fixed-size edge and node table inside each
changed block, a scalar Kuhn walk for the registered clip, exact
shared zeros and normals and a background second illumination probe.
The worker has no position or index output. The first wall at the
previous probe's resolution and the reference have identical geometry
at 40,376 vertices across 192 updates in two progressive fixtures.
The new head layer can reuse the cortical row base. Low coverage and
vessel-labelled probes finish directly. With all worker replies
withheld, a native opening, another cut and a re-pose still install
synchronously. The earlier worker route is `native-worker-first`.

**item1, 600 s**, load 6.65 → 4.27, swap 2125.12M → 2125.12M.
Programme PASS, indicative True. Completed
37.2 fps, worst active 10 s 15.8.
Tick 40.0 Hz, worst 23.0, tick p95 26.3 ms,
backlog growing False. Tool/physical p95 408/475 ms,
first/subsequent 228/596 ms. Lost 0, unexplained 10,
stale 1,383 of 22,371. After 120 s, renderer/GPU/main/sidecar/V8
used slopes +87.7/+6.8/-14.8/+11.5/+9.8 MiB/min.

| Drawn tiles | Units | Install p50/p95 ms |
|---|---:|---:|
| 0–49 | 537 | 3.8/13.9 |
| 50–99 | 508 | 5.9/14.9 |
| 100–149 | 395 | 7.4/19.3 |
| 150–199 | 191 | 9.1/42.2 |
| 200–299 | 43 | 17.0/39.9 |
| 300–99999 | 262 | 6.1/24.0 |

Cuts in contact, p50/p95/p99 ms.

| Stage in ms | item1 (52) |
|---|---:|
| Input to tick | 18.9/62/112 |
| Applying tick | 21/61/92 |
| To effect tick | 0/0/0 |
| Effect to send | 15.5/92/399 |
| Of which credit wait | 14.4/86/397 |
| Later unit drawn | 0/0/133 |
| IPC | 5.4/19.1/25 |
| Decode | 1/1.9/6 |
| Band worker | –/–/– |
| First surface | 9/57/261 |
| First pose | 12.5/34/50 |
| Install | 7.4/28/36 |
| Apply to frame | 47/113/330 |
| Frame to submit | 3.3/23/34 |
| Fence | 34/76/316 |
| Effect to fence | 117/397/687 |
| Total | 165/447/777 |

At 300 or more tiles the pose alone took 27/40.8 ms p50/p95.
First surface plus pose and install grew from 11.8/33.2 at under
50 tiles to 40.9/104.3 ms. The session reached 460 tiles, the A13
comparison 201, so the trials differ in work. Backing storage grew
90.5 MiB/min. Of 22,371 completed frames, all 22,336 paired frames
agreed on wall and pose, 35 had no pair. Of 1,936 wall changes,
23 had no completed draw at their own revision. These two attempts
leave the frame and delay gates **FAIL**. Keep the fast A13 route
as default and the measured direct route opt-in with
`RESECTIONLAB_REFERENCE_PATHS=native-first-surface`. The measurements
preceded the selector change. Options include moving the coupled
edge projection to persistent storage, or drawing crossing cubes
as instanced tetrahedra with the registered rim still supplied exactly.
The latter needs a second proof for clipping, creases and seams.

**Submission order.** The direct path credits the exact requested
publication after its hand and geometry commands and a fence have
been flushed. The engine can then supply the next admitted sample
while the GPU completes this one. Receipt, decode and admission do
not release credit, and submission alone never certifies visibility.
See [stream rule](../episode-stream-contract.md#ordered-native-tick-units-a6).
A unit with unchanged controls, source and raster inputs can now go
straight to the bound viewer on receipt, including for liquid and
signed wall rows. Otherwise React admits it as before. The separate
prepared-to-frame interval starts at the end of viewer installation,
before Three's uploads on draw. It is zero when that install finishes
inside the frame. The frame submission interval still includes GPU
buffer and texture transfers. Tests exercised a replacement before
submission, an outstanding sheet or wall, the worker-first selector
and late lighting after reuse, deletion, reordering and Reset.

**item2, 600 s**, load 5.07 → 4.58, swap 2900.75M → 3369.69M.
Programme PASS, indicative True. Completed
35.9 fps, worst active 10 s 8.6.
Tick 39.5 Hz, worst 19.0, tick p95 35.3 ms,
backlog growing False. Tool/physical p95 393/509 ms,
first/subsequent 303/531 ms. Lost 0, unexplained 20,
stale 743 of 21,282. After 120 s, renderer/GPU/main/sidecar/V8
used slopes +103.1/+4.5/-3.9/+13.7/+14.5 MiB/min.

| Drawn tiles | Units | Install p50/p95 ms |
|---|---:|---:|
| 0–49 | 353 | 3.8/13.4 |
| 50–99 | 396 | 6.4/14.8 |
| 100–149 | 296 | 8.4/33.1 |
| 150–199 | 335 | 9.0/38.0 |
| 200–299 | 198 | 10.2/30.5 |

Cuts in contact, p50/p95/p99 ms.

| Stage in ms | item2 (46) |
|---|---:|
| Input to tick | 26/51/121 |
| Applying tick | 17.6/59/208 |
| To effect tick | 0/0/0 |
| Effect to send | 14.2/96/137 |
| Of which credit wait | 12.7/91/133 |
| Later unit drawn | 0/0/0 |
| IPC | -2.2/2.8/4.5 |
| Decode | 1.1/1.4/1.8 |
| Band worker | –/–/– |
| First surface | 6.8/32/51 |
| First pose | 14.9/31/124 |
| Install | 7.1/18/30 |
| Prepared to frame | 0.7/3.4/7.9 |
| Apply to frame | 33/98/140 |
| Frame to submit | 2.7/18/22 |
| Fence | 30/121/158 |
| Effect to fence | 78/296/424 |
| Total | 132/376/685 |

On the same pinned binary and settings as item 1, every one of
1,578 changed walls had its own completed frame, including all 1,438
material row changes and 135 removed-cell revisions. No later unit
was needed for any measured cut. Wall and pose matched in all 21,175
paired completed frames. There were 107 frames without a comparable
unit. Of 17,583 sent units 17,570 had matching completion records.
The 13 gaps are the last 4, 3 and 6 units of the first three episodes,
ten with submission credit. They include ten deformation and four
fluid changes. No claim of completion for those tails. No reversed
credit or late admission. All wall changes took 0.8/5.0 ms from
prepared geometry to frame start, 4.6/9.4 to credit, 71/209 from
receipt to fence. The negative IPC median is clock alignment error,
left visible in the table. The bleeding step timed out on this pin.
One ping failed on teardown after the live report was written.

Credit no longer depends on a wall worker, but a busy CPU and a
single uncredited unit still delay publication. The renderer cannot
meet the latency or frame-rate gates in this configuration. Keeping
a second physical unit in flight would still require the ordered
submission and pose check and carries the earlier two-credit cost.
Checks passed on this change (470 main, 1,110 renderer, 883 viewer,
TypeScript, Vite and 14 session-budget tests, plus 62 episode and
budget tests on the pinned build for item 1).

**Cut frames and redraw.** At 1440 in item 2, 802 first draws of a
changed wall took more than 25 ms after submission credit. 790 of
those overlapped at least 3 ms of synchronous preparation or install
of the next unit. Its receipt was 5.2/13.2 ms after credit in these
late frames. They overlapped 25/73.5 ms of measured work (sum of
first surface, pose, viewer install and liquid record intersections).
This is a different workload from A13's isolated timer experiment.

The direct surface can now check the outstanding sync at admission
boundaries. A timeout leaves the original poll in charge. Only a
successful client wait publishes a completion, and the previous draw
retains its exact captured identity. The next view cannot draw midway
through an install. A waiting refresh for a fully installed unit can
run as soon as the stack unwinds, still with one frame in flight.
Select `native-timer-only` to use the previous schedule.

The slice texture changes on label raster, cursor, display, framing,
layout and fusion updates. A 3D surgical redraw alone leaves it valid.
A stationary microscope with the same camera, viewport, projection and
scene revision can reuse the original full-size four-sample colour and
depth result, including the shadowed anatomy. Each display change
invalidates it, including a new light probe. Poses, arterial pulses,
animation or pending installation cannot silently reuse old data. The
optics pass, guide and three slice copies still composite normally.
`native-full-redraw` selects the previous invalidations. Native
measurements below use the same binary as item 1.

The hidden diagnostic (160 s per size and configuration) ran successive
`EXT_disjoint_timer_query_webgl2` elapsed queries at setup, the lamp
shadow draw, anatomy, depth-of-field composite, guide and slice views.
Each row covers only recorded cut and held-cut phases. The anatomy query
includes MSAA resolution. Both before and after, queries for adjacent
operations on the same render target can include the same GPU work.
For example, the 1440 before medians for optics and guide were both
about 8 ms while the median fence was 17 ms. Do **not** sum these
intervals or interpret the guide query as incremental cost. Fence
polling still supplies the response time. All diagnostic timings are
indicative. Pixel checks ran separately with readbacks.

| Run | Load | Swap |
|---|---|---|
| beforeGPU1440 | 3.20 → 8.94 | 3329.69M → 3528.94M |
| beforeGPU1050 | 8.38 → 11.24 | 3528.94M → 3949.00M |
| afterGPU1440 | 7.44 → 4.68 | 3925.00M → 3917.00M |
| afterGPU1050 | 4.55 → 5.01 | 3917.00M → 3917.00M |
| proofGPU1440 | 6.47 → 4.69 | 3917.00M → 3917.00M |
| proofGPU1050 | 4.69 → 4.32 | 3917.00M → 3917.00M |

| Cut frame, ms p50/p95/p99 | beforeGPU1440 | beforeGPU1050 | afterGPU1440 | afterGPU1050 |
|---|---:|---:|---:|---:|
| setup | 0.169/0.375/0.811 | 0.096/0.282/1.127 | 0.168/0.449/0.79 | 0.095/0.242/0.87 |
| anatomy-setup | 0.178/0.321/0.675 | 0.111/0.206/0.524 | 0.151/0.344/0.517 | 0.085/0.226/0.355 |
| shadow | 1.112/2.54/3.103 | 1.674/2.278/2.761 | 1.08/2.363/2.491 | 1.671/2.413/2.505 |
| anatomy | 11.358/17.183/18.438 | 11.477/13.493/14.602 | 6.87/16.217/16.907 | 9.856/13.487/14.783 |
| optics | 8.166/12.491/13.78 | 6.948/8.146/9.047 | 4.584/11.035/11.218 | 5.204/7.845/8.742 |
| composite | 0.382/3.817/4.31 | 0.252/3.745/3.903 | 0.273/3.485/3.926 | 0.201/3.872/4.2 |
| guide | 8.033/12.472/13.689 | 6.928/8.171/9.068 | 4.539/11.041/11.238 | 4.989/7.862/8.754 |
| slices | 8.464/18.12/19.818 | 8.063/13.521/14.511 | 4.583/11.07/14.644 | 5.289/7.966/11.109 |
| fence | 16.9/31.4/59.7 | 15.8/29.6/55.2 | 11.8/30.9/50.9 | 13.3/27.9/48.2 |
| slice refresh | 1619/2019 | 1431/1804 | 66/2021 | 50/1659 |
| anatomy pass | 2019/2019 | 1804/1804 | 1899/2021 | 1458/1659 |

**item3, 600 s**, load 5.91 → 6.99, swap 3949.00M → 3925.00M.
Programme PASS, indicative True. Completed
38.1 fps, worst active 10 s 5.3.
Tick 39.9 Hz, worst 23.8, tick p95 32.0 ms,
backlog growing True. Tool/physical p95 304/372 ms,
first/subsequent 179/373 ms. Lost 0, unexplained 21,
stale 722 of 23,950. After 120 s, renderer/GPU/main/sidecar/V8
used slopes +23.9/+4.0/-3.3/+7.4/+10.1 MiB/min.

| Drawn tiles | Units | Install p50/p95 ms |
|---|---:|---:|
| 0–49 | 465 | 3.6/14.4 |
| 50–99 | 527 | 6.2/14.9 |
| 100–149 | 633 | 7.8/17.6 |
| 150–199 | 219 | 14.2/156.4 |

Cuts in contact, p50/p95/p99 ms.

| Stage in ms | item3 (38) |
|---|---:|
| Input to tick | 32/116/230 |
| Applying tick | 19.8/79/85 |
| To effect tick | 0/0/0 |
| Effect to send | 11.7/91/147 |
| Of which credit wait | 8.7/90/143 |
| Later unit drawn | 0/0/0 |
| IPC | -13.1/0.2/0.2 |
| Decode | 0.9/1.2/5.8 |
| Band worker | –/–/– |
| First surface | 8.1/61/99 |
| First pose | 10.1/30/30 |
| Install | 6.5/32/48 |
| Prepared to frame | 0.6/4.1/5.6 |
| Apply to frame | 41/118/189 |
| Frame to submit | 2.6/17.9/31 |
| Fence | 23/58/74 |
| Effect to fence | 85/243/282 |
| Total | 136/372/397 |

Use the uninstrumented 600 s run for the decision. For cuts in contact
4.1 ms p95 from preparation to frame start meets the 8 ms target.
Fence 57.8 ms p95 still misses 25. All 1,843 changed walls were drawn,
23,879 paired frames matched, 71 were unpaired. Ten sent units had no
completion. Negative IPC estimates are retained from the cross-process
clock alignment. The longest stalls included bipolar work late in the
session. In the 150–199 tile bin the head builder reached 86/232.7 ms
p50/p95 on units that invoked it. The CPU also blocked on preparation of
later samples. Session length 633 s with a growing backlog. The changes
cannot yet qualify the direct path as the default.

**Pixel proof.** On a separate hidden 160 s mixed run per size, every
23rd cache hit (including the first) was read from the composited
viewport, then immediately rebuilt from scratch and read again in the
same render. Compare all four RGBA bytes per pixel, before overlays
outside that viewport. No page screenshots were used in this test.

| Size | Viewport | Hits | Checked | During cuts | Pixels | Different channels | Maximum |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1440 | slices | 19,800 | 861 | 234 | 64,359,750 | 0 | 0 |
| 1440 | microscope | 477 | 21 | 5 | 11,632,656 | 0 | 0 |
| 1050 | slices | 20,409 | 888 | 179 | 31,701,600 | 0 | 0 |
| 1050 | microscope | 652 | 29 | 4 | 8,306,818 | 0 | 0 |

These measurements cover a sample of repeated displays. They cannot
establish equivalence on all possible scenes. The viewer test changes
the camera, projection, target dimensions, scene revision and native
selector separately. TypeScript and Vite passed, with 470 Electron,
1,110 renderer and 887 viewer tests.

**Storage through a cut.** A14 replaces the high-rate wall worker
with a local sample builder and a small lighting worker on topology
changes. Its lattice, tissue table and shared sliver stencils stay
resident. Transfers for the second colour probe recycle by size
class, one per size, below 4 MiB in total. A failed worker still has
the exact input for synchronous recovery. The normal worker path
also uses the sample builder and persistent tissue table. For the
linked tests and `native-temporary-buffers` comparison see the
[viewer](../../desktop/src/viewer/README.md). The page can now patch
packed labels from consecutive owner changes without cloning a
full mask on every edit. A seek without an exact predecessor uses
the complete old/new union. Dense readers still get an independent
raster on demand. The tests compare evicted and reverse-order reads
with fresh reconstructions.

The largest jump in backing storage came from changing representation
at Reset. A prepared, non-native draw on a preserved backend allocates
a dense box. The first native request is always whole, so keeping the
prepared builder on the same object retained an unreachable edit base.
A native rebuild now forgets it. The rim also shares owner and sampling
scratch between synchronous regions (up to 6 MiB) and can swap in a
retired distance pair (up to 8 MiB) **after** both old fields have been
compared. Bigger regions take the same full calculation with fresh
storage. [Rim tests](../../desktop/src/viewer/nativeRim.test.mjs) check
that live clips never alias a spare and compare the bits at each step.

The following separate direct-path profiles at 1440×900 use the
same PTNT_9458 start and binary as item 1. The 160 s V8 runs include
collected objects, with 32 KiB sampling and the first source file
on the allocation stack. Rates are differences of cumulative samples
bracketing the cut and hold-cut phases only. Each worker contributes
only over its complete start/end pairs. These are estimates of heap
traffic, separate from the large backing stores below. The old
prepared start's bleeding timeout and different completed work limit
the comparison. No GC was requested.

| Run | Load | Swap |
|---|---|---|
| before4alloc | 4.53 → 4.61 | 3901.00M → 3901.00M |
| after4alloc | 6.80 → 5.92 | 4408.12M → 4067.75M |
| before4infra | 4.27 → 4.75 | 3909.00M → 3901.00M |
| after4infra | 4.88 → 6.87 | 4696.12M → 4408.12M |
| before4typed | 3.40 → 4.18 | 2698.81M → 2690.81M |
| after4typed | 5.92 → 4.46 | 4067.75M → 4059.75M |

| Allocation, MiB/min unless marked | before4alloc | after4alloc |
|---|---:|---:|
| Page seconds | 55.83 | 69.86 |
| Page total | 8232.0 | 7946.9 |
| materialBoundarySurface.ts | 1679.5 | 2056.7 |
| nativeCorticalMotion.ts | 731.3 | 531.1 |
| modeled-volume.ts | 718.4 | 796.9 |
| VolumeRenderer.ts | 449.2 | 201.1 |
| operativeSourceScene.ts | 405.8 | 489.1 |
| acceptedSurfaceMotion.ts | 379.9 | 412.9 |
| exposureAnatomy.ts | 282.5 | 249.2 |
| materialBoundaryCore.ts | 225.5 | 15.9 |
| nativeFrontTiles.ts | 210.1 | 131.4 |
| nativeSampleSurface.ts | 169.5 | 182.5 |
| cavityTissue.ts | 188.4 | 338.8 |
| nativeMaskRows.ts | – | 41.6 |
| Lighting seconds | 36 | 50 |
| Lighting | 16.7 | 16.6 |
| Inspection seconds | 39.2 | 44.5 |
| Inspection | 490.8 | 416.7 |

A separate 180 s diagnostic recorded large buffers in the page bundle
by wrapping typed constructors and slice, map and filter. The threshold
was 64 KiB. Every 15 s it read weak references, with no collection or
teardown. Each cell gives cumulative newly seen / peak seen live /
end minus start live. The start includes the opening. The census can
miss transfers, native or library allocations. A weakly live buffer
may simply await collection. These figures do not add to V8 or RSS.

| Large page buffers, MiB | before4typed | after4typed |
|---|---:|---:|
| All | 3631/975/608 | 2371/898/222 |
| Stream | 804/87/70 | 611/92/18 |
| Mask raster | 355/98/31 | 275/111/22 |
| Rim and tiles | 822/85/85 | 106/19/7 |
| Prepared box | 252/252/252 | 505/252/0 |
| Vessel batches | 290/97/97 | 290/193/97 |
| Elapsed seconds | 197 | 192 |

Chromium memory-infra at 121 and 229 s in the two 240 s runs,
changes in MiB. Rows overlap, particularly PartitionAlloc with
backing storage and V8 with the page and worker heaps.

| Owner | before4infra | after4infra |
|---|---:|---:|
| Renderer private footprint | +132 | +136 |
| PartitionAlloc total / allocated objects | +121.6/+178.1 | +22.0/+47.1 |
| Page backing storage | +212.7 | +27.6 |
| Page heap used | +16.9 | +55.7 |
| Main V8 / workers | −29.0/+13.1 | +74.0/+27.1 |
| Blink objects | +56.9 | +25.2 |
| WebGL | −27.4 | −23.8 |
| malloc | +18.9 | +19.7 |

The light worker held 10.8 MiB of backing store before the first
Reset and was gone at the second sample. After the change it held
9.1 and 9.3 MiB. Inspection backing grew by 15.7 and 18.3 MiB.
The prepared box was still live at the end of the first census.
The second saw two such builds and neither survived to the end.
This addresses a specific retained owner and the high churn of the
rim, but the page still allocates far above 1 GiB/min. V8, Blink and
malloc all vary appreciably. Collection timing and the different work
in each run preclude assigning the whole RSS slope to any single
owner. Next candidates are the registered weld's temporary crossing
objects and the repeated construction of exposure ownership maps.
TypeScript, production build and 470 main, 1,111 renderer and 890
viewer tests passed.

**item4, 600 s**, load 2.98 → 6.18, swap 4936.12M → 4696.12M.
Programme PASS, indicative True. Completed
39.2 fps, worst active 10 s 21.3.
Tick 39.9 Hz, worst 28.4, tick p95 23.4 ms,
backlog growing False. Tool/physical p95 327/356 ms,
first/subsequent 184/382 ms. Lost 0, unexplained 21,
stale 670 of 23,382. After 120 s, renderer/GPU/main/sidecar/V8
used slopes +54.7/+3.2/-4.1/+6.3/+13.8 MiB/min.

| Drawn tiles | Units | Install p50/p95 ms |
|---|---:|---:|
| 0–49 | 482 | 3.9/19.3 |
| 50–99 | 749 | 6.7/20.2 |
| 100–149 | 460 | 6.9/22.1 |
| 150–199 | 215 | 12.0/33.3 |
| 200–299 | 40 | 8.4/21.3 |

Cuts in contact, p50/p95/p99 ms.

| Stage in ms | item4 (37) |
|---|---:|
| Input to tick | 25/51/52 |
| Applying tick | 17.1/35/85 |
| To effect tick | 0/0/0 |
| Effect to send | 12.1/97/147 |
| Of which credit wait | 10.6/90/142 |
| Later unit drawn | 0/0/0 |
| IPC | -2.5/6.0/6.3 |
| Decode | 1/1.6/1.9 |
| Band worker | –/–/– |
| First surface | 7.9/83/84 |
| First pose | 7.4/19.7/23 |
| Install | 6.8/22/28 |
| Prepared to frame | 0.8/5.5/7.3 |
| Apply to frame | 27/121/181 |
| Frame to submit | 2.5/25/32 |
| Fence | 23/46/80 |
| Effect to fence | 75/290/401 |
| Total | 115/351/433 |

**Install as the cavity grows.** In item 4 a cut cost 3.9/19.3 ms
with fewer than 50 tiles and 12.0/33.3 at 150–199. The corresponding
native pia steps were already local to changed vertices and cost
0.8/1.2 and 1.3/1.9. Preparation of the guard, weld and floor before
the install was a larger term at 1.9/5.1 and 16.9/23.8. In the latter
bin, 117 measured surface rays cost 6.1/20.3 ms. The stage measurements
overlap and cannot be added.

A14 now shares face normals within an admission and reuses unchanged
wet block keys, extrema and the joined means. A change of address, order
or fill requires the same ordered sum across neighbouring blocks.
Each present deformation row is indexed once, with the current cell
checked even after removal or Reset. The full calculations are
available via `native-full-reductions`. See the
[viewer](../../desktop/src/viewer/README.md) for cache lifetimes and
differential tests. The build and 470 main, 1,111 renderer and 893
viewer tests passed.

The first run tests the wet and normal changes. The second adds the
displacement index. Both used the development binary of item 1.
Both were severely loaded, and the programme check only counts the
recorded phases. For instance, the second logged a refused approach
and a hold that could not be formed. Treat these as diagnostics.

**item5, 600 s**, load 50.43 → 11.62, swap 4780.00M → 5871.88M.
Programme PASS, indicative True. Completed
45.2 fps, worst active 10 s 27.1.
Tick 39.9 Hz, worst 19.9, tick p95 28.9 ms,
backlog growing False. Tool/physical p95 520/310 ms,
first/subsequent 151/412 ms. Lost 0, unexplained 105,
stale 485 of 26,715. After 120 s, renderer/GPU/main/sidecar/V8
used slopes -33.2/-4.9/-7.7/-3.5/+1.1 MiB/min.

| Drawn tiles | Units | Install p50/p95 ms |
|---|---:|---:|
| 0–49 | 548 | 4.4/18.8 |
| 50–99 | 455 | 5.8/17.6 |
| 100–149 | 179 | 6.9/26.9 |
| 150–199 | 69 | 13.7/38.7 |

Cuts in contact, p50/p95/p99 ms.

| Stage in ms | item5 (30) |
|---|---:|
| Input to tick | 21/75/357 |
| Applying tick | 16.2/134/149 |
| To effect tick | 0/0/0 |
| Effect to send | 4.7/57/79 |
| Of which credit wait | 2.0/55/75 |
| Later unit drawn | 0/0/0 |
| IPC | -0.0/5.1/8.5 |
| Decode | 1/1.5/2.6 |
| Band worker | –/–/– |
| First surface | 5.7/28/30 |
| First pose | 4.9/15.5/15.5 |
| Install | 5.5/18.6/28 |
| Prepared to frame | 0.6/2.7/3.7 |
| Apply to frame | 17.1/81/97 |
| Frame to submit | 2.6/18.1/32 |
| Fence | 18/49/63 |
| Effect to fence | 57/152/219 |
| Total | 120/284/520 |

**item5d, 600 s**, load 10.95 → 12.63, swap 5815.88M → 7047.94M.
Programme PASS, indicative True. Completed
41.2 fps, worst active 10 s 7.5.
Tick 39.6 Hz, worst 6.3, tick p95 38.1 ms,
backlog growing True. Tool/physical p95 492/347 ms,
first/subsequent 174/407 ms. Lost 0, unexplained 59,
stale 684 of 24,331. After 120 s, renderer/GPU/main/sidecar/V8
used slopes +0.7/+0.6/-3.2/+2.1/+8.8 MiB/min.

| Drawn tiles | Units | Install p50/p95 ms |
|---|---:|---:|
| 0–49 | 410 | 5.1/19.6 |
| 50–99 | 595 | 9.0/21.9 |
| 100–149 | 449 | 10.2/25.5 |
| 150–199 | 220 | 14.5/65.0 |

Cuts in contact, p50/p95/p99 ms.

| Stage in ms | item5d (33) |
|---|---:|
| Input to tick | 24/338/340 |
| Applying tick | 25/125/132 |
| To effect tick | 0/0/1077 |
| Effect to send | 14.8/64/98 |
| Of which credit wait | 11.9/60/91 |
| Later unit drawn | 0/0/0 |
| IPC | -9.4/5.0/12.1 |
| Decode | 1.1/1.6/2.1 |
| Band worker | –/–/– |
| First surface | 5.4/51/66 |
| First pose | 10.1/17.5/20 |
| Install | 7.2/23/26 |
| Prepared to frame | 0.9/4.4/9.1 |
| Apply to frame | 23/110/117 |
| Frame to submit | 2.9/28/30 |
| Fence | 24/63/70 |
| Effect to fence | 59/202/229 |
| Total | 151/507/1180 |

**Still fails.** In the 150–199 bin the first pose was 16.2/24.9
and 11.6/20.2 ms, respectively. The second run's native pia took
1.7/2.2 ms and tile writes 1.2/5.8 over 142 samples. The 151 measured
surface rays took 8.9/16.0. The first surface took 25.3/187.2, of
which head geometry could take 197.8 ms at p95 on units with head
work. The measured install still grows with the cut and no speedup
can be inferred at these loads. The two changes above address redundant
work within the posed surface. Reducing the remaining cost needs
a local index for moving ray tests, an exact incremental weld of a
source sheet through connected head cuts, and a way to prove that a
coupled edge cannot reverse before skipping any part of its ordered
sweep. Keep worker-first as the normal selection.

**Outstanding inputs and completed content.** The following are the
A13 receipts above, with one episode prefix and sequence per class.
Re-read the command rows from the checksum-verified A13 archive.
The two columns of counts are A4 / directed response, respectively.
A response can have independent hand-card evidence. An unobservable
action does not become a successful latency observation.

| Evidence and action | 1440×900 | Example | 1050×720 | Example |
|---|---:|---|---:|---|
| Hidden mesh, steer | 5/5 | 9f86cc08.6887 | 7/7 | 1feffaac.6540 |
| Hidden mesh, move | 0/0 | — | 7/7 | 1feffaac.6079 |
| Hidden mesh, exchange | 2/0 | 9f86cc08.7001 | 5/0 | 1feffaac.6760 |
| Hidden mesh, withdraw | 0/0 | — | 1/1 | 1feffaac.11103 |
| Tip off screen, steer | 1/0 | 9f86cc08.4750 | 3/0 | 1feffaac.5222 |
| Tip off screen, move | 1/0 | 9f86cc08.5426 | 0/0 | — |
| Effect without matching pose, apply | 4/4 | 9f86cc08.4134 | 3/3 | 1feffaac.4633 |
| Effect without matching pose, steer | 0/0 | — | 2/2 | fc2fecbe.6858 |
| No directed stroke or field effect, apply | 0/2 | 9f86cc08.2886 | 0/1 | 1feffaac.8861 |
| Total | 13/11 | | 28/21 | |

The seven unmatched bipolar applies each delivered about 0.125 J
on their first tick. They moved by less than 0.0004 mm then. The
trace has no visible heat-dose acknowledgement for that tick. A
later `NO_ELECTRODE_HEAT_DELIVERED` cannot excuse a prior pulse.
Both unmatched CUSA steers first reported
`NO_TISSUE_IN_CUTTING_REGION` and ended at the force limit.
The response-only misses first reported no tissue for the CUSA,
below cutting load for the scissors (9f86cc08.8594), and positive
energy on the bipolar. A4 has a change in these cases, but a passive
tip correction cannot satisfy the directed stroke. Off-screen and
hidden tools need a positive visibility test or a matching hand
card. Absence of either remains unexplained. A field acknowledging
the actual delivered energy beside the tool would need a presented
state keyed by command and revision. Do not infer that display from
electrical input alone.

The original stale count still includes a newer queued geometry
demand, a pending wall or pial update, or a later field received more
than a median frame interval before submission. It can count a fully
matched earlier pose and wall. The new independent content audit in
`scripts/native_session_budget.py --stages` compares each completed
frame with the latest fully installed unit strictly before its start,
on one renderer clock, within the same episode. The start of a frame
precedes its submit and fence. A newer upload during that interval
does not change the target. A late worker or decode alone cannot set
a target. The audit counts an older pose, an older admitted field,
an older wall than the publisher required for that unit, or still
pending liquid. It separately records equal-time stamps, missing
readings, walls ahead of poses and initial frames before any eligible
unit. No earlier gate, reason or denominator changed. The first
and last command rows are included in the new unmatched breakdown.

**item6, 600 s**, load 15.38 → 11.71, swap 7490.50M → 7052.94M.
Programme PASS, indicative True. Completed
41.1 fps, worst active 10 s 24.2.
Tick 40.0 Hz, worst 12.8, tick p95 35.7 ms,
backlog growing False. Tool/physical p95 309/370 ms,
first/subsequent 199/380 ms. Lost 0, unexplained 47,
stale 458 of 24,476. After 120 s, renderer/GPU/main/sidecar/V8
used slopes -38.8/-1.1/-5.0/+1.0/-2.0 MiB/min.

| Drawn tiles | Units | Install p50/p95 ms |
|---|---:|---:|
| 0–49 | 439 | 4.9/16.6 |
| 50–99 | 382 | 13.3/23.1 |
| 100–149 | 280 | 13.2/28.2 |

Cuts in contact, p50/p95/p99 ms.

| Stage in ms | item6 (21) |
|---|---:|
| Input to tick | 13.6/64/184 |
| Applying tick | 29/74/124 |
| To effect tick | 0/0/0 |
| Effect to send | 14.8/79/89 |
| Of which credit wait | 12.6/75/86 |
| Later unit drawn | 0/0/0 |
| IPC | -0.5/2.4/2.6 |
| Decode | 1.1/1.3/1.5 |
| Band worker | –/–/– |
| First surface | 10.8/37/38 |
| First pose | 11.3/16.7/24 |
| Install | 11/17.7/28 |
| Prepared to frame | 1.6/6.7/15.7 |
| Apply to frame | 37/85/97 |
| Frame to submit | 3.2/4/32 |
| Fence | 28/65/76 |
| Effect to fence | 92/185/208 |
| Total | 173/255/262 |

**item6.** Of 24,476 completed frames, 24,476
had an eligible unit, 24,401 showed current content and
0 were behind (0 pose,
0 field, 0 wall, 0
liquid, causes may overlap). 0 preceded the first
eligible unit, 75 were unproven, 2,853 tied a
ready stamp and 0 showed a wall ahead of the pose.
On explicit stale flags the earlier comparison found
458 matched pairs, 0
older walls and 0 missing wall readings.

| Meter | Action | Reason | Count | Example |
|---|---|---|---:|---|
| A4 | steer | effect without a matching pose change | 1 | 7dbd1603.4147 |
| A4 | apply | effect without a matching pose change | 3 | 7dbd1603.4274 |
| A4 | move | hidden mesh | 9 | 7dbd1603.5906 |
| A4 | steer | hidden mesh | 15 | 7dbd1603.5944 |
| A4 | exchange | hidden mesh | 11 | 7dbd1603.6158 |
| A4 | move | tip off screen | 6 | 910d1d0a.5857 |
| A4 | grasp | tip off screen | 1 | 910d1d0a.5971 |
| A4 | steer | tip off screen | 1 | 910d1d0a.8125 |
| response | steer | effect without a matching pose change | 1 | 7dbd1603.4147 |
| response | apply | effect without a matching pose change | 3 | 7dbd1603.4274 |
| response | move | hidden mesh | 9 | 7dbd1603.5906 |
| response | steer | hidden mesh | 15 | 7dbd1603.5944 |
| response | move | tip off screen | 2 | 910d1d0a.8082 |

Of the 75 unproven frames, 42 lacked the required wall revision in
the retained publisher batches and 33 lacked an admitted field stamp.
The number behind is a lower bound. The original accounting gate and
stale gate both fail. The first and last records are not a transcript
of every intermediate physics tick. The earlier 13/28 and 11/21
counts above have not been reclassified. This run uses the same
binary as item 1. The desktop build, 470 main, 1,111 renderer, 893
viewer and 16 budget tests passed.

**Quiet-start confirmation, December 21.** In two uninterrupted
measurement slots, the tool's first physical contact was drawn at
91/258 and 105/300 ms p50/p95 after the engine produced the change.
During a cut already in contact this took 87/571 and 99/206 ms.
Each measured wall change had a completed draw with its own pose.
Later draws never had to take its place in either contact-cut sample.
Waiting for the next frame after installation met the 8 ms target,
but the direct build stalled the interaction. Keep the A13 worker-first
path as the default. The opt-in direct path fails the 50 ms contact-cut,
80 ms first-contact and 25 ms fence targets at both sizes.

The two hidden mixed runs used `native-first-surface`, one outstanding
unit, seed 20261203, no recording, on a private export of pushed
`b1d75607a70eb18799cc0aaaa75fd4f9221e7f0a`. The fresh native SHA-256 was
`f9a4dd401cc1151a16bf47c3d845b3ebef42fc405168d2c0386eaa465988e956`.
All 123 gravity and rigid tests passed there, build load 3.59 → 3.51,
swap zero. The implementation check passed TypeScript, Vite, 470 main,
1,111 renderer, 893 viewer and 16 session budget tests. Both launches
waited for load below 3. Both harnesses saw initial load at most 4 and
swap at most 2,048 MiB. They were the only active measurement job.
Quiet describes the starting conditions. Load subsequently rose.

The requested 600 s ran for 603.5 and 649.0 wall seconds including
the ends of outstanding commands. At 1050 the last exchange of the
left instrument timed out after 90 s. That part ran at 40 ticks/s
and 67.2 fps. The full measured interval is included. Both programmes
had complete terminal tick and fence coverage and all three Resets.
The budget script checks **every** active 10 s window. The harness's
own window series below is a separate reading. RSS slopes are
renderer/GPU/main/sidecar in MiB/min over the budget's 573.5 / 619.0 s
span and independently after 120 s of warm-up. The latter fits use 98
and 107 samples. Both meet the post-warm-up slope limit. The first
budget still fails and the rising V8 and backing series at 1440 rule
out treating a decline in resident memory as proof of bounded storage.

Clock and stage values are p50/p95/p99 ms with counts in parentheses.
Physical effect starts at the first effect tick's end for first
contact and at the input during ongoing contact. A4's separate gate
continues to count the full input-to-drawn interval.

| Gate or measurement | 1440 × 900 | 1050 × 720 |
|---|---:|---:|
| Before and after, load and swap MiB | 2.88, 0.00 → 6.04, 0.00 | 2.88, 0.00 → 2.45, 0.00 |
| Harness start → end, same units | 3.07, 0 → 6.40, 0 | 2.92, 0 → 2.49, 0 |
| Quiet by harness | Yes | Yes |
| Hidden, recording off | PASS | PASS |
| Programme, active s | PASS, 588.6 | PASS, 635.0 |
| Tick p95 ms | 31.8 FAIL | 36.9 FAIL |
| Ticks/s, overall / worst active 10 s | 36.5 / 3.7 FAIL | 38.6 / 18.8 FAIL |
| Backlog trend, ticks/min | 60.69 FAIL | -0.95 PASS |
| Completed fps, overall / worst active 10 s | 36.6 / 6.0 FAIL | 44.2 / 12.6 FAIL |
| A4 matched / all, p95 ms | 323 / 478, 1552.4 FAIL | 343 / 514, 1636.3 FAIL |
| Lost / unexplained A4 / unexplained response | 0 / 12 / 5 FAIL | 0 / 22 / 16 FAIL |
| Original stale flag, count / frames | 645 / 21857 FAIL | 639 / 28396 FAIL |
| Content stale / unproven | 0 / 36 | 0 / 76 |
| RSS slopes over budget sample | +32.0/+4.7/-8.4/-28.8 FAIL | -104.0/-8.2/-18.2/-62.5 PASS |
| RSS slopes after 120 s | -22.2/+8.8/-23.5/-5.2 | -147.1/-7.1/-24.7/-76.1 |
| V8 used / backing after 120 s | +45.9 / +93.2 | -6.8 / -18.2 |
| Sampled app peak MiB | 4644.8 PASS | 4497.1 PASS |
| Tool response from input | 71.7/505.4/2757.4 (346) | 70.3/362.2/620.1 (351) |
| Physical effect | 141.6/623.6/1552.4 (101) | 129.4/415.5/575.2 (119) |
| First contact from effect tick | 91.3/258.0/830.6 (24) | 104.9/299.9/323.7 (39) |
| Already in contact from input | 158.0/646.4/1912.0 (77) | 146.6/437.0/654.3 (80) |
| Approaching cut from effect tick | 88.4/258.0/830.6 (20) | 101.2/299.9/323.7 (33) |
| Cut in contact from effect tick | 86.8/571.4/1308.1 (35) | 99.3/206.3/250.3 (46) |
| Cut in contact from input | 129.0/707.2/1552.4 | 146.6/297.4/575.2 |
| Overall | FAIL | FAIL |

The stage table compares cuts made in contact against the [earlier
A13 sessions](27-install-proportional-to-change-a13.md#install-proportional-to-change-a13-december-20) on
`06170332` (native `47c1ea0a`, load 4.98 → 5.02 / 4.84 → 3.93, swap
887 MiB). The cases differ in work, pin and load. Stage intervals
overlap and IPC estimates include clock alignment error. Credit wait
falls inside effect to send. First surface, pose and install overlap
apply to frame. Prepared to frame starts when the viewer's data are
ready. The GL transfers still count in submission.

| Stage in ms | A13 1440 (30) | A13 1050 (33) | A14 1440 (35) | A14 1050 (46) |
|---|---:|---:|---:|---:|
| Input to tick | 17.2/39.2/41.4 | 26.0/56.8/263.5 | 23.4/118.0/236.0 | 25.6/62.6/395.4 |
| Applying tick | 15.3/80.0/84.3 | 16.6/60.6/91.8 | 17.6/133.8/174.0 | 23.3/58.1/110.3 |
| To effect tick | 0.0/0.0/0.0 | 0.0/0.0/0.0 | 0.0/0.0/0.0 | 0.0/0.0/0.0 |
| Effect to send | 3.5/49.1/64.3 | 11.2/37.7/63.1 | 8.6/181.9/465.6 | 15.6/68.7/94.2 |
| Of which credit wait | 0.0/44.1/59.9 | 8.7/35.0/60.5 | 3.0/179.8/458.9 | 13.2/63.0/89.5 |
| Later unit drawn | 0.0/66.1/86.2 | 0.0/180.9/214.5 | 0.0/0.0/0.0 | 0.0/0.0/0.0 |
| IPC | -2.4/5.1/9.0 | -0.9/3.8/9.6 | -0.9/45.0/64.1 | -1.7/6.0/6.9 |
| Decode | 1.0/1.4/1.8 | 1.0/1.2/1.3 | 1.1/3.3/3.5 | 1.1/1.8/1.9 |
| Band worker | 10.5/51.7/71.2 | 6.4/40.4/63.8 | – | – |
| First surface | – | – | 8.0/218.4/255.2 | 8.4/33.0/56.9 |
| First pose | – | – | 8.8/143.4/228.3 | 15.1/41.7/43.2 |
| Install | 8.3/15.7/18.7 | 6.5/23.0/24.5 | 9.0/48.2/75.5 | 8.8/21.4/25.1 |
| Prepared to frame | – | – | 0.9/6.7/6.9 | 0.9/5.3/10.1 |
| Apply to frame | 35.8/85.2/103.6 | 37.0/75.8/94.7 | 34.2/446.6/613.6 | 45.8/85.2/109.2 |
| Frame to submit | 2.6/15.3/22.8 | 2.5/27.1/29.2 | 2.7/29.4/34.3 | 3.2/25.0/29.4 |
| Fence | 21.2/37.9/39.6 | 19.3/42.4/43.5 | 36.1/104.9/139.6 | 22.3/65.9/94.1 |
| Effect to fence | 91.0/168.6/174.3 | 87.9/283.4/296.6 | 86.8/571.4/1308.1 | 99.3/206.3/250.3 |
| Total | 127.2/210.2/217.0 | 133.2/338.8/370.0 | 129.0/707.2/1552.4 | 146.6/297.4/575.2 |

**Install and delivery.** Units with wall work grouped by drawn tile
count. The times here are p50/p95 ms. The last two columns include
the synchronous work before install on each unit.

| Tiles | Units 1440 / 1050 | Install 1440 | Install 1050 | Surface + pose + install 1440 | Same 1050 |
|---|---:|---:|---:|---:|---:|
| 0–49 | 490 / 345 | 4.1/18.1 | 4.7/18.6 | 11.5/35.3 | 15.4/32.3 |
| 50–99 | 564 / 369 | 6.9/17.7 | 5.9/17.6 | 25.4/46.2 | 19.3/46.6 |
| 100–149 | 305 / 287 | 8.8/31.2 | 7.1/23.9 | 28.6/87.1 | 29.6/75.9 |
| 150–199 | 132 / 356 | 23.9/44.5 | 9/23.7 | 53.4/131.5 | 46.2/89.8 |
| 200–299 | 58 / 317 | 39.4/67.6 | 11.8/28.4 | 99.6/136.2 | 59.9/117.0 |
| ≥300 | 141 / – | 28.8/65.8 | – | 137.1/436.4 | – |

The distinction between drawing quickly after installation and getting
to installation matters here. At 300 or more tiles the first 1440 pose
alone took 76.1/160.9 ms p50/p95 and the first surface 31.8/216.7 ms.
Credit still waits for submission of the preceding draw. A later
publication taking the place of a cut stopped contributing to the
measured tail. Moving the full guard to the caller made this a poor
trade for a large cavity.

In the 1440 run a late 22.2 s cut at B had 9.5 completed fps and
9.1 ticks/s, with tick p95 309.4 ms. The following 7.3 s cut back at
A had 40.7 ticks/s and just 10.9 fps. The slowest tick, 509.9 ms,
occurred during an exchange within the preceding fluid phase. In the
1050 run a 13.9 s cut back at A had 15.3 fps and 21.4 ticks/s, tick
p95 86.5 ms. These are whole recorded phases. They show delays
in both the simulation and the display.

| Other harness checks | 1440 × 900 | 1050 × 720 |
|---|---:|---:|
| Worst harness window fps, ticks/s | 8.6, 4.57 FAIL | 13.1, 20.17 FAIL |
| Field or card p95 ms / unexplained | 1066.8 / 5 FAIL | 712.3 / 15 FAIL |
| Tip p95 ms / unexplained | 1251.4 / 18 FAIL | 1654.6 / 23 FAIL |
| Retained removal, hold, liquid and Reset | PASS | PASS |
| Further growth after return | NOT MEASURED | PASS |
| Hard impact / drill | PASS / PASS | NOT MEASURED / NOT MEASURED |
| Mixed liquid / bleeding | PASS / PASS | PASS / PASS |

The first session measured 4,379 drilled sub-samples in 33 cells
and six force-limit rows. The second lacked the rotary and impact
evidence. The hidden vessel target led to 44.324 and 33.304 mm³
of bleeding. Its scene lookup is unavailable to a user.

**Carrying revision and input evidence.** Of 16,829 and 21,093
published units, 16,817 and 21,085 had a completed draw at that pose.
Each of the 12 and 8 exceptions came after the last drawn pose in
an episode ending at Reset. These include deformation and liquid.
They remain unproven. Every wall change (1,690 and 1,673) had its
own draw. Wall and pose agreed on all 21,857 and 28,358 comparable
frames. In 38 additional frames at 1050 the publisher unit was
unavailable. The independent audit asks which complete update was
ready strictly before frame start. The older stale flags include
newer pending demands and remain in the gate.

The tables give counts and an example episode prefix and command
sequence per class. The bipolar apply examples delivered 0.125 J
on the first tick. An unmatched steer at 1050 instead began with
`NO_ELECTRODE_HEAT_DELIVERED` and ended at the contact force limit.
Neither proves an on-screen response. The CUSA steer at sequence
9644 in that run moved 0.125 mm below cutting load, with no matching
fenced pose inside its command window. No additional geometry row is
needed. A visible per-command energy acknowledgement and explicit
visibility of the tool or hand card are still missing evidence.

**final1440.** Of 21,857 completed frames, 21,857
had an eligible unit, 21,821 showed current content and
0 were behind (0 pose,
0 field, 0 wall, 0
liquid, causes may overlap). 0 preceded the first
eligible unit, 36 were unproven, 4,520 tied a
ready stamp and 0 showed a wall ahead of the pose.
On explicit stale flags the earlier comparison found
645 matched pairs, 0
older walls and 0 missing wall readings.

| Meter | Action | Reason | Count | Example |
|---|---|---|---:|---|
| A4 | steer | effect without a matching pose change | 1 | e06dc9bf.4625 |
| A4 | apply | effect without a matching pose change | 2 | e06dc9bf.4768 |
| A4 | move | tip off screen | 7 | e06dc9bf.5551 |
| A4 | steer | tip off screen | 1 | 9e4c8f36.3380 |
| A4 | steer | hidden mesh | 1 | 9e4c8f36.5402 |
| response | steer | effect without a matching pose change | 1 | e06dc9bf.4625 |
| response | apply | effect without a matching pose change | 2 | e06dc9bf.4768 |
| response | move | tip off screen | 1 | 9e4c8f36.5165 |
| response | steer | hidden mesh | 1 | 9e4c8f36.5402 |

**final1050.** Of 28,396 completed frames, 28,395
had an eligible unit, 28,319 showed current content and
0 were behind (0 pose,
0 field, 0 wall, 0
liquid, causes may overlap). 1 preceded the first
eligible unit, 76 were unproven, 5,320 tied a
ready stamp and 0 showed a wall ahead of the pose.
On explicit stale flags the earlier comparison found
639 matched pairs, 0
older walls and 0 missing wall readings.

| Meter | Action | Reason | Count | Example |
|---|---|---|---:|---|
| A4 | exchange | hidden mesh | 5 | fc19454d.3627 |
| A4 | steer | hidden mesh | 7 | fc19454d.3867 |
| A4 | steer | effect without a matching pose change | 5 | fc19454d.8492 |
| A4 | apply | effect without a matching pose change | 2 | fc19454d.8808 |
| A4 | steer | effect without a fenced pose in its command window | 1 | fc19454d.9644 |
| A4 | move | tip off screen | 2 | c82fbfed.3395 |
| response | apply | no directed stroke or field effect | 1 | fc19454d.2911 |
| response | steer | hidden mesh | 7 | fc19454d.3867 |
| response | steer | effect without a matching pose change | 5 | fc19454d.8492 |
| response | apply | effect without a matching pose change | 2 | fc19454d.8808 |
| response | steer | effect without a fenced pose in its command window | 1 | fc19454d.9644 |

**Why a healthy tick can still leave the field below 30 fps.**
The following comparison starts at 170 s and ends just before
300 s on the session clock at 1440. In the quiet confirmation
the engine finished 5,202 ticks in 130 s (40.02/s, p50/p95
7.81/27.38 ms). The renderer finished 3,256 frames (25.05/s),
representing 3,118 poses. The full interval includes the slower
parts of the cuts. It is not uniformly a 10 ms p95 tick interval.

Every one of the 3,118 units indexed by producing tick in this
interval carried fresh deformation, pia and liquid rows. 2,955
had no new material boundary row. The 3,117 decoder spans starting
inside the interval report 14,034,175 changed displacement rows of
14,248,730 (98.5%). This establishes persistent motion at the
published cadence. These rows do not name a region that failed to
rest or establish what happened in each of the 5,202 individual
ticks. Deformation alone accounted for 380.2 MiB of payload, liquid
2.6 MiB, liquid species 5.8 MiB, temperature 1,583.1 MiB. The
record-decode stage across families took just 2.8 ms/s.

Most of the measured page time went into preparing the current pose
even on stretches without cuts. In 3,118 preparations the median
wall contained 201 tiles and 59,064 vertices. The stage includes
the ordered edge guard over the rim and tiles, sheet reconstruction,
corrections, wet bounds, clot and liquid slabs. It does not isolate
each part. The lighting reply has no separate elapsed-time row.
The timed session did not run per-pass GPU queries. Those results
above come from separate cut diagnostics. In particular, 535.7 of
the 758.6 ms/s from submit to observed fence overlapped first
surface, direct pose, liquid record or viewer install. Charging all
758.6 ms/s to GPU rendering would overstate what the trace establishes.

On the application clock, 200 first surface builds occupied 29.5 ms/s.
The texture stage cost 7.9 ms/s. The separate liquid record took
1.1 ms/s, drawing the liquid surface and floor took 72.5 ms/s of
viewer work, the film stage 18.5 ms/s and the surface ray 45.2 ms/s.
Stage intervals can nest. The unit receipt-to-credit interval of
864 ms/s is elapsed time, including waits.

The strongest evidence comes from periods with zero first surface
builds. At 200–220 s, 800 ticks took 12.56 ms p95 and the display ran
at 25.7 fps. At 250–300 s there were 2,000 ticks at 8.61 ms p95,
27.1 fps, 1,354 fresh pose preparations at 212 tiles (471.6 ms/s),
and 1,355 installs (228.1 ms/s including 88.6 for the liquid surface
and floor). Nearly all of the 6.82 million displacement rows in this
last interval changed. A region staying awake after a rejected settle
would explain this continued demand for new poses. It takes only a
change of displacement to trigger the work even when the topology
stays fixed. The evidence establishes the renderer cost at the observed
publication rate. Identifying the particular solve responsible requires
an engine trace with region identities.

**Earlier renderer on the same engine.** For one hidden 1440 run,
only `desktop/src` came from `06170332`. The rest came from the same
`b1d75607` export, including the binary and Electron. The isolated
harness capped the 600 s mixed programme at 310 s without rescaling
its schedule (seed 20261203, measured 310.015 s). Load 4.89 → 5.84,
harness 4.59 → 6.17, swap 0 → 0 MiB. This comparison is indicative.
The earlier renderer completed 5,059 frames at 38.92 fps over the
same 170–300 s interval with 5,200 ticks at 23.26 ms p95. **The
direct A14 path was slower by 13.87 fps.** Repeated draws of the
same pose accounted for part of this (1,469 versus 138). Even the
number of distinct poses drawn fell from 3,590 to 3,118, or from
27.62 to 23.98 per second. In the 250–300 s stretch both had zero
wall builds and the earlier renderer completed 38.44 fps.

The engine accepted different actions in real time. A vessel blocked
the earlier renderer's return cut at step g. Its 3,622 published units
had a smaller median drawn wall (166 tiles and 49,316 vertices).
Both sessions reached bleeding. Liquid was drawn on 1,636 of 5,059
earlier frames and 3,134 of 3,256 direct frames during the interval.
Workload and machine load limit how much of the difference can be
attributed to the six commits. The paired run tests their combined
effect with the direct path selected. A matched replay isolating each
change and a second size pairing are NOT MEASURED.

Earlier pose time includes the worker, which can run concurrently
with the display. Its reported compute time was 18.9/23.9 ms p50/p95.
A14 pays the ordered preparation on the page. With the earlier renderer
only 156.0 of 889.1 observed fence ms/s overlapped the measured page
work defined above, excluding the worker. Rows use stage start within
the interval, producer tick end for publications and fence completion
for frames. Boundary counts can differ by one. Hz is ticks per second.

| Stage, calls, ms/s, p50/p95 ms | Direct | Earlier renderer |
|---|---:|---:|
| first-surface | 200, 29.5, 23.30/43.90 | – |
| worker-surface | – | 211, 39.1, 7.70/72.50 |
| native-pose-ready | 3118, 448.9, 17.80/23.60 | 3623, 531.9, 20.20/26.20 |
| viewer-install | 3132, 226.4, 8.40/12.30 | 3627, 162.2, 5.30/7.90 |
| liquid-surface-and-floor | 3128, 72.5, 3.30/4.50 | 3627, 11.6, 0.40/0.60 |
| native-films | 6150, 18.5, 0.00/0.10 | 7119, 13.6, 0.10/0.20 |
| native-liquid-record | 3117, 1.1, 0.00/0.10 | 3623, 1.1, 0.00/0.10 |
| native-surface-ray | 941, 45.2, 6.60/7.90 | 1114, 64.3, 6.10/11.80 |
| frame-submit | 3256, 81.5, 2.70/3.20 | 5059, 108.9, 2.60/3.30 |
| frame-fence | 3256, 758.6, 28.00/46.30 | 5059, 889.1, 21.80/31.00 |
| unit-install | 3117, 864.3, 32.00/48.00 | 3623, 831.7, 30.00/40.80 |

| Start, s | Direct fps / Hz | Earlier fps / Hz | Direct pose ms/s | Earlier pose elapsed ms/s |
|---:|---:|---:|---:|---:|
| 170 | 27.6 / 38.8 | 41.6 / 40.0 | 357.7 | 555.3 |
| 180 | 22.5 / 38.5 | 39.2 / 40.0 | 386.2 | 448.0 |
| 190 | 26.9 / 42.9 | 42.1 / 40.0 | 499.8 | 480.7 |
| 200 | 25.7 / 40.0 | 42.5 / 40.0 | 510.6 | 478.8 |
| 210 | 25.7 / 40.0 | 37.9 / 39.9 | 497.5 | 401.7 |
| 220 | 24.9 / 40.0 | 38.3 / 40.1 | 499.9 | 464.5 |
| 230 | 17.5 / 40.0 | 34.5 / 39.5 | 361.4 | 358.1 |
| 240 | 19.3 / 40.0 | 37.6 / 40.5 | 364.7 | 558.7 |
| 250 | 26.8 / 40.0 | 39.0 / 40.0 | 463.4 | 646.7 |
| 260 | 26.9 / 40.0 | 38.8 / 40.0 | 468.3 | 650.6 |
| 270 | 27.1 / 40.0 | 38.6 / 40.0 | 470.6 | 652.7 |
| 280 | 27.0 / 40.0 | 38.0 / 40.0 | 474.3 | 645.9 |
| 290 | 27.7 / 40.0 | 37.8 / 40.0 | 481.3 | 572.7 |

**Image comparison.** A separate hidden harness paused the native
episode and reinstalled that exact state three ways at the same
focus. It withheld the secondary probe replies, let them finish,
then rebuilt with worker-first, earlier temporary storage, full
reductions and full redraw. These diagnostic changes were confined
to a copy of the export. This tests the first geometry independently
of how fast a worker happens to return. It does not infer latency
from a paused frame.

I opened all three fields for each view under
`a14/stills/proofFinal{cut,skull,blood}{1440,1050}/stills/` named
`NAME-{first,refined,worker}-field-SIZE.png`. Across 22 views, each
triple shared the same state ID and wall digest. Positions had zero
maximum displacement from the first draw in both later variants.
Normals, owners, indices, hidden faces and patch references matched.
The comparisons covered 291,678 vertices and 3,549,639 array entries
counting repeated viewpoints. No shader failures were reported.

The two difference columns give the largest mean absolute RGB channel
difference, largest single channel difference (0–255) and largest
percentage of pixels changing by more than eight in any channel
across each group of fields. No pixel changed by more than 32.

| Frames inspected | Size | Views | Vertices per view | Held blocks | First → refined | Refined → reference |
|---|---:|---:|---|---|---|---|
| cut | 1440 | 3 | 10603, 10619 | 30 | 0.00001 / 5 / 0.000000% | 0.00000 / 0 / 0.000000% |
| skull | 1440 | 6 | 18300 | 37 | 0.00007 / 9 / 0.000045% | 0.00003 / 9 / 0.000045% |
| blood | 1440 | 1 | 3478 | 0 | 0.00000 / 0 / 0.000000% | 0.00007 / 11 / 0.000722% |
| cut | 1050 | 3 | 6917 | 18 | 0.00000 / 1 / 0.000000% | 0.00000 / 0 / 0.000000% |
| skull | 1050 | 6 | 18300 | 37 | 0.00004 / 1 / 0.000000% | 0.00014 / 12 / 0.001396% |
| blood | 1050 | 3 | 5336 | 0 | 0.00000 / 0 / 0.000000% | 0.00000 / 0 / 0.000000% |

- `contact`, `above`, `profile` show the shaft in the cut, then
  the pink base and the uneven inside wall after withdrawal. The
  shaft and edges stayed put. In full app pairs the transient
  “Removed tissue” and “Withdrawn” notices cleared, moving the left
  controls. Up to 2.33% of app pixels differed by more than eight.
- The intact D2 edited start provided `pool`, `pool-oblique`,
  `vessel`, `island`, `flap`, `overview`. The bore walls, square
  island, narrow kerf and dark triangular gap under the turned edge
  agree. A clear pool contained 79.875 mm³ at both sizes. A glossy
  red body in the adjacent opening had inflow and 97.66% / 97.60%
  blood in 156.85 / 156.17 mm³.
- In the separate free-steering scissors exercise the same
  `wound` view was obscured by the flap at both sizes. In the
  smaller window `wound-oblique` reveals a small glossy surface
  next to the flap, and `wound-side` looks into the rim. None
  resolves a free stream. The paused wound row reported an open
  source at 77.17 mm³/s in each run, with 823.4 / 828.0 mm³ bled.
  No anatomy was hidden to get a clearer picture.

**Allocations during cuts.** Two separate 160 s sampling runs on
the confirmation build include collected objects and use the four
available start/end page profile pairs per size during cut and held
cut. Module attribution uses source maps and the allocating stack.
Rows show selected owners. Workers contribute only where both
endpoints were sampled. A zero in a short inspection sample means
no sampled increment. These rates are separate from retained growth.

| Diagnostic | Load | Swap MiB |
|---|---:|---:|
| alloc1440 | 13.20 → 8.39 | 0.00M → 0.00M |
| alloc1050 | 8.39 → 4.98 | 0.00M → 0.00M |
| stills-proofFinalcut1440 | 6.34 → 9.08 | 0.00M → 0.00M |
| stills-proofFinalcut1050 | 14.54 → 18.44 | 0.00M → 0.00M |
| stills-proofFinalskull1440 | 9.08 → 6.83 | 0.00M → 0.00M |
| stills-proofFinalskull1050 | 18.44 → 12.69 | 0.00M → 0.00M |
| stills-proofFinalblood1440 | 6.83 → 14.54 | 0.00M → 0.00M |
| stills-proofFinalblood1050 | 12.72 → 12.17 | 0.00M → 0.00M |

| Allocation, MiB/min unless marked | alloc1440 | alloc1050 |
|---|---:|---:|
| Page seconds | 36.94 | 36.96 |
| Page total | 11326.1 | 10824.2 |
| materialBoundarySurface.ts | 3295.3 | 2813.0 |
| nativeCorticalMotion.ts | 865.2 | 822.6 |
| modeled-volume.ts | 1300.3 | 1100.4 |
| VolumeRenderer.ts | 270.7 | 291.9 |
| operativeSourceScene.ts | 588.3 | 660.9 |
| acceptedSurfaceMotion.ts | 549.3 | 413.4 |
| exposureAnatomy.ts | 285.1 | 614.4 |
| materialBoundaryCore.ts | 22.2 | 24.6 |
| nativeFrontTiles.ts | 206.8 | 211.7 |
| nativeSampleSurface.ts | 303.8 | 248.9 |
| cavityTissue.ts | 506.1 | 511.1 |
| nativeMaskRows.ts | 66.0 | 63.1 |
| Lighting seconds | 28 | 28 |
| Lighting | 40.6 | 38.0 |
| Inspection seconds | 20.5 | 11.3 |
| Inspection | 570.2 | 0.0 |

The lighting worker is small. The page still allocates 11.1 and
10.6 GiB/min, above the 1 GiB/min target and the previous A13
sample. The leading owner in each run is the material surface.
Moving preparation onto the page did not remove that work.

**Replay identity.** All nine local recordings reproduced their
expected digests exactly with six workers on the confirmation binary.
No law overrides or rebaselines were used. These checks cover the
recorded laws and actions. The two live sessions exercise additional
actions and the current defaults.

| Replay | Expected and observed digest | Load | Swap MiB |
|---|---|---:|---:|
| `94347450` | `sha256:c7b0d883a4bf9c6ab773213d186faa3ec995c1bc68013d6a167bb1a1224002e8` | 4.98 → 5.23 | 0 → 0 |
| `02d3d177` | `sha256:1e624a95ac47c8861fa4b5c9fb29a65f08460eea793c8ba786b2c793e9085378` | 5.23 → 5.55 | 0 → 0 |
| `4c1647b9` | `sha256:93f1938e8ba7f29100bd2dc36eb643122e5591ac7ebc584576947ababc235756` | 5.55 → 5.61 | 0 → 0 |
| `cea67453` | `sha256:1f0512dce9a7129230459a45dd807380621756152739d4c4cffa65adbcc1543e` | 5.61 → 6.12 | 0 → 0 |
| `afa3872c` | `sha256:c2a73c18a9fb9a969cb0e1b8a33b47bd771122146cc57bb9eb091d148cf68481` | 6.12 → 6.50 | 0 → 0 |
| `bda8d72f` | `sha256:3b1edce23661638714451bc9cb2b27ffb26bb2c97d065be03fb48d444c14452e` | 6.50 → 6.76 | 0 → 0 |
| `cafb93a8` | `sha256:15188e4025e2420d13c9fe500b65a001a1f401e59f20d13fdc8966129f983625` | 6.76 → 6.61 | 0 → 0 |
| `c61b8715` | `sha256:f9872c3cdfccc16dd653e631811736b806f1e7fd794f121d57aef73359030766` | 6.61 → 5.29 | 0 → 0 |
| `830c7a06` | `sha256:96225e068fb340707f80e114fd873888218b02d564922a77964cdbedfc37f57d` | 5.29 → 5.94 | 0 → 0 |

**Decision.** The earlier frame-rate result does not hold on this
combined build with the direct path. Keep worker-first as the default.
Preserve the exact signed surface and submission ordering. Next, run
the ordered edge guard ahead on a worker with persistent interpolation
stencils and revision-checked replies. Reuse results only where all
source values and neighbours are unchanged. Measure the wet sheet and
floor independently, cache identical contributions and check whether
unchanged temperature rows can stay resident. Verify these changes on
the same recorded actions and liquid states before another live test.
None of this calls for a change in physics or a coarser field.

The local receipts are in `testcases/outputs/sandbox-20261220/a14/`
under `final1440`, `final1050`, `pair1440`, `stills`, `alloc1440`,
`alloc1050` and `replays`. Compression, checksum verification and
external archiving remain pending.
