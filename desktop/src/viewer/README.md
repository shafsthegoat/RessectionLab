# Patient imaging viewer

Repository upkeep follows the [maintenance policy](../../../CONTRIBUTING.md): keep current-use material,
retire obsolete code/docs/artifacts, and archive useful history outside the tracked tree.

## Visual fidelity

Preserve the last visually accepted anatomy in every view. Only the owner's
explicit approval permits a specific reduction. Apply the
[desktop review checklist](../README.md#reviewing-a-visible-change) even
when the change concerns latency, picking, contact or memory.

- Keep smooth silhouettes, continuous shading, fine vessels, tissue
  detail, material boundaries, depth cues and openings. Never replace
  visible anatomy with box faces, stair steps, tiled highlights or seams
  from the simulation grid. Check scalp, bone, dura, flaps, vessels,
  cortex, tumour and cut walls wherever affected.
- Keep the source images, physical samples and removal masks authoritative.
  Preserve real gaps and occlusion. Smoothing must not bridge a cut, hide
  a stop, invent tissue or move the contact model. Test the displayed
  surfaces and ray picks together with the
  [material comparison](../../../docs/rehearsal-performance/36-surface-agreement.md).
- Compare the same views in the hidden app before and after movement,
  cutting and revisiting an opening. For a timing change replay the
  [same recorded units](../../electron/replay-unit-stream.cjs). Inspect
  the actual frames. Correct a regression before accepting the change.

## Rendering contracts

One WebGL2 context shares original MRI and annotation textures across the 3D scene and three linked MRI views. Source arrays use NumPy XYZ C order (Z fastest); texture dimensions reverse this order. Source affine transforms are retained, including oblique spacing. LPS inputs convert once to the RAS display frame. Cursor positions and complete instrument dimensions are millimeters.

The [live operator](../../../docs/desktop-workflow.md) reads the nearest rendered hand triangle through `operative-instrument-probe` and compares it to the surface at the same pixel. `operativeInstrument.test.mjs` checks the ball, clipping and hidden hands. `electron/sandbox-operator.test.cjs` checks contact, jaw end visibility and occlusion in a hidden window.
The [contact marker](../sandbox-contact-visibility.ts) uses this probe at the exact projected witness. A hand triangle more than 1 mm in front obscures the stop. A covering tissue keeps its name when a handpiece is also in front. The mark follows both drawn hands, independent of the anatomy ray used for Bring.

The [Hands overlay](handOverlay.ts) maps the [printed work area](../../../docs/desktop-workflow.md#hands-in-sandbox) with the [frozen desk transform](../desk-mapping.mjs). The corners lie at the calibrated centre's x ± 100 and y ± 75 mm, with desk z = 0. The rectangle never writes depth or participates in picking. Single-pen sessions hide the board, hands and pen markers by default, including during pickup and repositioning. With both pens verified, an [equipped scalpel](../../../docs/desktop-workflow.md#pick-up-and-set-down-instruments) also hides these layers by default, leaving the solid blade and the load ring. **Tools & settings → Show tracking** brings back the hands and markers with only an outline for the board. Opening the tray or editing the plane always restores tracking graphics. The [hand shader](handSkeleton.ts) fades fingers locally around the drawn tips when **Hide hands over tool tips** is enabled. It also dims the hands while a marked scalpel is mounted.

A complete ring marks the measured pen tip in the registered desk frame. On a missed observation, a stationary open arc fades away within 230 ms of the last sighting. Moving the plane, setting the pen down or seeing it on the opposite wrist clears the arc. Missed landmarks expire within the same 230 ms, and the calibrated plane remains for up to 1.2 seconds. These visual cues never supply input or count as fresh tracking. The outer ring follows the engine tip at a constant screen size and disappears when the reported load is unknown. A marked scalpel has one solid blade. For other instruments, the requested pose appears when the tip trails by more than 1 mm and disappears when the gap closes to 0.65 mm or the request ends. [Overlay tests](handOverlay.test.mjs) and [drawing tests](handSkeleton.test.mjs) cover registration, zoom, wrist changes, interruptions and resource disposal.

The [3D instrument tray](handsTray.ts) fits the view and uses the same desk cells for ray picking and pinching. Its instrument meshes and set-down copies have no engine identity. [Tray checks](handsTray.test.mjs) cover placement, hit tests and resource disposal.

The hand card reports the force borne by a [drawn stay](stays.ts) before it is parked. Match an in-hand line to one inserted tool of the same kind and tip position in that frame. A missing match has no reading. Only a zero in the field means no load. The placed tool continues to use its POSE reading. [Geometry checks](stays.test.mjs) and [card checks](../../tests/sandbox-drawn.test.mjs) cover the transition.

The [prepared reach view](ReachOutline.tsx) temporarily takes the 3D pane in an assisted pause. [Projection and picking](reachProjection.ts) use orthographic RAS+ millimetres, with the nearest visible mark picked first. The depth control only hides marks. The linked cursor uses the chosen starting coordinate, without live displacement. Leaving restores the prior cursor on the same case and preserves the microscope camera. See the [test](../../tests/sandbox-reach.test.mjs) and [model scope](../../../docs/rehearsal-performance/37-prepared-reach.md).

On a prepared native field, the [material comparison](../../../docs/rehearsal-performance/36-surface-agreement.md) checks the opaque working view. [Retained coverage](retainedHead.ts) can replace cached guides, including the skin bed, with the engine's fixed and posed samples. It preserves open columns and carries a cell key per visible face. [Tests](retainedHead.test.mjs) cover the reflected leaf, revisiting a cavity, an oblique shaft, display-only lighting and draw ranges.

With the source bed active after scalp reflection, cursor picks, shaft depth and visibility probes include the drawn underside, stationary bed and their two cut edges. A ray reaches the skull through a gap in the triangles. These surfaces give the point on the drawn sheet without inferring a source cell or material identity. [Scalp bed tests](scalpBed.test.mjs) check lifting, clipping at the incision and clearing.

The default 3D focus layout and optional equal-pane image review layout reuse the same renderer, camera, source textures, and linked physical cursor. Each source view can expand and restore within either layout. Controls and pane headers sit outside the rendered image areas; actual image-area bounds drive GPU scissoring, slice aspect ratio, scale bars, and pointer mapping. Hidden panes submit no draw calls. Layout changes do not reset the camera or alter routes, images, masks, or measurements.

The bottom-left **Body orientation guide** is a generic, naturally proportioned mannequin with a mint head and patient-right/left labels. It follows the actual 3D camera rotation (including roll and microscope views), with a fixed screen size independent of pan, zoom or source voxel orientation. Appearance can hide it; the choice persists per scan and old workspaces start enabled. Its two original smooth meshes render in a separate scene through the same WebGL context, after anatomy compositing and inside their own depth/scissor bounds. It participates in no anatomy bounds, fitting, clipping or picking.

When a displayed surgical state supplies valid body/head-to-room rotations, the head stays aligned with the brain and the torso uses `inverse(headRasToRoom) × bodyRasToRoom` about the neck. The caption names the recorded posture and **Down** shows room gravity in head RAS; ⊙ means toward the viewer and ⊗ away. The rigid posture model keeps limbs neutral. Labels and transforms follow the committed tissue display, including previews and replay; missing/invalid transforms return to **Anatomical reference** without inferring a patient setup. The guide does not change the recorded posture or source camera.

From `desktop/`, `pnpm exec electron electron/verify-orientation-guide.cjs --report-dir testcases/outputs/<fresh-run>` checks actual hidden GPU views and pointer pass-through. `ORIENTATION_CASE` selects an existing local `.ressectionlab` or `.rsworkspace`; native archives are copied into the run before opening because header Save updates the opened archive. `ORIENTATION_REOPEN=1` checks a saved hidden guide in a fresh process; `ORIENTATION_RECOVER=1` also exercises graphics recovery. `ORIENTATION_APP_BUNDLE` selects the built app's actual main code, renderer and frozen engine while keeping the verifier hidden.

Source binary annotations produce display surfaces in a worker. The 0.5 isosurface rounds voxel corners; quantitative volumes always come from native voxel cells, never mesh volume. No generic brain surface is substituted for missing patient anatomy. The source-image plane starts visible in 3D and can be toggled; the linked source views remain visible.

## Sections

Open the one file you need; each is a dated or topical part of this record.

| File | Covers |
| --- | --- |
| [01-anatomical-workspace-display](docs/01-anatomical-workspace-display.md) | Anatomical workspace display; Operative rehearsal on a host head |
| [02-source-resolution-surfaces](docs/02-source-resolution-surfaces.md) | Source-resolution surfaces |
| [03-native-world-liquid-wounds-bodies-and-deforming](docs/03-native-world-liquid-wounds-bodies-and-deforming.md) | Native world: liquid, wounds, bodies and deforming sheets (unit D2); Transport at a locally deformed cut; Shared source pial contact |
| [04-material-band-under-pia-clipped-v3-the-lamp-shad](docs/04-material-band-under-pia-clipped-v3-the-lamp-shad.md) | Material band under pia-clipped-v3, the lamp shadow and wall normals (December 11); [Sandbox microscope and material landmarks](docs/04-material-band-under-pia-clipped-v3-the-lamp-shad.md#sandbox-microscope-and-material-landmarks); Response gate: the band build kept local (December 11) |
| [05-one-outstanding-build-under-continuous-cuts](docs/05-one-outstanding-build-under-continuous-cuts.md) | One outstanding build under continuous cuts (December 11); Pose and geometry of one tick (A4, December 15); Ordered native presentation (A6, December 15); Sandbox cut inspection (A8, December 16); Opt-in operative scenarios; Estimated envelope inspection; Population prior inspection |
| [06-unexecuted-neighboring-tool-inspection](docs/06-unexecuted-neighboring-tool-inspection.md) | Unexecuted neighboring-tool inspection; Modeled removal display; Unified native workspace; Patient studies and scan-independent structures |
| [07-source-quality-and-validation](docs/07-source-quality-and-validation.md) | Source quality and validation |
