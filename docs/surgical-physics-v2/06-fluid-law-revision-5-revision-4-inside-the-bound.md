# Surgical physics V2 · Fluid law revision 5: revision 4 inside the boundaries of the known field

Part of [Surgical physics V2](../surgical-physics-v2.md).

### Fluid law revision 5: revision 4 inside the boundaries of the known field

Declared by `configure` with `fluidLawRevision: 5`. It keeps every rule of revision 4 and sets
`containerRevision: 4` plus `boundaryRevision: 1`. Without the declaration nothing changes.

- **Boundary.** A cell of source label 0 (no segmented content) holds no liquid. Labelled cells that the engine made
  free (opened scalp, bone and dura, removed or carved tissue) are the known field. A flood that reaches a label-0
  cell stops there: that cell is an outlet.
  - If the cell is background connected to the grid border, the liquid has left over the head (`spilledQ`).
  - If the cell is an unlabelled space enclosed by labelled cells (`binary_fill_holes`), the liquid has gone to a
    space whose content is UNKNOWN. It is booked as the new out-kind `unknownSpaceQ`, never as held.
- **Falling.** A steepest descent passes through border-connected background, so irrigation released above the field
  falls into it. A descent stops in an enclosed unlabelled space.
- **Settling still applies.** Liquid in a label-0 cell leaves at the law's first-order settling rate
  (tau = 0.2 s), so about rate × tau is in such cells at any moment.
- **Path.** Floods under revision 5 use the Python flood with the outlet mask (`_flood`). The native container kernel
  takes no outlet mask, so it is not used under this revision.
- **Wounds.** A vessel-bleeding wound deposits only into open space touching the wound: its own cells and their face
  neighbours. Revision 4's bounded Chebyshev search through tissue is not used. With no open space at the wound, the
  blood is held at the wound (`reservoirMm3`) and `containedStatus` records that its fate is UNKNOWN (an upper bound):
  tissue tamponade and dissection are not modelled.
- **Real-head numbers** (CTRL_1277 stand-off state):
  - Label 0 has 2,236,603 cells, of which 2,230,144 are border-connected background and 6,459 are enclosed
    (932 components, the largest 720 cells).
  - The free space connected to site A holds 2,211,221 background cells, 3,292 enclosed unlabelled cells (heights
    55–73 mm; site A is at 67 mm) and 23,363 opened labelled cells: scalp, galea, bone, cortex, dura.
  - Under revision 4 all of this was container. The liquid ran about 100 mm down outside the head, or filled enclosed
    gaps of unknown content.

### Vessel wall-loss breach (`vesselWallLossRevision: 1`, in surgical_vessel_lumen)

Declared by a `configure` action. It needs vesselLumenV1 and vascularGraphV1.

- **Without it.** CUSA failure of an owned wall cell opens no bleed. Without local wall support the removed cell is
  ignored by the flow. With local wall support the path's flow edge leaves the graph: no flow, no wound.
- **With it.** Owned wall cells removed by any law breach the lumen at the station nearest the lost cells.
  `scan_wall_loss` runs from `tick_fields` after the graph interval has been consumed.
  - Orifice area = number of lost owners × the smallest cell-face area (an explicit raster proxy), with the radius
    capped at the local lumen radius.
  - Leak = the same Poiseuille law as the blade breach (`BREACH_HYDRAULIC_RADIUS_FRACTION`, assumed viscosity) over
    the declared wall thickness.
  - Inside the declared hydraulic arc it opens the path's one lateral port in the vascular graph, and the edge stays
    in the graph. Further loss widens the orifice.
  - Outside the arc the flow stays UNKNOWN: no port, and the edge is unsupported as before.
- **Outlet and sealing.** Blood leaves through the removed wall into the open cell there, so the cavity holds it. The
  existing bipolar law seals the breach at its rim (`lateral_electrode_contacts`).
- **Sparing rule.** Breach comes only from removal. CUSA dwell at or below the sparing amplitude (0.3) gives no wall
  dose, so it removes nothing and opens nothing. This is tested.
- **Not covered.** A scissors cut through a wall represented only by the embedded rod, with no owned cells in the jaws,
  is still not a transection. The graph requires port cells among the path's `wallOwnerCells`, and bipolar sealing of
  a transection stump needs the port cell in the jaws.

### Real-head approach to path-494 (CTRL_1277)

- **Earlier stop.** The trench of the earlier run stopped 8.2–9.7 mm along the line to the arc, inside open
  ("Dura (assumed)", free) cells. The stop was not dura, label 0, a spared kind or the pia. The CUSA tube (outer
  radius 1.0 mm, open bore 0.785 mm) rested its shaft side on grey matter 1.0–1.3 mm from the axis, which the face law
  never cuts. The pre-existing corridor is narrower than the tube, so every apply dwelt with no candidate sub-samples.
- **Reachability by rule.** The nearest owned wall cell of a lumen with hydraulics, inside its arc, on a straight line
  from site A that crosses only open cells, exterior or fragmentable kinds: path-494, cell 2256602, 15.3 mm from
  site A, station 12.98 mm in arc [11.28, 14.21]. The line crosses 6 exterior cells and 9 open cells.
- **Honest approach.** Widen the corridor layer by layer (five columns 0.9 mm apart per 0.3 mm layer), so the face
  cuts ahead of the shaft. Then dwell on the wall at full amplitude.

### Real-head end-to-end run (December 11; fluid law 5, wall-loss revision 1)

165 actions; save/restore state id equal. The replay from the setup checkpoint was
not run.

- **Layered carve.** It still wedged: 117 of 160 carve steps were partial. The tip reached 11.7 mm of the 15.3 mm
  line and fragmented 0.98 mm³ in total. CUSA irrigation was 523 mm³, all taken back by its own aperture.
- **No breach.** The four 1 s dwells toward the wall stopped short of it. There was no spared failure and no
  wall-loss breach.
- **Existing breach.** path-494 already carries a blade lateral breach from the recorded operation (opening radius
  0.08 mm, station 15.38 mm). By design it holds the path's one lateral opening.
- **Unplanned bleed.** The Frazier and bipolar approach moves on unplanned lines lacerated tissue and opened a
  vessel-bleeding wound: woundQ 1,069.5 mm³. Revision 5 booked 1,057.6 mm³ of it as `unknownSpaceQ` (it reached
  enclosed unlabelled space) and 10.9 mm³ as suction. 1.0 mm³ was held, and 1 of 680 opening columns was obscured.
  The ledger had no violations or diagnostics.
- **Tick cost.** 2.3–2.4 ms per 25 ms world tick, and 7.2 ms in the last second with the wound open.
- **Conclusion.** On this state the existing instruments cannot reach path-494's owned wall along a straight
  approach from site A. The tube's shaft side meets cortex that the face law does not cut. The wall-loss breach is
  proven on the generated coupon only.

### Finite unknown space (`fluidBoundaryRevision: 2`) and wall-loss revision 2 (December 12)

Two opt-in declarations close the bleeding chain that failed on the real head. Both are recorded in the state by a
`configure` action. A state without them replays unchanged: 11 generated endpoint ids are equal against the
modules before the change, four of them revision-1 scenes that reach each changed situation.

**`fluidBoundaryRevision: 2`** is declared together with `fluidLawRevision: 5`. A bare law 5 keeps boundary 1.

- Under boundary 1 an enclosed unlabelled space absorbs liquid without limit. On late CTRL_1277 a 720 mm³ pocket
  took 12 times its own volume and no pool formed.
- Under boundary 2 each enclosed unlabelled component absorbs at most its own voxel volume. The fill is kept per
  component in the state (`unknownSpaceFillQ`). A full component acts as a wall and the liquid stays in the known
  field.
- That capacity is an **assumed upper bound**. The true capacity and content of the space are UNKNOWN, and the
  space is not relabelled as anatomy. `ledgerV4.unknownSpace` reports each component's fill and bound.
- A boundary-1 state may be upgraded by a recorded configure only before its first export to unknown space.
  After that the past fill per component is UNKNOWN and the upgrade is refused.

**`vesselWallLossRevision: 2`** changes what revision 1 does in four situations. Revision 1 stays as first
committed.

- **One opening per path.** Lost wall owners on a path that already has a blade or rod breach widen that breach
  (`wallLossMerged`). Revision 1 skips the path. An existing hydraulic port is reused; an opening with no modeled
  port keeps UNKNOWN flow.
- **One law per vessel.** A removed cell of an angiography segment that shares cells with a modeled lumen opens
  no second free-bleed wound. It is recorded in `vesselBleedingV1.lumenLawNotes` with UNKNOWN flow.
- **Sealing at the lost wall.** Powered, closed bipolar jaws at the lip of the lost wall seal the port.
- **UNKNOWN haemostasis is reported.** An electrode within 2 mm of an opening or wound it cannot hold emits
  `haemostasis_unknown` with the reason. The 2 mm (`SEAL_ATTEMPT_MM`) only decides when the report is issued. It
  has no physical meaning.
- Revision 1 may be upgraded by a recorded configure with both tools withdrawn, and only while nothing would have
  differed: no removed wall owner on a breached path, no removed non-owner of a shared segment, and no open
  free-bleed wound whose rim is only lumen wall. Otherwise the action is refused with
  `VESSEL_WALL_LOSS_UPGRADE_REQUIRES_UNAFFECTED_STATE`.

**Real-head chain (late CTRL_1277, stepping revision 2, 40 Hz, both declarations, Frazier contact revision 1).**
Headless engine run of 73 actions (71 accepted, 2 CUSA dwell partials, none refused). A fresh engine reproduced
all 73 action ids and the saved endpoint reopened at the same id. Nothing here was observed in the desktop.

| Stage | Result |
| --- | --- |
| CUSA dwell on the wall | Two wall owners lost. The existing lateral opening of path-494 grew from 0.08 to 0.62 mm radius; modeled flow 7.94 mm³/s (assumed-research) |
| Pocket and pool | The 720 mm³ unlabelled component filled to its assumed bound. After 150 s the field held 198.1 mm³ and hid 39 of 680 opening columns (9 of 24 near the wound) |
| Frazier, port open | 34 mm³ taken; 17 opening columns cleared. After withdrawal the open port refilled the pool to 39 of 680 |
| Bipolar | Port seal 1.0, modeled flow 0. The field settled at 185.7 mm³, 18 of 680 columns hidden |
| Frazier after the seal | 2 mm³ taken; 183.7 mm³ remained |

Ledger, in mm³: 1,412.28 wound inflow + 590.00 CUSA irrigation = 183.74 held + 36.00 Frazier + 590.00 CUSA uptake
+ 461.46 spill + 10.66 displaced + 720.42 exported to unknown space. Zero conservation violations and zero
diagnostics over 8,162 ticks. A closed-region overflow clamp of 1.22 mm³ is counted inside spill (a numerical
clamp, reported apart).

Cost, measured in Python: the instrument-free state with a full pocket and a pool takes 4.3 to 4.6 ms per tick.
With the CUSA inserted the wall-loss scan costs 8.8 ms per tick and the tick is dominated by Hex8. Native share
was 1.9 % inserted and 4.4 % at rest.

Limits: the vessel's clinical flow and the pocket's capacity are UNKNOWN. The integrated configuration still
declares fluid law 4; it changes when the joint qualification runs with these declarations. The pool and the
wound are not yet shown to be drawn in the app.

The focused drilling tests exercise zero-input behavior, force/RPM response, persistent work, conservative contact power, exact debris volume, energy balance, deterministic caps, frontier stopping, thermal partition invariance, and simultaneous-source thermal integration. End-to-end patient receipts are required in addition to these module-level tests.

## Patient run on this Mac (18 October 2026)

The existing Zenodo 17486320 sub-06 derivative was used unchanged: 220 × 220 × 181 cells at 1 mm. Brain, meningioma, CT bone and vessel regions are the existing unreviewed segmentation estimates. The inherited CT registration uncertainty and 8.9% brain/dense-bone overlap remain visible. No anatomy or initial surgical exposure was added for these tests. This does not establish segmentation accuracy.

`outputs/surgical-patient-v2/verification.json` records passing public-action episodes, preview/commit identity checks, conserved ledgers, and fresh-process native save/reopen replay. Five vessel faces totaling 5 mm² clustered into one outlet; generated fluid stopped increasing after bipolar sealing, while severed patency stayed false. The drill removed 34 mm³ of bone, spent 17.28 J cutting work, and retained unfinished work. The uncalibrated maximum temperature proxy reached approximately 124 °C; this value illustrates the declared heat model and must not be treated as a tissue injury prediction. The retraction episode moved 36 nodes, with peak displacement 0.588 mm and nonheld-neighbor displacement 0.176 mm; after release and relaxation the maximum was 0.000496 mm.

Run the additional parameter checks with:

```sh
PYTHONPATH=src .venv/bin/python scripts/verify_patient_physics_v2_sensitivity.py
```

The saved `sensitivity.json` compares the same patient geometry. Pressure 500→1500 Pa increased generated fluid 0.250→0.749 mm³; 30000 rpm/2 N→60000 rpm/5 N increased removal 7→34 mm³; tissue stiffness 0.5×→2× decreased displacement 0.615→0.540 mm. Repeated open-jaw mechanical contact produced zero, intermediate, and full modeled injury with no geometric transection. This demonstrates parameter sensitivity, not validated physiological response.

Desktop verification opened the native drill episode, changed force and target coordinates, previewed 17 mm³ additional removal, applied it, undid to 34 mm³ total removal, redid to 51 mm³, and saved `patient-desktop-v2-verified.ressectionlab`. A separate Python process replayed that native artifact exactly. `desktop-verification.json` records its state identity; `desktop-drilling.png` shows the workspace. The desktop process tree sampled at 2543 MiB RSS (shared pages may be counted twice; this is not peak memory). The scripted patient run recorded preview plus commit times of roughly 0.01–2.7 seconds per action, including a long approach; these are backend timings, not frame latency. Surface rebuilding remains asynchronous and can take longer.

The regression run passed 230 backend tests covering surgical tools, adapters, physics, rehearsal, imaging and workspace imaging. The final geometry-radius guard also passed with the integration suite (14/14 tests). The desktop suites passed 681 tests (including 16 surgical renderer tests). The desktop production build passed with its existing large-chunk warning. No training run was started.

Open `patient-brain-retracted-verified.ressectionlab` to inspect the persistent hold, `patient-brain-verified.ressectionlab` for the relaxed state, `patient-vessel-verified.ressectionlab` for the sealed wound and fluid ledger, or `patient-desktop-v2-verified.ressectionlab` for the manually verified drilling state. All are inside `outputs/surgical-patient-v2/`. In Rehearse, expand “Recorded V2 mechanics and fluid budget”, scrub the timeline, then use Preview/Apply for a further action. Source images stay unchanged beneath the modeled overlays.

The retracted patient artifact was also opened in the desktop. Applying a one-second Release changed the displayed maximum displacement from 0.58832 mm to 0.01688 mm with an accepted action; `desktop-brain-release.png` records the relaxed state. The 69 active solver nodes include anchored nodes; 36 nodes had nonzero displacement in the scripted receipt.

A drawn drill path stops at an unfinished waypoint instead of skipping ahead to a later path leg. Ordinary work-limited dwell is excluded from the collision metric. A requested drill radius beyond the declared bone-profile limit is rejected before execution so cutting work and collision geometry cannot use different burr radii.
