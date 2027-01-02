# Viewer contracts · Native world: liquid, wounds, bodies and deforming sheets (unit D2)

Part of [Viewer contracts](../README.md).

### Native world: liquid, wounds, bodies and deforming sheets (unit D2)

Only an episode whose `started.engine` is `native` reaches this path: every input is a native row
([stream fields 4, 5 and 8 to 13](../../../../docs/episode-stream-contract.md#native-wet-field-fields-p5a)), and a
Python episode draws exactly as before. [nativeWorld.ts](../nativeWorld.ts) converts the rows into the records the
renderer already draws; no second liquid renderer, film or finish was added.

**Vessel draws.** [NativeVesselBatches](../nativeVesselBatches.ts) combines
opaque analytic lumens and source exteriors separately by shared material.
Each batch retains the source affine, positions and normals. The camera
and lamp use separate sections of one index buffer with per-path frustum
tests. A changed exterior mask invalidates both sections. When a camera
moves, the renderer checks path order, range, offset and index version
and rewrites only changed runs. The colour pass
keeps the original depth and object-id order within each material.
Transparent paths return to the scene's ordinary transparent sort. The
individual meshes remain the pick targets, with their original face numbers,
cell bindings and source estimates. `RESECTIONLAB_REFERENCE_PATHS=native-vessel-paths`
selects the individual draws. [Focused checks](../nativeVesselBatches.test.mjs)
exercise the two frusta, masked paths, shared-depth ties and picking.

**Native cut frames.** The [floor worker](../nativeBandPose.ts) skips a rest
box only when it remains outside the wet ledger after expansion by the
largest possible motion, including the actual sliver clamps. A centre
continued into the opening moves at most three times the largest
row. The absolute inverse affine
maps the RAS displacement envelope to voxel axes. See the
[bound tests](../wetFloorBounds.test.mjs). A mask edit can change the
[tumour rim's signal ownership](../acceptedSurfaceMotion.test.mjs) at
fixed displacement addresses. A new cortical mask can reuse the host
[exposure meshes](../operativeExposure.test.mjs) when the body, its removed
members, source labels and layer definitions agree. The
[scan carve](../scanRemoval.ts) writes just the new span if deleting it
reproduces the previous list exactly. A replacement restores the old
signal first, including cells shared by two lists.

**Tumour outline.** Where the prepared head has no tumour source surface, the Sandbox draws the voxel layer. Host
fairing holds every vertex it shares with another brain tissue on a cell edge, which left a 1 mm staircase where the
tumour reaches the cortex. [`tumourSurface.ts`](../tumourSurface.ts) moves each vertex onto one level of the label blurred
by 1 mm, at most 1.2 mm from its own cell edge. The triangles stay the same, so thin parts stay drawn, and the engine's
cells do not change. The level sets where a tool is seen to stop, so a change to it needs the
[contact rows](../../../../docs/rehearsal-performance/36-surface-agreement.md#read-the-table). The view builds its meshes
before the head's source surfaces arrive, so the layer is prepared once more when they do. Rehearse keeps host fairing.
`native-stepped-tumour` selects the old outline. See the [tests](../hostSurfaceFairing.test.mjs).

**Liquid.** The episode derives `fluidBodiesV2` (revision 2 with the revision-4 container) from `fluid`,
`fluidSpeciesV1` and the wall rows: each face-connected set of wet cells is one body; a partial cell's container
is its open sub-samples (the complement of the wall row's retained mask), any other wet cell a free voxel. The
level lies along the world's one gravity (`started.nativeWorld.gravityRasUnit`), never the camera or the grid, at
the height whose container volume below it equals the ledger volume (bisection on `containerDrawnVolumeMm3`).
`LevelLiquid` draws it clipped by the drawn cavity wall, so the surface meets the wall the band draws; native
liquid is drawn as levels even where no cortical floor exists for the wet coat. The blood share is the body's blood
over its liquid (Beer-Lambert of the existing optics: clear irrigant and CSF, red with blood). A body whose cells'
own engine surfaces (floor + f (ceil − floor) of their open sub-samples) spread by more than 0.5 mm is not settled;
a small unsettled body is then drawn as a wall film: a tint of the drawn tissue its cells meet, in the colour of that
body's own blood share (the native world records no whole-case share). A film shows no free surface. A larger unsettled
body is a level, and its cells above that level (liquid still running down the wall to the pool) are drawn as the same
film. Without a posture there is no gravity and no level is drawn.
The [tests](../nativeWorld.test.mjs) carve a sphere at 0.25 mm samples: under three gravity directions the drawn
volume equals the ledger to 1e-6 mm³ and the level agrees with the exact sub-sample count of the cavity's open space
within 0.125 mm (half a sub-sample; measured 0.125, 0.005 and 0.002 mm), and the same volume stands at the same height
above the centre whichever way gravity points.

**Native pool finish (V3).** Clear solution has zero blood extinction, so the
old surface transmitted the dark floor with little added light off the lamp axis.
For a native body with measured species the level shader keeps that transmission,
tints it with the existing clear-fluid colour and adds a broad cool reflection
scaled by view Fresnel, lamp angle and the squared non-blood fraction. Whole blood
retains its red-cell extinction and backscatter. The scattered light fades with path length
at 0.24 per mm times blood fraction, so a deep pool is darker. These are
illustrative display choices. The level, contact curve, film admission and
species accounting stay unchanged. [Native tests](../nativeWorld.test.mjs) cover
0, 50 and 100 percent blood and the return to an ordinary episode.

**Wounds and coagulation.** A native wound is drawn by what the engine does with it: the cell holding an open wound
(`woundsV1`, at its current position, carried by the tissue) is a blood inflow cell of its liquid body, and on native
cavity tiles the existing wall films apply: an open wound is an active site at its outflow, and a sealed wound and
every cell with thermal damage Ω ≥ 1 (`coagulationV1`) a stopped site with the bipolar code, which `cavityWallFinish`
draws as the blanched, charred coagulated bed. The scenario wound emitters (a welling sphere and an arterial jet) are a
glyph, not the engine's liquid, and are not drawn for a native episode: its view masks the start view's
`vesselBleedingV1`.

[Released instruments](../releasedInstruments.ts) use the hand mesh at the native
assembly's aperture. The body pose is at the centre of mass, so subtract the
rotated local offset before posing the mesh. A tray exchange has no bearing
on the released tool. [Motion and Reset tests](../releasedInstruments.test.mjs)
bound per-tick travel by the incoming speed and the gravity contribution.
An instrument left on its arm, after G and a change of tool, is no free body: it holds tissue at its place.
POSE carries its pose, and the same module draws it.

**Bodies.** Every piece that came away (bone, scalp, dura, brain, tumour) is drawn by [freeBodies.ts](../freeBodies.ts)
from the cells the engine says it holds (`bodyCellsV1`), at the engine's pose (`rigidBodies`): a rest point x sits at
p + R(q)(x − c0), c0 the centre of mass of the retained sub-samples with the engine's densities
(`nativeWorld.labelDensitiesV1`). The stream refuses a unit whose body came without its pose: cells, hole and pose are
one state. The surface ([freeBodySurface.ts](../freeBodySurface.ts)) is built once, in rest voxel coordinates, and
again only when the body's rows change (a cut into it, or new geometry); a frame writes one matrix per mesh. A
[worker](../freeBodies.worker.ts) builds it, and `prepareCorticalBand` holds the view that brings the body until it is
there: body, pose, hole and wall are admitted together, a little later, and the page draws and takes input meanwhile.
Without a worker (or after it failed) the page builds it on admission. The surface ends at
the 0.25 mm sub-samples where the piece was cut, and at the smoothed 1 mm labels where the tissue ends or where the
piece parted along whole cells. It encloses the engine's number of sub-samples (an even offset of the surface makes up
what the smoothing took) about the engine's centre, so no body is too small to be drawn or drawn beside its place. Bone and scalp use the material of their sheet on their own surface and the layered cut face on
the rest; brain, tumour and vessel pieces use the cavity wall's finish with the tissues of the piece's own samples alone,
whatever surrounded them. Such a piece belongs to the layers of the labels it holds: its compartment is the largest, and it is shown while any of them is.
The place it left is the engine's too: the same tick publishes its cells as empty, and opens the
[gap rows](../../../../docs/episode-stream-contract.md) between them and the registered sheets or pia, so the wall, the head's
cuts and the liquid see a hole with no sheet left over it, and `absentCells` adds them to the resected cells wherever the page asks what is still there at rest.
Meshes are named `free-body:<id>` (and `:surface`), carry `userData.nativeBody`, and leave with the engine's row or a
Reset. `data-source-surfaces` lists each one's kind, sub-samples, drawn volume and the centre of mass of that volume in RAS mm
beside the engine's row it is drawn from (`pose`), unrounded, so that a check compares one state with itself. The [tests](../freeBodies.test.mjs) check volume, tissue, layer, mixed densities, closed surface, cut and table
positions, the pose under an oblique affine, one build per body, the held admission, and the clean-up.

**The scalp follows the solver's own pieces** when the world publishes them (`softPiecesV1`, `softNodesV1`;
[contract](../../../../docs/episode-stream-contract.md)). [`softField.ts`](../softField.ts) binds each vertex once to the
piece that holds the nearest retained sample and moves it by that piece's eight nodes; its normal turns by the cofactor of the
gradient averaged at the nodes. Two lips of a cut are different pieces, so they part on the screen as in the world, and the
false creases of a displacement averaged over whole cells are gone. In a cut wall, in a clipped edge and in the
underside a triangle whose corners have come apart is left out. [`scalpBed.ts`](../scalpBed.ts) adds, once the
scalp is cut, what a raised flap shows: its underside, and the pericranium that stays on the bone until its cells are gone.
A blade's slit is narrower than a cell: where it went through the pericranium the sheet ends at the edge of the recorded cut (`CutSamples`, the
rows the walls are drawn from), so that the bone shows in an opened cut that is through, and only there. The underside is cut along the same edge
a little higher, and each part of it goes whole with its own lip.
Both are the drawn skull carried out to the border between the labels, so they need a skull registered to the world's bone.
Their shape is worked out once, for the whole head, before the first cut; the tissue that comes under the solver and the membrane that is lost change
only which triangles are drawn. A piece is known by its place and its samples, not by the world's number for it, so vertices are bound anew only where
pieces changed. `native-soft-bind` restores the search that asked every piece for every sample.
The piece is looked for half a millimetre behind the drawn point, along its normal: across a slit narrower than that the nearest samples can be
the other lip's, and its wall then went with the flap as loose crumbs (`native-soft-nearest` restores the search from the point itself). The drawn
skin is smooth and stands up to two millimetres off its samples: its points go with the first tissue under them. The
lowest edge of a scalp cut lies in the bone's own cells and stays with the membrane.
After a pose no surface of the scalp is gone through where it did not move: its bounding sphere holds every rest point and the moved ones, and the
depth ray boxes again only the triangles of the skin that moved or were hidden, with the same hits (`native-soft-bounds` goes through the whole
surface each time).
The registered skin sheet leaves out a triangle whose corners are on pieces that have parted (an edge longer than 1.6 times its rest length plus
0.4 mm), as the cut's own pieces do, and draws it again when they meet; the triangles that a cut hides stay hidden. Without this a skin triangle
that no cut had hidden was drawn as a strap from the turned flap to the head. What is left out between two lips is not missing tissue:
[`softBreaks.ts`](../softBreaks.ts) draws it broken half-way, each corner's part with its own piece; left out, it was a row of notches of up to
half a millimetre along both lips.
`native-cell-pose` restores the drawing from `deformation`. Tests: [`softField`](../softField.test.mjs), [`scalpBed`](../scalpBed.test.mjs).

**A cut without a width** (`RESECTIONLAB_NATIVE_EDGE_SPLIT=2`, off by default) is drawn from the links the blade cut
(`cutLinksV1`), not from the grid. [`splitCut.ts`](../splitCut.ts) puts one point in each cube of eight samples that holds a cut link and one
four-sided patch across each link. The points are the places where the edge crossed, so the sheet is the blade's own path; smoothing may move
them by at most half a sample (0.12 mm), along the normal. The sheet is carried up to the skin, whose own triangles are split along the line,
and is drawn once for each lip. At rest the lips are the same places. Each vertex says where its own tissue is (`softBind`), since beside a cut
without a width the nearest tissue can be the other lip's. Where a step of the tissue's top stands out of the smooth skin, the face ends at the skin.
Where the blade ran along such a step, with tissue on one side of it only, the line goes on, and two sheets in line there are one cut. It stops
where whole tissue lies over or between them. A cut is worked out once: a new link redraws its own cut and the skin patches that cut shares.
The links are sorted first: the page receives new ones after old ones, and the drawing must not hang on that order.
No groove is added. A lip shows a raw edge 0.03 mm wide (illustrative, colour only), so that a closed cut is a hairline and not invisible.
Only the scalp is drawn this way: the dura and the brain are posed by whole cells in the vertex stage, where a cut without a width cannot open.
Tests: [`splitCut`](../splitCut.test.mjs).

The scalp, skull and dura sheets of a native world, their patches and the walls of their cuts stay at rest on the page and are
posed in the vertex stage ([`headDisplacement.ts`](../headDisplacement.ts)). Each publication writes the displaced cells of each
tissue into bricks of a texture; the shader repeats `poseVertex` on them for position and normal, and a vertex outside the box
of displaced cells skips the lookups. The wall's lip distance (`cutGap`) is measured there too, from the resting place of the
vertex it faces. What reads a posed point on the page asks for it: the depth ray, picking and the tool's nearest point pose
only the runs or vertices they test ([`posedRuns.ts`](../posedRuns.ts)), with the same arithmetic as the page's own posing.
`native-head-page` poses the sheets, patches and walls on the page, as the rest of this section describes. The
[head tests](../headDisplacement.test.mjs) hold a port of the shader to `poseVertex`, and every ray to the page's hit.

The dura that remains is fitted again in a [worker](../membraneFit.worker.ts) after an edit, with the page's own code, cells and
normals. Until it answers the last complete surface stays drawn, and the unit's poses wait with it, so no frame mixes two
states of the cut. The page makes the fit itself before the worker has its first surface, when it fails, and after 250 ms
without an answer. The stage `dura-worker-install` records each wait. `native-dura-page` fits on the page.
[Fit tests](../membraneFit.test.mjs) compare the two surfaces edit by edit.

On the page path the sheets are posed for every unit that changes `deformation`, including units where only displacement
changed (R1). The sheet stencil reads present rows through a persistent [cell-to-row page index](../nativeWorld.ts)
(`DeformationIndex`, validated against each row's key, so no clearing between units). Scalp and dura membership is
memoised per cell until the labels, the removal ledger or the regions change. Sheets of one tissue share that pose's
support bins, and the prior and current supports are visited without mutating either. The arithmetic, its order and
the Float32 writes are unchanged. `native-head-pose-maps` selects the map lookups and per-sheet bins; the
[R1 test](../nativeWorld.test.mjs) compares both bit for bit through changing rows, support and a cloned patch.
`PoseHistory` compares each pose with the one before it. A cell counts as changed when its displacement, its row or
its removal differs, and a sheet posed by the previous pose revisits only the bins such a cell can reach. A new sheet,
one that missed a pose, one whose arrays someone else wrote, and any change of labels or regions are posed whole.
`native-whole-sheets` poses every supported bin each time; the [revisit test](../nativeWorld.test.mjs) compares the two
bit for bit.
A moved vertex's six gradient samples (x ± ½ cell) read only the 3 × 3 × 3 cells from floor(x − ½). The centre
and six samples share those 27 row lookups across vertices in the same half-cell stencil. The cache belongs to
one deformation publication and clears when the tissue predicate changes. A missing row of the same tissue counts
toward the weight at rest. A corner of another tissue contributes nothing. The four contiguous pairs keep the
original corner order. `native-sheet-stencil` restores `gatherNear` and `atNear` per vertex, also used when rounding
would take a corner outside the block. The [stencil test](../nativeWorld.test.mjs) checks full precision positions
and normals against the scalar path across tissue and publication changes. The unit normal's length uses `hypot3`, V8's own `Math.hypot`
algorithm written out, so the loop no longer boxes three doubles into the builtin for each vertex. It matched
`Math.hypot` exactly on 20 million random and edge triples under Node 22's and Electron 44's V8, and a test keeps
comparing them. `native-math-hypot` calls the builtin. On a 19,881-vertex sheet with every vertex moving, the
pose costs about 1 µs a vertex, dominated by the sampling arithmetic itself. At the 530 s fluid window of R1's
session, 18,767 head vertices moved per unit (18 ms).

#### Native wet floor bounds and texture ownership

Before probing a tiled floor, `WetFloorBuffer` in [surgicalFieldOptics.ts](../surgicalFieldOptics.ts) caches the positive wet-cell bounding box per immutable ledger and grid shape, padded by `max(WET_COAT_REACH) + 0.5 + 16 * Number.EPSILON * max(nx, ny, nz)` when owner normals are `Float32Array` to avoid subnormal drift. Invalid shapes or positive entries keyed by `NaN` disable rejection. Disjoint tiles skip probe-vector building and clear `sampled`. On posed-floor rebuilds with an unchanged native level, grid, contact state, and raw `view.fluid` entries, `SurgicalFieldResources` retains `nativeWet` instead of rebuilding its `THREE.Data3DTexture`.

In [operativeSourceScene.ts](../operativeSourceScene.ts), `CavityClip` tracks `ownedTexture` separately from `uCavity` so `setResident` and `set` never dispose a borrowed `fieldWall` texture. During `patchNative` on a borrowed clip, it clones `held.values` and allocates an owned texture instead of mutating wall CPU values or GPU texels. `OperativeSourceScene.dispose` and `dropFieldWall` clear `cavity` before `fw.clip.dispose()`, releasing `VacancyClip`, `fieldWall`, and `customDepthMaterial` without double disposal.

A depth probe or pick at a native wall tile (`castWall` in [nativeDisplacement.ts](../nativeDisplacement.ts)) places only the runs of 96 faces whose resting box, swept through the offsets drawn in its own blocks of tissue, meets the ray, each once per publication. A held fold therefore does not widen the search elsewhere. For whole posed walls, `posedCutWallGeometry` in [cutBoundaryTransport.ts](../cutBoundaryTransport.ts) calls `syncNativeTile` in [nativeDisplacement.ts](../nativeDisplacement.ts) with `offsetsOnly` and keys its cache on a per-registration and publication `nativeStamp` plus buffer versions so rebinding an atlas with matching local revisions invalidates stale poses without realizing interior normals. `RESECTIONLAB_REFERENCE_PATHS` (`wet-floor-bounds`, `native-wet-texture`, `native-probe-full-wall-pose`) via [preload.cjs](../../../electron/preload.cjs) and [referencePaths.ts](../referencePaths.ts) restores reference paths. See [wetFloorBounds.test.mjs](../wetFloorBounds.test.mjs), [liquidAdmission.test.mjs](../liquidAdmission.test.mjs), [incrementalAdmission.test.mjs](../incrementalAdmission.test.mjs), [nativeRim.test.mjs](../nativeRim.test.mjs), and [preload-surgical-receipt.test.cjs](../../../electron/preload-surgical-receipt.test.cjs).

**Native wet film (A2).** When the wet coat requests the tiled native floor, the reader checks
both ledger samples with the same rounded display positions and owner normals before copying
each triangle. The full floor still determines the triangle budget. The filtered result is private
to that wet ledger. Indexed corners within a tile share a read-only vertex for this build.
The same three-decimal position key still joins coincident vertices across tiles. Each incidence
contributes once and in the same order. The [film comparison](../materialBoundarySurface.test.mjs) checks the attached cells and
every position, normal and colour against the full floor, including a dry follow-up.

**Native cut admission (A3).** A writer declaring `fenceCutFields` uses
the completed geometry fence as credit for the next cumulative FIELD. The
wall, clipped sheet and motion are installed together. A newer POSE can still
arrive first. The [delivery trace](../../../../docs/episode-stream-contract.md#preparation-and-reader-backpressure)
compares each drawn wall with the native wall at that POSE independently of
the outstanding FIELD.

**Superseded native builds (A2).** Preparation starts at admission. A waiting successor does
not compete with the admitted frame for worker time. When a newer request supersedes a held
result, the new delta inherits
the skipped tiles and clip before the held result is released and logged as stale. [Band tests](../materialBoundarySurface.test.mjs)
verify the intervening wall and clip and compare the final installation against a fresh build.

**Native depth probes (A2).** The two Sandbox read-only rays query the displayed geometry.
For ordinary large float32 triangle meshes they intersect the local bounds of consecutive runs
of 96 faces first. Bounds are reused only for the same position and index attributes, arrays
and versions. Three intersects every surviving run in face order, including back surfaces
needed by clip planes. The original draw range is restored before the synchronous call
returns. For native probes intersect each run with a triangle-aligned
draw range. The source BVH binding uses the same check in its ordinary
fallback, including inside the native clip wrapper. The wrapper still
filters all returned hits. Other custom raycasts, unaligned ranges,
morphs, multi-material meshes and cursor picks keep their original paths. The depth ray wants only the
first hit that no clip plane hides, so it takes the nearest surfaces first and searches nothing beyond the nearest
such hit. Before, each ray also went through both skull tables, the pial surface and the white matter under intact skin,
about 3.5 ms a ray in the app (`native-ray-through` restores that). See [picking tests](../sourcePickingBvh.test.mjs).

**Native visibility evidence (A2).** An episode frame reports the instrument of the actual mounted
mesh even during a descriptor change. It distinguishes a hidden mesh, a tip outside the projected
view and a missing main pass. The fluid revision travels beside the level or film evidence already
collected for the visible field. The [meter tests](../../../tests/surgical-episode.test.mjs) require
the matching physical change and a completed frame.

**Native displacement installation (A2).** The episode overlay snapshots the numeric key column once,
before the decoder reuses its buffer. The head reader keeps rows belonging to intact head tissues and
indexes each geometry by four-voxel bins of immutable rest positions. The current support includes the
1.5-voxel halo for the normal stencil and all body cells. Previous support is restored in the same call,
including all vertices on first use of an inherited patch. Only changed attributes need upload and
pending ranges survive hidden frames. No triangles, displacement components or normal samples are removed.
The [registered surface reader](../acceptedSurfaceMotion.ts) uses the same keys on native identity rasters,
building the 27-cell guard and residual only for stencils the displayed surfaces query. Native
views reuse unchanged records by identity and check the per-view residual cache before consulting
the removal ledger. A new view always gets a fresh cache when motion inputs change. The raw signal
reader needs only the unknown flag on that path. Raster transfers and attached vessels keep their full
transport rules. [Sheet](../nativeWorld.test.mjs) and [registered surface](../acceptedSurfaceMotion.test.mjs)
tests compare with the full calculation, including the restoration of positions and normals.

**Deforming sheets.** Every other vertex of those sheets, edges and walls moves by the `deformation` field
(RAS displacement of displaced cell centres), interpolated trilinearly over the eight cell centres around its rest
position, counting only the cells of its own tissue (scalp for the skin and scalp walls, dura for the dura; a cell of
that tissue without a row is at rest) that are not removed, renormalised by their weights: air, kerf and the next
layer carry no displacement of the sheet's tissue (unweighted, a lifted flap's skin took half the lift and crumpled in
the app). Bone sheets never deform; they move only with a body. Normals follow J⁻ᵀ n with J from central differences
over half a cell. Rest positions and normals stay in
the geometry's `nativeRestVoxel` and `nativeRestNormal` attributes, which the head band worker reads, so cuts are
still built in rest space; a patch clipped from a posed sheet inherits them by its face and barycentric weights.
Because the sheet edge and the wall rim share rest points and one map poses both, they stay welded under motion (the
test: identical positions under a non-uniform field, each equal to the trilinear field within 1e-6 mm). No authored
hinge or seam is read. The cortex keeps its pial rows.

**Checking it in the app.** `desktop/electron/verify-live-practice.cjs PACKAGE OUT --sandbox --stepping r3-40 --size
1440x900 --stills-plan PLAN.json` (hidden) waits for the native Sandbox to settle, aims the microscope at each planned
point (`name`, `focus`, `fieldMm`, `angle`, `azimuth`, `waitMs`) and saves the app and field stills with the frame
rate, renderer memory and the native records the view holds; the scenes come from `RESECTIONLAB_NATIVE_START_EDITS`.

**Native heat (V3).** The [thermal finish](../sourceCutFace.ts) illustrates the published simulation state.
The model is unvalidated for injury. Colours have no clinical interpretation and cannot establish necrosis.
[Display thresholds](../nativeWorld.ts) are the maximum of three ramps, clamped at their endpoints.

- Current temperature in `temperatureV1` from 47 to 70 °C gives strength 0 to 0.5.
- Its dose from 20 to 180 degree-seconds above 37 °C gives 0 to 1 only if the cell has spent time at or above 47 °C.
- `coagulationV1` gives 0 below Ω = 1 and 0.5 to 1 from Ω = 1 to 3.

A cropped two-channel texture interpolates bone and soft tissue separately at rest cell centres.
Bone uses the local interpolated strength squared for a brown tint on the lit material. This preserves the
visible grain and layer transitions without extending the dose along both triangle normals.
The native bone wall casts the lamp's shadow on the bed. The intact skull
stays out of the shadow pass. Oblique light falls off with the fraction of
the measured wall depth, more steeply on the face turned away from the
light. The depth shading and diffuse fill are illustrative.
The thermal ledger retains the full dose. No bone dust is rendered.
Soft tissue darkens and loses saturation over its existing finish,
including the coagulated bed. Cells lose the tint when their published rows disappear.
No field means no finish. Python episodes keep the teaching markers only.
[Tests](../nativeWorld.test.mjs) check the ramps, placement, separate channels and removal on Reset.

### Transport at a locally deformed cut

The opt-in V3 declaration `cutBoundaryRevision: 1` publishes
`cutBoundaryTransportV1` for the admitted scene. It supplies the composed RAS-mm
offsets of its Hex8 corners and the element selected by each retained source
owner. Contact applies that map to the surviving sub-cubes. The finished wall
binds its resting vertices to the nearest exposed retained face within 0.75 mm,
in the same one-cell collar around the sub-cell edits. It interpolates the
same mapped face triangles and carries the wall's existing smoothing offset.
A coincident support must give the same displacement in each tied element.
Unsupported vertices follow the ordinary scenario shift.

With the experimental Hex8 `backgroundShiftRevision: 1`, the packet includes
scene-aligned background nodes around the wall and collar, patch-local
element references and any split-piece labels. Unbound wall points use the
fixed field at the rest point. A retained piece adds its local motion.
The registered pia arrives in absolute engine coordinates. Applying the
display shift again would move it twice.

Only the affected display offsets and normals are updated during traction.
The removal bits, material sampling, wall indices and clip field stay in source
coordinates. Picking reads the visibly posed triangles and resolves the source
support on which the hit rests. Surface wetting uses the same posed floor. The
smoothed finish and the retained collision support have a geometric residual.
The pial surface keeps its own geometry declaration. Free-liquid levels and
capacity still come from the recorded raster fluid law. The held pair was dry.

At the registered Law 3 CUSA dry checkpoint (action 276), the wall lay behind
the unclipped contact-bound pial stock by a median 1.07, 1.29 and 1.60 mm on
front-facing wall-first rays at 0°, 16° and 32°. The nearest posed pial
triangles show a seam discrepancy despite the wall passing its local rest-pia
depth check. At 16°, 69 of 594 wall-first samples lie outside the posed pia by
up to 0.393 mm. Two points on the bright foreground rim stand 0.070 and
0.126 mm outside it and resolve to retained owner 1878513. Its mapped contact
support at the same two queries stands 0.021 and 0.227 mm outside. The rim
remains bright with diffuse light alone. A separate thin far rim shows
stock-facing wall triangles at oblique angles. Both are visible on the dry wall.

Clipping the wall against the signed nearest posed pia clears the exterior
hits in the sampled views but would hide accepted retained-owner support. It
also leaves 27 overhead and 20 oblique rays without a drawn surface within
the 172 mm audit range. Near recent cuts, the contact model defers to retained
sub-cells. A shared posed seam needs the pial aperture and cut wall to agree
on this ownership handoff. The clipping candidate stays out of the renderer.
The bound ray receipt and native face-orientation stills are in
`qc/engine-continuation-20261203/fluid-local-transport-v3/` on the local data drive.

A coupled feasibility test located those 196 exterior wall hits on 29 source
pial triangles. The cut owner occurs among the corresponding triangle's
registered owners on 191 rays. Four of the 33 source vertices lie inside a
surviving, invertible carrier of a registered owner. No complete triangle does.
Clipping each source triangle through the exact retained sub-cell tetrahedra
gives shared transport for 0.443 of the 6.324 mm² sampled. Allowing any eligible
containing owner yields 0.479 mm² and still leaves every source triangle
incomplete. Under that alternative, 3.682 mm² falls outside the eligible pial
labels and 2.162 mm² falls inside removed sub-cells. For the four valid vertex
maps, switching from the existing pial pose at the same source IDs would move
the vertices 0.269–0.453 mm, leaving continuity to adjacent stock unresolved.
The candidate remains a feasibility result. Unwitnessed material and the
transition between the contact carriers remain unknown. See
`shared-wall-pia-material-map-summary.json` in the same archive.

The compact hands-on CUSA trial measured the dry wall after withdrawal at
action 277 with its recorded 32° camera. GPU surface IDs agreed with the
first wall hit on 1,489 of 1,490 sampled wall rays. The front-facing wall lay
a median 0.727 mm farther along the camera ray than the unclipped pia. At
the near rim, 280 wall hits stood outside the oriented, deformed pia by up to
0.355 mm. All 280 had retained tissue support. The physical support itself
lay outside the pia for 229. Simply clipping the rim would remove those hits
and leave 54 sampled rays without any surface in range. Only 0.443 of the
5.139 mm² of implicated pial triangles shared a verified retained support,
with no complete triangle covered. Suppressing specular light altered the
pale foreground rim by a median 2.57 luma levels and the brightest tenth
of floor glints by 23.59. The aligned microscope image, GPU controls,
ray maps and physical witnesses are in
`qc/engine-continuation-20261203/exact-visible-law3-dry-wall-277/`.

A generated wet coupon quantified the separate liquid limitation. Its mapped
septum overlaps 0.172 mm³ of the original fluid distribution. The connected
sub-cell prototype conserves 1.375 mm³ across retained water and spill.

The acquired CTRL_1277 cut under the opt-in declaration was also dry after
its first CUSA action. A separate accepted irrigation pulse then retained
6.667 mm³ in ten cells under the legacy free-fluid model. The mapped retained
tissue intersects four of those fluid cells. Overlap is bounded by 0–0.07545 mm³
across possible in-cell liquid placements. Filling from each cell bottom
under the recorded gravity gives a conditional interval of 0.00738–0.07544 mm³.
The fluid ledger remained 33.333 mm³ added, 26.667 removed and 6.667 retained.
`qc/engine-continuation-20261201/physical-visual-coupling/transport-cusa-overlap.json`
holds both checkpoints' read-only measurements on the
[local data drive](../../../../docs/local-storage-ledger.md).

A detached placement trial on that same irrigated checkpoint found 25.363 mm³
of connected clear capacity at 1/16-cell resolution within the 28-cell
neighbourhood. It placed all 6.667 mm³ with zero mass residual. The trial
reallocated 3.614 mm³ across raster cells under its settling order. The
result establishes available local space at the measured pose and leaves
the minimum displacement needed by a future fluid law as a separate question.
`real-wet-placement-preview.json` records the trial in the same evidence directory.

A separate branch from the dry cut cleared both instruments, declared
`fluidLawRevision: 2` and used checked re-entry to repeat the same irrigation.
The first 0.2 s pulse retained 6.667 mm³ of clear irrigant, classified as a film.
A second pulse retained 13.333 mm³. Both pulses conserved liquid and blood
quanta, with zero spill and no new recorded injury. The following 0.3 s inspect
reduced the equilibration gap from 0.687 to 0.153 mm³. At each checkpoint the
only wet cell near the tip held the same 0.687 mm³ after either pulse, then
0.153 mm³ after inspect. The declared wet cells and locally mapped retained
tetrahedra had zero candidate intersections at all three checkpoints.

The renderer selected two equilibrium planes for the second pulse and inspect.
The upper plane crossed no supported domain samples. All possible fragments
of the lower basin lay outside the 12 mm CUSA view at both 1440 × 900 and
1050 × 720. The full texture-support and camera test ran before tool and tissue
occlusion. An exhaustive check of 3,593 admitted, posed cut-wall triangles
found no intersection with the wet tip cell's closed box. The closest support
was 0.772 mm away, outside the 0.25 mm contact collar used in the audit. This
checkpoint therefore supplies no local cut-wall film support at any viewing
angle. The detached packages, ledger and geometric results are in
`detached-hydrostatic-guarded-reentry/` within the same evidence directory.

The wet-contact comparison at the closest posed wall point gives zero coverage with reaches of 0, 0.0625,
0.125 and 0.25 mm. The separate i1680 wet checkpoint supplies a positive optical control from its six archived
unoccluded cut-wall hits. At those hits the modeled fill depth is 0.407–0.499 mm. The contact comparison reaches
one hit at zero reach, five at 0.0625 mm and all six at 0.125 mm. These are readbacks of recorded wall and wet
cell coordinates at the same cameras. The positive checkpoint predates cut-boundary transport.

On the recorded wide CTRL_1277 Frazier pair, the held source's modeled centre
moved 0.061 mm between load and release. Its 32 retained quarter-cell corners moved
0.035–0.074 mm according to the saved V3 field. The old wall and the rounded
collision support both stayed fixed throughout the audit. The old wall's depth
differed from the raster by 0.215 mm median and 0.469 mm p95 over 68 matched rays
near the grip. `qc/engine-continuation-20261201/physical-visual-coupling/`
contains the runnable pair comparison and receipts on the
[local data drive](../../../../docs/local-storage-ledger.md).

### Shared source pial contact

`sourcePialBoundaryV1` is an opt-in model for a new host rehearsal. The build
command takes the exact case and its registered source companion.

```sh
.venv/bin/python scripts/build_operative_source_surfaces.py CASE.ressectionlab \
  --bind-pial-boundary operative-source-surfaces.npz --output NEW_DIRECTORY
```

Open `source-pial-boundary.ressectionlab` next to the newly bound companion.
Its case and scene identities include the original source receipt, working-grid
binding, geometry digests and immutable geometry bytes. The companion's pial
positions, triangles and owners must match the case. The new case starts with
intact anatomy and supports replay from its embedded geometry.

The engine tests capsules against the source triangles in RAS millimetres.
Retained parenchyma contacts can move to the actual cortical boundary on
supported intact faces. Capsule contacts with other material, contacts inside
the retained cortex, and explicit protection continue to use their source
ownership and guards. Each raster occurrence must have a supported exterior
witness before its contact can be dropped. The removal field applies that same
intact-pia check to the swept CUSA eligibility, then uses its existing
sub-sample ledger to carve admitted cells. Open or unsupported surface regions,
declared overlapping tracts and the join near resection keep their ordinary
occupancy and removal checks. The pia is a source estimate. Missing anatomy
and incomplete functional coverage remain UNKNOWN.

Removal field revision 2 (`view.cusaV4.removalFieldV1.declaration.revision`
2) changes what the viewer must draw. With `cusaTipRevision` 2 the CUSA slot
uses the appended `cusa_flat_tip` profile and carries `slots.<hand>.cusaTip`:
a flat-faced tube of `outerRadiusMm` with an `innerRadiusMm` bore, face at the
slot position, no ball and no cap. The `materialBoundaryV1` view carries retained sub-sample masks
and quantised rest-pia distances. With `pia-clipped-v2` it also carries the
signed distance to the carve front. The engine declares the units and source
bindings in the [CUSA contact model](../../../../docs/cusa-contact-model.md#flat-cusa-tip-and-pia-clipped-material-removal-field-revision-2).
For the accepted revision 3 tube the distal wall has a satin finish.
The annular face sits at the declared end plane with a single visible
surface. From behind, the side of the tube can occlude its opening.

The worker extracts the cut wall on the engine's six-tetrahedron lattice,
clips it at the pia, and joins it to a patch of the original pial triangles.
The retained part of each source triangle keeps its face ID. Clicking the rim
resolves the hit on that source face in its displayed pose, using the same
owner and visibility checks as the surrounding cortex. Wall vertices follow
the cut transport. The scalp, bone and dura retain their own display layers.
`materialBoundarySurface.ts` defines the surface construction and
`materialBoundaryDisplay.ts` poses it.
The join requires consistent loop orientation and limits each connecting
edge to 0.5 mm in rest space. If a split, merged or unmatched rim fails
these checks the viewer preserves the measured wall and clipped pia,
leaving the join open. Inspect unmatched loops for gaps. The bridge
limit is a display constraint and gives no physical error bound.

The viewer admits fluid contact shading once the drawn wall matches the
accepted state, material-band digest, transport and shift. A failed worker
build retries in the renderer. If that build also fails, the viewer reports
the error and draws the removal-field wall for that digest. A changed band
can be built again. Set `localStorage['rl.materialBoundary'] = 'off'` to
compare the removal-field wall on the same state.

The registered pia's appearance is driven by its anatomy (`pialAppearance.ts`):
a fold value per pial vertex (offset from the mesh Laplacian-smoothed at gyral
scale, along the outward normal: positive on crowns, negative in sulci),
averaged into a 1 mm byte texture computed once per asset in
`pialFold.worker.ts` (about 1.3 s for 307 k vertices) and read at the rest
point by the pial mesh and the band's pial part alike. Crowns are slightly
paler, sulci darker and more violet-red; a wrapped, red-shifted scattering term
stands in for light carried under the surface (lamp on the viewing axis); a
faint cool grazing sheen over sulci stands in for the arachnoid bridging them
and is absent over an opening. Illustrative, not measured optics; it moves no
vertex and draws no vessel the case does not carry.
`localStorage['rl.pialAppearance'] = 'off'` builds the scene without it.

The same float32 voxel positions drive collision and the pial mesh. The engine
maps its accepted continuous brain shift and local deformation through the
surrounding source-cell weights, then supplies absolute vertex updates keyed
to the source mesh. The renderer keeps separate rest coordinates for cavity
clipping and applies that mesh motion once. The pia continues to carry source
owners for picking, while the cavity wall follows the declared removal field.

The desktop can request `pialPositionRanges` when it already holds a live
view token. For a sparse change with identical mesh bindings and stream
length, the sidecar sends only the changed spans of the encoded positions.
The desktop reconstructs the complete position packet against that token
before using it. A reconnect, a changed binding or a dense update supplies
the full field. `RESECTIONLAB_REFERENCE_PATHS=view-pial-position-ranges`
selects full-field delivery for comparisons.

At the first changing shift in the registered CUSA trial (actions 274–275),
229,225 position rows changed and the desktop received the full 4.89 MB
field. Typed-array decoding and accumulation of face normals in the original
triangle order reduced the median CPU time to decode, pose, relight and
bound this mesh from 277 to 29 ms. Across the earlier traction and release
views, the same work fell from 278–297 to 25 ms. The position bytes, normal
bytes and bounds matched Three.js at all four states (307,210 vertices,
612,742 triangles). Only 861 position rows differed between the loaded and
released views, so that transition could use a 57,107-byte patch. These
times measure the mesh update. The registered input hashes and comparisons
are in `qc/engine-continuation-20261201/physical-visual-coupling/cusa-wall-cpu/`.

On the CTRL_1277 rehearsal, capsule probes hit all 50 sampled pial triangle
centroids near the dural window, at rest and after a 0.354 mm imposed local
displacement. Probes 0.25 mm outward reported 18 contacts with the raster and
one with the shared surface. All 9,515 displaced renderer vertices matched the
engine's float32 voxel positions exactly. The bounded probe, its receipt and the
independent package are in `qc/engine-speed-20261130/pial-boundary-20261201/` on
the [local data drive](../../../../docs/local-storage-ledger.md).

The engine reuses the settled shift and projects only the vertices whose
source-cell weights include a local deformation. Select the original full
projection with `RESECTIONLAB_REFERENCE_PATHS=pial-motion`. A 16-tick V3
comparison on the same full-head source moved 880 pial vertices at its
endpoint. Projection time fell from 14.23 to 1.82 ms per tick, and median
whole-tick wall time from 31.77 to 18.28 ms in four alternating runs per path.
Accepted state IDs, vertex coordinates, the displacement bound and the render
packet agreed bitwise. `pial-motion-canary.json` in the same directory holds
the per-run timings and accepted state IDs.

The opaque illustrative microscope uses registered rest RAS for the diffuse
and relief detail of admitted pia. It fades the smallest bands as the pixel
footprint grows. The surface uses a dielectric reflection with roughness
0.55. The generic camera-facing gloss is disabled in this mode. Local liquid
uses the accepted field's wetting pass. Source labels, inspection views and
pia without a matching position packet use their existing material paths.
The texture and roughness are illustrative. White-light operative footage
shows diffuse tissue colour beneath localized reflections, and in vivo
spectroscopy separates diffuse return from specular glare.
[Hamer and Poonnoose, 3:40](https://stream.cadmore.media/r10.3171/2024.10.FOCVID24126) ·
[Grande et al., figure 1A](https://doi.org/10.3390/brainsci16101039) ·
[Pichette et al.](https://doi.org/10.1117/1.NPh.3.4.045003)

The two-angle CTRL_1277 comparison at 1440 × 900 and 1050 × 720 used identical
accepted pial and cavity geometry. The tested finish preserves the recorded
6.67 mm³ irrigation-to-clear cue and the pial detail remains subtle. In the
upper bank, the share of pixels in large same-code luminance regions was
39% and 35%. The stock values were 28% at both sizes. Removing the relief
entirely would increase those shares to 55% and 53%. Returning to the same
lens gave identical pixels. Across the four dry pairs, GPU median differences
ranged from −3.9 to +1.0 ms. The native 8-bit crops and measurements are in
`qc/engine-continuation-20261203/cortical-optics-material-study/relief-trial/`.
The production shader check in `production/` records the linked rest-coordinate
attribute and the material and liquid uniforms through preview and back into
the accepted view. The accepted image matched the tested finish pixel for pixel
at each size.
[Local data drive](../../../../docs/local-storage-ledger.md)

### Anatomy at an opening

[RetainedHead](../retainedHead.ts) reads the accepted labels, removals,
subcell masks and measured flap centres. A reflected sheet leaves its
original location. Do not span a hole just because an earlier outline
encloses it. A dural label still denotes **assumed** tissue.

- [Stationary surfaces](../retainedSurface.ts) share edges between
  neighbouring faces. A windowed sinc filter follows the quad perimeter.
  At a hanging edge between full and partial samples the two sides keep
  their common segment. At column-aligned openings, fit the cut outline
  on the scalp and skull. The through opening on the inner table can have
  a different outline from the thicker wall above it. Narrow slots keep
  their separate walls. The face check protects triangle orientation and
  projected area. Prepared stationary bone keeps its source mesh and
  shares the clipped seam with the cut patch.
- The raised scalp keeps the source skin, underside and layered cut edge.
  They use the same fitted displacement at a shared point. A lifted bone
  flap and a folded membrane use a [continuous exterior](../retainedLeaf.ts)
  fitted to their measured centres. Translating a bone flap still exposes
  its curved underside. The stationary side of a folded membrane uses the same
  continuous reconstruction on each connected piece. Partial masks use
  the finer joined boundary. Detached pieces use their own incident owners.
  A separated fragment cannot pull a shared edge across the gap.
- The [sheet lighting](../retainedNormals.ts) uses the supported source
  normals on stationary dura. A reflected sheet uses the gradient of its
  smooth density field. Lighting cannot add coverage. Each retained triangle
  carries its owning sample. Picking, visibility and axis depth use the
  rendered surface. The engine still computes contact with the full tool.
- The working view keeps the authored pia, tumour, fitted lumens and
  detailed vessel surfaces through native deformation. The original
  [material exterior](../retainedBrain.ts) remains available to a
  [hidden comparison](07-source-quality-and-validation.md#prepared-surface-review).
  Always compare the visible result and the
  [G19 measurements](../../../../docs/rehearsal-performance/36-surface-agreement.md).

The skin covers the whole head the T1 shows, so the
external overview is a complete head; only vertices inside the working grid
are bound to engine cells. Tract streamlines show only with source-label colours or
inspection transparency; the large static sheets (skin, skull, white matter)
cast no shadow under the near-coaxial lamp, which keeps the settled
microscope frame near 30 ms at 1440 × 900.

The opaque microscope uses a parenchymal finish on a visible segmented lesion.
A reconstructed tumour surface can be physically exposed through a cortical
recess. It keeps its depth and contact geometry. Its segmentation does not
supply an optical tissue diagnosis. Source-label and cutaway inspection expose
the original planning classes. If the case declares generated T1 lesion
contrast on an acquired host, ordinary cortical and cavity surfaces omit the
MRI brightness modulation across the entire field. The surgeon can still
inspect the registered T1 and its generated signal in the explicit image views.

When a case expects an operative surface package and it is missing,
unreadable or from another case, the field stays covered. When the study
is available, **Rebuild surfaces from study** can regenerate the package.
Without the prepared pia an unassisted field stays withheld.

The settled microscope image falls off darker beyond
1.08 radii of the bone flap outline (to 40% before tone mapping by about two
radii), so scalp and drapes recede and the eye goes to the opening.

The working grid's crop faces are drawn in one neutral section colour. Native
free operation hides the violet planned incision and bone outline. Other
exposure views can mark the intact skin until the scalp is incised. **Head axes** above the body guide show R, A and S of the
scene frame as the camera sees them. Parked (not inserted) instruments are
hidden in the microscope and in the external views; **External scalp
overview** turns about the exterior normal away from an inserted handpiece so
it does not fill the foreground. **Inspection cutaway** samples the accepted
engine occupancy on a 170 × 170 mm RAS plane at 0.5 mm intervals. At high
magnification it samples a narrower area, down to 0.0625 mm intervals.
Bone, scalp, dura and parenchyma take their material colours where they
occupy the plane. A registered vessel has a source-bound annulus, with
the assumed research wall thickness and an open bore. Coarse vessel
samples whose walls are unresolved are disclosed on the cap. Double-click an
unresolved sample for **Vessel estimate · wall unresolved**.
Unowned space, burr holes, vacated flap beds and the resection cavity stay
transparent. Parked tissue and brain shift follow their accepted location.
In the opaque microscope, an intact path with partial wall coverage keeps its
continuous registered source exterior and the supported analytic lining. The
source exterior follows the current fitted path, and unresolved faces retain
their source-estimate status for picking. The opaque microscope omits a
detached component only when every vertex is in unresolved coverage, the
original indexed asset and its coincident seams give no attachment, and the
source tags have no vessel owner. At least one tag must belong to an occupied
source host. Each occupied host must be explicitly removed or moved in the
accepted ledger, and the same-state, same-scene vacancy packet must mark
every tag vacant. The source surface itself remains available in inspection
with its estimate provenance, alongside the supported analytic wall.

At CTRL_1277 action 276, a detached estimate on path 494 has seven distinct
source-coordinate tags. Four belong to the recorded dural flap and all four
moved with it. The other three were unlabeled at rest, and all seven are
vacant in the accepted state. The larger connected wall remains in the
ordinary view, including the nearby pick at retained vessel cell 2231385.
The scene receipt reports any omission as `vacatedSourceEstimateComponents`.
The matched 1440 × 900 and 1050 × 720 microscope images and the retained-wall
negative control are in `qc/engine-continuation-20261203/vessel-vacated-host-estimate/`.
[Evidence archive](../../../../docs/local-storage-ledger.md)

The cap uses the preoperative scan only for brightness. Click a solid part
of the cap to select its layer. The adjacent longitudinal image is a separate
preoperative source section. The material cap reports when an accepted state
or recorded frame is unavailable for inspection.

`desktop/electron/verify-material-sections.cjs` checks the application at
1440 × 900 and 1050 × 720. Set `MATERIAL_SECTION_CASE` to a saved host
rehearsal and `MATERIAL_SECTION_RECEIPT` to its accepted action receipt.
The default positions and microscope focus points use EDEN2020 CTRL_1277
lesion 02. In `MATERIAL_SECTION_CHECKS`, `compareOrdinary: true` captures
the ordinary microscope image at the same lens and accepted state. A custom
vessel check can use `vesselLumen: {segmentId, mode: 'intact', stationIndex, regionId}`
for a transverse annulus, `{segmentId, rim}` for a severed stump or
`{segmentId, mode: 'lateral'}` for a side opening. Use `mode: 'lateral-material'`
with its `regionId` to slice the shell through that opening. In the paired
inactive case, supply the accepted arm's `referenceBreach` and
`sourceCentrelineSha256` to test the same plane. The verifier compares the
native material raster with the installed opacity, samples the screenshot
and checks rays against the registered wall meshes.

CUSA V3 keeps exact pending work on cells it has not yet removed. The bridge
sends it as `cusaProgressV1` (pending cells and the fraction of each cell's
removal threshold); views without it are unchanged. The cavity field treats a
worked cell as partly occupied, so the displayed wall recedes into it within
the existing half-cell display bound instead of stepping a whole cell at a
time. Removal, counts and picking stay with the engine's whole cells.

CUSA V4 (`cusaV4`) keeps the same per-cell pending layout; the bridge sends
its progress through the same `cusaProgressV1` field, with each cell's
threshold set by its tissue kind's relative rate.

The practice HUD (`PracticeHud.tsx`) starts with the modeled clock, unmeasured
residual and any obscuration at the last local field inspection. Opening it shows
the reported navigation reading, registered preoperative tract estimates and the
most recent sampled surface fluid. In a C++ world episode with a wound the chip
also says, on its own line, what `woundsV1` and `fluidLedgerV1` say: a vessel
open and bleeding (an unsealed wound at 1 mm³/s or more, with the modelled rate, the blood bled and
still held), a cut vessel open with no flow now, or sealed; its modelled blood
loss stands where an episode without that ledger says *unmeasured*. The host
rehearsal uses the displayed state's
`operatorObservationV1` projection. Missing or stale readings remain UNKNOWN.
The expanded field shows the latest observed reading for filming. **Teaching
audit** in the ordinary workspace enables the full simulator accounting and
diagnostic overlays. In the microscope, **Layers** and **Source extent** fold the
layer keys and the source locator into two chips; a picked layer's inspection
stays outside the fold.
