# Viewer contracts · Unexecuted neighboring-tool inspection

Part of [Viewer contracts](../README.md).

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

In **Anatomy → Combine supplied arteries**, build a display from focused and wider supplied annotations on the same CTA. **Focused branches** displays the original selected layers at the same camera, slice cursor and cut. A fresh CTA opening follows the focused branches when supported skull context is available and at least 90% of both combined mesh vertex sets fit below the physical plane. **Full head** exposes the full field. The display uses the exact positive cells from the two groups. An accepted correction to any input retires its combined view. [Prepare the display from supplied annotations](../../../../docs/data-rebuild.md#combined-supplied-cta-arterial-coverage).

To reproduce a matched capture, pass one native `.json` study and the same view recipe to both desktop builds:

```sh
cd desktop
pnpm exec electron electron/capture-vascular-surfaces.cjs \
  --anatomy "$manifest" --views "$recipe" --output "$new_capture" \
  --expected "$baseline/report.json"
```

The hidden harness verifies the reference source, exact layer selection, camera, cursor and clipping before comparing views. Its receipt includes GPU completion, CPU submission, asynchronous GPU time where available, sampled Electron memory and acquisition hashes. Use `--export-view` with a recipe name to exercise the full PNG workflow, or `--width` and `--height` for a compact-window check. [Local comparison index](../../../../docs/local-storage-ledger.md).

New native studies choose Pre-op or Post-op. Import rejects a different timepoint before adding source files; the same patient can have separate study files. The portable `.rsworkspace` archive includes the native manifest, referenced original imaging and annotation arrays, and saved view. It omits model runtimes and mesh caches. Open verifies source checksums and unpacks into an editable local working copy; Save updates the opened portable file. Native collection folders remain supported.

**Vessel display → Within brain** intersects the displayed vessel estimate with a filled, aligned brain mask. It does not delete the source, join components, certify vessel identity or change planning masks/volumes. Without an aligned brain mask the UI reports that it is showing the full estimate. Fragment inspection restores the full source, highlights chosen components and retains preview/undo/reject/accept correction behavior. Native context meshes use the existing categorical Surface Nets or validated continuous probability isosurfaces. Windowed-sinc movement is bounded to 0.7 source-cell units and 1 mm of physical displacement. The cell-relative bound accommodates coarser axes without increasing acquired resolution. Native lesion meshes retain the 1.5 minimum-altitude or 1 mm cap and restore any closed component whose final displayed mesh volume differs from its source mesh by more than 1%. Vessel smoothing keeps its radius-dependent cap. The source shape and triangle connectivity are retained separately. The contact and face checks reject newly intersecting nonincident triangles and locally reverse changes that flip or collapse a face. A native context mesh above 4.5 million triangles retains its source shape and reports the audit budget fallback. Mask volumes, intersections and planning clearances use the original analysis geometry. Smoothed native brain and skull use an oblique key and bounded physical depth falloff to make surface shape easier to see. Original surface mode retains its original lighting.

**Attached vessel uncertainty** supports a reviewer-selected local erasure
in editable native TOF studies. The draft and its accepted revision reuse
the original score field, with excluded source positives reflected below the
0.5 contour. Edges without an edited endpoint keep the same native crossing.
The viewer compares both states at the same camera. Conditioned display can
still move nearby vertices within its usual bounds.

Retina slice-cache targets use physical texture dimensions and logical viewport dimensions; multiplying the pixel ratio twice would crop the original slices. The regression test checks this at 2× scale.
