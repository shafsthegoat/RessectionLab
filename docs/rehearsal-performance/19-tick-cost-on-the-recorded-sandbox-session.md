# Rehearsal performance · Tick cost on the recorded Sandbox session (December 13)

Part of [Rehearsal performance](../rehearsal-performance.md).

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

The [contract](../episode-stream-contract.md#ordered-native-tick-units-a6)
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
