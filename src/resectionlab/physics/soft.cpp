#include "soft.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <limits>
#include <mutex>
#include <numeric>
#include <map>
#include <set>
#include <stdexcept>
#include <type_traits>
#include <utility>

#include "archive.hpp"
#include "wall_table.hpp"
#include "attach.hpp"
#include "contact.hpp"
#include "grasp.hpp"
#include "rigid.hpp"
#include "pool.hpp"
#include "soft_solver.hpp"
#include "soft_section.hpp"

namespace resectionlab::physics {

namespace {

[[noreturn]] void invalid(const std::string& what) { throw std::invalid_argument("PHYSICS_SOFT_INVALID: " + what); }

double now_ms() {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

using hex8::M3;

struct LabelCount {
    std::int32_t slot = 0;
    std::int64_t count = 0;
};

struct Piece {
    std::int64_t gid = 0;
    std::int32_t anchor = 0;
    std::shared_ptr<const hex8::Reference> section;
    const hex8::Reference& reference(const hex8::Reference& common) const { return section ? *section : common; }
    std::int64_t count = 0;
    std::vector<std::uint64_t> bits;
    std::vector<std::uint8_t> parted;   // the element's parted cell faces (MaterialGrid::parted per cell), empty: none
    std::vector<LabelCount> labels;   // retained samples per label slot, ascending slots
    double stiffness = 1., mu = 0., kappa = 0., massKg = 0., weightKg = 0.;   // weight: buoyant (effective) mass
    std::array<std::int32_t, 8> nodes{};
    // Runtime links use stable slots; nodes[] and the order of pieces stay dense and canonical for arithmetic.
    std::int32_t slot = -1;
    std::vector<std::pair<int, std::int32_t>> links;   // (positive axis, neighbour slot)
    unsigned farFaces = 0, slidingFaces = 0, tiedFaces = 0;
    struct Bond {
        std::int64_t cell;
        int face;
        std::array<double,8> area{};  // mm² lumped at nodes of this piece
        bool slide = false;   // on the field only: a sliding support, along the normal
    };
    std::vector<Bond> bonds;
    // S16 coupling: faces on an intact interface with the partner region, and per face (2 axis + side) the four
    // face-corner weights (integral of the corner's shape function over the coupled area, mm^2; empty when none).
    unsigned coupledFaces = 0;
    std::vector<double> coupleW;
    double alpha = 0.;
    std::vector<double> z;            // branches x (24 corner displacements or 8 x 9 material stresses)
};

struct Embedding {
    std::int32_t piece = -1;   // stable slot in defEmb/pialEmb, canonical index in transient queries
    double w[8] = {};
};

// A retained corner sub-sample of a region cell searched for an anatomy row: rest position and embedding.
struct AnatomySample {
    Vec3 X;
    Embedding emb;
};

}  // namespace

struct Soft::Impl {
    static constexpr std::uint64_t LEAD = 4;
    static constexpr std::uint64_t COLLECT = 40;   // ticks between two removals of elements that have left
    static constexpr int LEAVE = 80;               // ASSUMED: ticks in which tissue every tool has left is led back to rest
    static constexpr double RECOVERED_MM = .03;    // ASSUMED: the largest last step to rest that is not seen
    static constexpr double LOADED_MM = 20.;       // ASSUMED: how far from a pressing tool the field belongs to its load
    static constexpr double LOADED_BY_MM = .2;     // ASSUMED: and how far it is displaced by that load
    static constexpr double VISCOUS_S = .1;        // ASSUMED: viscosity of tissue with creep over its shear modulus
    struct Leaving {
        std::int64_t gid;
        std::int32_t age;   // ticks since every tool left it (falling again once it is covered)
        bool out;           // outside the last cover's windows
    };
    std::uint64_t tick = 0;
    double margin = 3.;
    bool rescanPeel = false;
    bool scalarNecks = false;
    bool immediate = false;
    int delayMs = 0;

    struct Region;
    struct Decision {
        std::uint64_t due = 0;
        Vec3 centre, half;
        std::vector<std::int64_t> ids;
        // A cache of the decision. The worker has no pointer to live grid, solver or tissue state.
        std::shared_future<std::shared_ptr<Region>> prepared;
    };
    struct Geometry {
        const SoftRegionInput* in = nullptr;
        int s = 2, m = 8, words = 8;
        std::array<std::int64_t, 3> E{}, NL{};
        hex8::Reference ref;
        bool extendField = false;
        bool sheet = false;
        std::vector<std::int16_t> slot;      // label -> index in in->labels, -1
        std::vector<std::uint8_t> sliding;   // label -> 1 when a sliding label
        std::vector<std::uint8_t> tied;      // label -> 1 when a tied label
        std::vector<std::uint8_t> coupleLabel;   // S16: label -> 1 when a label of the coupled partner (empty: none)
        bool paired = false;
        int couplePartner = -1;                  // S16: index of the coupled partner region
        std::vector<double> muFull;          // per slot, N/mm^2
        std::vector<double> ratios, taus;
        std::array<Vec3, 3> normal{};
        std::array<double, 3> area{}, height{};
        double edgeMax = 0.;
        std::vector<std::pair<std::int64_t, std::int32_t>> pialByElement;   // (gid, pial input index), sorted
        // State (archived with the region; kept here so a worker's prepared copy sees it): source cells of the region
        // whose tied faces were released (elevated).
        std::set<std::int64_t> releasedTies;

    };
    struct SeamPoint {
        Embedding self, partner;
        Vec3 n;  // entering corotated normal, brain to dura
        double area;
        std::int64_t dura, brain;
    };
    struct Region : Geometry {
        Decision pending;
        // The mesh is still the authority. Keys keep the reference elements resident
        // across cover changes, including a restore before the next topology sync.
        std::set<std::pair<std::int64_t,int>> mobile;
        std::set<std::int64_t> pins;
        double friction = 0.;  // derived from the archived attachment law
        bool free_piece(const Piece& p) const {
            return !mobile.empty() && mobile.count({p.gid,p.anchor});
        }
        void include_pins() {
            if (pins.empty()) return;
            std::vector<std::int64_t> ids;
            std::set_union(candidates.begin(), candidates.end(), pins.begin(), pins.end(), std::back_inserter(ids));
            candidates.swap(ids);
        }
        // --- state ---
        std::vector<double> density;         // per slot, kg/m^3
        bool submerged = false;              // immersed in the region's declared fluid (buoyancy)
        double immersed = 1.;                // S5: the immersed share of the fluid's buoyancy (archived, version 8)
        bool settleDue = true;               // settle under the body force when the region next becomes active
        bool atRest = false;                 // u is the settled equilibrium and nothing has acted since
        bool restKept = false;               // derived: this tick's cover change left a resting sheet at rest (failure 6)
        std::vector<std::int64_t> drawn;     // elements that a hold has drawn off their place (``follow_held``, archived with it)
        // S5: the region rests under acting contact rows (``contacts``, with the solve's active flags): the rows it
        // came to rest with, unchanged since (``rowsReplaced`` false). Both archived (version 7).
        bool restHeld = false;
        bool rowsReplaced = false;           // rows other than the resting ones were set since the last tick
        // S5 (archived, version 9): the region came to rest under rows made from the field before its last step; the
        // next rows, made from the rest field itself, are taken as its resting rows once (they differ from those by
        // the last step's travel, at most REST_MM), and from then on come back unchanged while nothing moves.
        bool restAdopt = false;
        double settleMaxMm = 0.;             // the last settle: largest nodal displacement and fixed-point passes
        std::int32_t settlePasses = 0;
        double settleMs = 0.;                // derived (wall time of the last settle; not archived)
        double settleStalledMm = 0.;         // derived: the last pass's change when the settle stopped without progress
        // A material corner is the key, a retained obstacle face is its partner.
        // The last converged set survives topology installs. Never reuse a removed target.
        struct Face { std::int64_t target; unsigned side; bool active; };
        std::map<std::int64_t, Face> pairs;
        std::vector<std::pair<std::int64_t, Face>> trialPairs;
        Pool* lane = nullptr;   // derived: the threads of a solve that runs beside another region's
        std::int32_t anatomyRows = 0, anatomyActive = 0;   // derived: this tick's rows against static anatomy
        std::size_t firstAnatomyRow = std::numeric_limits<std::size_t>::max();   // derived: where they start in ``contacts``
        double anatomyPenetrationMm = 0., anatomyForceN = 0., anatomyMs = 0.;
        bool declared = false, automatic = false;
        Vec3 centre, half;
        std::vector<Piece> pieces;           // canonical (gid, anchor)
        wall::Table<std::uint64_t> groupByElement{};
        std::vector<std::pair<std::int32_t, std::int32_t>> pieceGroups;
        std::vector<std::int64_t> nodeLattice;
        std::vector<std::int64_t> nodeRep;   // the lowest slot (piece * 8 + corner) of the node
        std::vector<double> u, v;            // 3 per node
        std::map<std::int64_t, PointLoad> loads;
        std::map<std::int64_t, HoldSpring> holds;
        std::map<int, HoldLimit> limits;     // derived: of this tick's holds
        std::map<std::int64_t, DirichletRow> dirichlet;
        std::vector<ContactRow> contacts;
        ExposureLedger exposure;
        std::uint64_t unconverged = 0, fallbackTicks = 0, rejectedSettles = 0;
        // Diagnostics of this tick's failure policy (derived, never archived).
        std::int32_t tickColdRestarts = 0;
        bool tickSettleRejected = false, tickStallAccepted = false, awakeAfterRejection = false;
        // Field revision 1, on the fine cover: the force through its edge by lattice point, and where the field was at the last
        // solve (both state); the field's displacement at every node (derived).
        struct NodeForce { std::int64_t lattice, sample; double firm; Vec3 force; };   // N, by lattice point
        std::vector<NodeForce> pull;
        std::vector<double> seen, under;
        // On the field: the load left of its weight (N, 3 per node) and the forces at the old rim of a grown box (both state); what the cover
        // stands for (derived each tick, soft_field.hpp).
        bool isField = false;
        std::vector<double> load;
        std::vector<NodeForce> rim;
        std::vector<double> share, nodeShare, hat, outer, loose, firm;
        std::vector<std::vector<double>> history;   // the last solutions (newest first), 3 per node: the warm start

        // --- derived ---
        std::vector<M3> solvedRot;              // exact polar rotations at the trial displacement
        std::vector<std::size_t> overstretched;   // derived by exposure for this tick alone
        std::vector<std::int64_t> supportDirty;  // newly exposed or covered faces during preparation
        std::vector<std::int64_t> candidates;   // box elements, sorted
        bool heldOut = false;           // (derived) the last cover kept loaded elements outside its windows
        std::vector<Leaving> leaving;   // failure 7: elements that left the cover displaced, sorted by gid
        std::optional<Vec3> support;    // failure 7: where the far field's support is centred, on its way to ``centre``
        Vec3 support_centre() const { return support.value_or(centre); }
        // S5 (derived): the inputs of the last ``cover`` that left the candidates unchanged; the same inputs and the
        // same grid (no edit since) give the same candidates again, so the call is skipped.
        struct CoverKey {
            bool known = false;
            std::vector<Capsule> tools, ahead;
            Vec3 centre, half;
            double margin = 0.;
            std::int64_t maxElements = 0;
            std::uint64_t grid = 0;
            std::vector<std::int64_t> result;
        } coverKey;
        // S5 (derived): the cover's emptiness of elements (retained, unowned region material), valid for the grid at
        // ``emptyRevision``; edits invalidate the elements of their cells through the grid's journal.
        // (derived) The elements that edits have reached, and the sample bits they had before any: what ``necks`` looks at.
        std::map<std::int64_t, std::vector<std::uint64_t>> cutElements;
        std::uint64_t cutRevision = ~std::uint64_t(0);
        bool reindexCuts = false;  // a new cover needs the edited elements, even with unchanged masks
        // (derived) What slanting cuts have left joined at each of them; an element without an entry is looked at when needed.
        struct SlantNeck {
            int faces = 0;                                        // sample faces that still join the two sides
            double section = 0.;                                  // of one element across the neck, in sample faces
            Vec3 across;                                          // unit normal of the neck
            std::vector<std::int64_t> elements;                   // that it touches
            std::vector<std::pair<std::int64_t, int>> samples;    // (cell, sub-sample) of the side with fewer at it
        };
        std::map<std::int64_t, std::vector<SlantNeck>> slantNecks;
        std::unordered_map<std::int64_t, bool> emptyCache;
        std::shared_ptr<const std::vector<std::int32_t>> elsewhere;   // see build_elsewhere (soft_anatomy.hpp)
        std::uint64_t emptyRevision = 0;
        // S5 (derived, from the immutable labels): one bit per element of the lattice that holds a cell of the region's
        // labels. An element without one is empty for ever (edits only clear), so the cover never needs to test it.
        std::vector<std::uint64_t> labelBits;
        bool topoValid = false, fullCheck = true;
        // Derived, one sync only. A peel releases bonds without changing any material masks.
        std::vector<std::int64_t> peelCover;
        std::int64_t elements = 0;
        std::uint64_t syncedRevision = 0;
        std::optional<std::uint64_t> restoredAt;  // first scan must also see edits since restore
        std::vector<std::int32_t> pieceIndex;   // stable slot -> canonical index (-1 if freed)
        std::vector<std::int32_t> nodeSlot;     // canonical index -> stable slot
        // Incident (piece slot, corner) pairs in canonical order for exact local support sums.
        std::vector<std::vector<std::pair<std::int32_t, int>>> incident;
        std::vector<Vec3> nodeRest;
        std::vector<double> robin;              // per node, N/mm
        std::vector<M3> slide;                  // per node
        std::vector<M3> couple;                 // S16: per node, the coupling spring (N/mm), not scaled by memory
        std::vector<Vec3> target;
        std::vector<SeamPoint> seam;  // paired trial only, in the same order on the two sides
        std::set<std::pair<std::int64_t,std::int64_t>> represented;
        std::vector<double> coupleRhs;          // S16: per node, sum of K u_partner this step (N)
        std::vector<Vec3> coupleSeen;           // S16 (archived): partner displacements at the last solve, canonical order
        std::vector<double> nodeFirm;   // the retained stiffness round a node
        std::vector<double> nodeMassKg, nodeWeightKg;
        std::vector<std::int32_t> component;    // per node
        std::vector<std::uint8_t> componentStatic;   // supported by far field or sliding
        std::vector<std::vector<std::int32_t>> compPieces, compNodes;   // per component, ascending
        bool embValid = false;
        std::vector<std::int32_t> pialIndex;    // into the scene's pial input
        std::vector<Embedding> pialEmb;
        std::vector<std::int64_t> defCell;      // ascending
        std::vector<Embedding> defEmb;
        // published (never state)
        bool publishedBasis = false;   // current embedding and node numbering were last published together
        std::vector<double> publishedField;
        std::vector<std::int64_t> pubPialKeys;
        std::vector<std::array<std::uint32_t, 4>> pubPialRows;
        std::vector<std::int64_t> pubDefKeys;
        std::vector<std::array<double, 3>> pubDefRows;
        std::vector<std::int64_t> pubNodeKeys, pubPieceKeys;
        std::vector<std::array<std::uint32_t, 3>> pubNodeRows;
        std::vector<std::array<std::uint32_t, 25>> pubPieceRows;
        RegionReport report;
        ContactTrace trace;
        std::int64_t added = 0, removed = 0, dropped = 0;
        double fringeMs = 0., prepareMs = 0., waitMs = 0.;
        bool installed = false, late = false, preparedGraph = false;
        bool pendingTopologyChange = false;   // external sync since the previous step
        std::vector<M3> rot;   // scratch
        std::shared_ptr<softsolve::Solver> solver = std::make_shared<softsolve::Solver>();
        softsolve::FactorSchedule schedule;
        softsolve::FactorStats discarded;
        bool solverTopo = false;                    // the solver's topology matches the pieces
    };

    std::shared_ptr<const Scene> scene;
    std::vector<Region> regions;
    bool traceContacts = false;
    bool publicationMap = false, reprojectFields = false;
    static constexpr std::size_t HISTORY = 4;
    static constexpr std::size_t PIECE_CHUNK = 64;   // pieces per task (fixed: never derived from the worker count)
    static constexpr std::size_t ANATOMY_CHUNK = 16;

    // ---------------------------------------------------------------------------------------------- lattice helpers

#include "soft_mesh.hpp"

#include "soft_supports.hpp"

#include "soft_prepare.hpp"

#include "soft_linear.hpp"

#include "soft_slide.hpp"
#include "soft_step.hpp"

#include "soft_rest.hpp"

#include "soft_anatomy.hpp"

#include "soft_field.hpp"

#include "soft_coupling.hpp"

// ===================================================================================================== scene inputs

void check_soft_input(const SoftSceneInput& soft, const std::vector<std::uint16_t>& labels,
                      const std::vector<std::uint16_t>& declared) {
    (void)labels;
    if (soft.contactRevision != 1 && soft.contactRevision != 4) invalid("contact revision");
    if (soft.solverRevision < 1 || soft.solverRevision > 6) invalid("solver revision");
    if (soft.couplingRevision && (*soft.couplingRevision < 1 || *soft.couplingRevision > 3)) invalid("coupling revision");
    for (const auto k : {soft.couplingNormalNPerMm3, soft.couplingTangentialNPerMm3})
        if (k && (soft.couplingRevision.value_or(1) == 1 || !(*k > 0.) || !std::isfinite(*k))) invalid("coupling stiffness");
    if (soft.failureRevision > 10) invalid("failure revision");
    const bool nonlinear = std::any_of(soft.regions.begin(), soft.regions.end(), [](const auto& g) { return g.ogden(); });
    if (soft.solverRevision >= 5 && !nonlinear)
        invalid("solver " + std::to_string(soft.solverRevision) + " requires an Ogden region");
    if (soft.solverRevision >= 2 && soft.solverRevision <= 4 && nonlinear)
        invalid("solver revisions 2 to 4 require the linear law");
    const auto known = [&](std::uint16_t l) { return std::binary_search(declared.begin(), declared.end(), l); };
    for (std::size_t r = 0; r < soft.regions.size(); ++r) {
        const auto& g = soft.regions[r];
        if (g.name.empty()) invalid("region without a name");
        for (std::size_t q = 0; q < r; ++q)
            if (soft.regions[q].name == g.name) invalid("duplicate region " + g.name);
        if (g.labels.empty()) invalid("region " + g.name + " has no labels");
        if (!g.ogden() && g.materialLaw != "linear-corotational") invalid("unknown materialLaw");
        if (g.ogdenAlpha.size() != (g.ogden() ? g.labels.size() : 0)) invalid("one exponent per Ogden label");
        for (double alpha : g.ogdenAlpha)
            if (!std::isfinite(alpha) || alpha == 0. || std::signbit(alpha) != std::signbit(g.ogdenAlpha.front()))
                invalid("Ogden exponents must be finite, nonzero and of one sign per region");
        if (g.youngPa.size() != g.labels.size()) invalid("region " + g.name + ": one modulus per label");
        for (std::size_t i = 0; i < g.labels.size(); ++i) {
            if (!g.labels[i] || (i && g.labels[i - 1] >= g.labels[i]) || !known(g.labels[i]))
                invalid("region " + g.name + ": labels must be distinct, ascending and declared");
            if (!std::isfinite(g.youngPa[i]) || g.youngPa[i] <= 0.) invalid("region " + g.name + ": modulus");
        }
        for (std::size_t i = 0; i < g.slidingLabels.size(); ++i)
            if (!g.slidingLabels[i] || (i && g.slidingLabels[i - 1] >= g.slidingLabels[i]) ||
                std::binary_search(g.labels.begin(), g.labels.end(), g.slidingLabels[i]))
                invalid("region " + g.name + ": sliding labels");
        if (g.peelRevision == 2) {
            if (g.tiedLabels.empty() || !(g.peelEnergyNPerMm > 0.) || !std::isfinite(g.peelEnergyNPerMm) ||
                !(g.peelStiffnessNPerMm3 > 0.) || !std::isfinite(g.peelStiffnessNPerMm3))
                invalid("region " + g.name + ": peel requires supports, positive energy and stiffness");
        } else if (g.peelRevision != 1 || g.peelEnergyNPerMm != 0. || g.peelStiffnessNPerMm3 != 0.)
            invalid("region " + g.name + ": peel declaration");
        for (std::size_t i = 0; i < g.tiedLabels.size(); ++i)
            if (!g.tiedLabels[i] || (i && g.tiedLabels[i - 1] >= g.tiedLabels[i]) ||
                std::binary_search(g.labels.begin(), g.labels.end(), g.tiedLabels[i]) ||
                std::binary_search(g.slidingLabels.begin(), g.slidingLabels.end(), g.tiedLabels[i]))
                invalid("region " + g.name + ": tied labels");
        if (!(g.poissonRatio > -1.) || !(g.poissonRatio < .5)) invalid("region " + g.name + ": Poisson ratio");
        for (const auto& [ratio, tau] : g.prony)
            if (!std::isfinite(ratio) || ratio < 0. || !std::isfinite(tau) || tau <= 0.) invalid("region " + g.name + ": prony");
        if (g.cellsPerElement != 1 && g.cellsPerElement != 2 && g.cellsPerElement != 4)
            invalid("region " + g.name + ": cellsPerElement must be 1, 2 or 4");
        for (double v : {g.robinCoefficient, g.slidingPenaltyRatio, g.tiedPenaltyRatio, g.contusionStrain, g.contusionDoseStrainSeconds, g.tensileTearStrain, g.viscositySeconds,
                         g.immersionDensityKgPerM3})
            if (!std::isfinite(v) || v < 0.) invalid("region " + g.name + ": law constants");
    }
    if (soft.pial.ijk.size() != soft.pial.vertices.size() * 3) invalid("pial: three coordinates per vertex");
    for (std::size_t i = 0; i < soft.pial.vertices.size(); ++i) {
        if (i && soft.pial.vertices[i - 1] >= soft.pial.vertices[i]) invalid("pial: vertices must ascend");
        for (int a = 0; a < 3; ++a)
            if (!std::isfinite(soft.pial.ijk[3 * i + static_cast<std::size_t>(a)])) invalid("pial: coordinates");
    }
}

void write_soft_input(Writer& w, const SoftSceneInput& soft) {
    // Version 2 carries the gravity inputs (immersion fluid); a scene without them keeps its version 1 digest.
    bool layered = false;
    for (const auto& g : soft.regions) layered |= g.immersionDensityKgPerM3 != 0. || !g.tiedLabels.empty();
    const bool nonlinear = std::any_of(soft.regions.begin(), soft.regions.end(), [](const auto& g){ return g.ogden(); });
    const bool peel = std::any_of(soft.regions.begin(), soft.regions.end(), [](const auto& g){ return g.peelRevision == 2; });
    const auto mark = w.begin("soft", peel ? 4 : (nonlinear ? 3 : (layered ? 2 : 1)));
    if (peel) w.boolean(nonlinear);
    w.u64(soft.regions.size());
    for (const auto& g : soft.regions) {
        w.str(g.name);
        w.u64(g.labels.size());
        for (std::size_t i = 0; i < g.labels.size(); ++i) {
            w.u32(g.labels[i]);
            w.f64(g.youngPa[i]);
        }
        w.f64(g.poissonRatio);
        w.u64(g.prony.size());
        for (const auto& [ratio, tau] : g.prony) {
            w.f64(ratio);
            w.f64(tau);
        }
        w.f64(g.robinCoefficient);
        w.f64(g.slidingPenaltyRatio);
        w.u64(g.slidingLabels.size());
        for (auto l : g.slidingLabels) w.u32(l);
        w.u32(static_cast<std::uint32_t>(g.cellsPerElement));
        w.f64(g.contusionStrain);
        w.f64(g.contusionDoseStrainSeconds);
        w.f64(g.tensileTearStrain);
        w.str(g.provenanceJson);
        if (nonlinear) {
            w.str(g.materialLaw);
            for (double a : g.ogdenAlpha) w.f64(a);
        }
        if (layered || nonlinear) {
            w.f64(g.immersionDensityKgPerM3);
            w.f64(g.tiedPenaltyRatio);
            w.u64(g.tiedLabels.size());
            for (auto l : g.tiedLabels) w.u32(l);
        }
        if (peel) {
            w.u32(g.peelRevision);
            w.f64(g.peelEnergyNPerMm);
            w.f64(g.peelStiffnessNPerMm3);
        }
    }
    w.u64(soft.pial.vertices.size());
    for (std::size_t i = 0; i < soft.pial.vertices.size(); ++i) {
        w.u32(soft.pial.vertices[i]);
        for (int a = 0; a < 3; ++a) {
            std::uint32_t bits;
            std::memcpy(&bits, &soft.pial.ijk[3 * i + static_cast<std::size_t>(a)], 4);
            w.u32(bits);
        }
    }
    for (const auto& g : soft.regions) if (g.viscositySeconds > 0.) {
        w.str("viscositySeconds " + g.name);
        w.f64(g.viscositySeconds);
    }
    if (soft.contactRevision != 1) {
        w.str("contactRevision");
        w.u32(soft.contactRevision);
    }
    if (soft.solverRevision != 1) {   // S8: only a declared revision enters the digest
        w.str("solverRevision");
        w.u32(soft.solverRevision);
    }
    if (soft.couplingRevision) {
        w.str("couplingRevision");
        w.u32(*soft.couplingRevision);
        if (soft.couplingNormalNPerMm3) { w.str("couplingNormalNPerMm3"); w.f64(*soft.couplingNormalNPerMm3); }
        if (soft.couplingTangentialNPerMm3) { w.str("couplingTangentialNPerMm3"); w.f64(*soft.couplingTangentialNPerMm3); }
    }
    if (soft.failureRevision != 0) {   // likewise a declared failure policy
        w.str("failureRevision");
        w.u32(soft.failureRevision);
    }
    w.end(mark);
}

// ============================================================================================================ Soft

Soft::Impl::Region Soft::Impl::make_region(const SoftRegionInput& g) const {
        const auto* input = scene->soft();
        const auto& affine = scene->affine();
        Region R;
        R.in = &g;
        R.extendField = input->solverRevision == 6 && g.ogden();
        R.s = g.cellsPerElement;
        R.m = 4 * R.s;
        R.words = std::max(1, R.m * R.m * R.m / 64);
        for (int a = 0; a < 3; ++a) {
            R.E[static_cast<std::size_t>(a)] = (scene->shape()[static_cast<std::size_t>(a)] + R.s - 1) / R.s;
            R.NL[static_cast<std::size_t>(a)] = R.E[static_cast<std::size_t>(a)] + 1;
        }
        M3 edges{};
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j) edges[static_cast<std::size_t>(3 * i + j)] = affine[static_cast<std::size_t>(4 * i + j)] * R.s;
        R.ref = hex8::make_reference(edges);
        Vec3 col[3];
        for (int a = 0; a < 3; ++a) {
            col[a] = {edges[static_cast<std::size_t>(a)], edges[static_cast<std::size_t>(3 + a)], edges[static_cast<std::size_t>(6 + a)]};
            R.edgeMax = std::max(R.edgeMax, norm(col[a]));
        }
        for (int a = 0; a < 3; ++a) {
            const Vec3 n = cross(col[(a + 1) % 3], col[(a + 2) % 3]);
            R.area[static_cast<std::size_t>(a)] = norm(n);
            R.normal[static_cast<std::size_t>(a)] = n * (1. / R.area[static_cast<std::size_t>(a)]);
            R.height[static_cast<std::size_t>(a)] = R.ref.volume / R.area[static_cast<std::size_t>(a)];
        }
        R.slot.assign(65536, -1);
        R.sliding.assign(65536, 0);
        R.tied.assign(65536, 0);
        for (auto l : g.tiedLabels) R.tied[l] = 1;
        for (std::size_t i = 0; i < g.labels.size(); ++i) {
            R.slot[g.labels[i]] = static_cast<std::int16_t>(i);
            R.muFull.push_back(g.youngPa[i] / (2. * (1. + g.poissonRatio)) * 1e-6);
        }
        for (auto l : g.slidingLabels) R.sliding[l] = 1;
        for (const auto& [ratio, tau] : g.prony) {
            R.ratios.push_back(ratio);
            R.taus.push_back(tau);
        }
        // Densities from the scene's label table (``densityKgPerM3``); a label without one is massless (the
        // quasi-static law). The region starts immersed when it declares a fluid.
        R.density.assign(g.labels.size(), 0.);
        for (std::size_t i = 0; i < g.labels.size(); ++i)
            for (const auto& entry : scene->label_table())
                if (entry.label == g.labels[i])
                    for (const auto& [key, value] : entry.properties)
                        if (key == "densityKgPerM3") {
                            if (!std::isfinite(value) || value < 0.) invalid("density of label " + std::to_string(entry.label));
                            R.density[i] = value;
                        }
        R.submerged = g.immersionDensityKgPerM3 > 0.;
        for (std::size_t v = 0; v < input->pial.vertices.size(); ++v) {
            const Vec3 vox{double(input->pial.ijk[3 * v]), double(input->pial.ijk[3 * v + 1]), double(input->pial.ijk[3 * v + 2])};
            const double q[3] = {(vox.x + .5) / R.s, (vox.y + .5) / R.s, (vox.z + .5) / R.s};
            // Every element the vertex may embed in (a vertex on an element face also belongs to the one below).
            for (int option = 0; option < 8; ++option) {
                std::int64_t e[3];
                bool ok = true;
                for (int a = 0; a < 3 && ok; ++a) {
                    const bool back = (option >> a) & 1;
                    const double f = std::floor(q[a]);
                    if (back && q[a] != f) ok = false;
                    e[a] = static_cast<std::int64_t>(f) - (back ? 1 : 0);
                    ok = ok && e[a] >= 0 && e[a] < R.E[static_cast<std::size_t>(a)];
                }
                if (ok) R.pialByElement.emplace_back(gid_of(R, e[0], e[1], e[2]), static_cast<std::int32_t>(v));
            }
        }
        std::sort(R.pialByElement.begin(), R.pialByElement.end());
        return R;
}

// The input of the field under the brain's cover.
Soft::Impl::Region Soft::Impl::field_region() {
    const auto& regions = scene->soft()->regions;
    fieldOver = 0;
    while (fieldOver < regions.size() && regions[fieldOver].name != "brain") ++fieldOver;
    if (fieldOver == regions.size()) invalid("field 1 lies under a brain region");
    if (!fieldInput) {
        fieldInput = std::make_shared<SoftRegionInput>(regions[fieldOver]);
        fieldInput->name = "brain.field";
        fieldInput->cellsPerElement = std::max(FIELD_CELLS, 2 * fieldInput->cellsPerElement);
        fieldInput->peelRevision = 1;
        fieldInput->carriesWeight = true;
        fieldInput->peelEnergyNPerMm = fieldInput->peelStiffnessNPerMm3 = 0.;
    }
    auto F = make_region(*fieldInput);
    F.isField = true;
    return F;
}

Soft::Soft(std::shared_ptr<const Scene> scene, const MaterialGrid* grid)
    : scene_(std::move(scene)), grid_(grid), impl_(std::make_unique<Impl>()) {
    const auto* input = scene_->soft();
    if (!input) invalid("the scene has no soft-tissue input");
    impl_->scene = scene_;
    {
        const auto& a = scene_->affine();
        M3 ata{};
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j)
                for (int r = 0; r < 3; ++r)
                    ata[static_cast<std::size_t>(3 * i + j)] += a[static_cast<std::size_t>(4 * r + i)] * a[static_cast<std::size_t>(4 * r + j)];
        double lam[3];
        hex8::sym_eigen(ata, lam);
        impl_->sigmaMin = std::sqrt(std::max(0., lam[0]));
    }
    // Read once per world, outside the tick. This execution choice is deliberately absent from the archive.
    if (const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS")) {
        std::string names = "," + std::string(paths) + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        impl_->inlineField = names.find(",soft-inline-field,") != std::string::npos;
        impl_->rescanPeel = names.find(",soft-rescan-peel,") != std::string::npos;
        impl_->scalarNecks = names.find(",soft-scalar-neck-faces,") != std::string::npos;
        impl_->immediate = names.find(",soft-immediate-region,") != std::string::npos;
        impl_->powerBounds = names.find(",soft-power-bounds,") != std::string::npos;
        impl_->fullRounds = names.find(",soft-contact-rounds,") != std::string::npos;
        impl_->anatomyRings = names.find(",soft-anatomy-rings,") != std::string::npos;
        impl_->rebuildNecks = names.find(",soft-rebuild-necks,") != std::string::npos;
        impl_->serialAnatomy = names.find(",soft-serial-anatomy,") != std::string::npos;
        impl_->sizeOrder = names.find(",soft-size-order,") != std::string::npos;
        impl_->serialRegions = names.find(",soft-serial-regions,") != std::string::npos;
        impl_->serialFollow = names.find(",soft-serial-follow,") != std::string::npos;
        impl_->coverCells = names.find(",soft-cover-cells,") != std::string::npos;
        impl_->sizeLanes = names.find(",soft-size-lanes,") != std::string::npos;
        impl_->restoreScanOnly = names.find(",soft-restore-scan-only,") != std::string::npos;
        impl_->fullRebuild = names.find(",soft-full-rebuild,") != std::string::npos;
        impl_->serialCoarseProducts = names.find(",soft-serial-coarse-products,") != std::string::npos;
        impl_->singleBlocks = names.find(",soft-single-blocks,") != std::string::npos;
        impl_->allComponents = names.find(",soft-all-components,") != std::string::npos;
        impl_->separatePasses = names.find(",soft-cycle-passes,") != std::string::npos;
        impl_->separateHistory = names.find(",soft-separate-history,") != std::string::npos;
        impl_->scalarKernels = names.find(",soft-scalar-kernels,") != std::string::npos;
        impl_->serialGaps = names.find(",soft-serial-gaps,") != std::string::npos;
        impl_->serialRanks = names.find(",soft-serial-ranks,") != std::string::npos;
        impl_->fullContactAssembly = names.find(",soft-full-contact-assembly,") != std::string::npos ||
                                     names.find(",soft-round-rebuild,") != std::string::npos;
        impl_->columnSolve = names.find(",soft-column-solve,") != std::string::npos;
        impl_->denseProjection = names.find(",soft-dense-projection,") != std::string::npos;
        impl_->singleGramSchmidt = names.find(",soft-single-gram-schmidt,") != std::string::npos;
        impl_->reprojectFields = names.find(",soft-reproject-fields,") != std::string::npos;
        impl_->publicationMap = names.find(",soft-publication-map,") != std::string::npos;
        impl_->wakeRows = names.find(",soft-wake-rows,") != std::string::npos;
        impl_->rowsAct = names.find(",soft-unheld-rest,") == std::string::npos && !impl_->wakeRows;
        impl_->unrelaxedSettle = names.find(",soft-unrelaxed-settle,") != std::string::npos;
        impl_->auditResidual = names.find(",soft-audit-residual,") != std::string::npos;
        impl_->copyPoints = names.find(",soft-copy-points,") != std::string::npos;
        impl_->faceSearch = names.find(",soft-face-search,") != std::string::npos;
        impl_->repeatRanges = names.find(",soft-repeat-ranges,") != std::string::npos;
        impl_->searchElements = impl_->repeatRanges || names.find(",soft-search-elements,") != std::string::npos;
        impl_->searchSinglePiece = names.find(",soft-search-single-piece,") != std::string::npos;
        impl_->exactRounds2 = names.find(",soft-solver2-exact-rounds,") != std::string::npos;
        impl_->doubleCycle2 = names.find(",soft-solver2-double-cycle,") != std::string::npos;
    }
    if (const char* law = scene_->setting("RESECTIONLAB_NATIVE_FREE_SOFT")) {
        if (std::string(law) == "2") {
            if (input->solverRevision != 1 || input->contactRevision != 1 ||
                std::any_of(input->regions.begin(),input->regions.end(),[](const auto& r){ return r.ogden(); }))
                invalid("free soft 2 requires the linear default solver and contact");
            freeSoft_ = true;
        } else if (std::string(law) != "1" && *law) invalid("free soft revision");
    }
    params_.solverRevision = input->solverRevision;
    params_.contactRevision = input->contactRevision;
    // A new world's failure policy: the scene's declaration, then RESECTIONLAB_NATIVE_FAILURE (1 to 10). Revision 1
    // writes the model archive unwrapped, so its archives load as revision 1 like those of earlier worlds.
    if (input->failureRevision) params_.failureRevision = input->failureRevision;
    if (const char* policy = scene_->setting("RESECTIONLAB_NATIVE_FAILURE"); policy && *policy) {
        const std::string value(policy);
        if (value != "10" && (value.size() != 1 || value[0] < '1' || value[0] > '9')) invalid("failure revision");
        params_.failureRevision = static_cast<std::uint32_t>(std::stoul(value));
    }
    if (const char* delay = std::getenv("RESECTIONLAB_SOFT_PREPARE_DELAY_MS"))
        impl_->delayMs = std::clamp(std::atoi(delay), 0, 10000);
    for (const auto& g : input->regions) {
        nonlinear_ |= g.ogden();
        impl_->regions.push_back(impl_->make_region(g));
    }
    if (const char* field = scene_->setting("RESECTIONLAB_NATIVE_FIELD"); field && *field) {
        const bool brain = std::any_of(input->regions.begin(), input->regions.end(), [](const auto& g) { return g.name == "brain"; });
        if (std::string(field) == "1" && brain) {
            auto params = params_;
            params.fieldRevision = 1;
            set_parameters(params);
        } else if (std::string(field) != "0" && std::string(field) != "1") invalid("field revision");
    }
    if (const char* law = scene_->setting("RESECTIONLAB_NATIVE_SHEET")) {
        if (std::string(law) == "2") {
            auto params = params_;
            params.sheetRevision = 2;
            set_parameters(params);
        } else if (*law && std::string(law) != "1") invalid("sheet revision");
    }
    if (const char* strands = scene_->setting("RESECTIONLAB_NATIVE_STRANDS"); strands && *strands) {
        if (std::string(strands) == "1") {
            auto params = params_;
            params.strandRevision = 1;
            set_parameters(params);
        } else if (std::string(strands) != "0") invalid("strand revision");
    }
    auto revision = input->couplingRevision.value_or(1);
    if (const char* law = scene_->setting("RESECTIONLAB_NATIVE_COUPLING"); law && *law) {
        if (law[0] < '1' || law[0] > '3' || law[1]) invalid("coupling revision");
        revision = region_index("brain") >= 0 && region_index("dura") >= 0 ? law[0]-'0' : 1;
    }
    if (revision != 1) {
        auto params = params_;
        params.couplingRevision = revision;
        params.couplingNormalNPerMm3 = input->couplingNormalNPerMm3.value_or(params.couplingNormalNPerMm3);
        params.couplingTangentialNPerMm3 = input->couplingTangentialNPerMm3.value_or(params.couplingTangentialNPerMm3);
        set_parameters(params);
    }
}

Soft::~Soft() = default;

std::size_t Soft::region_count() const { return impl_->regions.size(); }

int Soft::region_index(const std::string& name) const {
    for (std::size_t r = 0; r < impl_->regions.size(); ++r)
        if (impl_->regions[r].in->name == name) return static_cast<int>(r);
    return -1;
}

namespace {
template <class Regions>
auto& region_at(Regions& regions, int region) {
    if (region < 0 || static_cast<std::size_t>(region) >= regions.size()) invalid("no region " + std::to_string(region));
    return regions[static_cast<std::size_t>(region)];
}
}  // namespace

const SoftRegionInput& Soft::region_input(int region) const { return *region_at(impl_->regions, region).in; }

void Soft::set_parameters(const SoftParameters& p) {
    if (freeSoft_ && (p.lawRevision != 1 || p.contactRevision != 1 || p.solverRevision != 1))
        invalid("free soft 2 requires the default soft law, solver and contact");
    if (p.lawRevision < 1 || p.lawRevision > 4) invalid("law revision");
    if (p.contactRevision != 1 && p.contactRevision != 4) invalid("contact revision");
    // Ogden solvers 5 and 6 belong to the immutable scene (archive 11
    // has no mutable solver field). A live world cannot acquire or lose it.
    if (scene_->soft()->solverRevision >= 5 ? p.solverRevision != scene_->soft()->solverRevision :
        p.solverRevision < 1 || p.solverRevision > 4 || (nonlinear_ && p.solverRevision != 1))
        invalid("solver revision");
    if (p.strandRevision > 1) invalid("strand revision");
    if (p.fieldRevision > 1) invalid("field revision");
    if (p.fieldRevision && (nonlinear_ || p.solverRevision != 1)) invalid("field 1 requires the linear law and solver 1");
    if (p.strandRevision && (nonlinear_ || p.solverRevision != 1)) invalid("strands 1 require the linear law and solver 1");
    if (!(p.tolerance > 0.) || !std::isfinite(p.tolerance)) invalid("tolerance");
    if (p.maxIterations < 1 || p.contactRounds < 1 || p.maxElements < 1) invalid("iteration limits");
    if (p.workers < 1 || p.workers > 64) invalid("workers (1 to 64)");
    if ((p.failureRevision < 2 || p.failureRevision > 10) &&
        (p.failureRevision != 1 || params_.failureRevision != 1))
        invalid("failure revision");
    if (p.sheetRevision != 1 && p.sheetRevision != 2) invalid("sheet revision");
    if (p.sheetRevision == 2 && (p.solverRevision != 1 || nonlinear_)) invalid("sheet 2 requires linear solver 1");
    if (p.sheetRevision == 2)
        for (const auto& R : impl_->regions)
            if ((R.in->name == "dura" || R.in->name == "scalp") && !R.ratios.empty())
                invalid("sheet 2 requires elastic dura and scalp");
    if (p.couplingRevision < 1 || p.couplingRevision > 3) invalid("coupling revision");
    if (p.couplingRevision >= 2 && (nonlinear_ || freeSoft_ || p.lawRevision != 1 || p.solverRevision != 1 ||
                                    p.contactRevision != 1))
        invalid(p.couplingRevision == 2 ? "coupling 2 requires the linear law 1, solver 1, contact 1 and no free soft" :
                                          "coupling 3 requires the linear law 1, solver 1, contact 1 and no free soft");
    if (p.couplingRevision >= 2 && !impl_->scene->sections().empty())
        invalid("coupling " + std::to_string(p.couplingRevision) + " joins whole cells of brain and dura and takes no declared section");
    if (!(p.couplingNormalNPerMm3 > 0.) || !(p.couplingTangentialNPerMm3 > 0.) || !std::isfinite(p.couplingNormalNPerMm3) ||
        !std::isfinite(p.couplingTangentialNPerMm3))
        invalid("coupling stiffness");
    // A change of layer or coupling labels invalidates the cached face tests.
    if (p.lawRevision != params_.lawRevision || p.couplingRevision != params_.couplingRevision)
        for (auto& R : impl_->regions) R.peelCover.clear();
    if (params_.sheetRevision != p.sheetRevision)
        for (auto& R : impl_->regions) Impl::sheet_reference(R,p.sheetRevision);
    if (p.couplingRevision != params_.couplingRevision ||
        (p.couplingRevision >= 2 && (p.couplingNormalNPerMm3 != params_.couplingNormalNPerMm3 ||
                                     p.couplingTangentialNPerMm3 != params_.couplingTangentialNPerMm3)))
        Impl::coupling_labels(impl_->regions, p.couplingRevision, true);
    if (p.couplingRevision!=3) impl_->released.clear();
    impl_->coupleKn = p.couplingRevision >= 2 ? p.couplingNormalNPerMm3 : 0.;
    impl_->coupleKt = p.couplingRevision >= 2 ? p.couplingTangentialNPerMm3 : 0.;
    if ((p.lawRevision >= 4) != (params_.lawRevision >= 4)) Impl::layer_labels(impl_->regions, p.lawRevision >= 4);
    // A rest state is a fixed point of either solver revision: changing only the solver keeps it.
    if (p.lawRevision != params_.lawRevision || p.contactRevision != params_.contactRevision)
        for (auto& R : impl_->regions) R.atRest = R.restHeld = R.restAdopt = false;
    // A resting scalp can have different supports under the new contact geometry.
    if ((p.failureRevision >= 9) != (params_.failureRevision >= 9))
        for (auto& R : impl_->regions)
            if (R.in->name == "scalp") R.atRest = R.restHeld = R.restAdopt = false;
    if (params_.maxElements != p.maxElements)
        for (auto& R : impl_->regions) R.pending = {};
    if (p.failureRevision < 7)
        for (auto& R : impl_->regions) {
            R.leaving.clear();
            R.support.reset();
        }
    if (p.solverRevision != params_.solverRevision)
        for (auto& R : impl_->regions) R.schedule = {};
    impl_->field_take();
    if (p.fieldRevision && impl_->fields.empty()) impl_->fields.push_back(impl_->field_region());
    if (!p.fieldRevision && !impl_->fields.empty()) {
        impl_->grown_join();
        impl_->growing = {};
        impl_->larger.clear();
        impl_->grownIn = 0;
        impl_->fields.clear();
        for (auto& R : impl_->regions) { R.pull.clear(); R.seen.clear(); R.under.clear(); }
    }
    params_ = p;
    impl_->maxElements = p.maxElements;
    impl_->pool->set_workers(p.workers);
    impl_->pool->set_permuted(p.permuteTasks);
    const bool lanes = p.workers > 1 && impl_->regions.size() > 1;
    impl_->launch->set_workers(lanes ? 2 : 1);
    impl_->large->set_workers(lanes ? std::min(p.workers, 4) : 1);
    impl_->small->set_workers(lanes && p.workers > 2 ? 2 : 1);
    impl_->large->set_permuted(p.permuteTasks);
    impl_->small->set_permuted(p.permuteTasks);
}

void Soft::set_density(int region, const std::vector<double>& density) {
    auto& R = region_at(impl_->regions, region);
    if (density.size() != R.in->labels.size()) invalid("one density per label");
    for (double v : density)
        if (!std::isfinite(v) || v < 0.) invalid("density");
    R.density = density;
    R.atRest = false;
    for (auto& p : R.pieces) impl_->mass(R, p);
    R.topoValid = false;   // node masses are derived
}

const std::vector<double>& Soft::density(int region) const { return region_at(impl_->regions, region).density; }

bool Soft::has_mobile(int region) const {
    return freeSoft_ && !region_at(impl_->regions,region).mobile.empty();
}

int Soft::mobile_component(int region, Vec3 rest) const {
    const auto& R = region_at(impl_->regions,region);
    const auto e = impl_->embed(R,rest);
    if (e.piece < 0 || !R.free_piece(R.pieces[e.piece])) return -1;
    return R.component[R.pieces[e.piece].nodes[0]];
}

int Soft::mobile_contact(int region, std::size_t row) const {
    return mobile_component(region,region_at(impl_->regions,region).contacts.at(row).rest);
}

bool Soft::resolves(int region, std::int64_t samples) const {
    if (!freeSoft_) return false;
    const auto m = region_at(impl_->regions, region).m;
    return samples >= m*m*m;
}

void Soft::retain(int region, const MaterialGrid& grid, const std::vector<std::int64_t>& cells) {
    auto& R = region_at(impl_->regions, region);
    bool added = false;
    for (auto cell : cells) {
        const auto [i,j,k] = grid.index(cell);
        auto gid = Impl::gid_of(R,i/R.s,j/R.s,k/R.s);
        if (R.pins.insert(gid).second) added = true;
    }
    if (!added) return;
    R.pending = {};
    R.leaving.clear();
    R.declared = true;
    R.include_pins();
    R.fullCheck = R.pendingTopologyChange = true;
    R.atRest = false;
}

void Soft::declare(int region, Vec3 centre, Vec3 half) {
    auto& R = region_at(impl_->regions, region);
    for (double v : {centre.x, centre.y, centre.z, half.x, half.y, half.z})
        if (!std::isfinite(v)) invalid("active box");
    if (half.x < 0. || half.y < 0. || half.z < 0.) invalid("active box half widths");
    R.declared = true;
    R.pending = {};
    R.leaving.clear();
    R.support.reset();
    if (Impl::keeps_state(R, params_)) R.support = centre;
    R.automatic = false;
    R.centre = centre;
    R.half = half;
    impl_->candidates_of(R);
    R.include_pins();
    R.fullCheck = true;
    R.topoValid = false;
}

void Soft::before_hands(World& world, double dt) {
    impl_->tick = world.clock().ticks + 1;
    impl_->field_take();
    if (impl_->traceContacts) for (auto& R : impl_->regions) R.trace = {};
    // At 15 mm/s and 40 Hz this covers 8 * .375 mm. The last installed set may be
    // one interval old when we decide again. The next install takes one more interval.
    impl_->margin = 2 * Impl::LEAD * 15. * dt;
    const auto* material = world.find<MaterialGrid>();
    if (!material) return;
    const auto& grid = *material;
    for (auto& R : impl_->regions) {
        if (!R.pending.due) continue;
        const double start = now_ms();
        if (impl_->sync_region(R, grid)) R.pendingTopologyChange = true;
        if (!R.pending.prepared.valid()) impl_->prepare(R, grid);   // fresh restore
        if (R.pending.due <= impl_->tick) {
            std::vector<std::int64_t> dirty;
            const auto& ids = R.pending.ids;
            std::set_difference(ids.begin(), ids.end(), R.candidates.begin(), R.candidates.end(), std::back_inserter(dirty));
            const auto added = dirty.size();
            std::set_difference(R.candidates.begin(), R.candidates.end(), ids.begin(), ids.end(), std::back_inserter(dirty));
            const auto was = impl_->covered(R);
            impl_->finish(R, grid, params_.failureRevision >= 6);
            impl_->enter_field(R, was);
            R.added = added;
            R.removed = dirty.size() - added;
        }
        R.fringeMs += now_ms() - start;
    }
}

bool Soft::follow(const MaterialGrid& grid, Vec3 centre, Vec3 half, const std::vector<Capsule>& tools, bool moving,
                  const std::vector<Capsule>& ahead, bool placed, bool swept) {
    impl_->maxElements = params_.maxElements;
    const auto follow = [&](Impl::Region& R) {
        if (!moving && R.declared && !R.automatic) return false;
        bool changed = false;
        const double start = now_ms();
        const auto was = impl_->covered(R);
        if (was.on) impl_->field_at(R, impl_->fields[0].u, R.under);
        // Placement or exchange can jump arbitrarily far and has no previous moving cover.
        if (placed || swept) R.pending = {};
        const bool initial = !R.automatic || placed;
        // A reopened world has its displacements but no pieces yet, and the cover asks them which tissue is held aside: a tool
        // exchanged in the first tick let a held flap go.
        const bool reopened = R.automatic && impl_->followHeld && !R.topoValid && !R.candidates.empty();
        if ((!initial || reopened) && R.elements <= params_.maxElements && impl_->sync_region(R, grid)) R.pendingTopologyChange = true;
        if (!R.pending.due) {
            const auto oldCentre = R.centre, oldHalf = R.half;
            R.declared = R.automatic = true;
            R.centre = centre;
            R.half = half;
            if (!R.support && Impl::keeps_state(R, params_)) R.support = centre;
            auto old = std::move(R.candidates);
            const auto same_capsules = [](const std::vector<Capsule>& x, const std::vector<Capsule>& y) {
                return x.size() == y.size() && std::equal(x.begin(), x.end(), y.begin(), [](const Capsule& p, const Capsule& q) {
                    return p.a.x == q.a.x && p.a.y == q.a.y && p.a.z == q.a.z && p.b.x == q.b.x && p.b.y == q.b.y &&
                           p.b.z == q.b.z && p.radius == q.radius;
                });
            };
            auto& key = R.coverKey;
            const bool known = key.known && key.grid == grid.revision() && key.margin == impl_->margin &&
                               key.maxElements == impl_->maxElements && key.centre.x == centre.x && key.centre.y == centre.y &&
                               key.centre.z == centre.z && key.half.x == half.x && key.half.y == half.y && key.half.z == half.z &&
                               same_capsules(key.tools, tools) && same_capsules(key.ahead, ahead) && key.result == old;
            if (known) R.candidates = old;
            else {
                impl_->cover(R, grid, tools, ahead, old, Impl::keeps_state(R, params_));
                R.include_pins();
                key.known = old == R.candidates && R.leaving.empty() && !R.heldOut;
                if (key.known) {
                    key.tools = tools;
                    key.ahead = ahead;
                    key.centre = centre;
                    key.half = half;
                    key.margin = impl_->margin;
                    key.maxElements = impl_->maxElements;
                    key.grid = grid.revision();
                    key.result = old;
                }
            }
            if (old != R.candidates) {
                changed = true;
                if (initial || swept || impl_->immediate || R.elements > params_.maxElements) {
                    std::vector<std::int64_t> dirty;
                    std::set_difference(R.candidates.begin(), R.candidates.end(), old.begin(), old.end(), std::back_inserter(dirty));
                    R.added = dirty.size();
                    std::set_difference(old.begin(), old.end(), R.candidates.begin(), R.candidates.end(), std::back_inserter(dirty));
                    R.removed = dirty.size() - R.added;
                    if (!initial && !impl_->fullRebuild && R.topoValid && !R.fullCheck) {
                        if (impl_->edit(R, grid, {}, std::move(dirty))) {
                            R.restKept = false;
                            R.schedule.invalidate(R.discarded);
                            R.pendingTopologyChange = true;
                        }
                    } else R.fullCheck = true;
                } else {
                    R.pending = {impl_->tick + Impl::LEAD, centre, half, std::move(R.candidates), {}};
                    R.candidates = std::move(old);
                    R.centre = oldCentre;
                    R.half = oldHalf;
                    impl_->prepare(R, grid);
                }
            } else if (norm(centre - oldCentre) > 0. && R.topoValid) {
                for (std::size_t n = 0; n < R.nodeLattice.size(); ++n) impl_->sum_support(R, n);
                // The far-field springs changed: a new equilibrium, except for a sheet that sits still or is held.
                R.atRest = R.atRest && ((params_.failureRevision >= 6 && Impl::still_sheet(R)) || impl_->held_layer(R));
            }
        }
        if (impl_->sync_region(R, grid)) R.pendingTopologyChange = true;
        impl_->enter_field(R, was);
        R.fringeMs += now_ms() - start;
        return changed;
    };
    // The grid and tool paths are fixed for the entire sweep. Each task
    // owns one region, including its mesh, cover cache and pending install.
    // Background preparation has a separate queue and does not use run().
    const auto count = impl_->regions.size();
    if (impl_->serialFollow || impl_->serialRegions || params_.couplingRevision != 1 ||
        count < 2 || impl_->pool->workers() < 2) {
        bool changed = false;
        for (auto& R : impl_->regions) changed |= follow(R);
        return changed;
    }
    std::vector<std::uint8_t> changed(count);
    std::vector<std::exception_ptr> errors(count);
    impl_->pool->run(count, [&](std::size_t i) {
        try { changed[i] = follow(impl_->regions[i]); }
        catch (...) { errors[i] = std::current_exception(); }
    });
    for (const auto& error : errors) if (error) std::rethrow_exception(error);
    return std::find(changed.begin(), changed.end(), 1) != changed.end();
}

void Soft::clear_active(int region) {
    auto& R = region_at(impl_->regions, region);
    R.pending = {};
    R.leaving.clear();
    R.support.reset();
    R.declared = R.automatic = false;
    R.candidates.clear();
    R.include_pins();
    R.fullCheck = true;
    R.topoValid = false;
}

std::vector<std::int64_t> Soft::active(int region) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<std::int64_t> out;
    for (const auto& p : R.pieces)
        if (out.empty() || out.back() != p.gid) out.push_back(p.gid);
    return out;
}

namespace {
void check_vec(const Vec3& v, const char* what) {
    if (!std::isfinite(v.x) || !std::isfinite(v.y) || !std::isfinite(v.z)) invalid(what);
}
}  // namespace

void Soft::set_load(int region, const PointLoad& load) {
    auto& R = region_at(impl_->regions, region);
    R.atRest = false;
    check_vec(load.rest, "load position");
    check_vec(load.force, "load force");
    if (R.holds.count(load.id) || R.dirichlet.count(load.id)) invalid("constraint id in use");
    R.loads[load.id] = load;
}

void Soft::set_hold(int region, const HoldSpring& hold) {
    auto& R = region_at(impl_->regions, region);
    R.atRest = false;
    check_vec(hold.rest, "hold position");
    check_vec(hold.target, "hold target");
    if (!std::isfinite(hold.stiffness) || hold.stiffness < 0.) invalid("hold stiffness");
    if (R.loads.count(hold.id) || R.dirichlet.count(hold.id)) invalid("constraint id in use");
    R.holds[hold.id] = hold;
}

void Soft::set_hold_limit(int region, int id, const HoldLimit& limit) {
    region_at(impl_->regions, region).limits[id] = limit;
}

void Soft::set_dirichlet(int region, const DirichletRow& row) {
    auto& R = region_at(impl_->regions, region);
    R.atRest = false;
    check_vec(row.box.centre, "Dirichlet box");
    check_vec(row.displacement, "Dirichlet displacement");
    if (R.loads.count(row.id) || R.holds.count(row.id)) invalid("constraint id in use");
    R.dirichlet[row.id] = row;
    if (freeSoft_) R.pendingTopologyChange = true;
}

bool Soft::remove(int region, std::int64_t id) {
    auto& R = region_at(impl_->regions, region);
    R.atRest = false;
    if (freeSoft_ && R.dirichlet.count(id)) R.pendingTopologyChange = true;
    return R.loads.erase(id) + R.holds.erase(id) + R.dirichlet.erase(id) > 0;
}

void Soft::set_contacts(int region, const std::vector<ContactRow>& given) {
    auto& R = region_at(impl_->regions, region);
    std::vector<ContactRow> rows = given;
    // Failure 7: a material point that carried load last tick starts in contact, although the tool may have drawn back
    // from it since. Started free, a pressed sheet left the tool in the first round and every other row had to flip twice.
    if (Impl::keeps_state(R, params_)) {
        const auto before = [](Vec3 a, Vec3 b) { return std::tie(a.x, a.y, a.z) < std::tie(b.x, b.y, b.z); };
        std::vector<Vec3> loaded;
        for (const auto& row : R.contacts) if (row.active) loaded.push_back(row.rest);
        std::sort(loaded.begin(), loaded.end(), before);
        for (auto& row : rows) row.active = row.active || std::binary_search(loaded.begin(), loaded.end(), row.rest, before);
    }
    for (const auto& row : rows) {
        check_vec(row.rest, "contact position");
        check_vec(row.normal, "contact normal");
        if (!std::isfinite(row.gap) || !std::isfinite(row.stiffness) || row.stiffness < 0.) invalid("contact row");
        if (std::fabs(norm(row.normal) - 1.) > 1e-9) invalid("contact normal must be a unit vector");
    }
    // Rows alone do not wake a resting region: the step decides whether any of them acts (``rows_quiet``).
    if (impl_->wakeRows && (!rows.empty() || !R.contacts.empty())) R.atRest = false;
    // S5: a region resting under acting rows keeps them (and the solve's active flags) while the same rows come back.
    const bool same = !impl_->wakeRows && !std::any_of(rows.begin(),rows.end(),[](const auto& row){return bool(row.impact);}) && rows.size() == R.contacts.size() &&
                      std::equal(rows.begin(), rows.end(), R.contacts.begin(), [](const ContactRow& a, const ContactRow& b) {
                          return a.rest.x == b.rest.x && a.rest.y == b.rest.y && a.rest.z == b.rest.z && a.normal.x == b.normal.x &&
                                 a.normal.y == b.normal.y && a.normal.z == b.normal.z && a.gap == b.gap && a.stiffness == b.stiffness;
                      });
    if (R.mobile.empty() && R.atRest && R.restHeld && R.restAdopt) {
        R.restAdopt = false;
        R.contacts = rows;
        return;
    }
    if (!same) R.rowsReplaced = true;
    if (same && R.atRest && R.restHeld) return;
    R.contacts = rows;
}

void Soft::sync(World& world) {
    const auto* grid = world.find<MaterialGrid>();
    if (!grid) invalid("the world has no material grid");
    impl_->maxElements = params_.maxElements;
    for (auto& R : impl_->regions) {
        if (impl_->sync_region(R, *grid)) R.pendingTopologyChange = R.report.topologyChanged = true;
    }
}

void Soft::after_hands(World& world, double dt) {
    const auto* grid = world.find<MaterialGrid>();
    if (!grid) return;
    impl_->maxElements = params_.maxElements;
    const Vec3 g = world.gravity();
    const bool coupled = params_.lawRevision >= 4 && impl_->regions.size() > 1;
    auto* rigid = world.find<Rigid>();
    std::vector<std::size_t> priorRows(impl_->regions.size());
    auto prepare = [&](Impl::Region& R) {
        R.tickColdRestarts = 0;
        R.tickSettleRejected = R.tickStallAccepted = false;
        R.overstretched.clear();
        const auto was = R.fullCheck ? impl_->covered(R) : Impl::Covered();
        bool changed = impl_->sync_region(R, *grid) || R.pendingTopologyChange;
        impl_->enter_field(R, was);
        impl_->age_leaving(R);
        if (Impl::keeps_state(R, params_)) impl_->ease_support(R);
        // Pieces that came into the simulation (activation, growth, an edit) and have no support become fragments first.
        if (changed && impl_->adopt_free(world, R, static_cast<int>(&R - impl_->regions.data())))
            changed = impl_->sync_region(R, *grid) || changed;
        // A sliding interface in the original anatomy is no longer
        // a fixed spring to the reference position of a separated piece.
        if (!R.mobile.empty()) {
            for (const auto& p : R.pieces) if (R.free_piece(p)) {
                R.componentStatic[R.component[p.nodes[0]]] = 0;
                for (auto n : p.nodes) R.slide[n] = {};
            }
        }
        bool settled = false;
        if (!impl_->fields.empty() && !impl_->fields[0].declared && static_cast<std::size_t>(&R - impl_->regions.data()) == impl_->fieldOver) {
            impl_->field_open(R, *grid, dt, params_, g);
            impl_->shown = impl_->fields[0].u;
        }
        if (R.pieces.empty()) {
            R.settleDue = true;
            R.pairs.clear();
        }
        else if (!R.paired && R.settleDue) {
            if (impl_->on_field(R)) impl_->field_at(R, impl_->fields[0].u, R.under);
            impl_->settle(R, params_, g, dt, grid);
            settled = R.atRest;   // the settle solved the changed topology
        }
        const auto region = &R-impl_->regions.data();
        priorRows[region] = R.contacts.size();
        const double press = impl_->traceContacts ? now_ms() : 0.;
        if (rigid && !R.pieces.empty()) rigid->press(*this,region,dt,R.contacts);
        if (impl_->traceContacts) R.trace.pressMs = now_ms()-press;
        if (R.contacts.size() != priorRows[region]) {
            R.rowsReplaced = true;
            R.atRest = false;
        }
        impl_->field_under(R);
        return std::make_pair(changed, settled && (R.atRest || !impl_->on_field(R)));
    };
    std::vector<std::pair<bool,bool>> flags;
    std::vector<Impl::Interface> faces;
    const bool paired = params_.couplingRevision == 3 && region_index("brain")>=0 && region_index("dura")>=0;
    bool committedPair=false;
    if (paired) {
        for (auto& R : impl_->regions) flags.push_back(prepare(R));
        const auto b=region_index("brain"), d=region_index("dura");
        auto& B=impl_->regions[b];
        auto& D=impl_->regions[d];
        if (B.settleDue || D.settleDue) {
            impl_->settle_pair(B,D,*grid,g,dt,params_);
            flags[b].second=B.atRest;
            flags[d].second=D.atRest;
        }
        committedPair=impl_->joint(impl_->regions[b],impl_->regions[d],*grid,dt,g,params_,flags[b].first && !flags[b].second,flags[d].first && !flags[d].second);
    }
    if (coupled) {
        for (auto& R : impl_->regions) flags.push_back(prepare(R));
        faces = impl_->interfaces(*grid);
        if (!faces.empty()) impl_->couple(faces, *grid, dt, params_, g);
    }
    const bool weight = g.x != 0. || g.y != 0. || g.z != 0.;
    const auto weighs = [&](const Impl::Region& R) {
        return weight && std::any_of(R.nodeWeightKg.begin(), R.nodeWeightKg.end(), [](double w) { return w != 0.; });
    };
    // A spring or load that is set or removed wakes its region. Where held tissue is followed, one that is left as it is
    // lets the region rest under it.
    const auto unforced = [&](const Impl::Region& R) {
        return ((R.loads.empty() && R.holds.empty()) || impl_->followHeld) && R.dirichlet.empty();
    };
    const auto undisturbed = [&](const Impl::Region& R) {
        return unforced(R) &&
               (R.atRest && R.restHeld ? !R.rowsReplaced : impl_->rows_quiet(R));
    };
    const auto stays = [](const Impl::Region& R, std::pair<bool, bool> f) { return R.atRest && Impl::all_left(R) && (f.second || !f.first || R.restKept); };
    // The step of a region without fragments or bodies pressing on it reads and writes that region alone.
    const auto solve = [&](Impl::Region& R) {
        R.atRest = R.restHeld = R.restAdopt = false;
        const auto external = R.contacts.size();
        if (weighs(R) && impl_->bears(R)) impl_->anatomy_rows(R, *grid, dt, params_);
        impl_->step(R, dt, params_, g);
        impl_->finish_anatomy(R, external);
    };
    // Solve independent regions together. Only the first may have been edited:
    // fragments a later region frees could be what an earlier one rests against.
    std::vector<std::uint8_t> solvedHere(impl_->regions.size(), 0);
    bool together = !paired && !coupled && params_.couplingRevision == 1 && impl_->rowsAct && !impl_->serialRegions &&
                    impl_->launch->workers() > 1;
    for (std::size_t i = 0; together && i < impl_->regions.size(); ++i) {
        auto& R = impl_->regions[i];
        if (i && impl_->sync_region(R, *grid)) R.pendingTopologyChange = true;
        together = !(R.settleDue && !R.pieces.empty()) && !(i && R.pendingTopologyChange);
    }
    if (together) {
        const auto revision = grid->revision();
        std::vector<Impl::Region*> busy;
        for (auto& R : impl_->regions) {
            flags.push_back(prepare(R));
            together = R.mobile.empty() && R.contacts.size() == priorRows[flags.size() - 1] && grid->revision() == revision;
            if (!together) break;
            if (!R.pieces.empty() && !(stays(R, flags.back()) && undisturbed(R))) busy.push_back(&R);
        }
        if (together && busy.size() > 1) {
            // A small sheet changing its contact set can need many more products
            // than the larger region next to it. Estimate the work from the last
            // solve. Components share a matrix pass, so use the longest count in
            // each round. A missing report after restore only affects scheduling.
            const auto work = [&](const Impl::Region* r) {
                if (impl_->sizeLanes || impl_->sizeOrder) return static_cast<std::size_t>(r->elements);
                const auto& counts = r->report.roundIterations;
                const auto passes = std::accumulate(counts.begin(), counts.end(), std::size_t{1});
                return r->nodeLattice.size() * passes;
            };
            std::stable_sort(busy.begin(), busy.end(), [&](auto* a, auto* b) { return work(a) > work(b); });
            std::exception_ptr failed[2];
            impl_->oneLaneDone.store(false, std::memory_order_relaxed);
            for (auto* R : busy) R->lane = (R == busy[0] ? impl_->large : impl_->small).get();
            impl_->launch->run(2, [&](std::size_t t) {
                try {
                    if (!t) solve(*busy[0]);
                    else for (std::size_t i = 1; i < busy.size(); ++i) solve(*busy[i]);
                } catch (...) { failed[t] = std::current_exception(); }
                // From here only the other lane can submit another job.
                if (!impl_->sizeLanes) impl_->oneLaneDone.store(true, std::memory_order_release);
            });
            for (auto* R : busy) {
                R->lane = nullptr;
                solvedHere[static_cast<std::size_t>(R - impl_->regions.data())] = 1;
            }
            for (auto& f : failed) if (f) std::rethrow_exception(f);
        }
    }
    for (auto& R : impl_->regions) {
        const auto at = static_cast<std::size_t>(&R - impl_->regions.data());
        if (at == flags.size()) flags.push_back(prepare(R));
        const bool changed = flags[at].first;
        const bool solved = (committedPair && R.paired) || std::any_of(faces.begin(), faces.end(), [&](const auto& f) {
            return f.hard == &R || f.soft == &R;
        });
        // S5: a region resting under acting rows stays at rest while exactly those rows come back (a still tool on a
        // resting field): the step from the rest state under the same constraints returns it, as under its weight.
        const bool unloaded = unforced(R);
        // S16: the partner's field at the coupled corners against the field the last solve used. A resting region
        // wakes when the partner moved there by more than the rest travel (REST_MM) or the coupled set changed.
        std::vector<Vec3> seen;
        bool coupleWake = false;
        double coupleTravel = 0., coupleMs = 0.;
        const bool coupledRegion = !R.paired && R.couplePartner >= 0 && !R.coupleLabel.empty() && !R.pieces.empty();
        if (coupledRegion) {
            const double begin = now_ms();
            impl_->coupling_targets(R, impl_->regions[static_cast<std::size_t>(R.couplePartner)], &seen);
            if (seen.size() != R.coupleSeen.size()) coupleWake = true;
            else
                for (std::size_t i = 0; i < seen.size(); ++i)
                    coupleTravel = std::max({coupleTravel, std::fabs(seen[i].x - R.coupleSeen[i].x),
                                             std::fabs(seen[i].y - R.coupleSeen[i].y), std::fabs(seen[i].z - R.coupleSeen[i].z)});
            coupleWake = coupleWake || coupleTravel > Impl::REST_MM;
            coupleMs = now_ms() - begin;
        }
        const bool quiet = !coupleWake && undisturbed(R);
        const bool resting = !solvedHere[at] && stays(R, flags[at]) && quiet;
        R.rowsReplaced = false;
        if (solved) {
            // The coupled sweep already committed this region.
        } else if (resting) {
            // The settled equilibrium with nothing acting: the step would return it (to the solve's tolerance).
            const double peak = R.report.maxDisplacementMm;
            R.report = RegionReport();
            R.report.region = R.in->name;
            R.report.materialLaw = R.in->materialLaw;
            R.report.solved = true;
            R.report.elements = R.elements;
            R.report.pieces = static_cast<std::int64_t>(R.pieces.size());
            R.report.nodes = static_cast<std::int64_t>(R.nodeLattice.size());
            R.report.maxDisplacementMm = peak;
            // Rows present but not acting carry no force (the contact and cutting families read one per row); rows the
            // region rests under carry the force they carry in the resting field.
            R.report.contactForces.assign(R.contacts.size(), 0.);
            if (R.restHeld) impl_->rest_forces(R);
            // At rest the anatomy rows carry what they carried at the settle.
            R.report.anatomyRows = R.anatomyRows;
            R.report.anatomyActive = R.anatomyActive;
            R.report.anatomyPenetrationMm = R.anatomyPenetrationMm;
            R.report.anatomyForceN = R.anatomyForceN;
        } else {
            const auto external = R.contacts.size();
            const bool weighty = weighs(R);
            if (!solvedHere[at]) R.atRest = R.restHeld = R.restAdopt = false;
            if (solvedHere[at]) {
                // Solved beside the other regions above.
            } else if (!R.mobile.empty()) {
                R.friction = world.find<Attach>()->parameters().friction;
                const double begin = now_ms();
                std::unique_ptr<Impl::Checkpoint> starting;
                if (params_.failureRevision >= 2) starting = std::make_unique<Impl::Checkpoint>(R,true);
                impl_->advance_free(R,*grid,dt,g,params_);
                if (starting && !R.report.converged) starting->undo(R,true);
                R.report.stepMs = now_ms()-begin;
            } else if (const auto prior = priorRows[at]; !(rigid && rigid->guarded() && prior < external)) solve(R);
            else {
                if (weighty && impl_->bears(R)) impl_->anatomy_rows(R, *grid, dt, params_);
                std::vector<ContactRow> original;
                original.assign(R.contacts.begin(),R.contacts.begin()+prior);
                impl_->step(R,dt,params_,g,false,0.,nullptr,nullptr,true);
                if (!R.report.converged) {
                    rigid->reject_impact();
                    R.contacts = std::move(original);
                    if (weighty && impl_->bears(R)) impl_->anatomy_rows(R, *grid, dt, params_);
                    impl_->step(R,dt,params_,g);
                    impl_->finish_anatomy(R,prior);
                } else impl_->finish_anatomy(R,external);
            }
            if (params_.failureRevision >= 2 && !R.report.converged) impl_->fallback(R,dt,params_.failureRevision >= 4);
            if (coupledRegion) R.coupleSeen = seen;
            // Back at rest: a converged step with nothing external acting that moved no node by more than REST_MM; S5:
            // or with contact rows acting, which then hold it as long as they come back unchanged (``restHeld``).
            const bool rowsAct = impl_->rowsAct ? unloaded : quiet;
            if (rowsAct && !changed && R.report.converged && weighty) {
                double travel = 0.;
                for (double v : R.v) travel = std::max(travel, std::fabs(v) * dt);
                // S4: a two-state flicker of the contact active set (rows at zero clearance alternating between two
                // linearisations, a period-two cycle of the field) is rest as well: the step returned, within 1e-9 mm,
                // to the solution of two ticks before (both kept in the state's history) and moved under FLICKER_MM.
                bool cycle = false;
                // Failure revision 10: elastic tissue that nothing holds any more rests as held tissue does. A flap let go lay still on its
                // bed but for eight nodes, .01 mm there and back every tick or round a loop of twelve, and those kept two and a half
                // thousand elements in the solve for ever.
                const bool held = impl_->held_layer(R);
                const bool elastic = held || (params_.failureRevision >= 10 && R.ratios.empty() && !R.in->ogden());
                if (!impl_->wakeRows && travel <= (elastic ? Impl::HELD_FLICKER_MM : Impl::FLICKER_MM) && R.history.size() >= 3 && R.history[0].size() == R.history[2].size()) {
                    double back = 0.;
                    for (std::size_t i = 0; i < R.history[0].size(); ++i)
                        back = std::max(back, std::fabs(R.history[0][i] - R.history[2][i]));
                    cycle = back <= (elastic ? Impl::REST_MM : 1e-9);
                }
                // Failure revision 6: a sheet has no creep to follow, so what is left below FLICKER_MM is contact flicker.
                const bool flicker = params_.failureRevision >= 6 && R.ratios.empty() && R.mobile.empty() &&
                                     travel <= Impl::FLICKER_MM;
                if (travel <= Impl::REST_MM || cycle || flicker || (elastic && params_.failureRevision >= 8 && impl_->held_still(R))) {
                    for (auto& v : R.v) v = 0.;
                    R.atRest = true;
                    R.restHeld = impl_->rowsAct &&
                                 std::any_of(R.contacts.begin(), R.contacts.end(), [](const ContactRow& c) { return c.active; });
                    R.restAdopt = R.restHeld;
                }
            }
        }
        if (R.atRest) R.awakeAfterRejection = false;
        R.report.coldRestarts = R.tickColdRestarts;
        R.report.settleRejected = R.tickSettleRejected;
        R.report.settleStallAccepted = R.tickStallAccepted;
        if (coupledRegion) {
            R.report.couplingNodes = static_cast<std::int32_t>(seen.size());
            R.report.couplingTravelMm = coupleTravel;
            R.report.couplingWake = coupleWake;
            R.report.couplingMs = coupleMs;
            R.report.couplingForceN = Impl::coupling_force(R);
        }
        R.report.awakeAfterRejectedSettle = R.awakeAfterRejection;
        const auto region = &R-impl_->regions.data();
        if (R.contacts.size() > priorRows[region]) {
            if (impl_->traceContacts) for (std::size_t i=priorRows[region]; i<R.contacts.size(); ++i) {
                const auto& row = R.contacts[i];
                if (!row.impact) continue;
                const auto& metric = *row.impact;
                auto& t = R.trace.bodies[metric.id];
                ++t.rows;
                t.massTerm = metric.metric[0][0];
                t.penalty += row.stiffness;
                t.minGap = std::min(t.minGap,row.gap);
                t.projected = metric.projected;
                if (i < R.report.contactForces.size()) {
                    const double pressure = R.report.contactForces[i];
                    if (pressure > 0.) ++t.loaded;
                    if (pressure > t.peakN) {
                        t.peakN = pressure;
                        t.peakRest = row.rest;
                        t.peakMoved = contact_position(region,i);
                    }
                    t.tissueN = t.tissueN + (pressure*row.normal + row.drag);
                }
                if (!t.projected) t.bodyN = -1.*t.tissueN;
                else if (t.rows == 1) for (int j=0; j<6; ++j) {
                    const double x = metric.increment[j];
                    t.bodyN = t.bodyN + x*Vec3{metric.metric[0][j],metric.metric[1][j],metric.metric[2][j]};
                }
            }
            if (R.report.fallback) rigid->reject_impact();
            else rigid->reactions(*this,region,dt,R.contacts,priorRows[region],R.report.contactForces);
            R.contacts.resize(priorRows[region]);
            R.report.contactForces.resize(priorRows[region]);
            R.atRest = R.restHeld = false;
        }
        if (impl_->traceContacts) R.trace.atRest = R.atRest;
        R.report.settlePasses = R.settlePasses;
        R.report.settleMaxMm = R.settleMaxMm;
        R.report.settleMs = R.settleMs;
        R.report.settleStalledMm = R.settleStalledMm;
        R.report.factor.ms += R.discarded.ms;
        R.report.factor.waits += R.discarded.waits;
        R.report.factor.waitMs += R.discarded.waitMs;
        R.report.factor.discarded += R.discarded.discarded;
        R.discarded = {};
        R.report.topologyChanged = changed;
        R.pendingTopologyChange = R.restKept = false;
        if (R.in->peelRevision == 2 && R.report.solved && R.report.converged && !R.report.fallback) impl_->peel(R);
    }
    impl_->field_give(*grid, dt, params_, g);
}

void Soft::prime(World& world) {
    const auto* grid = world.find<MaterialGrid>();
    if (!grid) return;
    impl_->maxElements = params_.maxElements;
    const double dt = 1. / world.clock().rateHz;
    for (auto& R : impl_->regions) {
        bool changed = impl_->sync_region(R, *grid) || R.pendingTopologyChange;
        if (changed && impl_->adopt_free(world, R, static_cast<int>(&R - impl_->regions.data())))
            impl_->sync_region(R, *grid);
        if (R.paired || R.pieces.empty() || !R.settleDue) continue;
        impl_->settle(R, params_, world.gravity(), dt, grid);
        // The settle solved the new topology: the first tick does not solve it again.
        R.pendingTopologyChange = false;
        R.report.settlePasses = R.settlePasses;
        R.report.settleMaxMm = R.settleMaxMm;
        R.report.settleMs = R.settleMs;
        R.report.settleStalledMm = R.settleStalledMm;
    }
    if (params_.couplingRevision==3 && region_index("brain")>=0 && region_index("dura")>=0) {
        auto& B=impl_->regions[region_index("brain")];
        auto& D=impl_->regions[region_index("dura")];
        impl_->settle_pair(B,D,*grid,world.gravity(),dt,params_);
        if (B.atRest) B.pendingTopologyChange=false;
        if (D.atRest) D.pendingTopologyChange=false;
    }
}

void Soft::settle(World& world, int region) {
    auto& R = region_at(impl_->regions, region);
    const auto* grid = world.find<MaterialGrid>();
    if (!grid) invalid("the world has no material grid");
    impl_->maxElements = params_.maxElements;
    if (impl_->sync_region(R, *grid)) R.pendingTopologyChange = true;
    if (impl_->adopt_free(world, R, region) && impl_->sync_region(R, *grid)) R.pendingTopologyChange = true;
    if (R.paired) {
        auto& other=impl_->regions[R.couplePartner];
        if (impl_->sync_region(other,*grid)) other.pendingTopologyChange=true;
        R.settleDue=true;
        impl_->settle_pair(impl_->regions[region_index("brain")],impl_->regions[region_index("dura")],
                           *grid,world.gravity(),1./world.clock().rateHz,params_);
    } else impl_->settle(R, params_, world.gravity(), 1. / world.clock().rateHz, grid);
    R.report.settlePasses = R.settlePasses;
    R.report.settleMaxMm = R.settleMaxMm;
    R.report.settleMs = R.settleMs;
    R.report.settleStalledMm = R.settleStalledMm;
}

#include "soft_queries.hpp"

#include "soft_publish.hpp"

#include "soft_archive.hpp"

}  // namespace resectionlab::physics
