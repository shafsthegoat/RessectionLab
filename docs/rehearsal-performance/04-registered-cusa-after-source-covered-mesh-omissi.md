# Rehearsal performance · Registered CUSA after source-covered mesh omission

Part of [Rehearsal performance](../rehearsal-performance.md).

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
`qc/engine-continuation-20261203/live-native-candidate/` on the [owner drive](../local-storage-ledger.md).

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
`qc/engine-continuation-20261203/live-native-candidate/integrated/` on the [owner drive](../local-storage-ledger.md).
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
independent [matched dry, wet and aspirated study](../surgical-physics-v2/05-fluid-law-revision-2-hydrostatic-fill-and-spill.md#fluid-law-revision-3-local-transport-and-an-exterior-outlet)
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
`qc/engine-continuation-20261203/live-native-candidate/integrated-law3/` on the [owner drive](../local-storage-ledger.md).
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
and `integrated-law3-oblique/` on the [owner drive](../local-storage-ledger.md).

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
[owner drive](../local-storage-ledger.md).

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
are in `qc/engine-continuation-20261203/live-native-candidate/combined-quiet/` on the [owner drive](../local-storage-ledger.md).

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
the [owner drive](../local-storage-ledger.md).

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
