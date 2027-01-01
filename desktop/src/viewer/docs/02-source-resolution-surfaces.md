# Viewer contracts · Source-resolution surfaces

Part of [Viewer contracts](../README.md).

### Source-resolution surfaces

**Native static cuts.** Only an episode with `started.engine === 'native'` and
`material-mask-v1` carries the baseline removal set into the viewer. Keep the
authored exposure for that baseline. New scalp (skin, subcutaneous tissue and
galea), skull (cortical bone and diploe) and dural cuts come from FIELD 6,
including partially cleared cells. Cells outside the pia table use their full
mask at rest. A cleared bit in one tissue cannot open a neighbouring layer.
Python episodes retain the authored seam, flap, kerf and vacancy paths.

[The native head band](../nativeHeadBand.ts) uses one signed field per
tissue. Native gap rows carry the removed label's cut distance through
the space between label and sheet. Older streams extend the nearest sample
along the dominant exterior axis. Intersections with the source triangles
bound the wall between skin and skull or between the two skull tables. Dura
uses the displayed sheet and its assumed thickness. Interpolation uses the
local material fraction while preserving each sample's sign, including a
one-sample gap. The existing tetrahedral march, shading normals, source-face
subdivision and weld use this field for both the wall and the sheet edge.
The wall uses the existing layered cut-face
finishes. The opening footprint also trims the planned ink crossing a cut.
The cortical band still uses its own pia. Its local rows follow the grid's
cell-box stencil around lost brain samples, keeping distant head edits out
of the cortical clip texture. Head cuts rebuild in the band worker and
install with the corresponding cortical surface. This is a
static display model for the operative field, without fragment or flap
dynamics. [The synthetic check](../nativeHeadBand.test.mjs) requires the shared
rim to agree within 0.00001 mm on tilted source sheets.

A positive distance in the next tissue cannot supply missing scalp or bone.
At the inner boundary the [column rule](../headCutTermination.ts) continues
a negative cut distance across the gap to the registered sheet only where
the last physical sample is gone. This leaves the roof and the next tissue's
own field intact.

A signed cut that stops immediately beyond a lost bone face has no usable
crossing for the lower table. For that opening the [retained bone
surface](../retainedBone.ts) uses faces of the actual remaining samples.
It clips both registered tables over edited columns, carries source triangle
coordinates through the clip and joins the perimeter to the retained faces.
The inner table continues over the first undisturbed sample beside the cut
to keep a registration offset out of the aperture. Clip the outer sheet in place. Split the cut wall at the
intersections with its source triangles. At each boundary pillar fit
the upper vertex to the clipped sheet and reduce that displacement
linearly to zero 2 mm down the physical wall, along the projection axis.
This transition inherits the error of the registered sheet. Measure it
separately from the retained bed below. The shoulder shares the original
surface finish. A missing distance alone keeps the signed band with its
extension through unmeasured gaps.

Inside the bore, lift the concave corner of a fully supported floor step
by 0.32 of a sample toward the next tread. Keep unsupported edges, lips
and overhangs in place. Average incident normals over connected triangles
for the lighting. A thin lip may still show steps against the membrane.
For diagnosis, set `HeadSource.exactBoneFaces` to `true` to omit this fit
and the upper wall transition. Neither mode changes contact or material state.

The [oblique exposure test](../headCutExposure.test.mjs) compares first
hits, including the patches, with an independent walk through retained
quarter-millimetre boxes. The bone fixture allows zero label errors,
including edge rays, in both fitted and exact modes. For rays that first
enter a cut face, it also requires at most 0.125 mm error along the ray.
It reports offsets on intact source sheets separately. That depth test
covers the fixture view. It gives no guarantee at arbitrary incidence.
Separate views cover a thin lip, a grazing exit
and a complete scalp clearance. Seeing the membrane through part of the
opening does not establish tool clearance. The [material
tests](../boneBedFinish.test.mjs) cover a cooler, glossier membrane with
diffuse scatter, warm bone and a darkening at the inner edge based on the
remaining wall depth. Reflectance and the 0.20 mm rim are illustrative.
There is no identity overlay or new information about the anatomy.

A head delta that re-cuts an opening on the same sheet updates that sheet's
working index in place. Only triangles whose hiding changed are written and
uploaded, by ranges. The first cell sets the opening key. If it changes, the
old key can end in the same update that installs its successor. Retirement
restores only faces that no current opening hides. The last opening to leave
the sheet restores its original index. Replaced bone and drilled-hole wall materials are
disposed only after the next submitted frame
(`OperativeSourceScene.releaseRetiredMaterials`). Their identical successors
then reuse the cached WebGL program instead of compiling it again. The head
band test compares the in-place index with a fresh install (A11).

Accepted surface motion of the native direct path (a soft layer, identity raster, no
vessel region) is posed in the vertex stage (A12). The static buffer keeps rest
positions. Two corner-slot attributes address a residual texture with one texel
per active cell (`AcceptedResidualAtlas`). They are rebuilt only when the cell set
changes. Each tick uploads, by row span, only the residuals a drawn vertex reads.
The shader evaluates the CPU's C1 stencil, shift and cofactor normal on the material
and its shadow depth material. Rays use a posed copy made only when a ray tests
the mesh. Registered consumers keep a zero offset. `accepted-surface-cpu-pose`
selects the CPU path. Sliver-protection override texels are written from the
current pass's corrections (`NativeCorticalMotion.eachCorrection`) instead of a
lookup per tile vertex. `native-override-per-vertex` selects the old loop.

**Sheets under the pia move with the tissue.** In a native world the white-matter, arachnoid and tumour surfaces
follow the walls' own displacement (`NativeDisplacement.follow`). Their geometry stays at rest. A vertex reads the
eight filtered corners a wall vertex reads at that point, and it is bound to them once tissue near it has moved, so a
sheet and the wall in front of it are posed by one publication. Rays meet the displayed triangles, and the cavity clip
reads the resting point. The residual texture above poses a tumour surface only where no displacement texture exists
(no registered pia, or `native-display-cpu`). It carries at most half a cell, because the Python engine's own raster
carries the rest. Used alone in a native world it left the tumour surface at rest wherever tissue moved further.

The cut wall follows [NativeCorticalMotion](../nativeCorticalMotion.ts): a retained cell's centre has the engine's
own displacement, and an emptied cell's centre continues, in a straight line, the pairs of retained cells that lead
to it (without a pair, their weighted average). `RESECTIONLAB_REFERENCE_PATHS=native-cortical-tent` selects the
former field, an average over the 27 cells round every centre. It fell short where the push is steep, so a strap
less than a cell thick that the engine held in front of an instrument was drawn inside it.

A cut keeps the cortical stencil field (`NativeCorticalMotion.retain`). Only
stencils within two cells of a changed cell are re-weighed
(`native-cortical-fresh-field` builds a fresh field). The sliver correction index
survives tile changes. Per-unit hot loops pass the array holding a position, not
its coordinates: `sampleIn`, `correctionIn`, `rayMeetsBox`, `poseVertex` with
scratch arrays, and the wet coat's direct attribute writes. Doubles passed to or
returned from calls that are not inlined are boxed, which allocated gigabytes per
minute. Keep the arithmetic and its order when changing these. The tests compare
results bit for bit (A12).

[Native display installation (A13)](../../../../docs/rehearsal-performance/27-install-proportional-to-change-a13.md#install-proportional-to-change-a13-december-20)
uses the far end of the same atlas for the accepted residuals. Its base
moves when the texture grows. The registered UNKNOWN flag depends only on
the mask and the active support. It stays resident through residual changes.

**Ordered native first frame (A14).** Opt in with
`RESECTIONLAB_REFERENCE_PATHS=native-first-surface`. The default stays
on A13 because the synchronous guard can stall a late cut.
The source scene prepares a complete
unit before admission. [The clip](../nativeFrontTiles.ts) and the
[interior surface](../nativeSampleSurface.ts) read the same signed 4³ samples
per cell. Texture clipping alone would leave a hole without a floor.
The direct path visits the same six tetrahedra in each crossing cube,
deduplicates exact zeros, bisects each supported crease and winds faces
using double-precision rest positions. A cube meeting the pia goes
through the full registered restriction, loop walk and weld. The first
scalp, skull or dura edit can attach [head cuts](../nativeHeadBand.ts)
to the existing cortical row base within the same episode and baseline.

The [pose solver](../nativeBandPose.ts) runs locally for that unit, including
the coupled edge guard, wet faces, clot blocks and ordered liquid slabs.
The hands, grip, registered surfaces and displacement texture all use
that same snapshot. No contact is predicted and no intermediate frame
is interpolated between ticks. The full geometry of the film and coat
follows the floor from the first draw. Only a small secondary wall
colour contribution can arrive later. The first tissue probe is the
ordinary trilinear sample 0.35 cells into retained tissue. With less
than 99% label support or a nonzero vessel weight both probes are
immediate. Otherwise the [lighting worker](../nativeWallLight.worker.ts)
can finish the coverage-weighted one-cell probe. Its result can write
only tint and tissue weights. The current block generation owns those
writes. A pose change reuses the block. A replacement, removal or Reset
invalidates the old address, even on identical coordinates.

For a fixed pose the displacement between the first and refined surfaces
is therefore **zero everywhere**, including triangle interiors. The
[index and vertex checks](../nativeRim.test.mjs) compare every position,
index, weight, owner, normal, patch and clip row with the earlier builder
under advancing and receding cuts. The [first-frame test](../materialBoundarySurface.test.mjs)
withholds every worker reply. [Head tests](../nativeHeadBand.test.mjs)
compare a new opening with a fresh build. [Colour tests](../cavityTissue.test.mjs)
check the refined values against the full calculation. For the timings
and paired images see [A14](../../../../docs/rehearsal-performance/30-first-drawn-contact-a14.md#first-drawn-contact-a14-december-20).

The active A14 surface and the ordinary native wall worker both keep
the signed lattice scratch and a per-block [tissue table](../cavityTissue.ts)
across revisions. Exact position and normal bits determine a hit.
Unresolved deep probes stay out of the reusable rows. The direct path
sends only uncertain second samples, keeps local recovery input, and
reuses the transfer after copying the returned colours. The guard
indexes corners across blocks but executes every clamp in the original
order. A native episode updates the packed labels from [mask rows](../nativeMaskRows.ts).
Each row compares an immutable owner grid plus that unit's complete
overrides. Consumers requesting a mask still see the full private
raster. Only the exact predecessor token permits a short patch, so
skips and seeks compare the complete old and new sets of changed
cells. [Volume tests](../../../tests/modeled-volume.test.mjs) also read the
snapshots after eviction. When a unit only removed cells, none of them
moved or part of a displaced flap, [`modeledVolume`](../../modeled-volume.ts)
reads just those cells: overrides, masks and the flap remainder extend the
state before it. Anything else derives the whole state again. Select
`native-temporary-buffers` to compare the previous storage and union path. The same switch restores three per-unit
allocations that R1 removed: the accepted residual cells and slots, which
now persist across units with a per-unit stamp; the atlas's set of corrected
texels, now a stamped list; and the dirty row span records, now reused.
The atlas reads corrected points through `eachCorrectionAt`, which passes the point vector rather than three
loose doubles. The pia's incremental normals return their moved and renormalised vertices as views of
reused scratch on the native sheet; callers read them before the next update.

For scalp, skull and dura openings, the worker scans shared cube faces in lattice order and passes only
mixed-sign cubes with at least one corner inside the shell to the existing tetrahedral march. One bounded
`NativeCrossings` table retains signed crossings only while lattice origin, size and spacing match. The old
edge needs identical restriction values at both endpoints and unchanged distances in the two-node normal
halo. Above 524,288 nodes or 24,576 candidate cubes the worker runs without retaining crossings. Signed cuts
read the original distance array for shading. Mask-only cuts keep their separate blurred copy.
With explicit gap rows the worker groups changes only in affected layers. For a completely removed cell
whose signed samples all stay strictly negative, it stores the new row without rebuilding if the cell is
outside every mixed cube's gradient stencil and every registered triangle's interpolation and rim-normal
neighbourhood. A later rim edit reads the updated distances. A crossing in another layer has no bearing
on this test. `native-temporary-buffers` restores grouping all layers, rebuilding edited interiors, the
full lattice walk, fresh crossings and separate copy for both paths.
[Head band tests](../nativeHeadBand.test.mjs) compare the candidate cube order and every output buffer
through repeated edits and removal.

For the native sheet each moved vertex already identifies the affected
faces. [Normal admission](../incrementalVertexUpdate.ts) shares each
unrounded triangle cross across those vertices within one pose. A
direct-mapped conflict recomputes it. Accumulation order and Float32
rounding stay unchanged. A [wet block](../surgicalFieldOptics.ts) keeps
its last displayed corners and gravity vector. Only changed corners
need new decimal seam keys. A moved block or changed gravity needs
new extrema. The cross-block sum is valid while keys, block order and
fills match. Otherwise it replays every contribution in face order,
including stationary neighbours. The pose field indexes present
displacements in 256-cell pages and validates the current key before
each lookup. `native-full-reductions` selects the former computations.
[Normal tests](../incrementalVertexUpdate.test.mjs), [wet floor tests](../wetFloorBounds.test.mjs)
and [tent tests](../nativeRim.test.mjs) compare the arithmetic directly.

The hidden frame trace now includes `native-content-ready` when
the renderer first settles a native unit, and `contentRevision`
for the admitted 3D state at draw. These share the renderer's clock.
The [session budget](../../../../scripts/native_session_budget.py) uses
the last strictly earlier ready unit, even when a successor arrives
before the fence. It reports missing evidence and [both unmatched
input classes](../../../../tests/test_native_session_budget.py) separately.
The original geometry demand flag and visibility clocks are unchanged.
On the worker-first path a successor is almost always waiting for its wall or pose, so the stricter admission
check left most frames without `contentRevision` (6,276 of 27,042 unproven in R1's session). A frame now also
reports the drawn view's revision when its own band digest, displacement, removal and cut transport are the
ones drawn (`OperativeSourceScene.drawnBandIs`) and no liquid, admission slice, source motion or pial worker of
it is outstanding. The audit then measures whether a ready successor should have been drawn instead.
`native-content-admitted-only` keeps the stricter rule. See the [test](../incrementalAdmission.test.mjs).

The [renderer](../VolumeRenderer.ts) checks the previous draw's sync
between synchronous admission steps on this path. A timed-out check
leaves the scheduled poll intact. A completed frame cannot start the
next draw halfway through a buffer swap. A unit or pose is drawn as soon
as it is installed, and a unit that also changed the displayed anatomy
commits in the same step when nothing is left to prepare. A change in
either hand or in a parked instrument invalidates the microscope
picture, including when a pose arrives ahead of a field. While nothing
new has arrived, the live picture repeats every 28 ms. A repeat holds
the GPU for 10–15 ms and the next unit would wait for it. Select `native-timer-only` to compare
the prior schedule. [Tests](../anatomyWorkspace.test.mjs).

A live native view flushes the draw commands before the synchronous
depth probes on `anatomy-frame`. The probes still use the submitted
pose and geometry. The same single GPU fence after the listeners
controls completion and publication. Set
`RESECTIONLAB_REFERENCE_PATHS=native-late-flush` to flush only after
the listeners. [Tests](../anatomyWorkspace.test.mjs).

Both native paths keep [slice textures](../sliceFrameCache.ts) through
3D-only changes. A volume commit, cursor, fusion, layout, framing
or appearance change still invalidates them. The [microscope](../microscopeOptics.ts)
can reuse its full-size colour and depth when a stationary scene is
asked for another refresh without any change. In a settled live field,
a new unit can keep the microscope revision when only the clock has
advanced. Compare the field and geometry revisions, both sets of
displayed poses, activation and the other scene inputs. A separate
change such as a lamp adjustment invalidates that comparison. View
and projection matrices and both dimensions must still agree. Each
unit still runs the optics composite and takes its own fence. A camera at rest wanders by some 1e-14 because the
orbit controls rebuild it each frame; it is compared with the view
that was drawn, to one part in 10^10 (`native-exact-view` asks for equal
bits). A unit that arrives while the GPU is busy asks for its frame
again when the fence completes. That second request changes nothing
and no longer invalidates the picture (`native-request-again`). Select
`RESECTIONLAB_REFERENCE_PATHS=native-unit-redraw` to force the previous
redraw on every unit or pose. Select `native-full-redraw` to turn off
both microscope and slice reuse. See [the pixel checks](../../../../docs/rehearsal-performance/30-first-drawn-contact-a14.md#first-drawn-contact-a14-december-20).

When the microscope and lamp stay still, [draw indices](../nativeDrawRanges.ts)
can exclude groups of 96 consecutive source triangles outside both frusta.
The test includes whole boxes, displacement in each voxel axis and an
extra voxel of slack. A small orbit drift can retain the list only
when every clipping plane stays within a quarter voxel of the plane
used for that list over the entire displaced sheet. This covers fixed
scalp and skull, the registered pia and the underlying white matter.
The original geometry remains available for picks, edits and the first
draw after a topology change or a move outside these bounds. In the live microscope, select `native-all-indices` to submit
the full meshes. [Coverage](../anatomyWorkspace.test.mjs) includes a
hidden caster inside the lamp frustum.

Anatomy behind intact bone is left out of those lists too ([BoneCover](../boneCover.ts)).
After the eye, lamp and bone have been still for 250 ms, the opaque skull is
drawn alone and its depth read back as 4-pixel tiles, each holding the farthest
depth in it and its neighbours. A group of triangles is skipped only when its
displaced box, with an extra voxel of slack, lies behind bone in every tile it
touches. The eye and the lamp keep separate lists, so a hidden sheet can still
cast a visible shadow. Any change to the view, the lamp, the bone's shape,
position or material, or a drilled cut cancels the reading at once, and the
whole frustum is drawn until the next one. Vessel batches follow the same test
per path. Select `native-draw-hidden` to draw everything in the frustum.

The bone flap is drawn before the other surfaces, so that what it covers is not
shaded. Skin, scalp walls, dura and the fixed bone share depths with their
neighbours, where the draw order decides the picture, and keep their turn.
Select `native-draw-order` for the previous order. Neither changes a pixel;
[the tests](../boneCover.test.mjs) cover what cancels a reading.

A live episode outside the microscope goes through the
[exterior pass](../nativeExterior.ts): Hands opens there and enters the
microscope when the camera is first turned. It uses the same lists and the same
proof that nothing has changed. It draws into the pane as before and puts an
unchanged pane back from an exact 8-bit copy. Select `native-exterior` for the
previous direct draw.

The A13 reference path (`RESECTIONLAB_REFERENCE_PATHS=native-worker-first`)
retains the installation credit through a second worker reply ([NativeBandPose](../nativeBandPose.ts)). It keeps
the ordered rest blocks, continues the V5 field into the opening and applies the coupled
edge guard. Each corrected rest point carries the foot, bend and length
limit of its last projection. The shader applies that limit at every
copy of the point, including welded patch vertices and wet faces. The
worker also computes the twelve-ring transition onto the registered
sheet. The sheet keeps its indexed normals, including hidden neighbours.
The patch reads source rows and barycentric weights from the atlas.
Ray and inspection requests resolve CPU mirrors on demand, after a
conservative displaced-bounds test where available.

Wall spot and streak inputs fit in 32 vertex uniforms for small ordinary
site lists. With more marks, [NativeFilmBlocks](../nativeFilmBlocks.ts)
keeps the stopped sites within reach of each rest block. The reply
includes clot values only for new blocks or changed local sites. More
than 32 active sites, finite run lengths and partial stops retain the
complete indexed CPU evaluation. The coat follows its floor. The pose
worker resolves [liquid levels](../nativeLiquidJob.ts) in cell order and
returns the wet face offsets, cells and corner motion for the coat.
An early synchronous read resolves the same snapshot locally.
[Fluid](../nativeWorld.test.mjs) and [floor](../wetFloorBounds.test.mjs)
tests compare the two paths.

The [probe broad phase](../nativeRayBlocks.ts) groups consecutive triangle
runs on the rest sheet. The worker builds bounds once. The renderer
expands each run by the farthest its own vertices are drawn from rest
in each reply, so tissue moved under a retractor does not slow a probe
elsewhere, and tests candidates in original order. Accepted surfaces use their own
worker and the interpolation bound. Until bounds arrive, probes retain
the full search. Picking uses the exact posed triangles in either case.
Set `RESECTIONLAB_REFERENCE_PATHS=native-display-cpu,accepted-surface-cpu-pose`
to compare with serial guard, patch, film, coat and accepted motion.
[Guard and weld tests](../nativeRim.test.mjs), [film tests](../cavityWallFinish.test.mjs)
and [shared texture tests](../acceptedSurfaceMotion.test.mjs) exercise these paths.

A native band gains its head part (`MaterialBandInit.head`) only with the first scalp,
bone or dura edit beyond the baseline. That edit joins the band that is drawn: `attachHead`
gives the worker the three layers against the rows it already holds, and the worker, the walls
and their shader programs stay. With the engine's wall (default, `episode-page-wall` for the comparison) the worker builds the three
layers alone (`headOnly`), and the picture does not wait for them: see late cuts below. With a build still in flight, another baseline or
`RESECTIONLAB_REFERENCE_PATHS=native-head-rebuild`, a whole new band is made. The band it replaces
stays drawn, with its walls, tiles and pial hiding, until the new band's first result
draws; `dropRetiringBand` then removes it in the same task. A Reset still keeps or drops the band as before.
[Test](../nativeHeadBand.test.mjs): both ways draw what a fresh scene draws.

The three layers are built in [tiles of 8 × 8 cells](../headCutTiles.ts) across the outward axis, so an edit costs its own
neighbourhood: it works out the columns of samples it changed, marches the wall of their tiles, and sends the pieces that are
then different. The rim at the registered sheets runs round closed loops and stays one build per cut with held crossings, so it
still grows with the length of the cut; an edit that stays clear of the sheets, as when a cut deepens, leaves it out. A wall vertex may face one in another piece ([facing walls](../cutGap.ts)). The page poses,
and measures the gap of, only the pieces that moved or were exchanged. A shallow cut takes the thickness of the whole tissue
for its layers. `RESECTIONLAB_REFERENCE_PATHS=native-head-whole` builds each cut whole after every edit, as before.
[Tests](../headCutTiles.test.mjs) hold random sequences of cuts, deepening and removal byte for byte against a fresh build of the
end state, and against the whole build.

**Late cuts.** A unit is drawn with the engine's wall, its tissue motion and its tool poses as soon as those are there; the scalp,
skull and dura surfaces that its edit changed are exchanged when their build ends ([`lateHeadCuts.ts`](../lateHeadCuts.ts)).
A build takes every edit that was sent before it began, so the drawn cut is behind by at most the build in progress and
the next, and is exactly the surface of all edits once they stop. It can only lag: a reply is held until the unit it belongs to is drawn,
so nothing is shown cut that the drawn state still holds. The first opening of a band, and a unit in which tissue comes loose as a
body, are still drawn together with their surfaces. A build that fails is done once more, whole. Each exchange is logged as `head-cut` with
the newest `wallRevision` it shows, from which the lateness of the cut is measured apart from that of the tools.
`RESECTIONLAB_REFERENCE_PATHS=native-head-in-step` makes every unit wait for its cuts, as before.
[Test](../headCutTiles.test.mjs): every state it reaches is the one drawn in step, and no reply is drawn before its unit.

Native wall films (`updateNativeBleeding`) are cached per piece. A piece is
refilmed when its geometry, position array or version, film attributes,
sites or gravity changed. A cut that replaces one tile no longer refilms the
whole wall.

An attached scalp opens along successive severed skin attachments. A cut
confined to the galea leaves the surface intact. The exposed banks use the
source skin and the skin-to-base thickness. Seeking backwards or placing
the first local stitch restores the appropriate surface and pick geometry.
In the recovered host episode, action 11 left the surface intact, action 38
exposed the left arc up to the blade, and action 90 exposed the full U.
The 1 mm edges are stepped and the source has no scalp vessels. The intact
skin and wound banks share an initialized material for the first incision.

As the burr cuts the outer and inner tables, the source skull is clipped
against the accepted bone removal. The new walls meet surviving material on
both the fixed skull and the transported flap. At recovered EDEN1277 actions
114, 156 and 182, matched microscope views at 1440 × 900 and 1050 × 720
show the pilot hole under the burr, the incomplete kerf, then both sides of
the lifted flap. The cut edges retain the 1 mm working-grid steps.

When the opened host-rehearsal case has an `operative-source-surfaces.npz`
beside its file (built by `scripts/build_operative_source_surfaces.py` for that
exact case version), Rehearse reads it through the read-only
`operativeSourceSurfaces` operation (`../operative-source-surfaces.ts`; the
engine checks case, host, grid and every array digest and keeps the arrays'
transfer files until the next case install, and the renderer reads each as a
transfer asset whose bytes the main process checks against that digest) and
draws skin, outer and inner skull, dura, cortex, white matter, tumour, vessel
tube walls and tract streamlines from it instead of the voxel meshes of those
layers (`operativeSourceScene.ts`). The meshes stay in source-voxel
coordinates of the working grid, so materials, the scan-intensity shading,
brain shift and injury marks apply unchanged. The engine keeps every cell,
count and pick:

- Inside a body outline (`bodyEdgeMm` > 0) the scalp, bone and dura vertices
  move with that body's engine cells by the per-cell rigid transforms of the
  voxel flap (`ExposureBodyTransport`, tent-weighted over the eight
  surrounding body cells, else the nearest within 4 cells). Removed body IDs travel separately
  from retained centers. The flap keeps original source IDs for clipping and rebinds motion
  when the compact pose array changes, including when seeking backward. Once a body has
  moved, its sheet is split along the outline with a kerf of 2.2 mm (scalp:
  the wound edge's retraction), 2 mm (bone) or 0.6 mm (dura); vertices near
  the outline's hinge points are not split, so a hinged flap stays joined to
  its base. Scalp and bone cut faces are closed by a smooth wall from the
  outer surface's cut edge straight down the exterior normal to the inner
  outline; the fixed scalp edge slopes 0.8 mm (skin retracts more than galea).
  Each wall carries its depth below the cut (`cutDepth`, `cutTotal`) and
  `sourceCutFace.ts` draws its layers from it: on bone two pale cortical
  bands (outer table about a third, inner about a fifth of the measured
  thickness) round a red-brown cancellous diploe; on scalp epidermis, dermis,
  lobulated fat, a white galea and pericranium. These are illustrative
  proportions, not segmented layers. The bone walls of a native cut and the edge of a freed
  bone are the exception: they carry `cutMarrow`, the label of the cell behind each vertex,
  and show diploe only where the model is cancellous (`isMarrow`, the engine's own name rule).
  A vault without such cells is drawn as solid bone, as the drill meets it. The dura's cut edge is a 0.6 mm wall
  (the asset's assumed thickness) down its normal. Bone surfaces carry a
  subtle mottling and foramina in rest coordinates (the parked flap keeps
  them); the dura is pale with a fine grain and its back face (the inner
  surface of a reflected leaf) paler still. The scalp flap's underside is the
  outer table under its outline, carried with it in a galeal tone. Before a body moves, its outline shows the planned incision or
  craniotomy (violet) and, as the engine reports seam edges, the cut part in a
  dark seam line. Per-cell bone dust is not drawn over the kerf wall.
- The brain-shift display draws the engine's own displacement under the opening:
  the bridge publishes it on every working cell of a box under the dural opening
  (`brainShiftV1.display.lattice`, taper toward rigid support and pull-back
  included, before the engine's rounding to whole cells), and the shader blends
  it with the coarse sample field over two cells at the box faces. Without it
  the coarse samples smoothed the taper at the dural rim and drew the cortex
  up to several millimetres off the engine's tissue in a ring there.
- The resection cavity is one scalar field (`cavityWallField`): removed brain,
  tumour and vessel cells, plus CUSA's pending fraction, plus the open space
  straight above the cut outside the brain (up to 1.5 cells along the exterior
  normal, `CAVITY_OPENING_CELLS`), sampled on the half-cell lattice and
  low-passed with σ = 0.7 cell, so corners round and no cell face or terrace
  survives. Its level is chosen (within 0.38 to 0.62) so the field of the
  removed cells alone encloses the engine's removed volume. The wall is that
  one isosurface (surface nets, one mesh, no per-cell or per-triangle
  selection): on the run-3 resected state (1,470 cells) the drawn wall is
  within 0.38 mm p95 and 1.0 mm max of the engine's cell faces, rebuilt once
  per state change (about 190 ms there, 150 ms on the earlier stages). A
  two-cell septum keeps its sign; a one-cell slot stays open. Pia and
  arachnoid are discarded per fragment where the *same* field exceeds the
  *same* level (a half-float 3-D texture, since byte steps cut the pial edge into teeth where it runs
  nearly along the level set; rest frame, displaced by the same brain-shift
  lattice as the wall); white matter and tumour at 0.7 of it
  (`CAVITY_INSIDE_LEVEL_SCALE`), so their cut edges lie just behind the wall.
  Because the field continues through the pia, the wall is drawn per fragment
  only under the pia (`cavityKeep`, its signed depth along the nearest pial
  normal) and the pial edge and the wall's top are one curve; with no pia
  nearby, faces whose far side is not retained brain are not drawn. Wall colour
  is the tissue at the cut (`cavityTissue.ts`): each class (grey matter, white matter, tumour rim, tumour
  core, vessel) is a smoothed indicator of the engine labels (σ 0.8 cell, which removes a 1 mm label
  staircase), read 0.35 cell inside the wall and sharpened about its half level, so a boundary lies where
  the label boundary lies and is about 0.4 mm wide (`CAVITY_TUMOUR_PROVENANCE`). The Layers legend lists these colours for the classes
  the case has (`cutFaceKey`). The wall casts no shadow (a narrow pit
  self-shadowed into dark seams); its depth term shades it.
- The dura is also withheld where the engine's *current* occupancy holds nothing
  (`VacancyClip`; brain surfaces keep only its under-pia rule, the cavity field
  clips them): the bridge sends `sourceVacancyV1`,
  the vacancy of a box around removed drawn tissue as LEB128 run lengths (any
  resection size; about 1 to 3 kB and 1 ms on the edition-06 episode). A
  fragment is discarded where, displayed (after the brain shift), the point
  half a cell under it lies in the smoothed vacancy (σ 0.5) and its rest
  position lies on or beside removed tissue (gate field σ 0.6, level 0.12).
  `data-source-vacancy="off"` on the document is a hidden A/B switch for
  verification, read on the next state. Only vacated cells count (tissue at
  rest, empty now): a cell the grid holds as CSF or air never opens a surface.
- The cut bone still casts and receives shadows, including a tool's shadow
  on the floor. Only this material queries the operative lamp 0.09 mm closer
  along the light axis. The depth row of the directional shadow matrix converts
  that assumed display tolerance to the current fitted range. This reduces
  self-shadow speckle on the exchanged table faces. Geometry, colour, camera
  depth, lamp settings and other receivers keep the original values.
  [Shader test](../boneBedFinish.test.mjs) and [caster test](../nativeHeadBand.test.mjs).

- **Thin bone under the microscope.** In an operative view the [cut-floor
  material](../thinBone.ts) measures the retained length along the view ray
  from the physical samples of the local bone cut. Where a thin floor has a
  backing surface, a fraction of the bed's already drawn colour shows through.
  At 2 mm and above the surface is opaque. Below that the contribution grows
  as `exp(-1.5 mm⁻¹ · thickness)`, limited to 65% so closed bone retains its own
  surface: about 12% at 1 mm, 29% at 0.5 mm, 44% at 0.25 mm. The rate is the square
  of a slab's diffuse transmission with the optical properties of pig skull at
  650 nm (Firbank 1993). Its use for this skull, for all colours, and the 65% are
  display assumptions. Bone is held in 0.25 mm samples and a pressed burr breaks
  the last of them, so an onset at 0.5 mm showed nothing before breakthrough. The grid is discretized and fine islands
  can be smaller than a pixel. No colour guarantees clearance. The cut keeps its
  camera depth and shadow. Labels and transparent inspection omit this effect.
  A ray crossing several intervals adds them together. Side walls, an uncut
  surface, empty rays, rays without a backing cell and rays exceeding the
  192-cell traversal limit retain their usual finish.
  [Retained mask](../headCutExposure.test.mjs) and [material](../boneBedFinish.test.mjs)
  tests run with the viewer suite. From desktop run
  `pnpm exec electron electron/verify-thin-bone.cjs` for the
  [hidden GPU check](../../../electron/verify-thin-bone.cjs). It renders a
  stepped wedge over two different beds and checks the expected change in
  each strip, occlusion of a late surface and no colour change in the control
  row, which includes two separated ledges adding up to 2 mm.

- Accepted bone removal is drawn by cutting the skull meshes (`boneCutMesh.ts`), not by discarding
  fragments. At each bone state change the outer and inner tables (the intact sheets before the flap
  moves; afterwards the whole fixed table, with the flap's columns open) are clipped exactly along the
  iso-line of the engine's removed bone columns low-passed in plane (σ 0.7 cell, `columnCutField`,
  open from the removed bottom up; marching triangles, `clipSheet`, contour vertices shared). The engine
  cuts columns along the grid's third axis (the exterior normal at the craniotomy), so both tables are
  read along that axis: the outer half a cell into the vault, the inner in plane from the columns cut
  through the whole vault, so the inner edge lies under the outer edge and a partial cut leaves the inner
  table whole. Around the cut the registered tables are relaxed (Laplacian, 20 rounds, tapering out four
  cells beyond the field's box) and the contour is smoothed along the sheet (vertices slide along their
  own edges toward a twice-applied arc-length Gaussian, σ 1.5 mm). The wall is a ruled strip zipping the
  outer contour to the inner contour under it (every vertex of both used, so the rim is watertight), or,
  under a cut that stops in the vault, down to the field's floor with a flat floor across (ear clipping,
  open over through-cut holes); three bands by depth through the vault. The lifted flap is cut as the
  complementary side of the same contour (same field, relaxed tables and smoothing), so its edge and the
  rim fit back together, with its own edge strip (`source-drilled-wall:flap`). The same clip also bounds
  it to a smooth band within three cells of the flap's columns (`columnBand`, a union of discs), so it
  stops short of the far side of a burr hole without stepped triangle edges, and the unused skull
  vertices are dropped (`compactPart`). Its vertices bind to flap cells up to 10 cells away
  (`BONE_FLAP_BIND_REACH`: at 4 cells some edge vertices stayed at rest and stretched triangles over the
  opening); `bindToBody` searches outward shell by shell, so the reach costs time only where the body is
  far (the bone split is about 0.6 s at stage 4 of run 8, not 74 s). A hole drilled on the flap itself is the only fragment clip left. On edition 06 at 185 and 350 the rim's
  RMS deviation from its 5 mm moving average is 0.09 mm (outer) and 0.14 mm (inner), against 0.19 and
  0.44 mm for the earlier per-fragment clip; the outer contour lies within 0.35 mm p95 and 0.57 mm max of
  the engine's removed columns. Bone dust the ledger keeps in the drilled-out cells is not drawn in the
  ordinary microscope (the teaching audit keeps it).
- White matter and the generated tumour are drawn 0.6 mm under their source
  positions (`UNDER_PIA_INSET_MM`, kept 1 mm inside the brain and 0.5 mm under
  the registered pia by the registration, the coarse tumour mesh refined first)
  so they never show through the pia as pale ovals. In the ordinary microscope
  the tumour's outer surface is drawn only beside removed tissue
  (`UNDER_PIA_GATE`); its cut faces are the cavity wall.
- Under `removalFieldV1` (`view.cusaV4.removalFieldV1`) the cavity wall is the field's own surface
  (`removalFieldWall.ts`), not the whole-cell field: the cavity indicator on the sub-sample lattice
  (removed cells, each partly taken cell by its mask, drawn at its source cell like removed cells), its
  exact signed distance (±½ sub-sample at the faces, as the engine's `wall_surface`), Gaussian σ 1.0
  sub-sample (0.6 left the 0.25 mm terraces of the collision staircase lit as rows of facets), surface nets
  at zero. Cells removed whole (the legacy law before the field was declared, other instruments) are
  1 mm boxes in the engine; near them the field blends to the whole-cell display field (σ 0.7 cell,
  `WHOLE_CELL_SIGMA`), so they keep today's look and its up-to-half-cell departure. The open space over
  the cut is the sub-sample cross-section carried out along the exterior normal (`OPENING_REACH`), not
  whole cells. Opening rule (`openFrom`, v1 and v2, full and incremental builds alike): a never-material sample above the cut opens
  the registered pia when walking down the exterior direction it meets a carved sample before any drawn (retained, brain-label) sample;
  samples inside the pia that the engine does not count as material (the assumed dura, unlabelled cells; at most
  `OPENING_UNDRAWN_MM` of them) are walked through and opened with it, while a retained drawn sample (an overhang) stops the walk so the
  pia stays over it. The source surfaces are clipped by the same signed distance (`fieldClipVolume`, value
  0.5 + φ/12). Inside the existing 2.5-cell pia probe band, the wall ends at the signed distance to the
  nearest registered pial triangle, evaluated in voxel rest coordinates (`pialDepthIndex.ts`). The same source
  triangles supply the pial surface. The wall worker reuses one triangle index. Open or ambiguous nearest
  features keep the previous vertex probe, and distant cut caps keep their original support rule. The open
  space over the cut reaches `OPENING_CELLS` (3)
  over the removed cells through non-tissue cells, up to `OPENING_PIA_DEPTH` (2.5) cells under the pia: at
  1.5 and 0.5 it stopped short of pia registered 1–3 mm above a sulcal gap over removed tumour, and those
  pial patches were drawn as pale capsules at the mouth. Arachnoid islands under `ARACHNOID_ISLAND_MM2` left
  by the clip are not drawn and its clip edge fades over three vertex rings (`openArachnoid`).
  `desktop/scripts/operative-field-components.mjs` counts the drawn field surfaces' connected components near
  the cavity on a running frozen studio and flags small unattached ones. Updates are LOCAL: 12-cell chunks are re-extracted only
  when a cell within their halo changed, bit-identical at chunk seams (crack-free), and written into
  their own slots of one geometry (`fieldWallGeometry.ts`, `addUpdateRange`; a full re-upload only when
  the buffers grow). A legacy recording (no field) draws exactly as before. A hidden A/B switch,
  `localStorage['rl.removalFieldWall'] = 'off'`, draws a field state with the legacy wall. Measured on
  the 58-action stage-4 fork (`render-geometry/field-steps`): wall to collision surface p95 0.13 mm,
  max 0.25 mm in field-carved parts, p95 0.35 / max 0.57 mm beside cells removed whole; a closed manifold
  (no boundary or non-manifold edges); 78 000 triangles; GPU 8.0 / 10.2 ms median / p95 at 1440 × 900.
  The update is a NARROW BAND: each live chunk keeps its smoothed signed distance before and after the
  whole-cell blend on its surface-net region; a step recomputes the pre-blend field only on the box the
  changed cells influence (7 lattice steps plus the opening reach), blends once over the whole-cell reach
  (4 cells) and re-meshes only chunks whose field changed. Worker core per changed step on that fork: median
  56 / p95 102 ms (whole-chunk 171 / 258), identical output at every step; clip blocks arrive as half floats.
- Admission of an accepted state is incremental where its inputs allow: the bleeding films are keyed by
  their inputs (sites, rates, gravity, pool levels), not the state id; the vacancy fields by the vacant runs
  and removed cells; the scan carve by a checksum of the removed cells; a flap's removed cells by value.
  With the bridge's field-level delta (`view.changedFields`, unchanged fields kept as the same objects;
  `incrementalAdmission.ts`) the exposure bodies, flaps and vessel lumens are skipped when unchanged;
  identity alone never skips. Live harness, held CUSA on the late real-head state: renderer admission
  380 → 27 ms per accepted state.
- Admission is TIERED (`VolumeRenderer.setSurgical`, `admitDeferred`). The immediate tier is applied with the
  state, synchronously: tool poses and jaws, activation, HUD data, exposure bodies, films, the removal-field diff
  sent to its worker, level-liquid uniforms. The deferred tier never blocks a frame: the removal-field wall's
  chunk re-extraction (`removalFieldWall.worker.ts`) and the legacy liquid bodies (`liquidBody.worker.ts`,
  `liquidBodyBackend`) are computed off the main thread for the newest state they were asked for (one request in
  flight; a state admitted meanwhile replaces the queued one, never a backlog) and swapped in whole when they
  arrive; until then the previous wall and pool stay drawn. When nothing is pending, the drawn picture is exactly a
  synchronous build of the newest state (`liquidAdmission.test.mjs`; the wall's own incremental-equals-full test).
  `dataset.deferredPending` is '1' while work is pending, `deferredSettled()` resolves when it drains, and each
  drain dispatches `anatomy-deferred` with the pending window of every state it covers; the live harness and the
  frozen studio wait for the drain before a still. The wet coat lines the floor only where no liquid body is
  drawn, so it and the floor it reads (`fluidFloorLazy`, 100–200 ms on a large field wall) are built only then:
  before, both were rebuilt on every held CUSA state and every field-wall result, and were never drawn.
- Render loop (`VolumeRenderer.setLiveActivity`, `CONTINUOUS_IDLE_MS`). While a live manipulation is held
  (`LiveManipulation` dispatches `operative-live-activity` on the operative pane when its loop starts and
  ends) and for 750 ms after the last held input or accepted practice state, the viewer draws a frame every
  display refresh: `requestAnimationFrame`, one frame in flight, the next frame submitted when the previous
  frame's fence is polled. A live native field that has not changed is repeated every 28 ms (`NATIVE_REST_FRAME_MS`),
  and a new unit or pose is drawn at once. Otherwise frames stay on demand. The frame rate is then the renderer's, not
  the rate at which states arrive. A frame adds no motion of its own. Between accepted poses the
  instrument holds its last accepted pose. The requested pose is drawn only as the ghost.
- Accepted pose first (`showAcceptedPoses`). When a new accepted state reaches `installSurgicalState`, its
  instrument poses and activation are applied to the resident tool meshes at once, as transforms. This
  happens before any modeled-surface or source-motion staging. The next frame shows the engine's instrument
  while the tissue of the previous state stays drawn until its admission completes. A tool whose geometry
  would change (exchange, jaw or setting change) waits for the full admission. A failed admission restores
  the installed state's poses.
- Interaction-only changes (`interactionOnlyChange`). When only the requested pose, path, mode or
  parameters change, and the accepted view, preview, outcome, overlays and activation are the same
  objects, `setSurgical` updates only the ghost, its handles and the path (`displayWork.ghostOnlyUpdates`).
  During steering the ghost changes at 30 Hz and had re-run the whole immediate tier each time.
- Per-frame engine record (`engineFrameTrace.ts`). Each `anatomy-frame` carries `engineFrame`. It lists
  the kinds of engine-driven change since the previous frame (pose, geometry, tissue, liquid), the
  state whose poses are drawn, the state whose geometry is installed, the settled state (null while
  a deferred layer, model stage or source-motion preparation is pending), the drawn slots and the
  removal. The live harness's visible-change and input-to-visible metrics read only this
  record (`docs/rehearsal-performance.md`, "Live render metrics: definitions").
- The cavity wall (`cavityWallFinish.ts`) is lit by the microscope lamp alone, in its white
  (`CAVITY_LAMP_WHITE`): the scene's cyan hemisphere and key lights keep their luminance but not their
  colour there (they had turned cream white matter olive in shadow). Per tissue (weights from
  `cavityTissue.ts`) it has its own albedo (white matter ivory, cortical ribbon pinkish grey-tan and clearly
  darker, the tumour label a muted moss green, so that it is never taken for blood, steel or another tissue, a cut
  vessel dark red), broad-lobe roughness, wrapped diffuse falloff with the tint of light scattered through
  that tissue, and a narrow wet lobe (water F0, bounded peak). Fine relief at 0.90 and 0.27 mm is sampled
  in physical rest space and faded as the pixel footprint grows. Its surface gradient follows the displayed
  wall and perturbs the wet reflection more than the diffuse lobe. The existing material weights control the
  relief amplitude, neutral albedo variation and tissue sheen. A recorded blood film sharpens the wet lobe,
  so a bleeding spot can glint more strongly than the adjoining moist tissue. These are illustrative optical
  parameters. [Surface gradient bump mapping](https://jcgt.org/published/0009/03/04/).
  Obscurance comes from the cavity field itself (`wallTissueAt`: the share of tissue in two shells
  of samples on the cavity side), so creases, pits and the wall under the cortical overhang are darker.
  Depth changes the lamp's light only by inverse square at the working distance (`LAMP_WORKING_DISTANCE_MM`
  300, assumed; 15 % at 25 mm): a floor facing the scope stays bright, and N·L, the obscurance and a corridor
  fill (`CORRIDOR_FILL`) shape the walls. The generated-tissue finish and most of the base material's broad
  sheen are off on the wall (they greyed it); thin translucent blood films. The
  engine's recorded injury (`surgicalInjuryV1`) is drawn on the wall: contused cells as dark red-purple
  mottling, lacerated (torn-out) cells as a ragged dark-red margin. Shading only: the
  drawn vertex positions are unchanged. It shows the engine's bed ooze: an active ooze cell is a small
  spot of fresh blood (a thin whole-blood film over the tissue, bright red) feeding a rivulet down the wall
  along gravity (the engine's shift direction from the patient position). Each site's strength is its rate:
  the engine's per-area ooze law, so the recorded bed-ooze rate (`vesselBleedingV1.oozeRateMm3PerSecond`,
  a view-only key) shared by the sites' open area (`OOZE_FULL_RATE_MM3_PER_S`). The field total
  `rateMm3PerSecond` also holds vessel-wound flow and is never shared among ooze sites; wound flow
  (`woundRateMm3PerSecond`) is not drawn on the wall. A frozen bundle written before that key existed draws
  no film at active sites and sets `oozeRateNote` (`OOZE_RATE_MISSING_NOTE`); stopped marks are unaffected. A site above a drawn pool runs its rivulet to that pool's free surface and
  ends there; a submerged site keeps only its spot (under the uniformly mixed pool it is hidden beyond about
  2 mm of liquid). Where active sites are
  denser than `OOZE_SHEEN_DENSITY` (0.25 per mm², measured with σ 1.2 mm) the
  streaks give way to a diffuse wet red sheen following the local density.
  A stopped site's mark follows how the engine stopped it (`vesselBleedingV1`
  stop code): bipolar coagulation blanches the bed tan with small dark-brown
  char flecks; tamponade (a pressed cottonoid) and a lining leave only a faint
  paleness, no char. The engine zeroes a stopped site's area, so stopped sites
  are kept by their stop code; a site that dried out on its own leaves nothing.
- Liquid under the hydrostatic law (`fluidBodiesV2`, `liquidLevel.ts`) is drawn as each body's LEVEL SURFACE,
  not a remesh: one quad per body on the plane {p : up . p = levelMm}; a body spilling over a saddle
  (`subLevelMm`) has a second quad for its lower basin (the body's cells not face-connected to the lake above the
  lower level; before November 30 the basin, most of the liquid at actions 1,680 and 1,991, was not drawn). Where
  the liquid is: a per-body DOMAIN on a half-millimetre lattice (the recorded cells dilated by `LEVEL_DOMAIN_MM`
  and box-filtered, so it has no cell face or corner), cut by the level, by the drawn cavity wall (the march ends
  where the ray, having been in removed space, crosses the resident cavity field the wall is extracted from, at
  sub-sample precision) and elsewhere by the drawn surfaces through the depth test. If brain shift has moved the
  drawn wall, the clip and meniscus inverse-map each sampled point using the same displacement textures as the
  wall. The liquid level and occupied-cell mask are already in the current grid. The inverse stops at a 0.025-cell
  residual and treats a solution that does not converge in eight iterations as unknown. Where the domain ends in open
  space the liquid thins out over about a millimetre (`LEVEL_EDGE_FADE`) instead of stopping on a line: the
  engine's whole cells say nothing finer. At action 1,680, the dominant body held 1,296.63 mm³ across 1,339
  current cells, all vacant in `sourceVacancyV1`. Of those cells, 590 overlap original tissue labels outside the
  source removal set. At 64 quarter-cell samples per wet cell, weighted by the recorded cell fill, 698.25 mm³
  intersected the rest-space cut and 1,152.45 mm³ intersected the displayed, displaced cut. The remaining 144.18
  mm³ reflects disagreement between the whole-cell fluid inventory and the continuously drawn cut. An isolated
  reconstruction measured 144.30 mm³ residual, with 141.74 mm³ at least 5 mm from the source pia. Inverse mapping
  places 98.40 mm³ in cells removed before the sub-cell field and 45.90 mm³ in labelled, unremoved rest cells.
  The old cuts provide cell boundaries and no finer geometry. The liquid level comes from the recorded state.
  See the frozen receipts under `qc/engine-continuation-20261201/liquid/` and `junction/`
  on the [optional drive](../../../../docs/local-storage-ledger.md). Bodies of a few drops
  (`LEVEL_FILM_MAX_MM3`) and unsettled half-empty wall deposits are not levels: their cells, and every recorded
  inflow cell, go to the wall's liquid film (`SurgicalWetting`, below). A level change is a uniform; a new cell
  set rebuilds that body's domain (about 20–70 ms for 1,300–9,500 cells). Below the surface the march applies
  Beer-Lambert extinction of the body's own blood share down and back plus the red cells' backscatter, and ends
  early once less than `LEVEL_MARCH_FLOOR` of the light comes back. The surface reflects the near-coaxial lamp
  (`LEVEL_SLOPE_SPREAD_RAD`) and the corridor; within about a millimetre of the cavity wall it rises as a
  meniscus (`LEVEL_MENISCUS_TILT_RAD`, `LEVEL_MENISCUS_RISE_MM`, display choices) so the lamp's image shows as a
  thin crescent along the part of the contact line that faces it, and the sheen there mirrors the dark wall
  (`LEVEL_WALL_MIRROR`). `localStorage['rl.levelLiquid'] = 'off'` draws a law-2 state with the legacy bodies
  (hidden A/B). Legacy-law states keep the path below.
- Wall films (`SurgicalWetting`): the baseline wet-cell texture carries, when the state has
  them, fresh-blood inflow cells (G) and deposits drawn as films (B: law-2 film bodies, legacy bodies of at most
  `FIELD_FILM_MAX_MM3` and, in the ordinary microscope, isolated free drops, which were 1 mm balls drawn as flat
  saturated discs). A film is the tissue seen through `FIELD_FILM_DEPTH_MM` of the field's mixture; fresh blood
  is a whole-blood film at the inflow cells running down the slope (read up-gravity over 2.5 mm). The wetting is
  also installed on the cavity wall built after the first admission. Without inflow or film cells the texture is
  single-channel and the shader's output is as before.
- Wet contact is enabled for revision-3 fluid with accepted cut-boundary transport. The frozen comparison can use
  `localStorage['rl.hydrostaticWetContact'] = 'on'` or `'off'` to select the contact shading or the baseline.
  Each wet cell has a gravity-normal plane whose intersection
  with the affine cell holds the recorded fill. The shader samples the posed cut wall against this support without
  interpolating through dry cells. Darkening and gloss fall to zero across 0.125 mm, half the 0.25 mm removal
  sub-cell spacing in the registered CTRL_1277 working grid. A deposit's optical attenuation uses its own body's
  blood share and a maximum 0.3 mm shading depth. Shading waits for the accepted wall geometry and replaces the
  separately drawn floor coat for these states. The plane reconstructs an assumed within-cell distribution from
  current inventory. The resulting local contact shading adds no liquid volume. Dynamic wetting, capillary films
  and the liquid solver's capacity in the deformed domain remain unresolved. [Plane and volume reconstruction](https://www.sciencedirect.com/science/article/abs/pii/S0021999104000920).
- Retained dressings (`wallLining.ts`): a field object with a recorded footprint (`coveredCells`: a haemostatic
  lining `hemostat`, a cottonoid `cottonoid`), placed or intended-retained, is drawn on the cavity wall over that
  footprint (`cavityWallFinish`, lining uniforms): a thin off-white-to-tan knit (patty: white felt), soaked toward
  dark red-brown under the wall's blood film, with a lighter rim and a contact shadow at its edge. The engine
  records no shape, thickness or wetness, so nothing else is drawn; the fixture keeps only a patty's string. Before,
  `hemostat-6` at action 1,991 (1,493 covered cells, 2,333 mm²) was a 1.25 mm flat peach ellipsoid.
- Legacy-law liquid takes each body's own blood share (per vertex, from the
  recorded body holding most of the drawn body's cells). The liquid is rebuilt only when the wet cells change,
  a cell's liquid changes by more than `FLUID_REDRAW_CELL_MM3` or the total by more than
  `FLUID_REDRAW_TOTAL_FRACTION`, and kept when only the wall's floor changed: held live steps change the
  ledger by thousandths of a mm³ and the rebuild (about 300 ms with the coat) dominated admission (studio
  probe 305–353 → 19–23 ms; live held suction ticks 421 → 111 ms input-to-visible).
- Each pool the engine records (`displayFieldPoolsV1`, 2 cells or more) is drawn as a
  level free surface at its recorded height, normal to gravity, over the top layer of the pool's own
  cells (its face-connected component, found from its recorded top cell; this reproduces every recorded
  pool size in the seven frozen states), footprint low-passed and cut along its smooth contour, with two
  layers (`poolSurface`). A pool under 20 cells has its drawn thickness scaled so the sheet holds the
  recorded volume of its cells; a larger pool keeps each column's recorded depth. The transmission layer multiplies what is drawn under the
  sheet by the Beer-Lambert transmittance of the ledger's blood share (absorption plus the red cells'
  reduced scattering, `WHOLE_BLOOD_SCATTERING_PER_MM`) over the local liquid thickness, down and back up.
  The thickness under each point is the liquid volume the engine records in that column divided by its
  area, and it falls to zero at the contact line: shallow margins show the wall through a pink film, a
  deep part goes dark red. The surface layer is screen-blended (it never pushes the field past white) and
  adds the turbid mixture's backscatter, the water surface's reflection of the microscope lamp and a faint
  Fresnel reflection of the dim corridor (`POOL_SURROUND_RADIANCE`). The lamp is taken
  `POOL_LAMP_OFF_AXIS_DEG` (4, an assumed illumination-to-observation angle of a stereo microscope) off the
  viewing axis; the scene lamp itself is unchanged. Its image is a Gaussian spot in the half-vector angle,
  its width the lamp's angular radius (1.5 mm lamp) and the liquid's slope spread (`POOL_ROUGHNESS` 0.05),
  Fresnel-weighted and tone-mapped to a bounded peak (`POOL_HIGHLIGHT_PEAK`): the lamp's true radiance clips
  any camera, so the spot's size and place are kept and its peak is not. A meniscus over the last cell before
  the contact line catches small glints. Backscatter and reflection follow the wall's depth law below the
  cavity mouth (the wall exposes `userData.cavityMouth`), so a deep pool is dark red, not a uniform lit red.
  Before, the lamp's image was a blown-out disc about 5 mm across (13–17 % of pool pixels saturated at
  actions 1,807 and 1,897); a GGX lobe with a highlight shoulder drew a pale veil over the pool instead.
  An unknown share is drawn clear (no attenuation). The earlier single sheet with a normal ripple drew an
  opaque red sheet with snowflake and worm-shaped glints. Cells under a drawn sheet are not drawn again as
  free liquid; isolated free deposits are tinted by the same optics for one cell of liquid on cavity
  tissue (`depositColor`), never the near-white of clear fluid. With source surfaces the scenario layer's
  ooze beads are not drawn; when the source surfaces arrive after the state, the bead, pool and wet-coat
  layers are rebuilt (`syncSourceDependentLayers`; before, the reply order decided the picture in 3 of 29
  studio opens). The wet coat's opacity is averaged per vertex, deepens toward
  the lowest point along gravity, and carries a gentle normal ripple (`WET_COAT_RIPPLE`) so the lamp
  gives glints, not a square highlight (roughness 0.3, no clearcoat: one soft
  wet lobe over the wall, whose own roughness floor is 0.42 and whose specular
  falls to 15 % at 7 mm below the mouth). The ripple and the wall jitter are
  applied to the clearcoat normal too: three.js lights the clearcoat lobe with
  the unperturbed geometry normal, so a flat floor facet otherwise mirrors the
  coaxial lamp as a crisp square. The coat is offset along each vertex's own
  normal, so shared vertices coincide and no triangle edges show.
- Pooled fluid in the cavity is a thin clear wet coat on the displayed floor and
  wall (`fluidCoat`): opacity and darkening grow with each cell's fill, tinted
  by Beer-Lambert from the ledger's whole-case blood share
  (`fieldBloodFractionV1`, a uniform-mixture estimate named in the caption) or
  clear when unknown. It is rebuilt only with the local fluid, so remote
  bleeding never retints an unchanged pool.
- A pick on a source surface resolves to the engine cell of the nearest vertex
  of the hit triangle (`ownerCells`, else `cells`): the cursor goes to that
  cell's current centre and the layer is the engine owner of that cell. Hits
  in removed tissue fall through to the next surface.
- Wound markers sit on the nearest tube centreline point, and the tip
  proximity readout measures to the tube walls and streamlines of the asset.
  Vessels of unknown kind (most of the vessel model) keep the kind UNKNOWN in
  the legend (**Vessel · kind UNKNOWN**) and the field readout but are drawn in
  a muted red-violet, distinct from classified arteries (red) and veins
  (blue), so the cortical vessels read as vessels.

Assets are registered to the case's working grid
(`surgical_source_surfaces.register_asset`; `build_operative_source_surfaces.py
--register-asset` for an existing asset): a vertex further than 0.5 mm from
the smoothed working-grid boundary of its cells is moved into that band
(dura onto the engine's dura, white matter kept 0.3 mm inside the brain), so
the drawn surface is the engine's material. `desktop/scripts/drawn-material-audit.mjs`
measures that on a state dumped by `scripts/dump_drawn_material_state.py`:
first drawn surface versus first engine cell of the same tissue along a grid of
microscope-axis and oblique rays over the bone flap footprint
(`drawnMaterialAudit.ts`). The registration keeps the pia where the source has
it inside the engine's brain (sulci the 1 mm grid fills) and adds an assumed
**arachnoid**: the smoothed engine brain envelope over and around the
craniotomy wherever the pia lies more than 0.6 mm beneath it along the
exterior normal, drawn as a translucent glistening membrane (22 % opacity, fading to nothing over its last three edge rings),
moved by the brain shift and opened by the vacancy and cavity clips. The engine
has no arachnoid or pia opening state. `desktop/scripts/vessel-lumen-readback.mjs`
reports, per vessel path, the engine continuity and whether every span has a
drawn bore.
