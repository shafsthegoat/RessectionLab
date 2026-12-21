# Patient imaging viewer

Repository upkeep follows the [maintenance policy](../../../CONTRIBUTING.md): keep current-use material,
retire obsolete code/docs/artifacts, and archive useful history outside the tracked tree.

One WebGL2 context shares original MRI and annotation textures across the 3D scene and three linked MRI views. Source arrays use NumPy XYZ C order (Z fastest); texture dimensions reverse this order. Source affine transforms are retained, including oblique spacing. LPS inputs convert once to the RAS display frame. Cursor positions and complete instrument dimensions are millimeters.

The default 3D focus layout and optional equal-pane image review layout reuse the same renderer, camera, source textures, and linked physical cursor. Each source view can expand and restore within either layout. Controls and pane headers sit outside the rendered image areas; actual image-area bounds drive GPU scissoring, slice aspect ratio, scale bars, and pointer mapping. Hidden panes submit no draw calls. Layout changes do not reset the camera or alter routes, images, masks, or measurements.

The bottom-left **Body orientation guide** is a generic, naturally proportioned mannequin with a mint head and patient-right/left labels. It follows the actual 3D camera rotation (including roll and microscope views), with a fixed screen size independent of pan, zoom or source voxel orientation. Appearance can hide it; the choice persists per scan and old workspaces start enabled. Its two original smooth meshes render in a separate scene through the same WebGL context, after anatomy compositing and inside their own depth/scissor bounds. It participates in no anatomy bounds, fitting, clipping or picking.

When a displayed surgical state supplies valid body/head-to-room rotations, the head stays aligned with the brain and the torso uses `inverse(headRasToRoom) × bodyRasToRoom` about the neck. The caption names the recorded posture and **Down** shows room gravity in head RAS; ⊙ means toward the viewer and ⊗ away. The rigid posture model keeps limbs neutral. Labels and transforms follow the committed tissue display, including previews and replay; missing/invalid transforms return to **Anatomical reference** without inferring a patient setup. The guide does not change the recorded posture or source camera.

From `desktop/`, `pnpm exec electron electron/verify-orientation-guide.cjs --report-dir testcases/outputs/<fresh-run>` checks actual hidden GPU views and pointer pass-through. `ORIENTATION_CASE` selects an existing local `.ressectionlab` or `.rsworkspace`; native archives are copied into the run before opening because header Save updates the opened archive. `ORIENTATION_REOPEN=1` checks a saved hidden guide in a fresh process; `ORIENTATION_RECOVER=1` also exercises graphics recovery. `ORIENTATION_APP_BUNDLE` selects the built app's actual main code, renderer and frozen engine while keeping the verifier hidden.

Source binary annotations produce display surfaces in a worker. The 0.5 isosurface rounds voxel corners; quantitative volumes always come from native voxel cells, never mesh volume. No generic brain surface is substituted for missing patient anatomy. The source-image plane starts visible in 3D and can be toggled; the linked source views remain visible.

## Anatomical workspace display

The **Scan volume** control composites CT or MRI scalar data by GPU ray marching, independently of annotation surfaces. CT bone, CT soft tissue, CTA and sequence-aware MRI presets map the source values to linear color and extinction per millimetre. The primary ray uses linear source interpolation, affine-correct gradients and ray steps, and front-to-back Beer–Lambert compositing. Explicitly styled CT skull context combines the configured color with the underlying HU to retain variation inside the bone. Opaque scene depth stops rays at anatomy and instruments. Depth peeling retains four foreground translucent mesh boundaries at rest, using the mesh materials and clipping. The remaining transparent fragments are composited as a tail at its nearest depth, with approximate ordering inside the tail. Interaction uses that bounded tail alone, and release restores the foreground peels. Colors are tone mapped once at final display.

The same RAS cutaway clips the scalar volume and surfaces, exposing the acquired intensity field at the cut. Camera movement uses coarser ray steps and a smaller framebuffer. Pointer release restores four progressively jittered samples accumulated in linear space. A camera, geometry, appearance, instrument, clipping or layout change invalidates accumulation. Static refinement reuses the mesh/depth passes. The volume framebuffer's long edge is capped at 1024 pixels when settled. During interaction it ranges from 240 to 720 pixels, adjusted from asynchronous GPU completion. Drag and final-quality render targets are cached separately and disposed on case replacement with the volume textures. The shared drawing buffer and linked slices retain their display resolution throughout gestures. Wheel bursts, slice navigation, and appearance changes stay in interaction mode until 150 ms of quiet. A single GPU frame may be in flight, with later input coalesced to its latest state. Scan-volume settings persist per source. Accepted removal carves the displayed scalar volume: a display-only copy of the grid draws removed cells, and operative bodies that have left their bed, at the scan's lowest value, so the cavity is empty instead of hidden. The source texture, linked slices and the engine's counts are unchanged. Passive replay, which removes nothing, still hides the volume. Scan volume and annotation visibility have independent controls.

Camera persistence does not reapply unchanged layer materials. Cursor, visibility and opacity updates independently invalidate their own uniforms. The volume pass visits visible layer indices in original order, preserving overlap compositing and isolation behavior, including opaque and zero-opacity selections. Native visibility loads retain previously admitted layers from the same scan in document order, so hiding one while loading another does not evict its masks and meshes. Scan changes, revisions, corrections and original/preview changes still hydrate their own view.

The host supplies each scan's `ViewerWorkspaceSettings`. Layer color and opacity update existing surfaces and slice uniforms without inference or mask changes. The 3D cutaway clips segmentation meshes and the source plane in RAS millimeters, leaves original slices intact, and excludes clipped or fully transparent surfaces from cursor picking. It has no tissue-removal meaning. Camera position, target and up are emitted after direct interaction; saved cameras suppress late worker-driven fitting. Layout, plane visibility/orientation and contrast are also host-persistable.

For acquired CT and CTA, **Scan** starts with bone visualized from the selected acquisition. **Appearance → Show 3D bone overlay** restores the skull and bone meshes for comparison at the current cut, camera and linked cursor. Other annotation surfaces and linked slice contours remain available in both settings. The preference persists per scan. Workspaces saved before this control retain their previously composed view when opened and pick up the acquired CT default when Scan is selected. Label isolation and structures-only display keep their bone overlays.

An optional `ViewerRegisteredFusion` is admitted only for the displayed reference case with a source-provided or verified registration and an explicit source-to-reference RAS transform. The second original grid is sampled through inverse source affine × inverse registration transform. Equal shapes or plausible appearance never authorize fusion. Outside the second scan's coverage, the primary image remains unchanged. Invalid replacements clear prior fusion before returning an error. This is grayscale source-image blending on MPR and the 3D plane, not volume raycasting or a registration algorithm. Source-provided registration remains labeled as such.

The **Appearance → Smooth surfaces** control starts on and persists per scan. Native meshes and the independent single-mask worker use the versioned Hann-windowed Chebyshev sinc policy in `src/resectionlab/surface_policy.json`. Tumors use 40 iterations / 0.03 passband and the smaller of 1 mm or 1.5 voxel altitudes. Independent-worker vessels use 20 / 0.1, bounded by half a voxel altitude and one quarter of local radius. Worker-generated context uses 20 / 0.1 with a half-altitude bound. Native vessel walls use local foreground depth, limited displacement and local balancing of normal motion to preserve caliber on the source contour. Shallow score crossings on one-sample strands and acquisition boundaries stay fixed. Unsupported or sheared radius estimates use a conservative one-eighth-altitude bound. The [native vessel geometry guide](../../../docs/native-vascular-geometry.md) describes source evidence, section measurements and the shared research wall.

In the sinc filter, only existing mesh neighbours interact. Open/nonmanifold edges stay fixed. Actual float32 output is checked for reversed/collapsed faces and new nonadjacent-triangle intersections, including coplanar intersections. Local backoff precedes connected-component rollback; rollback is rechecked against retained components. No components are deleted, bridged or decimated. Worker-generated context meshes above two million triangles retain their original source geometry with an explicit high-complexity fallback, bounding cold preparation; vessel and tumor meshes still receive the full safety checks. Subvoxel limits cannot repair false-positive or missing anatomy. Probability contours require agreement with the exact mask at the stored 0.5 threshold; edited or inconsistent fields fall back to the binary source.

Authoritative engine rehearsal uses the shared source ownership partition and the current accepted material masks. Raw mode draws the exact binary marching-tetrahedra surface. Conditioned mode places its same crossings on a piecewise-linear implicit field with a shared positive weight at each lattice node. The same coordinate transformation therefore applies to both sides of each material interface, including junctions across worker chunks. The interface-sharing requirement follows the discrete isocontouring literature. Here the existing triangles and source sample identities also survive the transformation. [VTK Surface Nets](https://vtk.org/doc/nightly/html/classvtkSurfaceNets3D.html)

The field uses local physical Gaussian coverage with a curvature correction. Short opposing-material runs retain source support at narrow creases. Weights around original vessel and membrane labels preserve their source boundary positions. Every crossing stays on its original source edge within half the smallest voxel altitude and 1 mm. Display normals combine the geometry normal with a local gradient of the current material indicator. The owner field stays fixed across a recorded cut or move, and the current masks determine which triangles exist. An ownership grid above the 32 MiB worker allowance restores source geometry for all its layers and reports the fallback. Picking, measurements and planning use the source representations. [3D Slicer segmentation representations](https://slicer.readthedocs.io/en/latest/user_guide/modules/segmentations.html)

On the generated folded-tissue control, mean normal error was 25.12° raw, 7.11° with the previous sinc filter and 6.47° with the shared field. The corresponding mean positional errors on the specified curved cap were 0.202, 0.069 and 0.107 mm. The shared field retained coincident positions at the 1,377 sampled material-interface crossings. These are analytic display-control measurements. Run `scripts/verify_curved_render_geometry.py` for the separate surface, groove and branch metrics.

Normal and mesh preparation stays in the worker. Smooth display vertices are an approximation of the voxel boundary: original images, annotation buffers, affines, slice overlays and native-cell measurements remain unchanged. Cursor raycasting always uses the original isosurface, even in smooth mode. Modeled-removal replay also retains its exact surfaces. Fully opaque anatomy writes depth so rear triangles cannot paint over its front; translucent layers retain their opacity controls. Coarse acquisition/segmentation steps can remain under the subvoxel displacement limit; smoothing adds no anatomical detail.

For an unedited Anatomy brain estimate on the same acquired CT or structural
MR grid, display conditioning can make a second pass of up to 0.4 mm per
vertex. It fixes crop-edge vertices, checks original signal contrast and label
support, retains the triangle indices, and rejects new self-intersections and
reversed faces. Prepared publisher surfaces and Rehearse ownership fields use
their existing cues and geometry.

An ordinary local native-wall rehearsal can use acquired CT or structural MR
signal to shade its brain estimate in the illustrative microscope. A
same-acquisition crop uses its original physical frame. A separate vascular
acquisition uses the reference signal sampled into the native wall lattice
under the saved review for that exact crop. Both paths require full sampled
brain coverage and the accepted wall binding. The albedo window uses the 15th
and 90th percentiles of the brain-mask samples. Trilinear sampling interpolates
only the windowed acquired signal. Gray end faces use those same samples and
identify where the model ends at the source volume boundary. Source-colour
mode retains the label palette and saved vessel colours.

Conditioned edges can round the free brain display surface on qualifying
native-wall grids. The worker pins the crop, protected tissue interfaces and
the vicinity of accepted edits. The candidate keeps the accepted triangle
indices and uses a physical displacement bound of at most 0.4 mm from the raw
source surface. Reversed faces or new intersections restore the existing
surface. **Source edges** displays the original indexed extraction. Linked
slices, physical tool contact, and the source-indexed vessel wall retain their
existing geometry.

A local wall prepared with the centerline-tube geometry sends the tube mesh through the same `vesselSurface` arrays (index-space positions, field-gradient normals, one source cell per vertex) and adds `vesselTags`, a float32 volume on the case grid with values in [0, 1] from the same stored model. Hydration rejects tags of another shape or outside [0, 1]. It also sends `vesselClasses`, one byte per wall vertex (1 vein, 0 artery or unclassified) from the stored model's edge classes. The operative wall of such a vessel uses the wet finish in `surgicalFieldOptics.ts` (a broad soft clear-coat band over a faint tighter glint) and one tube colour for every class: the volume-lighting vessel albedo `#c4553a` (the rooted display's `#aa352b` lifted). An edited tube wall carries its own per-vertex classes in its edit packet; classes that do not match a wall's vertices are not applied (artery colour). A user layer colour still wins. Displayed tube normals are smoothed on the mesh (`smoothTubeNormals`: 20 passes, neighbours averaged only within 30 degrees, so cut caps and junction creases stay sharp) so the highlight runs along the vessel; positions, the collision wall and the stored model are unchanged. Also, **Volume lighting** tags the vessel from `vesselTags` (the `'probability'` tag source) instead of its binary mask. Tube walls carry no score lighting.

An already-modeled vessel keeps its score-derived lighting and the gray source-volume boundary markers when the viewer starts or rebuilds. The local matched anatomy and microscope record checks the indexed position, triangle, and owner binding when the case supplies that binding.

## Operative rehearsal on a host head

To iterate on how a recorded state is drawn without replaying it, use a frozen recorded state and the
hidden studio ([renderer contracts › Frozen recorded states](../README.md#frozen-recorded-states-for-visual-development)).
Those stills show renderer changes only; engine changes need a replay-verified open. In a frozen state
only, the renderer is reachable from the page as `globalThis.rlFrozenRenderer`, so a studio `eval` can
inspect the scene graph (for example, hide the cavity and field materials to measure which pixels they
cover). Ordinary sessions never expose it.

A rehearsal scene built on a prepared head study (`hostRehearsalV1`) uses the
same operative renderer as the generated phantoms. Its layer kinds add
`extracranial` (declared as `tissue`: muscle, fat and fascia between scalp and
bone) and `tract` (a published bundle, drawn as the white matter it belongs to
in the illustrative material and in its own colour with source labels). The
field readout names what each layer is from its declared provenance, for
example **Estimated anatomy · assumed dura · generated tumour**; the
inventory leads each row with the same provenance and review status. An
acquired image with an inserted lesion signal is labelled **acquired image ·
generated tumour signal**.

In the illustrative material, a tissue face that meets free space in the
undeformed head takes its covering layer's colour: soft tissue or bone under
exterior air reads as skin where the scalp estimate has gaps, and white matter
under CSF, dura or a surface vessel reads as cortex where the cortex estimate
is thin. Faces exposed later by a cut keep their own material. Source labels,
contours, picking and the engine's ownership are unchanged.

**External scalp overview** looks at the opening from outside along the scene's
declared exterior normal, tilted toward the patient's superior side, and fits
the working grid. Brain and lesion walls in the microscope are shaded by the
case scan's intensity (5th to 95th percentile over brain and lesion cells), so
cortex, white matter and tumour read differently wherever a cut exposes them.

A host head is a real reconstruction on a 1 mm grid, so its display surfaces
take one more conditioning step (`hostSurfaceFairing.ts`). After the shared
implicit field, the free surface of each layer (against free space, a vessel
or membrane, or the other group: brain against the head wall) relaxes in 3D
with a bounded Laplacian; every vertex stays within 0.49 mm of its source
vertex. Faces shared by two layers of one group (cortex and white matter,
scalp and galea) keep one position, and where such an interface reaches the
free surface its vertex is lifted by a fixed amount computed from the owner
grid alone, so both layers stay joined. Vessels use a volume-preserving λ|μ
pair. Crop faces stay flat. Free cells walled by brain on four or more faces,
and enclosed free pockets of at most 12 cells, are closed for display only;
the picking surface, contours and the engine's cells keep the source. The
native scalp is the exterior surface (the rectangular intact-face mesh is not
drawn), and subarachnoid space reaching a crop face is not exterior air, so
white matter under it takes the cortex cover. The fairing adds about 1.5 s of
worker time for a 1-million-vertex cortex.

### Source-resolution surfaces

**Native static cuts.** Only an episode with `started.engine === 'native'` and
`material-mask-v1` carries the baseline removal set into the viewer. Keep the
authored exposure for that baseline. New scalp (skin, subcutaneous tissue and
galea), skull (cortical bone and diploe) and dural cuts come from FIELD 6,
including partially cleared cells. Cells outside the pia table use their full
mask at rest. A cleared bit in one tissue cannot open a neighbouring layer.
Python episodes retain the authored seam, flap, kerf and vacancy paths.

[The native head band](nativeHeadBand.ts) uses one signed field per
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
dynamics. [The synthetic check](nativeHeadBand.test.mjs) requires the shared
rim to agree within 0.00001 mm on tilted source sheets.

A head delta that re-cuts an opening on the same sheet updates that sheet's
working index in place. Only triangles whose hiding changed are written and
uploaded, by ranges. An opening that ends restores the original index once no
other opening uses that sheet. Replaced bone and drilled-hole wall materials are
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

A cut keeps the cortical stencil field (`NativeCorticalMotion.retain`). Only
stencils within one cell of a changed cell are re-weighed
(`native-cortical-fresh-field` builds a fresh field). The sliver correction index
survives tile changes. Per-unit hot loops pass the array holding a position, not
its coordinates: `sampleIn`, `correctionIn`, `rayMeetsBox`, `poseVertex` with
scratch arrays, and the wet coat's direct attribute writes. Doubles passed to or
returned from calls that are not inlined are boxed, which allocated gigabytes per
minute. Keep the arithmetic and its order when changing these. The tests compare
results bit for bit (A12).

[Native display installation (A13)](../../../docs/rehearsal-performance.md#install-proportional-to-change-a13-december-20)
uses the far end of the same atlas for the accepted residuals. Its base
moves when the texture grows. The registered UNKNOWN flag depends only on
the mask and the active support. It stays resident through residual changes.

**Ordered native first frame (A14).** Opt in with
`RESECTIONLAB_REFERENCE_PATHS=native-first-surface`. The default stays
on A13 because the synchronous guard can stall a late cut.
The source scene prepares a complete
unit before admission. [The clip](nativeFrontTiles.ts) and the
[interior surface](nativeSampleSurface.ts) read the same signed 4³ samples
per cell. Texture clipping alone would leave a hole without a floor.
The direct path visits the same six tetrahedra in each crossing cube,
deduplicates exact zeros, bisects each supported crease and winds faces
using double-precision rest positions. A cube meeting the pia goes
through the full registered restriction, loop walk and weld. The first
scalp, skull or dura edit can attach [head cuts](nativeHeadBand.ts)
to the existing cortical row base within the same episode and baseline.

The [pose solver](nativeBandPose.ts) runs locally for that unit, including
the coupled edge guard, wet faces, clot blocks and ordered liquid slabs.
The hands, grip, registered surfaces and displacement texture all use
that same snapshot. No contact is predicted and no intermediate frame
is interpolated between ticks. The full geometry of the film and coat
follows the floor from the first draw. Only a small secondary wall
colour contribution can arrive later. The first tissue probe is the
ordinary trilinear sample 0.35 cells into retained tissue. With less
than 99% label support or a nonzero vessel weight both probes are
immediate. Otherwise the [lighting worker](nativeWallLight.worker.ts)
can finish the coverage-weighted one-cell probe. Its result can write
only tint and tissue weights. The current block generation owns those
writes. A pose change reuses the block. A replacement, removal or Reset
invalidates the old address, even on identical coordinates.

For a fixed pose the displacement between the first and refined surfaces
is therefore **zero everywhere**, including triangle interiors. The
[index and vertex checks](nativeRim.test.mjs) compare every position,
index, weight, owner, normal, patch and clip row with the earlier builder
under advancing and receding cuts. The [first-frame test](materialBoundarySurface.test.mjs)
withholds every worker reply. [Head tests](nativeHeadBand.test.mjs)
compare a new opening with a fresh build. [Colour tests](cavityTissue.test.mjs)
check the refined values against the full calculation. For the timings
and paired images see [A14](../../../docs/rehearsal-performance.md#first-drawn-contact-a14-december-20).

The active A14 surface and the ordinary native wall worker both keep
the signed lattice scratch and a per-block [tissue table](cavityTissue.ts)
across revisions. Exact position and normal bits determine a hit.
Unresolved deep probes stay out of the reusable rows. The direct path
sends only uncertain second samples, keeps local recovery input, and
reuses the transfer after copying the returned colours. The guard
indexes corners across blocks but executes every clamp in the original
order. A native episode updates the packed labels from [mask rows](nativeMaskRows.ts).
Each row compares an immutable owner grid plus that unit's complete
overrides. Consumers requesting a mask still see the full private
raster. Only the exact predecessor token permits a short patch, so
skips and seeks compare the complete old and new sets of changed
cells. [Volume tests](../../tests/modeled-volume.test.mjs) also read the
snapshots after eviction. Select `native-temporary-buffers` to compare
the previous storage and union path. The same switch restores three per-unit
allocations that R1 removed: the accepted residual cells and slots, which
now persist across units with a per-unit stamp; the atlas's set of corrected
texels, now a stamped list; and the dirty row span records, now reused.
The atlas reads corrected points through `eachCorrectionAt`, which passes the point vector rather than three
loose doubles. The pia's incremental normals return their moved and renormalised vertices as views of
reused scratch on the native sheet; callers read them before the next update.

For the native sheet each moved vertex already identifies the affected
faces. [Normal admission](incrementalVertexUpdate.ts) shares each
unrounded triangle cross across those vertices within one pose. A
direct-mapped conflict recomputes it. Accumulation order and Float32
rounding stay unchanged. A [wet block](surgicalFieldOptics.ts) keeps
its last displayed corners and gravity vector. Only changed corners
need new decimal seam keys. A moved block or changed gravity needs
new extrema. The cross-block sum is valid while keys, block order and
fills match. Otherwise it replays every contribution in face order,
including stationary neighbours. The pose field indexes present
displacements in 256-cell pages and validates the current key before
each lookup. `native-full-reductions` selects the former computations.
[Normal tests](incrementalVertexUpdate.test.mjs), [wet floor tests](wetFloorBounds.test.mjs)
and [tent tests](nativeRim.test.mjs) compare the arithmetic directly.

The hidden frame trace now includes `native-content-ready` when
the renderer first settles a native unit, and `contentRevision`
for the admitted 3D state at draw. These share the renderer's clock.
The [session budget](../../../scripts/native_session_budget.py) uses
the last strictly earlier ready unit, even when a successor arrives
before the fence. It reports missing evidence and [both unmatched
input classes](../../../tests/test_native_session_budget.py) separately.
The original geometry demand flag and visibility clocks are unchanged.
On the worker-first path a successor is almost always waiting for its wall or pose, so the stricter admission
check left most frames without `contentRevision` (6,276 of 27,042 unproven in R1's session). A frame now also
reports the drawn view's revision when its own band digest, displacement, removal and cut transport are the
ones drawn (`OperativeSourceScene.drawnBandIs`) and no liquid, admission slice, source motion or pial worker of
it is outstanding. The audit then measures whether a ready successor should have been drawn instead.
`native-content-admitted-only` keeps the stricter rule. See the [test](incrementalAdmission.test.mjs).

The [renderer](VolumeRenderer.ts) checks the previous draw's sync
between synchronous admission steps on this path. A timed-out check
leaves the scheduled poll intact. A completed frame cannot start the
next draw halfway through a buffer swap. Select `native-timer-only`
to compare the prior schedule.

Both native paths keep [slice textures](sliceFrameCache.ts) through
3D-only changes. A volume commit, cursor, fusion, layout, framing
or appearance change still invalidates them. The [microscope](microscopeOptics.ts)
can reuse its full-size colour and depth when a stationary scene is
asked for another refresh without any change. Scene revision, view
and projection matrices and both dimensions must agree. The optics
composite always runs. Select `native-full-redraw` to turn off both
reuse rules. See [the pixel checks](../../../docs/rehearsal-performance.md#first-drawn-contact-a14-december-20).

The A13 reference path (`RESECTIONLAB_REFERENCE_PATHS=native-worker-first`)
retains the installation credit through a second worker reply ([NativeBandPose](nativeBandPose.ts)). It keeps
the ordered rest blocks, filters the V5 field and applies the coupled
edge guard. Each corrected rest point carries the foot, bend and length
limit of its last projection. The shader applies that limit at every
copy of the point, including welded patch vertices and wet faces. The
worker also computes the twelve-ring transition onto the registered
sheet. The sheet keeps its indexed normals, including hidden neighbours.
The patch reads source rows and barycentric weights from the atlas.
Ray and inspection requests resolve CPU mirrors on demand, after a
conservative displaced-bounds test where available.

Wall spot and streak inputs fit in 32 vertex uniforms for small ordinary
site lists. With more marks, [NativeFilmBlocks](nativeFilmBlocks.ts)
keeps the stopped sites within reach of each rest block. The reply
includes clot values only for new blocks or changed local sites. More
than 32 active sites, finite run lengths and partial stops retain the
complete indexed CPU evaluation. The coat follows its floor. The pose
worker resolves [liquid levels](nativeLiquidJob.ts) in cell order and
returns the wet face offsets, cells and corner motion for the coat.
An early synchronous read resolves the same snapshot locally.
[Fluid](nativeWorld.test.mjs) and [floor](wetFloorBounds.test.mjs)
tests compare the two paths.

The [probe broad phase](nativeRayBlocks.ts) groups consecutive triangle
runs on the rest sheet. The worker builds bounds once. The renderer
expands them by the maximum measured displacement on each reply and
tests candidates in original order. Accepted surfaces use their own
worker and the interpolation bound. Until bounds arrive, probes retain
the full search. Picking uses the exact posed triangles in either case.
Set `RESECTIONLAB_REFERENCE_PATHS=native-display-cpu,accepted-surface-cpu-pose`
to compare with serial guard, patch, film, coat and accepted motion.
[Guard and weld tests](nativeRim.test.mjs), [film tests](cavityWallFinish.test.mjs)
and [shared texture tests](acceptedSurfaceMotion.test.mjs) exercise these paths.

On the worker-first path a native band gains its head part (`MaterialBandInit.head`) only with the first scalp,
bone or dura edit beyond the baseline. That needs a whole new band. The band it replaces
stays drawn, with its walls, tiles and pial hiding, until the new band's first result
draws. `dropRetiringBand` then removes it in the same task. Dropping it first left the
cavity without its wall, and the pia closed over the cut, for the whole rebuild (about
0.3–0.8 s at the first bone contact). A Reset still keeps or drops the band as before.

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
  proportions, not segmented layers. The dura's cut edge is a 0.6 mm wall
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
  the label boundary lies and is about 0.4 mm wide (`CAVITY_TUMOUR_PROVENANCE`). The wall casts no shadow (a narrow pit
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
  frame's fence is polled. Otherwise frames stay on demand. The frame rate is then the renderer's, not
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
  darker, tumour rim greyish pink, a labelled core paler yellowish grey, a cut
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
  on the [optional drive](../../../docs/local-storage-ledger.md). Bodies of a few drops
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

### Native world: liquid, wounds, bodies and deforming sheets (unit D2)

Only an episode whose `started.engine` is `native` reaches this path: every input is a native row
([stream fields 4, 5 and 8 to 13](../../../docs/episode-stream-contract.md#native-wet-field-fields-p5a)), and a
Python episode draws exactly as before. [nativeWorld.ts](nativeWorld.ts) converts the rows into the records the
renderer already draws; no second liquid renderer, film or finish was added.

**Vessel draws.** [NativeVesselBatches](nativeVesselBatches.ts) combines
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
selects the individual draws. [Focused checks](nativeVesselBatches.test.mjs)
exercise the two frusta, masked paths, shared-depth ties and picking.

**Native cut frames.** The [floor worker](nativeBandPose.ts) skips a rest
box only when it remains outside the wet ledger after expansion by the
largest possible motion, including the actual sliver clamps. The tent
and trilinear weights are nonnegative. The absolute inverse affine
maps the RAS displacement envelope to voxel axes. See the
[bound tests](wetFloorBounds.test.mjs). A mask edit can change the
[tumour rim's signal ownership](acceptedSurfaceMotion.test.mjs) at
fixed displacement addresses. A new cortical mask can reuse the host
[exposure meshes](operativeExposure.test.mjs) when the body, its removed
members, source labels and layer definitions agree. The
[scan carve](scanRemoval.ts) writes just the new span if deleting it
reproduces the previous list exactly. A replacement restores the old
signal first, including cells shared by two lists.

**Liquid.** The episode derives `fluidBodiesV2` (revision 2 with the revision-4 container) from `fluid`,
`fluidSpeciesV1` and the wall rows: each face-connected set of wet cells is one body; a partial cell's container
is its open sub-samples (the complement of the wall row's retained mask), any other wet cell a free voxel. The
level lies along the world's one gravity (`started.nativeWorld.gravityRasUnit`), never the camera or the grid, at
the height whose container volume below it equals the ledger volume (bisection on `containerDrawnVolumeMm3`).
`LevelLiquid` draws it clipped by the drawn cavity wall, so the surface meets the wall the band draws; native
liquid is drawn as levels even where no cortical floor exists for the wet coat. The blood share is the body's blood
over its liquid (Beer-Lambert of the existing optics: clear irrigant and CSF, red with blood). A body whose cells'
own engine surfaces (floor + f (ceil − floor) of their open sub-samples) spread by more than 0.5 mm is not settled;
a small unsettled body is then drawn as a wall film. Without a posture there is no gravity and no level is drawn.
The [tests](nativeWorld.test.mjs) carve a sphere at 0.25 mm samples: under three gravity directions the drawn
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
species accounting stay unchanged. [Native tests](nativeWorld.test.mjs) cover
0, 50 and 100 percent blood and the return to an ordinary episode.

**Wounds and coagulation.** A native wound is drawn by what the engine does with it: the cell holding an open wound
(`woundsV1`, at its current position, carried by the tissue) is a blood inflow cell of its liquid body, and on native
cavity tiles the existing wall films apply: an open wound is an active site at its outflow, and a sealed wound and
every cell with thermal damage Ω ≥ 1 (`coagulationV1`) a stopped site with the bipolar code, which `cavityWallFinish`
draws as the blanched, charred coagulated bed. The scenario wound emitters (a welling sphere and an arterial jet) are a
glyph, not the engine's liquid, and are not drawn for a native episode: its view masks the start view's
`vesselBleedingV1`.

[Released instruments](releasedInstruments.ts) use the hand mesh at the native
assembly's aperture. The body pose is at the centre of mass, so subtract the
rotated local offset before posing the mesh. A tray exchange has no bearing
on the released tool. [Motion and Reset tests](releasedInstruments.test.mjs)
bound per-tick travel by the incoming speed and the gravity contribution.

**Bodies.** A rigid body made from cells starts at identity orientation with its centre at the centroid of its
retained sub-samples, so a rest point x sits at p + R(q)(x − c0). The renderer takes c0 as the equal-weight
centroid of the body's retained sub-samples (wall row masks; full cells elsewhere): exact when the body's labels
share one density (a bone island, a scalp flap), otherwise off by the density contrast. A vertex belongs to the cell
0.25 voxel behind it along its rest normal (`bindingCell`); the scalp, skull and dura sheets, their clipped edges
and the cut walls whose vertices belong to a body's cells move rigidly with its pose, normals rotated with them. The
hole it leaves is the band's, as for any removal. The test poses an island under a tilted affine and a 23° roll: its
vertices land on p + R(q)(x − c0) within float32 (1e-4 mm), the rest stay, and a vanished body restores every vertex.

The head sheets are posed on the CPU for every unit that changes `deformation`, including units where only displacement
changed (R1). The sheet stencil reads present rows through a persistent [cell-to-row page index](nativeWorld.ts)
(`DeformationIndex`, validated against each row's key, so no clearing between units). Scalp and dura membership is
memoised per cell until the labels, the removal ledger or the regions change. Sheets of one tissue share that pose's
support bins, and the prior and current supports are visited without mutating either. The arithmetic, its order and
the Float32 writes are unchanged. `native-head-pose-maps` selects the map lookups and per-sheet bins; the
[R1 test](nativeWorld.test.mjs) compares both bit for bit through changing rows, support and a cloned patch.
A moved vertex's six gradient samples (x ± ½ cell) read only the 3 × 3 × 3 cells from floor(x − ½). They are
gathered once (`gatherNear`) and each sample runs the same corner loop on that block (`atNear`), falling back to
`at` if rounding takes a corner outside it. The unit normal's length uses `hypot3`, V8's own `Math.hypot`
algorithm written out, so the loop no longer boxes three doubles into the builtin for each vertex. It matched
`Math.hypot` exactly on 20 million random and edge triples under Node 22's and Electron 44's V8, and a test keeps
comparing them. `native-math-hypot` calls the builtin. On a 19,881-vertex sheet with every vertex moving, the
pose costs about 1 µs a vertex, dominated by the sampling arithmetic itself. At the 530 s fluid window of R1's
session, 18,767 head vertices moved per unit (18 ms). Posing these sheets in the vertex stage, as the cortex
already is, is the remaining step.

#### Native wet floor bounds and texture ownership

Before probing a tiled floor, `WetFloorBuffer` in [surgicalFieldOptics.ts](surgicalFieldOptics.ts) caches the positive wet-cell bounding box per immutable ledger and grid shape, padded by `max(WET_COAT_REACH) + 0.5 + 16 * Number.EPSILON * max(nx, ny, nz)` when owner normals are `Float32Array` to avoid subnormal drift. Invalid shapes or positive entries keyed by `NaN` disable rejection. Disjoint tiles skip probe-vector building and clear `sampled`. On posed-floor rebuilds with an unchanged native level, grid, contact state, and raw `view.fluid` entries, `SurgicalFieldResources` retains `nativeWet` instead of rebuilding its `THREE.Data3DTexture`.

In [operativeSourceScene.ts](operativeSourceScene.ts), `CavityClip` tracks `ownedTexture` separately from `uCavity` so `setResident` and `set` never dispose a borrowed `fieldWall` texture. During `patchNative` on a borrowed clip, it clones `held.values` and allocates an owned texture instead of mutating wall CPU values or GPU texels. `OperativeSourceScene.dispose` and `dropFieldWall` clear `cavity` before `fw.clip.dispose()`, releasing `VacancyClip`, `fieldWall`, and `customDepthMaterial` without double disposal.

For depth and ray probes, `posedCutWallGeometry` in [cutBoundaryTransport.ts](cutBoundaryTransport.ts) calls `syncNativeTile` in [nativeDisplacement.ts](nativeDisplacement.ts) with `offsetsOnly` and keys its cache on a per-registration and publication `nativeStamp` plus buffer versions so rebinding an atlas with matching local revisions invalidates stale poses without realizing interior normals. `RESECTIONLAB_REFERENCE_PATHS` (`wet-floor-bounds`, `native-wet-texture`, `native-probe-full-wall-pose`) via [preload.cjs](../../electron/preload.cjs) and [referencePaths.ts](referencePaths.ts) restores reference paths. See [wetFloorBounds.test.mjs](wetFloorBounds.test.mjs), [liquidAdmission.test.mjs](liquidAdmission.test.mjs), [incrementalAdmission.test.mjs](incrementalAdmission.test.mjs), [nativeRim.test.mjs](nativeRim.test.mjs), and [preload-surgical-receipt.test.cjs](../../electron/preload-surgical-receipt.test.cjs).

**Native wet film (A2).** When the wet coat requests the tiled native floor, the reader checks
both ledger samples with the same rounded display positions and owner normals before copying
each triangle. The full floor still determines the triangle budget. The filtered result is private
to that wet ledger. Indexed corners within a tile share a read-only vertex for this build.
The same three-decimal position key still joins coincident vertices across tiles. Each incidence
contributes once and in the same order. The [film comparison](materialBoundarySurface.test.mjs) checks the attached cells and
every position, normal and colour against the full floor, including a dry follow-up.

**Native cut admission (A3).** A writer declaring `fenceCutFields` uses
the completed geometry fence as credit for the next cumulative FIELD. The
wall, clipped sheet and motion are installed together. A newer POSE can still
arrive first. The [delivery trace](../../../docs/episode-stream-contract.md#preparation-and-reader-backpressure)
compares each drawn wall with the native wall at that POSE independently of
the outstanding FIELD.

**Superseded native builds (A2).** Preparation starts at admission. A waiting successor does
not compete with the admitted frame for worker time. When a newer request supersedes a held
result, the new delta inherits
the skipped tiles and clip before the held result is released and logged as stale. [Band tests](materialBoundarySurface.test.mjs)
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
morphs, multi-material meshes and cursor picks keep their original paths. See [picking tests](sourcePickingBvh.test.mjs).

**Native visibility evidence (A2).** An episode frame reports the instrument of the actual mounted
mesh even during a descriptor change. It distinguishes a hidden mesh, a tip outside the projected
view and a missing main pass. The fluid revision travels beside the level or film evidence already
collected for the visible field. The [meter tests](../../tests/surgical-episode.test.mjs) require
the matching physical change and a completed frame.

**Native displacement installation (A2).** The episode overlay snapshots the numeric key column once,
before the decoder reuses its buffer. The head reader keeps rows belonging to intact head tissues and
indexes each geometry by four-voxel bins of immutable rest positions. The current support includes the
1.5-voxel halo for the normal stencil and all body cells. Previous support is restored in the same call,
including all vertices on first use of an inherited patch. Only changed attributes need upload and
pending ranges survive hidden frames. No triangles, displacement components or normal samples are removed.
The [registered surface reader](acceptedSurfaceMotion.ts) uses the same keys on native identity rasters,
building the 27-cell guard and residual only for stencils the displayed surfaces query. Native
views reuse unchanged records by identity and check the per-view residual cache before consulting
the removal ledger. A new view always gets a fresh cache when motion inputs change. The raw signal
reader needs only the unknown flag on that path. Raster transfers and attached vessels keep their full
transport rules. [Sheet](nativeWorld.test.mjs) and [registered surface](acceptedSurfaceMotion.test.mjs)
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

**Native heat (V3).** The [thermal finish](sourceCutFace.ts) illustrates the published simulation state.
The model is unvalidated for injury. Colours have no clinical interpretation and cannot establish necrosis.
[Display thresholds](nativeWorld.ts) are the maximum of three ramps, clamped at their endpoints.

- Current temperature in `temperatureV1` from 47 to 70 °C gives strength 0 to 0.5.
- Its dose from 20 to 180 degree-seconds above 37 °C gives 0 to 1 only if the cell has spent time at or above 47 °C.
- `coagulationV1` gives 0 below Ω = 1 and 0.5 to 1 from Ω = 1 to 3.

A cropped two-channel texture interpolates bone and soft tissue separately at rest cell centres, with additional
bone samples 0.65 cell along either face normal to reach the retained material. Bone browns up to
half strength and blackens above it. Soft tissue darkens and loses saturation over its existing finish,
including the coagulated bed. Cells lose the tint when their published rows disappear.
No field means no finish. Python episodes keep the teaching markers only.
[Tests](nativeWorld.test.mjs) check the ramps, placement, separate channels and removal on Reset.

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
[local data drive](../../../docs/local-storage-ledger.md).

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
[local data drive](../../../docs/local-storage-ledger.md).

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
bindings in the [CUSA contact model](../../../docs/cusa-contact-model.md#flat-cusa-tip-and-pia-clipped-material-removal-field-revision-2).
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
the [local data drive](../../../docs/local-storage-ledger.md).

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
[Local data drive](../../../docs/local-storage-ledger.md)

The assumed dura is one continuous sheet (the near inner table within 12 mm
of the bone and dural flap footprints, interior holes closed, outer face
0.1 mm inside the table, 0.6 mm thick, all declared in the asset); its flap is
split by the dura body's footprint outline and folds with the engine's per-cell
transforms like the scalp flap. It is drawn 0.2 mm outward to clear the
cortical vessels on the pia; any gap under 40 mm in perimeter (older assets)
is closed for display. The skin covers the whole head the T1 shows, so the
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

Without the asset, or when it belongs to another case version or grid, the
field readout says **Source surfaces unavailable** with the reason and the
voxel drawing is used.

The settled microscope image falls off darker beyond
1.08 radii of the bone flap outline (to 40% before tone mapping by about two
radii), so scalp and drapes recede and the eye goes to the opening.

The working grid's crop faces are drawn in one neutral section colour. The
planned bone flap outline is marked on the intact skin in violet until the
scalp is incised. **Head axes** above the body guide show R, A and S of the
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
[Evidence archive](../../../docs/local-storage-ledger.md)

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
most recent sampled surface fluid. The host rehearsal uses the displayed state's
`operatorObservationV1` projection. Missing or stale readings remain UNKNOWN.
The expanded field shows the latest observed reading for filming. **Teaching
audit** in the ordinary workspace enables the full simulator accounting and
diagnostic overlays. In the microscope, **Layers** and **Source extent** fold the
layer keys and the source locator into two chips; a picked layer's inspection
stays outside the fold.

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

The [hidden episode verifier](../../../docs/rehearsal-performance.md#hidden-verification) correlates renderer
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
The [field sequence test](materialBoundarySurface.test.mjs) compares the drawn pia, band, wall, patch and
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
halo of each blur pass. The [byte comparison](materialBoundarySurface.test.mjs) includes empty bands,
distant edits, growth and shrinkage. Other laws and head cuts keep their original builds.

For native `nativeCutFront: 1` episodes the [wall record](../../../docs/episode-stream-contract.md#1-material-wall-field-record)
uses the v2 mask layout with a separate uncut quantum. The cortex uses a common positive scale
on every uncut byte and both clamps. The scale cancels in an edge's zero crossing and a
normalised gradient. Scalp, bone and dura use the declared distance in millimetres at every
sample, including fully retained cells beside a cut. Their sheet clips and wall march share the
same field. Rows without a stored distance still have the occupancy fallback. An authored
opening stays with its exposure. When `nativeGapRows: 1` is declared, the
[negative FIELD 6 keys](../../../docs/episode-stream-contract.md#1-material-wall-field-record)
extend the removed label's signed distance through air and other labels.
Within a sheet's labels the physical row wins. Elsewhere the sheet uses the
minimum of its extensions, with +127 outside their support. The native
episode now sends that minimum once per sheet and cell, omitting empty
blocks on the wire. The representative label routes the distance and
never assigns physical ownership. [The cross-stack check](nativeWallCrossStack.mjs)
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
The [curved-sheet tests](nativeRim.test.mjs) bound separation at 0.00001 mm,
cut distance error at 0.025 mm and sheet height error at 0.003 mm for a sphere
and capsule sampled at 0.25 mm. The [sphere](materialBoundarySurface.test.mjs) and
[bore](nativeHeadBand.test.mjs) checks require vertex errors below 0.05 mm on 1 mm grids.

**Native cortical edits.** The [episode decoder](../surgical-episode.ts) keeps the checked keyed
FIELD 6 upserts and drops with their base digest. Only a worker holding that base uses the edits
directly. A different base, recovery or an audit can still read the full canonical rows. A native
cortical worker keeps [two-cell tiles](nativeFrontTiles.ts) in rest coordinates. The low sample owns
each lattice cube. A changed sample invalidates the crossing stencil and its two-node gradient halo.
Companion upserts and drops dirty the same stencil at the decoded target cell.
A legacy ray through the gap stops at the first retained material sample. The existing six-tetrahedron
march, pial clipping, loop weld, tissue weights and cut transport still apply. The
[tile and clip tests](materialBoundarySurface.test.mjs) compare edits with fresh builds across a
seam and an isolated edit, and check the clip through growth and reset.

Each response replaces only its touched wall pieces. Pending updates accumulate by tile and clip cell
until the corresponding view is installed. Only a matching native digest draws. A native
sample prepares the wall before installation, then updates the pial positions and cut
transport in the same turn as the wall. One active sample reaches its own fence. Later
samples coalesce to the newest complete view. See the [FIELD acknowledgement rule](../../../docs/episode-stream-contract.md#preparation-and-reader-backpressure).

**Native cuts crossing layers.** A cut vessel with no pia samples may be
outside the brain. The cortical band checks the side of the registered pia
before drawing a wall there. The physical vessel row is unchanged. In
native cuts the translucent arachnoid sheet does not cast an opaque
shadow through clipped regions. The [paired removal tests](nativeRim.test.mjs)
subdivide faces spanning two cuts to bound the entire wall within 0.125 mm
of the union of the two analytic solids.

**Overlapping native cuts.** A sharp decrease in slope on both sides of a
sample edge can mark the intersection of two cut fronts. For four
unsaturated distances the wall continues the one-sided tangents up to
their intersection, with a bounded correction. The sheet evaluates the
same edges in its tetrahedral interpolant. This preserves the recorded
samples. A saturated stencil retains the linear crossing. At a spacing
of 0.25 mm, the [overlap tests](nativeRim.test.mjs) check both analytic
distances within 0.09 mm on the wall and 0.06 mm on the rim for vertices
within 0.05 mm of equal distance. Subsample detail remains unresolved.

**Native aperture lighting.** The [wall finish](cavityWallFinish.ts) uses
the posed normal toward the viewer's lamp along with the mouth direction.
The depth attenuation is strongest on grazing walls and weaker at a facing
floor. Gloss suppression and the tissue and film channels stay in place.
The [spherical section test](nativeRim.test.mjs) checks a monotone diffuse
response up to the floor centre at fixed tissue class, separately from
the mixed-tissue continuity check.

**Native motion at a cortical opening.** The [cortical sampler](nativeCorticalMotion.ts)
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
shares the old index array. See the [M1 comparison](../../../docs/rehearsal-performance.md#wet-floor-allocations).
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
[delayed-reply test](materialBoundarySurface.test.mjs) checks both cases.
The [loaded sphere](nativeRim.test.mjs) checks a 2.1 mm displacement with
shear, welded edges within 0.00001 mm, positive face orientation, edge
stretch below 1.10 and longest-edge-to-altitude ratio growth below 1.25.

The modeled tumour retains its already
smoothed launch mesh. Colour, shadow and picking clip it in the same rest coordinates as the
interior tissue, which the distance wall supplies. Neither the source label mask nor measurement
ownership changes. Inspection combines the drawn pieces on demand.

The [opening groups](nativeCutRegions.ts) join overlapping stencil boxes, in three dimensions
for cortical tiles and in sheet columns per head tissue. A changed group rebuilds its complete
closed loops, including any touching cuts. Distant clips and welds stay resident. Head clips
query source triangles in eight-cell bins. The [cortical](nativeRim.test.mjs) and
[head](nativeHeadBand.test.mjs) checks compare the held pieces with fresh full builds over
growth and reset. Group discovery still visits all opening keys. A changed cortical opening
reassembles the output arrays of all rim groups. The clip texture grows with padding and copies
its prior extent on growth. A new
transport or shift can require posing held pieces again. The complete FIELD buffer merge and
individual-frame and input timings are covered in the
[December 14 record](../../../docs/rehearsal-performance.md#native-cut-through-the-desktop-december-14).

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
The [shaft regression](nativeRim.test.mjs) bounds silhouette error to half a
sub-sample and checks incremental edits against fresh builds.

Rim and tiles share a trilinear field of signed rest-space distances to pia
sampled at cell centres (8 mm search, saturated at that depth if unavailable).
The native finish interpolates the smoothed class weights without sharpening.
A deeper tissue probe fades in as label coverage falls. The floor receives
the lamp's directional diffuse light, with aperture transmission decreasing
smoothly with depth. Grazing walls receive less fill. The facing floor still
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

Measurements are in the [performance record](../../../docs/rehearsal-performance.md#response-gate-the-cavity-band-kept-local-in-the-renderer-december-11).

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

The stress record and the budget are in the [performance record](../../../docs/rehearsal-performance.md#continuous-cuts-one-outstanding-build).

### Pose and geometry of one tick (A4, December 15)

Presentation rule for a native Sandbox episode: a presented frame never draws a POSE newer than its
geometry. Each POSE carries `geometryRevision` ([contract](../../../docs/episode-stream-contract.md#pose-and-geometry-of-one-tick-a4)).
`VolumeRenderer.acceptPosePacket` installs it at once when the FIELD revision whose geometry is
completely drawn (`settledEpisodeRevision`: the installed view's revision with no material band,
pial row, deferred layer, model stage or source motion of it pending) is at least that revision.
Otherwise the POSE is held, with every later POSE of the loop behind it. At the start of each frame,
`releaseHeldPoses` installs the newest held POSE whose geometry is now drawn, so that one frame
draws both. Until then the tools stay at the older tick with the older geometry. The frame reports
`episodePoseHold` (the held and drawn revisions, and the wait of each released POSE). The session
counts those frames and the waits, and the input meter counts the hold in the latency of the held
tick's inputs. A Python-engine episode sends `geometryRevision` 0 and is never held.

### Ordered native presentation (A6, December 15)

With [native tick units](../../../docs/episode-stream-contract.md#ordered-native-tick-units-a6)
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
can retain all older walls. See [M2](../../../docs/rehearsal-performance.md#ordered-native-stream-storage-m2-december-15).

The ordered native decoder also registers each immutable moved-cell
array once. Effect markers, accepted surfaces and fluid-floor lookups
share its destination index. Replacing the array creates a new index.
Unregistered inputs still get a fresh map. The volume memo follows
the raster inputs of `modeledVolume` (source, episode, scene, physics,
moved, removed, partial progress, cuts, vessels and exposure), so a
pose or deformation alone can reuse the same volume. Keep that dependency
list aligned with the volume key.

Frame evidence visits all current geometries on every frame. The
resource counter tags each WebGL upload by read generation in a weak
map. Views of different attributes still count separately, shared
interleaved storage counts once, and a replaced attribute is read again.

The [M1 hidden native session](../../../docs/rehearsal-performance.md#native-session-memory-m1-december-15)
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
wall tiles, patch and pia to [the inspection worker](cutInspection.worker.ts).
Never transfer a live geometry buffer. The worker reconstructs world
positions and normals and runs the same floor-visibility search as the
synchronous viewer. A new gesture, episode or viewer cancels a pending
camera flight. Any hand input ends an inspection, however it began (R2,
[`inspectionExit.ts`](inspectionExit.ts)). A hand key (`endsInspectionKey`)
ends it at keydown. Every hand goal or release that `EpisodeGoalSender`
posts dispatches `operative-hand-input`, which covers Bring, tray changes,
Let go and Withdraw. The camera returns to the working view, and
`setInstrumentsHidden(false)` draws the instruments on the next frame.
Orbit, wheel and pan keep the inspection. The automatic entry follows only the user's own lift. SandboxControls resets its exit watch while a Bring or a tray change moves the hand (`appLift`), and again when it ends. Each frame of a native episode
writes `data-tool-tips` on the pane: every tool tip's projection and
whether its mesh is drawn. The stream replay's `--inspect-check` uses it
to require the view's return and tool pixels at the tip after a W steer. See the [CPU profiles](../../../docs/rehearsal-performance.md#native-renderer-tasks-and-first-response-a8-december-16)
and [geometry comparison](cutInspection.test.mjs).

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
Other targets and lighting variants can still incur first-use work.

## Estimated envelope inspection

A selected structural proposal uses a separate texture and a lavender dashed contour on the three original MRI planes. It never enters the target compartment list, removed-tissue mask, working brain mask, 3D anatomy, or planning metrics. The display gate requires an estimated, view-only record bound to the exact case version, native dimensions, binary cells, and canonical RAS affine. LPS conversion preserves source voxel indexing. Review-required, accepted, and rejected estimates retain distinct status labels; a free-form description cannot change those labels or permit cortical access. Clearing/changing evidence disposes the previous texture before validation; replay suppresses the contour. Source-coordinate sampling determines the contour's physical alignment without resampling the stored mask.

## Population prior inspection

A selected registered population prior has separate value and atlas-coverage textures on the original MRI planes. The viewer preserves its explicit RAS affine, accepting only the backend's 0.01 mm corner tolerance relative to the native source grid. It does not replace that affine with the source affine. Functional concordance uses trilinear samples only when every contributing corner has coverage; released binary masks use nearest-cell samples. A covered zero is a real atlas value. Missing coverage or incomplete interpolation support produces no value and a neutral hatch. The shared CPU cursor sampler follows the same rules as the GPU shader.

The muted blue-to-sand palette is unitless, from zero to one. Atlas concordance is not an individual patient's functional status, injury risk, or clinical deficit probability. The alignment-review-required label and cursor coverage readout remain visible in the MRI review and expanded layouts. Priors never enter target compartments, brain estimates, removed tissue, route scoring, or 3D anatomy. The host validates saved source and evidence hashes; the viewer separately checks case version, source frame/grid, value semantics, and the view-only flags. Source changes, rejected props, cleared selection, replay, or structural-envelope inspection clear the previous prior texture before any replacement is shown.

CPU and GPU sampling share an explicit display precision convention. Each installed grid gets a cached, per-axis float32 tolerance derived from its inverse affine and maximum absolute physical coordinates over the native cell field. A signature of all 19 shape/affine numbers invalidates the cached budget after replacement or in-place edits; unchanged cursor samples reuse the preparation. The allowance is `16 × 2⁻²⁴ × (1 + |inverse translation| + Σ |inverse coefficient| × maximum |world coordinate|)`, with a floor of `2⁻²⁰` voxel; the resulting tolerance itself is stored as float32. This accounts for coordinate/coefficient quantization and matrix arithmetic. If any axis needs more than 0.001 voxel, the prior is withheld instead of widening the band.

Within this bounded band, functional samples snap to integer source centers; binary samples snap to half-cell boundaries with upward ties. Every positive interpolation weight outside the axis bands still requires atlas coverage, even when the weight product is tiny. Both samplers abstain within the tolerance of an outer half-cell field face and identify this as display precision uncertainty; this deliberately withholds the exact lower face that an ideal half-open field would include. No source cell or affine is changed. This numerical display convention is not anatomical registration accuracy or clinical uncertainty.

## Unexecuted neighboring-tool inspection

`inspectionTool` is a separate `ViewerInspectionTool` prop: the host-validated complete backend report, selected accepted action ID, and expected case, planning, binding and inspection hashes. The host validates the response and user-selected access/tool assumptions; the viewer checks source-grid and canonical RAS affine equality, model/cavity joins, accepted action membership, proposal/attempt/ledger geometry, and the exact bound instrument catalog. The current volume must supply its planning hash for this feature. This is a display integrity gate, not another geometry checker or a clinical certificate. Partial/rejected/STOP records, stale identities, execution or removal claims are withheld. The display snapshot is detached and deeply frozen.

The dedicated blue tool group contains the entire proximal shaft capsule and distal active-tip capsule. Linked MRI uses the same physical capsule endpoints and radii in the existing two-slot shader. Inspector coordinates are already RAS and bypass route/source coordinate conversion, including for LPS source images. The unexecuted-preview label and that selected preview's outside-image uncertainty remain visible; another action's warning is not attached to the selected tool. No cells or tissue-effect meshes are drawn. The host can clear through `onClearInspection`; a local clear also removes the overlay immediately.

A/B selections and their display geometry remain separate and restore when inspection clears. Updates to A/B while inspecting are retained. Invalid replacements dispose the old tool before validation. Case changes reject stale reports. Replay, structural-envelope inspection and prior inspection suppress the tool and notify the host to clear it; leaving those modes does not resurrect the same inspection identity, even in a cloned prop wrapper. Pass a null selection before explicitly selecting that same action again. Selection does not move the camera or linked cursor. The existing fit-instruments control includes the inspection tool when it is displayed. No application wiring or route-selection behavior is changed in this viewer-only slice.

`inspectionTool.test.mjs` exercises source identity, exact RAS/LPS alignment, oblique/mirrored grids, whole-tool endpoints and mesh bounds, immutable snapshots, accepted/rejected/fallback joins, loss of uncertainty, A/B restoration and replay suppression using small analytic fixtures. These checks do not establish GPU appearance, patient access feasibility or independent motion certification.

## Modeled removal display

The host first verifies the independent native replay certificate. `validateReplay` then checks the accepted effect's case version, grid, RAS affine, binary cells, and target/normal/residual cell accounting. It is a display integrity gate, not an independent trajectory checker.

- Original MRI and source annotations remain unchanged.
- Colored replay surfaces show source annotations minus accepted removed cells.
- The mint mesh and MRI overlay show only accepted modeled removal. They do not show accessible volume or partially contacted tissue.
- Candidate approach tools are hidden during replay because their terminal poses do not establish the replayed motion.
- A new replay cancels pending surface work. Failed or cleared replay restores source anatomy; stale worker results cannot replace current geometry.

`coordinates.test.mjs` covers interpolation, orientation, physical bounds, watertight surface geometry, union accounting with overlapping annotations, immutable source data, LPS replay alignment, rejected invalid effects, and zero-removal STOP.

The October 4, 2026 integration check used `outputs/desktop-bridge/native-ucsf0004-v2/candidate.json` and the UCSF-PDGM-0004 source arrays: two accepted strokes, 249 mm³ target plus 17 mm³ normal modeled removal, 41,670 mm³ residual target. Viewer checks agreed exactly. On the local development machine, validation took 79 ms, residual copies 42 ms, and removal mesh generation 39 ms for 8,928,000 source voxels. These are one-run implementation timings, not clinical or throughput benchmarks. The underlying geometric and tissue assumptions remain those declared in the saved replay.

## Unified native workspace

The main application accepts native patient collections and historical cases through the same Open and library flow. Native collections hydrate their original scalar grid, shared categorical label sets and indexed source/display meshes. The anatomy inventory is independent of residency: visibility changes on resident layers do not retransfer source images or rebuild the renderer. Missing layers load serially in the background, with per-layer progress/retry and latest-selection handling. Label packing uses a worker and bounded source-buffer copies. Validated additions update the current renderer atomically; failures retain the admitted view. Native source/revision/preview generations invalidate residency and reject late responses. One scalar GPU texture is shared by source slices and volume rendering. Camera-only frames composite cached source slices; layout or image/overlay changes invalidate the affected cache. A new source or revision invalidates pending loads; one scalar image is retained for reuse during same-scan edits.

The native label worker uses one or two bytes per voxel when the resident labels
fit in R8 or RG8. Every bit mask and categorical value retains its original
membership, including overlaps. Larger inventories use RGBA8. When new resident
layers require more channels, the renderer updates the source slices, volume and
vessel thickness sampling together. Modeled tissue states retain the RGBA8
layout for sparse updates.

The layer texture packs independent binary masks in byte banks and maps categorical regions through shared byte palettes. Four channels retain overlapping groups without allocating a full mask per brain region; the current 38-layer patient collection fits in two channels. The metadata limit is 128 layers; four texture channels bound resident label groups. Invalid groups are reported rather than silently omitted.

Layout, Appearance, Clip and Fit are the primary toolbar controls. Per-scan view state is saved beside the native collection in `workspace-view.json`, separately from anatomy identity. Fragment review is bound to the exact starting mask and snapshot; it highlights user-selected components and requires a correction commit to change anatomy. Quantitative masks and model outputs remain unchanged by rendering, visibility, framing and preview rejection.


## Patient studies and scan-independent structures

Structures and Vessels share one patient RAS reconstruction across the study. Switching linked acquisitions preserves the registered structures, their appearance, the shared cutaway and the patient camera. Each structure uses its full source-grid mesh. The nearest-neighbor overlay on a selected slice covers only that scan’s acquired field.

All presentations use the selected acquisition’s scalar samples and physical spacing for 3D ray marching and linked slices. The shared patient bounds support clipping and framing. The source list records acquisition hashes, native geometry, transform status and exclusions. Scan-specific transfer controls stay with their acquisition when switching sources.

Older saved Structures and Vessels views with shared patient context used a normalized composite signal. When opened, their authored scalar preset, window and transfer points revert to the selected acquisition’s automatic transfer. Density, shadows, appearance and physical cutaways are retained. An older shared view set to show structures only keeps its scalar volume hidden. Scan and independent-review transfer settings keep their original values.

On a native CTA with vessel layers, new Structures and Vessels views start with **Vessel shading → CTA contrast**. Every vessel kind uses one red; arteries, veins and unclassified vessels are not told apart by colour. Lower clearcoat and specular intensity reduce pale highlights in both direct surface and volume-composited views. **Source layer colors** restores the branch palette. Editing a vessel’s label color selects that palette. Linked slices use the layer palette in either mode, and the acquired Scan view keeps its own appearance.

**Appearance → Vessel depth lighting** shades a vessel where a nearby course
passes in front of it. The viewer caches the nearest opaque vessel depth at
the current physical camera and uses it in both the live view and the PNG
export. An acquired CT cut uses an angled key to bring out ridges in the
source signal. The lighting leaves source slices, contours, vessel type,
opacity, picking and geometry intact. The control can be turned off per scan.

The conditioned publisher CTA arteries use an additional bounded pass on the
lighting normals to soften fine highlight banding. The exact publisher view
uses the acquired source geometry and its source normals.

On first open, a native CTA with a compact visible arterial field and bone from the same scan can start at a superior axial cut. The plane clears the measured extent of the original and conditioned arterial meshes. The linked slice cursor remains at the selected source location. **Full head** clears the cut and frames the complete acquisition. A broad or incomplete arterial field, missing bone support, or a real visible lesion above the plane leaves the full field on first open. Saved camera and cutaway settings take precedence.

Source-bound unreviewed rigid transforms are labeled as alignment previews. Missing, stale or incompatible transforms exclude a scan from the patient reconstruction. The scan remains available in its independent frame. Corrections, planning and measurements use their own geometry checks.

In mixed **Vessels** with sourced cortical context and a structural MRI
selected, **Show scan volume with structures** starts at a density of 0.02.
This lets the acquired outline remain visible while reducing overlap with the
displayed vessels. **Appearance** offers manual density and transfer controls.

New multi-scan studies, studies with an identified cortical label, and angiograms with a source-matched artery label start in **Structures**. Other single acquired scans start in **Scan**. A saved study restores its recorded appearance. **Scan** displays the original scalar field with modality-specific transfers for MRI, CT and bright-blood imaging. Linked slice panes display the original scan and its label contours.

**Structures** recognizes a cortical gray-matter label from its declared type or model ontology. With that label, it displays the folded surface and target inside a subdued head outline. The renderer computes the nearest visible wall of the head and cortex separately, using the same physical camera and clipping planes for each group. This avoids building opacity from successive walls of one tissue. Surface shading uses local depth changes over a projected 2 mm neighborhood and samples each cortical layer’s own acquisition at its physical position. Switching linked slices from MRI to CT keeps the cortical MRI samples, contrast window and camera. Large sources use the same reversible display pyramid in either view. An independent source shows its own supported layers. The structures-only toolbar control retains those boundaries with scalar volume rendering disabled. On a CTA or MRA with a source-matched artery label, Structures leaves the brain and skull translucent so vessels remain visible. For a study with only whole-brain and bone envelopes, Structures shows those surfaces. **3D surface** compares the original and conditioned surfaces at the current camera. Display lighting and depth selection operate on the visual mesh. Planning, measurements and collision checks continue to use their source representations.

At an explicit cut, the displayed 3D source-image plane writes its actual depth so scalar tissue behind the section cannot veil the acquired image. Primary, box and oblique clips apply consistently to that plane and its picking. Uncut reference planes retain their translucent appearance; linked 2D image panes remain unclipped.

In **Vessels**, choose **Vessel slab at cursor** in the 3D toolbar to focus on the depth around the linked cursor. Use **Clip** to change the anatomical plane or thickness in millimeters. The slab retains the full transverse field and the linked slices keep their full coverage. Toggle the toolbar button or choose **Exit slab** to restore the prior 3D cut.

Choose **Faint context** to see distant courses from the currently displayed vessel surfaces. This background follows any prior cut and fades with distance from the slab. The foreground stays fully shaded, and 3D picking remains inside the slab. The same presentation is available in the 3D PNG export.

On a native TOF or MRA with a source-bound vascular layer, **Vessels** balances
the automatic full-depth backdrop using the acquired signal. It estimates
brightness along 243 sampled rays in physical millimeters and blends the volume using
a density bounded to 0.008–0.035. The estimate is fixed per selected source
and transfer, so it stays steady while orbiting. **Balance TOF context** in
Appearance restores the preset after a manual density adjustment. Scan,
physical cuts and slabs, isolation, and authored transfers use their stored
volume settings. Choosing Vessels retains the selected source or conditioned
surface.

When Vessels has visible, admitted MR cortex and a primary vascular layer, it
uses the nearest cortical surface for context and samples that surface from
its own structural acquisition. The 3D volume starts disabled. **Show scan
volume with structures** enables the active acquisition at the same camera and
source cursor. Saved views restore their recorded volume and appearance choices.

With one translucent source-bound lesion in mixed MR **Vessels**, **Appearance →
Show vessels through lesion** displays its closest surface with a visible rim.
This reveals more of the vessels in projection while retaining the lesion
geometry, contours and estimated-alignment status. The inspection resets on
leaving the source view. The warning banner keeps a failed forward/reverse
check visible when multiple acquisitions report warnings.

Settled Scan uses ray steps of one source spacing and at most 640 intervals. Lighting uses two scales of cached optical density for softer key-light shadows and ambient occlusion. The cache maps source values to extinction before averaging at roughly 4 mm spacing, capped at 56 cells per axis. It includes source support and the physical gradient weighting used for automatic MRI shells. Preparation runs in short tasks after the first draw, then restarts accumulation for the current acquisition and transfer. Export completes any pending cache before its first sample. Shadow probes honor active clipping planes. Label isolation and explicit CT skull overrides use exact source membership for each probe. The largest cache occupies 1.76 MiB, including the transfer row. Primary ray samples and linked source slices keep their existing resolution. The colored fill approximates scattered light.

Transparent CT context uses a centered optical footprint when a single visible, independent bone mask shares the selected acquisition's display grid. A symmetric six-face filter centered on each voxel reduces bands from the discrete mask. Face offsets are bounded to 1.45 cells and 1 mm along each source axis. The ray interpolates the resulting byte coverage grid and the shadow atlas uses the same grid. Geometry, measurements and linked source panes retain the original mask and acquired samples. Scan, exterior bone, isolated labels, multiple bone contexts and scans with native support keep their existing path. The optical texture needs one byte per displayed voxel and reuses the auxiliary sampler.

In a physical CT cutaway in **Structures** or **Vessels**, the declared skull mask still controls where to style bone. Opacity builds over physical distance from the acquired mineral signal. For a single same-grid skull mask, the cutaway also uses the centered coverage grid to avoid abrupt opacity steps. Its shadow probes sample the retained side directly. Linked slices and the source-image section keep the selected acquired image.

With standard CTA transfer settings and one physical cut, an independent
same-grid skull mask also supports a shallow band of acquired soft-tissue
contrast. The volume samples an additional point 0.75 mm into the retained
side. The resulting gradient weights tissue extinction over the first 6 mm,
with little contribution from uniform signal. Tagged skull context keeps a
separate color response to acquired attenuation. Eye and shadow rays use the
same term. This is a display treatment, with no tissue masks or categories
derived from the cut shading.

The same standard CTA cut keeps a density-scaled contribution from high
acquired attenuation outside the tagged skull fraction. The contribution
ramps from 440 to 850 HU and is capped at 0.32 per mm. This helps dense
source detail remain visible where the estimated skull coverage falls away.
The skull hue still belongs to the tagged fraction. The visible ray and its
scalar shadow probes share the transfer. Custom transfers and uncut views
keep their own settings.

With **Vessel depth lighting** enabled on a qualifying acquired CTA cut, the
volume and the 3D surfaces share the same directional key. Vessels from the
selected scan receive a bounded direct-light shadow from two probes into the
retained CTA and its same-source skull context. Their visible opaque surfaces
also cast soft shadows onto the acquired volume. Four light-space depth
samples soften the shadow, with a 28 mm maximum caster distance and the same
physical clip as the displayed meshes. This affects only direct illumination.
The independent skull mask lets this pass use the packed-label sampler slot
for light-space depth. Opacity, geometry, and linked source slices keep their
existing paths. Samples inside the exact stock
transfer's zero-opacity range can skip compositing when the cut's mineral and
soft-tissue terms are also zero.

With a ready source-bound atlas and no cut, two fixed RAS light directions
integrate acquired optical depth to the edge of the field of view. The atlas
stores the total and separable context contributions so the scalar light
still follows bone opacity or the MR boundary weighting. A single atlas
lookup supplies both directions. Cut and isolated views use the local probes
and clip-aware paths so removed signal cannot cast a shadow into the cut.

When that atlas is ready and the view is uncut, the secondary probes read
it directly. For non-CT scalar views without label isolation, the ray skips
transfer lookups only inside the exact zero-extinction prefix of the active
transfer. It still samples the acquired signal on the original ray schedule.
The shortcut respects the authored transfer and source support, including at
physical cuts. CT and label-isolated views retain their context evaluation.

An acquired CT or CTA can qualify a detached posterior sheet for exclusion
from the scalar context in the full-depth Structures and Vessels views. The
component must separate from the main foreground at −500 HU, have a broad
boundary-spanning shape and clear the same-grid anatomical labels. The
detector leaves connected, dense or ambiguous components visible. Use
**Appearance → Show detached CT signal** to restore the full CT signal in
the same view. Scan, linked slices, cuts, isolated labels and custom transfer
curves use the full acquisition. The eye ray and optical cache share the
same display-only air-filled derivative. The native values and structure
surfaces remain available through their original paths. The derivative is
allocated when first used and capped at 128 MiB in each of CPU and GPU memory.

With shadows enabled, eligible transparent CT views reuse the same optical
atlas for total extinction and the fraction associated with the bone mask.
The renderer applies the visible opacity after interpolation, so changing it
does not rebuild the atlas. The settled view integrates a directional key
over physical distances and averages two short ambient directions. A probe
whose cache footprint crosses a cut uses the acquired signal and exact
context treatment at that retained location. The uncut shader specializes
its secondary probes to the atlas. The visible ray still uses native samples.
Opaque, isolated and multi-mask overrides keep the exact shadow path.

**Export 3D PNG** in the 3D toolbar captures the current anatomy camera, clipping, and layers at a 2048-pixel long edge, bounded by the GPU's attachment limits. Scalar-volume exports average 32 jittered samples per pixel using finer physical ray steps. Surface-only exports use the same full resolution. Guarded image bands keep the additional render attachments below 160 MiB. The displayed 3D pane, source slices and their interactive settings stay at their usual resolution. The export can be cancelled from the same toolbar button, and editing the view cancels a capture in progress.

**Appearance → Volume lighting → Cinematic** path traces the acquired scan and refines the still image at rest; standard stays the default and the 3D PNG export keeps the standard image. Visible vessel layers become soft tags that choose a material inside the acquired lumen. A connected-tree layer whose thin branches the engine redrew as tubes arrives with prepared tags (`tags` on the compartment, `vesselTagBytes` in the viewer), which are used as they are; other layers' masks are smoothed on their own before the two are joined. Lumens take a wet finish: a base specular lobe, a sharper coat lobe and a Fresnel reflection of the studio light, all from the key light's centre or the averaged studio, so they add no sampling noise. Every vessel uses one light vermilion albedo. At rest, lumen normals come from a two-voxel stencil, which shades thin vessels as round tubes; the tracked medium itself is unchanged. A normal found facing away at a silhouette is turned edge on rather than mirrored, and shadow and bounce rays start a little back along the eye ray, so silhouettes carry no dark rim. Translucent mesh layers are composited over each rest sample against that sample's first collision before it joins the running mean. On CT, **Bone** chooses **Solid** (opaque porcelain bone: a soft sheen, diffuse light wrapped past the terminator with a warm tint, a darker and warmer albedo for thin or cancellous bone, shadows from vessels) or **See-through** (a thin shell that keeps its rims and highlights and 30% of its diffuse light, so vessels read through it). **Automatic** uses solid bone at any cut or with an opaque skull display and the shell otherwise, because a solid uncut skull hides the intracranial vessels. Bone albedo is porcelain carrying 20% of the skull layer's colour. The choice is saved as `volumeRendering.cinematicBone` and is display only.

The viewer emits `anatomy-export` upon completion with image dimensions, sample count, CPU submission time, GPU query results where available, fence-poll wall time, readback, PNG encoding and estimated peak export attachment bytes. The attachment estimate covers color, depth and multisample buffers owned by the export. Browser image storage, existing anatomy resources and driver overhead are outside that estimate. `anatomy-frame` reports the live volume dimensions and sample count in `scanQuality`.

**Structures** and **Vessels** leave the active acquisition as the scalar volume and display the selected registered anatomy alongside it. When viewing CTA, the acquired volume supplies fine bone and contrast detail while opaque vascular meshes remain selectable. Live scalar draws settle at a 1024-pixel long edge. New vessel-focused CT views with one bone layer from the same acquisition start with volume shadows enabled. They retain the existing shadow control and saved view settings. In native TOF, subdued context lets unclassified vessel candidates use a separate palette from supplied arteries, veins and sinuses. Conditioned vessel walls have wider, weaker highlights and a camera-depth cue. Acquisition edge closures keep their neutral material and geometry.

In **Anatomy → Combine supplied arteries**, build a display from focused and wider supplied annotations on the same CTA. **Focused branches** displays the original selected layers at the same camera, slice cursor and cut. A fresh CTA opening follows the focused branches when supported skull context is available and at least 90% of both combined mesh vertex sets fit below the physical plane. **Full head** exposes the full field. The display uses the exact positive cells from the two groups. An accepted correction to any input retires its combined view. [Prepare the display from supplied annotations](../../../docs/data-rebuild.md#combined-supplied-cta-arterial-coverage).

To reproduce a matched capture, pass one native `.json` study and the same view recipe to both desktop builds:

```sh
cd desktop
pnpm exec electron electron/capture-vascular-surfaces.cjs \
  --anatomy "$manifest" --views "$recipe" --output "$new_capture" \
  --expected "$baseline/report.json"
```

The hidden harness verifies the reference source, exact layer selection, camera, cursor and clipping before comparing views. Its receipt includes GPU completion, CPU submission, asynchronous GPU time where available, sampled Electron memory and acquisition hashes. Use `--export-view` with a recipe name to exercise the full PNG workflow, or `--width` and `--height` for a compact-window check. [Local comparison index](../../../docs/local-storage-ledger.md).

New native studies choose Pre-op or Post-op. Import rejects a different timepoint before adding source files; the same patient can have separate study files. The portable `.rsworkspace` archive includes the native manifest, referenced original imaging and annotation arrays, and saved view. It omits model runtimes and mesh caches. Open verifies source checksums and unpacks into an editable local working copy; Save updates the opened portable file. Native collection folders remain supported.

**Vessel display → Within brain** intersects the displayed vessel estimate with a filled, aligned brain mask. It does not delete the source, join components, certify vessel identity or change planning masks/volumes. Without an aligned brain mask the UI reports that it is showing the full estimate. Fragment inspection restores the full source, highlights chosen components and retains preview/undo/reject/accept correction behavior. Native context meshes use the existing categorical Surface Nets or validated continuous probability isosurfaces. Windowed-sinc movement is bounded to 0.7 source-cell units and 1 mm of physical displacement. The cell-relative bound accommodates coarser axes without increasing acquired resolution. Native lesion meshes retain the 1.5 minimum-altitude or 1 mm cap and restore any closed component whose final displayed mesh volume differs from its source mesh by more than 1%. Vessel smoothing keeps its radius-dependent cap. The source shape and triangle connectivity are retained separately. The contact and face checks reject newly intersecting nonincident triangles and locally reverse changes that flip or collapse a face. A native context mesh above 4.5 million triangles retains its source shape and reports the audit budget fallback. Mask volumes, intersections and planning clearances use the original analysis geometry. Smoothed native brain and skull use an oblique key and bounded physical depth falloff to make surface shape easier to see. Original surface mode retains its original lighting.

**Attached vessel uncertainty** supports a reviewer-selected local erasure
in editable native TOF studies. The draft and its accepted revision reuse
the original score field, with excluded source positives reflected below the
0.5 contour. Edges without an edited endpoint keep the same native crossing.
The viewer compares both states at the same camera. Conditioned display can
still move nearby vertices within its usual bounds.

Retina slice-cache targets use physical texture dimensions and logical viewport dimensions; multiplying the pixel ratio twice would crop the original slices. The regression test checks this at 2× scale.


## Source quality and validation

Anatomy quality findings are bound to the source snapshot, mask, affine and probability field. Empty masks, 26-connected components, image-edge contact, threshold inconsistency and unreviewed alignment are shown beside native layer details and under Appearance → Anatomy quality. Surface diagnostics identify local backoff and source-restored components. No finding approves anatomy or performs a correction. Existing explicit preview/undo/reject/accept revision tools remain authoritative.

The engine reuses one verified native mask for quality checks, volume, contour extraction and transfer when the displayed layer uses that mask. Large source-only contours use a lossless uncompressed cache with one stored position array. The viewer receives the full indexed contour and acquired grid. Existing compressed source caches load through the same view path.

`scripts/audit_anatomy_display.py` audits local collections, portable studies and saved cases, including symlinked case libraries. Mesh derivatives and checkpointed receipts go under the requested output folder; source file hashes must remain unchanged. `scripts/verify_rendering_rl_parity.py` compares fixed headless RL episode fingerprints, retaining admission rejection for missing targets. `desktop/electron/verify-surface-quality.cjs` uses a hidden window and disposable study copy. It fits the source geometry before each pair, waits for matching GPU completion, checks that source-slice pixels stay identical, and reports renderer timing and peak memory. Provide a fresh local output directory and a native study or portable case. Set `SURFACE_VERIFY_FOCUS=1` for isolated structure captures, `SURFACE_VERIFY_RETAIN_CACHE=1` to retain the disposable mesh cache, and `SURFACE_VERIFY_CACHE_FROM` to repeat a warm-cache run with the retained cache. A report supplied through `SURFACE_VERIFY_EXPECTED` checks matched camera, source slice signal, original mesh and mask hashes, topology and source volumes against the baseline. The figures demonstrate software and display behavior. Anatomical accuracy is unmeasured.


In native **Operative Steps**, **Operative microscope** approaches the saved entry on the registered exterior, then holds the optical field through opening, retraction and aspiration. Drag to orbit, scroll to zoom or press Home to restore the current framing. The scale bar measures the focus plane. **External anatomy** fits the surrounding registered surface. **Inspection cutaway** shows a longitudinal section at the same timeline position. Its optional registered scan context ends at the sampled operative field. The linked route slice marks the original target and the current station.

**Field evidence** offers two geometric aspiration paths. **Overlapping passes** is the default. **Original spiral** replays the earlier path. Switching paths pauses playback at the current timeline position. Model-derived unclassified vessels use the matte plum **Vascular estimate** swatch. Other unclassified labels use **Unclassified vessel label**. Identified artery, vein and sinus classes retain their own materials. A model-derived dural layer is labeled **Dural estimate**, and a proxy-only layer is labeled **Dural proxy**. **Field voxel faces** shows the cells of the sampled display grid, including the full dural label thickness. Click a tissue surface, or focus the canvas and press Enter, to inspect its source and rest-space coordinates.

For an engine recording with a verified approach, **View down approach** frames the opening from the entry side. **Inspect recorded corridor** places a longitudinal display cut through the recorded entry and target. Both use the currently displayed engine state. The whole-head pane and source slice beside it remain intact references. **Inspect result in 3D** opens the cavity and residual from the displayed engine observation. The geometric preview and the engine recording retain separate histories.

The hidden harness records [native install costs](../../../docs/rehearsal-performance.md#native-field-installation-a5-december-15).
`native-pia` counts changed position rows and logical position plus normal
bytes. `native-protect` reports wall vertex count and the equivalent CPU
pose scratch size (40 bytes per vertex) for serial execution. Worker
replies report transferred correction bytes and compute time.
`native-pose-ready` includes delivery and waiting for the reply. `native-tiles` distinguishes an
unchanged band, a tile edit and a rim replacement, with the prior tile
count, changed keys including erasures, rim position bytes and patch size.

To compare renderers on the same units, [replay-unit-stream.cjs](../../electron/replay-unit-stream.cjs)
(harness only) records the first native episode of any hidden Sandbox run
(`record STREAM SECONDS -- PACKAGE OUT --sandbox ...`, every event and frame
as main received it) and replays it into a fresh hidden app on the same
prepared start, with no engine episode (`replay STREAM FROM TO [--cpu-profile]
[--heap] -- PACKAGE OUT --sandbox --stills-plan WAIT.json --size WxH`). A unit
is sent no earlier than its recorded offset and only within the recorded
`unitWindow` of outstanding `episodeAck` credits. The stream is fed as fast as
credits allow before `FROM` and at the recorded times from `FROM` to `TO`.
`replay.json` gives completed frames, 10 s windows, `episode-field` stages
with pose-worker compute time and frame CPU. `--snapshots S1,S2` writes page
heap snapshots when the stream reaches those seconds. `--band-record`, with the
harness's `--record-band`, writes every material band's worker requests as
`band-record.json`, for offline rebuilds of the same walls. `--end-views VIEWS.json`
aims the microscope after the end still, for each `{name, focus, fieldMm, angle, azimuth}`, at
a hand's tip (`focus: "right"`) or an RAS point. It writes `view-NAME.png` with the liquid
bodies, wounds and drawn liquid held at that moment. Optional profiles and the final
field still are written beside it. Launch each renderer or reference path
separately, because the selectors are fixed at launch. See
[R1](../../../docs/rehearsal-performance.md#default-renderer-on-recorded-units-r1-december-21).

The native episode with a registered pia and tiled front binds
`NativeDisplacement` once. Its RGBA32F texture holds the eight filtered V5
corners per occupied voxel, protected sliver offsets, and each registered
vertex's displacement and indexed normal. The patch copies the wall binding
at welded vertices. Both sides evaluate the same trilinear sum. The wall
uses the inverse transpose of its analytic deformation gradient. The sheet
and patch depth materials use the colour pass's lookup. The wall still does
not cast shadows. There is no new wire format or Python-engine shader.

A motion update refreshes the cached tent weights' values and uploads the
changed span of each dirty texture row. If several updates arrive between
draws, the atlas [merges pending spans](nativeRim.test.mjs) so each row
has at most one queued upload. The byte counter counts changes for the
current publication only. Rest bindings, topology, materials
and buffer objects stay resident. CPU sheet and patch mirrors serve the
indexed normal calculation and ray tests. Interior tile mirrors refresh on
demand for picking, inspection and the liquid floor. Their version also
invalidates posed bounds. A cut releases the replaced tiles' slots and
binds the worker's new pieces, including a new opening patch on rim edits.
Only topology growth can resize the texture. The
[install measurements](../../../docs/rehearsal-performance.md#native-field-installation-a5-december-15)
include the remaining CPU guards, liquid surface and other anatomy.

In `NativeFrontTiles`, changed quarter-cell distances select candidate
tiles with the existing gradient halo. In an interior tile the whole
halo is known, including the outside clamp. One scratch array per
builder is enough to evaluate central differences and the ordered
Float32 Sobel sum at each visited corner. Clear validity on each
tile. The pial rim uses the general implementation.
A candidate keeps its current
buffers when both its crossing list and all distances, restrictions and
owners in that list's two-node stencil are unchanged. Only previously
occupied tiles need erasures. A distant opening keeps its weld. Within a
dirty opening group the worker can reuse a triangle walk for an identical
ordered pair of loops, with indices relative to the current rings. It
still samples lighting again. If every drawable row compares equal, the
worker sends no replacement patch. Changed wall buffers move through the
transfer list. The worker keeps the comparison data separately.

Sliver protection keeps the current edge list, per-corner working
vectors and retry list across motion samples. A pass id expires previous
corrections, including when another field uses a retained tile. Integer
buckets narrow the search, with exact rest coordinates deciding equality.
A topology change releases obsolete rows. Native raw signal masks need
only the presence of an eligible displaced owner to distinguish unknown
from known, so those tests do not construct residual vectors. The keyed
decoder allocates exactly the new row count, validating it against the
merged keys. Earlier acknowledged snapshots remain immutable.

A native liquid update keeps one wet-coat mesh and material. Its draw
range covers exactly the wet triangles in the original order. Probes,
seam keys, normals, optical depth and fill weights follow the full-floor
reference. Growing past capacity replaces the buffers. Inactive position
rows repeat the first active point so sorting bounds do not include a
previous pool. Clearing the field releases the allocation.

For the sampled native floor, group corners with a reusable table of
three signed thousandth coordinates. Float32 positions times 1000
are exact in double precision. Match decimal ties and the separate
negative value rounded to zero. Keep the original string keys for
other providers. The table grows with peak wet corners and stores no
geometry or view references. Keep material colors private to each mesh
and parse a shared hex style only once per native appearance pass.

Accepted native motion uses one scratch pool per source owner array.
An opaque token identifies the field whose guarded residuals the pool
currently holds. Sampling a different field, including an older view,
invalidates the lookup. Only immutable source rows feed that calculation.
Depth probe boxes are private to the synchronous native query and can
be refilled after a pose change. See [M2](../../../docs/rehearsal-performance.md#native-renderer-allocations-and-warmed-resets-m2-december-15).

A verified native Reset can retain the idle cortical worker's registered
pia index for the same source owner, sampling and region map. A head band
or outstanding request disqualifies reuse. Drop the display and row bases,
keep sequence numbers increasing, and send the full baseline before any
subsequent native deltas. Other paths still dispose the worker.

During native Sandbox re-entry, the depth ray uses the same conservative
triangle-run bounds on the displayed anatomy while the first cortical
band or model stage builds. Pending meshes never answer the probe. A
native wet-floor read samples only the guarded offsets. The separate
full mirror revision remains due for picking and normal consumers.

For a native cut, the worker can reuse pial face clips of the preceding
rim at the same lattice origin and extent. It invalidates them from the
changed uncut samples, including the crease stencil. A new extent starts
empty. Full-build comparisons cover shifting signed samples, expansion
and contraction. See [the credit and install measurements](../../../docs/rehearsal-performance.md#the-first-cut-and-the-install-credit).

Interior tiles share one builder-local set of owner and sampling arrays.
The two distance arrays belong to the live crossing history until the
same tile finishes its next march. Only then can the builder recycle
the old arrays. Returned meshes and rim lattices keep independent buffers.
See [the frozen tile replay](../../../docs/rehearsal-performance.md#sandbox-solver-and-cut-processing-s13-december-19).

**Native block dependencies (A9, December 18).** The
[Voxblox layer model](https://arxiv.org/pdf/1611.03631#page=2) and
[MeshIntegrator border traversal](https://github.com/ethz-asl/voxblox/blob/master/voxblox/include/voxblox/mesh/mesh_integrator.h#L121-L218)
give each crossing cube to the block containing the low corner. Read
the adjacent samples at the high faces, edges and corner. Here each
interior draw block remains 2³ material cells (8³ fine cubes, 16³
samples with one material cell of padding each way). A change can
also affect the two-sample gradient and crease stencil. The occupancy
and distance comparisons run before remeshing. Empty blocks lose
their crossing storage. The profile already had 223–277 median draws
per frame in the slow windows, so smaller units of work share a draw.

Inside a dirty block, the native walker indexes the six tetrahedra by
their eight signs and evaluates winding on the actual crossings.
Reuse the previous double-precision edge row only when neither endpoint
was affected. Two geometrically growing tables alternate, separate
from the transferred buffers. A connected opening retains its own
edge table in fixed lattice coordinates. Each source face checks its
expanded stencil against the dirty nodes before clipping again.
Changing the opening extent invalidates the local coordinates. The
final weld still needs the complete ordered loops. A replaced draw
with matching attribute lengths inherits its old GL buffers, with
pending updates preserved and only the changed span marked. A size
change allocates a new attribute. Picking and wet-floor caches get
a fresh geometry identity. The displacement texture still poses
retained blocks. [Border and fresh-build checks](nativeRim.test.mjs)
match shared crossings by lattice endpoints and compare position
and normal bytes. See the [A9 measurements](../../../docs/rehearsal-performance.md#changed-native-blocks-and-pose-updates-a9-december-18).

**Native liquid blocks (A9).** One material cell owns its open slab
heights and 2³ mask texels. [EpisodeRun](../surgical-episode-run.ts)
retains the current wet cells, reusing a cell’s heights only for the
same frame, gravity, sampling and retained mask. Solve each connected
body’s level in the original cell and bit order. A level or blood
fraction change updates uniforms. For a native revision-4 pool with
the same mask extent, [LevelLiquid](liquidLevel.ts) changes only the
membership and inflow texels and uploads their enclosing box at the
next draw. A new extent or lower basin creates a new domain.

The [wet floor](surgicalFieldOptics.ts) retains the winning probe of
each wet face per wall geometry, including dependencies on dry cells.
Reprobe on a new block, a changed displayed coordinate or a changed
probe value. Resolve shared seams and the gravity range across blocks
each time, since a neighbour can affect the tint. The coat writes
only changed corners, marking separate position/normal and colour
spans. [Level and mask tests](nativeWorld.test.mjs) compare with a
fresh volume walk and full domain. [Wet floor tests](materialBoundarySurface.test.mjs)
cover replacement, movement, ties and edits outside the block.
For wet-floor probes, a 256-slot scratch table checks the exact
cell id before reusing a fill value within a block. A collision
reads the ledger again. Clear the tags for every reprobed block.

**Native motion subscription (A9).** For an ordered unit with only
pose, pia, deformation or rigid motion, the mounted workspace can
receive the interaction directly. [Admission](../surgical-display-admission.ts)
checks the volume dependencies and displayed hand state. Tool changes,
scalp line guidance, a new episode, a queued unit and any changed
topology or liquid still take the controller path. Requested and
accepted motion are separate refs tied to their React state bases.
The same renderer installs each interaction, returns install credit
and reports the exact view to the display ticket. A panel render
reads the latest accepted view. The anatomy subtree is memoised by
scene regions, evidence, visibility, settings and setters.

**Steady native frames (A10).** The [profile](../../../docs/rehearsal-performance.md#sixteen-milliseconds-of-scripting-per-frame-a10-december-18)
separates pose, free motion and pressure. Source meshes already have
fixed affine transforms. The two fixed scene roots no longer force
all descendants to multiply their matrices on every native draw.
The lamp fit follows the camera, light, opening and cavity bounds.
[Styling](sourceSceneOrder.test.mjs) visits newly appended source pieces
when settings, binding and clipping match. An exposure change still
revisits visibility. Identical [vessel materials](sourceSurfaces.test.mjs)
share one instance per layer, tissue and side for the native episode.
Each path keeps its draw, visibility, source cells and ray target.
Replacing one path leaves the shared material alive. Returning to a
Python scene restores individual materials. A posed wet floor can change independently of
the [level record](liquidAdmission.test.mjs).

[Accepted motion](acceptedSurfaceMotion.ts) compares the active
cell ids exactly after removal and ownership filtering. Repeated
support reuses the eight addresses at each vertex, resolving the
current displacements and rigid guard again. The sheet keeps the
packet row numbers and interpolation weights for its current hidden
faces, comparing ids to a private copy before reuse. The displacement
texture can accept normal rows in any order. Each vertex still sums
its faces in ascending order. The [normal](incrementalVertexUpdate.test.mjs)
and [rest](acceptedSurfaceMotion.test.mjs) tests compare against fresh
computations and include returns to earlier fields.

The depth cue still samples at 140 ms and on the first accepted
off-screen motion. `VolumeRenderer.surfaceAlong` answers the same ray against the same installed scene from
the previous answer (R1): the origin, direction, clip planes and `sceneRevision` must agree, and no source
motion or model stage may be in progress. Every installation, pose, pending admission, clip and camera change
bumps that revision; only the fence poll does not, and it changes no geometry. The readout therefore shows
the value a fresh ray would give at that moment. `native-depth-ray-every-call` recomputes every call
([test](surgicalRenderer.test.mjs)). [Native rays](sourcePickingBvh.ts) use the same
broad phase for the cursor and the tool. A resident sheet marks
the union of affected 96-triangle runs across pose updates using
its existing vertex-to-face adjacency. Hidden faces collapse in
place, so pristine adjacency covers every drawable face. An index
edit, missed version or full replacement invalidates the boxes.
[Probe tests](sourcePickingBvh.test.mjs) compare all ordered hits
against Three, including clipped geometry and multiple poses between
queries. Fence timestamps still come from successful WebGL polls.

**Ordered rim updates (A10).** Each worker lane has its own
[edge and face slots](nativeRimSlots.ts). Unchanged vertices keep
their slot even when an opening splits and its canonical vertex
indices change. A hash chooses a candidate. All 15 words of the
vertex payload must match, including normal, interpolation weights
and pial correspondence. Face identity is the ordered triple of
slot ids. Removed slots are recyclable after that edit. A large
contraction resets the tables. A full request starts a new sequence.

The worker sends the two order vectors and just the changed payloads.
A negative order entry complements its slot id and consumes a new
row. Node and patch indices stay in canonical order. The reader
advances even for an outstanding newer request, expands private slots
into a separate immutable result for display and picking, and falls
back to a full inline request on a sequence error. The inline and
fresh comparison paths need no slot reader.

For a partially changed weld the [strip walk](materialBoundarySurface.ts)
looks up the previous bridge at the same two boundary vertices. Both
next candidates must also match exactly for each reused step. This
pins each end of a span and preserves tie breaking. A forced tail
or globally solved fallback supplies no local choices. The initial
loop pairing and bridge checks still need the candidate region.
[Native rim tests](nativeRim.test.mjs) cover transfers, held results,
shrinkage, deletion, slot reuse and shared block borders.

**Native storage lifetime.** Removing an interior tile retires its
crossing table, stencil, tissue cache and atlas binding. The depth
and exterior lookup tables have a block-count budget including a
halo. A clear returns them to zero. The [displacement
atlas](nativeDisplacement.ts) recycles slots and doubles capacity
when full. After the last cube, patch and override return their
slots it can contract to the original sheet allocation, even if an
empty rim is still bound. Live addresses never move. The wet coat
also grows geometrically, trims its draw and seam buffers below
one-quarter occupancy and releases the coat on a dry ledger.
See the [rim](nativeRim.test.mjs) and [liquid](liquidAdmission.test.mjs)
lifetime checks.

The native cavity clip keeps a set of live FIELD 6 cells. Box growth
repopulates both dense arrays from that support and the incoming
edit. A reset or replacement by an external field drops the set.
[Clip tests](materialBoundarySurface.test.mjs) compare the CPU samples,
half-float texture, picks and lamp clipping. The [picking cache](sourcePickingBvh.ts)
ties mesh bindings to source disposal even when a build would exceed
its budget. See the [lifetime tests](sourcePickingBvh.test.mjs) and
[S14 timings](../../../docs/rehearsal-performance.md#sandbox-contact-and-cut-texture-performance-s14-december-19).
