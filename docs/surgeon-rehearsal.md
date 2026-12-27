# Surgeon-perspective rehearsal

The source anatomy, RAS-mm affine and persistent source-cell identities remain
authoritative. No policy fitting, RL retraining or dataset acquisition is part
of this work.

## What the surgeon needs the night before

The rehearsal exists to help one surgeon decide seven things about one patient.
Each change to the rehearsal names the need it serves, and work is ranked by how
much it helps these decisions. Literature on surgical rehearsal reports gains in
anatomy, strategy and confidence more than in measured outcome, which is why
corridor anatomy on the patient's own scan ranks above finer tissue physics.

| Need | Decision | What the rehearsal must show |
| --- | --- | --- |
| N1 | Where to put the craniotomy and corridor | The head as positioned, the incision and flap on the real scalp and skull, and the corridor from cortex to tumour |
| N2 | Where eloquent cortex, tracts and vessels sit relative to that corridor | Named arteries, veins and tract bundles with their distance from the working tip, each marked with its evidence |
| N3 | What each depth will look like | Scalp, bone, dura, arachnoid and pia, gyri and sulci, white matter, tumour rim and core, drawn from the scan at the depth reached |
| N4 | How tumour and brain will behave | Tissue that yields, tears or bruises under the instrument, tumour that debulks at a believable rate, and a cavity that forms |
| N5 | Where bleeding will come from | Bleeding bound to the vessel that was cut, arterial or venous in character, pooling and hiding the field until controlled |
| N6 | What navigation gets wrong after brain shift | Registered preoperative pointer readouts during surgery. The debrief can compare them with the simulated shifted anatomy. |
| N7 | When to stop | A local view of the wall and its visibility, preoperative tract estimates, and available functional observations. The debrief can measure the residual and audit harm. |

Ranked work, highest first:

1. A complete procedure, positioning to closure, on real head anatomy (N1, N2, N3).
2. The depth picture: the scan carved by the removal, scan-textured cut walls and a smooth cavity (N3).
3. Tract and vessel distance at the working tip, the stimulation estimate and the stop cues (N2, N7).
4. Bleeding from the named vessel, pooling, and haemostasis that depends on vessel size (N5).
5. Brain shift at dural opening with a navigation pointer (N6).
6. Injury in place of refusal when an unsafe move is made (N4, N7).
7. Instruments that work at operative rates with two hands (N4).
8. Interaction speed, which supports every item above.

The gap ledger in [current status](current-status/02-real-time-engine-work.md#operative-realism-gap-ledger)
records which of these are closed.

The latest visibly excavating, active-suction example and precise local evidence
are described in [Operative demonstration](operative-demonstration.md).

## Complete procedure on a host head

`scripts/build_host_glioma_rehearsal.py HOST DIR` builds a working grid from any
prepared study with scalp or skin, skull, cortex, white matter and a tumour
layer; `scripts/rehearse_host_glioma.py run DIR/host-rehearsal.ressectionlab
--landmarks DIR/landmarks.json --output NEW` drives the whole procedure through
the desktop bridge in the operating-table frame, saving a named checkpoint after
each step (`--resume` continues one), and `audit NEW/complete.ressectionlab
--require-complete` replays it uncached. The motions live in
`scripts/host_rehearsal_actions.py` and the aspirator plan in
`scripts/host_resection_plan.py`.

For the November 28 case, add `--operative-scenario` to the build command.
To verify a saved branch in separate cold and warm desktop bridge processes,
run `scripts/rehearse_host_glioma.py reopen NEW/complete.ressectionlab --output FRESH_DIRECTORY`.
The verifier checks the recorded action, events, state chain and cache admission for both opens.

For a prepared host with a registered angiographic surface asset, run
`.venv/bin/python scripts/prepare_host_vessel_lumens.py SOURCE ASSET LANDMARKS NEW` to bind
local vessel geometry to an intact case. Keep its `operative-source-surfaces.npz`
beside the saved `.ressectionlab` file when moving the rehearsal. In
**Inspection cutaway**, focus on an exposed vessel and narrow the microscope
field to inspect a cross-section. The centre can be open while picks on the
surrounding wall return vascular material and picks beyond it return brain.
In a burr hole, deeper material may look like a pale disk. Picking the cut
plane distinguishes that view through the hole from retained bone. The
preoperative scan continues to show the source anatomy. Pressure experiments
require an explicit local interval and assumed boundary conditions.
[Vessel geometry and evidence](vascular-graph.md#hollow-vessels-in-the-ctrl_1277-research-rehearsal)

The Edition 06 film shows the consequences in the ordinary microscope.
At 0:33 the bone flap is parked beside its seat. At 0:58, with both tools
clear, an angular cavity is visible near the fitted vessel. The pointer
returns at 1:00 and reports the preoperative estimate with uncompensated
shift. At 1:29 a retained dressing covers the centre of the tested field.
The two exposed-edge surveys each record recurrent mixed fluid before the
operator stops at 1:41. Neither the film nor the registered scan identifies
the functional boundary at that point. At 1:56 the scalp has closed and
both tools are withdrawn. The five-page packet on the research drive
includes the matched material sections, separate pressure experiment,
and ten questions for an independent surgeon. [Evidence location](local-storage-ledger.md)

In the Edition 06 bimanual pass, the grip readout follows the engine’s
1.5 mm spherical contact query. At 1:06 the cue says the suction contacts
the lip. The recorded revision-3 instrument at #350 has its open end at the
endpoint of the working capsule. The nearest corners of the two held
cortical cells lie 0.65 and 1.05 mm beyond that plane after tissue
displacement. No adjacent cell intersects the rendered bore or metal rim.
The spring force and release describe a modeled hold across this gap. [Gap ledger](current-status/03-solid-tissue-and-vessel-wall-inspection.md#solid-tissue-and-vessel-wall-inspection)

The recovered V2 procedure cuts the scalp full thickness with a 22 mm blade along a horseshoe seam,
stepping finely beside bone and re-cutting any attached column, gripped 4 mm
inside its rim and rolled back 100 degrees about its base onto a retaining
stay. No scalp-edge Raney clip is placed: the host declares no scalp vascular
source, so scalp-edge bleeding is not simulated. A lateral burr hole is drilled
through the full local thickness, the guarded router follows the inner table
all round with its foot in the assumed epidural plane (dwelling where thick bone
is ahead), and the free flap is carried to its three-pad rest. Closed scissors
divide the dural seam at the depth of its deepest cells and the dura is folded
back on a stay. The exposed cortex is stimulated at the planned corticotomy
(result unknown: no functional evidence exists). The aspirator opens an 8 mm
corticotomy with vertical strokes, then debulks the tumour in 2 mm layers
through it, each line of approach checked against a prediction of what has been
cleared and each stroke turning at most 15 degrees between positions. After the
corridor the tip ball never touches vessel, dural or bony cells, and touches
non-target brain only within 7 mm above the tumour in its own column: through
one corticotomy a straight aspirator cannot undercut a tumour that widens below
its top without opening that roof, and the run reports what it removed. The
cavity wall is then worked at 0.4 power on a 1 mm raster. The cavity is
irrigated and suctioned and a counted cottonoid is placed and retrieved. On
scenes with `vesselBleedingV1`, bipolar seals a modeled vessel wound or
tumour-bed ooze it touches (see the staged continuation below). Closure returns the dura and scalp about
their hinges and sutures their anchors, and replaces and fixes the bone flap.
The provenance and assumptions of the host anatomy are listed in the
[toolbox API](surgical-toolbox-api.md#generated-scalp-bone-and-dura-exposure).

`--operative-scenario` builds a separate V3 research case on the same working
grid. On EDEN2020 CTRL_1277 lesion 02, the head is placed left lateral with
the right anterior-superior opening uppermost. The entry-to-centroid axis
is 29.7 mm. The source arcuate estimate overlaps 3,057 of the 13,696 generated
tumour cells, including tissue attributed to tumour in the exclusive material
map. The planner checks the entire estimated bundle and the swept instrument.
Its approved inputs for choosing treatment are the preoperative geometry, the
exposed field, registered pointer and contacted probe. Patient function,
histological margin and completeness of the vascular tree remain unknown.

For CTRL_1277 lesion 02, the right-sided opening admits a shallow approach to
the generated rim. The axial plan traverses an estimated 5 mm of cortex and
1 mm of white matter. In the initial survey the first sampled rim point was
6.5 mm below the exposed surface. After the same two cortical columns moved
1 mm, the operator repeated the survey, navigation and stimulation. From the
revised surface the estimated rim and inner sample lay 5.5 and 8.5 mm deep.
At the inner sample the estimated swept-tool clearance was 2.32 mm
to the arcuate bundle. The model reserves 2 mm for navigation uncertainty.
At dura-open, 679 of the 680 projected columns were readable and 429
were eligible as starts after applying the aperture and fixture clearances. An independent check of 11,963 directions found a 20.6° approach
with a 5.5 mm path to the first sampled rim point. It ended 0.08 mm from the
axial endpoint and reduced arcuate clearance to 2.14 mm. Even before testing
path access, the preoperative contours and unchanged tool and uncertainty
envelopes for this opening allow only four superficial endpoint cells within 2.27 mm of the
axial endpoint. They admit no central endpoint above the lesion-centroid plane.
This supports one shallow corticotomy and reassessment with deeper tissue left
in place when local functional response is UNKNOWN.

A different right frontal opening is a preoperative option on the same source
grid. Across all 13,696 lesion voxels, no central endpoint meets the full
instrument and structure buffers. Five cells nevertheless fit the nominal tip
and named-structure clearance before the opening-specific footprint check.
One additional superficial rim site lies 15.7 mm from the recorded plan’s
terminal site, next to the estimated inferior fronto-occipital fasciculus
(IFOF). A proposed opening centred at patient RAS [37.6, 63.1, 46.6] mm is
28.5 mm from the recorded scalp entry. A 23.1° tool line from the outer
cortex reaches the candidate in 9.5 mm and crosses about 1 mm of unlabelled
space. Its minimum estimated clearance is 2.05 mm to IFOF and 7.27 mm to
represented vessels. The 0.05 mm spare clearance is much smaller than a source
voxel. Sulcal vessels, local function and shift along this approach are
unknown. The alternate flap, tool motion and operative consequences have
never been rehearsed.

Through the recorded inner-wall withdrawal at action 362, the aspirator had
removed 8 mm³ of generated rim, 60 mm³ of cortex and 11 mm³ of white matter.
The deeper pass at reduced power earned no additional tumour credit. The
source-grid audit also found 13 arcuate and 10 frontal-aslant membership cells
among the 1,361 mm³ removed during drilling and kerf cutting. All 23 cells
were assigned to skull in the exclusive material map. They map to 11 original
1.35 mm host voxels carrying both the estimated cortical-bone label and a
tract label, 23.0–26.5 mm lateral to the aspirator axis. None of the 79 mm³
removed from brain and generated rim had a named tract membership. This
inconsistency between source estimates limits interpretation of the memberships
as anatomical injury. It remains visible in the debrief.

### Staged continuation from a paused bed

`scripts/host_staged_operation.py` continues a rehearsal that paused for
reassessment (`run PAUSED.ressectionlab --resume --landmarks L.json --output NEW
[--cache DIR]` with `rehearse_host_glioma.py`; a stage checkpoint such as
`resection-stage-2`, `stage-5-wet` or `stage-5-controlled` resumes the same
way, inside the stage it was saved in). The scripted operator plans from the
case's exact segmentation with no segmentation error; only registration error
and intra-operative shift are modelled. Its plan target, vessel estimate,
tool-path tissue mask, shaft clearance and cavity-shape check read the scene's
exact labels, so its residual estimate is close to the hidden truth. Its
stages are:

1. **Paused field.** The operator surveys the pooled bed and tries the left
   Frazier. Where the lumen cannot reach the pool, the recorded decision is to
   open the planned corridor first; its note quotes only the gains of the
   recorded 20 s looks.
2. **Re-registration.** Visible cortex 5–10 mm from the corticotomy is compared
   with the preoperative cortical top (the sag), the tracked pointer reads the
   image at the corridor and the subcortical probe advances, energised, to
   contact. The plan moves the preoperative contour down by 0.8 of the measured
   surface sag, rounded to whole grid cells (4 mm, four 1 mm cells, for a
   5 mm sag).
3. **Corridor and stages.** CUSA V4 lines run through one pivot halfway
   between the observed cortex and the lesion roof: six vertical neck lines
   (a 6 mm neck for the suction lumen), then pivot-fan stages at tilt rings
   0 and 7° (stage 1) and 14° (stage 2). Extent-stage lines may tilt up to 42°.
   The tip runs from 3 mm above the cortex to the deepest point where
   its centre stays 2 mm inside the planned extent (the preoperative contour
   less cells within 3 mm of a tract estimate outside the lesion and vessel
   cells), retraces with the tip running and turns only above the cortex.
   Within 4.5 mm of a vessel estimate the tip runs, and retraces, at the
   profile's sparing amplitude, where vessel walls take no dose. Partial
   strokes are accepted progress: the next action continues from the
   accepted tip. For tilts above 14° the idle assistant parks beyond the
   handpiece sweep; a meeting with the other hand stops fragmentation, backs
   the tip out with suction only, parks the other hand and re-enters once,
   after which the line is recorded as skipped. After the central core, extent stages aim lines from a
   3 mm disc of origins at the pivot depth (a corticotomy cone of up to 6 mm,
   widened to a 5 mm disc and an 8 mm cone after the first extent stage)
   at the planned extent the operator's own tool path has not yet swept,
   septa first, worked centre outward. A line is worked only if it would open
   at least 12 mm³ of that extent; a stage with no such line stops the
   resection as limited exposure. After each stage the operator's cavity
   is checked for separate components and retained walls under 3 cells, and a
   field-control pass (suction, a pressed patty for 6 min, suction, a 5 s look)
   is saved as a `stage-N-wet` / `stage-N-controlled` checkpoint pair. The
   number of extent stages (four) is a declared time budget, not a stop rule;
   when it is spent the stop is recorded as `declared-budget-spent` (category
   operator time budget) with the uncovered extent left in place and measured
   in the debrief.
4. **Stage review.** Suction (the Frazier where its lumen fits, otherwise the
   aspirator's own suction at zero amplitude in the tunnel it cut), a 5 s
   look, a navigation reading and a subcortical estimate at the wall of the
   worked line nearest a tract estimate outside the lesion. A reading inside
   the 3 mm stop band closes that ±40° sector. The engine's raw probe distance,
   which is zero inside the lesion where the source arcuate mask overlaps the
   generated tumour, is recorded beside it.
5. **Haemostasis.** Suction, matched 20 s windows, wet bipolar on recurring
   visible columns, a conforming haemostatic lining (field dressing revision
   3), a pressed cottonoid patty (revision 5) held for a timed tamponade and
   retrieved for the count (re-read where the engine shows it, retried once,
   a failed retrieval recorded), then a suction sweep of every worked tunnel.
   Lining and patty spread only through the vacated cells, 6-connected from
   the delivery face and at most 30 mm along that open path, and cover and
   press only wall cells face-adjacent to it: a sheet in one tunnel never acts
   across a septum. The superseded patty law (revision 4) walked from wall cell
   to wall cell and could cross a thin septum; it is kept only so recorded
   episodes replay.
6. **Closure readiness.** After a recorded stop decision: suction, two
   consecutive 20 s windows over a footprint that must contain every column
   of the current cavity (removed intracranial tissue at its shifted position),
   and an `assessClosure` action (guarded). At every window end at least 0.9
   of the footprint columns and of the cavity columns must be seen; hardware
   and pooled liquid both count against that. Each window reports the signed
   change of every column whose liquid the view attributes: the gross gain and
   largest column gain stay under 1 mm³, and a net loss (liquid draining into
   volume the view cannot see) under 0.1 mm³. The record is bound to a digest
   of the removed cells and vessel wound identifiers and is valid for 120 s
   of simulated time; every closure transition taken while the dural opening is
   uncovered is checked against it. The engine ledger (open wounds, blocked
   reservoirs, active ooze) is recorded beside the record but never decides
   closure and never reaches the operator. Closure over bleeding the windows did
   not show is recorded as unseen bleeding, a postoperative haematoma risk in
   the debrief.

The lining, patty and readiness laws are documented in their source modules,
`src/resectionlab/surgical_cavity_lining.py` and
`src/resectionlab/surgical_closure_readiness.py`. They are opt-in by action
field (revision 2 dressings and every episode without these fields keep their
committed law and state identities), and every constant is assumed-research.
The view's `displayFieldPoolsV1` (gravity unit and per-pool free-surface
level) is built from the whole fluid inventory for drawing only; it is not an
operator observation.

The scenario starts a 60 s settling clock at physical dural opening and uses the recorded head orientation. Its six equal increments reach a maximum assumed sag of 5 mm. On the first integrated run the first 0.83 mm increment occurred with zero added or removed fluid. Suction records mixed fluid. CSF loss, brain compliance and cavity collapse are unmeasured on CTRL_1277. The operator can repeat a surface inspection before entering the cortex and compare the same unobscured physical columns. This comparison measures the height at the column and cannot identify an individual tissue point.

The opening-dependent shift is an assumed gravity scenario. In a different
person, five held-out RESECT Case3 before/after ultrasound landmarks had a
3.012 mm identity RMS error and a 0.843 mm rigid RMS error. Transporting the
earlier tumour mask to the later cavity decreased overlap from 0.312 to 0.288
on the same support. These measurements concern sparse retained-anatomy
correspondence. EDEN CTRL_1277 has no paired intraoperative image with which
to measure the shift of this synthetic lesion. [Paired image and cavity measurements](data-rebuild.md#case3-target-and-after-resection-cavity).

In Rehearse, **Surgeon / Microscope** installs a fixed optical camera with angle,
working distance, field size, focus-plane offset and operative light controls.
Tools never drive it after initial placement. Opaque retained anatomy occludes
the field, including cavity walls; ordinary hidden-layer/transparency/clipping
choices cannot create an unlabelled see-through surgeon view. Use the explicitly
labelled inspection controls for those views. Center on the accepted tip is a
one-time command. The external camera and microscope settings survive native
save and cold restart. Focus changes the optical plane; depth-of-field blur and
stereo optics are not modeled.

**Enable revised instrument mechanics** is an explicit action after withdrawal
of both hands. New UI actions select revision 2; revision-1 episodes offer
**Upgrade operative tool geometry**. It selects finite CUSA V3, actual capsule working contacts, bounded
blade cuts, closed bipolar contact, checked fragment evacuation and physics-state
jaw articulation. Older recorded prefixes keep their prior semantics. See the
[15-tool audit](surgeon-tool-audit.md) for the baseline, fixes and approximation
limits. Generic metal/capsule proxies are shared with collision geometry;
manufacturer geometry, hand dynamics and calibrated forces remain unresolved.

**Patient position and gravity** supplies supine, prone, left/right lateral,
park-bench and semisitting presets, table tilt, head orientation and estimated
operative-site height. A recorded setup action settles one second of existing
local lattice mechanics and conservative field flow. The comparison describes
gravity, local modeled shift and static-column height/pressure changes. The
[source-backed posture model](patient-position-model.md) documents coordinates,
units, numerical bounds and explicit assumptions. Venous outflow, CSF buoyancy,
ICP, perfusion and neurological outcomes are unknown.

## Run and verify

Launch a prepared saved rehearsal on the secondary display without taking focus:

```sh
./scripts/launch_poc.sh --secondary-display --case /absolute/path/to/example.ressectionlab
```

`scripts/prepare_surgeon_rehearsal.py SOURCE NEW_OUTPUT_DIRECTORY` prepares a
source-bound example under ignored `testcases/`. It records an explicit research
exposure using historical CUSA, then finite-capacity revised CUSA, irrigation and
same-prefix posture branches. Source arrays remain intact. The source must carry
an existing standard V2 mapping/profile and mapped tumor; no missing anatomy is
invented. The script refuses overwrites and checks canonical replay.

Local patient paths, exact launch/reproduction commands, capture inventory,
recording, test logs and known failed attempts belong in the ignored
`testcases/outputs/surgeon-physics-20261028/README.md`, following local working
instructions. They are not required source assets in a fresh checkout.

General checks:

```sh
pnpm -C desktop build
pnpm -C desktop test
.venv/bin/python -m pytest tests/test_surgical_revised_tools.py \
  tests/test_surgical_position.py tests/test_surgical_position_integration.py \
  tests/test_surgical_tools.py tests/test_surgical_cusa_v3.py \
  tests/test_surgical_physics_v2_integration.py tests/test_surgical_frame_replay.py \
  tests/test_shared_surgical_guards.py tests/test_workspace_persistence.py -q
```

`desktop/electron/verify-surgeon-rehearsal.cjs` uses `SURGEON_CASE` and a new
`SURGEON_OUTPUT` under `testcases/`. Set `SURGEON_PREPARED=1` for the prepared
example, and `SURGEON_RECORD=1` to collect observed native frames. The verifier
starts the real app with `--automation-hidden`, captures with `stayHidden`,
checks that the window was never shown and preserves its input. It verifies
changing native anatomy against fixed optics, both tool poses, blocked exchange,
playback/pause/scrub, posture differences, optical/physiology separation,
Undo/Redo, branch, actual position application and native save.
`SURGEON_REOPEN=1` and `SURGEON_EXPECT=<previous report.json>` perform a separate
cold-restart check. CPU timings report frame submission including test overhead;
they are not guaranteed FPS. Replay may buffer while exact native observations
and local surfaces are admitted.

For a host with anatomy-only functional evidence, stimulation records the
registered preoperative image site and distances to the estimated tracts,
including overlapping tract and tumour labels. It leaves motor, language
and visual function UNKNOWN. The published motor relation was measured in
19 patients with monopolar subcortical stimulation and MEP monitoring. Its
300 µs fit is context for that protocol. It cannot establish an individual
language response. [Shiban et al., DGNC 2012](https://www.egms.de/static/de/meetings/dgnc2012/12dgnc093.shtml)

For an excerpt, use `scripts/plan_glioma_walkthrough.py` with the saved
history, `--window-size WIDTH HEIGHT` and one-based `--capture-actions`.
`--site-focus SHOT_ACTION FOCAL_ACTION` aims the microscope at the recorded
tool or inspected bed site. The hidden desktop recorder checks each selected
action and microstep against the submitted GPU frame. The encoder holds the
captured observations for viewing. The movie receipt lists their video-frame
intervals and the decoded verification checks those intervals against the capture.

Use `--paired-microscope-sweep BEFORE_INSPECT AFTER_INSPECT` to add an
ordinary second look through the exposed field. Choose two accepted treatment
inspections with both hands withdrawn. Each look starts at zero tilt, uses the
bed site publicly inspected at the earlier boundary and then tilts to 20°
at azimuth −135° with a 160 mm working distance and a 22 mm field. The film
marks this as optical motion with the simulation clock held at the accepted
boundary and identifies the field HUD as the last measured axial field.

For the registered CTRL_1277 Law 3 Frazier passage, an optional fixed
microscope view exposes the moving edge beside the shaft. Before the
sequence, use **Apply microscope focus** at RAS
`[43.866653, 39.502270, 34.963922]` mm, set the working distance to
160 mm and the field to 12 mm, then set **Viewing angle** to 32° and
**Angle direction** to 105°. Keep that view through the cut, irrigation,
aspiration, grip and withdrawal.

In matched accepted states, this view showed 97 pixels of supported wall
moving by at least 0.05 mm at 1440 × 900 and 61 at 1050 × 720. The 16°/150°
and 28°/15° views exposed none by the same depth check. In the 32°/105°
view, the projected motion of the visible wall had a median of 4.39 and
3.51 pixels respectively, and the wet-to-cleared change was more visible at
both sizes. The two acquired source owners moved 0.395 and 0.408 mm. Their
positions are engine measurements. The visible motion is measured on the
neighboring wall, with the ordinary instrument drawn. Captures and depth
measurements are in `qc/engine-continuation-20261203/frazier-optical-axis/`.
[Evidence archive](local-storage-ledger.md)

The practice timeline keeps every accepted boundary and its state identity.
Selecting a boundary retrieves its full events and waypoints. This keeps a
2,928-action host rehearsal inspectable within the desktop response budget.
The saved operation and independent replay still contain every original
action, event and intermediate state identity.
