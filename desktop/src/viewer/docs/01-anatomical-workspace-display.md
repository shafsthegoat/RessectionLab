# Viewer contracts · Anatomical workspace display

Part of [Viewer contracts](../README.md).

## Anatomical workspace display

The **Scan volume** control composites CT or MRI scalar data by GPU ray marching, independently of annotation surfaces. CT bone, CT soft tissue, CTA and sequence-aware MRI presets map the source values to linear color and extinction per millimetre. The primary ray uses linear source interpolation, affine-correct gradients and ray steps, and front-to-back Beer–Lambert compositing. Explicitly styled CT skull context combines the configured color with the underlying HU to retain variation inside the bone. Opaque scene depth stops rays at anatomy and instruments. Depth peeling retains four foreground translucent mesh boundaries at rest, using the mesh materials and clipping. The remaining transparent fragments are composited as a tail at its nearest depth, with approximate ordering inside the tail. Interaction uses that bounded tail alone, and release restores the foreground peels. Colors are tone mapped once at final display.

The same RAS cutaway clips the scalar volume and surfaces, exposing the acquired intensity field at the cut. Camera movement uses coarser ray steps and a smaller framebuffer. Pointer release restores four progressively jittered samples accumulated in linear space. A camera, geometry, appearance, instrument, clipping or layout change invalidates accumulation. Static refinement reuses the mesh/depth passes. The volume framebuffer's long edge is capped at 1024 pixels when settled. During interaction it ranges from 240 to 720 pixels, adjusted from asynchronous GPU completion. Drag and final-quality render targets are cached separately and disposed on case replacement with the volume textures. The shared drawing buffer and linked slices retain their display resolution throughout gestures. Wheel bursts, slice navigation, and appearance changes stay in interaction mode until 150 ms of quiet. A single GPU frame may be in flight, with later input coalesced to its latest state. Scan-volume settings persist per source. Accepted removal carves the displayed scalar volume: a display-only copy of the grid draws removed cells, and operative bodies that have left their bed, at the scan's lowest value, so the cavity is empty instead of hidden. The source texture, linked slices and the engine's counts are unchanged. Passive replay, which removes nothing, still hides the volume. Scan volume and annotation visibility have independent controls.

Camera persistence does not reapply unchanged layer materials. Cursor, visibility and opacity updates independently invalidate their own uniforms. The volume pass visits visible layer indices in original order, preserving overlap compositing and isolation behavior, including opaque and zero-opacity selections. Native visibility loads retain previously admitted layers from the same scan in document order, so hiding one while loading another does not evict its masks and meshes. Scan changes, revisions, corrections and original/preview changes still hydrate their own view.

The host supplies each scan's `ViewerWorkspaceSettings`. Layer color and opacity update existing surfaces and slice uniforms without inference or mask changes. The 3D cutaway clips segmentation meshes and the source plane in RAS millimeters, leaves original slices intact, and excludes clipped or fully transparent surfaces from cursor picking. It has no tissue-removal meaning. Camera position, target and up are emitted after direct interaction; saved cameras suppress late worker-driven fitting. Layout, plane visibility/orientation and contrast are also host-persistable.

For acquired CT and CTA, **Scan** starts with bone visualized from the selected acquisition. **Appearance → Show 3D bone overlay** restores the skull and bone meshes for comparison at the current cut, camera and linked cursor. Other annotation surfaces and linked slice contours remain available in both settings. The preference persists per scan. Workspaces saved before this control retain their previously composed view when opened and pick up the acquired CT default when Scan is selected. Label isolation and structures-only display keep their bone overlays.

An optional `ViewerRegisteredFusion` is admitted only for the displayed reference case with a source-provided or verified registration and an explicit source-to-reference RAS transform. The second original grid is sampled through inverse source affine × inverse registration transform. Equal shapes or plausible appearance never authorize fusion. Outside the second scan's coverage, the primary image remains unchanged. Invalid replacements clear prior fusion before returning an error. This is grayscale source-image blending on MPR and the 3D plane, not volume raycasting or a registration algorithm. Source-provided registration remains labeled as such.

The **Appearance → Smooth surfaces** control starts on and persists per scan. Native meshes and the independent single-mask worker use the versioned Hann-windowed Chebyshev sinc policy in `src/resectionlab/surface_policy.json`. Tumors use 40 iterations / 0.03 passband and the smaller of 1 mm or 1.5 voxel altitudes. Independent-worker vessels use 20 / 0.1, bounded by half a voxel altitude and one quarter of local radius. Worker-generated context uses 20 / 0.1 with a half-altitude bound. Native vessel walls use local foreground depth, limited displacement and local balancing of normal motion to preserve caliber on the source contour. Shallow score crossings on one-sample strands and acquisition boundaries stay fixed. Unsupported or sheared radius estimates use a conservative one-eighth-altitude bound. The [native vessel geometry guide](../../../../docs/native-vascular-geometry.md) describes source evidence, section measurements and the shared research wall.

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
hidden studio ([renderer contracts › Frozen recorded states](../../README.md#frozen-recorded-states-for-visual-development)).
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
