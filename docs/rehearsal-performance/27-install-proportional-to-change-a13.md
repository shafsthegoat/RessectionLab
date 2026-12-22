# Rehearsal performance · Install proportional to change (A13, December 20)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Install proportional to change (A13, December 20)

An operator can keep moving the tools and see the cavity develop
through late cuts with fewer long frame gaps. Both hidden ten-minute
runs stayed above 30 completed frames per second in every active
ten-second window. Contact still feels late. At the 95th percentile
the first change appeared about a quarter second after the engine
produced it, and a further input in contact took over a third of a
second. These runs were indicative. The confirmation table below gives
the loads, swap and both clocks.

Hidden native Sandbox on PTNT_9458, seed 20261203. One ordered installation
credit. The initial export was `d4f2601b`, built in a private source export
as `_physics_cpp` SHA-256 `9803d9ba`. Measurements below use this build and
1440 × 900 unless specified. Each load pair is the one-minute load at
start and end. Swap is used MiB. A12's [last two sessions](26-main-thread-work-proportional-to-change-a12.md#main-thread-work-proportional-to-change-a12-december-20)
used `153063a3`, load 5.29 → 5.01 and 4.41 → 6.48, swap 895 throughout.
They are historical comparisons. The larger run also had a physics backlog.

**Deformation.** The [viewer paths and switches](../../desktop/src/viewer/README.md)
retain the same source data, clipping and visible passes. These are the
remaining dependencies of the six operations.

| Quantity | Why the serial calculation ran | Native installation |
|---|---|---|
| Band and rim | The rim supplied posed positions to the patch and queries. | Static rest vertices read the eight filtered corners and analytic inverse-transpose normal in the vertex shader. Ray and inspection requests resolve CPU mirrors on demand. |
| Slivers | A later edge can read a correction from a different tile earlier in the same sweep. | A resident worker keeps ordered edge stencils and runs the coupled sweeps. Every copy of a corrected point projects the final bend at the stored foot and limit in the shader. Independent parallel edge clamps would change the surface. |
| Wall films | The serial path revisited the wall for moving wound sites. | Small ordinary lists feed the rest-space spot, streak, density and clot functions in the vertex shader. A larger or unsupported list still takes the complete spatial calculation. |
| Registered pia | Indexed source normals include neighbours hidden by a cut. The weld blends the packet over twelve rings. | The worker computes the weld. Changed vertex rows and indexed normals still update a CPU mirror. Colour and depth use the same displacement and barycentric patch lookup. |
| Wet coating | Wet-cell choice, shared seam means and gravity extrema depend on posed triangles. | The shader displaces and lifts wet faces and evaluates gravity tint and ripple coordinates. The CPU retains coverage, means, extrema and the normalized height for a span below 0.01 voxel. |
| Accepted surfaces | Raw registration withholds signal outside the mask. Guarded residuals use a different C1 stencil. | The existing vertex and depth shaders read residuals from the other end of the cortical atlas. An unchanged support and mask keep the raw flag. Nonidentity raster and explicit vessel attachments retain their own paths. |

The common atlas uploads merged dirty row spans. A single texture is
not a single GL call. Support changes, liquid probes and coupled protection
still require work beyond a sub-upload. `native-pose-ready` times the
additional worker round trip, included in end-to-end latency. The original
`worker` stage still measures the material band.

The first 160 s CPU profile (load 5.16 → 8.39, swap 895, indicative)
spent 49 ms/s of cut time in main-thread band pose and 28 in accepted
surfaces (A12 recorded 130–163 and 34–37). In 326 edits at 50–99
drawn tiles the guard took 3.7/5.6 ms median/p95 in the worker and
4.8/10.4 ms through delivery. There were 102 older admission attempts.
At revision 3253 an already credited 3252 replaced the pending request.
The eventual install took 3658 ms including the wait. The tool and effect
p95s were 829 and 619 ms. The live admission check now rejects such
callbacks within that episode, preserving the successor and its credit.
The [regression](../../desktop/src/viewer/surgicalRenderer.test.mjs) also
checks Reset and preview. This profile predates the shared residual slab
and final coat shader.

**Item 1, 600 s mixed** (load 11.17 → 6.14, swap 895, indicative).
No older admission or out-of-order install. One of 21,378 unit installs
exceeded 250 ms. Completed frames averaged 46.5/s, worst active 10 s
32.2/s. Tool p95 251 ms, physical effect 320 (first 179, already touching
337). Lost/unexplained 0/2, stale 6,088/27,651. The mixed programme
passed its meter, though a bleeding attempt timed out positioning the hand.
The 120 s warm-up fit over the following eight minutes was −56.5/−8.4/−15.7/−20.4
MiB/min (renderer/GPU/main/sidecar), with live V8 +16.5. FAIL on latency,
staleness and accounting. The full-session install is still not flat.

| Drawn tiles before the edit | Edits | Main install p50/p95 ms |
|---|---:|---:|
| 0–49 | 454 | 5.7/22.6 |
| 50–99 | 359 | 8.6/24.6 |
| 100–149 | 674 | 16.6/33.1 |
| 150–199 | 358 | 11.7/34.2 |

At 150–199 tiles, guard round trip 9.6/14.7 ms, film update 2.1/10.2,
surface ray when needed 8.6/11.7, flush 3.4/4.0, liquid record 1.0/1.1.
The option for dense films is to retain the site index in the worker and
return changed attributes. The guard requires ordered neighbour reads.

Cuts already in contact, p50/p95/p99 ms. Each stage is ranked separately.
The negative IPC estimate is kept as measured across clocks.

| Stage in ms | item1 (40) |
|---|---:|
| Input to tick | 22/128/134 |
| Applying tick | 21/38/43 |
| To effect tick | 0/0/1337 |
| Effect to send | 15.2/84/96 |
| Of which credit wait | 13.5/79/93 |
| Later unit drawn | 0/56/97 |
| IPC | -0.7/5.1/9.7 |
| Decode | 1.9/3.3/3.5 |
| Band worker | 5.8/55/70 |
| Install | 12.3/23/34 |
| Apply to frame | 30/90/116 |
| Frame to submit | 3/4.2/28 |
| Fence | 20/39/44 |
| Effect to fence | 90/171/187 |
| Total | 166/288/1403 |

D2 pool, oblique pool, vessel, island, flap and overview at 1440
(before load 8.39 → 7.05, after 6.14 → 6.56, swap 895): at most
0.01% of field pixels differed by more than eight levels. The two pool
views were inspected. The visible difference was the clock. The oblique
field matched pixel for pixel. TypeScript, Vite and desktop tests
469/1106/866 passed.

**Topology and storage.** FIELD 4 and 5 use the
[ordered columns](../episode-stream-contract.md#ordered-native-tick-units-a6).
One view owns a snapshot and one lookup table can serve all views with
the same keys. The decoder can recycle the wall once the wet-cell masks
have been copied. The pose worker keeps rest blocks in installation order,
their floor probes and their last dependencies. It resolves the liquid
slabs, dense stopped films in reach of each block, and the winning wet
faces from the guarded motion. Transfer lists carry sparse corners, sheet
positions, projection records and changed film blocks. The renderer rejoins
these to the installed geometry, reduces shared wet seams and uploads
changed ranges. The global floor level and seam means can change even on
a retained block. A deformation change can alter every floor probe.

The sheet and accepted surfaces have rest-space triangle runs built
off-thread. Bounds expand by the motion envelope. Only runs a ray can
hit need the posed triangle test. A missing bound falls back to a full
search. Each tile indexes its correction texels through a chain of
vertex indices per cube. The arachnoid retains its graph across clips.
These changes leave global operations in projection, seam agreement,
island connectivity, mask ownership and the draw. The worker also still
visits each installed wet-floor block when the field changes.

A diagnostic on a paused CUSA cut found a retired texture binding.
The original frame was clean but rebinding the same shader on the same
sheet before another draw left 13,416 black pixels (load 5.60 → 5.86,
swap 895). The isolated run deliberately took just the contact view, so
the harness's three-view completeness check failed. Releasing the old
material binding when its atlas retires forces Three to bind the new
uniforms, even with an identical program key.
The repeat passed (load 2.11 → 2.99, swap 887). The paired contact,
withdrawn overhead and profile fields matched pixel for pixel at the
same state and wall digest. This diagnostic reinstalls a paused field.
The measured sessions never do that.

The first 180 s profile (11.80 → 6.71, swap 895, incomplete programme)
covered 623 band installations. Worker replies arrived on all 623.
At 50–99 tiles, median/p95 ms were 5.4/12.0 to the pose reply, including
4.3/10.7 on that worker, 3.6/7.5 for the 111 surface rays, 1.3/2.2 in
the field flush and 0.0/0.1 each for films and liquid record. During
48.5 s of cut and held cut the main thread spent 61 ms/s posing the
band (including 23 installing changed tiles), 28 on accepted motion
and 230 drawing. The 10 ms/s motion goal still fails.

Two passes on allocation. The first moved deformation, floor, ray and
liquid work. The second replaced the wall's per-vertex maps with cube
chains, cached seam and arachnoid adjacency and merged sorted label edits.
Sampling includes collected objects. Rates are page self-allocation over
mixed activity, including cuts, in MiB/min, excluding worker heaps. The
samples use independent live trajectories, not paired tick streams.

| Run | Load | Swap | Sample s | Page | Decode view | Bind wall | Open arachnoid | Install accepted state | Wet coat |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| alloc1 | 5.89 → 5.14 | 895 | 148 | 5553 | 532 | 193 | 131 | 174 | 290 |
| prof2 | 11.80 → 6.71 | 895 | 148 | 4344 | below top sites | 155 | 113 | 152 | 152 |
| alloc2 | 3.50 → 6.05 | 887 | 156 | 4078 | 0.8 | 1.8 | 19 | 123 | 285 |

The page still fails 1024 MiB/min. The coat, the transfer back into
legacy triangle tuples (118), modeled volume (143), collection operations
and React remain substantial. A next option is to compute cross-tile
seam means with the level in the worker and keep resident typed results
through the final draw. Another is to persist native ownership deltas in
place of rebuilding the two sets of moved and removed cells.

**item2, 600 s**, indicative load 3.75 → 5.10, swap 887. Mixed programme
PASS, bleeding placement timeout. Completed 48.5 fps, worst active window
31.5. Tick 40.0 Hz, worst 23.3, p95 22.6 ms, no growing backlog. Tool
and physical p95 247 and 312 ms (first 312, subsequent 343). Lost 0,
unexplained 7, stale 7,761 of 28,914, late admissions 0. Renderer,
GPU, main and sidecar slopes in MiB/min after 120 s over 8.0 min
−16.0/−5.2/+7.1/+3.3, V8 used +0.2. The budget's separate 573 s
fit failed on main +11.6. TypeScript, Vite and 469/1107/870 tests passed.

| Drawn tiles | Units | Install p50/p95 ms |
|---|---:|---:|
| 0–49 | 350 | 4.5/18.8 |
| 50–99 | 423 | 6.0/20.2 |
| 100–149 | 628 | 7.6/22.5 |
| 150–199 | 331 | 9.6/26.8 |
| 200–299 | 110 | 11.2/39.1 |

The cost still rises. At 200–299 tiles the median/p95 changed 11/73
blocks, included 112/869 corrected points and took 32/47 ms on the
pose worker. Its reply gates installation. Main thread films and liquid
records each took 0.0/0.1 ms, flush 1.5/2.1, tile install 1.9/4.6
and the 61 rays 5.2/11.1. After two passes the next options are to
index probe dependencies by field support and to reuse protected poses
only after proving the same ordered neighbour reads. Cuts in contact,
p50/p95/p99 ms, including the worker delay in the end-to-end clock.

| Stage in ms | item2 (36) |
|---|---:|
| Input to tick | 21/117/130 |
| Applying tick | 17.4/39/39 |
| To effect tick | 0/0/0 |
| Effect to send | 8.3/65/75 |
| Of which credit wait | 5.4/62/70 |
| Later unit drawn | 0/74/218 |
| IPC | -1.8/4.0/4.7 |
| Decode | 1/1.3/1.4 |
| Band worker | 14.6/56/98 |
| Install | 7.8/24/24 |
| Apply to frame | 53/86/139 |
| Frame to submit | 3/28/28 |
| Fence | 21/36/37 |
| Effect to fence | 95/226/325 |
| Total | 172/359/444 |

**Vessel draws.** The [native batches](../../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#native-world-liquid-wounds-bodies-and-deforming-sheets-unit-d2)
merge the opaque paths in each shared material, including the static
source exteriors. The draw index has distinct lamp and camera sections.
The original faces and ownership stay available for picking. Sorted
transparent objects, distinct surface finishes, moving instruments and
the changing wall keep their own draws. The next largest category in
the wide view was the wall (58 calls). The contact and inspection paths
can replace one of those blocks independently.

The census counts calls across all passes in the sampled frame and then
in a one-second window. prof2 (11.80 → 6.71, swap 895) preceded batching
and the second allocation pass. prof3 (11.33 → 7.66, swap 887) included
both. The cameras and physical state can diverge in a live programme.

| Time | Run | Vessel calls | All calls | Calls next s | Renderer ms next s |
|---|---|---:|---:|---:|---:|
| 60 s | prof2 | 415 | 571 | 22,840 | 98.6 |
| 60 s | prof3 | 14 | 173 | 6,758 | 59.4 |
| 120 s | prof2 | 59 | 224 | 12,968 | 97.9 |
| 120 s | prof3 | 16 | 186 | 10,575 | 165.0 |

The narrow view illustrates why fewer calls alone cannot guarantee
a faster frame. The 160 s profile spent 214 ms/s in render during cuts.
In separate D2 runs with and without batching (load 7.66 → 7.42 and
7.42 → 6.67, swap 887) 1.11% of flap field pixels differed by more
than eight levels. The flap was moving. In the inspected vessel pair a
pending-state message and clock accounted for all differences over eight.
A second diagnostic (`same3`, 4.85 → 5.99, swap 887) paused one state
and switched the 974 paths between individual draws and six batches.
All six fields including the open flap, vessel and two pool views matched
pixel for pixel. TypeScript, Vite and 469/1107/872 desktop tests passed.

**item3, 600 s**, load 5.99 → 6.30, swap 887.
Indicative run, programme PASS. Completed
47.1 fps, worst active 10 s 36.0.
Tick 39.9 Hz, worst 22.0, tick p95 26.7 ms,
no growing backlog. Tool/physical p95 267/300 ms,
first/subsequent 267/300 ms. Lost 0, unexplained 6,
stale 8,288 of 28,047. After 120 s, renderer/GPU/main/sidecar/V8
used slopes +49.1/+8.2/-6.4/+25.8/+8.3 MiB/min.

| Drawn tiles | Units | Install p50/p95 ms |
|---|---:|---:|
| 0–49 | 575 | 4.1/21.4 |
| 50–99 | 529 | 6.6/22.7 |
| 100–149 | 648 | 7.8/23.7 |
| 150–199 | 157 | 8.5/24.5 |

Cuts in contact, p50/p95/p99 ms.

| Stage in ms | item3 (36) |
|---|---:|
| Input to tick | 23/152/163 |
| Applying tick | 22/38/47 |
| To effect tick | 0/0/0 |
| Effect to send | 5.2/44/61 |
| Of which credit wait | 2.0/40/56 |
| Later unit drawn | 0/185/198 |
| IPC | -1.3/7.5/7.5 |
| Decode | 0.9/1/1 |
| Band worker | 8.2/51/54 |
| Install | 6.2/23/26 |
| Apply to frame | 31/74/76 |
| Frame to submit | 3.7/28/31 |
| Fence | 20/38/42 |
| Effect to fence | 93/259/350 |
| Total | 158/310/390 |

Neither the flat install goal nor latency passed. The two bleeding
placements stopped short and timed out respectively. No revision went
backwards. Renderer and sidecar RSS exceed the growth limit in this
session. V8 used grew much more slowly than renderer RSS.

**Where cut frames wait.** On item3 (load 5.99 → 6.30, swap 887),
1,340 first completed frames of newly applied bands took 33.0/73.6 ms
median/p95 from field application to frame start. This interval includes
work on the unit. Only 0.3/5.1 remained after installation credit
(clipped to zero when installation finished during submission). The
pose worker round trip alone took 9.2/17.9. A missed refresh after
credit cannot explain the tail.

Of 226 such frames taking over 16 ms to submit, 216 ran a synchronous
install. Its median was 21.5 of 26.0 ms. Within it, accepted surfaces
took 5.9/7.2, scan removal 2.5/3.1, exposure 2.4/3.6 and the cavity
7.9/12.1. Timed GL uploads on the 226 took 0.2/0.5 in total per frame.
This measures the CPU in the driver, without ruling out GPU stalls.
The submit-to-completion interval was 19.1/36.6 over the 1,340.
Only 61 of 226 fences taking at least 25 ms overlapped more than 3 ms
of another viewer install.

Two 160 s timing probes tagged the first poll of each frame in the
private export. In prof4a (3.73 → 4.89, swap 887), of 409 cut frames,
37 took over 25 ms after submit. In 31 the first poll already succeeded.
The first poll on the 37 came after 33.6 ms median on a 10 ms timer.
For prof4b (5.05 → 6.23, swap 887), the first attempt preserved
unchanged camera and light index runs, bounded wet-floor work by
motion and tried a 4 ms first poll. Of 456 band frames, 49 fences
took over 25 ms. On those frames the GPU elapsed query reported
7.7/19.2 ms and the main thread observed completion at 34.3/45.2.
The first poll still took 31.8 ms median. It succeeded immediately
on 27. Over all band frames the fence p95 was 34.7, previously
34.4. The earlier poll increased median polls from one to four.
It was withdrawn. The GPU query spans render work including the
submission interval. It cannot be subtracted from the fence upper
bound to obtain CPU stall time.

The second attempt kept the index and floor changes. During model
installation, a host with identical exposure inputs now keeps its
meshes across cortical mask changes. Native scan carving recognizes
an exact inserted span. Tumour rim ownership uses only the active
corners and mask, including when addresses stay put but the mask
changes. The first displayed frame still waits for the ordered
installation, and completion still requires a successful fence.

**item4, 600 s**, load 4.00 → 4.36, swap 887.
Indicative run, programme PASS. Completed
49.4 fps, worst active 10 s 38.2.
Tick 40.0 Hz, worst 21.4, tick p95 17.9 ms,
no growing backlog. Tool/physical p95 188/354 ms,
first/subsequent 454/289 ms. Lost 0, unexplained 8,
stale 8,840 of 29,710. After 120 s, renderer/GPU/main/sidecar/V8
used slopes +196.9/+6.8/+25.1/-8.4/+4.9 MiB/min.

| Drawn tiles | Units | Install p50/p95 ms |
|---|---:|---:|
| 0–49 | 519 | 4.0/13.5 |
| 50–99 | 688 | 6.9/14.6 |
| 100–149 | 568 | 7.4/17.0 |
| 150–199 | 165 | 9.3/22.1 |

Cuts in contact, p50/p95/p99 ms.

| Stage in ms | item4 (31) |
|---|---:|
| Input to tick | 20/112/119 |
| Applying tick | 14.9/31/37 |
| To effect tick | 0/0/0 |
| Effect to send | 7.3/52/52 |
| Of which credit wait | 5.4/50/50 |
| Later unit drawn | 0/182/301 |
| IPC | 2.8/7.9/10.2 |
| Decode | 0.9/1.1/1.8 |
| Band worker | 12.3/30/31 |
| Install | 6.3/13.3/16.5 |
| Apply to frame | 28/60/61 |
| Frame to submit | 2.5/16.6/20 |
| Fence | 21/35/38 |
| Effect to fence | 69/335/365 |
| Total | 140/379/502 |

Across the 1,413 first completed band frames, apply to frame was
29.9/68.1 ms, credit to frame 0.2/4.4, guard 7.0/16.2, submission
2.4/19.5 and fence 17.1/36.1. For 165 slow submissions including an
install its median fell to 15.5 of 18.8 ms. Scan removal was 0.3/1.1,
exposure 0.1/0.2 and accepted surfaces 4.3/5.1. No revisions reversed.
TypeScript, Vite and 469/1108/876 tests passed.

The tail remains. FPS passes on this run but latency, unexplained
inputs, staleness, memory and flat installation fail. The smaller
V8 used and backing-store slopes (+4.9 and +10.3) leave most of
renderer RSS growth unattributed. Measure the interval between GPU
completion and task dispatch with a renderer task trace, especially
during preparation of a changed model. Split ownership, material
binding and seam preparation by spatial block before the synchronous
swap. Keep the one credit and measure actual fence success throughout.

**Confirmation on a fresh export.** At lock acquisition HEAD was
`061703328725a17e8ae626584276b0e9a0fcb58b`, including the native
stroke query and pointed-site controls. Built from that Git archive,
`_physics_cpp` SHA-256
`47c1ea0aa10d27f386451e206f62e698f0ca722fbf7253e72bae052bbdeacd5d`.
Gravity and rigid tests passed (116, load 3.18 → 3.96, swap 887).
The checked desktop and the export produced the same renderer bundle.
TypeScript, Vite, 469 main-process, 1108 renderer and 876 viewer tests
passed. Each measurement below uses this export. The two 600 s mixed
sessions were hidden, recording off, native, at the original resolution.
Neither is a quiet-machine qualification.

Times are p50/p95/p99 ms (matched count). The first physical contact
clock starts at the first tick that produces the effect. An input made in
contact starts its clock at input. The response meter and the original
A4 first-visible meter retain their own classifications. Rates use
complete active 10 s windows from `native_session_budget.py`. Slope
order is renderer / GPU process / main / sidecar in MiB/min. The
post-warm-up fits use 98 and 97 samples over 8.1 and 8.0 min. Protocol
slopes use the existing meter's interval.

| Measure | 1440 × 900 | 1050 × 720 |
|---|---:|---:|
| Load | 4.98 → 5.02 | 4.84 → 3.93 |
| Swap used, MiB | 887 → 887 | 887 → 887 |
| Hidden, recording off | PASS | PASS |
| Programme / Resets | PASS / 3 | PASS / 3 |
| Active seconds | 589.7 | 587.0 |
| Completed fps, session / worst 10 s | 47.6 / 33.5 PASS | 53.1 / 40.9 PASS |
| Tick p95 ms | 23.5 PASS | 21.0 PASS |
| Ticks/s, session / worst 10 s | 40.0 / 29.8 FAIL | 40.0 / 29.9 FAIL |
| Backlog slope ticks/min | -0.06 PASS | -0.07 PASS |
| Tool response | 68/329/1846 (431) FAIL | 58/235/572 (377) FAIL |
| Physical effect | 134/303/664 (125) FAIL | 120/338/389 (103) FAIL |
| First contact | 106/261/664 (50) FAIL | 93/274/338 (37) FAIL |
| Already in contact | 144/378/1846 (75) FAIL | 125/350/698 (66) FAIL |
| A4 first visible | 81/1266/3401 (424) FAIL | 83/1559/3079 (369) FAIL |
| Tool motion | 84/1218/3417 (408) | 82/1674/3773 (346) |
| Field or card | 74/938/3393 (432) | 64/727/1842 (378) |
| A4 lost / unexplained | 0 / 13 of 586 FAIL | 0 / 28 of 521 FAIL |
| Response lost / unexplained | 0 / 11 of 586 FAIL | 0 / 21 of 521 FAIL |
| Flagged stale / metered | 6,630 / 28,415 FAIL | 10,302 / 31,519 FAIL |
| Older pair / older wall / missing evidence | 6597 / 0 / 33 | 10270 / 0 / 32 |
| Peak sampled total MiB | 4431 PASS | 4835 PASS |
| Protocol slope span s / gate | 575 FAIL | 570 FAIL |
| Protocol slopes | +83.8 / +2.1 / +3.8 / -10.8 | +100.9 / +4.9 / +12.8 / -9.4 |
| After 120 s, slopes | +70.5 / +0.8 / -1.3 / +8.6 FAIL | +81.5 / +4.8 / +2.5 / +21.8 FAIL |
| After 120 s, V8 used | +3.8 | +5.9 |
| Removal / hold / liquid / growth / Reset | PASS / PASS / PASS / PASS / PASS | PASS / PASS / PASS / PASS / PASS |
| Impact / drill / liquid / bleeding | PASS / PASS / PASS / FAIL | PASS / PASS / PASS / FAIL |
| Overall | FAIL (indicative) | FAIL (indicative) |

**Install p50/p95 ms (number of applied cut units).** Each unit goes
in the bin of the actual drawn tile count. The 0–60 and 300–360 s
rows below that comparison group units by time and show the **maximum**
tile count, as in A12. These are independent live trajectories.

| Drawn tiles | 1440 × 900 | 1050 × 720 |
|---|---:|---:|
| 0–49 | 4.2/14.2 (438) | 4.3/12.4 (614) |
| 50–99 | 6.8/16.8 (555) | 6.6/15.1 (457) |
| 100–149 | 12.9/21.9 (248) | 12.1/30.3 (107) |
| 150–199 | 12.6/26.0 (303) | 10.4/23.9 (374) |
| 200–299 | 13.8/22.3 (60) | no units |

| Minute | 1440, ms (max tiles) | 1050, ms (max tiles) |
|---|---:|---:|
| A12, 0–60 s | 9.3/24.6 (57) | 9.4/24.2 (49) |
| A13, 0–60 s | 4.2/12.4 (57) | 4.3/12.2 (52) |
| A12, 300–360 s | 77.3/82.9 (165) | 25.6/48.0 (176) |
| A13, 300–360 s | 5.0/24.3 (170) | 7.6/26.5 (189) |

At 150–199 drawn tiles, 1440 / 1050 respectively, median/p95 ms
to the pose worker reply rose to 16.6/29.4 and 21.8/33.5, from
2.9/6.6 and 3.1/6.5 below 50 tiles. This wait precedes the synchronous
install. The main thread spent 6.8/9.2 and 6.6/9.3 on the 154 and 177
surface rays, 0.1/6.4 and 0.0/5.5 on films, 1.7/2.0 on both flushes
and 0.0/0.1 on both liquid records. Texture preparation took 0.4/0.7
and 0.4/0.6. No older admissions or order reversals were recorded.

**Cuts in contact.** Same stage definitions as A12. The earlier runs
use the loads and binary at the top of this record. Credit wait is part
of effect to send. Apply to frame includes preparation after FIELD
application. Stage percentiles cannot be added. Negative IPC estimates
retain the measured cross-process clock offset.

| Stage in ms | A12 1440 (9) | A12 1050 (28) | A13 1440 (30) | A13 1050 (33) |
|---|---:|---:|---:|---:|
| Input to tick | 25/288/288 | 25/143/161 | 17.2/39/41 | 26/57/264 |
| Applying tick | 14.1/275/275 | 21/57/60 | 15.3/80/84 | 16.6/61/92 |
| To effect tick | 0/250/250 | 0/0/219 | 0/0/0 | 0/0/0 |
| Effect to send | 8.0/69/69 | 7.9/37/45 | 3.5/49/64 | 11.2/38/63 |
| Of which credit wait | 0/66/66 | 6.2/36/41 | 0/44/60 | 8.7/35/60 |
| Later unit drawn | 0/0/0 | 0/0/32 | 0/66/86 | 0/181/215 |
| IPC | 1.7/12.0/12.0 | 0.9/9.8/9.8 | -2.4/5.1/9.0 | -0.9/3.8/9.6 |
| Decode | 1.8/23/23 | 2/2.5/2.5 | 1/1.4/1.8 | 1/1.2/1.3 |
| Band worker | 5.4/65/65 | 7/80/98 | 10.5/52/71 | 6.4/40/64 |
| Install | 21/37/37 | 22/40/42 | 8.3/15.7/18.7 | 6.5/23/24 |
| Apply to frame | 26/89/89 | 32/106/129 | 36/85/104 | 37/76/95 |
| Frame to submit | 3.1/28/28 | 2.8/35/41 | 2.6/15.3/23 | 2.5/27/29 |
| Fence | 17.9/26/26 | 18.3/51/62 | 21/38/40 | 19.3/42/44 |
| Effect to fence | 91/196/196 | 73/155/157 | 91/169/174 | 88/283/297 |
| Total | 184/655/655 | 151/313/317 | 127/210/217 | 133/339/370 |

**Accounting.** In the larger run A4 found seven hidden tools (five
steering inputs and two exchanges), two off-screen tips and four bipolar
activations without a matching pose change. In the smaller run A4 found
20 hidden tools (seven moves, seven steering inputs, five exchanges and
one withdrawal), three off-screen steering inputs and five effects with
no matching pose (three bipolar activations and two steering inputs).
The response meter explains the exchanges and off-screen inputs.
It also lacks a directed stroke or field effect for right-hand apply
commands 2886 (CUSA) and 8594 (scissors) in episode `9f86cc08` and
8861 (bipolar) in `1feffaac`. Each first row was accepted with zero
removal. A4 matched a later physical change in each case. The separate
receipts retain both outcomes. No revisions reversed. The older pairs
and missing evidence remain in the original stale count. Neither run
had a measured wall older than the drawn pose.

The programme checks steps across repeated attempts. Eight attempts
failed at 1440 and eleven at 1050, including blocked strokes and missed
returns. Each required step succeeded at least once. Both logs include
a failed research ping after the harness wrote the result. The drill removed
5,532 and 4,492 sub-samples respectively. Neither mixed run matched
a new wound to a closure of the scissors. Opened the app and field
captures of `final1050/stills/session-c-error-brain_retractor`. At
125.4 simulated seconds the left retractor is withdrawn. The hand card
reports no tissue surface within 6 mm and truncates the explanation.
There are angular light and dark patches on two cut rims. This live
frame has no paired reference to identify their origin.

**Images inspected.** Under `a13/stills/` each of `finalcut1440`,
`finalcut1050`, `same1440`, `same1050`, `wound1440` and `wound1050`
has a `stills/` subdirectory. Opened both `NAME-cpu-field-SIZE.png`
and `NAME-gpu-field-SIZE.png` for all of the following views. The
private diagnostic switched the material band and individual vs batched
vessel draws on a paused native world. Each pair has the same state ID
and wall digest. The GPU path uses six opaque batches, the CPU path
uses the original paths. The accepted-surface switch is tested separately
on launch. No such switch, pause for comparison or reinstall ran during
the timed sessions.

- `contact`, `above`, `profile`. The shaft enters the opening, the
  withdrawn overhead view shows the pink base, and the oblique view
  shows the irregular inner wall. Overhead and profile fields are
  pixel-identical at both sizes. With the tool in, the largest absolute
  channel differences were 9 and 1 on the 0–255 scale. Two pixels at
  1440 differed by more than eight (0.00009%). Full app views differ
  on up to 2.51% of pixels by more than eight. The time-limited
  “Removed tissue” and “Withdrawn” messages cleared between captures,
  moving the controls in the left column.
- `pool`, `pool-oblique`, `vessel`, `island`, `flap`, `overview`
  on the D2 edited start. The two bores show a clear pool (79.9 mm³
  at both sizes) and a red, reflective body at the vessel. Its liquid
  record showed inflow and blood shares of 97.8% and 97.7% in 158.4
  and 157.9 mm³. The square island and kerf agree. The dark triangular
  gap under the turned scalp edge is visible on both paths. All paired
  fields match exactly except one level maximum in the 1440 overview.
- `wound` and the original `f6-02-bleeding` view after free steering
  with the F6 scissors approach. The engine recorded one wound and
  36.59 / 19.21 mm³ bled. Flow had fallen to zero by the pause. The
  flap obscures the site, with no visible stream. The paused wound
  pairs match exactly, including the full app. This isolated exercise
  cannot substitute for the failed mixed-session bleeding step.

Separate launches on the same fresh export, with
`native-display-cpu,accepted-surface-cpu-pose,native-vessel-paths`
versus all defaults, exercised the D2 views again. Opened both sets
in `finalcpu1440` / `finalgpu1440` and `finalcpu1050` / `finalgpu1050`.
At 1440 at most 0.02% of field pixels differed by more than eight
levels in any channel. Away from the upper and lower status bands,
only 73 flap pixels crossed eight. At 1050 it was 1.34% on the flap,
0.14% in the overview and at most 0.01% elsewhere including the clock.
The fold moved. The two flap captures show 26 and 23 simulated seconds.
The paused flap comparisons above remove this timing difference.

| Capture | Load | Swap used MiB |
|---|---:|---:|
| finalcut1440 | 3.77 → 3.75 | 887 → 887 |
| same1440 | 5.58 → 4.95 | 1874 → 1874 |
| wound1440 | 3.33 → 6.27 | 1842 → 3343 |
| finalcpu1440 | 6.59 → 7.47 | 3247 → 3653 |
| finalgpu1440 | 6.27 → 7.54 | 3397 → 4342 |
| finalcut1050 | 10.02 → 9.42 | 4334 → 4359 |
| same1050 | 7.62 → 6.46 | 4351 → 4383 |
| wound1050 | 5.66 → 7.83 | 4327 → 4319 |
| finalcpu1050 | 6.91 → 7.93 | 4303 → 4279 |
| finalgpu1050 | 3.80 → 6.64 | 4250 → 4250 |

**Reference paths and wound evidence.** On launch
`RESECTIONLAB_REFERENCE_PATHS=native-display-cpu,accepted-surface-cpu-pose,native-vessel-paths`
selects the serial guard and full-wall film calculation, CPU accepted
motion and individual vessel meshes. All three paths remain available.

The later network law exposes `flowLowMm3PerS`, `flowHighMm3PerS` and
`calibreUnknown` on the [inspection query](../../src/resectionlab/physics/bindings.cpp).
The [tick publisher](../../src/resectionlab/physics/fluid.cpp) still sends
[12 doubles](../episode-stream-contract.md#native-wet-field-fields-p5a).
A query after publication could describe a different tick. The renderer
cannot recover the range from those 12 values. No range is shown.
A versioned companion keyed by wound ID could publish the three values
on the same revision, preserving the existing row and the two bleeding
checks. Its absence must mean UNKNOWN. Verify publication on changes
to the bounds themselves, including zero deposition, and define whether
the range includes clot decay. With the optional half-time enabled,
the network scales only the central rate after solving. It defaults off.

**Frozen replay.** All six recordings reproduced their expected SHA-256
on this native export with six workers, without a law override or a
rebaseline. The logs identify the same binary as the sessions.

| Replay | Expected and observed digest | Load | Swap MiB |
|---|---|---:|---:|
| `94347450` | `sha256:c7b0d883a4bf9c6ab773213d186faa3ec995c1bc68013d6a167bb1a1224002e8` | 5.40 → 5.40 | 4194 → 4194 |
| `02d3d177` | `sha256:1e624a95ac47c8861fa4b5c9fb29a65f08460eea793c8ba786b2c793e9085378` | 5.40 → 7.19 | 4194 → 4194 |
| `4c1647b9` | `sha256:93f1938e8ba7f29100bd2dc36eb643122e5591ac7ebc584576947ababc235756` | 7.19 → 7.04 | 4194 → 4194 |
| `cea67453` | `sha256:1f0512dce9a7129230459a45dd807380621756152739d4c4cffa65adbcc1543e` | 7.04 → 6.09 | 4194 → 4194 |
| `afa3872c` | `sha256:c2a73c18a9fb9a969cb0e1b8a33b47bd771122146cc57bb9eb091d148cf68481` | 6.09 → 8.22 | 4194 → 4194 |
| `bda8d72f` | `sha256:3b1edce23661638714451bc9cb2b27ffb26bb2c97d065be03fb48d444c14452e` | 8.22 → 7.47 | 4194 → 4194 |

**Cut allocation.** A separate hidden 1440 run requested 160 s
(load 10.46 → 5.57, swap 4162, indicative). The diagnostic export
sampled V8 at a 32 KiB interval in the page and attached workers,
including objects collected by minor and major GC. The harness read
the running profile before and after each cut and held-cut step.
Rates use differences of sampled self bytes divided by summed time
between read midpoints within each isolate. This includes preparation
and withdrawal within a step and profiler overhead. It excludes backing
stores outside V8. A Reset created new workers. Only paired reads in
the same worker contribute. These are allocation estimates, separate
from the retained memory measurements above.

| Isolate | Pairs | Seconds | MiB/min | Selected self sites, MiB/min |
|---|---:|---:|---:|---|
| Page | 5 | 46.64 | 6680 | modeled volume 414, accepted install 412, overrides 185, slot residuals 185, moved vertices 134 |
| Material boundary | 5 | 46.97 | 6518 | lattice vertex 803, add vertex 688, linear lookup 682 |
| Band pose | 5 | 47.17 | 1157 | sliver stencils 286, corner construction 192, sheet loop 81 |
| Cut inspection | 2 | 21.36 | 339 | cut-site test 153 |

The page averaged 4178 MiB/min over the full 172 s profile. The cut
goal of 1024 fails. Collection operations alone accounted for 696
(`set`), 597 (`next`) and 482 (`add`) MiB/min across page callers
during the five steps. Page backing stores after warm-up in the
unprofiled sessions fell by 4.9 and 0.7 MiB/min. The RSS increase
remains unattributed.

**What remains.** Only the completed-frame goal cleared both indicative
runs among the owner's frame, latency, input and growth gates. Install
still scales with drawn tiles. Neither deformation-only texture updates
nor changed-block-only installs are complete. The next experiments
are to retain a typed lattice vertex table across boundary jobs, publish
modeled-volume and mask ownership deltas, and move the remaining wet
seam reductions and indexed sheet normals to the pose worker. To shorten
its sweeps, prove which projections read shared edges across blocks
before reusing any result. Trace task dispatch and later-unit selection
alongside actual GPU completion. The smaller session waited
181 ms at p95 for a later drawn unit during cuts already in contact.

Receipts and the inspected pairs stay under
`testcases/outputs/sandbox-20261220/a13/`. See the
[storage ledger](../local-storage-ledger.md) for the verified compressed
traces, allocation profiles, source maps and replay reports.
