# Rehearsal performance · Main-thread work proportional to change (A12, December 20)

Part of [Rehearsal performance](../rehearsal-performance.md).

### Main-thread work proportional to change (A12, December 20)

The A11 profile, continued. Hidden 160 s mixed profiled sessions ran at
1440 × 900 against the pin of `b7a1894e` (binary `153063a3…`) with the A11
hunks. Samples were taken every 4 ms. Values are main-thread ms per second
of cut and hold-cut phases. Other agents' jobs loaded the machine. The
baseline launch load was 5.07, item 1's 7.48, swap 911 MiB. All runs are
indicative.

**Item 1, deformation in the vertex stage.** The band's displacement atlas
was already applied in the vertex stage. A11's 141 ms/s is the CPU work
that feeds it: centre stencils, sliver protection, override texels, pia
sheet rows and the rim mirror for picking. The largest single consumer
outside the band was accepted surface motion (102 ms/s). It is almost all
the tumour rim, about 2,500 vertices re-posed per tick, a soft registered
layer. Its native direct path (identity raster, no vessel region) now
keeps rest positions in the static buffer. Two corner-slot attributes per
vertex, rebuilt only when the set of active cells changes, address a
residual texture with one texel per cell. Each tick uploads by row span
only the residuals some drawn vertex reads. The vertex stage evaluates
the same C1 stencil, shift and cofactor normal as `sampleRest`, on the
material and its shadow depth material. Registered consumers read
`position + offset` as their rest point, so their offset is zero and the
unknown flag is computed when the cell set changes. Rays use a posed copy
computed only when a ray tests that mesh. `accepted-surface-cpu-pose`
selects the CPU path. A test transcribes the vertex stage and matches CPU
positions and normals within 2e-6 across layout changes, plus the
registered rest point and unknown flag. The override texels of sliver
protection are now written from the corrections of the current pass, by
a rest-position index built when a tile is bound. They are no longer
looked up per tile vertex. `native-override-per-vertex` selects the old
loop. A test compares the whole atlas texel for texel through
corrections, tile release and slot reuse.

| ms/s during cuts | Baseline | Item 1 |
|---|---:|---:|
| View install (`setSurgical`) | 339 | 281 |
| Accepted surface motion | 102 | 33 |
| Band re-pose (`poseMaterialBand`) | 142 | 144 |
| — of which sliver protection / shared pia / tile install | 40 / 30 / 8 | 37 / 38 / 27 |
| Frame render / three.js attribute check | 230 / 102 | 253 / 110 |

The target of at most 10 ms/s for re-posing plus accepted motion is
**FAIL** at 177 ms/s. Band protection is a sequential 12-pass clamp, in
which later slivers see earlier corrections. The shared pia sheet and its
patch are posed on the CPU for picking and sheet rows. Neither has an
exact one-pass vertex-stage equivalent here. The options are a GPU
relaxation pass with an accepted, reported difference, or a lazy rim and
pia mirror as for accepted surfaces.

The CPU path (`RESECTIONLAB_REFERENCE_PATHS=accepted-surface-cpu-pose,native-override-per-vertex`)
and the vertex-stage path drew A11's stills of the D2 intact-start edits at
fixed microscope aims, hidden, at 1440 × 900. The views were opened and compared
pixel by pixel. Pool, pool profile, vessel and island show the soft-tissue cavity
walls and their protected override texels. They differ only in the session clock:
at most 0.01 % of pixels by more than 8 levels. Overview and flap differ on 0.10 %
and 1.11 % of pixels, all on the folded scalp. That is the gravity settling A11
recorded between runs one simulated second apart. These stills do not expose the
tumour rim. Its vertex stage is checked by the transcription test.


**Item 2, draw cost.** `--draw-census-at S1,S2` in `verify-live-practice.cjs`
records every draw of one frame: object, render target, attribute count,
material and instances. It then records one second of draw calls and their
wall time per pass. The renderer is exposed to the harness only in measured
hidden sessions. In the 160 s profiled run (prof3, 1440 × 900, launch load 10.7)
the frame at 60 s had 609 draws and the one at 150 s had 324. The draws were the
microscope pass (712 × 778), the 1024² shadow map, the slice panes and the screen
composite. Per-path vessel lumen and exterior meshes made up 409 of the 571
draws at 60 s in the census run. Over one second the census measured 21,783 /
11,055 draws taking 59 / 80 ms inside `renderBufferDirect`, 2.7 / 7.2 µs per draw.
All `render()` calls took 107 / 120 ms. The sampled profile's 96 ms/s in three.js's
`needsUpdate` during cuts therefore does not measure attribute checks. It is more
than the whole draw path's measured wall time, so it is misattributed (likely
WebGL calls without frames charged to the nearest JavaScript function). Frame
CPU to submit for tool motion, with an unchanged scene, was 2.6 / 3.3 / 10.9 ms
p50 / p95 / p99 (n = 55). The ≤ 4 ms target passes at p95, not at p99. Cut frames
reach 34.5 ms p95 because the unit install runs inside the frame. Merging the
per-path vessel meshes would cut draws by about 70 %. It changes picking names,
coverage counts and transparent sort order, so it needs its own image
comparison and was not done. Rays at the accepted surfaces now skip the posed
copy when they miss the rest bounds expanded by the largest stencil shift
(exact).

**Item 3, a cut's install against wall area.** A11's 600 s run at 1440 × 900
(`installcurve.py`) showed the cut unit's main-thread install growing with
drawn tiles: p50 10.6 ms below 62 tiles, and 33–35 ms at 315–424 tiles. A Reset
brought it back to 20 ms. Splitting cut units at under 120 and at 300 or more tiles
gives the growing stages:

| Stage, ms p50 / p95 | < 120 tiles (n = 1,387) | ≥ 300 tiles (n = 153) |
|---|---:|---:|
| View install | 18.1 / 36.7 | 34.9 / 93.1 |
| Material band (`cavity-update`) | 11.3 / 25.0 | 25.9 / 73.8 |
| — sliver protection | 2.5 / 13.7 | 11.5 / 40.6 |
| Surface ray (depth readout) | 0 / 7.8 | 14.3 / 26.9 |
| Field flush | 2.1 / 3.0 | 4.0 / 16.2 |
| Pia sheets | 0.4 / 1.0 | 0.6 / 10.3 |

Two whole-wall rebuilds on every cut are now proportional to the change, and
both are exact. The centre-stencil field is kept across cuts. When the removed set
changes, `NativeCorticalMotion.retain` re-weighs only the stencils within one
cell of a changed cell. Their support and weights are the only ones that can
differ. `native-cortical-fresh-field` selects a new field per cut. A test compares
the kept field with a fresh one over four cuts and a Reset. The sliver
protection's correction index was emptied whenever the tile set changed. It now
keeps its rows, because rows of an earlier pass are never read. It is emptied
only when stale rows outnumber the live slivers four to one. The existing
kept-versus-fresh test covers motion and a cut. The protection clamp itself
still visits every sliver of the wall once per pose. It is a sequential
12-pass clamp in which later slivers see earlier corrections. An exact
incremental form would have to re-run only the components whose corner
samples changed. That needs the changed deformation rows. A new meter
(`deformation-rows`, rows changed against the prior unit) and two install
meters (`native-tile-install`, `native-rim-mirror`) record what that decision
needs. Install against session time is reported with the 600 s runs below.

**Item 4, the stroke query before a powered stroke.** Pressing Space asks the
native world for the stroke ahead (`NativeEpisodeRunner.working_site` with a
stroke, then `physics_clearance.choose_stroke`). Only then is the move goal that
powers the tool sent. The answer's own timing, from every stroke of the A11 and
A12 sessions, is split into two parts. A mailbox snapshot restored into the view
world took 14.2–16.7 ms p50 and 29.6–87.1 ms p95. The Python stroke choice took
61.9–68.2 ms p50 and 135.9–189.6 ms p95 (A11 final 1050: 12 strokes; A11 final
1440: 16; A12 prof1d: 6). Both run under the view lock, and the command depends
on the answer: axis, start, travel and a refusal. It therefore gates the
command and cannot overlap it without predicting the answer. The renderer
cannot shorten it. The line for the physics side: `choose_stroke` evaluates its
candidates in Python on the restored world. It is 62–68 ms p50 per powered
stroke. A native or vectorised candidate test, or answering from the tick
thread's own state without a restore, would remove most of the 78–96 ms that
A11 measured from the key to the powered command.

**Q1 (December 20): the stroke choice without a changed answer.** On 368
queries captured from a native episode on the exposed PTNT_9458 start (the
standoff, on and off the axis, three orientations, a retractor in the other
hand, a cavity after cuts, the rim, refusals), `choose_stroke` took 59.2 ms
p50 and 178 ms p95 and now takes 31.0 ms p50 and 75 ms p95 (1-minute load
8–9 on a shared machine; restore alone 9.7 ms p50, 14.5 ms p95 in the same
harness). All 368 answers, and 1,472 with other settings, outward axes and
a leaning axis, equal the original's number for number (`RESECTIONLAB_REFERENCE_PATHS=stroke-query-reference`
since Q1b; `tests/test_physics_clearance.py`). What went: the 5,000 cells of the capsule
were read one native call at a time and all 250,000 samples tested for each
axis. The scene's cell constants are now remembered, the cells near each
axis tried are built when it is tried (a soft cell is allowed the largest
nodal displacement of its region, since `maxDisplacementMm` reads 0 on a
restored world), and the stiff samples of the stroke's rows are gathered
once for a 3 mm wider capsule. What stays, and cannot be cut from Python:
the restore (every `World.restore` raises the grid's revision, so a copy is
never "current", and a stroke command is refused while paused), the capsule
query (2.5 ms) and the per-row stiff gathers (about 12 ms). A native
`choose_stroke`, or a batch of owner, centre and capsule-penetration reads,
is the next step.

**D2 timing correction for Q1b.** The session summary's stats report
`worldReads`, total `readMs`, `readMaxMs`, `readDelayedTicks` and total
`readLateMs`. A read may fit entirely before the next tick is due.
Only its portion past that deadline delays the tick. The latency trace
adds only `readLateMs` to tick time, percentiles and overruns.
`nativeLatency.reads` lists affected revisions with `readMs`, `workMs`
and `readLateMs` so the family times remain additive. Paused reads count
in the summary and add no delay on resume. Tick start and completion
timestamps and throughput still measure wall time. Neither the readings
nor the stiff-cell cache enter world state. The cache holds just the
current scene and class mask, with in-flight readers retaining their
references through replacement. See [runner checks](../../tests/test_physics_world.py).

**Q1b (December 20): the native query, on the tick thread.** `stroke_query.cpp`
ports `choose_stroke_reference` operation by operation: no fused multiply-add,
NumPy's einsum order for a sample's depth along an axis (the second product
plus the third fused with the first, found by experiment), sequential sums for
norms and dots. The axes and their quaternions stay NumPy's: Python makes them
from the hand's pose in the newest frame, and the world answers `stale` with
its pose when the pose at the tick boundary is not that one bit for bit (the
axes are then made again; every captured query took one attempt). The query
reads the hands, grid, soft, grasp and contact state and writes nothing, so it
runs as a mailbox request (`Runner::read_world`) between two ticks, like a
snapshot request, which is how this runner already gives a consistent state;
no copy of the world is restored (restore was 9.7 ms p50 and 14.5 ms p95 in the
harness, 14–17 ms in the app). The Python `choose_stroke` on a restored copy,
followed by an ordinary move, is what a press falls back to
(`NativeEpisodeRunner._press`): with `RESECTIONLAB_REFERENCE_PATHS=stroke-query`,
when the answer is within a nanometre of the penetration limit, or when the hand
keeps moving. `stroke-query-reference` runs the original query there.
Like the reference, it does not widen the capsule by `maxDisplacementMm` (0 on
a restored world; a live world's report is not 0).
On the 368 captured queries (1-minute load 4–7) the native part takes 1.9 ms
p50 and 9.0 ms p95, 3.4 ms and 10.4 ms with the Python axes (Q1: 31 and 75 ms
and a restore); 1,472 of 1,472 answers, with other amplitudes, aspirations
and outward axes, equal the original's, and the live world's answer equals the
restored copy's on 80 situations of the real start (`tests/test_physics_clearance.py`,
paused so both read one state). The query is single-threaded. Run on the tick
thread it adds nothing to a tick's own time (a cutting CUSA, 480 ticks a
window: p50 6.95 ms with queries every 100 ms against 7.22 ms without) and
delays the next tick by at most its own 2–9 ms of the 25 ms period (no overrun
or tick behind in the window with a 9 ms query). Still over the 5 ms p95 gate:
the refusals that try all 25 axes (rim, leaning hand, retractor in the way) take
8–12 ms, the time going to testing 35,000 samples for each axis and to the 40
steps of the sweep. In the hidden 120 s mixed session at 1050 × 720 on the pin
(`q1b/before1050`, the Python choice on a restored copy, and `q1b/after1050`,
the native query; both are indicative, the gate rows FAIL for other reasons and
the programme's inputs differ in number: 79 and 28), each stroke's answer took
12–14 ms of restore and 35–114 ms of query before and 3.2–8.7 ms in all after
(native 1.4–2.5 ms, one retry when the hand had just moved). Input to tick start
for a cut already in contact: p50 19.9 ms, p95 65.9 ms (n = 8) before, p50 8.1 ms,
p95 23.0 ms (n = 5) after; for an activation toggle p50 49.2 ms (n = 5) before and
54.0 ms (n = 1) after, which waits for its own tick's work, not for the query.
Both sessions' strokes cut (`deepStrokes`: 909 and 484 sub-samples removed).

**Item 6, the open unexplained inputs.** A11's 480 s run (mem1440) left six
inputs unexplained in A4. Each was re-read from its command and engine rows:

| Class | A11 evidence | Now |
|---|---|---|
| `cancelGoal` sent 1 ms before Reset, no effect row | 1 | **Cancelled by the stop.** An input with no effect row and no goal outcome, followed within 1 s by `stopEpisode`, was never applied: the episode ended first. Test: the same input without the stop stays unexplained |
| Withdrawal of a tool that was already withdrawn or not drawn (`hidden mesh`, a drill withdrawn while hidden, 0.6 µm of travel then the withdrawal) | 1 | **A tool already withdrawn: no effect by law, `ALREADY_WITHDRAWN`.** **An inserted tool that is not drawn when withdrawn: outside the view**, as for a placement. It moves, but nothing in view changes. The first version required no travel and so missed real withdrawals: 14 in the 1050 confirmation run below, which predates the fix. A drawn or hidden move keeps its own accounting |
| Stationary bipolar apply with the forceps inactive (rev 3735: 0.37 µm, no removal, `noRemovalReason: NO_ELECTRODE_HEAT_DELIVERED`, no `noEffectReason`) | 1 | **No effect by law, by the engine's removal reason.** It applies only when no row has drawable travel or any other change. The engine-side line: an apply row that delivers nothing should also carry `noEffectReason` |
| Move or steer with the tip off screen (0.125–0.375 mm steps; last row `TARGET_ALREADY_REACHED` or still moving) | 3 | **Not reclassified.** The user sees at most the shaft move. The tip and its effect are outside the view. The hand card answers it in A7 |

The cancellation and the hidden withdrawal follow from the session's own
record. The apply is explained by the reason the engine stated.

An incremental stencil update was tried and withdrawn. The engine publishes
deformation as a delta of changed rows, and `episodeViewFields` keeps the array
of every unchanged row, so identity can find changed rows. The `deformation-rows`
meter of a 200 s hidden session (alloc2, 1440 × 900) then showed 4,513 of 4,548
rows changing per unit at p50 (99 %; p95 8,590 of 8,889). The soft solver moves
every node on every tick. The update and the sliver protection therefore have no
unchanged region to skip. Listing a record's keys to find the changed rows
allocated about 60 KB per unit by itself. The full pass stays the only path.

**Item 5, allocation by site.** `--heap-sampling-collected` adds objects that
were collected to the sampling heap profile, so it measures the allocation
rate by site. `--heap-sampling-workers` samples every worker isolate the same
way. The 200 s hidden session alloc2 (1440 × 900, sampled from 60 s, the build
before these changes) allocated 7.8 GiB/min on the renderer main thread. The
largest sites were not explicit allocations:

| Site (stack) | MiB/min |
|---|---:|
| Wet-floor tile reader → `NativeCorticalMotion.offsets` (all tiles, every unit) | 1,237 |
| Sliver protection → `read` | 973 |
| `episodeViewFields`, the deformation record (one array per row; 99 % of rows change) | 545 |
| `poseVertex` (head sheets) | 483 |
| Depth probe box test (`nativeProbeHits`) | 435 |
| Wet coat `update` | 223 |
| `NativeCorticalMotion.pose` | 219 |
| Accepted-surface rays (`acceptedRayGeometry`) | 179 |

A Node benchmark of the protection pass reproduced the pattern. It allocated
27 KB per call in `protect` and 13 KB in `read`. With inlining disabled the
cost moved to `read` (108 KB) and `sample` (41 KB). These functions box every
double passed to, or returned from, a call that is not inlined, so the hot
loops allocated a heap number per argument per corner and vertex. The hot
paths now pass the array that holds a position and read it inside the callee
(`sampleIn`, `correctionIn`, a `Float64Array` rest position on each sliver
corner). They keep their arithmetic in locals and store once. The changed
paths are the protection clamp, the scalar form of its Vector3 sequence, the
deformation sample, the head-sheet `poseVertex` and `at`, the probe's ray-box
test (`rayMeetsBox`, the same slab test as `Ray.intersectsBox` on the grown
box), the wet coat's attribute writes, the accepted-residual upload and the
bounds of moved sheet vertices. The arithmetic and its order are unchanged,
so every value is bit-identical. The existing kept-versus-fresh, pose and
atlas tests pass unchanged. A new test checks the ray-box answer against
three.js on 20,000 rays, including zero direction components and flat boxes.
In Node, protection fell from 0.161 to 0.048 ms per call on the 2,485-vertex
fixture, with no allocation left. The deformation record stays. Its
identity is how every consumer sees a new unit.

<a id="bleeding-supply-and-steady-flow-f6-december-20"></a>

### Bleeding supply and steady flow (F6, December 20)

D1 found every tick after a drilled vessel cost 110–125 ms: one wound bled 846 mm³/s in the app, and in its native
reproduction two wounds bled about 3,000 mm³/s each. The orifice law had no upstream resistance, so a 1 mm vessel at
70 mmHg delivered Bernoulli efflux. `bleedingSupplyRevision` 1 (default for new scenes; the law, its checks and its
parameters are in [simulator qualification](../simulator-qualification/02-sandbox-reference-cases-a-to-e-frozen.md#bleeding-supply-and-sustained-flow-f6)) bleeds a
wound at what its supply delivers. Every PTNT_9458 segment is at the 1 mm grid floor, and the wounds measured below lie
on fragments with no cell on the face of the scene (connectivity UNKNOWN), so each is fed through the declared tree
beyond the graph: 77.4 mm³/s (4.6 mL/min) at 69.7 mmHg. The reference cut flow's IQR gives 46–108 mm³/s; with
calibre exponent 1 it would be 3.2 times higher.

The same prepared start (built as D1's test builds it), four workers, unpaced, fluid family per tick:

| Workload | Revision | Flow per wound, mm³/s | Fluid p50 / p95, ms | Substeps | CG iterations | Wet cells |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| S13's arterial cells, ticks 250–450 | 0 | 2,802.6 | 16.65 / 18.19 | 9 | 648 | 1,672 |
| S13's arterial cells, ticks 250–450 | 1 | 77.5 | 0.071 / 0.103 | 2 | 16 | 44 |
| D1's two wounds, ticks 450–600 | 0 | 3,179.3 and 2,984.6 | 27.25 / 29.63 | 7 | 784 | 2,687 |
| D1's two wounds, ticks 450–600 | 1 | 77.4 and 77.4 | 0.408 / 0.432 | 2 | 18 | 199 |

Revision 0 reproduces D1's flows to the 0.1 mm³/s. D1's wounds are reproduced by cutting the hand's powered feed from
its `proto.log` as a 2 mm bore, because at `1007b042` D1's drive stops at the bone and opens no vessel on either
revision. Load 5–10 (one-minute average).

Six workers give the same digests and counters as four (the fluid family is single-threaded). Fluid p50 / p95 in ms,
steady ticks, one-minute load 5.4–6.3:

| Workload | Revision 0, 6 workers | Revision 1, 4 workers | Revision 1, 6 workers |
| --- | ---: | ---: | ---: |
| S13's arterial cells | 17.09 / 18.36 | 0.065 / 0.066 | 0.069 / 0.074 |
| D1's two wounds | 27.59 / 29.52 | 0.425 / 0.510 | 0.406 / 0.433 |

The flow each class delivers at the PTNT_9458 registered site, from transecting the nearest cell of the nearest
segment of the class: arterial `artery-1` (1,584 cells, leaves the grid, nearest cell 83.8 mm away) 74.1 mm³/s; the
nearest vein `vein-3` (3.2 mm away) 0, because the site is 260 mm above the heart and the venous pressure there is
−10.3 mmHg (air entry not modelled); an UNKNOWN fragment `vessel-angiography-380` 77.5 mm³/s at the arterial pressure.

**The cost of a stream that does not change (item 3).** The target was a sustained bleed with spill at most 3 ms p95 in
the fluid family with four and six workers, and D1's reproduction inside the 25 ms tick. The supply law meets it
without a new solver path, so no exactness risk was taken. The candidates were measured in the brief's order:

- Building the graph only when the wet set changes: S13's wet set was constant on 400 of 400 steady ticks, but the
  graph costs 0.02 of 0.065 ms. D1's stream changed its wet set on every tick, so the graph would be rebuilt anyway.
  Not built.
- Warm start: the heads of the last moving substep are already the next solve's start (state).
- Substeps from the front speed: the steady streams take two substeps under CFL 1. A coarser rule failed the drain gate in
  F3.
- Explicit routing of an established stream: not needed at these flows.

**Clotting and tamponade (item 4).** A wound left alone bleeds until it is sealed, tamponaded or the world is reset;
`clotHalfTimeS` stays 0. The bleeding-time literature found does not give a clotting time for a cut vessel of 0.5–2 mm.
Rodgers and Levin's review of 1,083 studies ([Semin Thromb Hemost 1990](https://pubmed.ncbi.nlm.nih.gov/2406907/),
abstract) found the standardized skin bleeding time no better than a non-informative test at predicting surgical
bleeding. Tamponade by back-pressure is therefore the only spontaneous stop. It is declared physics: the liquid over
the wound, a pressing tool or a clamp. At 69.7 mmHg it needs about 900 mm of blood, so an arterial wound in the open
field does not stop by itself.

**In the app (item 5), FAIL: no vessel was opened, so bleeding was not exercised.** Two hidden 120 s runs at
1440 × 900 used ordinary controls on the exposed PTNT_9458 start: the mixed session's scissors-on-vessel step, then
suction, bipolar and a second cut. Both runs finished at 40 ticks/s (worst 10 s window 39.96, owed ticks max 3).
Tick p50/p95/max was 0.28/28.85/63.56 ms in the bleeding phase and 3.46/21.71/62.92 ms in suction. The ledger stayed 0
throughout, because no wound opened:

- Attempt 1: the step's ray probe found no vessel on the displayed surface (0 retained candidates).
- Attempt 2: the scissors were aimed at the nearest bleed-capable cell next to open space (UNKNOWN
  `vessel-angiography-380`, 13.7 mm from the registered site). The app could not bring them to that working point.

The stills show a dry field and the cortex, with no liquid to judge. The nearest vessel in reach, `vein-3` at 3.2 mm,
would not bleed in this posture (−10.3 mmHg). Pool, stream, aspiration and seal in the app remain NOT MEASURED. Options
for the lead:

- Allow the harness's external-cut path on a chosen vessel cell, which is not an ordinary control.
- Give the scissors a deeper approach to an exposed UNKNOWN or arterial cell.
- Use a start or posture in which an exposed vessel has positive pressure.

The 1050 × 720 run was not attempted after two failures at 1440.

**F6b, the same demonstration by free steering (December 20).** Why the scissors did not open a vessel:

- **"Bring" is limited by a rule, not by geometry.** It offers only registered pial sites within 12 mm of the pointer's
  surface point (`SANDBOX_SITE_REACH_MM` in `desktop_bridge.sandbox_working_site`, sites from `physics_sites`). It
  never offers a vessel or a sulcus. Under load, a Bring from outside the field takes about 8 s; the bleeding step
  gave it 7.5 s.
- **Free steering reaches the vessels.** The arrows and W/S of the manipulation control reach the UNKNOWN fragment
  `vessel-angiography-486` (cell 2685020). It lies 9.5 mm below the site's pia and 10.2 mm off the corridor axis, under
  10.5 mm of open space, 1 mm of cortex and a 2 mm sulcus. Its neighbour `vessel-angiography-380` lies under
  `vein-3`, which stops the shaft 16 mm above it.
- **The scissors cannot cut a vessel wall.** Closing jaws advance only while their cost is within the grip:
  `gripForceN`, else the instrument's `gripForceCapN`, else 1 N. No instrument declares a cap and no control sets the
  grip. At the vessel wall's ASSUMED cutting toughness of 17 N/mm (a dermis tearing-mode stand-in), a 1 mm vessel needs
  about 17 N. The scissors therefore stall on the wall, whether they press with W held or come in from the side.
- **The drill opens it.** Arterial segments are 84 mm or more away. Veins in reach are at −10.3 mmHg in the
  semi-sitting posture.

Hidden run at 1440 × 900, 170 s, ordinary controls only. The drill is steered above the vessel and the ordinary
powered feed (W, then Space) runs down the shaft:

- **Bleeding.** Two wounds opened, at 77.0 and 76.7 mm³/s. The supply law gives 77.47 at zero back-pressure, and the
  difference is the back-pressure. The cavity held a steady 340 mm³; 22,188 mm³ were spilled by the end. The ledger
  closed.
- **Suction failed.** The cannula did not reach the liquid: 0.1 mm³ aspirated.
- **Coagulation failed.** The bipolar reached the wound in contact but "delivered no heat": the drilled bore leaves
  no retained tissue between the tips. The wounds kept bleeding.
- **Stills.** `f6-03-pool` and `f6-07-sealed-30s` show the bore's black margins at the edge of the dura flap and a
  small dark liquid surface at the bore. No red pool or stream is visible, because the bleeding lies about 10 mm
  deep under the flap.
- **Rate.** The worst 10 s window was 27.4 ticks/s (FAIL), in the drill phase. Tick p50/p95/max: drill feed
  0.76/59.2/72.9 ms, bipolar 3.7/115.1/149.0 ms, cut 33.9/105.8/133.1 ms.

The 1050 × 720 run was not done.

**F6c, scissors open a vessel (December 20).** Under `vesselCutRevision` 1 ([law and checks](../simulator-qualification/02-sandbox-reference-cases-a-to-e-frozen.md#vessel-wall-cutting-f6c)),
the micro-scissors' 2 N grip severs a 1 mm vessel. Two hidden 150 s runs used ordinary controls (W/S, arrows, Space,
tray). The scissors were steered to UNKNOWN fragment cell 2685020, beside it and across it, and opened it while sliding
across it, before the jaws closed. Flow, as a fraction of the supply law's 77.47 mm³/s at zero back-pressure:

| Run | Flow mm³/s | Suction | Bipolar | Ledger: bled / aspirated / spilled / held mm³ | Worst 10 s | Tick p50/p95/max ms by phase |
| --- | --- | --- | --- | --- | --- | --- |
| 1440 × 900 | 77.16, 0 while the scissors pressed the wound (contact back-pressure) | no liquid at the mouth | "Stopped at contact", no heat, not sealed | 8,024 / 0.1 (the CUSA's 331 later) / 7,473 / 220, residual 0 | 35.1 ticks/s (FAIL) | steering 1.84/118.6/125.9, suction 8.6/44.5/73.5, bipolar 6.3/112.3/142.5, cut 6.5/86.5/131.1 |
| 1050 × 720 | 77.44 → 77.31 | 45.2 mm³ aspirated | sealed by 75 s and still sealed 74 s later | 1,489 / 45 / 1,356 / 88, residual 0 | 21.8 ticks/s (FAIL) | steering 3.7/260.8/442, suction 6.7/102.8/146.8, bipolar 5.2/111.0/127.1, cut 6.6/48.0/63.2 |

- **The bleeding is not visible.** The wound lies about 9.5 mm deep in a sulcus under the reflected dura flap. In
  `f6-02-bleeding` and `f6-03-pool` the scissors are "inside tissue" at the flap's edge, and no red pool or stream
  is visible. The 30 s seal still at 1050 is a close-up of cortex and dura with no coagulated bed in view.
- **No visible vessel can bleed in this posture.** Every vessel in reach that is not venous lies in a sulcus, and the
  surface veins are at −10.3 mmHg in the semi-sitting posture.
- **Bipolar, native check.** After a scissor transection, tips held 1.5–3 mm apart and 0.5 mm into the bed seal the wound
  (0.75 J, seal share 1). With the jaws closed to 0, which is what the Sandbox's Space sends for coagulate, they deliver
  0 J: the jaws close through the tissue, so none lies between the tips.
- **Suction, native check.** The Frazier mouth at the wound or at the wettest cells (1 mm³ each) had submerged share 0.
  The blood runs off as thin films. In the 1050 run the mouth in contact at the wound drew 45 mm³.
- **Tick gate.** The native gate on an episode with scissors at the vessel passed: 402 ticks, 0 Python calls on the tick
  thread. Its jaw-closing goal was cancelled, so a wound in that episode is not confirmed.
- **Mixed session (item 5): FAIL.** The step's candidates come from the material-boundary rows the cut front publishes
  (`nearbyVesselSamples`), which list no vessel cell in an unopened sulcus (0 candidates). The steering hunk was not
  reached and is not committed.

**F6d, the cost of the scissor and bipolar stretches, the bipolar's jaws, and the session step (December 20).**

*Where the slow ticks are.* A hidden 150 s run of the F6c demonstration at 1050 × 720 was recorded with
`RESECTIONLAB_NATIVE_RECORD_DIR` (`20261220T164120-surgical-830c7a06…`, digest
`sha256:96225e068fb340707f80e114fd873888218b02d564922a77964cdbedfc37f57d`; a frozen workload, archived on the HDD under
`qc/sandbox-20261220/f6/f6d`). Replayed unpaced with four workers it reproduces that digest. Stretches are by the right
hand's instrument; transection ticks are the scissors' ticks that removed material.

| Stretch | ticks | tickMs mean/p95 | soft mean/p95 | contact mean/p95 | fluid mean/p95 | cutting mean/p95 | rigid mean/p95 | attach mean/p95 | publish mean/p95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| steering scissors in the sulcus | 1616 | 7.03/13.55 | 4.23/8.97 | 2.08/3.30 | 0.41/0.92 | 0.08/0.12 | 0.00/0.00 | 0.00/0.00 | 0.23/0.34 |
| transection (scissors ticks that removed material) | 116 | 19.85/69.65 | 14.08/66.24 | 4.36/5.99 | 0.43/0.74 | 0.63/1.88 | 0.00/0.00 | 0.06/0.15 | 0.29/0.36 |
| suction (Frazier) | 634 | 6.04/12.74 | 3.05/7.34 | 0.80/1.45 | 1.87/2.68 | 0.10/0.12 | 0.00/0.00 | 0.00/0.00 | 0.22/0.33 |
| bipolar | 1388 | 26.03/36.87 | 22.59/33.34 | 1.10/1.33 | 1.64/2.22 | 0.25/0.42 | 0.00/0.00 | 0.00/0.00 | 0.45/0.59 |

| Stretch | region | elements | contact rows | rounds | CG iterations | topology changed | at rest | soft ms mean/p95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| steering scissors in the sulcus | brain | 1015 | 131 | 1.01 | 9 | 0.03 | 0.17 | 5.3/15.2 |
| steering scissors in the sulcus | scalp | 1 | 0 | 0.00 | 0 | 0.00 | 1.00 | 0.0/0.0 |
| steering scissors in the sulcus | dura | 277 | 1 | 0.32 | 14 | 0.01 | 0.96 | 2.5/0.1 |
| transection (scissors ticks that removed material) | brain | 1191 | 176 | 2.38 | 32 | 0.89 | 0.00 | 15.1/21.2 |
| transection (scissors ticks that removed material) | scalp | 2 | 0 | 0.01 | 0 | 0.02 | 0.99 | 0.0/0.0 |
| transection (scissors ticks that removed material) | dura | 396 | 8 | 1.23 | 55 | 0.02 | 0.89 | 11.7/107.3 |
| suction (Frazier) | brain | 712 | 131 | 0.86 | 10 | 0.05 | 0.26 | 4.1/11.9 |
| suction (Frazier) | scalp | 0 | 0 | 0.00 | 0 | 0.00 | 1.00 | 0.0/0.0 |
| suction (Frazier) | dura | 229 | 13 | 0.18 | 13 | 0.01 | 0.96 | 1.4/0.1 |
| bipolar | brain | 1485 | 360 | 0.83 | 7 | 0.02 | 0.25 | 4.7/14.6 |
| bipolar | scalp | 0 | 0 | 0.00 | 0 | 0.00 | 1.00 | 0.0/0.0 |
| bipolar | dura | 331 | 0 | 3.37 | 194 | 0.00 | 0.25 | 32.3/49.6 |

The soft family carries the cost:
- **Transection.** The brain region's topology changes on 89 % of the ticks (the scissors open a new fringe), with about 176
  contact rows over 2.4 rounds; the dura region reaches 107 ms p95. This is the deep-insertion shape.
- **Bipolar stretch.** The dura region keeps solving, 3.4 rounds and 194 CG iterations with no contact rows, and is at rest
  on only 25 % of ticks.
- **Steering.** Unpaced, it costs 13.6 ms p95. The 118–261 ms p95 of the app sessions came with the session's load, not
  from this workload.

*The bipolar's jaws.* The Sandbox's Space closed a coagulating tool's jaws to 0 (`sandbox.ts closedJaws`). The tips met
with nothing between them and delivered no heat. Space now passes current at the aperture the bipolar holds (2 mm by
default); there is no Sandbox control for jaw aperture or power. Native check after a scissor transection: tips held 1.5
or 3 mm apart, pressed 0.5 mm into the bed, seal the wound (0.75 J, seal share 1); closed to 0 they deliver 0 J. Two
in-app runs at 2 mm still gave *no heat*, with the pressed tips stopped at the wound's surface.

The physics defect, for the contact and grasp owner:
- `Hand::aperture` (hands.hpp) is taken as commanded. `Contact::sweep` (contact.cpp) sweeps the pose at a fixed aperture.
- `Grasp::seat_jaws` and `Grasp::close` (grasp.cpp) stop closing jaws on material only for two `ToolFlag::Jaw` parts with
  effect `grasp` on mobile soft regions.
- The bipolar's `electrode` parts are not jaws, so its aperture closes through retained tissue with no resistance.
- Needed: admit an aperture change like a motion. Sweep the moving working parts (jaws and electrodes) from the previous
  to the commanded aperture in sub-sample steps, and stop where the tissue between their inside faces pushes back more
  than the instrument's declared closing force (`gripForceCapN`, the soft contact reaction). Keep the admitted aperture
  in the hand (`set_aperture`).

*Bleeding a user can see: not achieved.* Every bleed-capable vessel within 25 mm of the registered site lies 10 mm or
more off the corridor axis, 8.5–12.5 mm deep, in a sulcus or under tumour beneath the bone rim and dural edge. The
venous ones near the surface do not bleed at −10.3 mmHg in the semi-sitting posture. A resection toward
`vessel-angiography-457`, under 12 mm of tumour, went as follows:
- In the app the CUSA (Space and W) cut the column about 11 mm deep in 2.6 s.
- The scissors, brought back in from the site, stopped in contact 13 mm short at the cavity's entry at both sizes, and
  nothing bled.
- The cavity lies under the rim: `f6-00c-cavity` shows no new cut in the working view.

A visible bleed needs a start or posture with a bleed-capable vessel in the open corridor.

*The session step.* `physics_vessel_targets.py` (tests `tests/test_physics_vessel_targets.py`) lists bleed-capable vessel
cells near the site from the scene. It keeps arterial and UNKNOWN classes at positive pressure at the site's height, and
reports the cover along the corridor axis to open space (the start's emptied cells and moved bone flap count as open) and
any vessel or bone farther up that column. The hidden session asks it once (`sceneVessels`). The bleeding step steers the
scissors to the nearest unblocked candidate, opens it, steers the Frazier mouth onto the wound and the bipolar onto its
bed, and records `aspiration` and `sealed`. A 300 s mixed session at 1050 × 720:
- vessel cell 2685020 opened at 77.47 mm³/s;
- PASS for bleeding after scissor closure: 42.5 mm³ at the check, an episode peak of 1,869 mm³;
- aspirated 19.0 → 332.9 mm³, then sealed;
- worst 10 s window 28.2 ticks/s, in the step;
- after the step, 40.1 ticks/s with tick p50/p95 3.6/36.5 ms.

A later Reset of the programme clears the field, so the seal's hold beyond the step is not measured there.

*Tick gate on a blade-opened wound.* The episode places open micro-scissors across cell 2685020. The blade opens the wound
during the placement: 26 published frames carry `woundsV1`, the first 4.0 s before the jaw goal, and that goal is
cancelled. Gate PASS: 482 ticks, 0 Python calls on the tick thread.

**F6f, a cut drawn along a large vessel no longer stalls the tick (December 20).** Before F6f, a wound on
`vessel-angiography-6` (12,295 cells, calibre at the 1 mm floor) cost the fluid family 27.3 ms mean and 43.0 ms max per
tick, with four or six workers, while it grew by one cell per tick. That puts every tick of such a stroke over the
25 ms budget. The cause was that every change rebuilt the whole segment's supply network: each wound's shortest paths
to every inlet.

Under `supplyPathRevision` 1, which `physics_world` declares:
- Paths are counted in integer nanometres per step. A tie between inlets goes to the lower inlet group, so every cell's
  (path, inlet) label is unique.
- Each segment keeps one base label field (its cells less those of transected or sealed wounds), and each open nick
  keeps its own copy less its own cells.
- A change repairs only the cells whose label actually changes, searched outward from the removed cells.
- A load, a restore or a cell returning to the graph (a nick's seal bursting) rebuilds the segment.

Measured on the same 30-tick growth, single runs at load 4–7: 0.71 / 11.62 ms mean / max with four workers and
0.67 / 11.20 ms with six. The fluid family is single-threaded, so the worker count does not change it. The maximum is
tick 0, the segment's first build, once per load or restore. Every later growth tick took at most 0.55 ms, against
0.37 ms once the wound stops growing.

[F6f checks](../../tests/test_physics_fluid.py), on work counters (`supplyVisits`) and exact equality with the full
rebuild (reference path `fluid-supply-rebuild`) at every tick:
- A nick and a transection growing along a 3 × 3 mm vessel fed at both faces visit 2 cells per added cell, the same at
  40 and 80 mm. The full rebuild visits every reachable cell of the segment per wound.
- On the real segment the repair visits at most 209 cells per added cell (four wounds), against 12,294–49,072 for the
  full rebuild.
- A new nick costs one copy of its segment's labels.

`supplyPathRevision` 0, the scene default, keeps F6e's floating-point rebuild for any recording that declares revision
2 without it. The nine recordings (six frozen, D1's two and F6d's) reproduce their digests, and the tick gate passes:
482 ticks, 0 Python calls on the tick thread.

What a surgeon gets: cutting along a large vessel keeps the field responsive while the wound grows. The flows, and so
the pooling the surgeon sees, are the same bytes as the full rebuild.

A 200 s session after these changes (alloc3) gave, per site, before → after
in MiB/min: the wet-floor tile reader 1,237 → 6, protection 973 → 1.4,
`poseVertex` 483 → 67, the probe box test 435 → 7, `pose` 219 → 1.4 and
accepted-surface rays 179 → 64. The page total moved only from 7.8 to
6.5 GiB/min, because that session spent longer in fluid. Its new largest site
was the native liquid record (`nativeFluidBodies`, 605 MiB/min). In a Node
benchmark on a 226-cell pool, its level search allocated about 3 MB per call:
a closure re-summing every slab height for each of 48 bisection steps. The sum
is now a module function with index loops, in the same cell and height order.
The body walk uses a constant neighbour table. The wall mask is compared in
place and copied only for a rebuilt slab. One record went from 3.5 MB and
8.4 ms to 0.26 MB and 1.2 ms. The 16 liquid tests, including the drawn volume
at the level, pass unchanged.

**Main-thread cost during cuts, item by item.** These are 160 s hidden
profiled sessions at 1440 × 900 on the pinned `b7a1894e` world, in ms/s of
cut and hold-cut phases. They are indicative. Launch load was 5.07 / 7.48 /
10.7 / 4.45, swap 911 → 895 MiB.

| ms/s during cuts | A11 (prof0) | Item 1 (prof1d) | Items 2–3 (prof3) | Item 5 (prof5) |
|---|---:|---:|---:|---:|
| View install (`setSurgical`) | 339 | 281 | 262 | 295 |
| Accepted surface motion | 102 | 33 | 34 | 37 |
| Band re-pose (`poseMaterialBand`) | 142 | 144 | 130 | 163 |
| — sliver protection | 40 | 37 | 37 | 52 |
| Frame render / attributed to `needsUpdate` | 230 / 102 | 253 / 110 | 225 / 96 | 244 / 101 |
| Garbage collector | – | 13.5 | 9.9 | 12.1 |

Per-second rates follow how much wall exists while cutting, which differs
between sessions: prof5 cut for 54 s against 39 s in prof3. The meter's
own normalisation shows protection at 0.123 / 0.127 / 0.129 / 0.130 ms per
1,000 protected vertices (prof3, alloc2, alloc3, prof5). Its CPU time is
unchanged. Item 5 removed its allocation, not its arithmetic.

**Confirmation (item 7).** The lead could not be asked mid-run whether HEAD's
native default is safe. The pin is therefore `b7a1894e` again: Python and
native binaries, `_physics_cpp` `153063a3…`. Its desktop is A11's plus every
committed A12 change up to `583f3c41` (`refresh.sh` applies `git diff
aa04f9a6 HEAD` for the A12 files to the pin's own copies). HEAD's P3b2
desktop changes need its newer physics and are not in the pin. Each size ran
one hidden 600 s mixed session with recording off.

| Gate | 1440 × 900 (load 5.29 → 5.01) | 1050 × 720 (load 4.41 → 6.48) |
|---|---|---|
| Hidden, recording off | PASS | PASS |
| Programme | NOT MEASURED | NOT MEASURED |
| Completed fps, session / worst active 10 s | FAIL 42.2 / 20.4 | FAIL 48.4 / 27.8 |
| Physics ticks/s, session / worst 10 s; tick p95 | FAIL 11.8 / 2.9; 293 ms | FAIL 40.0 / 19.8; 25.3 ms |
| Backlog | FAIL, growing | not growing (gate NOT MEASURED) |
| Clock 1, tool response p50 / p95 / p99 | 80 / 746 / 1,817 ms (n = 150) | 70 / 461 / 2,587 ms (n = 384) |
| Clock 2, physical effect | 106 / 655 / 746 (n = 30) | 117 / 323 / 589 (n = 87) |
| — first contact / in contact p95 | 646 / 746 | 560 / 323 |
| A4 accounting | FAIL: 194 inputs, unexplained 1, lost 0 | FAIL: 496 inputs, unexplained 48, lost 0 (A7: 5) |
| Stale frames; wall older than its pose | 1,675 of 27,359; 0 | 2,294 of 28,857; 0 |
| Memory MiB/min renderer / GPU / main / sidecar (whole run) | −17.1 / −0.6 / −11.3 / −11.5 over 617 s (gate NOT MEASURED) | FAIL +15.0 / −6.6 / +19.1 / −46.5 over 570 s |
| After 120 s warm-up (memfit) | −49.3 / −1.2 / −11.5 / +2.6 | +19.2 / −2.2 / +15.6 / −37.4 |

Swap was 895 MiB throughout. The 1440 session lost its physics after the
drill and the hard impact, about 110 s in. For the rest of the session the
native tick averaged 124 ms (p50 23, p95 300, max 712). In the run's own
window (12:19:40–12:30:52) the sidecar averaged 102 % CPU, with a thread
above 40 % in 245 of 309 two-second samples. The renderer averaged 61 % on a
machine at load 5. It is the native tick, not the renderer, and the programme
stretched: a 277 s hold at 6 ticks/s, fluid at 9. A11's 1050 run showed the same collapse (26.8 ticks/s). Clocks and
install at 1440 carry that tick: queue to tick start 254–288 ms p95 and the
applying tick 275–302 ms p95.

At 1050 the physics held 40 ticks/s. Compared with A11's 1050 run, the worst
10 s went from 26.9 to 27.8 fps and clock 2 in contact from 423 to 323 ms p95.
The renderer slope went from +66 to +15 MiB/min, main from +21 to +19. Both
still exceed 10. Cuts in contact (n = 28) spent, at p50 / p95: queue to tick
25 / 143, applying tick 21 / 57, credit wait 6.2 / 36, worker 7 / 80,
install 22 / 40, apply to frame start 32 / 106, frame CPU 2.8 / 35 and GPU
fence 18 / 51 ms, a total of 151 / 313. The credit wait is not under 10 ms
p95 (36 ms). A11 measured an overlapping two-credit build making clock 2
worse, so the single credit stays.

The A4 unexplained inputs at 1050 are classes already named: 30 moves or
steers with the tip off screen, 14 withdrawals of a hidden drill (the rule
fixed after this run) and 4 hidden moves or steers. All 30 off-screen moves
come from cycles 3 and 4 of the programme. There the harness aimed at
targets outside the 1050 view: the pixel was clamped to the viewport corner
and the aim errors were 5.8–15.9 mm, against ≤ 3.4 mm in cycles 0–2. No A11
1050 run reached cycle 3. A11's 1440 run did, with no off-view aim. This is a
framing limit of the harness programme at 1050 late in a session, not a lost
input.

**Install against session time.** Cut-unit main-thread install p50 / p95 in
ms by minute:

| Session time | 1440: install (tiles) | 1050: install (tiles) |
|---|---|---|
| 0–60 s | 9.3 / 24.6 (57) | 9.4 / 24.2 (49) |
| 60–120 s | 21.5 / 32.7 (95) | 18.8 / 34.0 (79) |
| 120–180 s | 36.5 / 104.9 (159) | 20.0 / 42.8 (115) |
| 180–240 s | – | 28.8 / 43.7 (148) |
| 300–360 s | 77.3 / 82.9 (165) | 25.6 / 48.0 (176) |
| after the Reset at 360 s | – | 6.1 / 8.6 (11) → 21.5 / 36.3 (130) |

It is not flat. It still grows with the drawn wall and resets with it, so the
item 3 target of 8 ms p95 is **FAIL**. Late cut units at 1440 spent 66 ms in
the material band update. Wall films took 31.8 ms, the field flush 23.6,
the native liquid record 19.5 (a large pool after 134 s of irrigation), the
surface ray 16.1, a head-band mesh build 10.0 and protection 8.8. Each of
these runs over the whole wall or the whole pool per unit.

**Final stills.** The confirmation pin, carrying every A12 change, drew A11's
stills at both sizes. They were compared with the CPU-path stills of item 1,
taken before items 2–6 on the reference paths. Island, overview, pool, pool
profile and vessel are identical or differ only in the session clock: at most
0.02 % of pixels by more than 8 levels, and 0 to 2 levels on several views.
The flap differs on 1.1–1.25 % of pixels in the field view and 0.47 % in the
app view, all on the folded scalp, which is the gravity settling recorded
above. The flap app still and its difference image were opened. The panels,
slices and overlays are unchanged.
