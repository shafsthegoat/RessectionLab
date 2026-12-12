# Access planning v1

[Frozen protocol](../../manifests/experiments/access-planning-v1.json). The
experiment concerns simulated surgery on scan-derived heads with generated
tumours. Cortex, white matter, skull, scalp, vessels and tracts are estimates.
Dura is assumed. Patient function, actual lesion boundaries, venous anatomy,
vascular territory and perfusion, and calibrated tissue response remain
unknown.

## What restricted v1

A read-only review on December 3 found that most of v1's limits came from the
planner and the scripted operator, not from the anatomy or the opening.
Version 2 removes these limits under a new frozen protocol and keeps the
results below as recorded. The v2 protocol is frozen in
[its experiment declaration](../../manifests/experiments/access-planning-v2.json); its result file was not
written before the branch closed, so no v2 result is claimed here.

- **Planner.** Every axis passed through the lesion centroid. Only three
  axes were tried, and any axis more than 50° from the grid's +k was skipped,
  so the CTRL_1277 table used one axis. Head position changed gravity only.
  `build-plan` accepted only axial cones, so projection rows such as CTRL_1686
  C03/C06 could not be built. The selected C01 row had a predicted reach of
  0 mm³. The tract objective summed overlapping tracts. Rows at 22 mm used
  recorded bodies; rows at 26 and 30 mm used a synthetic model. The cavity
  was the ball at each reachable tip, not the line that reached it. As a
  result, CTRL_1686 reported 0.00 Frazier pool reach in all 54 rows.
- **Portal comparison.** Portals were confined to the opened dura and used
  one straight line each, with tilt at most 42°. They inherited the
  recorded ±40° closed wedges about the old pivot.
- **Operator.** Every line passed through one pivot disc of radius at most
  9 mm. The corticotomy could grow only to the 11.5 mm entry-zone disc.
  A single wall reading in the 3 mm band closed a ±40° wedge at every depth.
  Three closures covered 59% of the azimuth. At the CTRL_1277 stop, 2,685 of
  the 6,284 mm³ of remaining extent lay in closed wedges.

## Frozen selection and historical failures

The frozen rule visits tumour-02 hosts in catalogue order after CTRL_1277
and wraps around. It selects the first with at most 1% infratentorial
overlap, a centroid nearest cerebral tissue, skull, vessel and tract
estimate layers, and a successful default operative build. Missing or empty
hindbrain estimates leave the overlap unknown. Ranking requires represented
vessel cells and nonempty declared tract membership.

The first eligible host was CTRL_1686. The native source mask had 7,115 lesion cells, zero
overlap with estimated cerebellum or brainstem, and a nearest brain-role
cell in cerebral white matter. The preparation supplied skull, vessels,
and seven tract-estimate layers. The first nominal build succeeded.
Resampling the source produced 15,629 mm³ of lesion on the 1 mm working
grid, with scene ID
`sha256:07fdd43fdd5dbad5a385e15fc8df5a570f56de2607240136353d2e2d33475333`.

- **CTRL_0866, historical opening.** The rebuilt nominal scene matches the
  historical scene. The original course reproduces `Footplate course leaves
  its window at [-3.16 -22.98]`. The 720 sampled positions around the circle
  have a positive local window, with a minimum of 0.28 mm. Fitting the
  interpolated heights together on the actual chords and roll transitions
  produces a 513-pose course that passes the geometric window and stock
  checks. This is a geometric result.
- **CTRL_0933, historical opening.** The rebuilt nominal scene matches the
  historical scene. From the intact source, all 95 preceding actions
  reproduce their archived IDs. Preview of action 96 reproduces the
  `SHAFT_COLLISION` partial at fraction 0.9174311927. Two remaining skull
  cells at table coordinates `[25,-2,-9]` and `[26,-2,-9]` mm touch the
  guard at the requested pose. Both cells are inside the declared burr
  port. The adapted operator plans additional drill passes over residual
  stock in the guard's deployment footprint, using the declared port and
  the existing drill and cutter guards.

Raw receipts are under
`qc/engine-continuation-20261201/access/` on the owner's data drive.
`selection.json` records the eligibility check and nominal build.
`geometry-smoke.log`, `footplate-0866-fitted.json` and
`seating-0933/seating.json` preserve the failure measurements.

## What stopped the recorded CTRL_1277 operation

The staged operator inherited a nominal extent of 9,329 mm³ from the
13,696 mm³ generated lesion contour. The extent rule excludes represented
vessel cells and lesion within 3 mm of the outside-lesion tract estimate.
It leaves 4,367 mm³ of the contour outside the plan. The recorded run with
the three integrated models stopped at action 1,753, after three sectors
had closed, at 3,147 mm³ of whole-cell tumour removal (23.0%). It widened
the entry cone to the 11.5 mm limit of its opened dura. No remaining
straight line through that entry met its 12 mm³ gain requirement. The
preceding run under the original laws stopped on the same criterion at
3,218 mm³ (23.5%). These runs share their opening and early operator
history. They show that changing the resection and liquid laws at the saved
checkpoint did not remove the observed access limit.

Raw run-11 results and removal-field accounting are in
`qc/engine-speed-20261130/integrated-20261130.tar`. The maintained
[operative rehearsal resume guide](../../docs/operative-rehearsal-resume.md)
records the stopping and closure assessments.

### Frozen geometric comparison

The original scene yielded 18 candidate geometries and seven Pareto
refinements. The shallowest-point and long axes were 82° and 67° from
the working-grid normal, outside this screen. The full table and
fixed-entry ablations ran in 83.8 s and are in `table-1277-final/`.

The fixed-entry ablations kept the recorded craniotomy and estimated
cortical entry. They used the preoperative geometry, with the same
vessel and tract buffers across rows. The opened cavities are planning
estimates with the intended tissue already cleared.

| Corticotomy radius | Reach with recorded-style pivot constraint | Reach with independent straight rays | Hypothetical angled-tip upper bound |
| --- | ---: | ---: | ---: |
| 4 mm | 4,366 mm³ | 4,482 mm³ | 8,233 mm³ |
| 11.5 mm | 5,027 mm³ | 6,533 mm³ | 8,908 mm³ |

The wider corticotomy adds 661 mm³ of nominal pivot-fan reach and
requires 928 mm³ more represented cortex and white matter in the
access cavity. At 11.5 mm, allowing independent straight approaches
adds 1,506 mm³ of reach over the pivot constraint. An assumed 8 mm
angled tip increases the geometric upper bound by a further
2,375 mm³. These comparisons isolate geometric aperture and tool-path
constraints. The gap from 3,045 mm³ of planned extent actually emptied
in run 11 includes effects from the observed field, staged decisions
and simulated tissue changes. The static comparison cannot allocate
that gap across mechanisms.

CTRL_1277 C04 is the 22 mm craniotomy with a 4 mm dural margin,
shortest-corridor axis and axial cone. In the full-resolution screen
it reaches 6,651 of 9,329 mm³ of planned extent, with 989 mm³ of
modeled cortical removal and 160 mm³ of modeled white-matter removal.
Its cavity approaches the vessel estimate within 1 mm and contains
1,971 mm³ of tract-estimate membership. The static Frazier model
reaches 64.3% of the assumed dependent pool with the axis uppermost
and 95.7% in the most favorable tilt examined. The geometry leaves
42.5% of the modeled wall unseeable, above the readiness-law cap of
2%. The archived intact-to-stop actions took 183 minutes under their
original mixed historical execution. The new exposure remains a
geometric plan because an intact run under the 60-minute gate has
not been established.

## CTRL_1686 plan

The candidate screen evaluated 54 combinations of axis, bone radius,
dural margin, and cortical entry and shape. Fifteen were Pareto candidates.
The fine pass measured those at 1 mm and evaluated 16 draws from the
declared, assumed-research truth distribution. The table retains all five
gravity choices for every geometry. See `table-1686-final/TABLE.md` and
`candidates.json` on the data drive.

The projection candidates C03, C06 and C12 reach 10,000 mm³ in the fine
geometric pass. Their projected corticotomies lie outside the staged
operator's supported axial-cone openings.

C22 is the shallowest-point axis with a 22 mm craniotomy radius, a 4 mm
dural margin, a modeled axis-entry cone, and the entry uppermost. C22 and
C28 had the largest straight reach among the axial-cone candidates on
the Pareto front. Both reached 3,244 of 11,524 mm³ of the nominal planned
extent and represented 1,037 mm³ of cortex and 189 mm³ of white matter in
the planned access cavity. C22 opens an estimated 4,746 mm³ less bone
than C28. The nearest estimated vessel to the C22 cavity was 13.6 mm.
The readiness-law geometric test found 65.0% of the candidate wall
unseeable, and the Frazier model reached none of the hypothetical
dependent 300 mm³ pool under any sampled gravity. These figures limit the
interpretation of the initial-opening demonstration.

In the privileged sensitivity calculation for C22, estimated lesion
removal was 2,375.5 mm³ at the median and 1,288 mm³ in the least-removal
draw. Estimated non-target removal was 942.5 mm³ at the median and
1,375 mm³ in the highest-removal draw. Nominal straight and angled-tool
figures are geometric access measurements. The 8 mm angled-tip model
upper bound was 8,581 mm³ and represents a hypothetical tool.

The intact C22 build succeeded, but its guarded craniotome had no
interpolated footplate course that cleared the sampled inner table
and dura from its pilot. Its 720 nominal circular samples each have
a local opening of at least 0.28 mm. The fitted course must satisfy
the interpolated leads and chords continuously between commanded poses.
The pilot lies 29 mm below the table origin.
No engine actions were submitted on C22. The fallback, C40, is the
long-axis entry with the same 22 mm bone radius and 4 mm dural margin.
It passed the geometric fit and stock checks with 513 poses on its own
intact scene. The C40 geometry reaches 1,224 mm³ of the planned extent
through a modeled corticotomy of 301 mm³ cortex and 12 mm³ white
matter. The fitted course is an input to the guarded engine run.

## CTRL_1686 guarded execution

The intact C40 source has scene ID
`sha256:bc7e06d8a69aa62c1bf2cd65132a4a16b883346d86c105639ef7c56450aa43f7`.
The operator positioned the head at action 1, then declared stepping
revision 2 at 40 Hz, the sub-cell removal field and fluid law revision 2
at actions 2–4. The public actions reached reflected scalp at action 100
and saved the completed burr at action 122.

The first C40 seat attempt stopped at action 126 with a
`SHAFT_COLLISION` partial at fraction 0.90323. The end of the fitted tool pose was clear in
the saved material field. During descent the guard foot swept into two
retained skull cells outside the declared port at `[25,1,-22]` and
`[26,0,-22]` mm in the table frame. The repeat restores the saved burr
checkpoint and previews alternate insertion rolls through the same
port, before returning to the same fitted tip location and roll. All
45 alternatives refused in preview. The retry saved the exterior
approach at action 125 without advancing the cutter into the burr.
The two witnesses are `CTRL_1686-C40/opening/last-accepted-126.json`
and `CTRL_1686-C40/reseat/last-accepted-125.json`.

The +50° C40 pilot geometry clears the modeled full-tool deployment
sweep on the reflected-scalp checkpoint after ideal clearance of its
declared port. The axial burr leaves two guard-contacting cells in that
port. The tested extra full-drill sweep intersects 15 working-bone cells
outside the new port. The full kerf sweeps three fixed vein-estimate
cells at 0.03 mm sampling. Two of those
contacts have no clear height among the samples inside their
footplate windows (64 and 14 heights tested, respectively). They lie at
table coordinates `[−4,−24,−10]` and `[0,−24,−12]` mm. The alternate
pilot was screened in geometry only.

C28 stopped during scene preparation because its fixed 2 mm dural
purchase neighborhood has no flap member. The same neighborhood at
−5° around the predeclared free rim contains a represented member and
admits the stock forceps in the ideal opened exposure. The geometry-only
case with that purchase still failed the fitted kerf at its top
locally admissible pilot. C22's alternate −100°, +90°, and +110° pilots
also failed the full-course fit.

The exploratory secondary exposure arm C01 keeps its nominal axial
entry, 22 mm bone radius, and 7 mm dural margin. It was chosen for a
guarded exposure attempt after the higher-reach candidates encountered
the limits above. Its predicted straight-tool reach at the fixed axial
entry was **0 mm³** before any engine actions. The
+61° pilot changes the burr location to `[12,22]` mm in the table
plane. The intact source labels, affine, and all other operative
properties match the default C01 build. The complete fitted route
has 513 poses and its 6,216 full-tool guard sweeps at 0.03 mm sampling
clear retained non-bone tissue in the ideal opened geometry. The
working cutter can overlap the modeled flap, which remains outside
the declared removable stock. The canonical engine's expected
intact state is
`sha256:50cfa48772895fe6ad530ff6ac0d17316b943d9c298cb1faf258a3afc7f402cd`.
The data-drive directory `CTRL_1686-C01-pilot61/` contains the
isolated builder diff, source and package hashes, and case and scene
bindings.

The canonical engine executed the C01 scalp opening and completed the
alternate burr at action 90. The operator saved the exterior cutter
approach at action 93. Its direct seating preview refused with
`SHAFT_COLLISION` at fraction 0.94118. The swept contact was one
retained cortical skull cell outside the port at `[12,23,-18]` mm.
The 45 alternate deployments also refused. Finer feed previews with
54, 80, and 128 waypoints refused with
`OPERATIVE_BONE_OUTSIDE_AUTHORED_CUT`. The public actions leave a
recorded bound at the burr and exterior approach for the +61° arm.

The full-tool stock screen reproduced the two +61° seating failure
classes in the estimated source geometry. It evaluates the guard
before each idealized removal and credits only contacted kerf stock
adjacent to prior clearance. Its bounded bearing search found no
seating route at +40°, +50°, +60°, +61°, or +62° under this check.
The −110° C01 route passed in both the source geometry and a
projection of the +61° arm's accepted reflected scalp. That
projection reuses action 68 on the identical label grid and flap
declaration. The new route passed 122 seating and 6,244 cutter
sweeps with zero blocked shaft, foreign working-bone or retained
non-bone contacts. The package and check are under
`CTRL_1686-C01-pilot-neg110/`.

The −110° arm ran from intact anatomy and completed guarded seating
at action 92 and the circumferential kerf at action 145. The engine
reported the bone flap free after the kerf. The transfer stopped at
action 150 with an `OPERATIVE_REGISTERED_GRIP_CONTACT_LOST` partial
during the continuous descent-and-grasp. The final state ID is
`sha256:ad7801c63ba60abe158811bbc7f85e36bdaa62ca86bda8e4e9d668da12aa2fed`.
The record includes the initial grip event and the subsequent contact
loss. The guarded episode spent 192.3 s of wall time. The saved
`bone-kerf` prefix preceded the local replan.

The local resume separated active holder approach from stationary
grasp. The grip and 1 mm lift passed. The original tilted carrier
then hit the external rest guard at action 154. From that saved held
state, a raised level transfer passed six guarded actions with
matching preview and committed state IDs. It physically released
the flap at the three-point rest and saved `bone-parked` at action
160, state `sha256:b113561af409c9b440caad737489b360c28119ba1b6c3002f1e56dcad679d8dd`.

The ensuing guarded scissors completed `dura-incised` at action 206,
state `sha256:b0f9768d417226a90432a3ba3f9b6358379048ff894ce3eed5e2ed7c50d21e5e`.
Fixed-roll reflection stopped on registered grip contact at 34.17°
and saved the held flap at action 212, state
`sha256:c0eb177db9a0ee8fa7deab6881bc4bd5b327e7b2cea0e68c1575e9233b43ab4e`.
A bounded scratch trial from that state passed a 30° forceps
reorientation and 2.5° further fold. Alternate tool angles extended
that held grip to 39.17°. The tested angles failed before 44.17°.
Starting again from the saved incised state, a separate scratch run
seated the forceps actively at the same declared purchase, closed
it while stationary, and folded in 5° increments. It reached 100°
with the dura still held. All 25 actions passed the engine guards
and the last state was
`sha256:914de7d0115fa6d4ef8a2883a0662043faa4fd96908adf0a212f0efea253a320`.
`CTRL_1686-C01-pilot-neg110/stationary-dura-regrasp-preview.json`
contains the actions and state IDs.

The resumed guarded episode re-executed all 25 actions with matching
preview and recorded IDs. The original anchor site admitted the retaining
stay. The supported release at action 237 was
`sha256:9fb5def2e1f36b84e192c2baf4606f2f9d6419ba8db9ff3a22545a6c5e8fdeb3`.
It saved `dura-open` after withdrawing the forceps at action 238, state
`sha256:83c1d02c015d8efd966c1cda3ad6fd473fa80f8a6d995ecb8ee0f9d6724eab47`.

The operator's observed plan selected superficial rim decompression.
Its anatomical buffers excluded the assessed central route. One repeat
survey required reassessment. The following survey found the two sampled
columns stable over 5.05 simulated seconds. The revised observation put
the shallow lesion entry at `[1,1,−21.5]` mm in the table frame, 2 mm
below the sampled cortical surface. Navigation and modeled stimulation
preceded cutting. The evidence for local patient function, completeness
of the estimated vascular and tract anatomy, and registration accuracy
remains unknown.

The corticotomy and first aspiration strokes completed at `after-cusa`,
action 284, state
`sha256:6d67e05df92f64a7c5f0e8ccfa8dc97cacee0e6ec27bb103d428c2dcc67809c0`.
The simulator's debrief counts 22 mm³ of whole-cell generated tumour
removal and 33 mm³ of additional whole-cell non-target removal after
the `dura-open` checkpoint. The sub-cell debrief reports 82.13 mm³ of
total tissue removed in the four powered strokes, with zero removed
outside their declared tool margins. The earlier geometric prediction of
0 mm³ was for the fixed axial entry. These actions used the observed
superficial rim route chosen in the opened field.

The staged operator re-registered at action 319 using 247 sampled
cortical columns and estimated 2 mm of surface sag. It then worked
13 lines in the first corridor stage. Two visible field observations
after suction and wet bipolar measured fluid return of 1.19 and
4.27 mm³ per 20 s. The operator recorded persistent slow ooze and the
accepted assessment was `continue / planned-accessible-tissue`.
Covered and deeper bleeding remain unknown. The demonstration stopped
at its configured first stage, `corridor-opened`, action 476, state
`sha256:1f2ba761ff7ea0d417f8b81f0a22716b9e632391b0951b45a5b2a2897206b540`.
The package and its complete trace are in
`CTRL_1686-C01-pilot-neg110/stationary-dura-resume/`.

At that checkpoint, the simulator's whole-cell ledger counted
103 mm³ of generated tumour removal and an additional 104 mm³ of
non-target removal since `dura-open`. The sub-cell debrief counted
296.141 mm³ of total tissue removal in treatment, with zero beyond
the declared tool margins. These are simulated measurements on this
exploratory arm. The frozen C22 selection still lacks a guarded
opening and treatment record.

The CTRL_1686 guarded attempts and the CTRL_0933 failure reproduction
used 559.4 s of measured engine-job wall time through the incised-dura
bound. This includes the refused attempts and held-flap continuations.
The separate guarded dural continuation took 224.1 s through the
first-stage checkpoint. The total measured engine-job wall time was
783.5 s through that checkpoint.
The two frozen geometry tables used 250.3 s separately. Exploratory
geometry screens and the scratch fold are separate receipts.

The intact-source replay re-executed all 476 recorded actions and
matched all 476 state IDs. The replay took 373.542 s of action wall
time, with 1.85 s to load the package and 0.09 s to place the source
state. The cold replay receipt is in
`CTRL_1686-C01-pilot-neg110/cold-oracle-476.z9XZM9/verify.json`.
The data drive holds the checkpoint-bound continuation as
`run-1686-C01-incised-dura-resume.sh` and the intact-source checker as
`run-1686-C01-cold-oracle.sh PACKAGE`.

## Prospective positive-reach follow-up

The geometry screen completed all ten declared samples in 50.31 s
under a 120 s cap. It required a fitted footplate path, stock-aware
full drill and guarded cutter clearance, and ideal connected kerf
removal covering every authored bone seam edge. The fixed aperture
and scene guards were kept for each candidate.

- **C22.** The additional −110°, +100°, +170°, and −180° bearings
  failed the interpolated footplate fit at 0.3 mm commanded chord
  spacing. The −110° and +100° bearings also failed at 0.15 mm.
- **C40.** The +40° and +50° pilots with a 22.8 mm cutter course
  passed the full axial drill screen on the recorded reflected
  scalp field. Ideal connected removal reached every declared seam
  edge. Each course still encountered two guard-seat cells after
  the nominal drill, 188 blocked kerf shaft cells, and one non-bone
  cell in the working cutter sweep. At −100° the drill's working
  sweep encountered 22 non-bone cells with either sampled course
  radius. The stock field is bound to C40 action 100.

The trial stopped at those geometric exclusions, and the conditional
guarded run was skipped. `positive-reach-prospective.json` records the
predeclared variants, completed checks and source bindings. The exact
intact-source C01 replay and this screen shared one serialized job with
433.5 s of total wall time. The verified first-stage C01 trace remains
the exploratory observation for the selected second host.

The C25 fallback retains the shallowest-point axial opening and the
26 mm craniotomy radius of C28, with a 7 mm dural margin. On the coarse
grid it reaches 2,951 mm³ of planned extent, the same as C22 and C28
on that grid. It opens an estimated 20,053 mm³ of bone, 4,746 mm³
more than C22 and 8,231 mm³ more than C01. Its modeled corticotomy
uses 1,037 mm³ of cortex and 189 mm³ of white matter. Its operability
depends on a fitted new cutter course and a guarded opening. C01
already supplies a replayed opening, a measured first stage and an
accepted assessment for evaluating a next sector.

The public action-475 inspection on C01, the latest view at the
action-476 checkpoint, sees 104 of 113 sampled columns and 16.23 mm³
of visible mixed liquid. The view center is obscured by liquid, with
zero hardware-occluded columns. The bound public view JSON and a
private, registered source-MRI crop with its separate simulated
optics panel are in `CTRL_1686-C01-pilot-neg110/stage2-operator/`.

## Guarded stage 2 from the verified C01 checkpoint

A separate practice branch started from the exact action-476 state
under the same recorded models. One standard suction pass restored
the center view. At `field-cleared`, action 488, the operator saw
0.53 mm³ of visible mixed liquid and zero of 36 wall cells with a
sightline hidden by liquid. The plan then followed the existing
14° stage and reviewed 11 worked lines.

The accepted review at action 572, state
`sha256:1e637354b6a1cd4a3c69515bd826dbd13e97596c3dec8d33e88014d7d806a2de`,
identified a 1 mm estimated distance to tract outside the lesion.
The existing 3 mm stop rule closed the sampled sector at azimuth
0.4833 radians. Function remained unknown. The tracked pointer
reported a generated tumour-rim region in the registered preoperative
image. The 5 s local field window measured 0.01225 mm³ of visible
return, with all sampled sightlines seen and one unreachable pool
recorded. The public assessment supported continuing in other
eligible sectors. The episode ended at its configured stage review.

Compared with action 476, the simulator counted 892 mm³ additional
whole-cell generated tumour removal and 3 mm³ additional whole-cell
non-target removal. Cumulative whole-cell target removal was
995 mm³. The simulator's separate blood-loss ledger increased by
1,097.88 mm³ and recorded zero new vessel encounters. The complete
stage took 297.9 s of wall time. The branch package, optic observations,
and delta ledger are in `CTRL_1686-C01-pilot-neg110/stage2-guarded-child/`.
The separate replay from the independently intact-verified action-476
parent matched all 96 stage-2 action IDs in 258.327 s of action wall
time. Its receipt is in
`CTRL_1686-C01-pilot-neg110/stage2-suffix-proof.IUXedQ/verify.json`.

The stock read-only selector at action 572 completed in 4.17 s and
found 18 proposals at the existing stage-3 aperture, including four
marked for thin septa. It retained the closed sector. Each proposal
had an estimated individual gain of 43–285 mm³ with a non-target
cost of 3–37 mm³ across the selected set. The estimated volumes can
overlap. This provides eligible proposals for an engine stage, with
the actual working reach and review still to be measured. The stock
selection is in `stage3-read-only-candidates.json` under the C01 arm.

## Separate cortical portal within the saved opening

The exploratory C01 stage-3 continuation saved first CUSA contact at
action 578 (`sha256:26a3c7035c46aa98acd5175ce1a42c64e582f4f3a860d99d0f99e9015d355450`).
The remaining log ends at action 652 during treatment, before field
control or stage review. Action 572 remains the last reviewed and
replayed checkpoint for that arm.

`scripts/plan_host_access.py compare-portals CHECKPOINT --output DIR`
compares the stock staged portal with one separate cortical entry within
the existing bone and dural opening. Each accepted checkpoint supplied an
opening inspection on a disposable preview. The screen combined those
visible columns with the registered preoperative estimates and retained
the recorded tract-stop sectors around the original pivot. A separate
portal had to leave the old swept lip intact. It used the original
navigation allowance, working-line checks and depth ceiling. The screen
compared the 0°, 12° and 24° initial-opening directions with additional
35° and 42° tilts inside the staged tool envelope. The full straight CUSA
assembly sweep checked modeled clearance for entry and withdrawal. The
screen charged estimated non-target volume across the entire new track,
including overburden.
An alternate had to add at least 12 mm³ outside the stock proposal union
and more than twice its new non-target volume to qualify for a guarded
trial with fresh local mapping and navigation.

| Saved field and angle group | Separate visible cortical columns | Alternate lines sampled | Estimated inset before ceiling | First estimated inset beyond ceiling, within 45 mm | Alternate lines qualifying |
| --- | ---: | ---: | ---: | ---: | ---: |
| CTRL_1686 C01, action 572, initial angles | 68 | 1,156 | 424 | 42 | 0 |
| CTRL_1686 C01, wider angles | 68 | 1,088 | 340 | 6 | 0 |
| CTRL_1277 run 11, action 1753, initial angles | 80 | 1,360 | 651 | 151 | 0 |
| CTRL_1277 run 11, wider angles | 80 | 1,280 | 381 | 2 | 0 |

Seven of 18 CTRL_1686 stock proposals were excluded by the full straight
assembly estimate. The remaining 11 had a combined estimated sweep of
1,715 mm³ of planned target and 98 mm³ of non-target tissue, counting
overlap once. CTRL_1277 again had no stock line meeting the minimum gain
through the 11.5 mm entry zone.

On CTRL_1686, estimated tract clearance rejected 763 of the 764 alternate
lines with nominal target inset before the ceiling. Four lines passed
the pre-lesion structure check. Three of those
still failed the superficial-rim fallback at the tract buffer before its
buffered interior. The remaining line never fit the buffered tip inside
the contiguous contour. On CTRL_1277, all 1,032 lines with nominal inset
before the ceiling stopped before the contoured lesion. Estimated tracts
were the first blocker on 837 lines and estimated vessels on 195.
Across both hosts, nominal inset beyond the ceiling was an estimate-only
diagnostic. These rays did not enter the treatment plan.

The final runs took 6.71 s on CTRL_1686 and 6.27 s on CTRL_1277 and did
not issue treatment actions. Actual alternate contact, withdrawal,
bleeding, cavity shape, and local function remain unknown. The original
checkpoints and frozen protocol were preserved. The initial and final
receipts are under `qc/engine-continuation-20261203/access-portals/` on
the owner's data drive.

## Source surfaces and native desktop views

The exact stage-2 case uses the acquired CTRL_1686 structural T1
(320 × 320 × 236 voxels at approximately 0.8 mm isotropic), the
estimated head labels at approximately 1 mm, estimated vessels at
0.6 mm, the 1.3 mm generated lesion source, and the available
registered tractography. The case uses a 151 × 151 × 167 working
grid at 1 mm in RAS+. Dura is assumed, and the displayed anatomy
retains the source and model provenance above.

The ordinary builder produced one 54,723,444-byte companion with
nine displayed surfaces in 168.031 s including ownership and bridge
validation. Surface array hashes, registered grid and each bound
vertex's layer owner were checked against this operative case. The
production app resumed action 572 under its recorded laws and saved
an exterior overview and microscope frame at 1440 × 900 and
1050 × 720. Each settled frame showed the exact saved state ID. The
microscope retained opaque foreground tissue and the operator display
kept the residual unknown. The capture session issued zero treatment
actions. Frames, hashes, camera settings and timing are under
`CTRL_1686-C01-pilot-neg110/source-render-probe/`.

To open the exact stage manually, use the app's **Open** command and
choose `qc/engine-continuation-20261201/access/CTRL_1686-C01-pilot-neg110/stage2-guarded-child/resection-stage-2.ressectionlab`
on the owner data drive. The same folder contains the validated
`operative-source-surfaces.npz`. The standard adjacent-file lookup
returned `available` with the original package bytes. The data drive
required a checked copy of the companion because hard links are
unsupported there. `source-render-probe/manual-adjacent-companion.json`
holds the binding and checksums.
