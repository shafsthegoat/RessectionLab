// What is cut free falls (phase 3, unit P3a stage 3): detection of material no longer attached to supported anatomy.
//
// BONDS. Two face-adjacent retained sub-samples of static cells (grid owner 0) are bonded when their cells belong to
// the same bond group: the soft region of their labels (``SoftRegionInput``), else their material class (bone to
// bone, vessel to vessel). Contact across groups (a bone plate on dura, a fragment on the cavity floor) is contact,
// not attachment.
//
// SUPPORT. A component (face-connected bonded sub-samples) is supported when its flood reaches the FAR FIELD: more
// than ``farSamples`` sub-samples, a sample farther than ``farMm`` from the flood's seed (the bulk of the head is
// never enclosed by a cut), or a cell on the scene's boundary (material continues beyond it). A soft component is also supported when a sample touches, across a face, a retained static
// cell of one of its region's ``tiedLabels`` (an attached layer) or when a grasp holds one of its samples. Then, under grip
// or separation revision 2, all its cells are asked about every tick until the hold ends. (Revision 1 asks once more, about one
// cell: the piece never becomes a body, not even let go.) Under separation AND grip revision 2 jaws keep nothing back: every
// free piece between them becomes a body in the tick that frees it, and the grip passes to the one with most of the patch,
// unless attached tissue has more (Grasp::takers).
// Under either revision 2 the check also runs before the tissue is solved, on what was edited or let go since the last one: a
// piece solved as tissue without support falls through what is under it (tissue does not collide with tissue).
//
// DETECTION. Incremental and deterministic: after every grid edit (the journal since the last check; a restore or an
// overflowed journal falls back to every edited cell), the seeds are the retained samples of the edited cells and of
// their face neighbours. A LOCAL flood over the edited cells dilated by two cells counts the components the seeds
// fall into (S5: word-level, whole sub-sample masks per cell in a dense window of those cells); a single local component cannot have been separated by the edit and ends the check. Otherwise each local
// component is flooded globally (bounded as above), in seed order. A component found free is flooded once more in the
// start's material (time zero, static cells): only if it was supported there did the edits free it; an island the
// start already had (a segmentation fleck inside another tissue, a piece the prepared start had separated) stays.
//
// FREE SOFT 2 (opt-in, soft.hpp) supersedes the rigid handoff for a weighted soft component with
// at least (4*cellsPerElement)^3 retained samples, one element volume even across lattice boundaries.
// This is the mass resolution of a full Hex8, independent of cut alignment. Below that, the one-element
// strain field is under-resolved and the voxel rule remains. The existing whole-component debris test
// after an edit has priority. ENTRY never clears debris. A resolved component retains its virtual pieces,
// including shared cells, and the original grid continues to own all material, even during a grasp.
//
// Otherwise a FREE component (unsupported) becomes a rigid voxel body (rigid.hpp ``make_body_from_cells``) of its cells, with
// the scene's label densities (``densityKgPerM3``), restitution 0 and friction ``friction`` (assumed-research 0.5):
// a stiff piece from rest; a soft piece at its deformed position (rest centroid plus the region's displacement
// there) carrying the region's velocity there. Its samples in cells it shares with other retained material are cleared
// (the cut's own width, booked as debris), and a free component of at most ``debrisSamples`` is cleared whole
// (debris, never a body). A label without a density cannot become a body: the component stays and is counted.
// A soft piece still bonded to supported soft material keeps its soft degrees of freedom (it hangs: a flap).
//
// ENTRY (S4). The same law applies wherever a piece comes into the simulation, not only after edits: when a soft
// region activates or grows (soft.hpp), its new components that have no far-field face and no tied face are handed to
// ``adopt``, which floods them with the rules above and makes every free one that was already free in the start's
// material (an island the start left: no exemption here) a rigid voxel body at its current position carrying its
// velocity (zero for a piece just admitted); a piece an edit freed is left to the check above. Nothing is cleared: no debris threshold applies (a one-cell fleck is a one-cell body) and a component sharing a cell
// with other retained material stays where it is (counted as ``shared``), as do held and unweighted ones. Under the original law a free piece
// therefore never enters a soft solve. Recorded in the ledger with ``entered``.
//
// SEPARATION REVISION 2 (opt-in, archive 5). Tissue that a hand's grip stretches past its region's ``tensileTearStrain``
// parts, and nothing is lost. Each connected zone past that strain opens one plane of source-cell faces a tick
// (Soft::part_front): normal to the greatest stretch at its most stretched element, on the weakest cell plane across it,
// and not between two cells that the closed jaws hold. A zone nearer to what another tool presses on stays with that
// tool's laws (cutting.hpp). The faces are parted in the grid (grid.hpp): no sample is cleared, a
// parted attachment carries no load, and the flood above finds what has come free. The grip does not end by GRIP_TEAR:
// it stays on the material between the jaws. Cutting clears nothing by tension except under an edge, a dissecting tip or
// a turning burr. A freed component gives nothing up either: a cell it shares goes whole to the side with more of it (the
// other side's few samples with it), held or not; one with the greater part of no cell becomes crumbs.
//   CRUMBS. A free component of at most ``debrisSamples`` that no jaws hold is a crumb, not a body: its samples leave the
// fixed material and are booked, by label, at the source cell where it comes to lie, the last open one straight down (along
// gravity) from where it was freed. There it stays until a driven suction mouth takes it: whole samples within the bore's
// radius plus the declared draw of the mouth, nearest first, as far as the tip's aspiration capacity of the tick reaches
// beyond what it cut. What is taken is booked as aspirated. ASSUMED: a crumb of up to 1 mm3 sticks where it lands. It is in
// no solve, contact or flood, and crumbs of one cell add up, so a tick without suction pays nothing for them and one with
// suction looks at the cells round the mouth only. ``removed`` of the grid counts them (they are no longer fixed anatomy).
//   The strain is that of a 2 mm element (brain region): E e^2 h / 2 at 0.34 with the equilibrium moduli 842 to 1038 Pa is
// 0.10 to 0.12 J/m^2, with the instantaneous ones 2.5 times that, inside 0.1 to 1 J/m^2 measured on porcine
// brain (Terzano 2021, CUTTING_MODE_ALTERNATIVES). ASSUMED: that one threshold serves tumour rim and white matter,
// and separation on cell faces of the source grid (1 mm), a stair-stepped surface. Clearing the stretched slab instead
// (revision 1) loses 0.25 mm of patient tissue per torn face and leaves no piece in the jaws.
//
// REVISION 3 is 2, and a free piece of soft tissue gives way where it touches (rigid_yield.hpp). Under 2 it stands on edges of
// tissue like a stone.
//
// REVISION 4 is 3, and what a piece may not enter is a wall to it: bone, and tissue ten times as stiff (rigid_core.hpp). Crumbs
// fall again when what they lay on has gone, and a free piece stops them as fixed material does. They stay amounts in a cell and
// no bodies: up to 1 mm3, less than the source grid resolves, and surface tension (0.07 N/m round a 1 mm edge, 0.28 mN) is
// thirty times the weight of one, so it lies where it touches. What they lie on is the fixed tissue at rest, as for a piece.
//
// SUPPORT REVISION 4 (opt-in). Each flood goes its own way: one that stops because it has found support does not bar the way of
// the next one, and what it saw supports what hangs on it (tissue on a thin stem was declared free). A layer whose tie has gone,
// with the bone beside it or by a load, is asked about as well. And the ISLANDS OF THE START, parts of the start's material that
// nothing holds by these same rules (flecks of a segmentation, pieces of a prepared start), are found when the world is first
// published and named (``startIslandsV1``). They stay where they are, attached to nothing and in no body, until an edit touches
// them. Then they are free like anything else (``entered``). Revisions 1 to 3 count them as attached and never free them so.
//   A body for each of them at the start was the other way. Most are flecks inside other tissue, which holds them in life: the
// source says nothing about their hold, so they are declared UNKNOWN and not let fall.
//
// STATE: the next body id, the deferred (held) cells and the ledger of detachments (archived). The last checked grid
// revision is derived: a restored world takes its archived state as checked.
//
// PUBLICATION: ``detachedCells`` keyed by source cell (U32 rows of 1: the body id) for the cells of every body this
// family made; the bodies' poses are the rigid family's ``rigidBodies`` rows. Under separation revision 4 ``crumbsV1`` (cell ->
// sub-samples lying there, the label with most of them) and ``looseLedgerV1`` (label -> sub-samples lying as crumbs, and taken by
// suction as loose material). Under support revision 4 ``startIslandsV1`` (cell -> island, its samples as two words), once.
#pragma once

#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "grid.hpp"
#include "world.hpp"

namespace resectionlab::physics {

constexpr const char* FIELD_DETACHED = "detachedCells";
constexpr const char* FIELD_CRUMBS = "crumbsV1";
constexpr const char* FIELD_LOOSE = "looseLedgerV1";
constexpr const char* FIELD_ISLANDS = "startIslandsV1";

struct AttachParameters {
    std::int64_t farSamples = 1 << 20;   // a flood larger than this reaches the far field (16,384 full cells)
    double farMm = 60.;                  // ... or a sample this far from its seed
    std::int64_t debrisSamples = 64;     // a free component of at most one cell's samples is debris
    double friction = .5;                // assumed-research Coulomb coefficient of a detached body on anatomy
    // SUPPORT REVISION (O1, attach v4; new worlds 2, archives before v4 1). 2: a bone (rigid-class) component is supported
    // when its flood passes half of the samples of the start component it belongs to, or reaches the scene's boundary (no
    // ``farMm``, no fixed ``farSamples``: a flap cut all the way round is free however wide it is). Cost: a global flood
    // of a bone component visits at most half its start component's samples (the start components are found once per
    // world, one pass over the scene) and runs only when an edit leaves two local components. 1: the rules above.
    // 3 (opt-in): a stopped rigid flood no longer blocks a later seed's path to support. 4 (opt-in): see above.
    std::uint32_t supportRevision = 2;
    // Support 6: one-way contact with a supported bed, declared by surfaceEstimateV1.vesselTies.
    std::vector<std::uint16_t> vesselLabels, tiedLabels;
    std::uint32_t separationRevision = 1;   // see SEPARATION above
};

struct Detachment {
    std::uint32_t body = 0;
    std::uint64_t tick = 0;
    std::int32_t group = 0;              // soft region index, or -1 - material class
    bool soft = false;
    std::int64_t samples = 0, cells = 0, debris = 0;
    double massKg = 0.;
    Vec3 velocity;                       // at detachment (mm/s)
    bool entered = false;                // made a body on entering a soft region (ENTRY), not separated by an edit
};

struct AttachReport {
    std::int64_t seeds = 0, localComponents = 0, floods = 0, floodedSamples = 0, freed = 0, debrisSamples = 0,
                 unweighted = 0, held = 0, preexisting = 0;
    // ENTRY: components handed over by the soft family this tick, made bodies, and left because they share a cell with
    // other retained material (the rest left are held, supported after all or unweighted).
    std::int64_t entering = 0, adopted = 0, shared = 0;
    std::int64_t parted = 0;             // cell faces that parted this tick
    double ms = 0., adoptMs = 0.;
};

struct Anchor {
    std::int64_t cell = -1;
    int sub = 0, region = -1;
    void save(Writer&) const;
    void load(Reader&, const Scene&);
    Vec3 point(World&) const;
    bool retained(World&) const;
    bool on_edge(World&) const;
};

struct Bond {
    std::uint32_t id = 0, body = 0;  // body != 0: locked joint to retained anatomy
    Anchor a, b;
    double strength = 0., stiffness = 0., slack = 0., load = 0.;
};

class Attach final : public Family {
public:
    explicit Attach(World& world);
    std::string name() const override { return "attach"; }
    std::uint32_t version() const override { return separates() ? 5 : revision_; }
    bool separates() const { return params_.separationRevision >= 2; }
    // The bond group of a cell: its soft region, or its class below zero. A component stays within one.
    std::int32_t group(std::int64_t cell, const MaterialGrid& grid) const;
    void join(World&, Bond, Vec3 pivot);
    const auto& bonds() const { return bonds_; }
    void save(Writer& w) const override;
    void load(Reader& r, std::uint32_t version) override;
    // OMITTED STATE (O1 fix of v4): the registration state is the pre-v4 empty family (v2, or v3 with closure devices,
    // support revision 1). A world that archives it is a v4 world, so it always writes its section (never omitted); an
    // archive without an attach section is older than v4 and restores as v2/v3 with support revision 1 and its old bytes.
    std::uint32_t omitted_state(Writer& w) const override;
    void before_hands(World& world, double dt) override;
    void after_families(World& world, double dt) override;
    void restored(World& world) override;
    void publish(World& world, Publication& out, std::uint64_t revision, bool full) override;

    const AttachParameters& parameters() const { return params_; }
    void set_parameters(const AttachParameters& p);
    const std::vector<Detachment>& detachments() const { return ledger_; }
    const AttachReport& report() const { return report_; }
    // Loose crumbs: sub-samples by label and source cell where they lie; and those suction has taken, by label.
    const auto& crumbs() const { return crumbs_; }
    const auto& crumbs_aspirated() const { return aspirated_; }
    void aspirate(const LabelCounts& taken) { for (const auto& [label, n] : taken) aspirated_[label] += static_cast<std::int64_t>(n); }
    // START ISLANDS, by source cell: their id (from 1) and samples. Found once per world, one pass over the scene.
    struct Island { std::uint32_t id = 0; std::uint64_t bits = 0; };
    const std::map<std::int64_t, Island>& islands(const MaterialGrid& grid) const;
    void start_components(const MaterialGrid& grid) const;
    // Run the check now (between ticks; the tick runs it at the end of every tick).
    void check(World& world);
    // A free piece still in a hold waits as tissue and is asked about again every tick (SUPPORT).
    bool waiting() const { return !deferred_.empty(); }
    // ENTRY: a soft region's component (retained sub-samples by source cell, all of bond group ``group``) entering the
    // simulation. Returns true when it was made a rigid body (its cells are then owned by the body), at the region's
    // displacement and velocity at its centroid, as a piece an edit freed. Sets mobile for a free
    // component that stays in the mesh instead. A held resolved piece also stays resident.
    bool adopt(World& world, std::int32_t group, const std::map<std::int64_t, std::uint64_t>& bits, bool& mobile);

private:
    std::uint32_t revision_ = 4, nextBond_ = 0x40000000;   // v4 (O1): bonds always written, then the support revision
    std::uint32_t legacy_ = 2;   // the version this catalogue had before v4: 3 with closure devices, else 2
    void save_as(Writer& w, std::uint32_t revision) const;
    // SUPPORT REVISION 2: the start's bone components (cell-level, face-connected cells of one rigid bond group), built once.
    mutable bool startComponentsBuilt_ = false;
    mutable std::unordered_map<std::int64_t, std::int32_t> startComponent_;
    mutable std::vector<std::int64_t> startComponentSamples_;
    mutable bool islandsBuilt_ = false;
    bool cellIslands_ = false;
    mutable std::map<std::int64_t, Island> islands_;
    std::int64_t support_limit(const MaterialGrid& grid, std::int64_t cell) const;
    std::vector<Bond> bonds_;
    void tension(World&, Bond&);
    void separate(World&);
    bool asks_held(World&) const;
    bool repeats() const { return separates() || params_.supportRevision >= 4; }   // check once more after a piece came free
    bool sweep(World&);
    void crumble(World&, const std::vector<CellBits>& bits, std::int32_t group);
    std::int64_t lowest(World&, std::int64_t cell, Vec3 at) const;
    void settle_crumbs(World&);
    void draw_crumbs(World&, double dt);
    struct Component {
        std::int32_t group = 0;
        std::map<std::int64_t, std::uint64_t> bits;   // ascending cells
        std::int64_t samples = 0;
        bool far = false, tied = false, holds = false;
        bool entered = false;                         // an island of the start (Detachment::entered)
    };
    // Flood the bonded component of (cell0, sub0) with the SUPPORT rules; ``local`` restricts it to those cells (no
    // far-field test); ``atStart`` floods the start's material instead of the current one.
    Component flood(World& world, const MaterialGrid& grid, std::int64_t cell0, int sub0,
                    const std::unordered_set<std::int64_t>* local, bool atStart,
                    const std::set<std::pair<std::int64_t, int>>& held,
                    std::unordered_map<std::int64_t, std::uint64_t>& seen,
                    const std::unordered_map<std::int64_t, std::uint64_t>* supported = nullptr) const;
    std::set<std::pair<std::int64_t, int>> held_samples(World& world) const;
    // A rigid voxel body of ``cells`` (whole cells), its density-weighted centroid moved by the soft displacement there.
    void make_body(World& world, MaterialGrid& grid, Detachment& d, const std::vector<std::int64_t>& cells,
                   const std::optional<Vec3>& displacement, Quat orientation = {}, Vec3 spin = {});
    // With ``orientation`` the motion of the ``gripped`` material (at rest positions), which the jaws hold where it is while
    // the rest recoils to it, or of the whole piece where nothing holds it.
    void soft_motion(World& world, const MaterialGrid& grid, const std::vector<std::int64_t>& cells, std::int32_t group,
                     std::optional<Vec3>& displacement, Vec3& velocity, Quat* orientation = nullptr, Vec3* spin = nullptr,
                     const std::vector<Vec3>& gripped = {}) const;
    std::shared_ptr<const Scene> scene_;
    const MaterialGrid* grid_;
    AttachParameters params_;
    std::vector<std::int16_t> region_of_label_;   // label -> soft region index, -1
    std::vector<double> density_of_label_;        // label -> kg/m^3 (0: none)
    std::unordered_set<std::int64_t> startEmptied_;               // the start's material (time zero)
    std::unordered_map<std::int64_t, std::uint64_t> startMasks_;
    // state
    std::uint32_t nextId_ = 1u << 20;
    std::vector<std::int64_t> deferred_;          // cells of held free components, re-examined every tick
    std::vector<Detachment> ledger_;
    std::map<std::int64_t, std::map<std::uint16_t, std::int64_t>> crumbs_;
    std::map<std::uint16_t, std::int64_t> aspirated_;
    // derived
    bool checkedValid_ = false;
    bool hashWindow_ = false;    // build the local support window through a set of cells
    bool repeatFaces_ = false;   // look up support and closed faces on each sample
    bool hashFlood_ = false;     // RESECTIONLAB_REFERENCE_PATHS=attach-hash-flood: global floods with per-sample lookups (before S9)
    bool sampleFlood_ = false;   // RESECTIONLAB_REFERENCE_PATHS=attach-sample-flood: the local flood sample by sample (before S5)
    bool materializeSupported_ = false;  // RESECTIONLAB_REFERENCE_PATHS=attach-materialize-supported
    std::uint64_t checked_ = 0;
    std::vector<std::set<std::int64_t>> released_;   // by region: the released ties that the check has seen
    AttachReport report_;
    std::map<std::int64_t, std::array<std::uint32_t, 1>> published_;
    std::map<std::int64_t, std::array<std::uint32_t, 2>> publishedCrumbs_, publishedLedger_;
    std::map<std::int64_t, std::array<std::uint32_t, 3>> publishedIslands_;
};

}  // namespace resectionlab::physics
