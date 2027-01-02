# Using the Mac workspace

Repository upkeep follows the [maintenance policy](../CONTRIBUTING.md): keep current-use material,
retire obsolete code/docs/artifacts, and archive useful history outside the tracked tree.

RessectionLab is a local research app. This guide follows the current Electron interface.
[Current status](current-status.md) identifies the working paths and
[packaging records](electron-packaging.md) identify tested app snapshots.
A modeled geometry check does not establish clinical suitability.

## Open and inspect a study

With no study open, the app shows **Cases**. Search by case, source or anatomy, open a row to load its study, or choose **Details** to inspect its evidence. **New patient study** starts a study with a patient ID and timepoint.

In a native study, **Scans** shows the active acquisition and its source thumbnail. **Anatomy** lists structures by group. Select a row to inspect the layer or change its appearance, and use its eye control to toggle visibility. **Scan** shows the acquired scalar signal with subdued overlays. **Structures** and **Vessels** emphasize the corresponding anatomy. Reopening a saved study restores its recorded view.

For source scans with at least 32 million voxels and selected anatomy layers,
**Anatomy** opens the linked scan slices while it prepares the 3D surfaces.
You can move the cursor and adjust contrast during preparation. **Cancel**
keeps the scan open, and **Load anatomy** resumes preparation from the same
scan. **Plan** and **Rehearse** become available once the surfaces are ready.

Use the right-hand slice controls to move the linked cursor. In the 3D pane, **Clip → Section at cursor** exposes the source image at the chosen plane. **Exit section** restores the prior cut and plane settings. **Plan** and **Rehearse** show the operations and evidence available for the current study.

### From patient scans to operative steps

Use **Cases → Scans → Anatomy → Plan → Rehearse** to carry the same patient
study through the workflow. Keep the source slices visible while inspecting
the reconstruction and the approach. From **Rehearse**, save the recording
at the state you want to revisit, and save the native study to retain the
selected approach.

1. In **Cases**, choose **New patient study**. In **Scans**, add the patient's DICOM folders or NIfTI volumes together. Attach any label maps to their acquisition and assign the meaning of each label. Confirm the study association.
2. Open **Prepare anatomy**. Confirm intact full-head MRI coverage where applicable and choose a tumor indication if you want a lesion estimate. Review the proposed stages, then run preparation. Calibrated CT supports skull estimates. Volumetric CTA, TOF and MRA support vascular candidates. Eligible structural MRI can contribute dural, skull, vascular and other tissue estimates through the installed SIAM adapter. Review each stage's outcome. [Setup, coverage and models](patient-anatomy-workbench.md#direct-mri-tissue-estimates-with-siam-v2) · [SIAM study](https://arxiv.org/abs/2605.02737) · [vesselFM study](https://openaccess.thecvf.com/content/CVPR2025/html/Wittmann_vesselFM_A_Foundation_Model_for_Universal_3D_Blood_Vessel_Segmentation_CVPR_2025_paper.html)
3. In **Anatomy**, use **Structures** to inspect the combined patient reconstruction. Change the source scan to check a contour against its original slices. Inspect a layer's source and coverage, including where an acquisition ends. An estimated alignment is labeled in the viewer. Resolve a questionable registration under **Scans → Alignment & registration** before using it in a quantitative comparison. Published cranial planning cases used different acquisitions for different structures and frequently required manual segmentation. [107-case imaging study](https://pmc.ncbi.nlm.nih.gov/articles/PMC11008664/)
4. In **Plan**, select the lesion. Use **Suggest distinct entries** to compare paths from separate skull or brain surface points in the supported ipsilateral supratentorial search. To explore variations within one entry patch, set the patch and choose **Suggest approaches**. Compare measured length, labeled target reach, estimated brain traversal, intersections and missing coverage. Select a path and choose **Preview operative steps**. **Rehearse** also opens the current assessed path. A study with no supported lesion can still be inspected in Anatomy.
5. Press **Play steps** or scrub the **Operative timeline**. The field shows the bone flap lifting, the dural flap opening, optional brain retraction and a modeled ultrasonic aspirator advancing into the labeled lesion. Stages need corresponding tissue on the path. A dural envelope proxy is identified at the opening step. Toggle **Include retraction** to explore the same path without a held blade. **Inspection cutaway** exposes the instrument and cavity. The tissue motion and cavity are illustrative geometry. Patient-specific forces, bleeding, functional outcomes and surgical feasibility remain unassessed. [Operative simulation study](https://link.springer.com/article/10.1007/s00701-020-04359-w) · [Retraction in selected deep lesions](https://pmc.ncbi.nlm.nih.gov/articles/PMC6529054/)
6. Use **Return to plan** to select and preview another path. **Save study & comparison** retains the selected approach with its source study. The choice is yours. The metrics describe geometric tradeoffs within the available evidence.

In **Anatomy** or **Plan**, choose **Cranial view → Cortex and target · planning** to see the selected tumor and approach against the cortex and head outline. **Internal boundaries · inspection** brings a selected internal structure and the head silhouette forward. The visible structures also have contours on the native slices. The controls for individual layers remain available. The source details distinguish supplied annotations from model estimates.

For complementary arterial labels on the same CTA, assign their arterial meanings in **Scans**. Then open **Anatomy → Combine supplied arteries**, mark each input **Focused** or **Wider**, and choose **Build combined arteries**. The display keeps the exact positive cells from both groups. **Focused branches** returns to the selected originals at the current camera and cut. Accepting a correction to an input retires the combination, and the focused layers become available again. Save the study to retain the current view.

**Operative microscope** approaches the saved entry on the registered exterior and keeps the opening in view during deeper work. Choose **External anatomy** to locate it on the surrounding surface or **Inspection cutaway** to see a longitudinal section at the same timeline position. The linked source slice marks the original target in cyan. The residual target in the 3D field has a plum surface and a pale rim. **Field voxel faces** shows the sampled display-grid cells.

To try the geometric workflow on one study, use the reviewed **BITE-09**
planning workspace. Inspect the supplied tumor on its source MRI in
**Anatomy**, then use **Show target** in **Plan** to center the slices at the
planned endpoint. In **Rehearse**, pause at the dural opening or aspiration
and switch between **Operative microscope** and **Inspection cutaway**
to inspect that moment. The reviewed workspace and walkthrough are indexed
in the [local storage ledger](local-storage-ledger.md).

Under **Field evidence**, choose **Overlapping passes** to follow successive passes through the local target, or **Original spiral** to reproduce the earlier geometric endpoint. The two paths contact different cells. On the indexed BITE-09 route, the default path removes 4,741 local target cells (144.68 mm³) and the original removes 3,224 (98.39 mm³). Both use a 0.84 mm modeled tip radius and preserve the source mask. These quantities describe the geometric preview. The SurgicalEngine records its own instrument contacts and outcome measures.

When staging a scan, verify the suggested sequence against the acquisition record.
A T1 name with a separate Gd marker can suggest T1CE. Ambiguous pre/post
descriptions require a choice. An unidentified acquisition still needs a role.
Scan cards round spacing for readability. **Source & acquisition details** keeps the original values.

In **Scans → Acquisition contributions**, inspect the acquisition role, registration
and processing outcomes. Compare a moving scan with its reference in
**Alignment & registration**. Pick corresponding anatomical points on both
source views and inspect their residuals near the route. Opening a study
or selecting another acquisition preserves its source revision.

For a preprocessed glioma study with aligned T1CE, T1, T2 and FLAIR, choose
the four-channel MONAI option under **Prepare anatomy**. It retains enhancing,
core and whole abnormality as nested unreviewed estimates alongside supplied
labels. Incomplete inputs keep the compatible single-sequence options.
The four inputs must be distinct brain-extracted, spatially qualified images
on the supported common grid. An arbitrary set of four uploads can fail
that check. Inspect the reason for each withheld stage in the study.
The BraTS bundle requires four channels. Methods evaluated on missing-modality
subsets require a separate verified implementation. Supplied tract bundles
can be inspected. Raw DWI, MRV and SWI alone do not produce named tracts,
veins or sinuses in this build. [MONAI bundle](https://huggingface.co/MONAI/brats_mri_segmentation/blob/main/docs/README.md)
· [mmFormer subset evaluation](https://arxiv.org/abs/2206.02425).

### Prepare a local native wall

For a study without a selected approach, **Rehearse** opens **Local native wall**
first when a compatible source pair is available. The panel names the brain
layer and angiography score layer with their acquisitions. Choose a pair if
the study has more than one.

New local preparation requires a positive brain-tissue annotation with
verified original label membership on its acquired grid. This check is
separate from local registration review and from ordinary layer roles. The
**Local wall evidence by source** panel shows exclusions. The recorded
TopCoW-012 and TopCoW-014 local rehearsals retain their historical tissue
assumptions and can still open and replay. Their brain envelopes require
additional tissue evidence for a new local preparation.

- **Prepare reviewed local wall** uses the saved RAS center for that exact pair
  and its local alignment review. The general registration status still applies
  elsewhere in the study.
- **Prepare native wall at cursor** uses the linked patient cursor. In
  **Anatomy**, place it near the vessel on the registered source slices, then
  return to **Rehearse**. Preparation checks the approximately 24 mm field for
  acquired coverage, a continuous vessel trace, and surrounding tissue support.

The local field uses the two selected layers. Tumor and bone are unassessed in
that field. **Standard 1 mm environment** retains the separate role selections
for wider research work. Save the prepared case and reopen it from **Cases**
or **Open**. [Native-wall mechanics and assumptions](surgical-physics-v2.md)

From a prepared or reopened rehearsal, use **Inspect source study** to see the
acquired scans at the saved field. The app verifies the exact study revision,
acquisitions and selected label and score arrays. If the source has moved,
choose its original manifest or a portable copy with **Locate source study**.
**Saved field** opens a native-resolution window around the recorded crop. Its
contours end openly at the window edges. For a native vessel score layer,
**Conditioned contour** uses bounded fairing around the original triangles.
**Source contour** shows the original score crossings at the same camera.
Both share acquired slices, label overlays and open rim coordinates.
Conditioning restores source vertices where a sampled section would change
its connected outline or enclosed voids.
**Full acquisition** restores the surrounding scan and its ordinary surfaces.
When preparation used a local alignment review, the angiogram opens in its own
acquisition frame at the corresponding voxel. Use the linked slices to examine
the acquired signal, **Volume** to add it to the 3D field, and **Reset to saved
field** to recenter both views. **Return to rehearsal** restores the open action
boundary and instrument poses, including unsaved work.

In ordinary **Anatomy**, select a scored vessel layer on its own angiography
scan and choose **Inspect local vessel field**. The same contour controls open
at the linked cursor. Alignment previews open the acquired field in independent
native coordinates. **Return to Anatomy** resumes the full view at its existing
camera and cursor.

### Practice from an accepted engine state

On Shafrir’s HDD, `qc/operative-rehearsal-followup-20261121/Open complete cranial task.command` opens a fresh working copy of the generated post-scalp cranial case. You can also open `practice/cranial-exposure-99.ressectionlab` from the same collection in **Cases**. Inspect the original target and superior entry in **Plan**, then open **Rehearse**. Use **Verify replay for planning** if the archive opens in preview. At its saved boundary **99**, choose **Practice from this verified state**.

The parent has a 285 mm³ bone opening, a cut membrane perimeter and 27 mm³ of original target. The task begins with the membrane still in place. Expand **Practice task** for the current objective and measured progress. Use the forceps to grasp, lift and extract the detached 49 mm³ patch. Use finite CUSA strokes to clear the target and suction to collect the 236 mm³ of modeled debris around the opening. The endpoint requires zero residual target and debris, an intact retained membrane rim and both tools withdrawn. Use the synchronized field, section and task metrics to check the result. The full recording and editable final workspace are in the same collection. The earlier after-extraction opening is still available at `qc/interactive-operative-practice-20261121/ready/cranial-opening-105.ressectionlab`.

Choose a hand and an instrument. **Pose, stroke and tool settings** provides RAS coordinates, angle, duration and the parameters supported by that instrument. A drag on **Jog instrument** proposes lateral movement. Shift-drag changes depth. With the pad focused, arrow keys nudge by 0.5 mm, Page Down and Page Up change depth, and Shift with an arrow tilts by 2°. **Place tool**, **Move tool** and **Apply tool** submit one checked request. Escape discards a draft. A partial action shows the tip position the engine reached and retains its completed work. A rejection leaves the accepted state available for another proposal.

Switch from **Jog and commit** to **Hold controls** for repeated axial motion or action at the tip. Press a button with the mouse, Space or Enter. Each accepted step advances or retracts up to 0.5 mm, or applies the instrument for 0.1 modeled seconds. The next step waits for the matching state to reach the field. Release, a contact limit, Escape, lost focus, 20 steps or eight seconds stops repetition. An already committed step appears at its accepted endpoint. The HUD reports spatial **Free-field fluid**, the amount retained at each modeled outlet in aggregate under **Outlet reservoir**, and **Retained fluid total**. Only the free field has a displayed position.

The microscope and HUD show the same accepted state. Target percentages use the original target on the engine grid. The square control has no separately declared brain mask, so its non-target brain loss reads **Unknown**. A second generated control, `testcases/cases/generated-bipolar-thermal-controls.ressectionlab`, supports tissue holding, release, modeled vessel wounds, coagulation, irrigation and suction. Select its **configured-start** branch to practice from boundary **1**.

Choose **Withdraw tool**, then **Save** to write the practice episode to its own file. Open that file in a fresh app process to replay its history. Return to its final accepted boundary to resume input. Imported native-study recordings can be opened from the selected plan for synchronized inspection. Their replay permissions and any acquired-source refusal are shown beside the practice action.

The [local storage ledger](local-storage-ledger.md) locates the frozen sources, recordings, state checks and measured response times. [Recreate the cranial control](#reproduce-continuous-rehearsal).

### Sandbox profiles

Add `--profile research` or `--profile rehearse` to the desktop launch.
**Research** keeps the original Sandbox settings, including blade balance 1.
**Rehearse** is the default for `--hands`. It selects
[prompt disengagement](rehearsal-performance/35-realtime-rehearsal.md#disengagement-under-debt),
[faster steering](rehearsal-performance/35-realtime-rehearsal.md#pen-response) on takes that declare it,
and [direct blade balance 2](rehearsal-performance/35-realtime-rehearsal.md#recorded-profiles).
The direct solve can change how a loaded blade settles and how much it cuts.
Slower takes keep their limit. Other launches default to Research. The
separate **Rehearse** workflow for saved practice is unchanged.

To keep the Hands controls with the original blade, set
`RESECTIONLAB_NATIVE_EDGE_BALANCE=1` when launching the desktop.
**Tools & settings** lists the override. Recorded episodes retain the
blade revision they started with, including earlier Rehearse sessions.

The header shows the running episode's profile. Individual environment
settings take precedence. See **Source and model details** in Sandbox or
**Tools & settings** in Hands for overrides. A continued world keeps its
profile. A new practice takes the launch settings. [Native recordings](episode-stream-contract.md#5-instruments-at-start)
carry the [resolved settings](../src/resectionlab/simulation_profile.py)
so replay can use the original choices.

### Hands in Sandbox

Choose **Hands** in the rail to use the current Sandbox episode with tracked
pens. For device input, launch with `--hands --hand-sources DIR` and connect
the [external tracker](../tracker/README.md#install-and-run). Use the
[calibration steps](../tracker/README.md#print-and-calibrate) before operating.
For [stereo](../tracker/README.md#stereo-calibration-and-measurement),
supply the second camera when launching the tracker. Pick the first in Hands
and keep the board in both views during calibration.
The [sustained session guide](../tracker/README.md#sustained-session-and-scores)
covers paired timing runs, opt-in recording and engine-derived scores.
After the tip check, **Hands** shows the verified pens.
For a first scalpel pass, [pick up the pen and draw freehand](#pick-up-and-set-down-instruments).
**Tools & settings** holds the 3D tray, work plane, tracking display, camera,
calibration, scale, recording, replay and key bindings. The Sandbox rail item keeps its own settings.
New tools start with power off. At 3:1, 30 mm across the desk requests 10 mm across the view.
New tracker takes use 60 mm/s steering. Select `--steering-revision 1` for
15 mm/s. The [Sandbox profile](#sandbox-profiles) selects blade balance
independently of pen speed. See [launch options](../tracker/README.md#install-and-run)
and [version 2 takes](episode-stream-contract.md#two-local-hand-sources).
**Show tracking** displays estimated hands in yellow on the right and cyan
on the left. During setup a hollow ring marks a measured tip and an open
arc fades within 230 ms of a missed observation. With a tool mounted,
the solid tool shows the drawn engine pose. A small marker shows the
requested tip when it is more than 1 mm away, including with tracking
graphics hidden. **Hide hands over
tool tips** is on by default. In Hands, scroll to zoom and drag the field
to orbit, including in Operate. The registered plane and tool stay put.

During calibration, look for the **middle square** of the taped checkerboard.
Plant Pen A’s tip on its bottom left corner inside the thin mint ring.
Keep two cube faces outlined in blue and gently rock the cube from side
to side, about 2–3 cm in total. Keep the tip on that printed corner.
When the ring moves, keep your grip and tilt. Slide the tip along the
arrow to the very next crossing, 35 mm away. Hold it in the center of
the ring for about 0.6 seconds. With a single camera this completes
Pen A. To add another, open **Tools & settings → Calibration → Add Pen B**.
**Use Pen A only** cancels B. Stereo still prompts for B after A.
When the other pen moves beside a stationary requested pen, the single-camera
tracker names it and waits for the requested pen to move. The outer crosses
already define the work area.

The live preview follows processed frames up to 60 Hz. The left corner
locates the tip relative to the cube. The right corner checks it independently
within 2 mm. The single-camera tracker reuses a saved fit after one
right-ring check. If that verification misses, the message explains why
the pen needs a fresh pivot. During a new fit, a missed check shows the
difference along the three desk axes below the image. If you went a square too far, follow the arrow back.
For a small miss, lift the tip about 1 cm and retouch the same crossing.
After three unsuccessful placements, follow the ring back to the left
to refit just this pen.
**Redo pen** replaces the current fit if the mount moved. **Hide preview**
restores the anatomy view.

#### Pick a place on the head

**Camera** tracks intrinsics, **Pen A** the verified tip and **Patient**
the chosen place. During a Hands launch, move the verified pen above the
paper. **Tracking check** shows its desk position and height while the
head loads. Tools stay off. The tissue model notice refers to the simulator.

1. In **Operate**, with the tools set down and clear, choose **Pick place
   on head**. Click a visible scalp patch in the 3D pane, or choose **Use
   view centre**. Escape cancels. A miss leaves the prior placement alone.
2. Inspect the paper grid, centre mark and far-edge arrow. The centre of
   the paper maps 0.25 mm out from the displayed surface along its local
   normal. This distance describes the selected point only. The blade has
   width and the scalp curves away from the plane.
3. Lift Pen A above the centre and choose **Equip Scalpel**. The pick
   itself never mounts a tool. A tap at paper height can miss the
   simulated skin. On a short draw, look for actual contact or removal.
   **Change place** requires setting down the tools again. The registration stays fixed through a cut. Manual
   [work plane](#adjust-the-work-plane) adjustments start at the last pick.

With tracking visible, the pale rectangle marks the 200 × 150 mm work area
between the crosses. The outline is solid in front of anatomy and dashed
behind it. At 3:1 it spans 66.7 × 50 mm. Both pens use the same patient-space
position and axes, even after tracking loss, switching pens, zoom or orbit.
The board moves **on screen** with the anatomy when the view changes.

Without a pick the initial center sits 3 mm inside the first displayed surface along
the central viewing ray, or at microscope focus if the ray misses. This gives
the tip room to engage before it reaches the real paper. The rectangle has
no collision surface. Changing scale resizes it about the same center and
disconnects the tools. Lift the pens clear and equip them again.

#### Adjust the work plane

1. Lift the tips clear, release any hold and open **Tools & settings → Work plane**
   in Hands. Close the tray and stop recording or replay
   first. Both instruments stay where you left them during the adjustment.
   The surface distance label still measures the parked tool.
2. Click **Deeper** to reach farther into the model without moving the
   paper or camera. Each click moves the plane 1 mm in the patient volume.
   At 3:1, moving the plane 5 mm deeper lets the pen reach the same point
   15 mm higher above the paper, with the original angles.
3. Use **Side to side** and **Back / forward** to shift the center. All
   three directions follow the original registration, even after you orbit.
   **Tilt far edge**, **Tilt right edge** and **Turn** rotate the paper
   about its center. Drag a slider for large moves or click a button for
   1 mm or 1°. The grid and arrow mark the paper and its far edge.
   Drag the 3D view to inspect the angle from the side.
4. **Done** keeps the preview for this calibrated session. **Cancel**
   returns to the last accepted position. **Reset plane** previews the
   original position and angles. After leaving the editor, lift the pen
   clear of simulated tissue and click **Place here** to reconnect it.
   Pick up bare-hand tools again from the tray.

#### Pick up and set down instruments

1. Start in **Operate** at 3:1 with the original work plane. Hold Pen A
   3–5 cm above the center of the paper, pointing down. Show the wrist and
   two cube faces. Click **Equip Scalpel**. Scroll to zoom. Tracking graphics
   are visible for pickup and hidden by default while a tool is mounted. Use **Tools & settings → Show tracking** to display them.

   **Following** means the drawn tip moved closer to the request and
   is within 1 mm. **Held by tissue** means the tip is farther away
   and the engine reports resistance. **Cutting** needs a recent
   removal. **Delayed** warns at four ticks behind. Stop drawing and
   lift. With **Tracking lost**, bring the pen back into view or use
   **Withdraw**. Wait for **Withdrawn** before changing tools.
   A refusal stays with the pen until the next successful placement.

   Move the pen in air first and watch the solid blade. All three directions,
   tilt and roll are free. The cube's rotation around the pen turns the edge.
   Lower the tip onto the simulated scalp and draw along the blade edge.
   Try moving 3 cm on the desk over about three seconds, then lift clear.
   The paper supports the pen but does not prescribe a depth. Surface shape
   and the angle of the blade affect how the edge meets the model.
   **Contact can cut with Space released**, including on withdrawal.
   **Pen A cut simulated tissue** means the engine reported some removal.
   Inspect the result before moving to another spot. The same action works
   on Pen B. **Lift pen into view** waits for the marker. **Cancel** clears
   the request.
2. For another tool, use **Tools & settings → 3D tool tray**. With two
   pens, click that pen’s instrument name or **Choose a tool**.
   Click a model in the 3D tray, or use the arrow keys and Enter. The tray
   stops tool input while open. Placement uses the current tip and angle
   in the fixed desk frame. **Place here** reconnects an assigned instrument.
   **Reposition** places an equipped instrument again at the measured tip.
   Release a mechanical hold first. A refused reposition can leave the
   same pen connected if the engine confirms nothing changed and the wrist
   is still tracked. Check the message, lift clear of tissue and other
   tools and retry. If the simulation falls behind, stop drawing, lift or
   withdraw and let the clock catch up before another placement.
   **Withdraw** disconnects the pen and asks the engine to retract its
   scalpel along the shaft, even if tracking is lost. Contact during
   withdrawal can cut. Check that the blade has cleared before moving on.
3. To leave a tool floating, lay the pen flat or rest its tip just past the
   far crosses. The instrument stays at the last accepted pose. Lift the
   marker in the same hand near the last position to resume. Choose
   **Set down** to keep it disconnected until **Place here**. If another
   instrument takes over that wrist, the old pen’s floating copy is visual only.
4. With a free hand, open **Tools & settings → 3D tool tray**. Spread thumb and index finger
   over a model and pinch for 80 ms. Keep pinching to move it and open to
   let go. The gesture moves an unpowered tool. Depth from one camera is
   an estimate. Use the marked pen for precise work and for powered actions.
   Stop recording before a bare pickup. A bare left pinch outside the tray
   controls the mounted forceps opening while its pen is tracked.

The selected pen receives pedal actions. Click its hand label or use **Tab** to
switch. Briefly missing hand shapes fade out. The calibrated paper can remain
visible through a short image gap. Neither holds an input active.

**Tools & settings → Keys, pedals and load** shows the pedal bindings C, G and Space from left
to right. Hold C first, then Space, and move the right pen to orbit the
microscope. Lift or lower to change magnification. Release both to resume.
The separate outer rings on the solid tools show simulated reaction force in newtons. Blue is below 0.005,
amber from 0.005 to below 0.1, red from 0.1. No ring means no reading.
These are display bands only.

Hold C to freeze both tools. Bring the pens back near the tools before
releasing C. Tracking resumes in the same desk coordinates. On the selected hand Space applies while held, G requests a take or
release and X requests extraction. Press Escape to stop, then press and
release C to resume. A tracking gap ends motion and power but leaves a
mechanical hold intact. Changing back to Sandbox removes the overlay and
stops tracker control. [Record and replay](../tracker/README.md#recording-and-replay)
use local, time-stamped inputs. The [socket contract](episode-stream-contract.md#two-local-hand-sources)
defines the physical frame.

### Sandbox: open a prepared patient and operate

**Sandbox** opens a prepared case for free operation. Both hands are available immediately, and the simulation keeps
running while the tools are idle. You can start with an **Intact head** (`intact_opening_planned`) or a
**Prepared exposure** (`prepared_exposure_assumed`). For a study without a cached start, choose **Open Plan** and
then **Prepare for rehearsal**. Open saved practice packages in **Rehearse**.

- **Switching worlds.** The **World** switch appears when the case has both an intact head and a prepared
  exposure. The app checks sibling folders for a `prepared-start.json` with the same configuration digest and patient
  prefix. Choosing the other world asks you to confirm that the session will be discarded. If loading fails,
  the app reopens the previous world and reports the failure. From the rail, **Sandbox** opens the intact head
  when available. The `--sandbox` flag opens the start you specify.
- **Opening the intact head.** The **External scalp overview** frames the whole head in Unassisted.
  Assisted also shows the planned incision and marks it as unperformed. When a tool stops, the hand’s card
  explains why. For example, it may say *This flap is still attached*.
- **Prepared field declared on an intact start** (`startEdits`, December 28). `scripts/rehearse_host_glioma.py intact-start SOURCE --landmarks … --position-declaration … --start-edits BOXES.json --output DIR` records the intact start with one more action, a `configure` that declares boxes of scalp, skull bone and dura taken out before the session, and saves `prepared-field.ressectionlab`. The Sandbox opens it like any other start and offers it in **World** beside the intact head of the same case. The native world clears the boxes when it starts, so nothing else is built and the surface files are the intact start's. The state holds the revision, a digest of the list and what it takes by region; the `started` event and every native recording repeat them (`startEditsV1`). The engine refuses a list that would take anything but scalp, skull cortical bone and assumed dura ([rules](../src/resectionlab/surgical_start_edits.py), [test](../tests/test_surgical_start_edits.py)). Provenance `assumed-research`: straight box edges, no scalp or dural flap, no bleeding, not an operated opening; the card says so. The opening exists only in the native world. Until that world is on screen the 3-D field is covered, and **Rehearse** refuses the start with the reason. When several intact starts of one patient lie side by side, **World** offers the one of the same case.
- **Tissue labels: Unassisted or Assisted** (December 27). *Field and anatomy display* has one choice, and the interactive Sandbox defaults to **Unassisted**. Nothing in the window then comes from a tumour label or from which parenchymal label a cell carries: cut tissue, held pieces and free pieces are coloured from the brightness of the registered scan, the slices show the scan alone, a removal gives its volume, contacts and refusals say *brain*, and the pointer gives a position. The Sandbox does not read the authored opening plan in Unassisted. F without a pointer on the field goes only to where a tool has already worked. With both tools still outside, the card asks you to point. Alt (Option) leaves movement free, as it does off a marked line in Assisted. Bone, dura, scalp, vessels, instruments, loose pieces and liquid keep their names. **Assisted** is the labelled display with its tints, outlines, legend, layers and planned opening. The choice changes the display, F's unpointed targets and nothing in the engine, whose stream and recordings carry the labels in both. The page records changes in `window.__rlFieldDisplay`. In `verify-live-practice.cjs`, use `--field-display unassisted|assisted` to override the default. The live operator defaults to Unassisted and the scripted checks default to Assisted ([rules](../desktop/src/field-display.ts), [tests](../desktop/tests/field-display.test.mjs)).
- **What was done is drawn** (December 13). The episode stream carries the exposure bodies (`operativeExposureV1`, [item 7](episode-stream-contract.md#7-derived-and-direct-view-fields)), and the displayed view takes them like every other field: a scalpel stroke opens the scalp along the cut part of the planned line (the engine's cut seam edges, the existing incision drawing), a held or folding flap is drawn at its current pose, kerf and burr removal appear in the bone. The hand card's *N of M mm cut* and *Holding the dural flap* read the same field, with no polling.
- **Status.** The line under the title names the actual **C++ engine** or **Python engine** once the start is confirmed, shows Running or Paused, the Sandbox clock and, when it is true, *slower than real time*. The engine confirms a pause before the line shows it. What a hand just did is on the hand's own card.
- **Clock.** The clock is the simulated time since the prepared start. It is the engine's cumulative clock minus its value at the start, so it keeps counting across a pause, a visit to another tab and a restarted episode, and only **Reset** returns it to zero. The time chip at the bottom right of the 3D view shows the same running seconds as minutes and seconds, renewed with the status line even when the displayed anatomy has not changed.
- **Operate and Navigate** (M). Operate takes the selected hand's instrument at once: drag or arrows move, Shift tilts, W/S or the wheel change depth, Q/E roll, right-drag pans and Shift with right-drag orbits. **Both hands at once** (December 26): a key, drag or powered stroke belongs to the hand that was selected when it went down and stays with that hand until it is released, so take the other with **Tab** while still holding and steer it too; **Enter** applies as **Space** does on the field or pad, so both tools can be on together. **Tab** there switches once per press (a held Tab neither switches again nor leaves the field). With **Shift** held, take the other hand by clicking its card: **Shift+Tab** is ordinary keyboard navigation, and leaving the field for a button reached by keyboard, another window or a control outside this panel puts both hands down. Each command carries the event time of the first input it answers: a key, or the first drag move or wheel notch no earlier command carried (also when a later key goes out with it, and when the browser merged several moves into one event). Moves discarded by a reversal, a release or a tool change date nothing, a pedal carries its own press or release, and a button the press that completed the click. A command no input event caused is marked so in the session record. One physical key is held by one hand only (the pointer gives the other hand its own translation, tilt and wheel). A tool change, a Bring or a flap approach takes only its own hand: what it holds is put down at once, a drag not yet sent included, and the hand takes no input until the sequence has ended, a button clicked with the mouse does not take the keyboard from the field (a click on a hand card also brings it back from a number box, in the click itself), and Escape stops both. A pivot (P) stays with its hand across Tab and is dropped, before any further input of that hand is taken, when its instrument or the session changes and when a Bring, **Withdraw**, **Let go** or **X** carries its tool away; a hold in place keeps it. Letting go of a hand's last apply key switches its tool off at once, whatever else that hand still holds. A motion the engine refuses as *Simulation behind* (motion not started) puts that hand down: nothing still held asks it again, so release and press or drag again. **Escape** also stops a **G** or **X** stroke that has not ended, where the tool is then. **Withdraw**, **Let go**, **G** and **X** first end what that hand holds (the other hand goes on); press its keys again to steer it. **What the tool touches and what pushes back** (native; the words from December 26): each hand's card says it from the engine's own tick (POSE layout revision 4, [contract](episode-stream-contract.md#4-per-hand-outcomes-in-pose)), with no later question deciding it: what is met at the tip and against the shaft, anatomy and the other instrument apart, loaded or not (*touching estimated vein against the shaft · no load*, said only of a force of exactly zero; *<0.001 N* for one below the written precision). *stopped on* is said of a stiff thing that pushes back with at least 5 mN of its own (*stopped on estimated bone at the tip · 0.83 N*; *0.40 N together* when two things are named, because the engine does not divide the force), or whose push the engine does not resolve while the hand pushes past the tissue (*… · force unknown*, also for a tool moving along what it touches, a cutting edge, jaws stopped short, a free piece pushing too or a placed instrument; unknown is never written as zero). A blood vessel under load is said to be loaded and its tolerance **UNKNOWN** (*stopped on estimated vein against the shaft · 2.1 N · estimated vein loaded · tolerance UNKNOWN*): no injury by a blunt load on a vessel is modelled and no published limit is known, so no injury line does not mean no harm. With several things named it reads *may be loaded*; with an unresolved force and no stop, *estimated vein tolerance UNKNOWN*; only a force of exactly zero stays a touch without that warning. The soft load follows as *tissue 0.013 N* (*tissue <0.001 N* for a faint one); a soft load is never worded as a stop, and the engine does not say which soft tissue carries it. Names and forces are those of the pose the field has drawn, written with the frame that draws it, so a name leaves the card with the picture of its contact ending. A layer the case declares an estimate is called *estimated* (bone, scalp, vein, artery) and an assumed one *assumed* (the dura), from the layer's provenance; where layers of one kind come from different sources it reads *bone (mixed sources)*, because the tick does not say which was met. A hand held at its own limit with nothing named reads *held at the contact limit*, and a free piece *touching a loose piece · force unknown*. The selected hand says this in its depth line, the other hand on a line of its own. After a tool change the card names the new tool at once; while the picture still draws the old one, the card's state line says which (*Withdrawn · Scalpel still drawn*). A retractor placed with G, or left in the field when the hand takes another tool, says what it carries: *Holding tissue · 0.80 N · moving or withdrawing this hand takes it back, another tool leaves it*, updated as the tissue relaxes, or, under 5 mN of soft load, *Brain retractor placed · 0.002 N on tissue*, *no load on tissue* at exactly zero (what it rests on, and what it bears from stiff anatomy, is said by the line of what the tool touches). On a build older than layout revision 4 the card words stops from the whole hand's force and the engine's answer to a later question, as before. **A light, steady press (R) is not in the app** (O1, December 21; parked as `testcases/outputs/sandbox-20261220/o1/patches/press-control-only.patch`). The engine's press (`steer` with `pressN`) works natively, but the hidden check through the keys at 1440 × 900 failed: the desktop sends a new steer goal every tick and each new goal starts its command from the tool, so the press never holds more than one tick's 0.375 mm of offset (about 0.75 N on the scalpel's 2 N/mm spring) and the blade does not cut the scalp. On exposed brain a press of more than a few hundredths of a newton drives the tool in at up to the 15 mm/s steering cap (0.25 N: 3 mm in 1 s; 1 N: 13 mm, reaction 0.013 N). The scalpel is drawn through the scalp with W and the arrows as before; holding W alone runs the spring to its cap within a second. A blade drawn with its flat across the line says so on the card (*the flat of the blade is across the cut: turn the blade into the line with Q or E*). Navigate sends no tool input; a drag moves the camera. Choosing Navigate, releasing, Escape, losing the window's focus or visibility, **Pause**, **Reset**, leaving the tab and an instrument exchange (of that hand) all end the held input, cancel its goals and leave no instrument energised.
- **Pause and Resume** (K). Pause cancels every goal and deactivates the tools that were only active for a gesture. Held tissue and retractors stay. Resume continues with no catch-up. After a visit to another tab the session reads simply **Paused**, with **Resume**.
- **Turn away from another instrument.** With `RESECTIONLAB_NATIVE_TURN_RELEASE=2` (default 1, off), a live move records `turnReleaseRevision=2`. When a turn has stopped against the other hand’s instrument, a turn in a new direction first drops the part of the hand’s angular lean that does not point that way, as it already does against bone. The contact sweep, force cap and turning speed are unchanged, and a turn on into the instrument still stops. Older recordings do not carry the declaration and keep their original lean. At its default the setting is left out of a recording’s saved profile.
- **Release after steering.** With `RESECTIONLAB_NATIVE_STEER_RELEASE=2`, a live velocity goal records `steerReleaseRevision=2`. Cancelling the steer releases the hand’s stored translation load where the tool stopped. With `RESECTIONLAB_NATIVE_STEER_RELEASE=3` the hand also yields to the first passive recoil at the end of that tick, unless new input has taken over. With `RESECTIONLAB_NATIVE_STEER_RELEASE=4`, cancelling free steering or an unpowered position approach also drops angular demand and ends any remaining blade stroke at the achieved pose. The contact solve still determines tool motion and tissue response. A retained grip, attached instrument, tension line, explicit pressure request or tracked pose keeps its usual behavior. Older recordings keep their original load on cancellation. For offline contact checks, `contact.surface_shifts(grid, ids)` returns the skull and covering corrections in RAS mm for the given 64 × cell + sample indices at the current grid revision. Add soft displacement only for labels solved by that region.
- **Inspect cut** (key I or the button under Pause and Reset; never on its own). A failed inspection message clears when either hand resumes work. The operative camera flies to the near-axis view of the latest cut whose sight lines reach its floor through the drawn opening (the displayed wall, pial patch and pia; while it is on, an instrument in the hand that holds no tissue is not drawn, and the panel says so; one that holds tissue, a stay and an instrument left in the field are); the same request again returns to the view it left. Any hand input also ends it and returns to the working view the user had, with every instrument drawn again as soon as the returning view is clear of their bodies (letting go of a key pressed earlier does not end it): a steering key, Space, Enter, G, X, F or a pointer Bring, L, a tray change, Let go or Withdraw (R2, December 21; [`inspectionExit.ts`](../desktop/src/viewer/inspectionExit.ts)). Orbiting, the wheel and panning keep it. If no near-axis view reaches the floor it says so and the view stays where it is. The camera never moves while a steering key or the pointer is down. **A cut through the scalp** (December 28, native; with a drill or craniotome in the hand the bone's cut comes first) is shown from end to end in a pane of any shape, or 52 mm of a longer one around the tool, and then the panel says so, looking along the cut's own walls and with the same way up as the working view. The lamp then stands off the view along the cut, so neither lip shades the floor. A 5 mm bar gives the scale at the depth looked at, and the panel says the cut's length and its least and greatest depth. All of it is read from the drawn wall ([`cutLineOf`](../desktop/src/viewer/cutInspection.ts)). The lips of a fresh scalp cut stand 0.2 to 0.5 mm apart, so its floor cannot be seen: draw one lip aside with the hook and look again, or go by what the blade was stopped on. **Assisted** alone writes the depth in mm beside the cut at even steps and says how much of it reaches the bone.
- **Contact marks.** A small gold circle locates a tip stop and a diamond
  locates a shaft stop. Each follows the accepted instrument on screen.
  A dashed outline means the stopping structure cannot be confirmed there.
  The card identifies covering tissue, an instrument in front, a point
  outside the frame or UNKNOWN visibility.
  A previous shaft stop can stay on the card after the load lifts.
  The live force and marker belong to the current view only.
  [What the drawing can verify](rehearsal-performance/36-surface-agreement.md)
  depends on the opening and the evidence for each tissue. The working view
  keeps the detailed source anatomy and reconstructs a smooth cut edge and
  reflected sheet from the retained material. The marker reports the
  engine's full-tool contact. A grazing contact can differ from the first
  visible point on the shaft axis.
- **What stopped the tip last** (December 28, native). When a tool goes on from something stiff its tip was stopped on, the selected hand's card keeps it with the distance travelled since: *Last stopped by estimated bone 10 mm back*, and after the tool has come out *10 mm before it left the tissue*, or *Stopped by estimated bone until it left the tissue*. It says no more than the hand met: only what the card calls *stopped on* at the tip renews it. The distance is a straight one across the shaft. Touching tissue again after standing clear, or another instrument, forgets it ([`lastStop`](../desktop/src/sandbox-touch.ts)).
- **Reset.** The inline confirmation says that reset discards everything done in this session. It restores the prepared start retained when the Sandbox opened, under a new episode, and restarts the idle episode. The clock returns to zero and every hold is gone. It works while paused, with a goal active, and repeatedly. While this question or the World switch's is up both hands are put down, the tool keys wait and the keyboard is on **Keep working**, so Space or Enter answers without changing anything; steer again with a fresh key or drag. The panel says *Opening the prepared field…* while the world loads and *Resetting…* during a reset.
- **Scalp hook and stay suture.** Space takes a bite or releases the line. Before parking, *Line in hand* reports the tissue force on that displayed line. A blank reading can mean the tool and line came from different frames. Check again before changing the pull. G parks the instrument or takes it back. Check the edge for motion even when the line carries a load.
- **Hands and the tool tray.** The two hand cards sit in the pinned band under Pause and Reset, so a hand's name is never scrolled away (at 1050 × 720 too). A card is its name and tool, one line of state (*Inserted · inactive*; *Inserted · active* while Space or Enter applies the tool or an activation is latched) with **Withdraw** and **Bring** beside it, and below them what it holds (*Holding tissue*, *Holding the dural flap*; said as soon as the engine has the hold, also when nothing moves), the progress or the reason a change stopped, its last effect, the depth line of the selected hand (below), the working space there once asked for (walk-through below) and, on the selected card, any new overload in the whole field. *New simulated overload* means the model recorded pressure or tensile strain above its limit in another cell (injury cause 256). It can appear during ordinary pressing or removal. The count alone cannot identify the responsible instrument or the site of contact, or tell you whether material was also removed. Each card scrolls independently under its hand name. Choosing a view preset or clicking a hand brings the tray back into view. The two-column tray stays in the same place as the cards change. **Tab** takes the other hand (from the field or the pad; a focused button keeps Tab for ordinary navigation); what the first hand holds down stays with it. The selected hand's tray shows the whole catalogue at 1050 × 720 and 1440 × 900. The line below each name says what the tool does. Dressing forceps place a dressing. One click changes the tool: a tool that is on is switched off, an inserted hand is withdrawn (*Withdrawing…*), the instrument is exchanged (*Exchanging…*) and the new tool is brought to the stand-off where the old one was working (*Moving out of the way…*, *Bringing it to the working point…*). **[** and **]** step through the tray. With both hands outside and no previous working point in Unassisted, a selection simply exchanges the instrument. On the native snapshot a tray return rechecks the whole approach with zero penetration allowance. If the working end would graze soft tissue near arrival, the tool can stop up to 4 mm farther back on the same line after a second clear sweep. Otherwise a blocked return leaves the hand withdrawn. Choosing another tool during Bring cancels that trip. The hand withdraws if needed and exchanges tools. Point and press F to bring the new tool in. The tray is off while paused and while the selected hand switches off, withdraws or exchanges its instrument. The other hand can still work.
- **Let go** (native Sandbox). Click **Let go** on either hand card, or press **L** for the selected hand in Operate mode. Stop first to drop the tool, or keep steering as you press **L** to throw it. The last actual motion sets how it leaves your hand. Pick another tool from the tray. The released instrument remains in the world until Reset. By default the released tool collides with retained anatomy but does not press or deform soft tissue. The status shows this limit. The [experimental two-way laws](simulator-qualification/03-qualification-status-q1.md#released-instruments-and-coupled-impact-p3b) can become unstable or run slowly.
- **Pick up a released tool.** Approach a thin shaft obliquely with open forceps. Tilt with Shift and the arrows, roll with Q or E and centre the shaft between the jaws. Check the shaft again if the approach moved it. Press G to close. Once the jaws grip, steering keeps them closed until G releases the hold. A completed stroke alone does not confirm a grip. A shaft wider than the opening will not fit.
- **Bring to the working point** (**F**, or **Bring** on a hand card). The selected hand's tool goes to a stand-off 4 mm short of the working point along an approach the engine admits. Pointing at the 3D field asks about the displayed surface under the pointer. With the pointer off the field, Assisted can use a planned start for an opening tool (see **Aiming from the controls in Assisted** below). Otherwise Bring tries this hand’s last tip, then the other inserted hand’s tip. Only Assisted can fall back to the planned opening or the prepared site. Forceps and flap holders never aim at a preselected grip. A working point taken from another instrument's tip (the other hand, the prepared site) is shifted 12 mm toward the hand's own side so two tools do not meet at one point, and every tip-based working point is replaced by the displayed surface ahead of it along the shaft (the stand-off is 4 mm clear of the tissue, not of the tip, so bringing again or changing tools again does not back off further). **The approach keeps the field visible.** The hand's own approach (the pose it had when it was last in the field; for a hand that never was, the prepared axis leaning 20° toward its own side) is kept when seen from the operative camera its handle and proximal shaft stay out of the centre of the field. The rule (`sandbox.ts clearanceRule`): the instrument behind the tip is sampled every 5 mm from 35 mm to 190 mm (the distal 35 mm is the working part and may cross the centre); each sample is a disc in the image, of the half-width of the shaft (2.5 mm, to 80 mm) or the handle (9 mm, beyond), at its own depth, so a near handle is large, and a sample behind the camera is not drawn; the centre is a disc of 20 % of the pane height around the working point's image. If the own approach crosses it, the candidates are cones of 10° to 50° about the prepared axis at every 30° of azimuth, those that clear first (nearest the own approach first, the hand's own side of the image preferred, none within 20° of the other hand's shaft), then the rest by how much of the centre they leave free. The engine admits or refuses each sweep: the first of at most four approaches (the best ranked three and always the own approach last) that it admits is taken, a refused one is drawn back out and not tried again near the same point, and when the approach taken does not keep the centre clear the card says *No approach the engine admits keeps the centre of the field clear; this one leaves the most of it free.* Every instrument is drawn solid: one that stands between the eye and the selected hand's working point hides it, as it would under the microscope.

If **Bring** stops at the force limit, the hand card gives the remaining distance and names the contact reported at the stop when available. Another instrument in the field is only suggested as a possible obstruction when the contact is unknown.

**A tool is not set down inside anatomy.** Bringing an instrument in from outside first sets it behind the stand-off. The engine checks that instrument's own solid there, and where it would start inside tissue, bone, a vessel or another tool it leaves the hand where it is: the card says *The left instrument does not fit on the way there: it would start inside …* and no farther placement is tried. This covers F, **Bring** and the end of a tray change; an instrument left holding tissue is still taken back where it stands.

**What a requested tool shows before it arrives.** The hand card says *Finding a clear way in…* while the engine is asked and, once it has answered with a way, *CUSA arriving…* with the tool's own name; a ring in the field marks the stand-off where the tip will stop. The ring is a mark, not a second instrument: the tool itself is drawn only where the engine holds it. A refusal takes the same place on the card. In a native Sandbox the tool is set down just outside the picture instead of 30 mm behind the stand-off when the engine's strict sweep of the instrument (`physics_clearance.open_start`: no contact with tissue as it is now, the usual margin to other tools) finds every millimetre between the two open; otherwise, and when the nearer place is refused, it starts 30 mm out as before. The check where it is set down, the 15 mm/s move in and the stop on contact are the same from both places. `native-far-approach` in `RESECTIONLAB_REFERENCE_PATHS` keeps the 30 mm start.

**Where the engine says a tool can work.** On a start with a registered pia under an open dural window, F, **Bring** and the end of a tray change ask the engine first (`sandboxWorkingSite`, `desktop_bridge.sandbox_working_site`, read-only on the open session's scene, so it is answered while an episode runs): the working point is the registered pial site nearest the pointer's surface point (else the hand's last tip, else the other hand's tip at least 6 mm away), the approach is the corridor's own outward axis leaning 15° away from the other hand's tip when it stands in the opening, and the stand-off is 4 mm on that axis. The registered site can lie beside the place pointed at: past 1 mm the card does not say *Last Bring: at the working point* but *Brought to the nearest registered site, N mm from the place pointed at · steer to it by hand*. The clearance tilt and the sideways offset above are used only where the query refuses (the intact head before the dura is open). Measured on the prepared start with the CUSA at its stand-off: parallel shafts 6 and 10 mm apart were refused `TOOL_COLLISION:right`; leaning 10–25° away admitted the retractor and its hold formed.

**Finding candidate sites.** On the native Sandbox runner the first request builds a read-only
index of the registered surface under the dural opening and the vessel positions. Later requests
reuse that geometry. Each request still checks the outermost face, its support and orientation,
the distance limits and vessel counts, then tests the current tools in the live world. No clearance
decision or tool pose is cached. Set `RESECTIONLAB_REFERENCE_PATHS=sandbox-working-sites` before
launch to use the original candidate search with the same live clearance. Python episodes and
surfaces outside the index limits use the original search automatically.

With the native build and a local prepared start, run
`.venv/bin/python -m pytest -q -s tests/test_physics_sites.py -k prepared` to compare the
ordered candidates and time the original search, index construction with the first query, and
warm queries. The test excludes clearance, tool movement and rendering. Set
`RESECTIONLAB_SANDBOX_START` to select a package with a sibling `registered-site.json`.

**Grasping at the tip.** Steer the open jaws yourself. G asks the engine for one closing stroke along the shaft from the latest hand pose. It can take whatever is between the jaws. Neither F nor G aims for a flap grip, even in Assisted. Escape or a second tap of G interrupts a pending stroke without releasing a purchase. The card waits for the hand pose that confirms the outcome. Once a hold is confirmed, G releases it.

- **Two hands.** One instrument cannot pass through the other. A withdrawal, a tool change or a move whose swept shaft would cross the other hand's instrument is refused by the engine's pair guard (`TOOL_COLLISION:<hand>`, `surgical_engine.py`), a geometry law. The refused hand's card says which instrument is in the way and what to do: *The left instrument cannot be withdrawn: its path out crosses the right instrument. Withdraw the right hand first (choose it, then Withdraw), then the left hand.* A hand that still holds tissue says to release it first, and when the instrument in the way is itself holding tissue the sentence says to release that hold, withdraw that hand, then retry.
- **Depth.** Last Bring gives the arrival distance from the tool’s reference point to the selected point. Projecting parts can be closer. Native closed cutters measure from the centre of the distal face along the shaft. The axis reading is a distance to the displayed surface. A rim, jaw, shaft or edge can touch elsewhere even with a positive reading. It cannot establish clearance of the full instrument. The selected hand's card and a small label beside its tip (offset away from the working point, to the left of a tip near the pane's right edge, and shown only while the pane has that tip in it) say *Surface N mm ahead on axis only*, *Touching* or *N mm past the drawn surface on axis*, with *held at the contact limit* when the engine flags it (not when only soft tissue pushes back; *Touching* then comes without the distance ahead, because the flag does not say what holds the hand). When a stop carries force (above), the label beside the tip names it as the card does (*Stopped on estimated vein at the tip · 0.85 N*) in place of the depth words; at the contact limit with no such stop it says what the card says the hand is in contact with. *Touching* is the engine's per-hand contact flag, or the tip within 0.5 mm of the displayed surface; when the surface along the shaft is more than 2 mm ahead the words give both (*Touching at the side · surface 16.8 mm ahead on axis only*), because what is touched is then not ahead of the tip. In native Sandbox, the depth, force and hold come from the pose of the drawn frame. Without a match the card says they are unknown. A stop without a matching contact report leaves the structure unnamed. The distance follows the shaft to the displayed surface and depends on that mesh. When drawn tissue hides the tip, the tag disappears and the card omits the distance. The Python episode samples the distance about seven times a second and briefly retains a contact that drops out. *Past the surface* is said only when that surface belongs to a tissue region of the scene and the engine reports contact, and never while stiff anatomy or the other tool stops the hand (a shaft ray can cross a drawn flap or rim the tip never touched); otherwise only the distance ahead and touching are said, and no number is ever guessed.
- **Burr depth.** While a drill is in the bone, its hand's card says *Burr 3.2 mm below the bone surface it entered*: the cutting face against the skull's outer surface as it was before any cut, along the shaft ([`bore-depth.ts`](../desktop/src/bore-depth.ts)). It follows every drawn frame, during a feed too, and adds the deepest point when the burr is drawn back from it. Backed off or withdrawn it reads *Last bore 3.2 mm below the bone surface* until the burr enters the bone more than 4 mm away, the hand changes its tool or the session restarts. It does not say how much bone is left. A drill's *Surface N mm ahead* is measured from its cutting face.
- **Keys of a tool.** For an elastic hook or stay suture, **Space** hooks or unhooks tissue and moving the hand changes the pull. **G** parks the line on its arm or takes it back. The arm can be parked without tissue load. Check the load and the moving edge. The keys come from the catalogue's `effect` and are listed under the pad. Hold **Space** to apply (the tool's own verb: removes tissue, coagulates, aspirates, cuts…). Space closes the jaws of a grasping or cutting tool. The bipolar keeps its jaws at the aperture it holds (2 mm by default, its electrode tips 2 mm apart): current passes through the tissue between the tips at the instrument's declared power. Shut, the tips would meet with nothing between them and coagulate nothing. **G** takes a retained hold and **G** again releases it: the retractor's hold and a grasp (jaws closed) advance up to 4 mm along the shaft in the engine's closing stroke and are latched, except a retractor whose card already reads 0.005 N or more of tissue load, which is held where it stands; Frazier suction keeps its held-key grip. The stroke starts from where the tool stands when **G** is pressed: what the hand was still steering ends first. For scalpel movement over 0.05 mm between displayed poses, the card compares that motion with the rolled blade plane and says *The edge leads* or *The flat is across the motion*. Smaller movements, including settling after a stop, give no direction. The words describe observed motion only. Q and E roll the instrument. The **Jaw opening** of Tool settings goes with a native grasping tool's moves until that hand closes with **G**; from then on its moves leave the jaws as the grasp, a release, **X**, **Let go** or a slip left them, until you set another opening, apply with Space, a **G** takes nothing or the hand gets a new instrument. A refused exchange keeps the existing setting. After release, Tool settings shows the opening measured by the engine when the stream supplies it. A grip, hold or grasp that took nothing says so (*Suction on · nothing gripped*, *Hold requested · nothing was held*); one that took something says what (*Holding tissue*, *Holding the dural flap*), and the G hint under the pad follows the state. **X** extracts what a grasping tool holds, and is offered only where the engine has an extraction: the tumor forceps, bone flap holder and membrane forceps with tissue in the hand's retained hold (`surgical_engine.py`, `GRASP_BEFORE_EXTRACTION` otherwise). A held flap is not in that hold, so it is released with G, not extracted. A hold survives a tool change of the other hand, Pause and a visit to another tab; Reset clears it. Space, G (suction) and every held key end on release, Escape, Navigate, Pause, Reset, an exchange, losing focus or hiding the window. If switching the suction off fails, that hand stays blocked with its suction on and the status says so: **G** asks for it again.
- **Last effect.** A removal is labelled *Last effect* and a tool-specific overload or rotary injury is labelled *Recorded*. Both describe an event. They can remain visible after contact ends or the instrument moves. A sharp edge or a loaded scraper can remove material on a movement without power, including withdrawal. The hand's card shows the last thing the engine reported for it, in plain words (*Removed tissue*, *Aspirated 0.42 mm³*, *Coagulated tissue*, *Hold taken*, *Stopped at contact*, *Nothing happened: No compatible structure intersected by the working tip*, *Refused: …*), and fades to neutral after about six seconds. A press of a tool is reported as a whole: once it has removed tissue the card says so, with the volume and, on the native world, what it took by region, largest first (*Removed about 3.0 mm³: 2.8 estimated tumour rim, 0.2 cortex.*; *of tissue* in place of the regions on a stream without them or under 0.1 mm³). The names are the model's labels of the tissue, as the card's tooltip says; as in the cut-face legend the tumour labels and the vessels are marked *estimated*. Then what happened after (*The cutter is now past it.*); A suction or irrigation press says the total it has drawn or added, not the last tick's amount. *Nothing happened* appears only when the whole press removed nothing and moved no liquid. Releasing a retractor hold with **G** gives the blade back to that hand where it stands, still in the tissue, and the card says *Hold released. The blade still stands against the tissue: draw it back to let the tissue settle.*; a retractor left on its arm stays there while it holds tissue.
- **Navigation pointer and the scan.** The panes go to the slices through the position the navigation system reports, with the crosshair on it, and the RAS readout and the card say it: *Navigation · RAS 12.3 / -7.1 / 81.5 mm · declared registration RMS 2.0 mm · uncompensated for shift*. That position carries the scene's declared registration error, so it is not the drawn tip, and the panes show the source scan alone. While the tip touches tissue, every input that moves the pointer is read, without a key. Clear of tissue Space reads it: the world reports contact, not a distance, so *near* is not read by itself. At rest or withdrawn it leaves the panes where they are, and you can step them on. The page keeps the position, the error and the contact of a reading; the scan's region at that point and its distance to the planned tumour are dropped as it arrives ([`pointer-reading.ts`](../desktop/src/pointer-reading.ts)).
- **Looking at the scan while operating.** The pointer, the wheel and the slice controls of a pane leave the keyboard with the hands: a held key, a suction grip and a drag go on, and no tool moves. With Navigate, or outside the Sandbox, a pressed pane takes the keyboard as before.
- **Measuring in a scan pane.** The ruler at the head of a pane (*Measure Axial*, *Measure Coronal*, *Measure Sagittal*) magnifies that pane to 40 mm around the crosshair. Two clicks set the ends of a line, and the pane prints *6.8 mm in this plane, scan sampled at 1.0 mm*: the length in the plane shown, and the spacing of the open volume along that plane (two numbers where they differ). A third click starts again. The clicks do not move the crosshair. A slice step or a reading of the navigation pointer takes the line away, and the pane follows to the new place. The ruler again gives the pane back as it was. The line stays in its pane: it is never drawn in the 3D field, sent to the engine or saved, and no hold ends. What the number cannot tell:
  - **The inner edge of the skull is the reader's judgement.** On a contrast T1 scan (T1CE) compact bone and the fluid under it are both dark. The prepared case PTNT_9458 has no CT, which would show the bone itself.
  - **A slanted cut reads too thick.** A plane that cuts the skull at a slant shows it thicker, about 15 % at 30 degrees. Measure in the pane that cuts it most squarely, and compare a second one.
  - **It is no finer than the scan.** The printed spacing comes from the open volume. On an oblique scan it gives the distance along each displayed axis that spans one voxel in the source grid, using the same convention as slice navigation. A volume that was resampled when the case was prepared shows no more detail than its source.
- **Leaving.** Going to Cases, Scans, Anatomy or Plan pauses the Sandbox and keeps its state; returning shows it paused with **Resume**. Choosing **Rehearse** while a Sandbox session exists asks to end it first, which returns the prepared start so nothing leaks into Rehearse. Sandbox work never marks the workspace unsaved. **Save** and **Add data** are hidden.
- **The research engine stopping.** If the engine process exits (crash or `kill`), the sidecar starts a fresh one on the next request, at most 3 times in 60 s (then the error says to reopen the app); requests in flight fail with “The local research engine stopped”. The Sandbox shows it at once as its own fault, “The research engine stopped. Retry restarts it and reopens the prepared field; what you did in this Sandbox session is lost.” **Retry** restarts the engine, reopens the same prepared start (resume, baseline retained) and runs the idle episode again at 0 s; **Leave Sandbox** reloads the case into the new engine. Every other tab gets a working engine on its next request and keeps its own error for the request that failed; the open case must be opened again there.
- **Limits.** `grasp` and `extract` are goals the engine must accept; until it does, the card shows its refusal. The tray shows the whole catalogue, including tools that the prepared scene cannot use meaningfully; the engine decides, and says why.

Launch `electron desktop --case PREPARED.ressectionlab --sandbox` to land in the Sandbox. The hidden check is `desktop/electron/verify-live-practice.cjs PACKAGE OUT --sandbox --stepping r3-40 --size 1440x900` (also `1050x720`), which runs every step above with trusted input (the tool tray by click, Tab, G, Space) and writes `live.json` and stills. `--sandbox --usability` runs only the usability batch (Bring, the depth cue, the two-hand sentences and the hold texts for the left and right hands) in a minute and writes stills of each moment. The Sandbox needs the binary state stream, which only the unpackaged app provides today. The hidden mixed session (`--session --mixed-session --duration 240`) logs the exact Bring card, pointed pixel, planner target and any distance short. If the drill is left withdrawn after the tray change, the programme points at drawn bone and presses F before verifying unpowered bone contact and powered removal. With `--bring-recovery-trial`, a return to A that was refused or stopped short is followed by a separate measurement. The programme points again if the tool was withdrawn and uses the ordinary steering keys if the tool is in the field. It records the distance remaining from A after scoring the original revisit.

**A live operator in the hidden Sandbox** (December 27). `verify-live-practice.cjs START OUT --sandbox --session --stepping r3-40 --size 1050x720 --steps p --operator DIR --duration S --record` hands the running session to a separate agent, with no programme of its own. The agent calls `node desktop/scripts/sandbox-operator-client.mjs --dir DIR COMMAND` (`help` prints the vocabulary): `observe`, `act` (a timeline of ordinary keys and pointer input, up to 5 s and at most 15 s), the bounded moves `tipTo`, `feed`, `stroke` and `hold`, `cancel`, `end` and `history`. Every answer carries a new picture of the window and of the field, the words of the panel that are in sight at that moment with the places of its controls, and the pixel of each tool's tip. It also says whether the field picture is pixel for pixel the one before (`samePicture`) and how long the window had drawn no newer moment of the world when it was taken (`pictureAgeMs`): both are facts of the display, and neither says why. The list `EXPOSED` in [`sandbox-operator.cjs`](../desktop/electron/sandbox-operator.cjs) names every field and why a person at the screen has it; nothing else leaves the bridge. The tip pixel is on the visible working end of the drawn instrument. Try the projected tracked point first, then the centres of its terminal parts or points on a tube rim. On moving jaws also check a point toward the distal cap, since the instrument’s own arm can obscure the centre. At the returned pixel the first instrument triangle belongs to that end, no tissue is in front of the triangle and no label covers it. Thus a ball can show its tracked pole's pixel at contact, and an open instrument can show the end of a jaw when the midpoint is in air or behind tissue. When no candidate is visible the answer is null. The older capsule check remains for pictures from pages without a triangle reader. Otherwise the tool is `null`, and no bounded move steers by it. Pictures, answers and logs are written beside the app, never by its main process; one the drive refuses, or leaves waiting for 30 s, ends the take, and `live.json` says so (`sandboxSession.operator.unwritten`).
  - **Duration.** Native operator runs accept up to 21,600 seconds. For a run approaching or exceeding an hour, the episode reserves two minutes beyond the requested duration for admission and stopping. The transport allows one more minute for the final frame. The operator idle limit still applies.
  - **One look, one decision.** A command that acts names the picture it was decided on (`--on ID`). It is answered `STALE`, and sends nothing, when a newer picture exists, when the picture is older than 30 s, or when a hand card, the selection, the view, a tip or 3 % of the field no longer looks like it. The one exception is **Escape** by itself, which stops both hands: it is sent whatever the picture, also without `--on`, and it stops a tool that is on its way (`cancel` only lets go of what is held). A tool from the tray, **F**, **Bring**, **Withdraw** or **Let go** is the last input of its command.
  - **Every ending lets go.** When a new injury first appears after the last input, the bridge reports `stopped` even if it sent every input. It checks the hand cards during the settling interval while keys remain down and checks the returned observation. It releases kept keys and leaves passive holds alone. If interrupted during Bring, the bridge also sends Escape before taking the next picture. Releasing F alone leaves the move running. Escape reaches a Bring started on the opposite card even when that hand is unselected. A command ends at the first refusal, lost hold, held tissue that comes free, unexpected tool, injury, or tissue changed by a hand with no power on (for 1.75 s after a press the card still credits it with what changed). One that begins a grasp or an extraction answers when the card no longer names the stroke, 4 s at most. *Simulation behind · 0.3 s* on a card is a warning and ends nothing: the engine carries the command out late, and the operator reads by how much. Only a motion the engine does not start (*Simulation behind. Motion not started*, from 40 ticks) is a refusal. What it held is released before the next picture is taken, the rest of it is not sent, and the client leaves with a non-zero code. Each key carries its own time from the moment it goes down; a key named in `keep` is let go after 3 s (at most 10 s) unless another acting command names it again. A `cancel` overtakes everything queued. While something is held the bridge tells the window so four times a second; after 1.5 s without word the window loses its focus, which ends held input in the app. A hold taken with **G** stays.
  - **Depth while cutting.** On the native scalpel a drag draws across the shaft. A surface track can be shallow where the scalp drops away. With stroke revision 4 or 5, hold an arrow and W simultaneously to draw with pressure. S and an arrow ease out. W during a pointer drag uses free motion. Revision 5 also unloads excess axial pressure on a rise and reports a released stroke blocked across the flat. A fresh steering key or wheel turn supersedes an unfinished native drag on that hand. A stale endpoint expires after 750 ms. Check resistance after short moves. A stiff stop does not identify the tissue. See the [steering law](episode-stream-contract.md).
  - **Fine motion.** Hold Option (Alt) on the selected hand in native Operate for 1 mm/s keyboard translation instead of 5 mm/s. This includes W or S together with arrows. The other hand keeps its own speed. Tilt, pointer displacement, wheel steps and power are unchanged.
  - **Two hands from a file.** `hands FILE.jsonl --on ID` plays rows of the two-hands contract ([stream contract](episode-stream-contract.md)) in the window, on the window's own clock: 15 s, or up to 60 s when the command says `maxS`. Both hands are in the field first, and no key is held meanwhile. A row with any field outside the contract is refused and nothing is played, so a file cannot place a hand, change a tool or press a control. The operator is told each row's receipt, and a pose only where a hand was taken. The log says that the operator did not look while the file played, and for how long (`played.operatorLooked`, `played.seconds`). A single source gap or watchdog stops that hand until a neutral take. The other hand continues. Other refusals, cancellation and loss of the operator lease stop both. The reviewer's record keeps the time of input and of dispatch of every row, and `handPoses` and `handFrames` in the session trace what the engine and the picture made of them. The long seeded trials with nobody operating are `--hand-stream`, not this.
  - **Inputs.** Keys and wheel turns take the trusted path of the other hidden drivers. The pointer is Electron's own mouse input, because pointer capture is lost for the debugger's mouse events and the field ends a drag that loses it. A control is asked for again at the pixel right before it is pressed. Reset, Pause, the World switch, other tabs, the display layers, the cutaway and the layout of the panes are refused, as is any control the bridge does not know.
  - **The scan panes.** `screen.scan` gives what they print: the RAS position of the crosshair, and of each pane the slice and its place on the screen. A click in a pane puts the crosshair there; the wheel over it, or its arrows (*Next Axial slice*), step it. The bridge sends those presses and nothing else: no scan value or label is read, and no tool moves. *Measure Axial* (*Coronal*, *Sagittal*) is the one control of the layout an operator may use: two clicks in the magnified pane then measure, `measured` is what the pane prints, and `bar` and `barPx` are its scale bar. A pane that changed since the picture, magnified ones included, makes the next command `STALE`. A reading of the navigation pointer is a card line of kind `navigation`, with the words the card prints.
  - **Display.** The session opens in the unassisted display (`--field-display unassisted|assisted`; the scripted drivers default to `assisted`). Every look records the display in force (`screen.display`). While it is not the one asked for, commands are refused and no picture is given.
  - **Records.** `DIR/operator-log.jsonl` keeps each command with the operator's own words, the picture it was decided on, every input sent and the result. `OUT/operator-record/operator-log.jsonl` adds what only a reviewer may read: decision delays, frame numbers, costs, picture hashes, faults, and the page's own time of every input (`heard`), by which the latency trace in OUT names it (`inputAt`). Each hand sample includes its source, slot, sequence and whether the player ended it automatically. For simultaneous samples, match the exact acquisition time **and** hand. Earlier operator exports could attribute the other hand's response to both sources. The original per-hand episode trace is authoritative. `input-clocks.json` beside it times every one of those inputs to the first completed frame that drew its tool and the first that drew a physical effect of it, or gives the reason there is none; `operator.clocks` in `live.json` sums it up. `removal` and each step's `removed` there come from the archived effects of every command, by scene region. Keep OUT away from the operator. The session ends on `end`, at `--duration`, or after `--operator-idle-s` seconds (900) without a command; only `end` counts as completed.
  - **Tools without power.** A tool that works by being moved (scalpel, scissors, dissector, periosteal elevator, grasping forceps, by its effect in the catalogue) changes tissue by design while its hand is moved by a key, a drag or the wheel, and for 1.75 s after; the other hand, a hand at rest, a *Bring* and any other tool do not. The first bite of a blade counts as touching. A command cut short by *Simulation behind* says how far it got.
  - **Film.** `--record` writes `session.mp4`, every frame the window's compositor presents with the compositor's own time ([`compositor-film.cjs`](../desktop/electron/compositor-film.cjs)), at two pixels per window pixel (`--record-scale 1` for one). The film begins once the window's frames come steadily and ends with the session, before anything is taken down. While it runs, four single pixels in the window's top right corner change with every drawn frame: Chromium's capture otherwise holds back up to a quarter of a second when a card's words change with the field. They are black at an alpha below half of one 8-bit level, so they change no pixel of the window; `live.json` (`pacing`) and the film's comment name them. Only a compositor film carries the per-frame times that `scripts/sandbox_take_film.py verify` needs for acceptance. A film polled with `--record-ms N` uses `capturePage` and fails that check. Use `verify --file-only` to inspect it.

**Run the Sandbox on the native world** (December 15). The Sandbox uses the resident C++ physics world
(`NativeEpisodeRunner`) by default with a matching `_physics_cpp` build. `pnpm --dir desktop start`
checks it before launch; rebuild manually with `.venv/bin/python -m resectionlab.build_physics_native`.
`RESECTIONLAB_SANDBOX_WORLD=python` selects the legacy engine for comparison or old recordings;
`=native` requests the default. If a direct launch finds a missing or stale build, the Sandbox does
not start: its card names the reason and both remedies (rebuild, or select Python). Only Sandbox sends `sandbox: true` on
`surgicalEpisode`; Rehearse and saved practice use Python regardless of that environment variable.

A session runs on one engine or the other and no state is mirrored. The world has its own 40 Hz tick thread that never runs Python; the Python side posts the mailbox commands and encodes the frames it publishes in the existing [episode stream contract](episode-stream-contract.md) (`started.engine` says `native`). What works from the controls (December 14, unit N2): every step of the hidden session programme (idle, CUSA cuts, a retractor hold, cutting deeper with the hold retained, irrigation and Frazier aspiration through the tray, revisit of A after B, Reset repeated, Pause and Resume, leaving to Anatomy and returning, tumor-forceps grasp) runs through the same trusted mouse and keyboard events as on the Python engine. Hands move, steer, place, withdraw, activate and exchange; tissue contact, CUSA removal, scalpel and scissors cutting, holds (a retractor left loaded on tissue, suction and jaw grips), liquid with irrigation, suction, bleeding and coagulation, bone with heat, gravity and material cut free as bodies run in the world; goal events and input-effect rows keep the contract's sequences (a slow reader never loses one: the runner joins the outcomes and goal events of a frame it skipped to the next); Pause ends the goals and freezes simulated time, Resume owes no catch-up; requested views answer from the native world (below); Reset is the existing `resetPractice` and a new episode that builds a fresh world from the committed prepared start. **Changing a tool while a hand holds** (native only). A hand whose retractor holds tissue changes tool from the tray with no release and no withdrawal: the engine leaves the retractor in the field, loaded, and the hand's card says so (*Brain retractor stays in the field holding tissue · choose it in the tray to take it back*, and *A placed instrument stays in the field holding tissue* after a visit to another tab, when the name is no longer known). Choosing the same instrument again withdraws the hand's tool, exchanges the retractor back and places it where it holds; the engine picks it up within its pickup radius (3 mm). A jaw grip is still released first (G), because the exchange would release it. The Python engine keeps its rule (release first). **A hand stopped at contact.** The native world has no sweep guard: a hand whose force cap holds it keeps pushing for ever. A move or withdrawal held by the cap in one place for 1.5 s is cancelled by the desktop and told as a refusal (*The right instrument stopped against something in its way; the left instrument may be what it met. Steer it clear by hand or move the left instrument away, then press F.*), so a tool change goes on to its next approach or says why it stopped. **Where a hand can work** (native only, December 14, unit N3). The native world authors no grip sites and no approach corridors, so F and the bring that follows a tray change ask the world instead of keeping a fixed separation from the other hand's tip. The renderer asks the sidecar's working-site question as before (`sandboxWorkingSite`: the registered pial sites within 12 mm of the working point, which is the pointer's surface, the hand's last tip, the other hand's tip or the prepared site) and adds the hand (`slot`) and its roll. `NativeEpisodeRunner.working_site` answers from a copy of the world made at a tick boundary, the snapshot the persistence views use (`physics_clearance.choose_site`: read only, never on the tick thread; over 23 places on the Windows PC of December 26 a median of 73 ms and at most 1.5 s, where many ways are tried). It poses the asking hand's instrument at each candidate site's stand-off (4 mm clear of the site, the hand's roll kept) and sweeps it back 90 mm along its approach in 0.5 mm steps (`way_query.cpp`) against every other tool in the field now, the other hand's tool and every placed instrument left holding tissue, and against stiff anatomy: bone, dura, vessels and the folded flaps where they lie. Every tool is the solid contact stops, its handle and the CUSA's closed flat tube included. A pose is clear when every gap is at least 1 mm and nothing stiff reaches more than 0.7 mm in; soft tissue does not block, because the tool may press it. Measured December 26 on the prepared start with the CUSA, 20 sites by 25 directions: of the 282 ways contact stops, this refuses 274, and it refuses 6 of the 218 contact completes; before, all 500 were called clear, because only the other tools' capsules were tested. `RESECTIONLAB_REFERENCE_PATHS=bring-capsules-only` keeps those sweeps. Limits: the flat mouth of the Frazier suction, which contact stops as a flat end, is still read as rounded capsules, by these sweeps and by the hand card; and an offered way can still stop short, at 4 of 23 registered places tried (1.9 to 4.2 mm on the folded dura, 64.5 mm on the folded galea) and 3 of 25 places on any surface (about 4 mm at the skull's edge twice, 57 mm on the folded galea). A hand already in the field also has its own straight line to the stand-off swept the same way, against the other tools and against the material grid's bone, vessel and dural samples (a tool driven more than 0.7 mm into them is the one the hand's force cap stops: a stalled cutter sat 0.86 mm in the bone rim of the opening, the prepared stand-off 0.35 mm); when that line is blocked and the corridor is clear the answer says `routeViaExterior` and the control draws the hand out and brings it in down the corridor (a goal sequence it already had: withdraw, place, move). Soft tissue does not stop a tool, but a blade cuts the skin it touches. Under Bring path revision 2 (`RESECTIONLAB_NATIVE_BRING_PATH=2`, opt-in, kept in the scene as `bringPathRevision`), when the straight line would touch soft tissue (more than 0.1 mm, where it rests) the answer gives `routeLiftMm` (8, 16 or 32 mm): the hand is drawn back that far along its shaft, taken over and let down along the new approach. Without the declaration the line stays straight. A way that still stops at contact is tried once more the same way, from outside, before the card says it stopped. A way costs the site's distance from the point across the corridor (a point picked on a cavity floor lies deeper than the pial site above it), 0.1 mm for each degree its approach leans from the corridor's own axis (cones of 10, 20 and 30 degrees, leaning away from the other tool first) and 1 mm for a withdrawal first; the cheapest clear way wins. The vessel estimate no longer moves the site (the Python search puts every site without one first, which moved a return to A by 3.5 to 4.5 mm; on the native world the nearest reachable site wins and the card says *vessel estimated under it (n voxels)*). When no site near the point has a clear approach the card says so and nothing moves (*There is no clear way to the working point: the way to every site near that point is blocked by the left instrument (brain retractor). Move the left instrument away or point at another place, then press F*): the old sequence of an approach stopped at contact, a withdrawal and a retry is not used for it. The Python engine keeps its rule (6 mm from the other tip, leaning 15 degrees away). **Any surface** (native only, December 20, unit W1). Where no registered site is offered (the intact head, a pointer on scalp, bone, dura or the wall or floor of a cut, no registered site within 12 mm, or no clear way to any of them), the same question takes the pointed place itself, whatever the world holds there: `physics_clearance.choose_surface` reads the material grid's occupied samples in a sphere about the point (2 mm, then 4 and 6; the outward normal runs from their centroid to the point, so the wall of a cut faces its cavity; a layer thinner than the sphere, such as the dura, takes the side of the corridor's outward axis), or, when the point lies within 1.2 mm of the capsule of an instrument (the other hand's tool, or one left in the field), the normal from that capsule's axis; the hand's own instrument is refused (`OWN_INSTRUMENT`). The offered place lies ON the surface: the pointed point (a drawn mesh ahead of or behind the grid, or buried under it) is moved to the nearest boundary of the material within 6 mm (`snap_to_surface`: the shortest march in 43 directions, the normal first; a point in a layer thinner than the probe stays on the face the corridor looks from) and the normal is read again there, and a place with no boundary within 6 mm is refused (`NO_SURFACE`). Before, a point 1.5 or 3 mm under a flat surface was offered as it was, inside the tissue. The approach axes are tried in order of cost, 0.1 mm per degree from the surface normal: the normal itself (**the rule when no site is near**), cones of 10, 20 and 30 degrees about it (leaning away from the other tool first), then the corridor's own axis (the rule of the registered sites) when it is not the normal, with its own cones (the wall of a cut is approached down the corridor leaning to its free side), then 160 equal-area directions over the cap within 80 degrees of the normal (a cut leaves a bore that runs along the tool that made it, not along the normal or the corridor). An axis must face the surface (at least 6 degrees off its plane). A way is clear when sweeping the tool back 90 mm from its 4 mm stand-off in 6 mm steps no pose comes within 1.5 mm of another tool or reaches more than 0.7 mm into stiff anatomy (bone, dura and membrane, vessel: a shaft through the skull is never offered), and a hand in the field also has its straight line tested as above. Soft material (brain, tumour, scalp) deeper than 0.7 mm blocks a way in that first pass. When every way is blocked and some only by soft material, a second pass tries the ways of the normal and the corridor (their cones, not the open directions) with soft material yielding, at the cost of a lean plus 1 mm for each mm pressed past the tolerance: the tool is let go, the answer names what it presses aside (`yielding`), the card says *pressing aside Cerebral cortex; the tool stops where the tissue resists* instead of a stand-off, and the contact law stops it (the depth cue then reads *3.7 mm inside tissue · contact limit reached*). `RESECTIONLAB_REFERENCE_PATHS=bring-soft-yield` keeps the first version, in which soft material refuses. **Changed December 21 (unit W2, after the I1 recording).** The yielding pass answers only a Bring the user pointed. A Bring the user did not point (a tool change, the exchange after Reset, F with the pointer off the field) asks `choose_surface(..., press=False)` (bridge argument `noPress`): strict ways only, to the same PLACE the old tool worked (its pose is never reused), by the clearance query for the new tool; with no way the new tool stays withdrawn outside the head with the refusal and what is in the way on the card, and a Bring that did not arrive forgets the working pose. A pointed Bring on a yielding approach ends at the first touch of soft material (`touchBackMm`, refined to 0.5 mm) without a follow-up press. Escape or a movement key for that hand interrupts a Bring, including the return from a tray change. That press only stops the tool; the next press moves it. S is the exception and backs the tool out at once. The card gives the last reported tip position. A clearance question has 3.5 seconds to answer and a Bring has 25 seconds overall. A late answer cannot restart the motion. The offered way is one the contact family completes: two tools no closer than 1 mm (the family admits touching; 1 mm allowance for the grid's sampling and the hand spring's lag, it was 1.5), and stiff or (strict pass) soft samples no deeper than 0.7 mm as before: an earlier version blocked at the family's 0.1 mm gate, which on the grid's 0.25 mm layers (a pose that only touches reads about 0.35 mm in) refused the cranial drill's place in the mixed programme that the previous tool had just stood at. The previous tool's own axis (the hand's quaternion) is offered exactly as one more rung of the ladder; 0.1 mm remains the test of where a tool first touches soft material. `RESECTIONLAB_REFERENCE_PATHS=bring-soft-cap` keeps the W1b version of a pointed Bring (the way goes on to the stand-off and the hand's cap stops it); `bring-soft-yield` still refuses every soft way. **Under Bring path revision 2 a blade never has a yielding way:** it would cut its way in. Brought to a place in a cut that is too narrow for it, it is stood clear of the skin straight above that place (rule *above the cut*, up to 20 mm), and the operator lets it in. Without the declaration it comes as any tool does. **What a Bring does as it ends.** If a pointed Bring stops short against tissue or the other instrument, the hand stays inserted where it stopped. The card reports how far it stopped from the working point. *Unpointed Bring* (F with no pointer, a tool change): strict ways only, no soft tissue crossed; with no way the tool stays withdrawn with the refusal on the card; one that ends short is drawn back out and the card says so. *Stop on contact.* The final move carries `parameters.stopOnContact` where the engine declares `started.nativeWorld.stopOnContact` (OFF by default, as on HEAD; `RESECTIONLAB_REFERENCE_PATHS=bring-first-contact-stop` declares it. A 240 s mixed session at 1050 × 720 with it on collapsed in the retractor's hold, 4 to 10 ticks/s for 55 s, while the pointed retractor Bring was stopped against the other instrument, so the default stays off until that is understood). The publication (`NativeEpisodeRunner.contact_stop`) cancels the goal, reason `FIRST_CONTACT`, on the frame where the hand's contact report is on AND the tool is more than a graze: deeper than the planner's own 0.7 mm into the tissue as it is now, or into the grid at rest, or another tool is within 1 mm (`_beyond_graze`, two read-only way queries of length 0). A first contact report alone is the contact family's skin (a reaction of 0.0009 N), inside the planner's tolerance, and refused ordinary approaches when it stopped the move (922470e2, switched off by 430964ff); a brain gives way to a tool at a few hundredths of a newton, so the depth is the test, not a force. `bring-first-contact-skin` stops on the first report again. A contact at the stand-off of a way that ends at a touch is the arrival; the card for a stop short says *The right instrument met Cerebral cortex (1.2 mm in), 9 mm short of the working point: the tissue has moved since this place was clear.* *The way is checked on the tissue as it is now* (`physics_clearance.NativeWay`, `way_query.cpp`): the ladder still proposes on the undeformed grid; each rung the grid calls clear, or blocks only by soft material, is swept by the native query (soft samples at their deformed positions, the stiff grid, the other tools; steps of 0.5 mm; 2 to 6 ms a sweep; each sweep its own mailbox request between ticks, at most 24 a question), which confirms, rejects or opens it, and the card's obstruction names come from the query that decided. `RESECTIONLAB_REFERENCE_PATHS=bring-clearance-python` keeps the undeformed-only planning. Limits: the yielding pass and the touch-back stay on the undeformed grid; cells of displaced flaps are left out of the query; the retractor hold of the prepared start displaces the brain by 0.2 mm only, so the converse (a way the undeformed grid calls clear and displaced tissue blocks) is not shown on it. The answer carries the `surface` (the scene region or the instrument) and the `rule` of its axis, and the card says *Last Bring: at the working point · pointed surface (Scalp skin) · 4 mm clear*. A refusal is geometric, carries a code and says which: `SURFACE_BLOCKED` *no clear approach for the cusa to Dura (assumed) within 80 degrees of its surface normal; the way that gets nearest (0 degrees) is stopped by Skull cortical bone 0 mm behind the stand-off; in the way: Skull cortical bone (162 of 162 ways)*, `NO_SURFACE` *no tissue surface within 6 mm of that place (it is in the open or inside tissue)*, `OWN_INSTRUMENT` *that place is on this hand's own instrument (cusa)*, `NO_FACING_WAY`, with the registered sites' own `NO_CLEAR_APPROACH` reason appended when they were refused too; nothing moves. The card shows the whole reason (it wraps) and the advice after it is chosen by the code (the other instrument for `NO_CLEAR_APPROACH`, what is in the way for `SURFACE_BLOCKED`, a drawn surface for `NO_SURFACE`); an answer of no code the renderer knows, a null answer on the native world and a bridge error are told too, and none falls through to the client-side guess of `planBring`. There is no distance, tissue or tool whitelist. A registered site is still preferred and answered exactly as before when it is on the pointed surface: at the pointed place's height along the corridor to within 2 mm and within 6 mm across it (the first and last probe radius of the surface search, the scale at which a surface is resolved; the registered search itself still reaches 12 mm). A site farther up or down the corridor is another surface (the pial site 15 mm above the floor of a cut, the cortex under a dura rim), and one farther to the side is another place (the cortex 10 mm from the floor of a pocket): the pointed place is taken itself. On the exposed start, 21 of 28 situations (random points about the cusa's stand-off) gave the previous function's answer to the digit; the others were points inside tissue or on the far side of the pial site, which are refused with a reason. F with the pointer over the field requests that place on every start. Only Assisted offers the planned incision, burr port, kerf or seam when the pointer is off the field. Bring stays a motion goal: the tool travels at the hand's 15 mm/s, from outside the head when it is withdrawn (several seconds), and stops at the tissue under the contact law. The exposure bodies moved off their bed (the folded scalp and dura, the parked bone flap) are surfaces where the engine's state poses them (`DisplacedBodies`: the grid keeps their cells where they lay, owned by the body, and the world holds no pose for them; each posed cell is a 1 mm cube taken as 4 x 4 x 4 samples, its orientation not followed). Limits: a bone chunk cut free as a rigid body has its cells owned by the body, which the query leaves out; its pose is in the world (`world.rigid.state(id)`) but the world offers no list of bodies and their source cells to Python (needed: `Rigid.bodies()` returning `{id: {cells, pose}}`), so a pointer on a cut-free chunk is refused as no surface. The viewer's pointer ray does not hit drawn instruments (`VolumeRenderer.pickTargets` has no instrument meshes), so an instrument is offered as a surface when the point given lies on it, which the pointer cannot yet do. Evidence for letting a way press soft tissue (December 20, unit W1b): on the real start, a 2.4 or 4.0 mm bore carved along the corridor was refused to the Frazier suction (3 mm across) by the first version and offered, pressing the cortex aside, in 0.7 s by the second; a 6 mm bore needs no pressing. In the hidden app the suction reached the floor of the plunge pockets in 1.8 to 2.3 s, and the depth cue said how far the tissue let it in (3.7 to 6.2 mm inside tissue, contact limit reached). With the first version the same Brings were refused, with a sentence that blamed bone and dura (the most frequent blockers over all ways) when it was the soft walls of the bores. Tests: `tests/test_physics_surface_bring.py`, `desktop/tests/sandbox-standoff.test.mjs`. The hidden session points at the tissue a cutter works (the 4 mm stand-off ahead of its tip along the shaft), not at the tip; advances a hold-taking tool to the engine's contact flag in the POSE stream (the card's cue could stay at *above the surface* while the blade went on 30 to 40 mm into the tissue); re-plans a retractor's hold once to the other side of A when the bring is stopped and stops with the reason when no hold site is reachable; and lets go of a forceps grasp that the extraction did not take before it withdraws the forceps.

**Cutting in the native Sandbox (N4, December 15).** At a working point with the CUSA inserted, hold **Space** to bring the powered tip to the first material it can fragment. Hold **W** with **Space** for a deeper feed. Release to stop. The press is one command. In the tick that applies it the engine checks the stroke and either powers the tool or refuses and says why. It tries the current shaft line first, then nearby directions at 5°, 10° and 15° within the opening. The check reads retained samples at their deformed positions, the tissue-specific fragmentation rates, the rim and mouth reach at the current amplitude and aspiration, stiff anatomy and the other instruments, including tools left holding tissue. It will not aim through a vessel. If the engine finds no clear stroke the hand card says what blocked it or that nothing it can fragment is within reach. Point nearby and press **F** to try a different working point. The answer is a snapshot. Tissue and other tools can still move during a stroke, and only the engine's removal counts establish that it cut. Manual lateral sweeps, pivots and retraction remain under the operator's control.

On this engine a held translation sends one velocity until the direction or power changes. The engine applies it at each tick. Stationary moves report a reason only when the native outcome or adjacent hand poses support one. Python episodes keep their existing pose targets and controls.

**Persistence views.** `requestView` of `removed`, `holds`, `fluid`, `cusaV4` or `nativeWorldV1` is answered from a copy of the native world made at a tick boundary, never from the committed engine ([contract](episode-stream-contract.md#6-requested-views)): the removed cells and sub-samples of the material grid, each retained hold (a placed instrument keeps its hold across its hand changing tool), the liquid the world holds and its ledger, and the world's digest with the baseline's. What only the committed Python engine models (vessel rods and membranes, `operativeExposureV1` bodies) is absent from native views. A native session is not saveable: `saveEpisode` is refused (`EPISODE_SAVE_NOT_NATIVE`), and ending the Sandbox leaves the committed practice endpoint exactly as it was before the session (nothing the native hands did is written back). `RESECTIONLAB_NATIVE_TICK_TRACE=1` adds the Native gate's per-thread evidence to the episode summary, and `scripts/native_tick_trace.py PACKAGE --out R.json --native` runs the gate on a native episode.

#### Score material after a native take

**Interrupted captures.** With `RESECTIONLAB_RECOVERABLE_FILM=1` and FFmpeg supporting `hybrid_fragmented`, the MP4 contains flushed fragments during capture. A normal close writes the ordinary file. An interrupted copy can lose the last fragment. `RESECTIONLAB_NATIVE_RECORD_DIR` saves the scene and baseline at startup and replaces `recording.partial.json` about every two seconds. Its `revision` counts completed ticks and its log contains only commands applied before that boundary. A prefix has no final digest and cannot certify a completed take. Clean shutdown publishes `recording.json` before retiring the prefix. Keep the original files for recovery.

Run `.venv/bin/python scripts/sandbox_material_ledger.py RECORDING --out OUT --phase NAME=TICK` on a trusted local recording produced with `RESECTIONLAB_NATIVE_RECORD_DIR`. Use the matching native build and the recording's law declarations. Replay uses the inputs to reproduce the final digest. The ledger reads the resulting grid, archived rigid source samples and poses, grasp, cutting and crumb records. It scores the baseline, final and each named tick. Add `--every-tick` for a JSON Lines tally. Run a full replay through the machine lock.

`RESECTIONLAB_NATIVE_REPLAY_INPUTS=RECORDING` (development) gives a live Sandbox episode in the app the hand commands of such a recording, each at exactly its tick, so that the engine does the same work in every run and only the display can differ. The episode refuses other hand commands. This starts a fresh world with the current launch profile for a comparison. Use `scripts/native_tick_trace.py RECORDING --replay --out REPORT.json` to restore the recorded profile and check the final digest.

The report records `insideRuleRevision`. The default `--inside-rule 1` keeps the frozen envelope. For rigid fragments, `--inside-rule 2` also tests air filled by the envelope that connects by faces to the outside of the original image. A sample there counts as outside only if the nearest retained stationary material sample is scalp skin and a segment to the nearest retained stationary bone sample meets skin first. All tied witnesses must agree. The search requires bone within 16 mm. The scene must identify *Scalp skin* as soft tissue. The report lists the recognized IDs in `exteriorSkinLabels`. Without such a label the original rule applies. A supplied `--head` mask always takes precedence. This check uses the fixed grid, so it cannot establish contact with moving or deformed skin. It leaves the whole-piece rest requirement, loose crumbs, aspirated material and replay unchanged.

**Loose at start, by label.** In a revision 5 attachment archive with support 6, the reader consumes both counted vessel label lists before reading the separation revision and material inventory. Earlier support revisions have no such lists. The default `--start-rule 2` writes `looseAtStartMm3ByLabel`. A private copy of the baseline uses support 5 to exclude positioned exposure bodies, or the recorded support 6 and its vessel ties. Replay keeps the recorded law. The inventory counts unsupported source samples, existing loose bodies and crumbs. It cannot predict which pieces will move. An unsupported sample stays loose when the solver first assigns it to a body inside the head. Destination rows still show physical exits. Collateral loss and lesion removal rates exclude pieces already loose at the start. Where crumb or suction records cannot resolve this attribution, `unknownStartAttributionLabels` identifies the affected labels and the corresponding loss or rates are null. Use `--start-rule 1` for the previous occupancy-based report or a build without support 5.

Supply the predeclared RAS mm volumes with `--target` and `--residual`. Each takes a binary NIfTI declared in millimetres or an NPZ with a binary `mask` and 4 × 4 `affine`. Use `--lesion-label ID` for each lesion label if its name differs from tumour, tumor or lesion. A separate `--head` mask defines the frozen inside boundary. Without it the scorer closes the native scene's labelled head envelope by four cells and fills enclosed voids. The boundary has the geometry's voxel resolution. Rigid fragment positions are tested at the centres of the transformed native samples (0.25 mm spacing on a 1 mm start grid). An unheld piece wholly outside is credited after it comes to rest. Interior samples of a straddling piece count as loose and its exterior samples stay unresolved. A new placement can return samples inside.

`ledger.json` reports exact sample counts and mm³ by label, aspiration by instrument, net collateral loss (material carried out, aspirated, or cut away with no observed exit; `collateralUnobservedExitMm3` is that last part alone), injury records, and removal per active minute. Read the NPZ maps in the **start's source coordinates**. They give the count of known residual samples and an upper bound on residual whose source attribution is uncertain, per voxel and label. Legacy crumbs give a landing cell but lack source identities, so their exact contribution to a local source region may be unknown. The report uses the source and pose geometry available in the recording. Instrument attribution, moved prepared cells, cut material whose exit was never observed and unsupported archive fields may leave uncertainty. Completion requires no lesion samples inside, in transit or unresolved and a matching replay with an agreeing recount. Run `.venv/bin/python -m pytest tests/test_sandbox_material_ledger.py -q` without patient data for the focused check.

#### Score a take with simulator measures

`.venv/bin/python scripts/sandbox_take_scores.py TAKE --out OUT` writes `scores.json` and `scores.md` for a folder holding `rec/` and `movie/`: the measures of the NeuroTouch / NeuroVR studies (tumour percentage resected, normal brain removed, blood loss, tip path length, forces, efficiency and bimanual measures) with idle time and the take's responsiveness. Each row is marked AS PUBLISHED, ADAPTED (with how), NOT AVAILABLE IN THIS RECORD or NOT MODELLED. A dash or a missing row is unknown, never zero. From the record alone it has tip travel from the drawn frames, commands and response clocks. `--replay --engine SRC` (a `src/` folder whose native library reproduces the take; run it through the machine lock) replays once and samples both hands after every tick for forces, contact and activation, running the material ledger in the same pass; with `--ledger ledger.json` it reuses an earlier ledger and only samples the hands. `--hands hands.jsonl` reads the per-tick file another score replay wrote instead (forces, but not what each tool touched). `--endpoints --engine SRC` only restores the two saved states (removal counters, fluid record, pieces that were already unsupported before the take). Time at the hand's 10 N stop limit is its own row: a hand blocked by a rigid contact pushes at its cap, which is not a force the operator chose. The suction and aspirator roles of the published bimanual measures are assigned by instrument where the take carries them and otherwise to the left and right hand; the row states the assignment. These numbers describe a research model with uncalibrated forces and have no validity evidence or benchmark: they compare takes and grade nobody. Run `.venv/bin/python -m pytest tests/test_sandbox_take_scores.py -q` for the synthetic check.

**Checking native coverage.** Run without a selector. The plain hidden check verifies the status
label and engine across resets. It records `sandbox.start.engine` and, for ended episodes,
`sandbox.episodes` (engine, ticks, `unsupportedFields` and `nativeGate` when tracing).
The Python stream omits the engine
tag; the harness labels that stream `python`. Run `pytest -s tests/test_physics_episode.py -k native_tray`
with the prepared start to see the catalogue and per-action outcomes. See the
[coverage table](rehearsal-performance/18-the-session-programme-completes-on-the-native-wo.md#plain-sandbox-check-and-tray-coverage-x1-december-15).

For development only, `RESECTIONLAB_NATIVE_START_EDITS` accepts a JSON list of RAS mm capsules (`kind: "capsule"`, `a`, `b`, `radius`) or oriented boxes (`kind: "box"`, `centre`, three unit rows in `axes`, `half`) with optional material `classes`, cleared before a fresh native runner starts and counted in `started.startEdits` (see the [intact test fixture](../tests/fixtures/native-head-cuts.json)). The same list takes scripted setups, applied in order through the families' own entry points (`_scripted_setup` in `physics_episode.py`; development and tests only, never reachable from the interface):
- `{"kind": "fill", "point", "halfMm", "species"}`: liquid (`blood`, `irrigant` or `csf`) in the open space of the cells within `halfMm` of `point`, below the level through `point` along the posture's gravity (`Fluid.fill_below`).
- `{"kind": "externalCut", "a", "b", "radius", "classes"}`: clears the cells of those material classes whose centre lies in the capsule and books them as injury (`World.external_cut`); a vessel cut opens a wound.
- `{"kind": "damage", "a", "b", "radius", "omega"}`: adds thermal damage Ω to the cells in the capsule (`Fluid.add_damage`); Ω ≥ 1 coagulates and can seal a wound.
- `{"kind": "heat", "a", "b", "radius", "joulesPerCell"}`: a heat pulse into each retained cell in the capsule (`World.heat_pulse`).
- `{"kind": "ticks", "n"}`: advances the start world n ticks before the runner takes it (a freed island falls, a flap settles).
- `{"kind": "hold", "region", "id", "rest", "target", "stiffness", "declareHalfMm"}` and `{"kind": "release", "region", "id"}`: a soft region's hold spring from a rest point to a target (`Soft.set_hold`, optionally declaring the region box first) and its removal (`Soft.remove`).
- `{"kind": "declare", "region", "centre", "half"}` and `{"kind": "releaseTies", "region", "centre", "half", "axes"}`: declares a soft region's box (`Soft.declare`) and releases its ties to the bone in an oriented box, as an elevator under a flap (`Soft.release_ties`).

What the renderer then draws for a native episode (unit D2): the liquid as level surfaces in the open space it occupies, coloured by its blood share, wounds bleeding at their current position and coagulated beds, rigid bodies moving with their pose, and scalp and dura sheets following the soft deformation ([viewer contract](../desktop/src/viewer/docs/03-native-world-liquid-wounds-bodies-and-deforming.md#native-world-liquid-wounds-bodies-and-deforming-sheets-unit-d2)).

### Compare reach at the prepared start

In **Sandbox**, open a prepared field. Choose **Assisted** under
**Field and anatomy display**. On the selected hand, insert a tool
and leave it inactive. Open **Compare reach** below the hand cards.

1. Choose **Save direction** for B. Tilt the instrument with **Shift**
   and the arrow keys for A. **Replace B** updates the saved direction
   for this session. Reset discards it.
2. Choose **Pause & compare**, or **Compare** while paused. Both
   directions use the selected tool and its current aperture. Each is
   tested against the opening at the start, even after tissue changes.
3. Blue circles are reached by both. Amber triangles point up for A
   only or down for B only. Violet squares mean neither. A white ring
   marks a result that changes with vessel size. Slashed squares mean
   UNKNOWN. Drag to rotate, use the wheel to zoom and **Hide front** to
   expose deeper points. A direction seen end-on is labelled in words.
4. Choose a place to link the three source slices and read the first
   stiff stop, its distance and the first vessel change that flips the
   answer. **Next sensitive place** steps through changes.
   **Directions and model details** gives the variants and evidence.
   It flags a vessel label that disappears under shrinkage.
5. **Back to paused field** or **Escape** restores the prior cursor
   and microscope. Choose **Resume** when ready to operate again.

The [measurements and commands](rehearsal-performance/37-prepared-reach.md)
cover one rigid instrument with soft tissue taken to yield. A reachable
coordinate may lie under a layer of cortex or have no retained tumour
sample. Vessel coverage, tracts and functional effects are UNKNOWN.
The comparison does not predict removal, tissue motion or safety.

### Try two angles with the CUSA

On the original PTNT_9458 prepared exposure the right hand starts
with the CUSA. See the [two-window check](rehearsal-performance/36-surface-agreement.md)
for the results and recorded differences in aim.

1. **Find the place.** The upper-left corner of the exposed cortical
   strip under the folded dural edge is near RAS+ (−0.8, 20.4, 95.8)
   mm. The purple band is the model's vein estimate.
2. **Approach straight.** Point there and press **F**. The tool can
   stop short on the estimated vein. With **W** the card shows a tip
   stop about 5.5 mm from the landmark.
3. **Lean in.** Back out with **S**. Try **Shift+Right** for about
   2 seconds and **Shift+Up** for 1.3 seconds in the opening view.
   Orbit with **Shift+right-drag** until looking along the shaft.
   Align with the arrows and feed with **W**. A change of aim under
   half a millimetre can change whether the tip gets past the vein.
4. **Watch the shaft.** Near (17.4, 17.4, 89.3) the folded dura
   stopped the straight approach. In a turn toward the bone rim the
   shaft met folded scalp outside the field of view.
5. **How much room there is.** Leave a tool at rest, switched off, touching or clear of the surface, and press **Measure working space** on its card. The card then says the working space about the tip where it rests (which may be short of the place pointed at), for example *Working space at the tip 728 mm³, 184 mm³ without leaning on tissue · limited most by estimated vein*: the [volume of surgical freedom](rehearsal-performance/34-accessibility-demonstrated-physically-x2.md#working-space-at-the-place) about the shaft as it stands, first with only bone, dura, vessels and other instruments stopping it, then also without leaning into brain or tumour. Where nothing is met in any direction, the card says so in place of what limits it. It is measured only when asked. It is given up after 1.5 s or once a tool is used, and the card then says it was not measured, and why. The measure reads only the cells of tissue near each part of the tool (`RESECTIONLAB_REFERENCE_PATHS=working-space-whole-capsules` keeps the query of whole capsules, with the same answers).

After **Inspect cut** (I), any hand input or **I** again returns the view.

This walk-through shows what the reconstruction's geometry and the modelled contact allow. Vessels are rigid here and brain stiffness is ASSUMED. It says nothing about safety: tracts, function, small vessels and injury thresholds are UNKNOWN.

### Start a real-time practice episode from a saved late state

Next to **Practice from this verified state**, **Stepping law** chooses the physical stepping of the new episode. **Revision 1 · legacy reference law** is the default. Revision 2 advances passive physics (brain shift, tissue lattice, bleeding and fluids) on a fixed simulated-time clock at 20 Hz or 40 Hz and batches contact-free tool motion. The new episode records its declaration and shows the selected law in the practice panel. Both tools must be withdrawn when an episode starts from a verified state. [Surgical physics V2](surgical-physics-v2.md)

A late state of a long operation may lack a verified replay on this Mac. Opening it then replays every action, which took an hour or more for the CTRL_1277 operation. Launch the app with `RESSECTIONLAB_REQUIRE_WARM_OPEN=1` to stop at `CACHE_MISS` and use **Resume saved state for practice** in **Rehearse**. **Saved checkpoint stepping law** retains the models carried by the embedded engine state. An explicit revision 2 request can declare absent models and must agree with any recorded settings it names. The episode shows **Resumed from a saved state, not replay-verified** and permits new actions at its endpoint. Save the episode and reopen it to verify replay before seeking or undoing into its history.

A late package copied away from its `operative-source-surfaces.npz` would otherwise be drawn from 1 mm engine cells. The 3D view says so explicitly. Name the folder that holds the asset in `RESSECTIONLAB_SOURCE_SURFACE_DIRS` (separate several folders with `:`). An asset there is used only if it was built for the same case. For example:

```sh
RESSECTIONLAB_REQUIRE_WARM_OPEN=1 \
RESSECTIONLAB_SOURCE_SURFACE_DIRS="$PWD/testcases/outputs/engine-speed-20261130/baseline-images/source-asset-run8" \
desktop/node_modules/.bin/electron desktop --case "$PWD/testcases/outputs/surgical-realism-20261129/operation/run8/stage-5-controlled.ressectionlab"
```

With a revision-2 law chosen, **Sub-cell removal field (removalFieldV1)** declares the opt-in removal field for the scene's selective CUSA. The engine removes sub-samples within each 1 mm cell. The episode records a configuration action for each newly declared law, and the practice panel shows the resolution under the stepping law, for example **Removal field · 4×4×4 sub-samples per cell**. The bridge accepts the same option as `removalField: true` or an explicit declaration on `practice` and `resumeSavedState`. [Sub-cell removal field](cusa-contact-model.md#sub-cell-removal-field-removalfieldv1)

Hold controls, jogs and committed moves work as above. The measured response on this state is in [rehearsal performance](rehearsal-performance/02-real-head-field-tick-on.md#live-practice-on-a-late-real-head-state-november-30).

On a revision-2 episode, **Hold controls** also offers **Live simulation loop** (off by default). With it ticked, a held button no longer sends one request per 0.1 s step. The sidecar steps the engine itself, back to back, in 0.1 s quanta of simulated time (4 world ticks at 40 Hz). It keeps to real time and reports any lag. Each quantum is one ordinary recorded move or apply toward the held direction, so the episode saves and replays exactly as before. The view shows the newest state it can; states it skips are still recorded and appear in the timeline. Release stops the loop at the end of the current quantum, and the field then shows the final state. A refusal, a contact limit or an engine limit stops it as a held step would, with the same reason, as do eight simulated seconds. Any other request (save, seek, another case) stops the loop first and runs after it. How it works and what it measures: [live simulation loop](rehearsal-performance/03-live-step-fixed-cost.md#live-simulation-loop-november-30-later).

Select **Live manipulation** on an editable revision-2 endpoint, then **Take instrument** for the selected hand. Deactivate a latched tool before taking it. Drag directly in the operative field or use the manipulation pad. A primary drag or the arrow keys move the tip in the image plane. Right-drag pans the camera, and Shift with right-drag orbits it. Hold Shift with a primary drag to tilt the shaft, use W/S or the wheel to move along the shaft, and use Q/E to roll. **Pivot** or P anchors the requested shaft at a point 15 mm behind the accepted tip. With the pivot set, planar input steers about that point and roll is fixed.

Hold Space to apply the tool while moving or at the current tip. Each 0.1 simulated seconds the engine samples the latest request, checks one ordinary move or apply, and records the resulting action. The solid tool follows the accepted pose and the ghost shows the requested pose within 1.5 mm and 10°. A contact stop reports its reason and waits for a fresh gesture. Cutting dwell advances at the engine's feed rate while Space stays held. Releasing motion while holding Space or G clears the target at the engine's current pose. A completed inactive drag can use one checked move to deliver its last unsampled target. A quick second inactive drag can rebase on the displayed endpoint of the first move if the hand and camera still match and the endpoint appears within 750 ms of releasing the second drag. Escape, loss of focus or putting down the instrument discards pending input and stops after the sampled quantum. An inactive tool waiting at its target does not advance simulated time. The loop ends after five idle wall-clock seconds or 60 simulated seconds. Save and reopen the practice episode to replay its recorded actions.

With a grip-enabled Frazier, hold **G** for vacuum. **Tissue held** shows how many
source cells the instrument acquired. **Vacuum on · awaiting tissue contact**
means the instrument has suction but is holding no tissue. After releasing G,
you can press and hold a direction while the vacuum shuts off. Movement begins
from the accepted neutral pose if that direction key is still down.

In a revision-2 operative scene, release any hold and deactivate the selected hand, then choose **Withdraw tool** to request checked retraction along the current shaft. Saved-state resumes can use this action without an exterior placement in the visible episode history. The engine checks the sweep and verifies exterior clearance before marking the hand withdrawn for exchange. If a pose has been edited, **Withdraw to proposed pose** requests a checked straight path to that pose. The result shows why the engine stopped and where a partial withdrawal ended.

When an inactive move or withdrawal both contacts retained tissue and completes, the ordinary practice HUD can show **Tip contacted tissue**, **Shaft contacted tissue**, or both in one line. This reading comes from the accepted action's instrument-envelope check for the selected hand. The next action replaces it. Saved recordings and reopened checkpoints carry their original action history. Injury estimates and volumes are available in Teaching audit.

With a Frazier and a declared suction traction model, set a positive suction vacuum and hold **G** in the manipulation pad. This records an ordinary activation. Steer the tool while the vacuum is active. **Tissue held** reports the engine's acquired source cells when contact is established. Each proposed grip state must allow a checked stationary deactivation before the engine publishes it. Release G to record deactivation and clear the hold. Escape, losing focus, putting the instrument down, a stop or loss of live input also deactivate the same hand. Space remains the momentary apply control.

On a revision-2 practice episode with a resting tissue lattice, open **Pose, stroke and tool settings → Local tissue mechanics** before instrument placement. Set the proposed tip to the center of the intended tissue patch, select the number of source cells per hex edge, and choose **Use continuum at proposed tip**. Two cells per edge is the acquired-field control setting. Coarser elements combine the retained tissue inside each element. The recorded configure action selects revision 3 for a 6 mm half-width around that RAS position. After a world tick, the mechanics panel reports retained hex elements, modeled displacement and elastic energy. The patch uses assumed material parameters. [Hex tissue mechanics](surgical-physics-v2.md)

When the episode has a sub-cell removal field and its ledger shows zero removed volume, check **Transport cut boundaries with local tissue motion** before configuring the patch. This opts the recorded configure action into cut-boundary transport revision 1. The rehearsal state shows the revision once the engine accepts the declaration. Choose this at initial patch setup, before sub-cell cutting starts.

Operative scenes with suction traction revision 2 also offer **Limit Frazier tissue grip to supported cut walls**. Select it during the same setup to use the finite suction mouth and its assumed 0.25 mm capture range. With this option, tissue grip requires retained material at the bore and rim of an edited cut wall inside the patch. Guarded fluid suction is available elsewhere. [Frazier contact and acquisition](surgical-toolbox-api.md)

#### Integrated practice configuration

The practice start offers a **Practice configuration** choice beside the stepping law: *Current* (the default,
unchanged: stepping law, removal field and fluid law check boxes as before) or *Integrated*. Integrated resumes the
saved state under stepping revision 2 at 40 Hz only. The other models cannot be declared at resume: the bridge
refuses a saved state whose removal field differs (`SAVED_STATE_LAW_DIFFERS`) and the engine accepts setup only with
both instruments withdrawn and no held tissue (`WITHDRAW_BOTH_TOOLS_BEFORE_SETUP`).

After the resume, the **Integrated configuration** panel lists each model with its state (active, absent or
different) and where that state was read from: the engine state (including `declaredModelsV1` for embedded vessels and
the arachnoid membrane on a resumed state, and stepping revision 3 on the same 40 Hz world clock), or for newly
declared embedded vessels and the arachnoid membrane the accepted configure receipt. **Declare integrated
configuration** is enabled once both instruments are withdrawn. It sends one recorded configure action per model and
waits for each to be shown before sending the next. The order is:

1. Removal field revision 2: `cusaTipRevision: 3` (the open CUSA tube), `materialBoundary: "pia-clipped-v1"`,
   `suctionAcquisitionMaterial: "material-boundary-v1"`. The boundary law is one named setting
   (`removalField.materialBoundary` in `desktop/src/integrated-configuration.json`, the one file the desktop and
   the scripts read for every value of this set; the engine also has `pia-clipped-v3`, accepted
   only with tip revision 3). The engine may replace an uncarved revision 1 field. Any
   other existing field is refused with `REMOVAL_FIELD_ALREADY_CONFIGURED`.
2. Tissue mechanics revision 4 (Hex8): the declared patch centre of the state, half width 6 mm, 2 cells per element,
   with cut-boundary transport, Frazier contact, passive contact and shift membership (`shiftMembershipRevision: 1`,
   preserving existing shifted vessel memberships when the patch recentres) revisions 1, persistence revision 1 (tissue
   that leaves the moving box keeps its deformation and viscoelastic history) and tube contact revision 2 (a switched-off
   blunt instrument indents the cortex and stops at the contact limit instead of traversing it; see
   [surgical physics](surgical-physics-v2/02-tube-wall-indentation-tubecontactrevision-1-hex8.md#tube-wall-indentation-tubecontactrevision-1-hex8-revision-4)). The last two
   were added on December 13 (configuration digest `feeab3f6…`; the starts prepared before carry `50f924e2…`). The engine replaces revision 3 only
   at rest (`TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE`). The centre is the one the state already declares, else the
   case's cortical-contact landmark when the engine publishes it. It is never a tool pose. Without either the
   panel reports the patch centre as UNKNOWN and declares nothing from this item on.
3. CUSA passive contact revision 1.
4. Embedded vessel rods revision 1: the case's own uncut, unbreached vessel lumen paths that reach the patch (patch
   half width plus a 6 mm margin) with a rod span of at least two 0.5 mm nodes (the engine's
   `EMBEDDED_VESSELS_PATH_TOO_SHORT_IN_PATCH` rule), nearest first, at most 32. If no uncut lumen lies within that reach, the
   panel reports embedded vessels as not applicable at this site, with the nearest lumen distance, counts the
   item as done and goes on to the membrane. The work site is never moved to find a vessel.
5. Arachnoid membrane revision 1 at the patch centre, radius 6 mm.
6. Fluid law revision 4. If the state already declares a fluid law, the engine refuses with `FLUID_LAW_ALREADY_DECLARED`.

A refusal stops the sequence. The panel shows it as "Refused · *model* · *status: engine reason*. Later items were
not declared." The desktop never substitutes a lower revision. An item that the state already carries in a
different version is still sent, and the engine's answer is shown.

#### The same configuration in the scripts, on any case

The values above are also held in `desktop/src/integrated-configuration.json`. `scripts/integrated_rehearsal.py`
and `rehearse_host_glioma.py --declare-models sandbox` read that file, and the desktop imports it
(`practice-input.ts`). `--declare-models integrated` is unchanged and reproduces the
November 30 set (stepping 2 at 40 Hz, removal field revision 1, fluid law 2).

The scripts declare in two parts. The opening part (stepping, removal field revision 2, then fluid law 4 after the
patient position) is declared at the start. The patch part (Hex8 revision 4, inactive CUSA contact, embedded
vessels, membranes) is declared at a **declaration state**, found by rule and not by an action index: the first
state after the dural opening at which the scalp and dura are reflected and the bone is parked, both tools are
withdrawn with no holds, and the legacy lattice is at rest: every velocity exactly zero. A lattice that is at rest but
displaced (for example scalp sagging under the declared posture) is carried with
[`staticLatticeRevision: 1`](surgical-physics-v2/02-tube-wall-indentation-tubecontactrevision-1-hex8.md#staticlatticerevision-1-declaring-over-a-displaced-but-static-legacy-lattice-december-11),
which the rule adds to the tissue declaration only when the state needs it, so declarations and replays of states
that need no carrying are unchanged.
`integrated_rehearsal.setup_blockers` names what is missing; `integrated_rehearsal.py point OUT` reports the state.
A checkpoint with a tool inserted reaches its declaration state by withdrawing that tool along its slot's last
recorded withdrawal. On CTRL_1277 the rule selects recorded action 268 and gives the state id of the earlier
hard-coded path.

- **Patch centre** (`resectionlab.surgical_patch_centre`). The case's cortical-contact landmark; otherwise the cortex under the dural opening: from the
  centroid of the dura flap's source cells at rest, inward along the case's outward axis to the first brain-owned
  cell. It is never a tool pose. If neither rule applies the centre is UNKNOWN and the declaration is refused
  (`PATCH_CENTRE_UNKNOWN`). On CTRL_1686 the second rule lands 0.77 mm from the landmark.
- **Embedded vessels not applicable.** When no uncut lumen lies within the declared reach, the result carries a
  note with the nearest lumen distance and the sequence goes on to membranes. The work site is never moved to find
  a vessel.
- **Re-executing a recorded opening on a bound case.**
  `rehearse_host_glioma.py replay SOURCE --landmarks L --recorded PACKAGE --output DIR [--stepping-revision 2|3]` re-executes the recorded
  public actions under this set, declares the patch part at the first declaration state, stops at the CUSA
  stand-off before the first apply, and saves `cusa-standoff.ressectionlab` with `replay-summary.json`.
- **Binding pia rebinds the landmarks.** `build_operative_source_surfaces.py CASE --bind-pial-boundary ASSET
  --output DIR [--landmarks L]` writes `DIR/landmarks.json` for the bound case, refuses landmarks of another
  case, and keeps the source package's region mapping so the bound case opens directly.

Second case, December 11: the recorded opening of CTRL_1686 re-executes on its bound case with every recorded
status reproduced, the patch part is declared by the rule after recorded action 237 (centre: the cortical-contact
landmark; 456 scalp and galea cells carried by the static-lattice option; embedded vessels not applicable, nearest
lumen 23.3 mm against a 12 mm reach), and all 276 state ids of the stand-off package replay equal. The first
200-quantum session there is not evidence of manipulation: the CUSA started 7.1 mm from the centre of a patch of
6 mm half-width, so Hex8 ran no iterations, and it ran at 0.083 times real time (186 ms median, 331 ms p95 per
quantum) under `pia-clipped-v1`.

#### Opening by rule and an exposed field on other cases (December 12)

Opt-in preparation rules read the anatomy instead of case-specific numbers. Recorded operations are unchanged:
all 275 recorded CTRL_1277 state ids match a source replay.

- `scripts/plan_opening_by_rule.py CASE` ranks cortical rays toward the lesion, fits the local calvarial normal,
  sizes the flap from the projected lesion extent and ranks burr bearings that the real burr can occupy. It
  records margins, candidates, the selected geometry and the unknowns with their provenance.
- `scripts/host_rehearsal_actions.py` gains an opt-in operator path: the burr is checked against the port, the
  height window under the cutter's guard is measured along a smooth course, the swept flute must cover the seam,
  and shaft seating is previewed before the foot is seated. The engine's physical rules and authored cut
  permissions stay in force; only the input motions change.
- `surgical_patch_centre` gains the opt-in site rule `registered-pia-v1` (a trusted intersection with the
  registered pia inside the dural field). The landmark and source-column rules remain.
- `scripts/rehearse_host_glioma.py` adds `stand-off`, `probe-patch` and `replay --registered-site`.

**Prepared exposure.** `scripts/plan_opening_by_rule.py HOST OUT --prepared-exposure` starts the research scene
with scalp and dura reflected on two retaining stays and the calvarial flap parked on its three-point rest.
The engine checks the attachments, kerf occupancy, body and fixture clearances, and both parked hands. The
rule records a refused candidate before trying the next. This route needs no burr port or guarded cutter course.
Use `--candidate-rule OPENING-RULE.json` to keep a previously selected corridor on the same host and retry
smaller opening radii along that axis if needed. The rule tests supported dural folds with different hinge
orientations and bend lengths within each opening candidate. The nominal CUSA corridor must fit within the
dural footprint and clear the posed cranial layers, stays and bone rest. A fold that crosses that shaft
path is refused even when the source footprint contains the nominal column. Each candidate that clears the
shaft path is also tested on a disposable engine fork at the site-up posture and sandbox clock rate. The
idle world must reach declared rest or advance 120 simulated seconds without a refusal. A fold that overlaps
the settling anatomy is refused as `PREPARED_EXPOSURE_NOT_PASSIVELY_STABLE`, with the colliding material
pair when it can be recovered. The opening receipt records the fold attempts and the accepted settle.
The search tries the nominal reflection across the hinge options before increasing the angle within
the supported range and moving to the next opening radius.

The scene identity includes `surgical_properties.preparedExposureV1` in mode `supported-bodies` with
`assumed-research` provenance, the declared dural footprint and `openingActions: 0`. It starts at
`integrated_rehearsal.stage = prepared_exposure_assumed`. The kerf volume is reported as preparation, separately
from simulated removal and injury. In Rehearse, the exposure panel shows **Prepared exposure · assumed before
rehearsal · 0 opening actions**, the footprint, provenance and UNKNOWN layers.

Build source surfaces for that opening's working grid and bind the registered pia using its `landmarks.json`.
When fitted vessel centrelines qualify, `scripts/prepare_host_vessel_lumens.py` binds that source estimate before
pia binding. The shared declaration rule records whether any bound lumen can participate at the selected patch.
Then run `scripts/rehearse_host_glioma.py prepared-start SOURCE --landmarks LANDMARKS.json --output OUT
--declare-models sandbox`. While the prepared opening is at rest, it checks trusted registered-pia sites
in order from the nominal column. It declares the patch at the first site with CUSA shaft clearance through
the dural footprint and no estimated vessel or cranial obstruction in that path. Blocked candidates and
their reasons appear in the start receipt. The normal positioning action then loads the patch, and fluid law 4 follows the
positioning. The route admits an embedded rod only if a node other than its anchored endpoints can move in
the Hex8 box or in a box it can recenter to along the declared local work column. It applies the path cap
after checking that movable span. The receipt names excluded rods. Their bound lumen geometry remains
available for contact and guard queries. The route previews CUSA
alignment above the folded scalp, tests stand-off heights in the declared patch
column and reports clearance refusals there. The saved tool may stand above the local patch when a lower pose
is refused. The route saves `cusa-standoff.ressectionlab` before application.
The `prepared-start.json` receipt includes the configuration digest, the declarations read back from engine
state and a second passive check at the staged stand-off with the bound pia, patch and fluid law in force.
The check runs on a fork, so its idle time and actions are absent from the stand-off recording.
Pass `--stepping-revision 3` when preparing a start for the persistent live episode. The script records the
revision at the sandbox clock rate with both tools parked, exchanges the left cranial drill for withdrawn Frazier
suction (`frazier_suction`) so intradural practice starts with suction in the left hand and CUSA in the right, and
then stages the inserted CUSA.
The approach planners continue to apply their evidence requirements.

**Intact start (December 13).** `scripts/plan_opening_by_rule.py HOST OUT --intact-from-rule OPENING-RULE.json`
keeps a prepared rule's corridor, bone radius, dural margin and working grid, but builds the ordinary attached
scene: scalp, bone and dura in place, with the incision seam, pilot burr-hole port, kerf ring, hinges, dural seam and
fixation anchors authored by rule. Pilot bearings are ranked as in the burr route. The case is marked
`integrated_rehearsal.stage = intact_opening_planned`, with `label` (**Intact head · opening planned, not performed ·
0 opening actions**), `openingActions: 0` and `openingPlan` (`performed: false`, `assumed-research`, the rule and
its ranks). After the same surfaces, lumen and pia stages,
`scripts/rehearse_host_glioma.py intact-start SOURCE --landmarks L --output OUT` records the position and the
opening part of the sandbox set (stepping revision 3 at 40 Hz, removal field 2, fluid law 4). It parks both hands
with the scalpel on the right and the Raney clip applier on the left, and saves `intact-start.ressectionlab` with
`prepared-start.json` (`kind: intact`). The patch part waits for the declaration state after the dural opening. No
procedure policy or closure readiness is declared. The scalp has no vascular port and the host scene has no periosteal
attachments, because neither is supported by evidence; those tools have no effect there. The exposure declares
`accessFootprintRevision: 1`, so the closed-access depth footprint is centred on the planned craniotomy axis rather than
the dura's rest centre ([shared guards](shared-surgical-guards.md#closed-intracranial-access-and-its-footprint)).

Two optional inputs make a different start; without them the start is unchanged. `plan_opening_by_rule.py …
--intact-from-rule … --vein-estimate FILE` adds cortical veins one reader traced on the contrast scan
(`resectionlab.vein-estimate.v1`: stations with diameters, resolution, uncertainty, what was not traced). Each branch
is its own vessel region with provenance *estimated venous anatomy*. It lies directly under the modelled dura, crosses
it only where it meets the sinus, and never replaces bone, scalp or a vessel already there. The trace, the inward
shift at every station and the count of every displaced tissue are recorded in `corticalVeinEstimateV1`, and the
surface builder draws each branch bound to its own cells
([module](../src/resectionlab/surgical_vein_estimate.py), [test](../tests/test_vein_estimate.py)).

`--scalp-layers` (opt-in, with `--intact-from-rule`) leaves the scalp on the bone instead of emptying a one-cell plane
under the planned flap, and labels its two inner cells over the vault as assumed loose areolar tissue and pericranium.
One cell each is the grid's smallest thickness, not a measured one; the record is `scalpLayersV1`
([module](../src/resectionlab/surgical_scalp_layers.py), [test](../tests/test_scalp_layers.py)).

`--surface-revision 2 [--brain-surface FILE]` (opt-in, includes the scalp layers) corrects the other surfaces: the
assumed dura lies against the bone over the whole head and is drawn only where the engine holds it, no epidural plane is
stripped in advance, gaps in the skull estimate are repaired over the whole vault, the venous sinus gets a one-cell dural roof with its own
region where its label touched the bone (taken from the label, or from the bone where the lumen would not survive it), and with a `resectionlab.brain-surface-estimate.v1` file the brain rises to the edge one reader read
on the scan (gaps wider than its `maximumRaiseMm` stay open as sulci; brain is never lowered). The change is recorded as
`surfaceEstimateV1`. The guarded kerf course then has no plane to run in and is recorded as refused; freeing the dura
from the bone is part of the operation, and the native bone tools have not been checked against such a dura yet
([module](../src/resectionlab/surgical_brain_surface.py), [test](../tests/test_brain_surface.py)).

`--surface-revision 3` is revision 2 with three additions. The world holds brain only inside the registered pia, so the
pia now lies on the top face of the raised cells; under revision 2 about half of them held no tissue. It also goes over
labelled tumour that stands above the head model's pia, which ran underneath it. A sulcus of the source's own pia (over
1.5 mm under its cells before the raise, no tumour there) stays open. Stray
flecks of up to 30 cells of bone, scalp, dura or brain join the tissue round them. `surfaceEstimateV1.vesselTies`
declares which tissues a vessel is assumed to be attached to; the engine does not use it yet. Contact differs from
revision 2, so actions recorded on one start do not replay on the other. In both revisions the sheet builder takes
inside and outside of the skull from the tissue's declared role and refuses a role it does not know
([test](../tests/test_surgical_source_surfaces.py)).

`--surface-revision 4` replaces how revision 3 lifts the pia, which copied the 1 mm cell steps into it and left loose
slivers of cortex. The brain may now be raised by at most three cells more than its neighbour, sulci apart, and the pia
is extracted as one closed surface round the head model's brain, the raised cells and the tumour. Free cells under that
pia become cortex, a model estimate recorded as `surfaceEstimateV1.cortexUnderPia` and not a reading of the scan. This
needs the sheets twice: build them, run `python -m resectionlab.surgical_brain_surface CASE SHEETS OUT --landmarks FILE`,
then build them again for the filled case before binding the pia. The pia is kept out of the dura over it. Where a loose
vessel or tumour label lies on the bone of the vault, the innermost bone cell becomes assumed dura (`duraClosed` in the
declaration); whether a vein really passes the dura there is unknown. For drawing only, a hole in the drawn dura is closed
where dura cells lie beneath all of it, and the skin, both skull tables and the
dura are held to 0.1 mm of a smooth face through their cells, not 0.5; the dura is fitted to the whole space inside the
skull, so that it covers the sinus; and a declared vein is drawn along a smoothed line. A smooth sheet still leaves the
steps of the 1 mm cells, about half a millimetre either way
([sheet tests](../tests/test_surgical_source_surfaces.py), [brain tests](../tests/test_brain_surface.py)).
`rehearse_host_glioma.py intact-start … --position-declaration FILE` records a declared patient position instead of
turning the planned craniotomy uppermost.

`openingPlan` also publishes what a free hand aims each opening tool at, in RAS millimetres, read from the authored
cells (`targetsSchema: resectionlab.opening-targets.v1`). The receipt carries the same plan with `patientId` and
`startFile`. The keys are:

- `incisionLine`: the surface polyline over the scalp seam, from the hinge. Each vertex has a `thicknessMm` and a
  `tipDepthMm`, with `axisRas`, `corridorHalfWidthMm` and `depthRangeMm` for the whole line.
- `burrPorts`: the centre, axis, radius, depth and burr radius of each port.
- `kerfCourse`: the ring with its depth, and `guardedPathRasMm`, the guarded cutter's planned course.
- `duralSeam`: the polyline over the dural seam.
- `flapGrip`, `duraGrip` and `boneGrip`. The sheet grips give the point, the hinge, the grip path every 5 degrees to
  the reflected angle, and the retaining-stay point (`stayTool: raney_clip_applier`). `boneGrip` gives the rest and
  park centres.

The scalpel's incision law divides a seam edge only where the blade plane crosses it within the blade's capsule. A tip
must therefore stay within 0.5 mm of the line (the 1 mm grid), with the flat along it and the shaft along the axis.
Below the scalp the blade meets bone. A blade turned across the line divides nothing, which is why a tip held with the
parked roll found *No compatible structure* on much of the line. A blade turning at depth sweeps 84 sin(angle/4) mm
round its point and meets bone, so it should turn while shallow. This acceptance is the law at the grid's resolution
and was not widened by authoring. Aiming the blade from `incisionLine` is the desktop's part.

**Aiming from the controls in Assisted** (`desktop/src/sandbox-line.ts`). The planned line and progress appear only in the labelled display.
- **F** with the pointer on the field asks for the pointed surface. With the pointer off the field, a scalpel can approach the start of the planned incision, a drill the burr port, a craniotome the kerf course and dural scissors the seam. The engine checks the approach. Forceps and flap holders have no automatic grip target.
- **Native Sandbox.** The operator chooses the stroke and roll even when the scalpel touches the planned incision.
  The arrow keys and W/S send held velocities. The plan leaves dragging, the wheel and Q/E unchanged.
  The card can still report proximity to the line.
- **On the line** (Python-engine sessions only). While the scalpel's tip is within 4 mm of the line (measured across the axis) and no more than 8 mm above the skin, steering follows the
  line: a drag or the arrow keys move the tip along it (the request is projected onto the line, so it stays inside the ±0.5 mm corridor and a drag across the
  line does not slide it), W/S or the wheel set the depth along the axis (the hand's own depth: a drag across a tilted image plane does not change it) up to
  the published tip depth at that point and never beyond `depthRangeMm`, and the blade's flat turns to the local tangent (at 8°/s) while the tip is at least
  0.3 mm shallower than the tip depth. Moving along the line the depth is held 0.3 mm shallower than the tip depth, as the engine test's stroke does; standing
  still W reaches the full tip depth. **Hold Space while moving to cut.** **S out beyond 8 mm above the skin, or hold Alt (Option), returns to free steering.**
  Pivot and tilt are ignored on the line.
- **The card** of the selected scalpel shows *On the planned incision · 53 of 172 mm cut* (or *Planned incision · …* off the line): the length is the engine's
  cut-edge share of the line's 172 mm. The 3D scalp does not yet change as it is cut, because the episode view keeps the start field for exposure bodies
  (`episodeDisplay.stale`); that is an engine-stream gap, not a desktop one.
- **Measured** (hidden app, trusted input; `testcases/outputs/sandbox-20261213/b8/`): pointer on the line, F, W to about 4 mm, Space held with the arrow keys
  following the line 59 mm: 395–397 of 1,286 edges cut (about a third of the line) in 15 s simulated, tip 0.0–0.3 mm from the line, flat within 11° of the
  tangent. Reset returns the count to 0.

What each opening tool does with free hands from these targets (EpisodeLoop goals only) is pinned in
`tests/test_sandbox_intact_start.py`.

**The flap's hinge by rule (December 14).** A sheet folds about its hinge's deep face, so a flap whose far rim lies
below its hinge swings the rim into the retained scalp across the incision in the first degrees. On PTNT_9458 the
default hinge (toward the working frame's +j) was on the high side: the rim lay 9 to 18 mm below it and the fold was
refused at 1.9 degrees. `plan_opening_by_rule.py --intact-from-rule` now ranks the four grid bearings of the scalp hinge
(`scalp-hinge-low-side-v1`: the hinge's skin height minus the far rim's lowest, from the host) and keeps the first whose
whole fold, attached to the 100 degree stay angle, `surgical_operative_exposure.fold_sweep_refusal` admits (the
carry's own sample test, no tolerance). It chose 270 degrees, the low side (rim 5.5 mm above the hinge). The bone flap,
the craniotomy and its radii are unchanged. `openingPlan.scalpFlap` records the rule, the rank and each candidate. On
the low side the flap's deep face steps down the slope, so the intact opening's subgaleal plane follows it there
(`subgaleal_plane(deep_face=True)`; 104 riser faces would otherwise have been seams inside the outline). The grips
publish `stayAxisRas`, the stay approach turned from the reflected face toward the inward axis until the tool is placed
from outside the field. The same rule ranks the dural hinges (`openingPlan.duralFlap`); none is admitted: source vein
cells (and four tumour-rim cells) lie directly on the dural flap's outer face on 95 of its 431 columns, so any fold
lifts it into them.

**Free operation on the intact start (December 14).** The intact start declares `exposureGateRevision: 1` (the
exposure's procedural gates lifted, its physical ones kept; see [shared guards](shared-surgical-guards.md#procedural-gates-lifted-exposuregaterevision-1))
and, with it, the tissue patch at the registered-pia centre, so nothing waits for a dural opening or a declaration
step. With free strokes (EpisodeLoop goals, `tests/test_sandbox_intact_start.py`): a 12 mm stroke of the tester's
choosing outside the flap cuts 20 scalp edges by the blade law; tracing the marked incision cuts all 1,303 seam edges
(197 s simulated); the flap reflects to 100 degrees and rests there without a stay; the drill opens a hole where the
tester chooses (on the kerf ring opposite the published port, widened as the port is); the guarded craniotome enters it
and cuts 466 of the 848 kerf edges, then stops where its shaft, held along the planned axis, meets the flap's own bone
on the slope (`SHAFT_COLLISION`). The flap stays attached by the uncut kerf, so the dura and cortex stay under bone.
Off the authored outline the blade and the burr change the tissue but no authored body: a flap of the user's own
shape is not modelled. The patch part is declared at the declaration state
(`integrated_rehearsal.setup_blockers` empty): the desktop ends the episode, steps the configure actions of
`integratedNextAction`, and starts a new episode.

In Rehearse, **Surgeon / Microscope** and **Frame operative opening** use the prepared dural footprint and
the exterior normal for focus and angle. The microscope focuses the declared working column and looks through
the footprint from the open side of the flap. With a tool inserted, it angles the view so the shaft enters from
the side. **External scalp overview** fits the registered whole-head skin and both grids to the 3D pane.
The hidden `verify-live-practice.cjs --episode` verifier can start at an uncut stand-off. It approaches the
declared work site before the first cutting gesture. Use `--stills` for the three settled views and
`--save-reopen` to check workspace save, reopen and one further live withdrawal gesture. A warm-cache miss
uses the app's saved checkpoint resume control and records that admission separately.

Simulated opening results:

| Case | Lesion evidence | Stage reached | Not done |
| --- | --- | --- | --- |
| CTRL_1277 | generated target on a healthy host | recorded operation, ids unchanged | |
| CTRL_1686 | generated target on a healthy host | exposed-field stand-off saved, reusing the recorded opening and patch centre. Its first 276 actions match the verified prefix. A separate stock-dissector run loads the patch (0.402 mN of Hex8 contact force) | replay of the four new actions; cold and warm reopen |
| PTNT_4509 | model estimate on FLAIR, unreviewed | stopped during the kerf: `OPERATIVE_BONE_OUTSIDE_AUTHORED_CUT`. The revised course passes the geometry preflight | open dura, exposed field |
| PAT05 | supplied annotation (`observed`) on T1 | stopped during the kerf: `SHAFT_COLLISION`. The revised course passes the geometry preflight | open dura, exposed field |

Neither acquired-lesion case has an exposed field, so the two-anatomy session gate has only the two healthy
hosts to draw on. Tracts, angiography and function are UNKNOWN on both acquired cases; the access planners
still refuse without a tract estimate, and that admission was left unchanged. A two-approach comparison on an
acquired case needs two admitted corridors, two verified exposed starts under matched declarations, declared
perturbations of the lesion boundary and registration, and paired-seed replays; none of these exists yet.


#### Preparation from a native study

The local desktop bridge's **Prepare for rehearsal** operation uses the opened
study's structural scan, its full-head tissue labels and a lesion mask.
It can use a registered vessel mask from angiography and an optional model
score volume. [Required roles and optional evidence](patient-anatomy-workbench.md#prepare-a-patient-study)
When several lesions are available, select the intended lesion. Without a
full-head reconstruction that includes scalp and skull, preparation stops.
A defaced scan can still be inspected in Anatomy.

In **Plan**, choose a rehearsal corridor. The 3D reconstruction shows its
entry, working axis and planned bone window. Compare depth to the lesion
centre, straight reach by axis projection, proximity to the nearest
modeled vessel voxel and both window sizes. Prepared corridors report
measurements from the saved opening, footprint and working site, with
the proposal and the validation reasons alongside. **How reach is estimated**
explains the axis projection and the research runner's sampled CUSA reach
with clearance along paths through the prepared dural window. Choose **Prepare for
rehearsal** for the selection or **Prepare both** to try each corridor and
retain any prepared starts. If moved tissue still blocks a corridor, Plan
shows the refusal and leaves the other corridor available.
Preparation sizes the bone window from the projected lesion extent and
the rule's margin. It extends the scalp incision and hinge from that window
to clear the working cone, folds the dura back from the aperture, and parks
the bone laterally on its support. Each accepted exposure passes the modeled
clearance and passive stability checks. If the extended fold cannot settle
or blocks the working path, preparation tries a more compact reflection at
the same bone and dural window. If the lesion-sized window fails, Plan can
offer the smaller window from the proposal after the same checks.
**Smaller prepared window** gives both sizes and the validation reasons.
If neither window passes, Plan retains the refusal for that corridor.
If the instrument has no clear, registered cortical site near the entry axis,
preparation searches the remaining dural footprint with the same clearance checks.
It looks for shaft room around the approach and a cortical surface the flat
CUSA tip can meet squarely. New starts check the shaft and handpiece through
to the cortex, then try the inactive insertion on a copy of the engine state.
If access fails, **View only** keeps both hands withdrawn. You can inspect
the anatomy and the proposed axis or choose another corridor. Older saves
keep their recorded tool poses. Prepare again in Plan to run the new check.
Plan estimates the visible cortex from the cortical area projected through
the opening. It estimates shaft room around the working axis by checking
increasing angles in twelve bearings against the aperture and represented
obstacles. **Limited working field** marks a guarded start below 100 mm² of
visible cortex or 6° of clear shaft tilt per bearing. A decrease in straight
reach tells you how much of the modeled lesion lies outside straight paths
through the prepared window.
Open **Rehearse** to continue from the prepared field with its saved
instrument settings. The microscope frames the working point and sizes its
field from the dural opening. Take the CUSA to begin using the field. The opening
stays labeled as assumed and the saved start identifies its replay status
until it is verified. **Exposure tissue removed** names any prepared flap
with missing source cells in the committed state. A change to the scalp
alone gives no evidence of cutting cortex.
Use **Save** from Rehearse to write the current field to a workspace file.
The status bar confirms the save. Reopen to return to **Prepared field**
with the saved microscope view. The workspace references the exact surface
asset in the study cache by digest. If the saved surfaces are missing, the
operative pane offers **Rebuild surfaces from study** and checks the rebuilt
asset against that digest before showing it.

The [hidden native workspace verifier](../desktop/electron/verify-native-operative-preview.cjs)
supports `rehearsal-plan --walkthrough --size 1440x900` and the compact
`1050x720` size. It exercises the Case library, Plan, preparation and
the first CUSA cut with the production controls. Use `--expect-refusal`
for a defaced study. Use `--corridor-b` to exercise the other corridor and
`--capture-preparation-progress` for a still during preparation.
`--check-preparation-cancellation` checks that cancellation leaves completed
stages available when preparation resumes. The verifier can save the field
with `--save-rehearsal` and open that save
in a fresh process with `--reopen-rehearsal REPORT.json`. The fresh process
waits for a GPU fence on the settled saved state, checks the camera and
field, compares the operative pane pixels, and makes another cut. A renderer
error, a missing fence or new exposure-body loss fails the walkthrough.
The cut receipt separates exposure sources from subcell removal. Material
identity still needs separate verification. Use `--expect-view-only` to
check that an obstructed field opens with both hands withdrawn and no
manipulation controls, or `--untimed --inspect-scans` to include the Scans
view of the reconstructed study. With `--untimed --save-rehearsal --uncover-cut`,
the operator releases Apply and steers the inactive tip back at least 4 mm
before saving. Inspect the same uncovered site after reopening, then continue
from the saved pose. The verifier records stills on the verified data drive and records
stage timings during timed runs.

Plan shows the state and elapsed time for each stage as it prepares
registered anatomy, checks an assumed exposure, builds the working surfaces,
fits vessel boundaries, connects the cortical surface and positions the
instruments. **Cancel preparation** retains completed stages. **Resume
preparation** reuses their outputs when study inputs match. Plan explains
when brain-region reconstruction failed and can continue with the full-head
reconstruction. Missing region labels remain unknown. The workspace cache holds
the derived rehearsal and its evidence.
It uses the recorded acquisition modality to keep angiography estimates
separate from vessels inferred from the structural scan. A model estimate stays labeled as
an estimate even when it has been reviewed. The exposure is assumed before
rehearsal, and vascular completeness, absent tracts and absent functional
mapping are unknown.

#### Preparing an acquired case as a host study

`scripts/build_host_from_head_model.py SPEC.json OUT` (`resectionlab.host_conversion`) builds the host study the
host rehearsal reads from a T1-like image, a SuperSynth label volume in the same frame and the case's own source
layers (file, kind, label, provenance and an optional rigid source-to-host matrix). It follows the EDEN2020 host
rule: every SuperSynth code becomes a `head_<code>` layer labelled as a T1 model estimate, with scalp, skull and the
cortex/white split. Source layers keep their own label and provenance: a lesion outlined by a model is labelled a
model estimate in the layer, the host declaration and the landmarks; a supplied annotation takes the same path as
`observed`. A lesion replaces the brain tissue it covers in the active masks and the healthy memberships keep that
tissue; a supplied CT `skull` layer replaces T1 bone estimates in the active masks and clears the MRI-bone-only
warning, and `modality` may be declared when the structural reference is not T1. A layer no rule covers is
refused by name (`HOST_CONVERSION_UNCLASSIFIED_LAYER`). Missing tracts,
angiography and functional mapping are listed in the case's `unknowns` and `missing_anatomy` and never filled in:
UNKNOWN, not zero risk.

For an unreviewed categorical vesselFM mask, set `selection` to `eden2020-intracranial-v1` on the vessel source
layer. The protected host layer then follows the EDEN2020 CTRL rule and retains registered positives within
2 mm of the head model's estimated brain and CSF. The conversion receipt counts retained and excluded voxels.
The original mask and probability map remain source evidence. Vascular completeness stays unknown.

The converter writes `host-sources.json` (forwarding `vesselProbability` and `tract` streamline paths when present),
which `build_operative_source_surfaces.py CASE --sources host-sources.json`
--output DIR` reads, so the source-surface build does not depend on a drive layout. Run order: the converter,
`build_host_glioma_rehearsal.py`, the source surfaces, `--bind-pial-boundary`, then
`rehearse_host_glioma.py run … --direct --declare-models sandbox`. Restricted cases stay under `testcases/`.

Status on an acquired lesion, December 11 (a restricted EDEN2020 patient, lesion a model estimate, 54.8 cm³, no
tracts): preparation to a bound scene takes under three minutes. The opening stops at the bone-pilot checkpoint
(106 actions, ids replay equal, warm reopen 4.0 s): the kerf course uses a fixed 23.2 mm radius that has no
footplate height on this skull, and with the axis tilted by 3° the guarded foot's seating is refused with
`SHAFT_COLLISION`. The access planner refuses the case without tract evidence
(`ACCESS_PLANNING_MISSING_TRACT_ESTIMATE_MEMBERSHIP`). No exposed field exists on this case yet.

### Rehearse the generated convexity glioma

Open the guided start workspace in the desktop app and choose **Rehearse**. Instrument cues identify the hand, tool and purpose. **Preview maneuver** displays the proposed action without advancing the episode. Select **Dismiss preview**, then **Perform maneuver** to commit it. An unedited cue uses the original recorded action. A resection assessment records the decision at the current instant, so it has no duration or tip controls.

Under **Maneuver settings** you can edit a timed action's duration and final tool-tip position in RAS millimeters. The manual pose, jaw, power and path controls are also available. A different resulting state leaves the remaining practice under manual control. The complete saved episode supports ordinary observed playback, pause and seek.

**Operative exposure** shows which layer is held, reflected, parked or closed, the severed edge count and placed or retrieved materials. Select a grip or closure landmark to copy its RAS position into the proposed tool pose. A bone flap travels with the holder, rests on three declared external supports and returns to its seat for fixation. Stay removal, pad retrieval and tissue approximation are explicit actions. Cortical probing records the available functional evidence. The generated case has no physiological mapping observations.

To generate the source volume, run the public-action policy, verify the cold replay, build the guided start and record the desktop presentation, run this from the checkout using the project Python environment, the installed desktop dependencies, FFmpeg and Node 24.

```sh
.venv/bin/python scripts/build_glioma_walkthrough.py testcases/outputs/glioma-walkthrough-reproduction
```

Choose an empty output directory. Shafrir's mounted external QC directory is accessible under `testcases/outputs/glioma-operative-walkthrough-20261121/`. The command creates the guided start, the complete portable episode and `recording/operative-walkthrough.mp4`. Beside the completed case, `complete.json` holds the submitted actions and outcomes, `complete.states.jsonl.gz` contains the full physical state at every accepted boundary including the intact start, and `complete.replay.json` records the uncached verification and their identities. Add `--episode-only` for the executable case and its replay checks. The acquired comparison footage is cataloged on the private drive. [Local evidence locations](local-storage-ledger.md)

The clone includes the 427 public inputs and the edited camera plan. A fresh build assigns its own practice ID and checks every physical state before applying those camera positions. To film the supplied episode directly, keep its companion `complete.json` beside the case and run the command below. The exporter selects the published optics for the matching history. You can also pass a case-bound `--shot-plan` to use your own camera positions and timing.

```sh
qc=testcases/outputs/glioma-operative-walkthrough-20261121
.venv/bin/python scripts/build_glioma_walkthrough.py "$qc/new-export" \
  --record-episode "$qc/episode/complete.ressectionlab"
```

To change the scripted operator's decisions, generate a source with `scripts/generated_glioma_walkthrough_case.py` and run `scripts/rehearse_glioma_walkthrough.py run` with its source file, `--landmarks` and an empty `--output` directory. The editable policy uses native tool exchanges, contact previews, movements, applications and withdrawals.

### Watch a recorded engine procedure

In **Plan**, select the target and approach. In **Rehearse**, choose **Open recorded engine episode** and select the saved environment. The app checks the patient, study revision, target, source masks, reference pixels, instruments and recorded branch. When the recording identifies a native approach, its entry, target, radius and measurement identity must match the selected plan. An older recording can establish the patient and target without establishing an approach match.

The intact reference shows the patient and the approach carried by the recording. The operative viewer shows the engine's tool poses and tissue state. **Operated anatomy** sections the working grid through the effect. Residual target, removed space and mapped protected structures have separate colors. Use the grid and slice controls to inspect a specific location, or **Follow effect** to follow the removal. The section marks the recorded tool tip when it intersects the plane. Volume readouts cover the whole modeled target.

Play, pause, step or seek to an observation. The 3D field, section and quantities follow that observation on the same branch. In the procedure, **Save** writes the engine environment and playback position. In the native study, **Save** retains the plan and source view. Returning to Plan restores the native study. Opening a saved procedure on its own uses its embedded source grid for the intact reference.

For an acquired imaging example with instrument motion and measured tissue
changes, start with [IXI077](#replay-the-ixi077-t1-and-mra-case). Its recorded
episode starts after exposure and uses a synthetic target. For two recorded
approaches to the same supplied tumor, use the [UCSF fixed-target comparison](#compare-two-recorded-procedures-on-one-target).

**Export observed replay** saves a captioned MP4. It waits for the tool and surface state and the corresponding operated section, then captures the joined view. The recording uses engine observation times and holds the endpoint for one second. Export restores the prior cursor. FFmpeg with H.264 and subtitle support is required.

Choose **Source edges** or **Conditioned edges** in the operative legend to
compare display surfaces at the same camera and engine state. Inspect a legend
entry or double-click a surface for its layer and linked source coordinates.
An entry's swatch is the colour its surface is drawn in; the smaller **slices**
swatch is the label's colour on the MRI slices.
**Cut face colours, by model label** names the colours a cut leaves (white matter,
grey matter, tumour rim or core, vessel, as the case has them), with *estimated*
on an estimated tumour label or vessel. A colour is the head model's label of the
tissue at that face. It does not say what was removed or whether tumour remains.
On the historical UCSF preparation the violet source label is supplied contrast
enhancement. Magenta on the MRI slices identifies the experimental vesselFM
estimate. The microscope shows that estimate in muted rose with a separate
slice swatch. Its positive signal does not measure vascular clearance.
[VesselFM's published scope](https://github.com/bwittmann/vesselFM).

To inspect the current proposal in the engine, choose **Open instrument
environment** from the preview and **Inspect approach in engine**. The derivative
records the approach, target, source revision and physical geometry. A full
procedure requires reviewed entry, operative compartment, brainstem, cerebellum,
coverage and swept instrument workspace evidence. A selected path by itself
authorizes zero actions. [Acquired case and measured results](current-status/04-interactive-operative-practice.md#acquired-scan-to-procedure-demonstration).

The operative field reports its display spacing above the 3D view. On the
MNI BITE 09 study the field uses a 0.3125 mm grid. The renderer smooths the
tissue surfaces and samples the acquired scan to shade them, including cut
faces. The inspection plane sections the vessels along with the surrounding
tissues. In the exposed-skull field, superficial vascular estimates above a
supported outer bone surface are hidden with the scalp. **Field evidence**
reports that count and identifies the scan supplying the tissue contrast.
The full vascular estimates are available in **Anatomy**. Original scan
spacing and supplied contours are available in **Scans**.

Use **Show target** in Plan to reveal the selected annotation and center the
linked slices at the editable endpoint. In a deep geometric rehearsal, choose
**Inspection cutaway** to open the longitudinal section. The grayscale plane
comes from the matching acquisition. Choose **Operative microscope** to return
to the opening. The BITE-09 example uses the supplied tumor contour and
MRI-derived tissue estimates.

### Compare two recorded procedures on one target

Open the native study and select its target in **Plan**. In **Rehearse**,
choose **Compare two recordings** and select both procedural files in the
same file chooser. The app independently checks each saved route, replays
both action histories, and compares endpoints on the same patient revision,
engine scene, initial state, physics and instrument catalog. When a bound
reference scan is available, **Along A** and **Along B** change the plane in
both endpoint images together. Cyan traces the original target. Amber marks
removed source cells intersected by that plane. The table
reports the whole original annotation remaining, tissue assigned to the
target and removed, other mapped tissue removal, elapsed time and
withdrawal. An unavailable material appears as **Unmeasured**. Close the
table and select **Review comparison** to inspect it again.

To watch one arm, select its own approach in **Plan**, then choose **Open
recorded engine episode** in **Rehearse**. Choose **Inspect result in 3D**
from the operated section to rotate the amber cast of the empty cavity
and the cyan surface of the remaining owned tumor. Choose **Cavity** or
**Residual** to isolate and fit that surface. **Both** shows their relative
positions. The residual is opaque, and the portion of the cast behind it
appears in muted amber. Mesh conditioning affects the display. The cell
ledger supplies the measurements. **Return to operative field** restores
the microscope. In a bound recording, **Inspect recorded corridor** sections
the working field along the recorded approach. **View down approach** returns
to an exterior view. **Save**
retains the current frame, result mode and orbit. The adjacent full-target
readout includes original annotation cells assigned to overlapping labels.

On UCSF-PDGM-0004, the study's supplied enhancing contour was frozen
before searching for approaches. To reproduce both arms, run the following
from the checkout with the local fixtures listed in the storage ledger.
The first command creates a new directory and writes the protocol.

```sh
output=testcases/outputs/ucsf-fixed-target-repeat
.venv/bin/python scripts/compare_patient_cusa_routes.py plan "$output"
.venv/bin/python scripts/compare_patient_cusa_routes.py execute "$output"
.venv/bin/python scripts/compare_patient_cusa_routes.py bind "$output"
```

For a different study, `scripts/bind_native_engine_recording.py --help`
lists the inputs to bind a recorded environment to a measured native
approach. The application supports exact source grids and its verified
resampled research derivative. The binder checks physical results through
cold replay, including effective tool radius and direction, initial state,
time, tissue membership and residual. Generator attribution comes from
the producer and includes a source digest and, for RL, a checkpoint digest.
The current route contract covers straight treatment strokes and preceding
opening actions. [Procedure results](current-status/04-interactive-operative-practice.md#fixed-target-procedure-comparison).

### Replay the IXI077 T1 and MRA case

Open `selected-approach.rsworkspace` for the intact study. Its Plan view
identifies the simulated target and the recorded 30 mm post-exposure
approach. In Rehearse open `recorded-engine.ressectionlab` to see the
intact patient alongside the working field. For an immediate inspection of
the final cavity, open the procedure file directly and step back to see
earlier observations. The local testing guide indexes the saved files,
walkthrough and matched captures. [Research data locations](local-storage-ledger.md).

To reproduce from the verified original IXI077 archives on the optional
research drive, build the desktop app and choose a fresh output directory.
The preparation checks the input files, saved execution report and engine
endpoint. The following commands run the application in hidden windows.

```sh
pnpm --dir desktop build
run=$(mktemp -d "$PWD/testcases/outputs/ixi077-replay-XXXXXX")
.venv/bin/python scripts/prepare_ixi077_study_replay.py \
  --data-root "/Volumes/shafrir/old coding projects/RessectionLabData" --output "$run/source"
verify="$PWD/desktop/electron/verify-integrated-engine-replay.cjs"
native="$run/source/native/patient-anatomy.json"
episode="$run/source/replay.ressectionlab"
for phase in warm --cold-plan --cold-midpoint --cold --full-movie; do
  if [ "$phase" = warm ]; then
    desktop/node_modules/.bin/electron "$verify" "$native" "$episode" "$run/result" synthetic_target_observation
  else
    desktop/node_modules/.bin/electron "$verify" "$native" "$episode" "$run/result" synthetic_target_observation "$phase"
  fi
done
```

The full movie pass reopens the portable plan, attaches the recording,
captures the observations through **Export observed replay** and checks the
restored endpoint. `observed-engine-replay.mp4` follows simulation time.
`patient-engine-continuous.mp4` adds the planning views, accelerates
playback fourfold and holds the final inspection. The shorter sampled
verification movie identifies its individual observations.

In studies with a cortical mesh and matching source map, switching the
slice panel to an aligned CT keeps the MRI-derived cortex registered to the
patient and textured by its own MRI. The scan label identifies the active
slices. A transform accepted only for overlay inspection retains that
qualification in the anatomy view and in planning. Unknown vascular
clearance remains visible on the IXI077 route.

### Reproduce the acquired replay and generated comparison

Run from the repository root on the configured Mac with the Python environment,
desktop dependencies and FFmpeg installed. The local test guide locates the
UCSF source and original episode. The output link below resolves to the verified
personal HDD. The commands create a new run and a disposable APFS clone of the
source. Both Electron entry points use hidden windows.

```sh
set -e
pnpm --dir desktop build
evidence="$PWD/testcases/outputs/scan-to-engine-20261118"
test -f "$evidence/README.md"
run=$(mktemp -d "$evidence/reproduce-XXXXXX")
scratch=$(mktemp -d "$PWD/testcases/outputs/scan-to-engine-input-XXXXXX")
cp -cR testcases/environments/native/UCSF-PDGM-0004 "$scratch/native"
native="$scratch/native/patient-anatomy.json"
episode="$PWD/testcases/matched-exposure-v1/desktop-reopen-01/strategies-saved.ressectionlab"
electron="$PWD/desktop/node_modules/.bin/electron"
plan=desktop/electron/verify-native-operative-preview.cjs
replay=desktop/electron/verify-study-engine-replay.cjs
"$electron" "$plan" "$native" "$run/plan" preview --distinct --inspect-shortest --export "$run/selected.rsworkspace"
"$electron" "$plan" "$native" "$run/inspect" reopen --open-archive "$run/selected.rsworkspace" --engine-inspection
"$electron" "$replay" "$native" "$episode" "$run/recording" enhancing_target
"$electron" "$replay" "$native" "$episode" "$run/recording" enhancing_target --cold
"$electron" "$replay" "$native" "$episode" "$run/recording" enhancing_target --cold-midpoint
.venv/bin/python scripts/demonstrate_approach_procedure.py --output "$scratch/generated-approaches"
cp -R "$scratch/generated-approaches" "$run/generated-approaches"
.venv/bin/python scripts/compare_observed_skill_policies.py "$run/generated-search-and-rl"
```

To repeat the comparison on the four-channel revision saved after inference,
open its portable source in the same harness. The manifest supplies the
expected revision for the verifier. The app opens the full archive through
its normal study chooser.

```sh
bundle="$scratch/brats.rsworkspace"
qc="/Volumes/shafrir/old coding projects/RessectionLabData/qc"
ln -s "$qc/brats-native-0004-20261118/UCSF-PDGM-0004-BraTS-compartments.rsworkspace" "$bundle"
unzip -p "$bundle" patient-anatomy.json > "$scratch/brats-manifest.json"
"$electron" "$plan" "$scratch/brats-manifest.json" "$run/four-channel" preview --open-archive "$bundle" --distinct --inspect-shortest --export "$run/four-channel.rsworkspace"
"$electron" "$plan" "$scratch/brats-manifest.json" "$run/four-channel-inspection" reopen --open-archive "$run/four-channel.rsworkspace" --engine-inspection
```

The plan check saves the shortest of three measured windows. The recording
check opens the historical preparation through **Rehearse**, captures every
accepted boundary, verifies the visible tools and cumulative ledger, and writes
`engine-preparation.mp4`. The two fresh processes restore the endpoint and the
midpoint. The generated comparison reads the frozen seed-17 checkpoint under
`testcases/overnight-sequential-v1/benchmark-task-v2`. After checking the
outputs, discard the disposable input clone. The saved study contains the scan
arrays and planning selections. [Case results and qualification](current-status/04-interactive-operative-practice.md#acquired-scan-to-procedure-demonstration) · [Private asset locations](local-storage-ledger.md).

### Reproduce continuous rehearsal

Open the generated `generated-cleanup/final/complete.ressectionlab` from
**Cases → Open** and choose **Rehearse → Surgeon / Microscope**. Leave the
inspection cutaway off. Play from boundary zero, pause during action 108
to inspect the first measured target removal, and scrub between boundaries
119 and 200 to see 236 mm³ of debris cleared. The endpoint records both tools
outside. Export from the same view with **Export observed replay**. For the
acquired decision, open `selected-decision/UCSF-0004-intact-stop.ressectionlab`.
The four-channel source study is the earlier
`UCSF-0004-four-channel-selected-window.rsworkspace`. The older acquired MP4
uses a separately bound trajectory. The [storage ledger](local-storage-ledger.md)
locates these private assets and the reproduction guides for comparing them.

From the project root, choose a new, empty ignored output directory. When
using the personal HDD, create it below the verified archive link. The generated
case can be recreated from source. Hidden desktop runs use the installed
Electron binary and the same controls as the application.

```sh
run=testcases/outputs/continuous-rehearsal-rerun
mkdir "$run"
pnpm --dir desktop build
.venv/bin/python scripts/demonstrate_generated_kerf_cleanup.py --output "$run/cleanup"
.venv/bin/python scripts/generate_curved_render_case.py "$run/curved"
.venv/bin/python scripts/verify_curved_render_geometry.py "$run/geometry.json"
electron=desktop/node_modules/.bin/electron
"$electron" desktop/electron/verify-engine-contours.cjs "$run/curved/curved-field.ressectionlab" "$run/contours" 2 1,2
replay=desktop/electron/verify-study-engine-replay.cjs
casefile="$run/cleanup/complete.ressectionlab"
"$electron" "$replay" --workspace "$casefile" "$run/movie" generated-target
"$electron" "$replay" --workspace "$casefile" "$run/movie" generated-target --cold
"$electron" "$replay" --workspace "$casefile" "$run/movie" generated-target --cold-midpoint
```

For the frozen comparison, the previous run's `freeze.json` and
`checkpoints/17/selected.pt` must be present under
`testcases/overnight-sequential-v1/benchmark-task-v2/`. The HDD review
copy under `evaluation/reproduction-inputs/` includes checksums. The evaluation
checks the protocol and weights on entry. Each selector receives the same 28
features and legal skill mask. Each post-access arm has up to eight selections,
56 physical calls and 25 online seconds. Each closed-shell arm has one route
selection, 600 public calls, 300 accepted actions and 180 online seconds.
The original engine independently replays each recorded sequence.

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 PYTHONPATH=src \
  .venv/bin/python scripts/compare_complete_generated_plans.py "$run/matched"
```

Historical capture receipts remain available at the links below. Most images
and recordings now require the [visual evidence archive](visual-evidence-archive-20261116.md),
which restores their original filenames beside the unchanged receipts.

The [workspace persistence follow-up](../artifacts/integrated-workspace-persistence-v1/RESULT.md)
passes 310 desktop and 55 relevant backend/imaging checks. Actual native Save and
fresh-process reopen were checked for generated replay and public RESECT T1/FLAIR.
Its exact staged desktop builds; the app has not been repackaged.

The [October 9 shared-episode integration](../artifacts/integration-first-shared-episode-v1/RESULT.md)
was built and exercised in the actual Electron app with generated replay and
public RESECT T1/FLAIR display. Its exact staged desktop builds; the worktree
desktop suite passed 282 checks. Packaging is separate and has not been repeated
for this source. The trained-policy smoke is headless; it is not a learned option
in the desktop episode selector.

An earlier verified renderer was `c09ee50` (`834c7ceb…`) with the unchanged
`0b4e334` numerical engine (`85a92eff…`). Its 153 desktop checks passed, and all
73 captured desktop source inputs match the commit. The
[latest native checks](../artifacts/electron-route-empty-state-v1/native-workflow.json)
cover unloaded/pre-search/blocked guidance, actual UCSF search and category/A/B
comparison at two window widths, plus case identity and annotation centering.
All three actual categories were nonempty; the empty-filter boundary has source
tests. Previous identified packages separately verified three-case identity,
PAT16/PAT20 view-only proposals, all-seven-map inspection and full training/resume;
those broader checks were not repeated in full here. Experimental feature-unit
learning and the RAW-only axis pilot are not included in this app. See the
[environment card](environment-card.md) for evidence boundaries and the
[exact capture](../artifacts/electron-route-empty-state-v1/capture-verification.json).

## Open and inspect the source

Use **Open** (⌘O) for a saved `.ressectionlab` workspace. **Add data**
opens the scan workspace for the active study. With no study open, enter a
patient ID and timepoint, then choose **Create study…**. For a software
example, use [Research → Episode](#execute-a-generated-sequential-episode).

The imaging workspace can attach additional 3D scalar NIfTI images, optionally
with aligned source-provided or estimated annotations. Select a modality and use
**Inspect scan** to view each native grid. Source association, acquisition time,
registration and annotation coverage remain unverified. Primary routes and
simulation overlays are hidden while a separate grid is displayed. These
attachments are now preserved by **Save**, together with their native frames,
source/estimated label provenance, selected image, individual cursors and layer
visibility. Reopening restores those settings without requiring the original
image paths. Generated Episode history and its selected replay frame are also
saved and revalidated. Camera pose, layout, contrast and global opacity are not
persisted by this extension. See the [save/reopen checks](../artifacts/integrated-workspace-persistence-v1/RESULT.md).

Check the loaded identifier in the fixed central header; it stays visible when the left panel scrolls and changes when another case opens. It identifies the research bundle, not a verified clinical patient match. The left panel shows the source badge, image dimensions and target annotation labels. **Inspect evidence** shows source provenance, transforms, unresolved inputs and any recorded annotation threshold. A public mirror remains identified as a mirror.

Choose **MRI review** for the linked axial, coronal and sagittal images beside the 3D view. Click an MRI to move the shared cursor; scroll or use arrow keys in a focused MRI pane to change slices. A pane's expand button enlarges that MRI; **Restore linked views** returns to the layout. Use **Contrast**, target checkboxes and **Overlay opacity** to inspect the original image beneath annotations.

**Center on annotations** moves the linked MRI cursor to the annotation center while retaining the current evidence layer, route choices, opacity and layout. It is disabled without annotations. Centering does not accept an estimate or change the source labels.

**3D focus** gives more space to the spatial view. Drag to rotate and scroll to zoom. **Focus anatomy** may crop instruments; **Fit instruments** frames the whole selected tools. **MRI plane on/off** controls the image plane inside 3D without hiding the linked MRI panels.

Route category and A/B controls appear after candidate routes exist. Before search, the right panel explains the next step or the unresolved access requirement. If an active category is empty after search, use the category selector to inspect another set.

## Keep the evidence layers distinct

| Layer | How to inspect it | What the display means |
| --- | --- | --- |
| Source annotations | Target checkboxes and opacity | Supplied or explicitly threshold-derived labels; not a predicted removal. |
| Brain-envelope estimate | **View on MRI** under Structural proposals | A separate lavender contour. **Inspect annotation outside (…)** moves to an actual annotation cell outside the estimate; the count is not segmentation accuracy. |
| Population prior | Choose one map under **Population priors** | Registered population evidence awaiting alignment review; not patient-specific function and not used in route scoring. |
| Modeled removal | Open **Episode** and select **Show this episode** for a generated run | The current frame shows a simulated effect. The source image and annotations stay unchanged. |

**Hide estimate**, **Return to source view**, or the banner's **Source view** clears an inspection layer. Opening another case or showing an episode also clears estimates and priors.

The seven stored priors distinguish motor, phonology, semantics, and speech arrest/articulation. Functional maps show unitless atlas concordance; structural maps show released-mask membership, not patient tracts. At the cursor, covered zero still means patient function is unknown. Hatching and an unavailable-sample message indicate missing atlas or interpolation support. Language dominance remains unknown.

Open **Inspect evidence** to review the sources attached to the case. Saved
brain-envelope estimates remain available under **Structural proposals**. Viewing
a proposal leaves working anatomy unchanged and grants no cortical access.
The [historical extraction import](brain_extraction.md) is closed.

## Compare complete-tool routes

In **Routes**, open **Search settings**, choose an instrument configuration and select **Generate candidate routes**. Where offered, estimated image support is an explicit opt-in for hypothetical access windows. Full-head cases can remain blocked for missing reviewed research support; displaying a brain-envelope estimate does not unblock them.

Select mint **A** and amber **B** to compare accessible target, route length, clearance, normal exposure and assessment together. **Accessible target** and **Normal exposure** are geometric quantities, not removed tissue. Missing anatomy remains **Unassessed** or **Incomplete**.

Switch between **Retained alternatives**, **Dominated alternatives**, and **Rejected candidates**. A rejected candidate retains its reason and **Inspect failure location** moves the cursor to the recorded failure. Additional research models keep their own assumptions and retained sets; they are not one shared ranking.

## Refine the selected route

In **Research**, choose a feasible route **A**, open **Refine**, and select
**Check modeled cutting**. The check uses the selected entry, target, access
window and instrument. A route can pass static inspection and still have no
legal initial cutting action. The result explains what blocked it.

**Need another research geometry? → Generate additional research routes** adds alternatives with different hypothetical access windows, routes and instruments. Return to **Routes** to select one, then check it again.

This check leaves the case unchanged. **Local run history** lists earlier
runs for the case. A recorded selection can appear here even though the
[checkpoint loader is closed](artifact-reproducibility.md#retired-training-entry-points).
Use **Rehearse** for recorded practice sessions.

## Execute a generated sequential episode

In **Research → Episode**, choose **Scripted interaction sequence** or
**Existing bounded search** and click **Execute generated episode**.
With no case loaded, **Open generated episode** opens the same controls.
Execution loads a separate generated case. The scripted sequence demonstrates
aspiration and non-removing probe contact. SEARCH chooses its own actions
under the same modeled task. If the new case opens in **Anatomy**, return
to **Research → Episode** to see the timeline.

Use the action timeline, **Previous frame**, **Next frame** and replay slider to
inspect recorded insertion and withdrawal poses, full-tool geometry and changing
tissue. **Source view** restores the original source. Probe contact counts are
geometric history, not force measurements. Modeled removed volume is distinct
from accessible target volume. No trained mixed-mode policy or clinical outcome
is represented by this workflow.

After execution, **Evaluate annotated encounters** checks the completed generated
strategy against a separate generated vessel reference. The readout follows the
selected action and distinguishes shaft, tip and full-tool contact, positive
annotation cells, unknown cells and missing field of view. Counts cover the entire
recorded action and return path; they are not contact at the single displayed
frame. The initial frame has no action, and STOP has no sweep. These annotations
were not planning inputs. Contact does not establish vessel removal or injury.
This evaluation is transient: a new or reopened episode clears it, and Save does
not persist it. See the [integrated checks](../artifacts/integrated-episode-vascular-v1/RESULT.md).

## Save a case or cancel an operation

**Save** (⌘S) writes the case and view settings locally. After restarting the
app, rerun search if the sidecar cannot revalidate saved routes. Generated
episodes keep their recorded frames. Historical training runs remain separate
from the case bundle in [Local run history](#refine-the-selected-route).

Use **Cancel** in the bottom operation bar to stop a running operation and wait
for acknowledgement before quitting.
