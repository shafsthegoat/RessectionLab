# Viewer contracts · Material band under pia-clipped-v3, the lamp shadow and wall normals (December 11)

Part of [Viewer contracts](../README.md).

### Material band under pia-clipped-v3, the lamp shadow and wall normals (December 11)

Under `pia-clipped-v3` the engine collides with exactly the drawn set `{phi_uncut > 0} ∩ {phi_pia > 0}`, linear
on the six-tetrahedron split (`surgical_material_boundary._cell_values`). The band lattice now takes those values
instead of its display rules (`cellRule` in `materialBoundarySurface.ts`):

- An unlabelled cell (label 0, source vacancy) carries `-clamp` for both fields. Before, its pia came from the
  source pial depth, which is positive inside a vacancy, and its uncut term was `+clamp`. The band therefore drew
  plates of material beside the vacancy that the engine neither held nor collided with.
- A labelled row carries its own pia row (`+clamp` where none is stored) and its uncut row (`+clamp` where none),
  with no clip above the pia and no opening extension.
- A row counts as removed whole (`-clamp`) only when it retains nothing, has no uncut row and has a sub-sample
  inside the pia. The engine's mask is clipped by the pia, so an exterior row also retains nothing; it is present.
- The wall keeps the engine's strict clip `phi_pia > 0`. Like `march_tetrahedra`, it skips cubes with no corner
  inside the pia. Faces on `{phi_uncut = phi_pia = 0}`, where material meets an unlabelled cell, belong to neither
  of the engine's surfaces, and the band does not draw them.
- The pial patch shows where the cut opened the pia. For that clip only, unlabelled cells read as uncut, so the
  registered pia stays drawn across source vacancy, as under v1 and v2. Otherwise it is hidden and capped flat at
  cell faces (2,225 hidden pial triangles and 54 flat caps on the site-B band, against 137 and 2 with the clip).
- v1 and v2 keep their bytes. `unlabelledClamp` in the band input applies the engine's unlabelled values
  (`phi_pia = -clamp`, `phi_uncut = +clamp`) under v1 too. It is off by default and is the owner's decision.

Checks:

- `materialBoundarySurface.test.mjs` has a generated vacancy column beside a carve, with exterior rows. It checks
  the lattice against the engine rule sample by sample. It checks the drawn wall against a port of
  `march_tetrahedra`, surface to surface both ways, within 0.05 mm. It checks that no wall triangle lies on
  `phi_pia = 0`. The incremental builder is checked byte-for-byte against the reference under v1, v2 and v3, with
  the vacancy.
- A local fixture check reproduces lattice values exported from the engine (a vacancy coupon and real-head site B) exactly. The wall
  surfaces agree within 7e-6 mm.
- The harness option `--site-b-cut` makes a fixed number of 0.25 mm applies at site B and captures close-ups at
  fixed world targets on the tool line: the rim, an oblique wall view and two views down the cut. Every instrument
  mesh is hidden from layer 0, including the unnamed handpiece parts. Those otherwise cast the operative light's
  shadow: a 1024² PCF map over at least 24 mm, which gives a stepped edge at close range.

**What the shelf and the block are.** A read-only headless probe replays the hidden run's IPC steps and reads the engine's own fields (`lattice_fields`, `march_tetrahedra`, `polytopes`) at the two drawn pieces.

- The block (31 cells: 19 cortex, 8 "Dura (assumed)", 4 unlabelled) is there before any cut. The engine holds uncut material there (phi_uncut +0.5 mm, phi_pia up to +0.5 mm), connected through retained material to the main body. 29% of it lies outside the drawn registered pial mesh, by up to 1.6 voxels. The engine's own wall passes there and its polytopes would stop a tool. The renderer draws it correctly; the fault is upstream (labels or phi_pia outside the drawn pia).
- The shelf appears only after the cut (absent in the zero-apply stills at the same poses). It is the engine's carve wall where the cortex borders source vacancies: 15 of its 33 cells are unlabelled inside the drawn pia. Under v3 an unlabelled cell carries phi_pia = -clamp, so the wall ends halfway to the vacancy, not at the pia. It therefore has no weld to the pial patch and reads as floating over the hole in the patch. The engine holds contactable material there, connected to the main body and wholly inside the drawn pia. The drawn wall equals the engine's wall to 7e-6 mm.

**Lamp shadow fitted to the field.** The operative lamp's orthographic shadow box now follows the view each frame (`viewer/operativeShadow.ts`). It covers the visible receivers at the depth of the drawn cavity box, bounded by the craniotomy window, which comes from the bone flap's cells, plus margins for the lamp tilt and the filter. Lighting is unchanged: the same lamp position, direction, map size (1024²) and hardware-comparison PCF with five taps, now at a radius of 2 texels. On the anatomy the texel shrinks from 33 µm (box half-width 16.8 mm) to 4.5–9.6 µm. At 1440 × 900 that is from about 7–14 px to about 2 px. GPU frame time shows no measurable change (mean of four stills: v3 5.72 → 5.55 ms, v1 4.91 → 5.07 ms at 1440 × 900).

The [hidden episode verifier](../../../../docs/rehearsal-performance/07-persistent-episodes-in-rehearse.md#hidden-verification) correlates renderer
field timings, worker band results and frame submission stages with Chromium long tasks. The wall's sampled
revision and pending flag accompany the fenced frame.

The live episode applies each accepted POSE directly to the tool meshes.
The viewer draws the newest admitted tool state in the next eligible frame.
This exact pose path adds zero interpolation delay.
The completed fence identifies the submitted frame by serial. Active episode
fences can be polled on a timer between display refreshes, with one submission
in flight. The previous refresh-only poll is available through
`RESECTIONLAB_REFERENCE_PATHS=episode-frame-fence`. The timer checks the
existing fence. Accepted geometry demand and worker installation determine when
tissue becomes current. The receipt retains the POSE
admission timestamp, any waiting or unsettled geometry, the submitted frame
serial, and the observed fence completion time.

The persistent episode carries the pial stream's typed rows through to the viewer. Stable range edits write
into the resident positions for the drawn base. First views, skipped bases and appended vertices merge
the typed rows with the authenticated opening packet. For a coherent cortical sample, the material-band
worker prepares the unposed wall while the previous geometry remains visible. The viewer then applies the
shared pia, brain-shift grid, transported wall, cut opening and vacancy clip in one display task. It poses
the wall and patch from the same pial attributes used by the registered cortical mesh. The reference
stream can still prepare large pial and wall updates independently in the source-motion worker.

For an open procedural exposure, **Frame operative opening** targets the original dural
footprint and scores sight lines against the displaced cranial layers and inserted instruments.
Prepared exposures retain their declared aperture. Framing runs on request without tool tracking.

During a live episode the solid instrument meshes follow accepted POSE packets while anatomy waits for
its next complete sample. The tissue remains marked stale during that wait. When an exchange descriptor
is pending, the current mesh follows the accepted pose until the new mesh is ready. In the practice
microscope, a withdrawn instrument keeps its accepted pose but leaves the visible field.
An inserted instrument stays solid through hand selection, deactivation and commit.
Its geometry and accepted RAS transform stay attached to the tracked instrument. The editable proposal
is drawn beside the operative field at the focal depth. A handle drag maps back to the actual proposed
pose before the app receives it.

A settled frame uses the same positions and pristine triangle normals as a rebuild.
A frame waiting for changed geometry keeps drawing the accepted tools and reports unsettled tissue.
The episode can verify a newer sample with identical geometry while the current surface stays installed.
Pose updates continue against the installed base between geometry publications.
The [field sequence test](../materialBoundarySurface.test.mjs) compares the drawn pia, band, wall, patch and
transported attributes with fresh builds through removal, relocation and the endpoint flush.

While one episode view awaits its fence, a view carrying a newer removal can replace the pending admission.
The replaced frame's fence cannot acknowledge the new view. A prepared cortical band is eligible when
its digest matches the admitting view. The wall, the cavity texture and the hidden or replacement pial faces
update after the wall pose is ready. A dirty
texture region is relative to the preceding worker result, so a skipped result requires a full texture
comparison. The registered pia and the installed patch and weld retain the previous sample's coordinates
while the next sample prepares. The episode counts fenced frames that showed stale tissue
while acknowledged geometry was pending.

A native cortical band starts on FIELD receipt while the modeled surfaces prepare. The worker holds the
result until the corresponding view installs. Restoring the published view during preparation cannot send
the worker back to an older row set. A new scalp, skull or dura cut changes the worker inputs and still
waits for the head layers at installation. The prepared opening alone does not trigger a head rebuild.

A native cortical edit carries its own flag because the material worker may already serve the prepared opening.
When the binary band changes size, every row and shell sample stays in the same lattice as the reference.
Only carved cells and samples within reach of their opening rays can differ from the positive clamp.
The worker initializes the three blur buffers at that clamp, then recomputes the affected box and the
halo of each blur pass. The [byte comparison](../materialBoundarySurface.test.mjs) includes empty bands,
distant edits, growth and shrinkage. Other laws and head cuts keep their original builds.

For native `nativeCutFront: 1` episodes the [wall record](../../../../docs/episode-stream-contract.md#1-material-wall-field-record)
uses the v2 mask layout with a separate uncut quantum. The cortex uses a common positive scale
on every uncut byte and both clamps. The scale cancels in an edge's zero crossing and a
normalised gradient. Scalp, bone and dura use the declared distance in millimetres at every
sample, including fully retained cells beside a cut. Their sheet clips and wall march share the
same field. Rows without a stored distance still have the occupancy fallback. An authored
opening stays with its exposure. When `nativeGapRows: 1` is declared, the
[negative FIELD 6 keys](../../../../docs/episode-stream-contract.md#1-material-wall-field-record)
extend the removed label's signed distance through air and other labels.
Within a sheet's labels the physical row wins. Elsewhere the sheet uses the
minimum of its extensions, with +127 outside an analytic cut's support.
A mask-only loss (including a vacated free body) has no cutting solid to
sample. If it overlaps the registered layer, a missing head sample may
inherit the nearest mask-only loss along the column. When no physical
sample remains in that column an older front on the last cell also
allows the extension. A retained sample or a nonnegative measured gap
stops the extension. Every measured gap, including zero, stays unchanged.
The native
episode now sends that minimum once per sheet and cell, omitting empty
blocks on the wire. The representative label routes the distance and
never assigns physical ownership. [The cross-stack check](../nativeWallCrossStack.mjs)
runs from `tests/test_physics_grid.py` with Node installed. It compares
the desktop mesh arrays for full grid rows and reduced FIELD updates
over overlapping and crossing cuts and a reset.
Only pial tissue labels can extend a cut across the pial gap. A vessel's
physical row still describes the cut to that vessel. Its extension cannot
open pia when the vessel is cut in dura. A whole missing dural column
uses the registered roof and assumed thickness where the sheet exists,
leaving the material owner unknown. The upper and lower edges then remain
separate loops through an overlapping opening. The pial clip, head clips and tetrahedral march all
use these samples. Older streams retain the inward walk and one-sided head
extrapolation. The native weld reports `rimVertices` and `rimFallbacks`, the
number of clipped loop vertices (including unmatched loops) and how many
lacked an explicit distance at any of their tetrahedron's four nodes.
A native gap distance can round to zero. Incident edges then share a single
vertex at that node, avoiding degenerate triangles that break loop winding.
The wall copies the clipped source edge by face and barycentric weights.
A reversed source winding reverses the copied loop. If the nearest-step walk gets stuck
at an indentation, a native retry minimises total squared bridge length over monotone
walks around the two loops. It requires both loops to close and every bridge to stay
within 0.5 mm. The retry is limited to four million vertex pairs. An unmatched loop
stays open.
The [curved-sheet tests](../nativeRim.test.mjs) bound separation at 0.00001 mm,
cut distance error at 0.025 mm and sheet height error at 0.003 mm for a sphere
and capsule sampled at 0.25 mm. The [sphere](../materialBoundarySurface.test.mjs) and
[bore](../nativeHeadBand.test.mjs) checks require vertex errors below 0.05 mm on 1 mm grids.

**Native cortical edits.** The [episode decoder](../../surgical-episode.ts) keeps the checked keyed
FIELD 6 upserts and drops with their base digest. Only a worker holding that base uses the edits
directly. A different base, recovery or an audit can still read the full canonical rows. A native
cortical worker keeps [two-cell tiles](../nativeFrontTiles.ts) in rest coordinates. The low sample owns
each lattice cube. A changed sample invalidates the crossing stencil and its two-node gradient halo.
Companion upserts and drops dirty the same stencil at the decoded target cell.
A legacy ray through the gap stops at the first retained material sample. The existing six-tetrahedron
march, pial clipping, loop weld, tissue weights and cut transport still apply. The
[tile and clip tests](../materialBoundarySurface.test.mjs) compare edits with fresh builds across a
seam and an isolated edit, and check the clip through growth and reset.

Each response replaces only its touched wall pieces. Pending updates accumulate by tile and clip cell
until the corresponding view is installed. Only a matching native digest draws. A native
sample prepares the wall before installation, then updates the pial positions and cut
transport in the same turn as the wall. One active sample reaches its own fence. Later
samples coalesce to the newest complete view. See the [FIELD acknowledgement rule](../../../../docs/episode-stream-contract.md#preparation-and-reader-backpressure).

**Native cuts crossing layers.** A cut vessel with no pia samples may be
outside the brain. The cortical band checks the side of the registered pia
before drawing a wall there. The physical vessel row is unchanged. In
native cuts the translucent arachnoid sheet does not cast an opaque
shadow through clipped regions. The [paired removal tests](../nativeRim.test.mjs)
subdivide faces spanning two cuts to bound the entire wall within 0.125 mm
of the union of the two analytic solids.

**Overlapping native cuts.** A sharp decrease in slope on both sides of a
sample edge can mark the intersection of two cut fronts. For four
unsaturated distances the wall continues the one-sided tangents up to
their intersection, with a bounded correction. The sheet evaluates the
same edges in its tetrahedral interpolant. This preserves the recorded
samples. A saturated stencil retains the linear crossing. At a spacing
of 0.25 mm, the [overlap tests](../nativeRim.test.mjs) check both analytic
distances within 0.09 mm on the wall and 0.06 mm on the rim for vertices
within 0.05 mm of equal distance. Subsample detail remains unresolved.

### Sandbox microscope and material landmarks

The [microscope](../microscopeOptics.ts) samples the depth buffer of the current opaque field, including
both tools. Opposing samples at two physical scales darken nearby recesses. The screen-space estimate
cannot see behind a surface or outside the pane and gives no contact verdict. The lamp shadow and
the hand's contact report remain independent. The [cortical shader](../cranialDepth.ts) samples available
MRI in the registered sheet's rest coordinates, including its clipped patches. Its windowed signal
modulates colour and the shading normal only. The ordinary white-light view still suppresses synthetic
lesion contrast. Wet highlights, light scattering and metal finishes are illustrative. The vein estimate
keeps its own extent and motion, even if the label is broad or the model holds it rigid.

In the opaque Sandbox microscope, choose Navigate and Shift-double-click exposed registered cortex to place a mint
[ring](../pialAppearance.ts). Shift-double-click a different surface to clear it. Its centre is the
barycentric rest point of the drawn triangle. Each part follows the sheet through deformation and
clipping, so the ring can split or disappear. If the stream supplies `bodyCellsV1`, the exact retained
sub-sample at its centre can transfer to the matching `free-body:<id>` in this episode. The mark then
uses the piece's own depth-tested triangles and pose. Ownership loss clears it. Without that field
there is no detached-volume tracking. The [orientation guide](../orientationGuide.ts) shows the camera
frustum in mint on a sample of the original scalp surface when available. This is a locator on the
head at rest. Neither aid supplies inputs to the operator or physics.

[Instrument meshes](../operativeInstrument.ts) are carved out of the engine's own solids. In a native episode
those are the affine parts of `nativeWorld.assembliesV1`; a recorded slot supplies its contact capsules.
[Each form](../instrumentForms.ts) (blade, flutes, teeth, flat jaw, guard, paddle, seam, grip) is a distance
from the part's axis that never exceeds its radius, so a form takes metal away and adds none. Two limits are
[measured](../instrumentForms.test.mjs) for every profile, at five openings when it has jaws: whole drawn
triangles lie at most 0.05 mm outside the solid (the contact law's touching tolerance), and the solid's surface
lies at most 0.25 mm from drawn metal (one tissue sub-sample). Only a paddle uses the first: its flat face
bridges the hollows between the round strips. A thin native blade already has the radius of the simulated
0.38 mm blank. The bevel preserves that thickness within the contact solid. A
[roll test](../operativeInstrument.test.mjs) checks both faces and the tip section at three radii, since
the general 0.25 mm tolerance alone would allow a face to disappear.
The open mouth of the CUSA and of the Frazier tube is a declared
difference, since contact closes it. The jaws stand at the opening POSE publishes. While POSE says that the
engine drives the tool, the ring near the working end lights and a burr or cutter is drawn as the surface its
edges sweep. Neither reads a key or a request. On a stream without those fields the jaws keep the opening of the
slot's parameters. Forms are built once, in idle time after the episode starts. For these checks run
`node --experimental-strip-types --test src/viewer/{hostOperativeScene,instrumentForms,operativeInstrument,orientationGuide,pialAppearance,releasedInstruments,sourceContextMaterial,nativeRim}.test.mjs`
from `desktop/` with the project Python environment. For a hidden app comparison use the
[Sandbox session](../../../../docs/agent-index.md#build-and-test) with a prepared start, recording separately
from the timed run.

**Unassisted tissue colour.** In the Sandbox's [unassisted display](../../field-display.ts) the wall finish,
the cortical shader and the pieces take their colour from [`scanTissue.ts`](../scanTissue.ts): the registered
scan's brightness at the rest position of the tissue, so it moves with the tissue and equal brightness gives
equal colour whatever the label. The colours at the dark, grey and bright ends are declared material choices.
On a contrast T1 scan a dark place may be tumour, cortex, oedema or fluid, and the colour does not say which.
The slice shader returns the scan before any overlay is composed (`uSourceOnly`). Run
`node_modules/.bin/electron tests/unassisted-pixels.cjs [OUTPUT under testcases/]` from `desktop/` for the
hidden GPU comparison of both displays. It draws its own slice pane and wall patches with the production shaders,
so it proves the colour rule only: it opens no field and cannot see which surfaces the window draws.

**No surface of the lesion.** Where the prepared surfaces include the pia, the unassisted display draws neither
the lesion's own sheet nor, in a start without one, the label surface the viewer would draw in its place. Drawn in
the brain's colour it still showed through the pia where the label reaches it, and so told where the label is. The
pia and the cut walls carry every parenchymal cell. Without a prepared pia the label surfaces would be the brain
itself, and the lesion would show whether drawn or left out: the field is then covered, the window says why, and
it reports its display as `withheld`, for which an operator session gives no picture. The picture itself is the test:
[`scripts/unassisted_label_check.py`](../../../../scripts/unassisted_label_check.py) opens one start with its own
lesion mask, again to leave out what changes by itself, with no lesion and with a moved one, and requires equal
fields pixel for pixel, except for the corner readout with the running clock. The engine keeps the true labels, so nothing but the drawing can differ. Run it for the intact field, the opened dura and
a cut face, through the machine lock. It does not cover what a start's builder did with the label: a pia raised
over labelled lesion is the same in every run.

**Native aperture lighting.** The [wall finish](../cavityWallFinish.ts) keeps the tissue colours from
the local label weights. Under a coaxial lamp a round bore and a ball have much the same diffuse
shading. Light falls rapidly at the lip and more slowly down the corridor, with a higher share of
scattered light on steep walls. A narrow wet return follows the illuminated, sloping cut edge.
The facing floor retains a smaller highlight. Both use the diffuse light reaching the surface,
including its shadows. These are illustrative lighting parameters. Depth comes from the registered
pia, and a cavity hidden by a tool or retained surface stays hidden.

On the first native publication, the microscope lamp moves to 6.6° off axis and keeps
that angle at every zoom. Gloss on the facing floor is limited relative to its local diffuse
brightness so a large reflection cannot erase the identifying hue. Each native front casts into
the same shadow map as the rim and the tools. Its depth pass reads the same displacement atlas
as its colour pass. The registered opening axis determines how obliquely the lamp enters the cut.
Opposite slopes in the current depth buffer cancel on a plane and darken nearby concavities.
Actual shadows and the wet-film response both follow the loaded geometry.

Where source contrast is enabled, the cut uses the same windowed, trilinearly interpolated
acquisition as the pia. Undeformed voxel coordinates anchor the sample. It changes brightness
and the shading normal only, before injury and film colours. Out-of-bounds samples, disabled
signal and synthetic lesion imprints in ordinary white light receive no intensity modulation.
The signal does not change segmentation, collision, depth or the shadow silhouette.

On the
[registered pia](../pialAppearance.ts), the posed normal redistributes part of the direct
return toward a broad, oblique source in camera space. This makes opposing slopes read differently
without displacing the surface. The microscope keeps its colour and depth target and the lamp
keeps its shadow map across Reset. The renderer releases both at teardown.

The [spherical section test](../nativeRim.test.mjs) requires the floor of a
bowl to be no brighter than its walls at fixed tissue class, separately from
the mixed-tissue continuity check.

**Native motion at a cortical opening.** The [cortical sampler](../nativeCorticalMotion.ts)
uses the accepted FIELD's rest-cell displacements in RAS mm. A separable
[1,2,1] average over retained brain cells extends them into the cut, counting
an absent row on retained tissue as rest. The inverse linear affine converts
the average to voxels. One trilinear map and its analytic inverse-transpose
normal transform pose every wall tile and weld vertex. The sampler caches
eight corner references per voxel for this FIELD only. Sliver constraints
share corners within an immutable tile. The native wet coat keeps its shader
material until the field resources are cleared. A changed floor rewrites
the resident draw buffer, growing it only when needed. During synchronous
native coating the filtered floor borrows one pool of corner and face
tuples. It records the wetter of the same two cell probes (first wins a
tie) while testing coverage. Tile indices are local, so corner reuse ends
at each tile boundary. Only the two offsets from the mean owner normal
are fixed per face. A weak map keyed by immutable tile geometry keeps
those offsets in double precision. Each read rewrites a float32 tile
scratch buffer with the current pose and checks the current ledger.
Replacing a tile retires its probe vectors, including when the new tile
shares the old index array. See the [M1 comparison](../../../../docs/rehearsal-performance/20-the-first-cut-and-the-install-credit.md#wet-floor-allocations).
Ordinary floor readers, including the supported
film solver, never borrow these tuples. The opened edge of
the pial patch copies the wall's float32 sum of rest position and offset.
The patch interior and six adjacent rings of source faces use the same
field, including vertices missing from the sparse sheet packet. Six more
rings blend smoothly back to that packet. The outer patch boundary keeps
the interpolation of its unsplit source edge. For a face with an altitude
below 5% of its longest edge the displacement relative to that edge is
limited to 45% of the altitude. Up to one eighth of the longest edge, a
wider face gets this correction only if its predicted normal would turn
through at least 90 degrees. The correction is shared at identical rest
coordinates across tiles. This is a bounded iteration, with no guarantee
of injectivity for arbitrary displacements. A tile-only edit reports the
loops still on screen, including any missing distances. For an incomplete
tetrahedron the original `rimFallbacks` count remains. For lighting, an
unsupported axis can use a parallel pair of signed samples with midpoint
within two sample spacings. `rimEstimatedNormals` counts these estimates
only if all axes have support and the result is nonzero. No missing
distance is populated and the cut and clipped edge do not move. This reconstruction
is for display only. It cannot recover a split element from cell averages.

The renderer holds the installed sheet, patch and tiles until the result
digest matches the admitting view. A new deformation can certify unchanged
wall rows with an older content revision. Every held tile then moves in
the same display task, even when no rim or tile was rebuilt. The
[delayed-reply test](../materialBoundarySurface.test.mjs) checks both cases.
The [loaded sphere](../nativeRim.test.mjs) checks a 2.1 mm displacement with
shear, welded edges within 0.00001 mm, positive face orientation, edge
stretch below 1.10 and longest-edge-to-altitude ratio growth below 1.25.

The modeled tumour retains its already
smoothed launch mesh. Colour, shadow and picking clip it in the same rest coordinates as the
interior tissue, which the distance wall supplies. Neither the source label mask nor measurement
ownership changes. Inspection combines the drawn pieces on demand.

The [opening groups](../nativeCutRegions.ts) join overlapping stencil boxes, in three dimensions
for cortical tiles and in sheet columns per head tissue. A changed group rebuilds its complete
closed loops, including any touching cuts. Distant clips and welds stay resident. Head clips
query source triangles in eight-cell bins. The [cortical](../nativeRim.test.mjs) and
[head](../nativeHeadBand.test.mjs) checks compare the held pieces with fresh full builds over
growth and reset. Group discovery still visits all opening keys. A changed cortical opening
reassembles the output arrays of all rim groups. The clip texture grows with padding and copies
its prior extent on growth. A new
transport or shift can require posing held pieces again. The complete FIELD buffer merge and
individual-frame and input timings are covered in the
[December 14 record](../../../../docs/rehearsal-performance/14-pinned-local-operative-cutaway.md#native-cut-through-the-desktop-december-14).

The binary `pia-clipped-v1` material band uses the posed field gradients already computed from its
0.25 mm samples for lighting. Python distance-row bands shade with the normals of their posed triangles.
The native front uses its interpolated field normals. At a shared rim the sheet supplies the
motion but the wall keeps its own normal, the negative gradient of the signed cut in the
intersected tetrahedron. A stroke limit can leave a volume of retained samples clamped
to +1 even though the swept tube reached farther. Reading that sign constraint
as a precise distance pinned crossings to a row of corners, a toothed
silhouette against the deeper floor. In native gap mode, for interior cortical
rows without a pia channel, the display detects a +1 sample with a +1 neighbour
on each axis. Within one lattice step of that plateau it estimates magnitudes
from signed occupancy with a separable [1,4,6,4,1] kernel, preserving every
sample sign. The tile, normals and clip use the same result. A changed sample
invalidates the neighbouring stencils too. This can shift the crossing along
its existing edge. It changes neither physical rows nor the grid archive.
The [shaft regression](../nativeRim.test.mjs) bounds silhouette error to half a
sub-sample and checks incremental edits against fresh builds.

Rim and tiles share a trilinear field of signed rest-space distances to pia
sampled at cell centres (8 mm search, saturated at that depth if unavailable).
The native finish interpolates the smoothed class weights without sharpening.
A deeper tissue probe fades in as label coverage falls. The floor receives
the lamp's directional diffuse light, with aperture transmission decreasing
smoothly with depth. Walls receive more fill than the floor, which still
suppresses the coaxial highlight from sheen, clear coat and the wet lobe.
Recorded films use the same sites on the rim and interior. The analytic section
test bounds the change in diffuse linear RGB to 0.01 per 0.01 mm before
local occlusion, texture and specular. The carved texture still provides
local obscurance and clips the deeper layers. The renderer links the wall material at opening, before the
first cut. Both December 12 timing packages carry four removal
samples per 1 mm cell axis, giving 0.25 mm sample spacing. PTNT_9458 corridor 1 supplies the
`pia-clipped-v1` occupancy mask and CTRL_1277 supplies the `pia-clipped-v3` signed-distance rows.

**Wall normals.** These are per vertex, not per face: the gradient of the band lattice at the vertex's nodes, interpolated with the vertex's own weights. Under v1 the field is blurred. Under v2 and v3 the field is the engine's phi_uncut itself, and 98% of v3 wall vertices read a clamped node (no row, removed whole, unlabelled). That makes the field a step, whose central difference is locked to a lattice axis. The node gradient is now the central difference averaged over 3×3×3 neighbours (Sobel weights). The spread of vertex normals within a triangle drops from p90 37° / p99 71° to p90 23° / p99 39°. No vertex moves, and the wall still equals the engine's to 7e-6 mm. The pocket in rim-close is not the band: it is unchanged with the band wall or the pial patch hidden, and is there before any cut. It is the registered source cortical surface (0.71 mm edges, dihedral angles up to 47°, smooth vertex normals).

### Response gate: the band build kept local (December 11)

The incremental band builder (`MaterialBandBuilder`) kept the lattice local but ran phases (a), (b), (c), the
compaction and the core's tissue attributes over the whole band on every build. Each is now kept between builds:

- **Pial clip (a).** A source face is clipped as a pure function of the face and the lattice nodes in its box grown by
  one node (`PialFaceEntry`). Sub-vertices have integer keys (a source vertex; a point on a source edge at weight
  i/2^levels; a point inside the face), and positions by a canonical formula. The bisection keeps the string-order
  direction of the former clip. Faces are joined in ascending order. A sub-vertex is owned by the lowest near face
  that holds it: the face itself, an edge's two faces or a vertex's ring (`pialRing`, CSR once per mesh). A crossing
  is owned by the first face that emits it. Entries whose box the edit's lattice region does not meet are reused.
- **Wall (b).** Each crossing cube keeps the lattice edges it refers to, in call order, and its oriented triangles over
  them. Each lattice edge (lower node × 8 + one of the seven Kuhn directions, in a typed table) keeps its vertex
  record. Stamps per node (`cubeAt`, `edgeAt`) mark the edit's region, and for edges also the region of the shading
  field rewritten, grown by the two-node Sobel stencil. Vertex ids are still given in cube order, so the build is
  the reference build. Under v3 the crossing list leaves out cubes with no node inside the pia, as phase (b) already
  did (165 k listed cubes went down to 10 k).
- **Weld (c).** Wall loops count only edges with both ends on the restriction. The weld's half-voxel buckets use
  integer keys.
- **Tissue attributes.** A vertex whose position and normal bits are unchanged reuses its tint and tissue weights.

Proof. `band_bench.mjs` rebuilds every recorded request with the reference build (`buildMaterialBand`) and compares
every drawn array byte for byte with the incremental build (positions, normals, owners, node tables, pial face and
barycentrics, wall index, patch, hidden faces, carved field, tint, tissue). On six recorded sessions under v1 and v3 (99 requests) the incremental build is byte-identical. The reference build itself
changed only in the pial clip's barycentric arithmetic (compared with the committed clip). The
triangles index the same vertices in the same order, and each vertex is on the same face. 60 of 3,950 (v1) and 21
of 1,388 (v3) patch vertices differ by one float32 ulp of a barycentric (at most 2.4e-6 voxel). The former value
carried projection noise that depended on which face had reached the point first. That noise cannot be kept by a
build whose faces are independent.

Item (d). When only the transport, the scenario shift or the pia changes and the band does not,
`poseMaterialWallInPlace` rewrites the wall's motion and posed-normal attributes where they changed and uploads
them by sub-range. The geometry, the piece and every other attribute stay resident. The values are those of
`materialWallGeometry` (`materialBoundaryDisplay.test.mjs`).

Renderer follow-up. After a band is applied, the renderer rebuilds the fluid floor from the new wall
(`fluidFloorGeometry`, the wet coat's source). A direct read of the wall's plain float arrays now replaces the
per-vertex `Vector3`/`toArray` path, with the same values: the second test of `materialBoundaryDisplay.test.mjs`
compares it with the accessor path on an interleaved copy. The follow-up fell from 37-40 ms to 11-13 ms (median).

Measurements are in the [performance record](../../../../docs/rehearsal-performance/06-scenario-mode-of-the-hidden-harness.md#response-gate-the-cavity-band-kept-local-in-the-renderer-december-11).
