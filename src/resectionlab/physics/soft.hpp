// Soft tissue of the resident world (unit U2): the retained Hex8 law (hex8.hpp) with Prony viscoelastic history on
// sparse active regions, pieces by sub-cell connectivity, and one implicit solve per region per tick.
//
// REGIONS. ``Soft`` holds the scene's regions in order (``SoftSceneInput``), each its own system: its labels, material
// table, element edge h = cellsPerElement source cells and solve. Bodies of very different stiffness (brain and scalp
// or dura) are separate regions and never share a linear system. The scene's first region is the brain.
//
// LATTICE AND ACTIVE SET. Element (a, b, c) of a region covers source cells [a s, a s + s) x ... (s cellsPerElement);
// its global id is (a * Ej + b) * Ek + c over the element lattice E = ceil(shape / s). Node (a, b, c) of the lattice
// sits at voxel (a s - .5, b s - .5, c s - .5). The active set is the sorted global ids of the elements whose centre
// lies in a declared RAS box (centre, half widths) and that hold retained sub-samples of the region's labels. It is
// re-declared between ticks; state carries over by global ids. Automatic regions also cover all posed
// capsules plus two preparation intervals of travel (3 mm at 40 Hz). On overflow keep the nearest element centres, breaking ties by global id.
//
// PIECES. The retained region sub-samples of an element ((4 s)^3 of them, from the material grid) split into
// face-connected components, one element copy (a piece) per component, ordered by anchor (the lowest local sample
// index (x * m + y) * m + z, m = 4 s). Two pieces of face-adjacent elements share the four nodes of their common face
// only when at least one pair of facing sub-samples across that face is retained on both sides (the virtual-node
// rule of revision 4's sub-cell force separation; edge or corner contact never links). A piece's shear modulus is its
// mean full-tissue modulus times its stiffness fraction (revision 4: per axis, extent fraction times the harmonic
// mean of the slab area fractions, minimum over the axes; equal to the volume fraction for a slab, never above it).
// Topology follows the grid's edit journal: only the elements of edited cells are re-split; a new piece takes the
// history of the old piece that held its anchor (edits only clear material, so that parent is unique). Face links,
// supports and display embeddings use stable slots. Dense solver vectors and the archive keep canonical order.
// When links and piece identities survive, the solver keeps its hierarchy topology. Numeric values are always
// reassembled. RESECTIONLAB_REFERENCE_PATHS=soft-full-rebuild at world creation forces full grid resampling,
// canonical renumbering and hierarchy rebuild on material changes. This execution choice is never archived.
//
// STEP. Unknowns per node: displacement u (mm) and velocity v (mm/s). Per tick, with the element rotations lagged
// at u: (M / h^2 + K(R) + S) u' = f_rot + f_mem + f_ext + M / h^2 (u + h v) + M g + S t, solved to the declared
// relative residual by conjugate gradients with a piece-aware multigrid preconditioner (soft_solver.hpp), warm-started
// from the Galerkin projection on u + h v and the last four solutions (kept in the state). Then v = (u' - u) / h, the Prony memories update, the exposure ledger accumulates.
// lawRevision 2 checks the resulting polar rotations and re-solves above a 0.001 chord, with a positive
// geometric tangent on the corrections. The step advances velocity, memory and exposure only once.
// Soft 18: a failed dynamic step consumes its whole interval at the entering deformation with
// velocity arrested, passive relaxation and strain dose, no trial reactions or tear. Coupled
// partners and split intervals roll back together. A failed settle retries one bounded
// gravity load from the entering field and leaves the region awake. Older archives retain their original failure policy.
// Failure revision 4 (S16 item 0, opt-in): as 3, except (a) a settle whose every pass converged but which stopped on no
// progress with a last change of at most FLICKER_MM (1e-4 mm) is rest, as under revision 1; a settle with an unconverged
// pass or one that used all its passes is still rejected; (b) after a whole-step stop the unilateral rows keep the
// reaction of the held field (active where the held field violates them, force = stiffness x penetration) instead of
// none, so a missing reaction does not drive the tool deeper. Revision 4 fails the frozen 120 degree off-plan scalp
// incision (its accepted stalled dura settles change the trajectory). Failure revision 5 (S16) is revision 3 with
// part (b) alone: stalled settles stay rejected. No unconverged step is committed under any revision.
// Failure revision 6 (new worlds) is revision 5 for tissue and stops solving sheets that sit still. A sheet (a region
// with no Prony terms: dura, scalp) has no creep, so (a) it rests once a quiet step moves no node farther than FLICKER_MM
// (1e-4 mm); (b) resting within STILL_MM (1e-3 mm) of the scan it stays at rest while the moving cover adds intact tissue
// or drops tissue; an edit, or an entering cell that was edited, wakes it; (c) in every region a row against fixed anatomy
// whose sign is wrong by at most FLICKER_MM asks for no further contact round: for one tick it may hold or miss at most
// stiffness x FLICKER_MM. Tool rows keep the exact test; (d) twelve contact rounds instead of six may end early.
// Regions with fragments stay as under revision 5, and sheet revision 2 keeps (a) and (b) only.
// Failure 7 is revision 6 in which the moving cover, the region's box and the order of the rows no longer move the
// tissue, and in which exposed dura rests on a brain that gives (every region but the scalp, whose off-plan incisions
// depend on the order of the rows).
// (a) An element that leaves the cover with a node more than 0.03 mm from the scan stays in the solve for two seconds or
//     more. Its stiffness and its creep fade, springs to the scan grow on its nodes and the far-field support grows on
//     the tissue beside it. Dropped at once, tissue up to 1.5 mm from rest went there in one tick. An element that comes
//     in beside displaced tissue takes its part over the same way, backwards, in a quarter second. Away from every tool
//     the field still returns to the scan, not to its sag and its creep.
// (b) Tissue displaced by more than 0.2 mm within 20 mm of a tool that presses or holds stays in the solve: dropped when
//     the other hand left, it changed the load the tool felt.
// (c) The far-field support follows the box's centre over about a second, never farther than the box's corner.
// (d) The elements turn a third of a tick late: about the last tick alone, strongly turned tissue under a still tool
//     swung between two answers, 0.13 mm apart, for ever. The state at rest is the same.
// (e) A material point that carried load last tick starts in contact. A sheet has 24 cheap contact rounds before the ones
//     that are solved to the tolerance: each ends once an iterate disproves its set. The step ends on the same test.
// (f) A row against another soft region's material (exposed dura on the cortex) has the two surfaces' stiffnesses in
//     series, as in sheet revision 2. Before, the brain's rest surface carried the dura as a rigid body would, with the
//     dura's own 70 MPa: a tool on exposed dura could not press it in, and hundreds of rows flipped in every round.
// (g) Tissue with creep resists the rate of its shear with a viscosity of 0.1 s times its shear modulus (ASSUMED; the
//     linear law only). A wall that slips off a blade slides back over several ticks: without it, up to 0.6 mm in one.
//     Nothing changes at rest: the load a held wall carries is the same.
// The retained reaction can puncture under cutting.cpp's pressure and proximity tests. In the S18
// synthetic probe, 56.90 microN over 0.0625 mm^2 is 910 Pa against an ASSUMED 50 Pa threshold.
// Failure 3 cleared the same held reaction. No rejected trial force is used.
// A divergence stop of the first attempt was tried and dropped: in B1 attempts above relative residual 1e6 still
// converge with no retry, and under revision 3 such a stop cannot be exact (the retry is decided on the final iterate).
// Failure 9 extends revision 8's scalp bed to the unloaded elastic scalp. A tangent to the closest sample
// can turn back and forth across a seam between two samples of the same plane, even without a change of cover.
// Use the box face on that plane and retain support on the other axes of a rigid corner.
// Failure 10 is revision 9 in which elastic tissue that nothing holds comes to rest as held tissue does: on a two-state flicker of
// its contacts (HELD_FLICKER_MM, soft_rest.hpp), or once it stands still as a whole (``held_still``). A flap that was let go
// lay on its bed with a chip in its hinge that went on changing what it bears on, and was solved in every tick from then on.
// A new world takes the scene's soft ``failureRevision`` (1 to 10; absent: 7) or RESECTIONLAB_NATIVE_FAILURE on creation.
//
// FREE SOFT 2 (Soft archive 16). RESECTIONLAB_NATIVE_FREE_SOFT=2 on a new linear solver-1/contact-1 world.
// A resolved free component stays in this region with the same elements and Prony state. Its (gid,anchor)
// keys and resident element ids are archived. The latter follow the automatic cover by set union even
// after the tool moves away. The mass diagonal regularises all rigid modes. In flight gravity acts in
// two half kicks (the drift integrates constant acceleration exactly). Contact and holds use the full
// implicit weight. The initial static settle never advances a free component. S5 rest still applies.
//
// Exposed sub-cell face centres sweep the retained grid. A hit on an active piece of this region produces
// a relative displacement row k H' H, H = n' (N_a - N_b). The same PCG applies both cross terms, with
// the diagonal ranks in the existing multigrid preconditioner. A friction force opposes translation up
// to Attach's Coulomb limit, distributed by pressure. Sweep the candidate again before commit and reject
// inversions, unconverged trials and crossings deeper than 0.1 mm. Limitations include fixed voxel normals,
// contact discovery on the reference grid and no paired deformation across distinct material regions.
//
// WEIGHT (phase 3). Gravity is the world's one vector (``World::gravity()``, the scene's posture in RAS; never the
// camera); the family holds no copy of its own. Density is per label, from the scene's label table
// (``densityKgPerM3``; a label without one is massless and its region keeps the quasi-static law). Inertia is the full
// lumped mass M = rho V. The body force is the EFFECTIVE weight: (rho - rho_fluid) V g while the region is
// ``submerged`` in the fluid its input declares (``immersionDensityKgPerM3``: the brain floats in cerebrospinal
// fluid), rho V g otherwise; a region starts submerged when it declares a fluid, and draining the field
// (``set_submerged(region, false)``) puts the full weight on it at once, which is real brain shift. SETTLE: when a
// region with weight becomes active (its first pieces after having none) it is first brought to static equilibrium
// under its body force (proximal passes about the last iterate with no velocity on a pseudo-time growing from one
// tick fourfold per pass to 1 s, equilibrium moduli,
// components without support held, anatomy rows for a region in air; at most 32 passes on the lagged rotations, to
// 1e-6 of the largest displacement or 1e-9 mm, or until a pass makes no progress on the last, reported as
// ``settleStalledMm``), velocities zero. The settled field is the state the tick
// starts from, the state a snapshot carries and what is published and collided with. S4: the settle is the state long
// held under the body force and the supports alone (prescribed displacements included; loads, holds and tool rows wait
// aside and act from then on through the dynamics), its Maxwell branches fully relaxed (z_b = d) and its supports at
// the tick's instantaneous factor (they carry no memory), so the settled field is the quiescent state of the dynamic
// law: a step from it returns it (RESECTIONLAB_REFERENCE_PATHS=soft-unrelaxed-settle keeps the former settle, whose
// first step rebounded 0.043 mm on the PTNT_9458 brain and relaxed for 20 s). REST: while nothing acts on a resting
// region (no load, hold or Dirichlet row, no tool row that is active or violated by the resting field, no topology
// change, no moved box centre) the tick does not re-solve it; an install that changed no piece is no topology change
// (``soft-wake-rows`` selects the former wake on any row or install). A region with weight returns to rest
// (velocities zero) after a converged quiet step that moved no node farther than 1e-5 mm. Elements added to
// an active region later start at zero displacement and join through the dynamics (a transient of the order of the
// settle displacement).
//
// ANATOMY ROWS. A region with weight that is not submerged rests on what is below it: each tick the retained corner
// sub-samples of its cells next to static material of other labels (and of any piece moved by more than a
// sub-sample) give unilateral rows against that material at its rest position (sub-sample geometry, nearest-sample
// normal; a sample found inside it is pushed back toward its own rest position; the search reaches this tick's
// predicted travel), solved in the same system with the contact family's penalty. Not covered: a region against itself (a flap
// folded onto its own layer) and against another region's deformed tissue (taken at rest).
//
// COUPLING (S16, ``couplingRevision`` 2, Soft model archive 19; RESECTIONLAB_NATIVE_COUPLING=2 on creation). The regions
// named brain and dura are each other's partner. A face of a piece whose source cell touches, across the face, a cell of
// the partner on an intact interface (both cells static anatomy, neither ever edited: current mask = rest mask) carries
// a persistent compliant spring per area, K = kt I + (kn - kt) n n^T (kn 0.0126, kt 0.0117 N/mm^3: the pia-arachnoid
// complex, Benko 2021 normal traction modulus and Jin 2011 shear modulus over an assumed 1 mm gap), lumped on the four
// face nodes by the exact integral of each corner's shape function over the coupled part of the face. It acts as
// K (u - u_partner): the operator block is fixed (never an active set) and is not scaled by the region's memory; the
// partner displacement, at the partner sub-sample next to each node across the face, enters the right-hand side
// (Gauss-Seidel in scene order: brain first with the dura of the tick before, then dura with this tick's brain; zero
// where the partner holds no active piece). Coupled faces replace the brain's sliding support at dura and the dura's
// anatomy rows against brain samples (a corner sample of a coupled cell skips partner targets). A cut through either
// cell, removed material or a moved (owned) flap opens the interface for good: sliding support and anatomy rows
// return there. A resting region wakes when the partner moved at a coupled corner by more than REST_MM since its last
// solve (the partner displacements it used are archived) or the coupled set changed. Not represented: CSF volume or
// flow, tension-only behaviour, dural border cells, traction failure of the tether. Requires linear law 1, solver 1,
// contact 1 and no free soft (any failure policy).
//
// COUPLING 3 (S18, opt-in, model 20). Same region names, eligibility and solver restrictions as 2.
// Both active pieces see one spring at each retained facing sub-square centre, even inside a coarse
// element. Four equal weights reproduce the 16-centre products on full faces. Interpolate both fields
// at the same physical point and scatter K times the difference with opposite signs and the transpose
// weights. Use the entering dural polar rotation for n, frozen for the linear step like the Hex8 frame.
// Solve both fields by PCG (one regional multigrid cycle per block, cross terms in the fine product).
// With a projected rigid impact or a resting partner, alternate trial fields to a summed point-force
// discrepancy <= 1e-10 N (ASSUMED numerical tolerance, 0 to 1e-10 N). Both commit or both stop.
// As in 2, kn = 0.0126 N/mm^3 (human normal, Benko 2021, PMID 34020233), kt = 0.0117 N/mm^3
// (bovine low-rate shear, Jin 2011, PMID 21087768). Comparison ranges 0.0039–0.061 and
// 0.0117–0.0224 N/mm^3. ASSUMED effective thickness 1 mm (compare 1–2 mm), not a visible gap.
// Jin 2007 (PMID 18278593), bovine normal traction, ultimate strain 0.35–0.93 as tabulated in
// Bennion 2020, Table 3-3. ASSUMED transfer of the low end to this interface. Pulling cortex more
// than 0.35 mm off intact dura at a point (0.35 times 1 mm) irreversibly opens that cell face to
// unilateral contact. Re-solve before committing. Archive the released pairs. Human failure UNKNOWN.
// Open rows sample the entering deformed partner once per step under the existing bearing/weight law.
// No joint contact solve across open surfaces, fluid pressure, shear rupture, vessel or injury inference.
//
// ELEVATION. ``release_ties(region, box)`` releases the tied faces of the region's cells whose centres lie in the box
// (an elevator lifting a layer off its attachment; archived). A released face no longer ties.
//
// PEEL. Optional scene peelRevision 2 (soft input 4). Static ties are springs of declared stiffness per
// area, lumped at the nodes by retained opposing sub-faces. After a converged step, each source cell whose
// summed tensile and shear energy reaches Gc times bonded area loses its ties irreversibly. The existing
// releasedTies archive stores that history. Compression still meets the anatomy rows. Regional Gc, uniform
// stiffness and cell-wide failure are assumptions. No tissue deletion, angle target or change to in-layer links.
//
// SUPPORT. Far field: nodes of piece faces on the boundary of the active set where retained region material
// continues get an isotropic spring k = c mu A / (4 r) (r from the declared centre, at least one element edge).
// Tied (phase 3): piece faces touching, the same way, a retained static cell of a ``tiedLabels`` label get an isotropic
// penalty k = tiedPenaltyRatio mu A / (4 height) I: an attached layer (scalp on bone, dura on the inner table).
// Sliding: piece faces whose sub-samples touch, across the element face, a cell of a sliding label that still holds
// material and belongs to the static anatomy (grid owner 0) get a normal-only penalty k = ratio mu A / (4 height)
// n n^T on their four nodes. Both carry the instantaneous modulus factor 1 + sum gamma_b r_b, as revision 4. In archives through 15 a component without support
// is held where it is and counted; with mass it keeps its velocity (a piece cut free waits, as it was, for the
// detachment family to make it a rigid body at the end of the tick: attach.hpp). On any change of a region's topology
// (activation, growth, an edit) its components with mass and no far-field or tied face are first handed to the
// detachment family (ENTRY, attach.hpp): a free one becomes a rigid voxel body before the step and never enters the
// solve (an unsupported fleck the start left inside a newly active box, for example). An unloaded massless fragment that can satisfy all its unilateral
// rows by rigid translation is carried to clearance. Opposing contacts still require an elastic solve.
//
// LOADS AND CONSTRAINTS (state, by id): point loads at a rest point (shape functions of the piece holding it); holds,
// penalty springs from a rest point to a moving world target; Dirichlet rows (nodes whose rest position lies in an
// oriented box, a component mask, a prescribed displacement); unilateral contact rows (rest point X, unit direction
// n, gap g, stiffness): n . u(X) >= -g, enforced by a penalty with an active set iterated within the tick. Every
// constraint's reaction (the force it exerts on the tissue) is reported.
//
// PUBLICATION. ``sourcePialBoundaryV1`` keyed by vertex (U32 rows of 4: vertex id, then the f32 bits of the current
// voxel position) for registered pial vertices embedded in active pieces whose position changed; ``deformation``
// keyed by source cell (F64 rows of 3: the RAS displacement of the cell centre) for cells whose displacement changed.
// A key whose value returns to rest is erased. A region that declares ``drawnElements`` (two cells per element) also
// publishes its own field, so that what is drawn beside a cut follows the tissue it belongs to: ``softPiecesV1`` (U32
// rows of 25: the element's lattice place, ten bits an axis; its eight node slots; its 512 retained samples) and
// ``softNodesV1`` (U32 rows of 3: the f32 bits of the RAS displacement of a node that is off its place). Their keys are
// the stable slots with the region's index above bit 24.
#pragma once

#include <array>
#include <cstdint>
#include <functional>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <vector>

#include "grid.hpp"
#include "hex8.hpp"
#include "math.hpp"
#include "soft_input.hpp"
#include "soft_factor.hpp"
#include "world.hpp"

namespace resectionlab::physics {

constexpr const char* FIELD_PIAL = "sourcePialBoundaryV1";
constexpr const char* FIELD_DEFORMATION = "deformation";
constexpr const char* FIELD_SOFT_NODES = "softNodesV1";
constexpr const char* FIELD_SOFT_PIECES = "softPiecesV1";

struct SoftParameters {
    std::uint32_t lawRevision = 1;  // 1: S5, 2: consistent rotations, 3: material tears, 4: layer contact
    std::uint32_t contactRevision = 1;
    std::uint32_t solverRevision = 1;  // S8 (linear law only): 1: S5's contact rounds, 2: inexact deciding rounds, 3: lagged Cholesky, 4: synchronous Cholesky
    std::uint32_t failureRevision = 7; // new worlds; 1: historical, 2: atomic, 3: cold restart before arrest, 4: 3 with a converged flicker settle as rest and the held field's reaction after a stop, 5: 3 with the held field's reaction after a stop, 6: 5 with sheets that rest below 0.1 micrometre, 7: 6 with recovering tissue kept in the cover, 8: 7 with independent rigid corner faces on loaded elastic layers, at rest once their tissue as a whole stands still
    std::uint32_t sheetRevision = 1;   // 2: condensed elastic bricks and persistent anatomy faces for dura and scalp
    // S16 (Soft model archive 19): 2 couples the regions named brain and dura through the pia-arachnoid complex on
    // intact interface cells, a persistent compliant bilateral spring per area replacing the dura's unilateral rows
    // against brain and the brain's normal-only sliding support at dura (see COUPLING in the header comment).
    std::uint32_t couplingRevision = 1;
    double couplingNormalNPerMm3 = 0.0126;      // Benko 2021: normal traction modulus 12.6 kPa over the assumed 1 mm gap
    double couplingTangentialNPerMm3 = 0.0117;  // Jin 2011: bovine PAC shear modulus 11.73 kPa at 0.8/s over an ASSUMED 1 mm
    double tolerance = 1e-8;       // relative residual of the linear solve
    std::int32_t maxIterations = 1000;
    std::int32_t contactRounds = 24;  // at most six predictors, then settle the pressure set
    std::int64_t maxElements = 8000;   // per region
    // Execution only (never archived, never changes a result): worker threads of the solve, and a reversed task
    // order (tests of determinism).
    std::int32_t workers = 4;
    bool permuteTasks = false;
};

struct PointLoad {
    std::int64_t id = 0;
    Vec3 rest;                     // RAS mm, rest frame
    Vec3 force;                    // N
};

struct HoldSpring {
    std::int64_t id = 0;
    Vec3 rest;                     // the held material point (rest frame)
    Vec3 target;                   // where it is pulled (world RAS mm)
    double stiffness = 0.;         // N/mm
    int limit = -1;                // the HoldLimit it belongs to (derived every tick, never archived), -1: none
    // Within a step, once a limit is passed: along ``axis`` (opens) or across it (slides) it is this load and no spring.
    bool slides = false, opens = false;
    Vec3 axis{}, load{};
};

// What springs that belong together (a pair of jaws, grasp.hpp) can pass on by clamping and friction: N ``along`` the
// closing direction ``axis`` and ``across`` it, N mm about it (``twist``) and across it (``tilt``), about the middle of the
// patch. The step passes on no more (soft_slide.hpp). Not in the paired block solve (couplingRevision 3).
struct HoldLimit {
    Vec3 axis;
    double along = 0., across = 0., twist = 0., tilt = 0.;
};

struct HoldSlide {
    int limit = -1;
    Vec3 force, moment;            // N and N mm on the tissue that holding without the limits would have taken
    int solves = 0;                // of the step, beyond the first
    std::vector<std::pair<std::int64_t, Vec3>> back;   // the holds that slid and how far their targets went back, mm
};

struct DirichletRow {
    std::int64_t id = 0;
    OrientedBox box;               // rest frame: the nodes whose rest position lies inside
    std::uint32_t components = 7;  // bit 0 x, 1 y, 2 z (RAS)
    Vec3 displacement;             // mm
};

// Derived from the archived rigid pose, tensor and tick duration at the
// beginning of the tick. Contact rebuilds it with each body's rows.
struct ImpactMetric {
    std::uint32_t id;
    double friction = 0.;
    std::array<std::array<double,6>,6> metric{};
    Vec3 pull{};                         // N, a force beside the metric's (a held tool's linearised spring and stops)
    std::array<double,6> increment{};    // rigid unknown in this solve
    bool projected = false;
    // Surface samples of each cell represented by this projected patch.
    // The rigid sweep follows them only after the tissue step commits.
    std::vector<std::pair<std::int64_t,Vec3>> surface;
};

struct ContactRow {
    Vec3 rest;                     // material point (rest frame)
    Vec3 normal;                   // unit: the direction the obstacle pushes
    double gap = 0.;               // mm: the point may move gap along -normal before contact
    double stiffness = 0.;         // N/mm penalty
    bool active = false;           // last tick's active flag (the warm start of the active set)
    std::shared_ptr<ImpactMetric> impact{};
    Vec3 arm{}, tangent{}, drag{};
    double stickN = 0., pressure = 0.;
    // Transient P3c anatomy rows. Both embeddings use the actual retained side of a split.
    int source = -1, opposite = -1;
    Vec3 otherRest{};
};

struct Reaction {
    std::int64_t id = 0;
    Vec3 force;                    // N, exerted on the tissue
};

// Where a hand may take a tool: ``place`` (mm from its provisional one) as asked, or as far as the way there goes. What stopped
// it is named by the direction into it, or is no surface (``pinned``: the bound on a tool's travel).
struct ToolPlane { Vec3 normal; double room = 0.; };   // the tool may go ``room`` mm from its provisional place along ``normal``
struct ToolAdmission {
    Vec3 place, into;
    std::vector<ToolPlane> planes;     // the bone and other stiff samples near ``place``, each by its own tangent plane
    bool whole = true, pinned = false;
};

// A tool whose translation is solved with the tissue it presses on (contact ``projectionRevision`` 5), for one tick. The
// hand's spring pulls it to the command with ``stiffness`` up to ``forceCap`` and with the cap beyond. Its rows were made with
// the tool at a provisional place; ``moved`` is where the solve put it, from there. Never archived: made by contact each tick.
struct HeldTool {
    struct Rows { int region = 0; std::size_t begin = 0, end = 0; };
    // What pushes the tool back beside this region's tissue: against ``normal`` by ``stiffness`` for each mm that the tool's
    // offset from its command goes beyond ``limit`` along it.
    struct Stop { Vec3 normal; double limit = 0., stiffness = 0.; };
    // Another tissue the tool presses on, as its own solve found it: ``force`` it takes from the tool with the tool ``at`` mm
    // from its command, and how that grows from there.
    struct Share { Vec3 force, at; std::array<double,9> stiffness{}; };
    int slot = 0;
    Rows rows;                     // the region it is solved with
    std::vector<Rows> others;      // regions solved after it, with the tool where it ended
    Vec3 offset;                   // mm, command less the provisional place
    double stiffness = 0., forceCap = 0.;   // N/mm, N
    bool still = false;            // the hand asks nothing new: the regions may rest under it
    bool fresh = false;            // the tool moved in the last tick: its contact planes are new, and the next rows may differ from these by rounding
    std::vector<Stop> stops;
    std::vector<ToolPlane> near;   // the stiff samples within this tick's reach of the provisional place
    std::function<ToolAdmission(const Vec3&)> admit;
    // the solve
    std::shared_ptr<ImpactMetric> body;
    std::vector<double> gaps;      // the rows' gaps at the provisional place
    std::vector<Share> shares;     // of ``others``, while the regions are solved together
    int passes = 0;                // how often they were
    bool apart = false;            // not in balance with all of them
    std::vector<Stop> met;         // ``stops`` and the surfaces that ``admit`` named
    int linearized = 0, refused = 0;
    bool pinned = false;           // held where it was admitted: the tissue is solved around it
    bool solved = false, failed = false;   // failed: no solve with the tool free converged, it stays at the provisional place
    Vec3 moved;
};

// Opt-in diagnostics for the last tick, including all trial and settle
// passes. Residuals are the worst relative residual across components.
struct ContactRound {
    bool trial = false, statics = false, converged = false, projected = false;
    int correction = 0, index = 0, iterations = 0, active = 0, added = 0, removed = 0;
    int bodyActive = 0, bodyFlips = 0, roundoffFlips = 0, sliding = 0, stale = 0;
    double initial = 0., residual = 0., ms = 0., alpha = 1., violation = 0., staleN = 0.;
    std::vector<double> residuals;
    std::vector<std::size_t> activeRows;
    std::vector<std::array<double,3>> cgSteps;  // component, step length, incoming conjugacy coefficient
    std::vector<std::pair<std::size_t, double>> changedRows;
};
struct ImpactTrace {
    int rows = 0, loaded = 0;
    bool projected = false;
    double penalty = 0., massTerm = 0., minGap = 0.;
    Vec3 tissueN{}, bodyN{};
    Vec3 peakRest{}, peakMoved{};
    double peakN = 0.;
};
struct ContactTrace {
    int full = 0, edits = 0;
    double pressMs = 0., scanMs = 0.;
    bool atRest = false;
    std::vector<ContactRound> rounds;
    std::map<std::uint32_t,ImpactTrace> bodies;
};

// The report of a region's last tick (derived: not archived).
struct RegionReport {
    std::string region;
    bool solved = false;
    bool converged = true, fallback = false;
    std::int32_t iterations = 0;   // PCG iterations of the last round
    std::int32_t totalIterations = 0;
    double residual = 0.;
    std::int32_t rounds = 0;
    std::int32_t layerRows = 0, layerIterations = 0;
    double layerForceN = 0., layerPenetrationMm = 0., layerResidualMm = 0.;
    std::string materialLaw = "linear-corotational";
    std::vector<double> newtonResiduals;  // free equilibrium residual norms (N), accepted iterates
    std::int32_t invalidTrials = 0, backtracks = 0, trialIterations = 0, trialRounds = 0;
    std::int32_t rotationIterations = 0;
    double rotationIncrement = 0.;  // largest final chord 2 sin(angle/2)
    std::vector<std::int32_t> roundIterations;
    bool topologyChanged = false;
    std::int64_t fringeAdded = 0, fringeRemoved = 0, budgetDropped = 0;
    double fringeMs = 0., prepareMs = 0., waitMs = 0.;
    std::uint64_t installTick = 0;
    bool installed = false, lateInstall = false, preparedGraph = false;
    std::int64_t elements = 0, pieces = 0, nodes = 0, splitElements = 0, heldNodes = 0, fixedDofs = 0;
    double maxDisplacementMm = 0.;
    // The region's last settle (at activation or ``settle``): fixed-point passes, largest displacement, wall time.
    std::int32_t settlePasses = 0;
    double settleMaxMm = 0., settleMs = 0.;
    double settleStalledMm = 0.;   // > 0: the settle stopped without progress, oscillating by this much (contact flicker)
    // Rows of a region in air against static anatomy (WEIGHT, ANATOMY ROWS): count, active, deepest penetration at the
    // solved displacement (mm), total force (N) and build time (ms). The contact rows above exclude them.
    std::int32_t anatomyRows = 0, anatomyActive = 0;
    double anatomyPenetrationMm = 0., anatomyForceN = 0., anatomyMs = 0.;
    // The failure policy this tick (diagnostic, not archived): linear solves restarted cold (failure revision 3),
    // whether a settle was rejected, and whether the region is awake because a rejected settle left it so (until it
    // next comes to rest). Rounds and totalIterations above include a discarded first attempt.
    std::int32_t coldRestarts = 0;
    bool settleRejected = false, awakeAfterRejectedSettle = false, settleStallAccepted = false;
    // S16 coupling (revision 2): node-face springs, total spring force (N), largest partner travel since the last
    // solve (mm), whether that travel woke the region, and the time to evaluate the partner field (ms).
    // Revision 3 reports quadrature points, represented cell faces and joint PCG rounds.
    // Joint iterations, CG milliseconds and inclusive coupling time occur on BOTH sides. Count once.
    std::int32_t couplingNodes = 0, couplingFaces = 0, jointRounds = 0;
    double couplingResidualN = 0., couplingForceN = 0., couplingTravelMm = 0., couplingMs = 0.;
    bool couplingWake = false;
    std::vector<Reaction> holds, loads, dirichlet;
    std::vector<HoldSlide> slides;
    std::vector<double> contactForces;   // N along the normal, per contact row
    std::int32_t activeContacts = 0;
    int pressureNodes = 0;   // distinct free nodes in the revision 4 contact patches
    // The solver (U2b): multigrid levels, warm-start vectors used, the relative residual after the warm start, and
    // wall times (ms) of the topology build, the operator and preconditioner setup, the warm start and the CG.
    std::int32_t levels = 0, historyUsed = 0;
    double initialResidual = 0.;
    softsolve::FactorStats factor;
    double topologyMs = 0., setupMs = 0., projectMs = 0., cgMs = 0., stepMs = 0.;
};

struct ExposureLedger {
    double peakTensile = 0., peakCompressive = 0., peakShear = 0.;
    std::map<std::int64_t, double> doseStrainSeconds;   // source cell -> strain-seconds above the threshold
    std::vector<std::int64_t> contused;                  // ascending cells whose dose reached the declared dose
};

struct ElementStrain {
    std::int64_t gid = 0;
    std::int32_t anchor = 0;
    hex8::M3 strain{};
    double tensile = 0., compressive = 0., shear = 0.;
};

class Pool;

class Soft : public Family {
public:
    static constexpr std::uint32_t VERSION = 20;  // 20: S18 joint coupling, 19: S16 brain-dura coupling (inside 18), 18: atomic step and counters around the constitutive archive, 17: declared sheet law, 16: free deformable components
    // 15: synchronous small-region factor, 14: factor-preconditioned CG  // 13: mesh contact, 12: linear law with a declared solver revision (S8), 11: regional constitutive law and Gauss-point stress history, 10: explicit law revision   // 9: resting rows adopted from the rest field (S5), 8: immersed fraction (S5), 7: rest under acting rows (S5), 6: released ties, 5: immersion, settle and rest (no gravity parameter), 4: decided regions and install ticks, 3: automatic tool regions, 2: recent solutions

    explicit Soft(std::shared_ptr<const Scene> scene, const MaterialGrid* grid = nullptr);
    ~Soft() override;

    std::string name() const override { return "soft"; }
    std::uint32_t version() const override {
        return params_.failureRevision >= 2 ? 18 : model_version();
    }
    std::uint32_t model_version() const {
        if (params_.couplingRevision == 3) return 20;
        if (params_.couplingRevision == 2) return 19;
        if (params_.sheetRevision == 2) return 17;
        if (freeSoft_) return 16;
        if (params_.solverRevision == 4) return 15;
        if (params_.solverRevision == 3) return 14;
        if (params_.contactRevision == 4) return 13;
        return nonlinear_ ? 11 : params_.solverRevision >= 2 ? 12 : (params_.lawRevision == 1 ? 9 : 10);
    }
    void save(Writer& w) const override;
    void load(Reader& r, std::uint32_t version) override;
    void before_hands(World& world, double dt) override;
    void after_hands(World& world, double dt) override;
    void restored(World& world) override;
    // START-UP (S4): sync the declared regions with the grid, hand unsupported entering pieces to the detachment
    // family and settle every region due, so the first tick starts from the settled field.
    void prime(World& world) override;
    void publish(World& world, Publication& out, std::uint64_t revision, bool full) override;

    // --- regions and parameters ---
    std::size_t region_count() const;
    int region_index(const std::string& name) const;   // -1 when absent
    const SoftRegionInput& region_input(int region) const;
    bool free_soft() const { return freeSoft_; }
    bool has_mobile(int region) const;
    // Connected component of a retained sample or a tool row. -1 for supported material.
    int mobile_component(int region, Vec3 rest) const;
    int mobile_contact(int region, std::size_t row) const;
    bool resolves(int region, std::int64_t samples) const;
    void retain(int region, const MaterialGrid&, const std::vector<std::int64_t>& cells);
    const SoftParameters& parameters() const { return params_; }
    void set_parameters(const SoftParameters& p);
    // Density (kg/m^3) of each of the region's labels (parallel to its labels); all zero by default.
    void set_density(int region, const std::vector<double>& density);
    const std::vector<double>& density(int region) const;
    // Immersion in the region's declared fluid (buoyancy) and an explicit settle under the body force.
    void set_submerged(int region, bool submerged);
    // S5: fractional immersion (the wet field's submerged share, 0..1; 0 = in air): body force (rho - fraction rho_fluid)
    // V g, applied through the dynamic step (no settle jump). ``set_submerged(r, true)`` is fraction 1.
    void set_submerged_fraction(int region, double fraction);
    double submerged_fraction(int region) const;
    // Elevation: release the tied faces of the region's cells whose centres lie in ``box`` (archived).
    void release_ties(int region, const OrientedBox& box);
    bool tie_released(int region, std::int64_t cell) const;
    const std::set<std::int64_t>& released_ties(int region) const;
    bool submerged(int region) const;
    void settle(World& world, int region);

    // --- active set (between ticks; the topology is rebuilt on the next tick or query) ---
    void declare(int region, Vec3 centre, Vec3 half);
    void clear_active(int region);
    bool follow(const MaterialGrid& grid, Vec3 centre, Vec3 half, const std::vector<Capsule>& tools, bool moving,
                const std::vector<Capsule>& ahead = {}, bool placed = false, bool swept = false);
    std::vector<std::int64_t> active(int region) const;

    // --- loads and constraints ---
    void set_load(int region, const PointLoad& load);
    void set_hold(int region, const HoldSpring& hold);
    void set_hold_limit(int region, int id, const HoldLimit& limit);   // for this tick
    void set_dirichlet(int region, const DirichletRow& row);
    bool remove(int region, std::int64_t id);   // a load, hold or Dirichlet row
    void set_contacts(int region, const std::vector<ContactRow>& rows);
    // The tools solved with the tissue in this tick, after the rows of every region are set (HeldTool). Contact reads them back.
    void hold_tools(std::vector<HeldTool> tools);
    const std::vector<HeldTool>& held_tools() const;

    // --- queries (rest frame in, RAS mm out; bring the topology up to date with the grid first) ---
    void sync(World& world);
    Vec3 contact_position(int region, std::size_t index) const;
    std::pair<int, int> contact_support(int region, Vec3 rest) const;
    // Read-only post-step audit, independent of the contact candidate list.
    double tool_penetration(const World& world) const;
    std::vector<Vec3> displacement_at(int region, const std::vector<Vec3>& rest) const;   // zero outside
    std::vector<Vec3> velocity_at(int region, const std::vector<Vec3>& rest) const;       // mm/s, zero outside
    std::vector<Vec3> deformed(int region, const std::vector<Vec3>& rest) const;
    // The moving cover follows held tissue (soft_mesh.hpp HELD TISSUE). Declared by the scene (stay.hpp), not state.
    void follow_held(bool on);
    bool at_rest(int region) const;
    // The hold spring set under ``id`` (nullptr: none).
    const HoldSpring* hold(int region, std::int64_t id) const;
    // The active elements that can hold material within ``radius`` of ``point`` where the tissue now is (ascending; an
    // element is inside the box of its displaced corners, so none is missed).
    std::vector<std::int64_t> elements_near(int region, Vec3 point, double radius) const;
    void deform_into(int region, const Vec3* rest, Vec3* moved, std::size_t count) const;
    // ``points`` of one element, moved with each piece that the element is cut into.
    void spread(int region, std::vector<Vec3>& points) const;
    // The rest point whose deformed position is ``world`` (fixed-point iteration, at most ``iterations``); returns
    // false in ``ok`` where it does not converge to ``tolerance`` mm or leaves the active pieces.
    std::vector<Vec3> rest_of(int region, const std::vector<Vec3>& world, std::vector<std::uint8_t>* ok,
                              int iterations = 32, double tolerance = 1e-9) const;
    // S8: with ``only`` (ascending element ids), the strain of the other pieces is left at zero (gid and anchor set).
    std::vector<ElementStrain> strains(int region, const std::vector<std::int64_t>* only = nullptr) const;
    bool contains_sample(int region, std::size_t piece, int x, int y, int z) const;
    // One simultaneous advance of every connected over-threshold zone, on the solved material.
    std::vector<std::pair<std::int64_t, int>> tear_front(int region, const MaterialGrid& grid) const;
    // NECKS that this tick's strain parts, as samples (cell, sub). A cut leaves odd samples joining its two sides, and one of them
    // welds the elements it joins as whole tissue would. A plane of samples in an element, or the faces two elements meet at, of
    // which cuts have left a quarter or less, bears the element's whole pull: it parts where the pull on what is left passes the
    // region's ``tensileTearStrain``. Thicker sections and tissue that no cut has touched are left to the other laws.
    // ``slanting`` (``necksTear`` 2) also finds a neck between the two sides of a cut that runs at a slant to the lattice.
    std::vector<std::pair<std::int64_t, int>> necks(int region, const MaterialGrid& grid, bool slanting = false) const;
    // SEPARATION (attach.hpp): the cell faces where each connected over-threshold zone parts this tick. ``clamped``
    // (ascending cells) stand between closed jaws: a face between two of them does not open, and a zone whose peak lies
    // nearer to a cell of ``others`` (what other tools press on) is not theirs to part.
    std::vector<CellFace> part_front(int region, const MaterialGrid& grid, const std::vector<std::int64_t>& clamped,
                                     const std::vector<std::int64_t>& others) const;
    // Source cells (unsorted) of the active elements whose rest centre lies within ``reach`` plus the element's largest
    // nodal displacement of a segment: every deformed point of an element moves by at most that (a convex combination
    // of its nodes), so this holds every cell with a point within ``reach`` - cell reach (S4, the cutting family's
    // local gather; ``reach`` includes the cell reach).
    void cells_near(int region, const std::vector<std::pair<Vec3, Vec3>>& segments, double reach,
                    std::vector<std::int64_t>& out) const;
    const RegionReport& report(int region) const;
    void trace_contacts(bool enabled);
    const ContactTrace& contact_trace(int region) const;
    // The region's nodal displacements in canonical order (S5: the contact family's row reuse compares them).
    const std::vector<double>& field(int region) const;
    // The family's workers (execution only; S5: the contact family's row gather runs its fixed chunks on them).
    Pool& pool() const;
    const ExposureLedger& exposure(int region) const;
    std::uint64_t unconverged_ticks(int region) const;
    std::uint64_t fallback_ticks(int region) const;
    std::uint64_t rejected_settles(int region) const;

    // Node and piece views (tests and diagnostics): rest positions, displacements and velocities of the nodes in
    // canonical order; pieces as (gid, anchor, retained sub-samples, stiffness fraction).
    void nodes(int region, std::vector<std::int64_t>* lattice, std::vector<Vec3>* rest, std::vector<Vec3>* u,
               std::vector<Vec3>* v) const;
    struct PieceView {
        std::int64_t gid = 0;
        std::int32_t anchor = 0, samples = 0;
        double stiffness = 0., mu = 0., kappa = 0.;
        std::array<std::int32_t, 8> nodes{};
    };
    std::vector<PieceView> pieces(int region) const;
    // Per node: the far-field spring (N/mm, equilibrium modulus) and the sliding penalty matrix (N/mm).
    void supports(int region, std::vector<double>* robin, std::vector<hex8::M3>* slide) const;

    struct Impl;

private:
    void solve_tick(World& world, double dt);

    std::shared_ptr<const Scene> scene_;
    const MaterialGrid* grid_;   // of the same world
    bool nonlinear_ = false;
    bool freeSoft_ = false;
    SoftParameters params_;
    std::unique_ptr<Impl> impl_;
};

}  // namespace resectionlab::physics
