# Viewer contracts · Source quality and validation

Part of [Viewer contracts](../README.md).

## Source quality and validation

Anatomy quality findings are bound to the source snapshot, mask, affine and probability field. Empty masks, 26-connected components, image-edge contact, threshold inconsistency and unreviewed alignment are shown beside native layer details and under Appearance → Anatomy quality. Surface diagnostics identify local backoff and source-restored components. No finding approves anatomy or performs a correction. Existing explicit preview/undo/reject/accept revision tools remain authoritative.

The engine reuses one verified native mask for quality checks, volume, contour extraction and transfer when the displayed layer uses that mask. Large source-only contours use a lossless uncompressed cache with one stored position array. The viewer receives the full indexed contour and acquired grid. Existing compressed source caches load through the same view path.

`scripts/audit_anatomy_display.py` audits local collections, portable studies and saved cases, including symlinked case libraries. Mesh derivatives and checkpointed receipts go under the requested output folder; source file hashes must remain unchanged. `scripts/verify_rendering_rl_parity.py` compares fixed headless RL episode fingerprints, retaining admission rejection for missing targets. `desktop/electron/verify-surface-quality.cjs` uses a hidden window and disposable study copy. It fits the source geometry before each pair, waits for matching GPU completion, checks that source-slice pixels stay identical, and reports renderer timing and peak memory. Provide a fresh local output directory and a native study or portable case. Set `SURFACE_VERIFY_FOCUS=1` for isolated structure captures, `SURFACE_VERIFY_RETAIN_CACHE=1` to retain the disposable mesh cache, and `SURFACE_VERIFY_CACHE_FROM` to repeat a warm-cache run with the retained cache. A report supplied through `SURFACE_VERIFY_EXPECTED` checks matched camera, source slice signal, original mesh and mask hashes, topology and source volumes against the baseline. The figures demonstrate software and display behavior. Anatomical accuracy is unmeasured.


In native **Operative Steps**, **Operative microscope** approaches the saved entry on the registered exterior, then holds the optical field through opening, retraction and aspiration. Drag to orbit, scroll to zoom or press Home to restore the current framing. The scale bar measures the focus plane. **External anatomy** fits the surrounding registered surface. **Inspection cutaway** shows a longitudinal section at the same timeline position. Its optional registered scan context ends at the sampled operative field. The linked route slice marks the original target and the current station.

**Field evidence** offers two geometric aspiration paths. **Overlapping passes** is the default. **Original spiral** replays the earlier path. Switching paths pauses playback at the current timeline position. Model-derived unclassified vessels use the matte plum **Vascular estimate** swatch. Other unclassified labels use **Unclassified vessel label**. Identified artery, vein and sinus classes retain their own materials. A model-derived dural layer is labeled **Dural estimate**, and a proxy-only layer is labeled **Dural proxy**. **Field voxel faces** shows the cells of the sampled display grid, including the full dural label thickness. Click a tissue surface, or focus the canvas and press Enter, to inspect its source and rest-space coordinates.

For an engine recording with a verified approach, **View down approach** frames the opening from the entry side. **Inspect recorded corridor** places a longitudinal display cut through the recorded entry and target. Both use the currently displayed engine state. The whole-head pane and source slice beside it remain intact references. **Inspect result in 3D** opens the cavity and residual from the displayed engine observation. The geometric preview and the engine recording retain separate histories.

### Prepared surface review

Apply the [visual fidelity rule](../README.md#visual-fidelity) to static,
moving and newly cut anatomy. Match the last visually accepted view at both
desktop sizes, camera, appearance settings and device pixel ratio. Examine
the outline and light on both sides of reflected tissue, thin vessels,
the floor and side of an opening and the first frame after a return.
The [surface tests](../retainedSurface.test.mjs) measure the silhouette
and owner of a drilled opening, check the inner lip and test gaps in
a reflected sheet. Check the oblique tool and rim views after a cut.
Also inspect the occluded view with the lifted bone facing the camera.
A frontal still alone can hide steps on the far side or the underside.
[Host surface tests](../hostSurfaceFairing.test.mjs) check vessel support.
Run the [material comparison](../../../../docs/rehearsal-performance/36-surface-agreement.md#run-the-check)
on a normal build. Review both its app stills and its depth results.

For a diagnostic comparison only, the hidden Electron harness accepts
`RESECTIONLAB_REFERENCE_PATHS=native-cell-faces` with `--automation-hidden`.
This exposes literal faces to identify the contribution of sample coverage.
An interactive launch ignores that switch. A literal-face capture cannot
serve as a visual reference or qualify a release.

The hidden harness records [native install costs](../../../../docs/rehearsal-performance/19-tick-cost-on-the-recorded-sandbox-session.md#native-field-installation-a5-december-15).
`native-pia` counts changed position rows and logical position plus normal
bytes. `native-protect` reports wall vertex count and the equivalent CPU
pose scratch size (40 bytes per vertex) for serial execution. Worker
replies report transferred correction bytes and compute time.
`native-pose-ready` includes delivery and waiting for the reply. `native-tiles` distinguishes an
unchanged band, a tile edit and a rim replacement, with the prior tile
count, changed keys including erasures, rim position bytes and patch size.

### First removal credit

For a live diagnostic set `RESECTIONLAB_NATIVE_REMOVAL_CREDIT=1` with the
usual single install credit. The publisher advertises a maximum of two
ordered units. Only the first observed material loss from a command may
borrow a slot. Both units must be acknowledged before the next exception.
The native world, input and tick rules stay the same. The latency log
marks `firstRemoval` and `extraRemovalCredit` on sampled frames. Keep every
slow or superseded input in the timing report. The default and
`RESECTIONLAB_REFERENCE_PATHS=episode-single-credit` retain the ordinary
policy. An explicit two or three unit window remains a separate test.
Run the credit and retry tests in `tests/test_physics_episode.py` with
`-k credit`. Compare linked motion and material times using
`scripts/native_session_budget.py --clocks`.

### Replaying captured units

To compare renderers on the same units, [replay-unit-stream.cjs](../../../electron/replay-unit-stream.cjs)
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
[R1](../../../../docs/rehearsal-performance/32-steady-pools-and-dry-wounds-f7.md#default-renderer-on-recorded-units-r1-december-21).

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
draws, the atlas [merges pending spans](../nativeRim.test.mjs) so each row
has at most one queued upload. The byte counter counts changes for the
current publication only. Rest bindings, topology, materials
and buffer objects stay resident. CPU sheet and patch mirrors serve the
indexed normal calculation and ray tests. Interior tile mirrors refresh on
demand for picking, inspection and the liquid floor. Their version also
invalidates posed bounds. A cut releases the replaced tiles' slots and
binds the worker's new pieces, including a new opening patch on rim edits.
Only topology growth can resize the texture. The
[install measurements](../../../../docs/rehearsal-performance/19-tick-cost-on-the-recorded-sandbox-session.md#native-field-installation-a5-december-15)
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
be refilled after a pose change. See [M2](../../../../docs/rehearsal-performance/21-native-renderer-allocations-and-warmed-resets-m2.md#native-renderer-allocations-and-warmed-resets-m2-december-15).

A verified native Reset keeps the cortical worker's registered pia index for
the same source owner, sampling and region map, also when a request is still
outstanding: its reply is older than `appliedSeq` and is dropped. A head band
disqualifies reuse. Drop the display and row bases, keep sequence numbers
increasing, and send a full request before any native delta. The wall itself
is not built again. The scene keeps the prepared wall an episode started from
(`preparedBand`) and draws that result after the Reset, so the new episode's
first unit finds the worker free. Building it took 0.5 to 0.65 s, and that unit
waited. `native-reset-rebuild` selects the rebuild. Other paths still dispose the worker.
[Test](../materialBoundarySurface.test.mjs): two Resets in a row, and one with a job in flight.

The registered pia and its displacement followers keep one lookup buffer
on each source geometry between episodes. Rebinding clears all old addresses
and queues a whole-buffer update before any partial writes. When the source
geometry is disposed, Three can still find the inactive attribute and delete
its GL buffer. `native-reset-lookups` selects the earlier fresh allocation.
See the [sheet binding test](../nativeRim.test.mjs).

The worker remembers its depth queries for exterior cells between builds. While a
cut is open that memory has a floor of 128 tiles, so a cut of a few tiles keeps it too
([test](../nativeRim.test.mjs)).

During native Sandbox re-entry, the depth ray uses the same conservative
triangle-run bounds on the displayed anatomy while the first cortical
band or model stage builds. Pending meshes never answer the probe. A
native wet-floor read samples only the guarded offsets. The separate
full mirror revision remains due for picking and normal consumers.

For a native cut, the worker can reuse pial face clips of the preceding
rim at the same lattice origin and extent. It invalidates them from the
changed uncut samples, including the crease stencil. A new extent starts
empty. Full-build comparisons cover shifting signed samples, expansion
and contraction. See [the credit and install measurements](../../../../docs/rehearsal-performance/20-the-first-cut-and-the-install-credit.md#the-first-cut-and-the-install-credit).

Interior tiles share one builder-local set of owner and sampling arrays.
The two distance arrays belong to the live crossing history until the
same tile finishes its next march. Only then can the builder recycle
the old arrays. Returned meshes and rim lattices keep independent buffers.
See [the frozen tile replay](../../../../docs/rehearsal-performance/24-sandbox-mixed-tool-performance-s12.md#sandbox-solver-and-cut-processing-s13-december-19).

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
retained blocks. [Border and fresh-build checks](../nativeRim.test.mjs)
match shared crossings by lattice endpoints and compare position
and normal bytes. See the [A9 measurements](../../../../docs/rehearsal-performance/22-native-renderer-tasks-and-first-response-a8.md#changed-native-blocks-and-pose-updates-a9-december-18).

**Native liquid blocks (A9).** One material cell owns its open slab
heights and 2³ mask texels. [EpisodeRun](../../surgical-episode-run.ts)
retains the current wet cells, reusing a cell’s heights only for the
same frame, gravity, sampling and retained mask. Solve each connected
body’s level in the original cell and bit order. A level or blood
fraction change updates uniforms. For a native revision-4 pool with
the same mask extent, [LevelLiquid](../liquidLevel.ts) changes only the
membership and inflow texels and uploads their enclosing box at the
next draw. A new extent or lower basin creates a new domain, drawn by the
materials of the body it replaces so their shader programs stay linked.

The [wet floor](../surgicalFieldOptics.ts) retains the winning probe of
each wet face per wall geometry, including dependencies on dry cells.
Reprobe on a new block, a changed displayed coordinate or a changed
probe value. Resolve shared seams and the gravity range across blocks
each time, since a neighbour can affect the tint. The coat writes
only changed corners, marking separate position/normal and colour
spans. [Level and mask tests](../nativeWorld.test.mjs) compare with a
fresh volume walk and full domain. [Wet floor tests](../materialBoundarySurface.test.mjs)
cover replacement, movement, ties and edits outside the block.
For wet-floor probes, a 256-slot scratch table checks the exact
cell id before reusing a fill value within a block. A collision
reads the ledger again. Clear the tags for every reprobed block.

**Native motion subscription (A9).** For an ordered unit with only
pose, pia, deformation or rigid motion, the mounted workspace can
receive the interaction directly. [Admission](../../surgical-display-admission.ts)
checks the volume dependencies and displayed hand state. Tool changes,
scalp line guidance, a new episode, a queued unit and any changed
topology or liquid still take the controller path. Requested and
accepted motion are separate refs tied to their React state bases.
The same renderer installs each interaction, returns install credit
and reports the exact view to the display ticket. A panel render
reads the latest accepted view. The anatomy subtree is memoised by
scene regions, evidence, visibility, settings and setters.

**Steady native frames (A10).** The [profile](../../../../docs/rehearsal-performance/23-sixteen-milliseconds-of-scripting-per-frame-a10.md#sixteen-milliseconds-of-scripting-per-frame-a10-december-18)
separates pose, free motion and pressure. Source meshes already have
fixed affine transforms. The two fixed scene roots no longer force
all descendants to multiply their matrices on every native draw.
The lamp fit follows the camera, light, opening and cavity bounds.
[Styling](../sourceSceneOrder.test.mjs) visits newly appended source pieces
when settings, binding and clipping match. An exposure change still
revisits visibility. Identical [vessel materials](../sourceSurfaces.test.mjs)
share one instance per layer, tissue and side for the native episode.
Each path keeps its draw, visibility, source cells and ray target.
Replacing one path leaves the shared material alive. Returning to a
Python scene restores individual materials. A posed wet floor can change independently of
the [level record](../liquidAdmission.test.mjs).

[Accepted motion](../acceptedSurfaceMotion.ts) compares the active
cell ids exactly after removal and ownership filtering. Repeated
support reuses the eight addresses at each vertex, resolving the
current displacements and rigid guard again. The sheet keeps the
packet row numbers and interpolation weights for its current hidden
faces, comparing ids to a private copy before reuse. The displacement
texture can accept normal rows in any order. Each vertex still sums
its faces in ascending order. The [normal](../incrementalVertexUpdate.test.mjs)
and [rest](../acceptedSurfaceMotion.test.mjs) tests compare against fresh
computations and include returns to earlier fields.

In a native Sandbox episode contact and force come from the accepted
pose matched to the drawn hand. The tip marker, distance along the shaft,
occlusion check and bore probe run after the renderer submits its fence.
They require [the same submitted scene](../../../../docs/episode-stream-contract.md#presented-hand-and-depth-evidence-a7).
The 140 ms contact latch applies only to legacy episodes.
`VolumeRenderer.surfaceAlong` answers the same ray against the same installed scene from
the previous answer (R1): the origin, direction, clip planes and `sceneRevision` must agree, and no source
motion or model stage may be in progress. Every installation, pose, pending admission, clip and camera change
bumps that revision; only the fence poll does not, and it changes no geometry. The readout therefore shows
the value a fresh ray would give at that moment. `native-depth-ray-every-call` recomputes every call
([test](../surgicalRenderer.test.mjs)). [Native rays](../sourcePickingBvh.ts) use the same
broad phase for the cursor and the tool. A resident sheet marks
the union of affected 96-triangle runs across pose updates using
its existing vertex-to-face adjacency. Hidden faces collapse in
place, so pristine adjacency covers every drawable face. An index
edit, missed version or full replacement invalidates the boxes.
[Probe tests](../sourcePickingBvh.test.mjs) compare all ordered hits
against Three, including clipped geometry and multiple poses between
queries. Fence timestamps still come from successful WebGL polls.

**Ordered rim updates (A10).** Each worker lane has its own
[edge and face slots](../nativeRimSlots.ts). Unchanged vertices keep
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

For a partially changed weld the [strip walk](../materialBoundarySurface.ts)
looks up the previous bridge at the same two boundary vertices. Both
next candidates must also match exactly for each reused step. This
pins each end of a span and preserves tie breaking. A forced tail
or globally solved fallback supplies no local choices. The initial
loop pairing and bridge checks still need the candidate region.
[Native rim tests](../nativeRim.test.mjs) cover transfers, held results,
shrinkage, deletion, slot reuse and shared block borders.

**Native storage lifetime.** Removing an interior tile retires its
crossing table, stencil, tissue cache and atlas binding. The depth
and exterior lookup tables have a block-count budget including a
halo. A clear returns them to zero. The [displacement
atlas](../nativeDisplacement.ts) recycles slots and doubles capacity
when full. After the last cube, patch and override return their
slots it can contract to the original sheet allocation, even if an
empty rim is still bound. Live addresses never move. The wet coat
also grows geometrically, trims its draw and seam buffers below
one-quarter occupancy and releases the coat on a dry ledger.
See the [rim](../nativeRim.test.mjs) and [liquid](../liquidAdmission.test.mjs)
lifetime checks.

The native cavity clip keeps a set of live FIELD 6 cells. Box growth
repopulates both dense arrays from that support and the incoming
edit. A reset or replacement by an external field drops the set.
[Clip tests](../materialBoundarySurface.test.mjs) compare the CPU samples,
half-float texture, picks and lamp clipping. The [picking cache](../sourcePickingBvh.ts)
ties mesh bindings to source disposal even when a build would exceed
its budget. See the [lifetime tests](../sourcePickingBvh.test.mjs) and
[S14 timings](../../../../docs/rehearsal-performance/25-sandbox-contact-and-cut-texture-performance-s14.md#sandbox-contact-and-cut-texture-performance-s14-december-19).
