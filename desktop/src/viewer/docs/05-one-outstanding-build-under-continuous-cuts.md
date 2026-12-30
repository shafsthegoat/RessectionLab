# Viewer contracts · One outstanding build under continuous cuts (December 11)

Part of [Viewer contracts](../README.md).

### One outstanding build under continuous cuts (December 11)

- **Edits go out as they come.** The scene sends each band state's row edits at once, also while a build is in
  flight (a whole request, and the reference protocol, still wait). The worker's loop (`materialBandScheduler.ts`)
  keeps one build outstanding: edits that arrive during a build are staged together when it is posted and the next
  surface is built of their union; the posted result carries the newest edit's sequence number and digest, and the
  scene accepts any result newer than the one drawn. No result is discarded. The surface runs by phases with a task
  boundary between them, so arrivals are received and timed while it runs. Stopping a surface at a phase boundary
  to merge newer edits was tried and measured: on the recorded cuts replayed at 25-50 ms it halved the results drawn
  and raised the p95 wait, so it is not done.
- **Sent on receipt.** A live state's band is sent when the state is received (`surgical-accepted-field`), before the
  view merge, the React transition and the frame that installs it (50-440 ms on scenario-11). A result whose state
  is not installed yet is held and drawn with it; no frame shows a band ahead of the state's other fields.
- **Cavity texture by region.** The incremental build reports the lattice box outside which the carved samples equal
  those of the previous surface (`carvedRegion`). The scene compares only that box and uploads only the box of the
  texels that changed (`copyTextureToTexture` from the held data): median 3.5-5.8 k of 3.94 M samples compared and
  20-200 texels uploaded, instead of a 3.94 M compare and an 8 MB upload. Main apply fell from 14-19 to 7-15 ms.

Proof: the incremental build stays byte-identical to the reference on every record (scenario-9 14, site-b 13, gate6
23 and 26 requests, 0 mismatches). Tests: staged edits and stopped surfaces equal the reference; the scheduler posts
each edit exactly once with the reference band of its rows; carved samples outside the region are unchanged; the
cavity region upload equals a fresh texture; a band sent ahead is held until its state is installed.

The stress record and the budget are in the [performance record](../../../../docs/rehearsal-performance/06-scenario-mode-of-the-hidden-harness.md#continuous-cuts-one-outstanding-build).

### Pose and geometry of one tick (A4, December 15)

Presentation rule for a native Sandbox episode: a presented frame never draws a POSE newer than its
geometry. Each POSE carries `geometryRevision` ([contract](../../../../docs/episode-stream-contract.md#pose-and-geometry-of-one-tick-a4)).
`VolumeRenderer.acceptPosePacket` installs it at once when the FIELD revision whose geometry is
completely drawn (`settledEpisodeRevision`: the installed view's revision with no material band,
pial row, deferred layer, model stage or source motion of it pending) is at least that revision.
Otherwise the POSE is held, with every later POSE of the loop behind it. At the start of each frame,
`releaseHeldPoses` installs the newest held POSE whose geometry is now drawn, so that one frame
draws both. Until then the tools stay at the older tick with the older geometry. The frame reports
`episodePoseHold` (the held and drawn revisions, and the wait of each released POSE). The session
counts those frames and the waits, and the input meter counts the hold in the latency of the held
tick's inputs. Start with `RESECTIONLAB_SANDBOX_POSE_LANE=1` to receive native poses between units.
Temperature and coagulation alone
leave the dependency at the preceding geometry change. A pending cut therefore holds a later heat-only
pose too. Receiving the pose cannot acknowledge a field or prove that a dose is visible.
A Python-engine episode sends `geometryRevision` 0 and is never held.

### Ordered native presentation (A6, December 15)

With [native tick units](../../../../docs/episode-stream-contract.md#ordered-native-tick-units-a6)
the viewer sees every received pose and demand at decode. Its hold and stale
checks still see a queued successor. The React controller admits the head
view until the material worker result, pial rows and deferred scene agree.
`VolumeRenderer.creditInstalledUnit` then releases eligible hands in the same
turn and invokes `onUnitInstalled`. This callback can release the next view
before GPU submission. Only the matching completed fence invokes the existing
display-ready callback. The two callbacks must remain independent.

After launch, a head unit changing only resident pial positions,
deformation or rigid bodies can run React's update synchronously in
the IPC task. Queued views, liquid and topology still use normal React
scheduling. For an ordered native 35-word mask, late readers use a
complete index of immutable rows. Unchanged rows are shared directly.
Never retain the consumer's raw wall in a view. It may become the
merge destination once its last named base expires. A legacy keyed
cut's lazy getter may capture only its own buffer, digest, row cache
and static metadata. Sharing a closure with the previous comparison
can retain all older walls. See [M2](../../../../docs/rehearsal-performance/21-native-renderer-allocations-and-warmed-resets-m2.md#ordered-native-stream-storage-m2-december-15).

The ordered native decoder also registers each immutable moved-cell
array once. Effect markers, accepted surfaces and fluid-floor lookups
share its destination index. Replacing the array creates a new index.
Unregistered inputs still get a fresh map. The volume memo follows
the raster inputs of `modeledVolume` (source, episode, scene, physics,
moved, removed, partial progress, cuts, vessels and exposure), so a
pose or deformation alone can reuse the same volume. Keep that dependency
list aligned with the volume key.

During a native episode, [modeled volume](../../modeled-volume.ts) groups
both ends of a move into seven-cell bins. A cavity sample checks at most
two bins per axis and still rejects any moved cell within three cells on
all axes. A replacement mask can read its complete overlay directly.
For consecutive frames, compare the changed indices. Sort the full set
only when a later read or seek needs it. See the
[volume comparisons](../../../tests/modeled-volume.test.mjs).

#### Rebuilding the native cavity wall

The [section 33 reader](../nativeWallRecord.ts) copies each changed tile
into its own buffer. Retaining a tile cannot keep the rest of its record
alive. [Rim slots](../nativeRimSlots.ts) match every word, including the
sign of zero. The writer recycles retired slots in insertion order. The
reader restores canonical vertex and face order in fresh output arrays.
A subsequent update cannot overwrite a published mesh.

When [the worker builds the wall](../nativeFrontTiles.ts), each interior
tile owns eight cubes per axis. [Row masks](../nativeSampleSurface.ts)
use nine samples so the eighth cube sees its neighbour across the tile
boundary. A zero is on the cut side. Mixed cubes visit each edge once
in the original tetrahedron order. At a plateau of retained samples,
three integer passes reproduce the full 5 × 5 × 5 sign filter before
the single rounding step.

The worker retains one [padded rim grid](../nativeRimGrid.ts) of at
most 1,048,576 samples. Edits accumulate across tile-only updates.
The next rebuild of the same opening at the same bounds rewrites
affected cells and invalidates the two-sample gradient halo. Moving
the box, changing its set of tiles or switching openings requires a
full grid. Only equal-sized grids alternate spare distance columns.
Closing the last opening releases the scratch space and the spare.
A split or merge can still reuse a matching weld walk.
[Clipping](../materialBoundarySurface.ts) uses the same subdivision
and bisection order for all changed source triangles. The [rim tests](../nativeRim.test.mjs)
compare both a warm grid and a freshly filled grid to a full build.

The [display code](../materialBoundaryDisplay.ts) uses each referenced
vertex once to find the height of the opening. Bounds still include
every vertex. The patch interpolates vector components in source order.
Consecutive sorted lists of hidden faces can be merged directly.
The [display tests](../materialBoundaryDisplay.test.mjs) check unused
vertices, signed zero, overlapping uploads and reordered openings.

The [native clip](../cavityClip.ts) keeps full cells for future edits.
It uses the 256 signed byte values to look up the same CPU distances
and half floats as the original conversion. For a resident texture, the
upload spans the changed samples in z, y, x order. Unchanged cells and
deleted rows already at zero leave the box alone. A pending full upload
still uses the complete texture. The [clip test](../materialBoundaryDisplay.test.mjs)
checks all 256 inputs and a one-texel update.

[Tissue shading](../cavityTissue.ts) drops the padding from each axis
after its blur pass. Within a single block, the eight corner samples
share a lookup. The [shading tests](../cavityTissue.test.mjs) compare
grid edges and block seams with an independent convolution.
The [wall tests](../nativeWorld.test.mjs) cover exact zeros, staged
edits, separated openings, Reset and packet lifetime.

The [wall comparison](../../../../artifacts/sandbox-wall-rebuild-v1/RESULT.md)
records the original measurements. The [native wall test](../../../../tests/test_physics_grid.py)
compares wire bytes with `native-wall-rebuild`. The [head wall test](../cutGap.test.mjs)
compares facing vertices with `head-wall-search`. Set either in `RESECTIONLAB_REFERENCE_PATHS`.

#### Motion and frame accounting

[Motion](../nativeCorticalMotion.ts) can reuse offsets when the ordered
cell ids repeat. Values come from the current field. A cut invalidates
the affected stencils. Sheet packets merge with the vertices around the
opening in vertex order. The [pose worker](../nativeBandPose.ts) caches
the links between vertices and ray blocks after a sheet binding repeats.
It recomputes every margin from the current positions and transfers a
separate copy of the vertex ids.

[Vertex normals](../incrementalVertexUpdate.ts) still sum faces in order,
rounding to float32 after each addition. The [atlas](../nativeDisplacement.ts)
can combine adjacent dirty texels within one texture row. A moved cell
can skip follower binding only while the same surface set retains its
bindings. Adding a surface or clearing the field starts a fresh pass.
For differential checks, set `RESECTIONLAB_REFERENCE_PATHS=native-full-reductions,native-temporary-buffers`
before launch. The [field](../nativeWorld.test.mjs),
[normal](../incrementalVertexUpdate.test.mjs) and [wall](../nativeRim.test.mjs)
tests cover cuts, reordered columns, worker transfers and pending uploads.

Frame evidence visits all current geometries on every frame. The
resource counter tags each WebGL upload by read generation in a weak
map. Views of different attributes still count separately, shared
interleaved storage counts once, and a replaced attribute is read again.

The [M1 hidden native session](../../../../docs/rehearsal-performance/20-the-first-cut-and-the-install-credit.md#native-session-memory-m1-december-15)
writes meter and observer history to temporary files in the capture directory
every two seconds. Keep an unfenced frame in the page until its completion.
Only the harness drains these records. Live controls, outstanding commands,
view installation and field credits must never depend on a drained history.
After sampling, the harness restores the same response meter in the main
process and writes the complete session trace. The split-fence and resumed
episode tests are in `desktop/tests/surgical-episode.test.mjs`.

Leaving a native Sandbox for Anatomy can detach one source scene.
The source asset, mapping and episode must agree before the scene
can be drawn again. The anatomy tab uses its own geometry. Discard
the detached scene at episode end or viewer disposal.

### Sandbox cut inspection (A8, December 16)

For an active native episode the viewer posts a snapshot of the displayed
wall tiles, patch and pia to [the inspection worker](../cutInspection.worker.ts).
For a drill or craniotome, or while the cortex has no cut wall, the
viewer can inspect the bone walls directly. The search tests sight lines
against both clipped skull tables, the scalp, their patches and any loose
pieces in view. The deepest visible wall samples can be the lower lip
of a through-hole. The inspection is a camera view and cannot certify a
complete kerf. The selected hand card reports what first intercepted the
centre ray or the surrounding 0.9 mm ring at arrival. A patch of assumed dura
can be visible through a partial opening. A covered or unrecognised floor
stays unclear. The report is a snapshot of that inspection and disappears
on return to work. See the [native head tests](../nativeHeadBand.test.mjs).
The bone search skips runs of triangles whose bounds miss the ray and stops
when even an unobstructed view at the remaining angles cannot improve the
current score. Set `RESECTIONLAB_REFERENCE_PATHS=bone-inspection-rays`
to test every triangle and angle in the original order.
Never transfer a live geometry buffer. The worker reconstructs world
positions and normals and runs the same floor-visibility search as the
synchronous viewer. A new gesture, episode or viewer cancels a pending
camera flight. An inspection opens only from Inspect cut or the I key; the view
never leaves the work by itself. A new hand goal ends it
([`inspectionExit.ts`](../inspectionExit.ts)): a hand key (`endsInspectionKey`)
at keydown, and every goal `EpisodeGoalSender` posts through
`operative-hand-input`, which covers Bring, tray changes, Let go and Withdraw.
Letting go of a key (`cancelGoal`) does not. The camera returns to the working
view, and `showInstruments` draws the instruments again on the way, as soon as
none of them would fill the view and at the latest on arrival. Orbit, wheel and
pan keep the inspection. Each frame of a native episode
writes `data-tool-tips` on the pane: every tool tip's projection and
whether its mesh is drawn. The stream replay's `--inspect-check` uses it
to require the view's return and tool pixels at the tip after a W steer. See the [CPU profiles](../../../../docs/rehearsal-performance/22-native-renderer-tasks-and-first-response-a8.md#native-renderer-tasks-and-first-response-a8-december-16)
and [geometry comparison](../cutInspection.test.mjs).

### Opt-in operative scenarios

Scenes that declare the engine's scenario properties are drawn from the view
fields those properties add; nothing here changes cells, counts or picking
(`operativeScenarioScene.ts`, `brainShiftField.ts`, `../operative-scenarios.ts`).
Their lines join the existing operative readout (or the practice HUD) and each
names what it is.

- **Brain shift** (`brainShiftV1`): the shifting layers (the declaration's
  region ids, sent by the bridge with the resolved cortical surface depth) are
  displaced in the vertex stage, shadows included, by the engine's analytic
  field. The renderer evaluates the depth and lateral decay exactly and takes
  the rigid-support taper and pull-back from the engine's lattice samples
  (Gaussian-weighted, fading outside the sampled domain), on a 2-voxel lattice
  texture. On the generated convexity case the field is within 0.06 mm of the
  engine at the median cell and 0.5 mm at the 90th percentile; the largest
  error is at cells the engine pulled back from rigid material. Dura and bone
  stay put, so the CSF gap opens under the dura. In the teaching audit the planned target (violet)
  and the target where the scenario moved it (amber) are drawn as outlines
  through tissue. Linked slices keep the preoperative image.
- **Navigation** (`navigationV1`): a new pointer reading moves the linked
  cursor to the position the navigation system reports. The readout names the
  engine tissue under the pointer tip (`navigationTipV1`; UNKNOWN when none is
  within the tip's reach) and, separately, the preoperative image label at the
  reported coordinate and the distance to the nearest voxel centre in the preoperative tumour mask,
  with declared registration uncertainty when supplied. The teaching audit
  adds the true navigation error and distance the target moved. The operator
  can inspect the preoperative slices independently. Double-click transfer of
  an exact live 3-D location to MRI is available in the teaching audit.
- **Mapping** (`functionalMappingV1`): the operator sees stimulation evidence
  with registered preoperative distances. Patient functional response remains
  UNKNOWN without matching supplied evidence. In the teaching audit each site gets a tag (amber
  where the model estimates a response, grey otherwise, a hollow ring for
  UNKNOWN) and the latest carries its estimated reach. The readout states
  "Model estimate … response likely, CST within ~X mm (±U)", or that no
  response is not evidence of safety, or UNKNOWN with the engine's reason.
- **Bleeding** (`vesselBleedingV1`): open arterial wounds (and wounds of
  UNKNOWN kind, which the engine bleeds at the arterial law) show a jet that
  pulses at the model's heart rate (about 9 frames a second while one is open
  in the microscope; static with reduced motion); every open wound shows
  welling blood when flow is positive. In the operative view tissue occludes
  wound emitters. A thin wet film marks actively oozing faces after emission
  begins. A broad, dimmer illustrative highlight helps keep the red source and its wall visible under the coaxial lamp. Retained pools have a neutral tint because their local blood
  fraction is unknown. Opacity increases with the local cell fill. The
  teaching audit can tint these pools by the overall share of deposited blood.
- **Injury** (`surgicalInjuryV1`): contused cells darken toward plum and walls
  of lacerated (torn-out) cells take a ragged dark-red margin, sampled at the
  tissue's rest position. The margin's raggedness is smooth value noise. A hash of whole 0.4-cell
  blocks drew it as a red checkerboard on the pia beside the cavity mouth (action 1243).
- **Teaching audit tip proximity**: the nearest tract and vessel to the working tip, from the
  layer masks on the scene grid (removed cells skipped, the tip carried back
  through the displayed brain shift), within 20 mm, labelled estimated.

The settled surgeon view in the illustrative material adds microscope optics:
the lamp sits close to the viewing axis, brain, tumour and dura carry a moist
glint toward the eyepiece, the image keeps sharp within 5 mm of the focus
plane and blurs with defocus (at most 6 pixels), and brightness falls off
gently toward the edge of the field circle. These are display conventions, not
a model of a particular microscope; source-label colours, external views and
interaction frames are drawn without them.

On the native Sandbox microscope target, prepare the standard tool
programs asynchronously against the scene lights once. The pass owns
the materials until disposal so an exchange cannot drop the last
program reference between tools. The warm-up mesh never enters the scene.
During a native episode camera gestures retain the settled resolution and microscope pass.
Use `RESECTIONLAB_REFERENCE_PATHS=native-motion-resolution` to compare the older reduced-resolution path.
The pass also requests the cut scalp, bone, dura and fragment mark programs on the first
native draw. Set `RESECTIONLAB_REFERENCE_PATHS=native-lazy-wall` for the original on-demand compilation. It compiles detached copies of the heat
variants for those walls, the original sheets, pia and any existing cavity. Linking is not
enough: the graphics driver builds a pipeline at a program's first draw, and the first bone cut
froze the picture for up to 0.9 s. So the pass then draws each sample once, one a frame, as a
triangle without area in the real scene. The source scene releases them on disposal.
Other targets and lighting variants can still incur first-use work.

## Estimated envelope inspection

A selected structural proposal uses a separate texture and a lavender dashed contour on the three original MRI planes. It never enters the target compartment list, removed-tissue mask, working brain mask, 3D anatomy, or planning metrics. The display gate requires an estimated, view-only record bound to the exact case version, native dimensions, binary cells, and canonical RAS affine. LPS conversion preserves source voxel indexing. Review-required, accepted, and rejected estimates retain distinct status labels; a free-form description cannot change those labels or permit cortical access. Clearing/changing evidence disposes the previous texture before validation; replay suppresses the contour. Source-coordinate sampling determines the contour's physical alignment without resampling the stored mask.

## Population prior inspection

A selected registered population prior has separate value and atlas-coverage textures on the original MRI planes. The viewer preserves its explicit RAS affine, accepting only the backend's 0.01 mm corner tolerance relative to the native source grid. It does not replace that affine with the source affine. Functional concordance uses trilinear samples only when every contributing corner has coverage; released binary masks use nearest-cell samples. A covered zero is a real atlas value. Missing coverage or incomplete interpolation support produces no value and a neutral hatch. The shared CPU cursor sampler follows the same rules as the GPU shader.

The muted blue-to-sand palette is unitless, from zero to one. Atlas concordance is not an individual patient's functional status, injury risk, or clinical deficit probability. The alignment-review-required label and cursor coverage readout remain visible in the MRI review and expanded layouts. Priors never enter target compartments, brain estimates, removed tissue, route scoring, or 3D anatomy. The host validates saved source and evidence hashes; the viewer separately checks case version, source frame/grid, value semantics, and the view-only flags. Source changes, rejected props, cleared selection, replay, or structural-envelope inspection clear the previous prior texture before any replacement is shown.

CPU and GPU sampling share an explicit display precision convention. Each installed grid gets a cached, per-axis float32 tolerance derived from its inverse affine and maximum absolute physical coordinates over the native cell field. A signature of all 19 shape/affine numbers invalidates the cached budget after replacement or in-place edits; unchanged cursor samples reuse the preparation. The allowance is `16 × 2⁻²⁴ × (1 + |inverse translation| + Σ |inverse coefficient| × maximum |world coordinate|)`, with a floor of `2⁻²⁰` voxel; the resulting tolerance itself is stored as float32. This accounts for coordinate/coefficient quantization and matrix arithmetic. If any axis needs more than 0.001 voxel, the prior is withheld instead of widening the band.

Within this bounded band, functional samples snap to integer source centers; binary samples snap to half-cell boundaries with upward ties. Every positive interpolation weight outside the axis bands still requires atlas coverage, even when the weight product is tiny. Both samplers abstain within the tolerance of an outer half-cell field face and identify this as display precision uncertainty; this deliberately withholds the exact lower face that an ideal half-open field would include. No source cell or affine is changed. This numerical display convention is not anatomical registration accuracy or clinical uncertainty.
