"""Select the original (reference) implementation of optimised engine paths.

Engine-speed work keeps each replaced implementation callable so that a
differential run can prove the optimised path is bit-exact. The environment
variable ``RESECTIONLAB_REFERENCE_PATHS`` holds comma-separated path names
(for example ``fields,occupancy-lookup``); it is read once at import. Callers
must look the function up through this module (``reference_paths.use_reference``)
so that tests can substitute it.

Sandbox stroke query (physics_clearance, units Q1 and Q1b): the native episode answers the query from the running world on the tick thread
(``stroke_query.cpp``, through ``choose_stroke_native``). ``stroke-query`` answers a press in Python on a restored copy of the world
(``choose_stroke``) and then posts an ordinary move, as before the one-tick press, and ``stroke-query-reference`` runs the original ``choose_stroke_reference`` there, which builds every retained
sample of the capsule around the stroke, tests them for each axis, and asks the grid for the stiff samples of every row of every step,
instead of building the cells near each axis tried, reading the cells' constants from the scene's table and gathering the stiff samples once
for a wider capsule. Both answer number for number.

``bring-tissue-at-rest`` reads the pointed surface on the undeformed grid, where a reflected flap still covers what it has uncovered.
For Bring on the pointed surface, ``bring-lean-first`` ranks all permitted ways by lean and withdrawal alone. By default a way that
stays within the contact tolerance of stiff anatomy takes priority over one relying on the broader grid allowance.

Sandbox Bring on any surface (``physics_clearance.choose_surface``): ``bring-soft-yield`` keeps the first version, in which soft material (brain, tumour, scalp)
blocks a way like any other and a pointed place no clear way reaches is refused; the default lets a way press soft material aside and names it (the contact law
stops the tool where the tissue resists), while bone, dura and vessel still refuse.
``bring-soft-cap`` keeps the W1b version of a pointed Bring (the way goes on to the 4 mm stand-off and the hand's cap stops it) instead of ending it at the first touch of the soft
material; a Bring the user did not point never takes a soft way (``press=False``).
With ``bring-first-contact-stop`` a Bring's move ends (``NativeEpisodeRunner.contact_stop``) when the hand's first contact is more than a graze: the tool is deeper than the planner's own 0.7 mm in the tissue as it is now,
or in the grid at rest, or another tool is within the 1 mm margin (the contact family's own report is its skin, 0.0009 N, inside that tolerance, and refused ordinary approaches).
``bring-first-contact-stop`` (off by default) declares the stop to the renderer, ``bring-first-contact-skin`` ends the move on that first report instead, and ``bring-clearance-python`` plans a Bring's
way on the undeformed grid only, without the native way query (``way_query.cpp``) against the tissue as it is now.

Sandbox Bring: ``sandbox-working-sites`` gathers registered sites one anchor at a time
instead of using the native column index. Both paths run the same live clearance query.
``bring-site-order`` sweeps the ways to those sites site by site instead of cheapest first. Both choose the same site and way.

Live-loop paths (surgical_live_loop): ``live-transaction`` runs every quantum as a
full bridge request with fork and step instead of the admitted transaction with
``SurgicalEngine.step_detached`` and deferred metrics; ``live-metadata-chain``
proves scene metadata per action instead of once per quantum and shown state
(``surgical_scene.metadata_checkpoint``).

Episode paths (revision 3): ``episode-scene-proof-per-tick`` keeps the engine's action-local scene proof
for each tick instead of sharing proofs on a trusted writer. ``rest-snapshot-deepcopy`` copies each named
rest model with deepcopy instead of using the engine's exact detached graph copier.
``episode-publication-cold`` leaves pial projection tables and band preparation until first use.
``episode-ledger-digest`` encodes append-only entries again during trusted episode rest checks and commits.
``episode-pial-binding`` selects the pial transport's rest-space owner rows anew for each projection.
``episode-pial-display-rows`` builds the pial band's rows from the complete projection used by contact.
``episode-pial-band-overlay`` merges sparse voxel positions before packing the band.
``episode-wall-owned-rows`` uses the existing mask-wall snapshot comparison instead of owned-row revisions.
``episode-field-coalescing`` sends every changed FIELD sample before the reader acknowledges the prior one.
``episode-coagulation-merge`` uses the generic keyed-row join for native coagulation upserts.
``episode-first-cut-wall`` samples the material wall at its regular interval.
``episode-frame-fence`` makes the episode viewer poll submitted GPU fences on display refresh.
``episode-pose-geometry-hold`` sends native POSE frames without the field revision they depend on (A4), so the viewer
installs every POSE on receipt over whatever geometry it holds.
``episode-goal-replace`` lets the newest goal of a hand replace any goal, sampled or not (surgical_episode_loop).
``episode-dwell-ends-goal`` ends a held CUSA goal on the aspiration dwell partial (surgical_episode_loop).
``episode-copy-fields`` builds native record bodies and concatenates the pose and field before framing.
``episode-retain-mail`` retains the original input sequence history, goal metadata and static views.
``soft-anatomy-blind`` looks for the bone a falling flap may meet in every cell within its travel, also where the scan has none.
Native Sandbox kernel controls are read when the world is built. Use ``soft-cycle-passes``
for separate smoother and reduction passes and the old sparse row partitions,
``pool-locked-dispatch`` for the worker mutex and unconditional wake, and
``cutting-serial-front`` for the original cut sampling, which also works out the rows beyond reach of the tool. Use ``fluid-scalar-pressure`` for the original
ordered sparse pressure sweeps and ``fluid-source-bfs`` for a fresh search per deposit.
``soft-copy-points`` copies NumPy coordinates and results through vectors. ``soft-face-search`` walks
all candidate neighbours of a missing element even when the point lies strictly between faces.
``material-lookup-errors`` requests the row and catches a missing key in optional field lookups.
``bring-repeated-dots`` checks each candidate direction against earlier directions with scalar dot products.
``bring-standing-scan`` visits every tissue region, including ones whose nodal displacements cannot
reach the movement threshold. ``bring-scalar-clip`` calls NumPy for each scalar segment projection.
``contact-repeat-axes`` repeats tool axis calculations and checks every solid in the cell pass.
``soft-single-blocks`` restores the original row partitions and multigrid transfer chunks.
``soft-separate-history`` applies each warm start correction before computing the next dot product.
``soft-serial-follow`` follows the tools in one region at a time. ``soft-serial-gaps`` interpolates contact gaps serially.
``soft-column-solve`` reads Cholesky columns directly in back substitution.
``soft-full-contact-assembly`` (also ``soft-round-rebuild``) reassembles all contact rows and coarse levels each round.
``soft-size-lanes`` assigns regions by element count and keeps each pool fixed until the solve finishes.
``way-cell-samples`` collects each soft sample before testing membership in the swept tool query.
``soft-cover-cells`` scans the complete element box for the following mesh.
``cutting-full-strain-views`` computes and copies strain data for all pieces before filtering by tool loads.
``fluid-separate-product`` uses the original indirect pressure matrix reads.
``grid-search-masks`` uses binary search for pia and always queries the edit and owner maps.
``soft-size-order`` assigns independent regions by element count. ``soft-all-components`` applies each
solver pass to converged components too. ``soft-dense-projection`` multiplies all trilinear weights.
``soft-search-elements`` keeps the batch hint alone. ``soft-repeat-ranges`` also disables the hint and
searches for the pieces at every sample. ``soft-reproject-fields`` reconstructs pial and displacement
rows even when their inputs match the last publication. ``publication-copy-rows`` merges every keyed
update in row order, including disjoint erasures and updates to an identical set of keys.
``grid-scan-samples`` (also ``contact-scan-samples``) decodes the cell for every retained sample in contact, grip, attachment and impact. ``cutting-serial-gather`` visits cutting samples on
the caller. ``cutting-full-box`` sweeps the full heat box and checks wet neighbours at each cell.
``attach-hash-window`` builds the local support window with a set. ``attach-repeat-faces`` repeats
the support and parted-face lookups on the global walk.
``fluid-node-lookups`` uses the original node map and binary searches for heads. ``fluid-rescan-faces`` recomputes wet face
counts. ``fluid-separate-residual`` allocates the alternate pressure start and scans residuals serially.
``fluid-map-cells`` uses the sparse index and recomputes the mixture on each substep. ``fluid-eager-solids``
draws moving solids into the fluid grid even when the field is dry.
``contact-fixed-scan`` restores the original pose-specific contact scan and cached material masks.
``runner-three-workers``, ``runner-four-workers`` and ``runner-five-workers`` give paced Sandbox episodes that many
solve workers, not six, on Apple Silicon machines with at least six performance cores. Unpaced worlds and explicit replay sizes are unchanged.
``native-dwell-waits`` keeps a native ``move`` or ``steer`` waiting one tick behind an open-ended ``apply`` no tick sampled.
``native-tick-on-schedule`` starts no native tick before it is due, also for a fresh input to an idle engine.
``native-input-immediate`` admits all pending goals before the next native tick even when overdue and rebases on resume.
``bring-capsules-only`` sweeps a Bring's way without the flat tube, the handle and, to a registered site, the anatomy (``physics_clearance``, ``way_query.cpp``).
``soft-direct-neighbours`` checks every static neighbour for each contact sample
and repeats the generic embedding search. The default reuses cell eligibility
only within the current region task and checks each sample against its piece.
``soft-scalar-neck-faces`` enumerates each retained sample on a cut plane or shared face.
On two-cell elements the default counts the same samples in packed plane
masks. One- and four-cell elements always use the scalar loops.
``soft-repeat-rank-bases`` copies the unpenalised blocks again at every pressure round.
The default keeps each touched piece's rank-free blocks until the next full
assembly. Each round restores those blocks and scatters active rows in order.
``soft-rescan-peel`` scans material and support faces again after each bond release.
The default filters the remaining bonds in place only for a previously valid,
uncoupled region with unchanged cover and grid revision. Both refresh node terms.
``soft-rebuild-necks`` drops the geometry of oblique cuts at every cover install.
The default retains that geometry until a nearby edit or journal overflow.
Both paths rebuild the set of cut elements at installation and use current strains.
Earlier controls include ``soft-scalar-kernels``,
``soft-search-single-piece``, ``pool-per-task-completion``, ``pool-yield``, ``contact-copy-samples``,
``cutting-per-row-puncture``, ``cutting-scan-heat`` and ``fluid-damage-lookup`` for the previous paths.
F7 (``fluid-wounds-awake``, ``fluid-no-hold``, ``fluid-cold-start``): any unsealed wound keeps the fluid field awake; the pool is never
carried (``fluidSteadyRevision`` 0); the pressure solve starts without the carried conduit set (``fluidSolveRevision`` 0).
``cutting-stream-heat`` uses the ordered stream merge for compact and sparse thermal fields.
``cutting-map-rows`` walks the ordered heat map at every compact diffusion pass. The direct lookup
table retains references to the same map rows until the next box fit or archive restore.
``cutting-refit-deposits`` refits the entire warm inventory on any new wall deposit
and computes the dry cooling factor separately at each cell.
``soft-publication-map`` rebuilds ordered per-row trees for native pial and deformation publication.
``grasp-rest-search`` looks for the tissue at a grip or a stay's bite in a rest-space ball as wide as the largest displacement.
``attach-materialize-supported`` builds the cell rows after every global attachment flood.
``bridge-full-flood`` continues the candidate neck search after the opposite side is already reachable.
``episode-unit-allocations`` allocates a fresh desktop UNIT buffer for every native frame.
``episode-page-wall`` restores the viewer worker for the Sandbox cavity wall. The engine normally sends it
with each changed unit (``physics/wall.hpp``). The old ``episode-engine-wall`` switch now selects the default.
``native-wall-rebuild`` selects the original native cavity wall builder for section 33 at construction.
``episode-units`` restores the native desktop's separate POSE and fence-paced FIELD lanes.
``episode-single-credit`` disables the opt-in extra credit on the first removal by an input.
``episode-pose-window-only`` reproduces the combined-lane diagnostic that treated the reserved slot as
available to any update. This can suppress independent poses while the ordinary credit is occupied.
``episode-ordered-unit`` keeps the native desktop's poses inside the ordered UNIT, behind its one install credit,
  instead of the independent pose lane (docs/episode-stream-contract.md, poseLaneVersion).
``episode-rows-unbounded`` keeps every tick row of an episode instead of the newest ``ROWS_WINDOW`` and running
aggregates (surgical_episode_loop.TickRows; no id depends on the rows).

Hex8 revision-4 coupling paths: ``membrane-block`` recomputes the arachnoid block
(tangent with its eigen projection, internal force, in-situ support, outward side,
located ties as ``Tie`` objects) and its commit measures every tick instead of
reusing the resident results keyed on their exact inputs (surgical_membranes);
``vessel-block`` does the same for the embedded rods (surgical_embedded_vessels);
``vessel-contacts-all-capsules`` rebuilds and tests the complete capsule list separately for each rod;
``coupling-assemble`` assembles and reports ties with the per-tie Python loops
instead of the array path and the resident assembled matrix
(surgical_mechanics_coupling). ``hex-factor-eager`` hashes the factor key and factors the
coupled preconditioner before the residual check, as before the deferral
(surgical_tissue_mechanics_v4). ``hex-history-rebuild`` rebuilds the patch's node offsets and Prony memory
from the published ``history`` mapping at every ask instead of once per publication (seeded by the
publisher); ``hex-publish-rows`` writes the published ``history`` and displacement rows one ``tolist`` per
row; ``hex-build-inputs`` rebuilds the Hex8 model key on every reader call, even between edits to the
same stamped owned field and patch inputs. ``hex-strain-batch-certificate`` measures every moving element (det and SVD) when the strain
certificate of the whole batch fails instead of certifying element by element (surgical_tissue_mechanics_v4).
``tube-witness-rebuild`` builds the cut transport and the tube witnesses at every ask instead of once per
transport, pose, tool and retained material (surgical_passive_contact). ``tube-cells-batch`` gathers the tube's
candidate cells as Python sets of every covered voxel instead of one array pass restricted to the patch's cells;
``tube-witness-reject`` computes the retained points of the candidate cells even when every cell centre is beyond
the reach of the tube's capsules plus half a cell diagonal and the transport's motion bound;
``tube-compliant-memo`` computes the compliant cells at every ask instead of once per transport, pose, slot pose,
tool and retained material. ``tube-witness-geometry-key`` keys the tube witnesses on the requested pose
and start pose instead of the tube geometry, position, axis and start cylinder they produce (a start through the
pose's own cylinder then reads as no start; the Frazier keeps its start). ``tube-witness-transport`` builds the cut
transport again for equal offsets in another array and drops the witnesses of a transport of the same patch build
with equal corners and motion bound. ``shaft-held-lazy`` asks each hand's held and compliant cells before the
post-deformation shaft recheck of stepping revision 3 instead of at its first shaft contact (surgical_world_clock),
and for a stationary instrument's shaft that touches nothing (surgical_clock).
``hex-background-shift-projection`` deduplicates float64 triplets of background lattice nodes instead of
their packed integer keys (surgical_tissue_mechanics_v3).

Fluid law revision 4 (surgical_fluid_container): ``fluid-container`` answers container queries cell by cell, joins
components by union-find, rebuilds every flood on a container change and runs the Python flood instead of the
resident arrays, flood reuse and native ``priority_flood_container``.
``fluid-container-pia-noop`` repeats the pia lookup for negative entries and routes all scalar extensions
through the batch lookup, including answers already held by the raster table.
``fluid-container-prefill-sparse`` warms the full previous flood's bounding box before a native rebuild.
``fluid-container-pia-adjacency`` reads the free face neighbours of each clipped cell in a separate lookup.

Material field (surgical_removal_field, surgical_material_native): ``material-field-store`` keeps the
original dict and list representation and the dict-backed polytope mirror. ``material-store-kernels``
reads and writes words individually over the owned rows. ``cusa-gather-transport`` maps each point
through the original owner-expanded transport. ``cusa-gather-weight-table`` recomputes the grouped
transport's interpolation weights for every supported sample. ``material-copy-memo`` copies the owner during
reference graph traversal instead of seeding its fork before the native graph copy.

Material lattice of pia-clipped-v3 (surgical_material_boundary, surgical_material_native):
``pial-closest-points`` retains the NumPy closest-point arrays used by the pial row and label builders.
``cusa-unused-tube-gather`` fully builds the starting-pose samples that a moving flat tube discards.
``cusa-discarded-gather-table-only`` materializes masks and radii even when the starting-pose query only warms the pia.
``cusa-sweep-endpoint-arrays`` builds the sweep's indexed endpoint arrays and the unused aperture projection.
``material-polytope-builder`` builds the polytopes in Python from the decoded word lists instead of the native
builder over the resident typed lattice mirror; ``material-polytope-tick`` gathers them again for every query
instead of once per substep; ``material-polytope-memo`` builds an identical capsule's gather again instead of
reusing the one held for the material token; ``material-polytope-native`` runs the exact contact tests in Python; ``material-polytope-take`` recomputes the
centres and radii of a subset instead of slicing them; ``material-memo-token`` computes the material token at
every read and write of the held gathers instead of once per query.
``material-transport-native`` runs the row-independent lattice map of pia-clipped-v3 (scalar affine, transport
interpolation, split-piece selection and the follow rule of points owned outside the patch) in Python
instead of the native kernel. ``material-journal`` requests a full label-wall rebuild instead of using the
dirty-row journal (surgical_material_boundary).
``material-polytope-resident`` builds every native gather directly instead of answering from the held gathers of
the material lattice and its cube cache; ``material-polytope-fused`` maps, bounds and filters a direct gather in
separate steps instead of the fused native pass. ``material-cube-corner-reuse`` maps every vertex of each cube
individually when refreshing the moved geometry.
``episode-pial-sparse`` publishes the episode stream's pial positions as the view's sparse packet rows instead of
the PialBand's stable rows (surgical_live_loop).
``occupancy-rounded-key`` rebuilds the shifted occupancy owner (surgical_brain_shift.occupancy) whenever the
displacement field differs instead of reusing the keyed owner while its rounded raster pairs, removed cells and
every other key input are unchanged (surgical_engine._keyed_occupancy).
``shifted-material-ids-batch`` resolves every cover cell of a shifted owner's ``material_ids`` in the Python loop
instead of only its overridden, moved and shared cells (surgical_brain_shift.ShiftedOccupancy).
``cut-transport-sorted-cover`` intersects the cut transport's patch with a capsule cover by ``np.intersect1d``
instead of searching the strictly increasing cover (surgical_removal_field._cut_transport).
``cut-transport-reject`` builds the motion-widened capsule cover of every cut-transport query even when no patch
cell centre lies within the reach plus a cell's half diagonal (surgical_removal_field._cut_transport).
``shifted-overlay-soft-replace`` rebuilds the whole shifted overlay when the rounded soft pairs change instead of
resolving only the soft claims again while the operative pairs, the sources at their targets and their bodies are
unchanged (surgical_brain_shift._BodyOverlay.replace_soft_pairs; the full build then reads its operative targets'
sources in a separate pass).
``fluid-container-locations`` locates displaced edited sources of the fluid container with one occupancy pass over
every raster cell (surgical_removal_field.locations) instead of over the cells that can hold them.
Released instrument collision (physics/rigid.cpp): ``rigid-instrument-pairs`` packs anatomical boxes in ordered
sets and scans them all at each advance, retaining the same visit order as the neighbourhood cache.
It also compares every box of a loose tissue piece with every box of the cavity around it and with both tools.
It also measures every pair that a pass could reach in the time left, instead of skipping those that provably cannot
shorten the advance the pair of the last iteration leaves.
``rigid-moving-pairs`` scans all parts of a carried voxel body at every collision pass. The accelerated
path keeps a neighbourhood in that body's frame and tests its members in world coordinates and order.
``rigid-fresh-cavity`` keeps just the current anatomy box for a free piece, packs it with ordered sets
and checks support against every part. The accelerated path reuses the same small cache of exact
queries as a moving shaft, with compact packing and a conservative face bound for the support test.
``rigid-hand-parts`` scans the entire held instrument against each box of a loose piece
on every collision pass. The local-frame search reuses a conservative list for the same tick.
``rigid-every-box`` compares every box of one loose piece with every box of another, and searches a cavity's boxes one by
one. The accelerated path first asks larger boxes around sixteen neighbouring ones, whose face gap is never the longer.
Smooth bone (physics/bone_surface.cpp): ``bone-every-cut`` works the heights near a cell out again at each edit of it;
only its first cut changes them, since a height beside any cut is not given.
Native stiff contact (physics/contact.cpp): ``contact-repeated-cover-cells`` scans all voxels in every
station box before sorting the labelled cells, including those already read by the previous box.
``contact-all-cell-samples`` expands every stiff cell in the cover before testing its samples against
the swept solids, including cells whose nearest sample cannot reach any solid.
``action-axis-boxes`` leaves angled tool pairs whose axis-aligned boxes overlap to the full
capsule predicates. The fast path also tests fixed diagonal axes with a physical guard band.

Replay scope of the engine (surgical_engine.replaying): ``resident-scopes`` keeps the Python actor used before
live scopes qualified for resident execution, with individually available C++ kernels still enabled.
``state-id-memo`` hashes a committed state at every
request instead of keeping the id the step computed; ``step-metrics`` computes metrics for every accepted outcome
of a replay; ``scene-check-scope`` proves the scene metadata at the start and end of every replayed step instead of
once per step.
"""
import os

REFERENCE_PATHS = frozenset(name.strip() for name in os.environ.get('RESECTIONLAB_REFERENCE_PATHS', '').split(',')
                            if name.strip())


def use_reference(name):
    """True when the original implementation of ``name`` is requested."""
    return name in REFERENCE_PATHS
