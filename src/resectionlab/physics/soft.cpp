#include "soft.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <numeric>
#include <set>
#include <stdexcept>
#include <type_traits>
#include <utility>

#include "archive.hpp"
#include "attach.hpp"
#include "contact.hpp"
#include "grasp.hpp"
#include "rigid.hpp"
#include "pool.hpp"
#include "soft_solver.hpp"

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
    std::int64_t count = 0;
    std::vector<std::uint64_t> bits;
    std::vector<LabelCount> labels;   // retained samples per label slot, ascending slots
    double stiffness = 1., mu = 0., kappa = 0., massKg = 0., weightKg = 0.;   // weight: buoyant (effective) mass
    std::array<std::int32_t, 8> nodes{};
    // Runtime links use stable slots; nodes[] and the order of pieces stay dense and canonical for arithmetic.
    std::int32_t slot = -1;
    std::vector<std::pair<int, std::int32_t>> links;   // (positive axis, neighbour slot)
    unsigned farFaces = 0, slidingFaces = 0, tiedFaces = 0;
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
    std::uint64_t tick = 0;
    double margin = 3.;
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
        std::int32_t anatomyRows = 0, anatomyActive = 0;   // derived: this tick's rows against static anatomy
        double anatomyPenetrationMm = 0., anatomyForceN = 0., anatomyMs = 0.;
        bool declared = false, automatic = false;
        Vec3 centre, half;
        std::vector<Piece> pieces;           // canonical (gid, anchor)
        std::vector<std::int64_t> nodeLattice;
        std::vector<std::int64_t> nodeRep;   // the lowest slot (piece * 8 + corner) of the node
        std::vector<double> u, v;            // 3 per node
        std::map<std::int64_t, PointLoad> loads;
        std::map<std::int64_t, HoldSpring> holds;
        std::map<std::int64_t, DirichletRow> dirichlet;
        std::vector<ContactRow> contacts;
        ExposureLedger exposure;
        std::uint64_t unconverged = 0, fallbackTicks = 0, rejectedSettles = 0;
        // Diagnostics of this tick's failure policy (derived, never archived).
        std::int32_t tickColdRestarts = 0;
        bool tickSettleRejected = false, tickStallAccepted = false, awakeAfterRejection = false;
        std::vector<std::vector<double>> history;   // the last solutions (newest first), 3 per node: the warm start

        // --- derived ---
        std::vector<M3> solvedRot;              // exact polar rotations at the trial displacement
        std::vector<std::size_t> overstretched;   // derived by exposure for this tick alone
        std::vector<std::int64_t> supportDirty;  // newly exposed or covered faces during preparation
        std::vector<std::int64_t> candidates;   // box elements, sorted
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
        std::unordered_map<std::int64_t, bool> emptyCache;
        std::uint64_t emptyRevision = 0;
        // S5 (derived, from the immutable labels): one bit per element of the lattice that holds a cell of the region's
        // labels. An element without one is empty for ever (edits only clear), so the cover never needs to test it.
        std::vector<std::uint64_t> labelBits;
        bool topoValid = false, fullCheck = true;
        std::int64_t elements = 0;
        std::uint64_t syncedRevision = 0;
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
        std::vector<std::int64_t> pubPialKeys;
        std::vector<std::array<std::uint32_t, 4>> pubPialRows;
        std::vector<std::int64_t> pubDefKeys;
        std::vector<std::array<double, 3>> pubDefRows;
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
    bool publicationMap = false;
    static constexpr std::size_t HISTORY = 4;
    static constexpr std::size_t PIECE_CHUNK = 64;   // pieces per task (fixed: never derived from the worker count)

    // ---------------------------------------------------------------------------------------------- lattice helpers

    static std::array<std::int64_t, 3> eijk(const Region& R, std::int64_t gid) {
        const std::int64_t c = gid % R.E[2], b = (gid / R.E[2]) % R.E[1], a = gid / (R.E[2] * R.E[1]);
        return {a, b, c};
    }
    static std::int64_t gid_of(const Region& R, std::int64_t a, std::int64_t b, std::int64_t c) {
        return (a * R.E[1] + b) * R.E[2] + c;
    }
    static std::int64_t node_id(const Region& R, std::int64_t a, std::int64_t b, std::int64_t c) {
        return (a * R.NL[1] + b) * R.NL[2] + c;
    }
    std::int64_t cell_of(std::int64_t i, std::int64_t j, std::int64_t k) const {
        const auto& sh = scene->shape();
        return (i * sh[1] + j) * sh[2] + k;
    }
    static int local(const Region& R, int x, int y, int z) { return (x * R.m + y) * R.m + z; }
    static bool bit(const std::vector<std::uint64_t>& bits, int index) {
        return (bits[static_cast<std::size_t>(index >> 6)] >> (index & 63)) & 1u;
    }
    static void set_bit(std::vector<std::uint64_t>& bits, int index) {
        bits[static_cast<std::size_t>(index >> 6)] |= std::uint64_t(1) << (index & 63);
    }

    Vec3 node_rest(const Region& R, std::int64_t lattice) const {
        const std::int64_t c = lattice % R.NL[2], b = (lattice / R.NL[2]) % R.NL[1], a = lattice / (R.NL[2] * R.NL[1]);
        return scene->to_ras({double(a * R.s) - .5, double(b * R.s) - .5, double(c * R.s) - .5});
    }

    // Retained region sub-samples of element ``gid`` from the grid (bits of local samples).
    std::vector<std::uint64_t> element_bits(const Region& R, const MaterialGrid& grid, std::int64_t gid) const {
        std::vector<std::uint64_t> bits(static_cast<std::size_t>(R.words), 0);
        const auto e = eijk(R, gid);
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        for (int ci = 0; ci < R.s; ++ci)
            for (int cj = 0; cj < R.s; ++cj)
                for (int ck = 0; ck < R.s; ++ck) {
                    const std::int64_t i = e[0] * R.s + ci, j = e[1] * R.s + cj, k = e[2] * R.s + ck;
                    if (i >= sh[0] || j >= sh[1] || k >= sh[2]) continue;
                    const std::int64_t cell = cell_of(i, j, k);
                    if (R.slot[labels[static_cast<std::size_t>(cell)]] < 0) continue;
                    // A cell owned by a body (a parked flap, a fallen fragment) is not where the grid holds it.
                    if (grid.owner(cell)) continue;
                    const std::uint64_t mask = grid.mask(cell);
                    if (!mask) continue;
                    for (int sub = 0; sub < 64; ++sub)
                        if ((mask >> sub) & 1u) {
                            const int a = sub >> 4, b = (sub >> 2) & 3, c = sub & 3;
                            set_bit(bits, local(R, ci * 4 + a, cj * 4 + b, ck * 4 + c));
                        }
                }
        return bits;
    }

    // The source cell of a local sample of element ``e``.
    std::int64_t sample_cell(const Region& R, const std::array<std::int64_t, 3>& e, int x, int y, int z) const {
        return cell_of(e[0] * R.s + x / 4, e[1] * R.s + y / 4, e[2] * R.s + z / 4);
    }

    // Face-connected components of ``bits`` in anchor order.
    std::vector<Piece> split(const Region& R, std::int64_t gid, const std::vector<std::uint64_t>& bits) const {
        std::vector<Piece> out;
        const int total = R.m * R.m * R.m;
        bool full = true;
        for (int w = 0; w < R.words; ++w)
            if (bits[static_cast<std::size_t>(w)] != ~std::uint64_t(0)) full = false;
        if (full) {
            Piece p;
            p.gid = gid;
            p.anchor = 0;
            p.bits = bits;
            out.push_back(std::move(p));
            return out;
        }
        std::vector<std::uint64_t> seen(static_cast<std::size_t>(R.words), 0);
        std::vector<int> stack;
        for (int start = 0; start < total; ++start) {
            if (!bit(bits, start) || bit(seen, start)) continue;
            Piece p;
            p.gid = gid;
            p.anchor = start;
            p.bits.assign(static_cast<std::size_t>(R.words), 0);
            stack.assign(1, start);
            set_bit(seen, start);
            while (!stack.empty()) {
                const int at = stack.back();
                stack.pop_back();
                set_bit(p.bits, at);
                const int z = at % R.m, y = (at / R.m) % R.m, x = at / (R.m * R.m);
                const int nb[6][3] = {{x - 1, y, z}, {x + 1, y, z}, {x, y - 1, z}, {x, y + 1, z}, {x, y, z - 1}, {x, y, z + 1}};
                for (const auto& n : nb) {
                    if (n[0] < 0 || n[1] < 0 || n[2] < 0 || n[0] >= R.m || n[1] >= R.m || n[2] >= R.m) continue;
                    const int idx = local(R, n[0], n[1], n[2]);
                    if (bit(bits, idx) && !bit(seen, idx)) {
                        set_bit(seen, idx);
                        stack.push_back(idx);
                    }
                }
            }
            out.push_back(std::move(p));
        }
        return out;
    }

    // Count, label statistics, stiffness fraction and moduli of a piece (from its bits and the scene labels).
    void measure(const Region& R, Piece& p) const {
        const auto e = eijk(R, p.gid);
        const auto& labels = scene->labels();
        std::vector<std::int64_t> per_slot(R.in->labels.size(), 0);
        std::vector<double> area[3];
        for (auto& a : area) a.assign(static_cast<std::size_t>(R.m), 0.);
        p.count = 0;
        for (int x = 0; x < R.m; ++x)
            for (int y = 0; y < R.m; ++y)
                for (int z = 0; z < R.m; ++z) {
                    if (!bit(p.bits, local(R, x, y, z))) continue;
                    ++p.count;
                    area[0][static_cast<std::size_t>(x)] += 1.;
                    area[1][static_cast<std::size_t>(y)] += 1.;
                    area[2][static_cast<std::size_t>(z)] += 1.;
                    const auto label = labels[static_cast<std::size_t>(sample_cell(R, e, x, y, z))];
                    if (R.slot[label] < 0) invalid("a piece sample outside the region's labels");
                    per_slot[static_cast<std::size_t>(R.slot[label])] += 1;
                }
        p.labels.clear();
        double mu_sum = 0.;
        for (std::size_t s = 0; s < per_slot.size(); ++s)
            if (per_slot[s]) {
                p.labels.push_back({static_cast<std::int32_t>(s), per_slot[s]});
                mu_sum += R.muFull[s] * static_cast<double>(per_slot[s]);
            }
        const double mm = static_cast<double>(R.m) * R.m;
        double stiffness = 1.;
        for (int axis = 0; axis < 3; ++axis) {
            double spans = 0., inverse = 0.;
            for (int k = 0; k < R.m; ++k) {
                const double fraction = area[axis][static_cast<std::size_t>(k)] / mm;
                if (fraction > 0.) {
                    spans += 1.;
                    inverse += 1. / fraction;
                }
            }
            const double value = spans / R.m * spans / inverse;
            stiffness = std::min(stiffness, value);
        }
        p.stiffness = stiffness;
        p.mu = (p.count ? mu_sum / static_cast<double>(p.count) : 0.) * stiffness;
        if (R.in->ogden()) {
            // One effective exponent per piece, volume average on mixed-label elements.
            p.alpha = 0.;
            for (const auto& l : p.labels) p.alpha += R.in->ogdenAlpha[l.slot] * l.count;
            p.alpha /= p.count;
        }
        p.kappa = hex8::lame_to_bulk(p.mu, R.in->poissonRatio);
        mass(R, p);
    }

    void mass(const Region& R, Piece& p) const {
        double rho = 0.;
        for (const auto& lc : p.labels) rho += R.density[static_cast<std::size_t>(lc.slot)] * static_cast<double>(lc.count);
        const double samples = static_cast<double>(R.m) * R.m * R.m;
        p.massKg = rho / samples * R.ref.volume * 1e-9;   // (kg/m^3) x mm^3 x retained fraction
        // Buoyancy: the body force of an immersed piece is its weight less the weight of the fluid it displaces.
        const double fluid = R.submerged ? R.immersed * R.in->immersionDensityKgPerM3 * static_cast<double>(p.count) : 0.;
        p.weightKg = (rho - fluid) / samples * R.ref.volume * 1e-9;
    }

    // Whether a sample of ``a`` on its face layer (axis, high side) faces a retained sample of ``b`` on its low side.
    bool linked(const Region& R, const std::vector<std::uint64_t>& a, const std::vector<std::uint64_t>& b, int axis) const {
        for (int i = 0; i < R.m; ++i)
            for (int j = 0; j < R.m; ++j) {
                int ca[3], cb[3];
                const int o1 = axis == 0 ? 1 : 0, o2 = axis == 2 ? 1 : 2;
                ca[axis] = R.m - 1; cb[axis] = 0;
                ca[o1] = cb[o1] = i; ca[o2] = cb[o2] = j;
                if (bit(a, local(R, ca[0], ca[1], ca[2])) && bit(b, local(R, cb[0], cb[1], cb[2]))) return true;
            }
        return false;
    }

    // --------------------------------------------------------------------------------------------- active set

    void label_bits(Region& R) const {
        if (!R.labelBits.empty()) return;
        const auto total = R.E[0] * R.E[1] * R.E[2];
        R.labelBits.assign(static_cast<std::size_t>(total / 64 + 1), 0);
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        for (std::int64_t i = 0; i < sh[0]; ++i)
            for (std::int64_t j = 0; j < sh[1]; ++j)
                for (std::int64_t k = 0; k < sh[2]; ++k)
                    if (R.slot[labels[static_cast<std::size_t>(cell_of(i, j, k))]] >= 0) {
                        const auto gid = gid_of(R, i / R.s, j / R.s, k / R.s);
                        R.labelBits[static_cast<std::size_t>(gid >> 6)] |= std::uint64_t(1) << (gid & 63);
                    }
    }
    static bool labelled(const Region& R, std::int64_t gid) {
        return R.labelBits[static_cast<std::size_t>(gid >> 6)] >> (gid & 63) & 1u;
    }

    void candidates_of(Region& R, bool labelledOnly = false) const {
        R.candidates.clear();
        if (!R.declared) return;
        // Element centres inside the RAS box: scan the voxel bounding box of the box's corners.
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (int c = 0; c < 8; ++c) {
            const Vec3 p{R.centre.x + (c & 4 ? R.half.x : -R.half.x), R.centre.y + (c & 2 ? R.half.y : -R.half.y),
                         R.centre.z + (c & 1 ? R.half.z : -R.half.z)};
            const Vec3 v = scene->to_voxel(p);
            const double q[3] = {(v.x + .5) / R.s, (v.y + .5) / R.s, (v.z + .5) / R.s};
            for (int a = 0; a < 3; ++a) {
                lo[a] = std::min(lo[a], q[a]);
                hi[a] = std::max(hi[a], q[a]);
            }
        }
        std::int64_t from[3], to[3];
        for (int a = 0; a < 3; ++a) {
            from[a] = std::max<std::int64_t>(0, static_cast<std::int64_t>(std::floor(lo[a])) - 1);
            to[a] = std::min<std::int64_t>(R.E[a] - 1, static_cast<std::int64_t>(std::floor(hi[a])) + 1);
        }
        for (std::int64_t a = from[0]; a <= to[0]; ++a)
            for (std::int64_t b = from[1]; b <= to[1]; ++b)
                for (std::int64_t c = from[2]; c <= to[2]; ++c) {
                    if (labelledOnly && !labelled(R, gid_of(R, a, b, c))) continue;
                    const Vec3 centre = scene->to_ras({(a + .5) * R.s - .5, (b + .5) * R.s - .5, (c + .5) * R.s - .5});
                    if (std::fabs(centre.x - R.centre.x) <= R.half.x && std::fabs(centre.y - R.centre.y) <= R.half.y &&
                        std::fabs(centre.z - R.centre.z) <= R.half.z)
                        R.candidates.push_back(gid_of(R, a, b, c));
                }
    }

    Vec3 element_centre(const Region& R, std::int64_t gid) const {
        const auto e = eijk(R, gid);
        return scene->to_ras({(e[0] + .5) * R.s - .5, (e[1] + .5) * R.s - .5, (e[2] + .5) * R.s - .5});
    }

    static double distance(Vec3 x, const Capsule& tool) {
        const auto d = tool.b - tool.a;
        const double dd = physics::dot(d, d);
        const double t = dd > 0. ? std::clamp(physics::dot(x - tool.a, d) / dd, 0., 1.) : 0.;
        return norm(x - tool.a - d * t) - tool.radius;
    }

    // Conservative centre test: the farthest corner encloses the whole element, including on a sheared grid.
    void cover(Region& R, const MaterialGrid& grid, const std::vector<Capsule>& tools,
               const std::vector<Capsule>& ahead, const std::vector<std::int64_t>& old) const {
        // S5: elements holding none of the region's labels are left out from the start (the emptiness filter below
        // removed them anyway), so a thin layer (the dura's one-cell elements) costs its own elements, not its windows.
        label_bits(R);
        candidates_of(R, true);
        const auto& inv = scene->inverse();
        double radius = 0.;
        for (int i : {-1, 1})
            for (int j : {-1, 1})
                for (int k : {-1, 1})
                    radius = std::max(radius, norm(scene->to_ras(Vec3{.5*i, .5*j, .5*k} * R.s) - scene->to_ras({})));
        const auto include = [&](const Capsule& tool) {
            const Vec3 a = scene->to_voxel(tool.a), b = scene->to_voxel(tool.b);
            const double x[] = {a.x, a.y, a.z}, y[] = {b.x, b.y, b.z};
            std::int64_t lo[3], hi[3];
            for (int axis = 0; axis < 3; ++axis) {
                const auto* v = inv.data() + 4 * axis;
                const double pad = (tool.radius + margin + radius) * norm(Vec3{v[0], v[1], v[2]});
                lo[axis] = std::max(0., std::floor((std::min(x[axis], y[axis]) + .5 - pad) / R.s));
                hi[axis] = std::min(double(R.E[axis]), std::ceil((std::max(x[axis], y[axis]) + .5 + pad) / R.s));
            }
            for (auto i = lo[0]; i < hi[0]; ++i)
                for (auto j = lo[1]; j < hi[1]; ++j)
                    for (auto k = lo[2]; k < hi[2]; ++k) {
                        const auto gid = gid_of(R, i, j, k);
                        if (labelled(R, gid) && distance(element_centre(R, gid), tool) <= margin + radius) R.candidates.push_back(gid);
                    }
        };
        // S5: the tools' elements are marked in a window of the element lattice (box and tool ranges), each tested once
        // and emitted in gid order, instead of pushed per tool and sorted: the same sorted, unique candidates.
        {
            std::int64_t wlo[3], whi[3];   // half-open window
            for (int a = 0; a < 3; ++a) {
                wlo[a] = R.E[a];
                whi[a] = 0;
            }
            for (auto gid : R.candidates) {
                const auto e = eijk(R, gid);
                for (int a = 0; a < 3; ++a) {
                    wlo[a] = std::min(wlo[a], e[a]);
                    whi[a] = std::max(whi[a], e[a] + 1);
                }
            }
            std::vector<std::array<std::int64_t, 6>> ranges;
            for (const auto& tool : tools) {
                const Vec3 a = scene->to_voxel(tool.a), b = scene->to_voxel(tool.b);
                const double x[] = {a.x, a.y, a.z}, y[] = {b.x, b.y, b.z};
                std::array<std::int64_t, 6> rg{};
                for (int axis = 0; axis < 3; ++axis) {
                    const auto* v = inv.data() + 4 * axis;
                    const double pad = (tool.radius + margin + radius) * norm(Vec3{v[0], v[1], v[2]});
                    rg[axis] = static_cast<std::int64_t>(std::max(0., std::floor((std::min(x[axis], y[axis]) + .5 - pad) / R.s)));
                    rg[3 + axis] = static_cast<std::int64_t>(std::min(double(R.E[axis]), std::ceil((std::max(x[axis], y[axis]) + .5 + pad) / R.s)));
                    if (rg[3 + axis] > rg[axis]) {
                        wlo[axis] = std::min(wlo[axis], rg[axis]);
                        whi[axis] = std::max(whi[axis], rg[3 + axis]);
                    }
                }
                ranges.push_back(rg);
            }
            if (wlo[0] < whi[0] && wlo[1] < whi[1] && wlo[2] < whi[2]) {
                const std::int64_t W[3] = {whi[0] - wlo[0], whi[1] - wlo[1], whi[2] - wlo[2]};
                std::vector<std::uint8_t> mark(static_cast<std::size_t>(W[0] * W[1] * W[2]), 0);
                const auto at = [&](std::int64_t i, std::int64_t j, std::int64_t k) {
                    return static_cast<std::size_t>(((i - wlo[0]) * W[1] + (j - wlo[1])) * W[2] + (k - wlo[2]));
                };
                for (auto gid : R.candidates) {
                    const auto e = eijk(R, gid);
                    mark[at(e[0], e[1], e[2])] = 1;
                }
                for (std::size_t t = 0; t < tools.size(); ++t) {
                    const auto& rg = ranges[t];
                    for (auto i = rg[0]; i < rg[3]; ++i)
                        for (auto j = rg[1]; j < rg[4]; ++j)
                            for (auto k = rg[2]; k < rg[5]; ++k) {
                                auto& m = mark[at(i, j, k)];
                                if (!m && labelled(R, gid_of(R, i, j, k)) &&
                                    distance(element_centre(R, gid_of(R, i, j, k)), tools[t]) <= margin + radius) m = 1;
                            }
                }
                R.candidates.clear();
                for (auto i = wlo[0]; i < whi[0]; ++i)
                    for (auto j = wlo[1]; j < whi[1]; ++j)
                        for (auto k = wlo[2]; k < whi[2]; ++k)
                            if (mark[at(i, j, k)]) R.candidates.push_back(gid_of(R, i, j, k));
            }
        }
        auto& ids = R.candidates;
        const auto& shape = scene->shape();
        if (R.emptyRevision != grid.revision()) {
            const auto since = grid.changes_since(R.emptyRevision);
            if (since.overflow) R.emptyCache.clear();
            else
                for (auto cell : since.cells) {
                    const auto ijk = grid.index(cell);
                    R.emptyCache.erase(gid_of(R, ijk[0] / R.s, ijk[1] / R.s, ijk[2] / R.s));
                }
            R.emptyRevision = grid.revision();
        }
        const auto empty_scan = [&](std::int64_t gid) {
            const auto e = eijk(R, gid);
            for (auto i = e[0]*R.s; i < std::min(shape[0], (e[0]+1)*R.s); ++i)
                for (auto j = e[1]*R.s; j < std::min(shape[1], (e[1]+1)*R.s); ++j)
                    for (auto k = e[2]*R.s; k < std::min(shape[2], (e[2]+1)*R.s); ++k) {
                        const auto cell = cell_of(i, j, k);
                        // S5: as the pieces are sampled (a cell owned by a body is not where the grid holds it). An
                        // element of owned cells alone has no piece, and the install drops it from the candidates; the
                        // cover proposed it again every decision (a moved scalp or dura flap: a re-declare every four ticks).
                        if (R.slot[scene->labels()[cell]] >= 0 && grid.mask(cell) && !grid.owner(cell)) return false;
                    }
            return true;
        };
        const auto empty = [&](std::int64_t gid) {
            const auto it = R.emptyCache.find(gid);
            if (it != R.emptyCache.end()) return it->second;
            const bool value = empty_scan(gid);
            R.emptyCache.emplace(gid, value);
            return value;
        };
        const auto compact = [&] {
            std::sort(ids.begin(), ids.end());
            ids.erase(std::unique(ids.begin(), ids.end()), ids.end());
            ids.erase(std::remove_if(ids.begin(), ids.end(), empty), ids.end());
        };
        compact();
        if (ids == old && ids.size() <= static_cast<std::size_t>(maxElements)) return;
        // Hysteresis: keep old elements within one more edge of the shafts or support box.
        // Refill ahead only on a change, so the prediction itself does not chase the tool.
        std::vector<std::int64_t> trailing;
        std::set_difference(old.begin(), old.end(), ids.begin(), ids.end(), std::back_inserter(trailing));
        for (auto gid : trailing) {
            const auto x = element_centre(R, gid);
            const auto d = x - R.centre;
            if ((std::fabs(d.x) <= R.half.x + R.edgeMax && std::fabs(d.y) <= R.half.y + R.edgeMax &&
                 std::fabs(d.z) <= R.half.z + R.edgeMax) ||
                std::any_of(tools.begin(), tools.end(), [&](const auto& tool) {
                    return distance(x, tool) <= margin + radius + R.edgeMax;
                })) ids.push_back(gid);
        }
        if (!trailing.empty()) {
            compact();
            if (ids == old && ids.size() <= static_cast<std::size_t>(maxElements)) return;
        }
        if (!ahead.empty()) {
            for (const auto& tool : ahead) include(tool);
            compact();
        }
        if (ids.size() <= static_cast<std::size_t>(maxElements)) return;
        R.dropped = static_cast<std::int64_t>(ids.size()) - maxElements;
        std::vector<std::pair<double, std::int64_t>> ranked;
        for (auto gid : ids) {
            double nearest = std::numeric_limits<double>::infinity();
            const auto x = element_centre(R, gid);
            for (const auto& tool : tools) nearest = std::min(nearest, distance(x, tool));
            ranked.emplace_back(nearest, gid);
        }
        std::nth_element(ranked.begin(), ranked.begin() + maxElements, ranked.end());
        ids.resize(maxElements);
        for (std::size_t i = 0; i < ids.size(); ++i) ids[i] = ranked[i].second;
        std::sort(ids.begin(), ids.end());
    }

    template<class Pieces>
    static auto by_gid(Pieces& pieces, std::int64_t gid) {
        return std::equal_range(pieces.begin(), pieces.end(), gid, [](const auto& a, const auto& b) {
            if constexpr (std::is_same_v<std::decay_t<decltype(a)>, Piece>) return a.gid < b;
            else return a < b.gid;
        });
    }

    // Bring a region's topology up to date with the grid; true when material changed.
    bool sync_region(Region& R, const MaterialGrid& grid) {
        if (!R.fullCheck && R.topoValid) {
            if (grid.revision() == R.syncedRevision) return false;
            // An execution budget lowered below the current size still needs the full admission check.
            if (!fullRebuild && R.elements <= maxElements) {
                const auto since = grid.changes_since(R.syncedRevision);
                if (!since.overflow) {
                    if (traceContacts) ++R.trace.edits;
                    const bool changed = edit(R, grid, since.cells);
                    if (changed) R.schedule.invalidate(R.discarded);
                    R.syncedRevision = grid.revision();
                    return changed;
                }
            }
        }
        // Reference path, initial declaration, changed box or density, restore or journal overflow.
        const double scan = traceContacts ? now_ms() : 0.;
        R.syncedRevision = grid.revision();
        R.fullCheck = false;
        std::vector<Piece> next;
        for (auto gid : R.candidates) {
            auto parts = split(R, gid, element_bits(R, grid, gid));
            for (auto& p : parts) next.push_back(std::move(p));
        }
        if (traceContacts) {
            ++R.trace.full;
            R.trace.scanMs += now_ms()-scan;
        }
        // Unchanged topology: the same (gid, anchor, bits) sequence.
        bool same = next.size() == R.pieces.size();
        for (std::size_t p = 0; same && p < next.size(); ++p)
            same = next[p].gid == R.pieces[p].gid && next[p].anchor == R.pieces[p].anchor && next[p].bits == R.pieces[p].bits;
        if (same) {
            derive(R, grid);
            return false;
        }
        std::int64_t elements = 0;
        for (std::size_t p = 0; p < next.size(); ++p)
            if (!p || next[p].gid != next[p - 1].gid) ++elements;
        if (elements > maxElements + static_cast<std::int64_t>(R.pins.size()))
            invalid("region " + R.in->name + ": " + std::to_string(elements) + " active elements exceed the budget");
        R.schedule.invalidate(R.discarded);
        install(R, grid, std::move(next));
        return true;
    }

    std::int64_t maxElements = 8000;
    bool anatomyRings = false;
    bool fullRebuild = false, fullRounds = false, powerBounds = false, singleGramSchmidt = false, wakeRows = false, unrelaxedSettle = false;
    bool auditResidual = false;
    bool searchSinglePiece = false;
    bool serialCoarseProducts = false;
    bool scalarKernels = false;
    bool separatePasses = false;
    // Solver revision 2 without one of its parts (RESECTIONLAB_REFERENCE_PATHS=soft-solver2-exact-rounds: no deciding
    // rounds; soft-solver2-double-cycle: the V-cycle in double precision), to measure each part alone.
    bool exactRounds2 = false, doubleCycle2 = false;
    bool rowsAct = true;   // S5: rest under acting rows (RESECTIONLAB_REFERENCE_PATHS=soft-unheld-rest: S4's rule)
    // Destroyed (and all preparation tasks joined) before the scene, flags or regions.
    std::unique_ptr<Pool> pool = std::make_unique<Pool>(4);
    double sigmaMin = 0.;   // the smallest singular value of the voxel-to-RAS map (mm per voxel)
    using OpenFaces = std::set<std::pair<std::int64_t,std::int64_t>>;
    OpenFaces released;  // (dura cell, brain cell), permanently open in model 20
    static constexpr double OPENING_MM = .35;  // ASSUMED 1 mm * 0.35 (low-rate bovine normal failure strain)
    double coupleKn = 0., coupleKt = 0.;   // S16: coupling stiffness per area (N/mm^3) while revision 2 is declared

    // Slots belong to the resident topology, never the archive or floating point reductions. Clearing material
    // cannot join two old pieces or two old nodes. The first surviving child inherits its parent's slot.
    struct Slots {
        std::vector<std::uint8_t> used;
        std::size_t next = 0;
        explicit Slots(std::size_t n) : used(n) {}
        int inherit(int slot) {
            if (slot < 0 || used[slot]) return -1;
            used[slot] = 1;
            return slot;
        }
        int allocate() {
            while (next < used.size() && used[next]) ++next;
            return static_cast<int>(next++);
        }
    };

    // The only edges that can change have an edited endpoint. Store positive-face links once, by stable slot.
    std::vector<std::pair<int, std::int32_t>> face_links(const Region& R, const std::vector<Piece>& pieces,
                                                        const Piece& p) const {
        std::vector<std::pair<int, std::int32_t>> links;
        const auto e = eijk(R, p.gid);
        for (int axis = 0; axis < 3; ++axis) {
            auto n = e;
            if (++n[axis] >= R.E[axis]) continue;
            const auto range = by_gid(pieces, gid_of(R, n[0], n[1], n[2]));
            for (auto it = range.first; it != range.second; ++it)
                if (linked(R, p.bits, it->bits, axis)) links.emplace_back(axis, it->slot);
        }
        return links;
    }

    bool edit(Region& R, const MaterialGrid& grid, const std::vector<std::int64_t>& cells,
              std::vector<std::int64_t> dirty = {}) {
        const bool fringe = !dirty.empty();
        std::vector<std::int64_t> around;
        for (auto cell : cells) {
            auto e = grid.index(cell);
            for (auto& x : e) x /= R.s;
            const auto gid = gid_of(R, e[0], e[1], e[2]);
            dirty.push_back(gid);
        }
        for (auto gid : dirty) {
            const auto e = eijk(R, gid);
            around.push_back(gid);
            for (int a = 0; a < 3; ++a)
                for (int d : {-1, 1}) {
                    auto n = e;
                    n[a] += d;
                    if (n[a] >= 0 && n[a] < R.E[a]) around.push_back(gid_of(R, n[0], n[1], n[2]));
                }
        }
        for (auto* ids : {&dirty, &around}) {
            std::sort(ids->begin(), ids->end());
            ids->erase(std::unique(ids->begin(), ids->end()), ids->end());
        }
        // Most cuts change weights but leave the graph intact. Replace those pieces in place; merge only
        // when the canonical sequence of parents changes (including a change of order between siblings).
        struct Replacement {
            std::size_t first, end;
            std::vector<Piece> parts;
        };
        std::vector<Replacement> replacements;
        std::vector<std::int64_t> changed;
        for (auto gid : dirty) {
            const auto range = by_gid(R.pieces, gid);
            const bool entering = range.first == range.second;
            if (entering && !fringe) continue;
            std::vector<Piece> parts;
            if (!fringe || std::binary_search(R.candidates.begin(), R.candidates.end(), gid))
                parts = split(R, gid, element_bits(R, grid, gid));
            const auto first = static_cast<std::size_t>(range.first - R.pieces.begin());
            const auto end = static_cast<std::size_t>(range.second - R.pieces.begin());
            bool same = parts.size() == end - first, ordered = same;
            for (std::size_t j = 0; j < parts.size(); ++j) {
                auto& p = parts[j];
                if (entering) {
                    measure(R, p);
                    p.nodes.fill(-1);
                    p.z.assign(R.in->memorySize(), 0.);
                    continue;
                }
                auto parent = std::find_if(range.first, range.second, [&](const Piece& old) { return bit(old.bits, p.anchor); });
                if (parent == range.second) invalid("new material in edit journal");
                ordered = ordered && parent == range.first + j;
                same = same && ordered && parent->bits == p.bits;
                p.nodes = parent->nodes;
                p.z = parent->z;
                p.slot = parent->slot;
                measure(R, p);
            }
            if (same) continue;
            changed.push_back(gid);
            if (ordered) {
                for (std::size_t j = 0; j < parts.size(); ++j) {
                    parts[j].links = std::move(R.pieces[first + j].links);
                    R.pieces[first + j] = std::move(parts[j]);
                }
            } else {
                replacements.push_back({first, end, std::move(parts)});
            }
        }
        bool graph = !replacements.empty();
        if (graph) {
            std::vector<Piece> next;
            next.reserve(R.pieces.size());
            std::size_t old = 0;
            for (auto& change : replacements) {
                while (old < change.first) next.push_back(std::move(R.pieces[old++]));
                for (auto& p : change.parts) next.push_back(std::move(p));
                old = change.end;
            }
            while (old < R.pieces.size()) next.push_back(std::move(R.pieces[old++]));
            R.pieces = std::move(next);
            Slots slots(R.pieceIndex.size());
            for (auto& p : R.pieces) p.slot = slots.inherit(p.slot);
            for (auto& p : R.pieces)
                if (p.slot < 0) p.slot = slots.allocate();
            R.pieceIndex.assign(std::max(slots.next, slots.used.size()), -1);
            for (std::size_t i = 0; i < R.pieces.size(); ++i) R.pieceIndex[R.pieces[i].slot] = static_cast<int>(i);
        }
        std::vector<std::int32_t> affected;
        for (auto gid : around) {
            const auto range = by_gid(R.pieces, gid);
            for (auto it = range.first; it != range.second; ++it) {
                auto& p = *it;
                auto links = face_links(R, R.pieces, p);
                if (links != p.links) graph = true;
                p.links = std::move(links);
                support_faces(R, grid, p);
                affected.insert(affected.end(), p.nodes.begin(), p.nodes.end());
            }
        }
        if (graph) {
            renumber(R);
            components(R);
            R.solverTopo = false;
        } else if (!affected.empty()) {
            std::sort(affected.begin(), affected.end());
            affected.erase(std::unique(affected.begin(), affected.end()), affected.end());
            for (auto n : affected) sum_support(R, n);
            static_components(R);
        }
        if (fringe) R.embValid = false;  // new publication keys may be needed
        if (R.embValid)
            for (auto gid : changed) embed_element(R, gid, true);
        return !changed.empty();
    }

    // The compact solve and the v2 archive use the same canonical permutation. Only a graph change needs a
    // gather. Each new corner still names its old node here, including every child of a split piece.
    void renumber(Region& R) {
        std::vector<std::array<std::int32_t, 8>> old;
        old.reserve(R.pieces.size());
        for (const auto& p : R.pieces) old.push_back(p.nodes);
        number_nodes(R, R.pieces, &R.nodeLattice, &R.nodeRep, nullptr, true);
        Slots slots(R.incident.size());
        // A newly admitted piece can be first at a shared node. Inherit from the first retained
        // corner in canonical order, as install() does, and initialise genuinely new nodes at rest.
        std::vector<std::int32_t> source(R.nodeRep.size(), -1), nodeSlot;
        for (std::size_t p = 0; p < R.pieces.size(); ++p)
            for (int c = 0; c < 8; ++c) {
                auto& n = source[R.pieces[p].nodes[c]];
                if (n < 0) n = old[p][c];
            }
        for (auto n : source) nodeSlot.push_back(slots.inherit(n < 0 ? -1 : R.nodeSlot[n]));
        for (auto& slot : nodeSlot)
            if (slot < 0) slot = slots.allocate();
        R.nodeSlot = std::move(nodeSlot);
        const auto gather_nodes = [&](std::vector<double>& x) {
            std::vector<double> y(3 * source.size());
            for (std::size_t n = 0; n < source.size(); ++n)
                if (source[n] >= 0) std::copy_n(&x[3 * source[n]], 3, &y[3 * n]);
            x.swap(y);
        };
        gather_nodes(R.u);
        gather_nodes(R.v);
        for (auto& h : R.history) gather_nodes(h);
        node_terms(R);
    }

    // Replace the pieces, carrying u, v and the Prony memories by parent piece (the old piece that held the anchor).
    void install(Region& R, const MaterialGrid& grid, std::vector<Piece> next) {
        const auto memorySize = R.in->memorySize();
        std::vector<std::int32_t> parent(next.size(), -1);
        for (std::size_t p = 0; p < next.size(); ++p) {
            const auto range = by_gid(R.pieces, next[p].gid);
            for (auto it = range.first; it != range.second; ++it)
                if (bit(it->bits, next[p].anchor)) {
                    parent[p] = static_cast<std::int32_t>(it - R.pieces.begin());
                    break;
                }
        }
        for (std::size_t p = 0; p < next.size(); ++p) {
            measure(R, next[p]);
            if (parent[p] >= 0) next[p].z = R.pieces[static_cast<std::size_t>(parent[p])].z;
            if (next[p].z.size() != memorySize) next[p].z.assign(memorySize, 0.);
        }
        std::vector<std::int64_t> lattice, rep;
        std::vector<std::vector<std::int32_t>> members;
        number_nodes(R, next, &lattice, &rep, &members);
        std::vector<double> u(lattice.size() * 3, 0.), v(lattice.size() * 3, 0.);
        std::vector<std::vector<double>> history(R.history.size(), std::vector<double>(lattice.size() * 3, 0.));
        for (std::size_t n = 0; n < members.size(); ++n)
            for (auto slot : members[n]) {
                const auto pp = parent[static_cast<std::size_t>(slot / 8)];
                if (pp < 0) continue;
                const auto old = R.pieces[static_cast<std::size_t>(pp)].nodes[static_cast<std::size_t>(slot % 8)];
                for (int i = 0; i < 3; ++i) {
                    u[3 * n + i] = R.u[3 * static_cast<std::size_t>(old) + i];
                    v[3 * n + i] = R.v[3 * static_cast<std::size_t>(old) + i];
                    for (std::size_t k = 0; k < history.size(); ++k)
                        history[k][3 * n + i] = R.history[k][3 * static_cast<std::size_t>(old) + i];
                }
                break;
            }
        R.pieces = std::move(next);
        R.nodeLattice = std::move(lattice);
        R.nodeRep = std::move(rep);
        R.u = std::move(u);
        R.v = std::move(v);
        R.history = std::move(history);
        derive(R, grid);
    }

    // Nodes of a piece list: union of corner slots across linked faces; canonical order (lattice id, lowest slot).
    void number_nodes(const Region& R, std::vector<Piece>& pieces, std::vector<std::int64_t>* lattice,
                      std::vector<std::int64_t>* rep, std::vector<std::vector<std::int32_t>>* members, bool cached = false) const {
        const std::size_t slots = pieces.size() * 8;
        std::vector<std::int32_t> up(slots);
        std::iota(up.begin(), up.end(), 0);
        const auto find = [&](std::int32_t x) {
            while (up[static_cast<std::size_t>(x)] != x) {
                up[static_cast<std::size_t>(x)] = up[static_cast<std::size_t>(up[static_cast<std::size_t>(x)])];
                x = up[static_cast<std::size_t>(x)];
            }
            return x;
        };
        const auto unite = [&](std::int32_t a, std::int32_t b) {
            a = find(a);
            b = find(b);
            if (a == b) return;
            if (a < b) up[static_cast<std::size_t>(b)] = a;
            else up[static_cast<std::size_t>(a)] = b;
        };
        if (!cached)
            for (std::size_t i = 0; i < pieces.size(); ++i) pieces[i].slot = static_cast<int>(i);
        for (std::size_t p = 0; p < pieces.size(); ++p) {
            if (!cached) pieces[p].links = face_links(R, pieces, pieces[p]);
            for (auto [axis, slot] : pieces[p].links) {
                const auto q = cached ? R.pieceIndex[slot] : slot;
                for (int c = 0; c < 8; ++c)
                    if (hex8::CORNER[c][axis]) unite(static_cast<int>(8 * p + c), 8 * q + c - (4 >> axis));
            }
        }
        // Nodes: distinct roots, ordered by (lattice id, root).
        std::vector<std::pair<std::int64_t, std::int32_t>> keys;
        std::vector<std::int32_t> root(slots);
        for (std::size_t s = 0; s < slots; ++s) {
            root[s] = find(static_cast<std::int32_t>(s));
            if (root[s] == static_cast<std::int32_t>(s)) {
                const auto e = eijk(R, pieces[s / 8].gid);
                const int c = static_cast<int>(s % 8);
                keys.emplace_back(node_id(R, e[0] + hex8::CORNER[c][0], e[1] + hex8::CORNER[c][1], e[2] + hex8::CORNER[c][2]),
                                  static_cast<std::int32_t>(s));
            }
        }
        std::sort(keys.begin(), keys.end());
        std::vector<std::int32_t> index_of(slots, -1);
        lattice->resize(keys.size());
        rep->resize(keys.size());
        if (members) members->assign(keys.size(), {});
        for (std::size_t n = 0; n < keys.size(); ++n) {
            (*lattice)[n] = keys[n].first;
            (*rep)[n] = keys[n].second;
            index_of[static_cast<std::size_t>(keys[n].second)] = static_cast<std::int32_t>(n);
        }
        for (std::size_t s = 0; s < slots; ++s) {
            const auto n = index_of[static_cast<std::size_t>(root[s])];
            pieces[s / 8].nodes[s % 8] = n;
            if (members) (*members)[static_cast<std::size_t>(n)].push_back(static_cast<std::int32_t>(s));
        }
    }

    // Only the two material tests depend on the grid. Keep their results per face and re-sum the incident
    // terms in canonical piece, axis and side order (subtracting the old terms would round differently).
    void support_faces(const Region& R, const MaterialGrid& grid, Piece& p, const Region* partner=nullptr) const {
        const auto& labels = scene->labels();
        const auto& sh = scene->shape();
        const auto e = eijk(R, p.gid);
        p.farFaces = p.slidingFaces = p.tiedFaces = p.coupledFaces = 0;
        p.coupleW.clear();
        for (int axis = 0; axis < 3; ++axis)
            for (int side = 0; side < 2; ++side) {
                const unsigned face = 1u << (2 * axis + side);
                auto n = e;
                n[axis] += side ? 1 : -1;
                if (n[axis] >= 0 && n[axis] < R.E[axis]) {
                    const auto gid = gid_of(R, n[0], n[1], n[2]);
                    const auto range = by_gid(R.pieces, gid);
                    if (range.first == range.second) {
                        const auto outside = element_bits(R, grid, gid);
                        if (side ? linked(R, p.bits, outside, axis) : linked(R, outside, p.bits, axis))
                            p.farFaces |= face;
                    }
                }
                // Sliding: a retained face sample whose neighbouring source cell across the face is a sliding label.
                // Tied: the same with a tied label.
                bool touch = false, tie = false;
                const bool wantSlide = !R.in->slidingLabels.empty(), wantTie = !R.in->tiedLabels.empty();
                const auto done = [&] { return (touch || !wantSlide) && (tie || !wantTie); };
                const int layer = side ? R.m - 1 : 0;
                for (int i = 0; i < R.m && !done(); ++i)
                    for (int j = 0; j < R.m && !done(); ++j) {
                        int x[3];
                        const int o1 = axis == 0 ? 1 : 0, o2 = axis == 2 ? 1 : 2;
                        x[axis] = layer; x[o1] = i; x[o2] = j;
                        if (!bit(p.bits, local(R, x[0], x[1], x[2]))) continue;
                        std::int64_t cell[3] = {e[0] * R.s + x[0] / 4, e[1] * R.s + x[1] / 4, e[2] * R.s + x[2] / 4};
                        const auto own = cell_of(cell[0], cell[1], cell[2]);
                        const bool released = !R.releasedTies.empty() && R.releasedTies.count(own);
                        cell[axis] += side ? 1 : -1;
                        if (cell[axis] < 0 || cell[axis] >= sh[static_cast<std::size_t>(axis)]) continue;
                        const auto across = cell_of(cell[0], cell[1], cell[2]);
                        // Only retained static anatomy supports: removed material and material owned by a
                        // body (an opened dura flap, a parked bone flap) do not.
                        const auto acrossLabel = labels[static_cast<std::size_t>(across)];
                        if ((R.sliding[acrossLabel] == 1 || R.tied[acrossLabel]) && grid.mask(across) && !grid.owner(across)) {
                            // S16: an intact interface with the coupled partner is coupled, not sliding.
                            if (R.sliding[acrossLabel] == 1 && !touch) {
                                if (!R.paired) touch = !couple_eligible(R,grid,own,across);
                                else if (!R.coupleLabel[acrossLabel]) touch = true;
                                else if (partner && couple_eligible(R,grid,own,across)) {
                                    // Intact partner outside the active cover retains the original
                                    // sliding support. A released face must never regain a tie.
                                    const auto& P=*partner;
                                    const auto range=by_gid(P.pieces,gid_of(P,cell[0]/P.s,cell[1]/P.s,cell[2]/P.s));
                                    const auto pair=R.in->name=="brain" ? std::make_pair(across,own) : std::make_pair(own,across);
                                    touch=range.first==range.second && !this->released.count(pair);
                                }
                            }
                            tie = tie || (R.tied[acrossLabel] && !released);
                        }
                    }
                if (touch) p.slidingFaces |= face;
                if (tie) p.tiedFaces |= face;
                if (!R.paired && !R.coupleLabel.empty()) couple_face(R, grid, p, e, axis, side);
            }
    }

    // S16. The interface of own cell ``own`` with ``across`` is intact: across holds a label of the coupled partner,
    // both cells are static anatomy (no body owns them) and neither was ever edited (current mask = rest mask). A cut
    // through either side, removed material or a reflected (moved) flap opens it for good: edits only clear.
    bool couple_eligible(const Region& R, const MaterialGrid& grid, std::int64_t own, std::int64_t across) const {
        if (R.coupleLabel.empty() || !R.coupleLabel[scene->labels()[static_cast<std::size_t>(across)]]) return false;
        const auto mask = grid.mask(across);
        return mask && !grid.owner(across) && mask == grid.rest_mask(across) && !grid.owner(own) &&
               grid.mask(own) == grid.rest_mask(own);
    }

    // S16. The coupled area of one element face of piece ``p``: per source cell on the face with an intact interface,
    // the fraction of its 16 facing sub-sample pairs retained on both sides times the integral of each face corner's
    // bilinear shape function over the cell's square of the face (lumped, exact on partial faces).
    void couple_face(const Region& R, const MaterialGrid& grid, Piece& p, const std::array<std::int64_t, 3>& e,
                     int axis, int side) const {
        const auto& sh = scene->shape();
        const int o1 = (axis + 1) % 3, o2 = (axis + 2) % 3;
        double w[4] = {};
        bool any = false;
        for (int i = 0; i < R.s; ++i)
            for (int j = 0; j < R.s; ++j) {
                std::int64_t own[3], acr[3];
                own[axis] = e[axis] * R.s + (side ? R.s - 1 : 0);
                own[o1] = e[o1] * R.s + i;
                own[o2] = e[o2] * R.s + j;
                bool inside = true;
                for (int a = 0; a < 3; ++a) {
                    acr[a] = own[a] + (a == axis ? (side ? 1 : -1) : 0);
                    inside = inside && own[a] < sh[a] && acr[a] >= 0 && acr[a] < sh[a];
                }
                if (!inside) continue;
                const auto oc = cell_of(own[0], own[1], own[2]), ac = cell_of(acr[0], acr[1], acr[2]);
                if (!couple_eligible(R, grid, oc, ac)) continue;
                const auto am = grid.mask(ac);
                int pairs = 0;
                for (int u = 0; u < 4; ++u)
                    for (int v = 0; v < 4; ++v) {
                        int q[3], r[3];
                        q[axis] = side ? R.m - 1 : 0; q[o1] = 4 * i + u; q[o2] = 4 * j + v;
                        r[axis] = side ? 0 : 3; r[o1] = u; r[o2] = v;
                        if (bit(p.bits, local(R, q[0], q[1], q[2])) && ((am >> ((r[0] * 4 + r[1]) * 4 + r[2])) & 1u)) ++pairs;
                    }
                if (!pairs) continue;
                any = true;
                const double a0 = double(i) / R.s, a1 = double(i + 1) / R.s, b0 = double(j) / R.s, b1 = double(j + 1) / R.s;
                const double I1[2] = {(a1 - a0) - (a1 * a1 - a0 * a0) / 2., (a1 * a1 - a0 * a0) / 2.};
                const double I2[2] = {(b1 - b0) - (b1 * b1 - b0 * b0) / 2., (b1 * b1 - b0 * b0) / 2.};
                const double area = R.area[axis] * pairs / 16.;
                for (int q1 = 0; q1 < 2; ++q1)
                    for (int q2 = 0; q2 < 2; ++q2) w[2 * q1 + q2] += area * I1[q1] * I2[q2];
            }
        if (!any) return;
        const int f = 2 * axis + side;
        p.coupledFaces |= 1u << f;
        if (p.coupleW.empty()) p.coupleW.assign(24, 0.);
        for (int k = 0; k < 4; ++k) p.coupleW[static_cast<std::size_t>(4 * f + k)] = w[k];
    }

    // S18. Decide the incident piece by the retained sample on its own side, then
    // evaluate both shape functions at the common point, without a normal offset.
    Embedding incident(const Region& R, std::array<std::int64_t,3> cell, int sub, Vec3 point) const {
        int j[3] = {sub/16, sub/4%4, sub%4};
        for (int a=0; a<3; ++a) {
            j[a] += 4*(cell[a]%R.s);
            cell[a] /= R.s;
        }
        const auto range = by_gid(R.pieces, gid_of(R,cell[0],cell[1],cell[2]));
        const auto index = local(R,j[0],j[1],j[2]);
        for (auto it=range.first; it!=range.second; ++it)
            if (bit(it->bits,index)) return witness(R,point,static_cast<int>(it-R.pieces.begin()));
        return {};
    }

    // Enumerate the dura only. Integrate each retained facing sub-square at
    // its midpoint. Unlike the old element face test, this works inside either mesh.
    void interface_points(Region& D, Region& B, const MaterialGrid& grid) {
        // Both covers are now synchronized. Never read a live partner from
        // the asynchronous preparation of an individual region.
        for (auto* r : {&B,&D}) if (!r->in->slidingLabels.empty()) {
            bool changed=false;
            for (auto& piece : r->pieces) {
                const auto old=piece.slidingFaces;
                support_faces(*r,grid,piece,r==&B ? &D : &B);
                changed |= old!=piece.slidingFaces;
            }
            if (changed) {
                for (std::size_t n=0;n<r->nodeLattice.size();++n) sum_support(*r,n);
                static_components(*r);
            }
        }
        D.seam.clear(); B.seam.clear();
        D.represented.clear(); B.represented.clear();
        const auto& shape = scene->shape();
        std::int64_t previous = -1;
        std::vector<M3> rotation(D.pieces.size());
        std::vector<bool> rotated(D.pieces.size());
        for (const auto& piece : D.pieces) {
            if (piece.gid == previous) continue;
            previous = piece.gid;
            const auto e = eijk(D,piece.gid);
            for (int i=0; i<D.s; ++i) for (int j=0; j<D.s; ++j) for (int k=0; k<D.s; ++k) {
                const std::array<std::int64_t,3> c{e[0]*D.s+i,e[1]*D.s+j,e[2]*D.s+k};
                if (c[0]>=shape[0] || c[1]>=shape[1] || c[2]>=shape[2]) continue;
                const auto d = cell_of(c[0],c[1],c[2]);
                if (D.slot[scene->labels()[d]]<0 || !grid.mask(d)) continue;
                for (int axis=0; axis<3; ++axis) for (int sign : {-1,1}) {
                    auto q=c;
                    q[axis]+=sign;
                    if (q[axis]<0 || q[axis]>=shape[axis]) continue;
                    const auto b = cell_of(q[0],q[1],q[2]);
                    if (!couple_eligible(D,grid,d,b) || released.count({d,b})) continue;
                    const auto dm=grid.mask(d), bm=grid.mask(b);
                    // Two equal weights at +/-sqrt(5)/8 reproduce the first
                    // three moments of the four sample centres. On two full
                    // cells the field traces are bilinear, so their stiffness
                    // and cross products are exact with four instead of 16
                    // evaluations. Keep all actual points on a partial face.
                    const bool full=dm==GRID_FULL && bm==GRID_FULL;
                    const int count=full?2:4;
                    const double area=D.area[axis]/(count*count*D.s*D.s);
                    for (int u=0; u<count; ++u) for (int v=0; v<count; ++v) {
                        int t[3];
                        t[axis]=sign>0?3:0;
                        t[(axis+1)%3]=u; t[(axis+2)%3]=v;
                        const int l=16*t[0]+4*t[1]+t[2];
                        t[axis]=3-t[axis];
                        const int m=16*t[0]+4*t[1]+t[2];
                        if (!(dm>>l&1) || !(bm>>m&1)) continue;
                        Vec3 x;
                        if (full) {
                            double voxel[]={double(c[0]),double(c[1]),double(c[2])};
                            voxel[axis]+=.5*sign;
                            voxel[(axis+1)%3]+=(2*u-1)*std::sqrt(5.)/8.;
                            voxel[(axis+2)%3]+=(2*v-1)*std::sqrt(5.)/8.;
                            x=scene->to_ras({voxel[0],voxel[1],voxel[2]});
                        } else x=(grid.sample_centre(d,l)+grid.sample_centre(b,m))*.5;
                        const auto de=incident(D,c,l,x), be=incident(B,q,m,x);
                        if (de.piece<0 || be.piece<0) continue;
                        if (!rotated[de.piece]) {
                            double localU[24];
                            gather(D,D.pieces[de.piece],D.u,localU);
                            rotation[de.piece]=hex8::rotation(D.ref,localU);
                            rotated[de.piece]=true;
                        }
                        const auto& r=rotation[de.piece];
                        auto a=D.normal[axis];
                        if (physics::dot(a,grid.sample_centre(d,l)-grid.sample_centre(b,m))<0.) a=-1.*a;
                        const Vec3 n{r[0]*a.x+r[1]*a.y+r[2]*a.z,r[3]*a.x+r[4]*a.y+r[5]*a.z,r[6]*a.x+r[7]*a.y+r[8]*a.z};
                        D.seam.push_back({de,be,n,area,d,b});
                        B.seam.push_back({be,de,n,area,d,b});
                        D.represented.emplace(d,b);
                        B.represented.emplace(b,d);
                    }
                }
            }
        }
    }

    static Vec3 sample_field(const Region& R, const Embedding& e, const std::vector<double>& x) {
        Vec3 u;
        for (int j=0; j<8; ++j) {
            const auto i=3*R.pieces[e.piece].nodes[j];
            u=u+e.w[j]*Vec3{x[i],x[i+1],x[i+2]};
        }
        return u;
    }

    Vec3 traction(const SeamPoint& p, Vec3 gap) const {
        return p.area*(coupleKt*gap+(coupleKn-coupleKt)*physics::dot(p.n,gap)*p.n);
    }

    static void transpose_add(const Region& R, const Embedding& e, Vec3 f, std::vector<double>& y) {
        for (int j=0; j<8; ++j) {
            const auto i=3*R.pieces[e.piece].nodes[j];
            y[i]+=e.w[j]*f.x; y[i+1]+=e.w[j]*f.y; y[i+2]+=e.w[j]*f.z;
        }
    }

    void seam_ranks(const Region& R, std::vector<softsolve::Rank>& ranks) const {
        for (const auto& p : R.seam) {
            softsolve::Rank r;
            r.piece=p.self.piece;
            std::copy_n(p.self.w,8,r.w);
            r.k=p.area*coupleKt;
            ranks.push_back(r);
            r.directional=true;
            r.n[0]=p.n.x; r.n[1]=p.n.y; r.n[2]=p.n.z;
            r.k=p.area*(coupleKn-coupleKt);
            ranks.push_back(r);
        }
    }

    // S16. The partner field at each coupled corner: for every (piece, corner, face) in canonical order, the partner's
    // displacement at the centre of the partner sub-sample next to the node across that face (zero where the partner
    // holds no active piece: it is at rest there). R.coupleRhs = sum K u_partner per node. Gauss-Seidel in scene order:
    // a region stepped later this tick sees its partner's new field, an earlier one the partner's field of the tick before.
    void coupling_targets(Region& R, const Region& P, std::vector<Vec3>* seen) const {
        R.coupleRhs.assign(3 * R.nodeLattice.size(), 0.);
        if (seen) seen->clear();
        for (const auto& p : R.pieces) {
            if (!p.coupledFaces || R.free_piece(p)) continue;
            const auto e = eijk(R, p.gid);
            for (int c = 0; c < 8; ++c)
                for (int a = 0; a < 3; ++a) {
                    const double w = couple_weight(p, c, a);
                    if (!(w > 0.)) continue;
                    const int side = hex8::CORNER[c][a], o1 = (a + 1) % 3, o2 = (a + 2) % 3;
                    double v[3];
                    for (int b = 0; b < 3; ++b) v[b] = double((e[b] + hex8::CORNER[c][b]) * R.s) - .5;
                    v[a] += side ? .375 : -.375;
                    v[o1] += hex8::CORNER[c][o1] ? -.125 : .125;
                    v[o2] += hex8::CORNER[c][o2] ? -.125 : .125;
                    const auto emb = embed_voxel(P, {v[0], v[1], v[2]});
                    const Vec3 t = emb.piece >= 0 ? displacement(P, emb) : Vec3{};
                    if (seen) seen->push_back(t);
                    const Vec3 nn = R.normal[a];
                    const double dn = (coupleKn - coupleKt) * w * physics::dot(nn, t);
                    const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
                    R.coupleRhs[3 * n] += coupleKt * w * t.x + dn * nn.x;
                    R.coupleRhs[3 * n + 1] += coupleKt * w * t.y + dn * nn.y;
                    R.coupleRhs[3 * n + 2] += coupleKt * w * t.z + dn * nn.z;
                }
        }
    }

    // S16. The coupling's spring force after a solve: sum over nodes of |K u - sum K u_partner| (N).
    static double coupling_force(const Region& R) {
        double total = 0.;
        if (R.coupleRhs.size() != 3 * R.couple.size() || R.u.size() != R.coupleRhs.size()) return 0.;
        for (std::size_t n = 0; n < R.couple.size(); ++n) {
            const auto& q = R.couple[n];
            if (q[0] == 0. && q[4] == 0. && q[8] == 0.) continue;
            const double a = R.u[3 * n], b = R.u[3 * n + 1], c = R.u[3 * n + 2];
            const Vec3 f{q[0] * a + q[1] * b + q[2] * c - R.coupleRhs[3 * n], q[3] * a + q[4] * b + q[5] * c - R.coupleRhs[3 * n + 1],
                         q[6] * a + q[7] * b + q[8] * c - R.coupleRhs[3 * n + 2]};
            total += norm(f);
        }
        return total;
    }

    // S16. The face-corner weight of corner ``c`` of piece ``p`` on the face normal to ``a`` (0 when not coupled).
    static double couple_weight(const Piece& p, int c, int a) {
        const int f = 2 * a + hex8::CORNER[c][a];
        if (!((p.coupledFaces >> f) & 1u)) return 0.;
        return p.coupleW[static_cast<std::size_t>(4 * f + 2 * hex8::CORNER[c][(a + 1) % 3] + hex8::CORNER[c][(a + 2) % 3])];
    }

    void sum_support(Region& R, std::size_t n) const {
        auto& s = R.slide[n];
        s = {};
        if (R.couple.size() != R.slide.size()) R.couple.resize(R.slide.size());
        auto& cpl = R.couple[n];
        cpl = {};
        double muArea = 0., massKg = 0., weightKg = 0.;
        for (auto [slot, c] : R.incident[R.nodeSlot[n]]) {
            const auto& p = R.pieces[R.pieceIndex[slot]];
            massKg += p.massKg / 8.;
            weightKg += p.weightKg / 8.;
            for (int a = 0; a < 3; ++a) {
                const unsigned face = 1u << (2 * a + hex8::CORNER[c][a]);
                if (p.farFaces & face) muArea += p.mu * R.area[a] / 4.;
                if (p.slidingFaces & face) {
                    const double k = R.in->slidingPenaltyRatio * p.mu * R.area[a] / R.height[a] / 4.;
                    const Vec3 nn = R.normal[a];
                    const double nv[3] = {nn.x, nn.y, nn.z};
                    for (int i = 0; i < 3; ++i)
                        for (int j = 0; j < 3; ++j) s[3 * i + j] += k * nv[i] * nv[j];
                }
                if (p.tiedFaces & face) {
                    const double k = R.in->tiedPenaltyRatio * p.mu * R.area[a] / R.height[a] / 4.;
                    for (int i = 0; i < 3; ++i) s[4 * i] += k;
                }
                // S16: K = kt w I + (kn - kt) w n n^T, w the corner's share of the coupled area (mm^2).
                if (const double w = couple_weight(p, c, a); w > 0.) {
                    const Vec3 nn = R.normal[a];
                    const double nv[3] = {nn.x, nn.y, nn.z};
                    for (int i = 0; i < 3; ++i)
                        for (int j = 0; j < 3; ++j)
                            cpl[3 * i + j] += (coupleKn - coupleKt) * w * nv[i] * nv[j] + (i == j ? coupleKt * w : 0.);
                }
            }
        }
        R.nodeMassKg[n] = massKg;
        R.nodeWeightKg[n] = weightKg;
        R.robin[n] = muArea > 0. ? R.in->robinCoefficient * muArea / std::max(norm(R.nodeRest[n] - R.centre), R.edgeMax) : 0.;
    }

    void node_terms(Region& R) const {
        const std::size_t N = R.nodeLattice.size();
        R.nodeRest.resize(N);
        R.robin.resize(N);
        R.slide.resize(N);
        R.nodeMassKg.resize(N);
        R.nodeWeightKg.resize(N);
        R.incident.resize(std::max(N, R.incident.size()));
        for (auto& list : R.incident) list.clear();
        for (const auto& p : R.pieces)
            for (int c = 0; c < 8; ++c) R.incident[R.nodeSlot[p.nodes[c]]].emplace_back(p.slot, c);
        for (std::size_t n = 0; n < N; ++n) {
            R.nodeRest[n] = node_rest(R, R.nodeLattice[n]);
            sum_support(R, n);
        }
    }

    void derive(Region& R, const MaterialGrid& grid) {
        // A declaration may have kept exactly the old pieces (and their non-dense slot numbers).
        R.pieceIndex.assign(std::max(R.pieces.size(), R.pieceIndex.size()), -1);
        for (std::size_t p = 0; p < R.pieces.size(); ++p) {
            R.pieceIndex[R.pieces[p].slot] = static_cast<int>(p);
            support_faces(R, grid, R.pieces[p]);
        }
        R.nodeSlot.resize(R.nodeLattice.size());
        std::iota(R.nodeSlot.begin(), R.nodeSlot.end(), 0);
        node_terms(R);
        components(R);
        R.topoValid = true;
        R.embValid = false;
        R.solverTopo = false;
    }

    void components(Region& R) const {
        const std::size_t N = R.nodeLattice.size();
        // Components (union of the nodes of each piece).
        std::vector<std::int32_t> up(N);
        std::iota(up.begin(), up.end(), 0);
        const auto find = [&](std::int32_t x) {
            while (up[static_cast<std::size_t>(x)] != x) x = up[static_cast<std::size_t>(x)] = up[static_cast<std::size_t>(up[static_cast<std::size_t>(x)])];
            return x;
        };
        for (const auto& p : R.pieces)
            for (int c = 1; c < 8; ++c) {
                auto a = find(p.nodes[0]), b = find(p.nodes[static_cast<std::size_t>(c)]);
                if (a != b) up[static_cast<std::size_t>(std::max(a, b))] = std::min(a, b);
            }
        R.component.assign(N, 0);
        std::vector<std::int32_t> label(N, -1);
        std::int32_t count = 0;
        for (std::size_t n = 0; n < N; ++n) {
            const auto r = find(static_cast<std::int32_t>(n));
            if (label[static_cast<std::size_t>(r)] < 0) label[static_cast<std::size_t>(r)] = count++;
            R.component[n] = label[static_cast<std::size_t>(r)];
        }

        R.elements = 0;
        for (std::size_t i = 0; i < R.pieces.size(); ++i)
            if (!i || R.pieces[i].gid != R.pieces[i - 1].gid) ++R.elements;
        // Empty elements do not survive in an automatic region's archive. Drop them here too,
        // so a restore after a cut cannot create or suppress a subsequent decision.
        if (R.automatic && R.elements != static_cast<std::int64_t>(R.candidates.size())) {
            R.candidates.clear();
            for (const auto& piece : R.pieces)
                if (R.candidates.empty() || R.candidates.back() != piece.gid) R.candidates.push_back(piece.gid);
        }
        R.compNodes.assign(static_cast<std::size_t>(count), {});
        R.compPieces.assign(static_cast<std::size_t>(count), {});
        for (std::size_t n = 0; n < N; ++n) R.compNodes[static_cast<std::size_t>(R.component[n])].push_back(static_cast<std::int32_t>(n));
        for (std::size_t p = 0; p < R.pieces.size(); ++p)
            R.compPieces[static_cast<std::size_t>(R.component[static_cast<std::size_t>(R.pieces[p].nodes[0])])].push_back(static_cast<std::int32_t>(p));
        static_components(R);
    }

    void static_components(Region& R) const {
        R.componentStatic.assign(R.compNodes.size(), 0);
        for (std::size_t n = 0; n < R.nodeLattice.size(); ++n) {
            const auto& s = R.slide[n];
            const bool coupled = !R.coupleLabel.empty() && n < R.couple.size() &&
                                 (R.couple[n][0] > 0. || R.couple[n][4] > 0. || R.couple[n][8] > 0.);
            if (R.robin[n] > 0. || s[0] > 0. || s[4] > 0. || s[8] > 0. || coupled) R.componentStatic[static_cast<std::size_t>(R.component[n])] = 1;
        }
    }

    // Snapshot only the region. Existing pieces already have their material measures. New pieces
    // need the bits of the entering elements, never the world's mutable grid or publication arrays.
    void prepare(Region& R, const MaterialGrid& grid) {
        auto next = std::make_shared<Region>();
        static_cast<Geometry&>(*next) = R;
        next->centre = R.pending.centre;
        next->half = R.pending.half;
        next->declared = next->automatic = true;
        next->density = R.density;
        next->submerged = R.submerged;
        next->immersed = R.immersed;
        next->candidates = R.pending.ids;
        next->syncedRevision = grid.revision();
        std::set_symmetric_difference(R.candidates.begin(), R.candidates.end(), next->candidates.begin(),
                                      next->candidates.end(), std::back_inserter(next->supportDirty));
        next->pieces.reserve(next->candidates.size());
        for (auto gid : next->candidates) {
            const auto [first, last] = by_gid(R.pieces, gid);
            if (first == last) {
                Piece entering;
                entering.gid = gid;
                entering.bits = element_bits(R, grid, gid);
                next->pieces.push_back(std::move(entering));
            } else next->pieces.insert(next->pieces.end(), first, last);
        }
        R.pending.prepared = pool->prepare([this, next, delay = delayMs] {
            const double start = now_ms();
            if (delay) std::this_thread::sleep_for(std::chrono::milliseconds(delay));
            auto& T = *next;
            // Only the entering pieces and the one-face ring of the symmetric difference
            // can have new support faces. The edit journal repairs all intervening grid changes.
            auto& dirty = T.supportDirty;
            const auto count = dirty.size();
            for (std::size_t i = 0; i < count; ++i) {
                const auto e = eijk(T, dirty[i]);
                for (int axis = 0; axis < 3; ++axis)
                    for (int side : {-1, 1}) {
                        auto a = e;
                        a[axis] += side;
                        if (a[axis] >= 0 && a[axis] < T.E[axis]) dirty.push_back(gid_of(T, a[0], a[1], a[2]));
                    }
            }
            std::sort(dirty.begin(), dirty.end());
            dirty.erase(std::unique(dirty.begin(), dirty.end()), dirty.end());
            auto input = std::move(T.pieces);
            T.pieces.reserve(input.size());
            for (auto& p : input) {
                if (p.slot >= 0) T.pieces.push_back(std::move(p));
                else for (auto& part : split(T, p.gid, p.bits)) {
                    measure(T, part);
                    T.pieces.push_back(std::move(part));
                }
            }
            number_nodes(T, T.pieces, &T.nodeLattice, &T.nodeRep, nullptr);
            T.pieceIndex.resize(T.pieces.size());
            std::iota(T.pieceIndex.begin(), T.pieceIndex.end(), 0);
            T.nodeSlot.resize(T.nodeLattice.size());
            std::iota(T.nodeSlot.begin(), T.nodeSlot.end(), 0);
            node_terms(T);
            components(T);
            T.topoValid = true;
            T.fullCheck = false;
            Pool serial(1);
            solver_topology(T, serial);
            embeddings(T);
            T.prepareMs = now_ms() - start;
            return next;
        });
    }

    // Transfer only at the fixed boundary. A common node inherits the first retained corner
    // in canonical order, including when the first piece at that node is newly admitted.
    static void transfer(Region& T, Region& R) {
        std::vector<int> source(T.nodeLattice.size(), -1);
        for (auto& p : T.pieces) {
            const auto [first, last] = by_gid(R.pieces, p.gid);
            auto parent = std::find_if(first, last, [&](const Piece& q) { return bit(q.bits, p.anchor); });
            if (parent == last) {
                p.z.assign(T.in->memorySize(), 0.);
                continue;
            }
            p.z = parent->z;
            for (int c = 0; c < 8; ++c)
                if (source[p.nodes[c]] < 0) source[p.nodes[c]] = parent->nodes[c];
        }
        const auto gather = [&](const auto& old, auto& x) {
            x.assign(3 * source.size(), 0.);
            for (std::size_t n = 0; n < source.size(); ++n)
                if (source[n] >= 0) std::copy_n(&old[3 * source[n]], 3, &x[3 * n]);
        };
        gather(R.u, T.u);
        gather(R.v, T.v);
        T.history.resize(R.history.size());
        for (std::size_t i = 0; i < R.history.size(); ++i) gather(R.history[i], T.history[i]);
        T.pairs = std::move(R.pairs);
        T.mobile = std::move(R.mobile);
        T.pins = std::move(R.pins);
        T.loads = std::move(R.loads);
        T.holds = std::move(R.holds);
        T.dirichlet = std::move(R.dirichlet);
        T.contacts = std::move(R.contacts);
        T.exposure = std::move(R.exposure);
        T.unconverged = R.unconverged;
        T.fallbackTicks = R.fallbackTicks;
        T.rejectedSettles = R.rejectedSettles;
        T.settleDue = R.settleDue;
        T.atRest = false;
        T.pubPialKeys = std::move(R.pubPialKeys);
        T.pubPialRows = std::move(R.pubPialRows);
        T.pubDefKeys = std::move(R.pubDefKeys);
        T.pubDefRows = std::move(R.pubDefRows);
        T.report = std::move(R.report);
    }

    void finish(Region& R, const MaterialGrid& grid) {
        auto& d = R.pending;
        const bool late = d.prepared.wait_for(std::chrono::seconds(0)) != std::future_status::ready;
        const double start = now_ms();
        auto next = d.prepared.get();
        const double wait = late ? now_ms() - start : 0.;
        auto& T = *next;
        const auto since = grid.changes_since(T.syncedRevision);
        if (since.overflow || fullRebuild) {
            // Journal lost, or differential oracle: materialise the decision against the live grid.
            R.centre = d.centre;
            R.half = d.half;
            R.candidates = std::move(d.ids);
            R.pending = {};
            R.fullCheck = true;
            if (sync_region(R, grid)) R.pendingTopologyChange = true;
            R.prepareMs = T.prepareMs;
        } else {
            // Catch up edits before gathering history. Re-numbering expects full-sized vectors.
            if (!since.cells.empty()) {
                T.u.resize(3 * T.nodeLattice.size());
                T.v.resize(T.u.size());
                edit(T, grid, since.cells);
                T.syncedRevision = grid.revision();
            }
            const bool newMass = T.density != R.density || T.submerged != R.submerged || T.immersed != R.immersed;
            if (newMass) {
                T.density = R.density;
                T.submerged = R.submerged;
                T.immersed = R.immersed;
                for (auto& p : T.pieces) mass(T, p);
            }
            std::vector<std::uint8_t> affected(T.nodeLattice.size(), newMass);
            for (auto gid : T.supportDirty) {
                const auto [first, last] = by_gid(T.pieces, gid);
                for (auto it = first; it != last; ++it) {
                    support_faces(T, grid, *it);
                    for (auto n : it->nodes) affected[n] = 1;
                }
            }
            T.supportDirty.clear();
            for (std::size_t n = 0; n < affected.size(); ++n)
                if (affected[n]) sum_support(T, n);
            static_components(T);
            // An install whose pieces are exactly the old ones (only empty elements entered or left) changes nothing
            // the step sees: the region keeps its rest and the tick is no topology change.
            bool same = T.pieces.size() == R.pieces.size();
            for (std::size_t p = 0; same && p < T.pieces.size(); ++p)
                same = T.pieces[p].gid == R.pieces[p].gid && T.pieces[p].anchor == R.pieces[p].anchor &&
                       T.pieces[p].bits == R.pieces[p].bits;
            if (wakeRows) same = false;   // reference: every install is a topology change (before S4)
            // The far-field springs depend on the declared centre: a moved centre changes the equilibrium.
            const bool pending = R.pendingTopologyChange,
                       rest = same && R.atRest && !pending && norm(T.centre - R.centre) == 0.;
            if (same) T.schedule = std::move(R.schedule);
            else R.schedule.invalidate(R.discarded);
            T.discarded = R.discarded;
            transfer(T, R);
            // S16: the partner field of the last solve, in canonical order (an unchanged install keeps the entries).
            T.coupleSeen = R.coupleSeen;
            T.atRest = rest;
            T.pendingTopologyChange = !same || pending;
            T.preparedGraph = T.solverTopo;
            R = std::move(T);
        }
        R.installed = true;
        R.late = late;
        R.waitMs = wait;
    }

    // ------------------------------------------------------------------------------------------------ embedding

    // The piece holding rest point ``x`` (voxel ``vox``) and its corner weights, or piece -1.
    Embedding embed(const Region& R, Vec3 rest) const {
        const Vec3 vox = scene->to_voxel(rest);
        return embed_voxel(R, vox);
    }

    // A point on an element face belongs to the element below it on that axis when the one above holds no piece.
    Embedding embed_voxel(const Region& R, Vec3 vox) const {
        Embedding out;
        const double q[3] = {(vox.x + .5) / R.s, (vox.y + .5) / R.s, (vox.z + .5) / R.s};
        std::int64_t base[3];
        double frac[3];
        for (int a = 0; a < 3; ++a) {
            if (!std::isfinite(q[a])) return out;
            base[a] = static_cast<std::int64_t>(std::floor(q[a]));
            frac[a] = q[a] - static_cast<double>(base[a]);
        }
        for (int option = 0; option < 8; ++option) {
            std::int64_t e[3];
            double t[3];
            bool ok = true;
            for (int a = 0; a < 3 && ok; ++a) {
                const bool back = (option >> a) & 1;
                if (back && frac[a] != 0.) ok = false;
                e[a] = base[a] - (back ? 1 : 0);
                t[a] = back ? 1. : frac[a];
                ok = ok && e[a] >= 0 && e[a] < R.E[static_cast<std::size_t>(a)];
            }
            if (!ok) continue;
            out = embed_in(R, e, t);
            if (out.piece >= 0) return out;
        }
        return out;
    }

    Embedding embed_in(const Region& R, const std::int64_t e[3], const double t[3]) const {
        Embedding out;
        const auto gid = gid_of(R, e[0], e[1], e[2]);
        const auto range = by_gid(R.pieces, gid);
        if (range.first == range.second) return out;
        // The containing sample and the nearest retained sample necessarily choose
        // the same piece here, including in a cut element with a vacant query point.
        if (!searchSinglePiece && range.second - range.first == 1 && range.first->count > 0) {
            out.piece = static_cast<std::int32_t>(range.first - R.pieces.begin());
            hex8::corner_weights(t, out.w);
            return out;
        }
        int x[3];
        for (int a = 0; a < 3; ++a) x[a] = std::min(R.m - 1, std::max(0, static_cast<int>(std::floor(t[a] * R.m))));
        const int at = local(R, x[0], x[1], x[2]);
        std::int32_t piece = -1;
        for (auto it = range.first; it != range.second && piece < 0; ++it)
            if (bit(it->bits, at)) piece = static_cast<std::int32_t>(it - R.pieces.begin());
        if (piece < 0) {   // nearest retained sample of the element (ties: lowest local index)
            double best = 1e300;
            for (auto it = range.first; it != range.second; ++it)
                for (int idx = 0; idx < R.m * R.m * R.m; ++idx) {
                    if (!bit(it->bits, idx)) continue;
                    const int zz = idx % R.m, yy = (idx / R.m) % R.m, xx = idx / (R.m * R.m);
                    const double d = double(xx - x[0]) * (xx - x[0]) + double(yy - x[1]) * (yy - x[1]) + double(zz - x[2]) * (zz - x[2]);
                    if (d < best) {
                        best = d;
                        piece = static_cast<std::int32_t>(it - R.pieces.begin());
                    }
                }
        }
        out.piece = piece;
        hex8::corner_weights(t, out.w);
        return out;
    }

    Vec3 displacement(const Region& R, const Embedding& e) const {
        Vec3 d;
        if (e.piece < 0) return d;
        const auto& p = R.pieces[static_cast<std::size_t>(e.piece)];
        for (int c = 0; c < 8; ++c) {
            const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
            d.x += e.w[c] * R.u[3 * n];
            d.y += e.w[c] * R.u[3 * n + 1];
            d.z += e.w[c] * R.u[3 * n + 2];
        }
        return d;
    }

    // Edits only remove material. No new cell or vertex key can appear between declarations. A vertex on a
    // shared boundary can, however, move to another element when its preferred element disappears.
    void embed_element(Region& R, std::int64_t gid, bool update) const {
        const auto* soft = scene->soft();
        const auto& labels = scene->labels();
        const auto& sh = scene->shape();
        const auto pieces = by_gid(R.pieces, gid);
        const auto p = static_cast<std::size_t>(pieces.first - R.pieces.begin());
        const auto end = static_cast<std::size_t>(pieces.second - R.pieces.begin());
        const auto store = [&](auto& keys, auto& rows, auto key, Embedding emb) {
            if (emb.piece >= 0) emb.piece = R.pieces[emb.piece].slot;
            if (update) {
                const auto it = std::lower_bound(keys.begin(), keys.end(), key);
                if (it != keys.end() && *it == key) rows[it - keys.begin()] = emb;
            } else if (emb.piece >= 0) {
                keys.push_back(key);
                rows.push_back(emb);
            }
        };
        const auto e = eijk(R, gid);
        // Cells: the piece with most of the cell's samples (ties: the lower piece).
        for (int ci = 0; ci < R.s; ++ci)
            for (int cj = 0; cj < R.s; ++cj)
                for (int ck = 0; ck < R.s; ++ck) {
                    const std::int64_t i = e[0] * R.s + ci, j = e[1] * R.s + cj, k = e[2] * R.s + ck;
                    if (i >= sh[0] || j >= sh[1] || k >= sh[2]) continue;
                    const auto cell = cell_of(i, j, k);
                    if (R.slot[labels[static_cast<std::size_t>(cell)]] < 0) continue;
                    std::int32_t best = -1;
                    int most = 0;
                    for (std::size_t q = p; q < end; ++q) {
                        int count = 0;
                        for (int a = 0; a < 4; ++a)
                            for (int b = 0; b < 4; ++b)
                                for (int c = 0; c < 4; ++c)
                                    count += bit(R.pieces[q].bits, local(R, ci * 4 + a, cj * 4 + b, ck * 4 + c));
                        if (count > most) {
                            most = count;
                            best = static_cast<std::int32_t>(q);
                        }
                    }
                    if (best < 0 && !update) continue;
                    Embedding emb;
                    emb.piece = best;
                    const double t[3] = {(ci + .5) / R.s, (cj + .5) / R.s, (ck + .5) / R.s};
                    hex8::corner_weights(t, emb.w);
                    store(R.defCell, R.defEmb, cell, emb);
                }
        if (soft) {
            const auto range = std::equal_range(R.pialByElement.begin(), R.pialByElement.end(),
                                                std::make_pair(gid, std::int32_t(-1)),
                                                [](const auto& a, const auto& b) { return a.first < b.first; });
            for (auto it = range.first; it != range.second; ++it) {
                const auto idx = static_cast<std::size_t>(it->second);
                const Vec3 vox{double(soft->pial.ijk[3 * idx]), double(soft->pial.ijk[3 * idx + 1]), double(soft->pial.ijk[3 * idx + 2])};
                const auto emb = embed_voxel(R, vox);
                store(R.pialIndex, R.pialEmb, it->second, emb);
            }
        }
    }

    Vec3 cached_displacement(const Region& R, Embedding e) const {
        if (e.piece >= 0) e.piece = R.pieceIndex[e.piece];
        return displacement(R, e);
    }

    void embeddings(Region& R) {
        if (R.embValid) return;
        R.pialIndex.clear();
        R.pialEmb.clear();
        R.defCell.clear();
        R.defEmb.clear();
        for (std::size_t p = 0; p < R.pieces.size(); ++p)
            if (p == 0 || R.pieces[p - 1].gid != R.pieces[p].gid) embed_element(R, R.pieces[p].gid, false);
        // Cells ascend by construction only within an element: sort (cell, embedding) pairs.
        std::vector<std::size_t> order(R.defCell.size());
        std::iota(order.begin(), order.end(), 0);
        std::sort(order.begin(), order.end(), [&](std::size_t a, std::size_t b) { return R.defCell[a] < R.defCell[b]; });
        std::vector<std::int64_t> cells(order.size());
        std::vector<Embedding> embs(order.size());
        for (std::size_t i = 0; i < order.size(); ++i) {
            cells[i] = R.defCell[order[i]];
            embs[i] = R.defEmb[order[i]];
        }
        R.defCell = std::move(cells);
        R.defEmb = std::move(embs);
        std::vector<std::size_t> porder(R.pialIndex.size());
        std::iota(porder.begin(), porder.end(), 0);
        std::sort(porder.begin(), porder.end(), [&](std::size_t a, std::size_t b) { return R.pialIndex[a] < R.pialIndex[b]; });
        std::vector<std::int32_t> pidx;
        std::vector<Embedding> pemb;
        for (std::size_t i = 0; i < porder.size(); ++i) {
            if (!pidx.empty() && pidx.back() == R.pialIndex[porder[i]]) continue;   // found through two elements
            pidx.push_back(R.pialIndex[porder[i]]);
            pemb.push_back(R.pialEmb[porder[i]]);
        }
        R.pialIndex = std::move(pidx);
        R.pialEmb = std::move(pemb);
        R.embValid = true;
    }

    // ---------------------------------------------------------------------------------------------------- step

    struct System {
        std::vector<hex8::Tangent> tangent;
        std::vector<hex8::SpinTangent> spin;
        std::vector<double> pmu, pkappa;            // per piece: effective shear and bulk moduli
        std::vector<std::uint8_t> fixed;            // per dof
        std::vector<double> diag;                   // per node: M / h^2 + far field (isotropic)
        double supportScale = 1.;                   // 1 + sum gamma_b r_b: supports carry the instantaneous modulus
        std::vector<Embedding> holdEmb, loadEmb, contactEmb;
        std::vector<std::uint8_t> contactActive;
    };

    // At a cut, a face query can coincide with a virtual node of a different
    // component. Evaluate shape functions in the recorded source element.
    Embedding witness(const Region& R, Vec3 rest, int piece) const {
        if (piece < 0) return embed(R,rest);
        const auto e = eijk(R,R.pieces[piece].gid);
        const auto v = scene->to_voxel(rest);
        const double t[3] = {(v.x+.5)/R.s-e[0],(v.y+.5)/R.s-e[1],(v.z+.5)/R.s-e[2]};
        Embedding out;
        out.piece = piece;
        hex8::corner_weights(t,out.w);
        return out;
    }

    static Vec3 field_at(const Region& R, const Embedding& e, const std::vector<double>& x) {
        Vec3 u;
        for (int j=0; j<8; ++j) {
            const auto i = 3*R.pieces[e.piece].nodes[j];
            u = u + e.w[j]*Vec3{x[i],x[i+1],x[i+2]};
        }
        return u;
    }

    double opposite(const Region& R, const ContactRow& row, const std::vector<double>& x) const {
        if (row.opposite < 0) return 0.;
        return physics::dot(row.normal,field_at(R,witness(R,row.otherRest,row.opposite),x));
    }

    // Eliminate the six body increments from the active penalty system.
    // D = M/dt² + J' k J, U = H' k J (H embeds the Hex8 displacement).
    // Cholesky whitening gives A - (U/L') (U/L')', applied only on the fine
    // grid. The existing multigrid hierarchy still preconditions A.
    struct BodyProjection {
        using Six = softsolve::Six;
        struct Block {
            std::array<Six,6> L{};
            Six rhs{}, candidate{};
            ImpactMetric* body = nullptr;
            std::map<std::size_t,Six> nodes;
            Six forward(Six a) const {
                for (int i = 0; i < 6; ++i) {
                    for (int j = 0; j < i; ++j) a[i] -= L[i][j]*a[j];
                    a[i] /= L[i][i];
                }
                return a;
            }
            void factor() {
                for (int i = 0; i < 6; ++i) for (int j = 0; j <= i; ++j) {
                    double v = L[i][j];
                    for (int k = 0; k < j; ++k) v -= L[i][k]*L[j][k];
                    L[i][j] = i == j ? std::sqrt(v) : v/L[j][j];
                }
                rhs = forward(rhs);
                for (auto& [dof, v] : nodes) v = forward(v);
            }
        };
        std::map<std::uint32_t,Block> blocks;
        std::vector<std::pair<Block*,Six>> rows;
        static double inner(const Six& a, const Six& b) {
            return std::inner_product(a.begin(),a.end(),b.begin(),0.);
        }
        void assemble(const Region& R, const System& S, std::vector<double>& rhs, softsolve::Values& values) {
            if (!std::any_of(R.contacts.begin(),R.contacts.end(),[](const auto& c){return bool(c.impact);})) return;
            rows.resize(R.contacts.size());
            for (std::size_t c = 0; c < rows.size(); ++c) {
                const auto& r = R.contacts[c];
                if (!r.impact) continue;
                auto [it,created] = blocks.try_emplace(r.impact->id);
                auto& block = it->second;
                if (created) {
                    block.L = r.impact->metric;
                    block.body = r.impact.get();
                }
                const auto n = r.normal, t = cross(r.arm,n);
                const Six a{n.x,n.y,n.z,t.x,t.y,t.z};
                rows[c] = {&block,a};
                const auto& e = S.contactEmb[c];
                if (e.piece < 0) continue;
                const auto moment = cross(r.arm,r.drag);
                const Six drag{r.drag.x,r.drag.y,r.drag.z,moment.x,moment.y,moment.z};
                for (int i = 0; i < 6; ++i) block.rhs[i] -= drag[i];
                if (!S.contactActive[c]) continue;
                for (int i = 0; i < 6; ++i) {
                    const double k = r.stiffness*a[i];
                    block.rhs[i] += k*r.gap;
                    for (int j = 0; j <= i; ++j) block.L[i][j] += k*a[j];
                }
                for (int j = 0; j < 8; ++j) for (int d = 0; d < 3; ++d) {
                    auto& v = block.nodes[3*R.pieces[e.piece].nodes[j]+d];
                    const double k = r.stiffness*e.w[j]*a[d];
                    for (int i = 0; i < 6; ++i) v[i] += k*a[i];
                }
            }
            for (auto& [id,b] : blocks) {
                b.factor();
                if (!b.nodes.empty()) {
                    values.projection.emplace_back(b.nodes.begin(),b.nodes.end());
                    for (const auto& [dof,v] : b.nodes) rhs[dof] += inner(v,b.rhs);
                }
            }
            for (auto& [block,a] : rows) if (block) a = block->forward(a);
        }
        void recover(const std::vector<double>& x, std::vector<double>& shift) {
            if (rows.empty()) return;
            shift.resize(rows.size());
            std::map<const Block*,Six> z;
            for (auto& [id,b] : blocks) {
                auto& q = z[&b];
                q = b.rhs;
                for (const auto& [dof,v] : b.nodes)
                    for (int i = 0; i < 6; ++i) q[i] += v[i]*x[dof];
                b.candidate = q;
                for (int i = 5; i >= 0; --i) {
                    for (int j = i+1; j < 6; ++j) b.candidate[i] -= b.L[j][i]*b.candidate[j];
                    b.candidate[i] /= b.L[i][i];
                }
            }
            for (std::size_t c = 0; c < rows.size(); ++c)
                if (rows[c].first) shift[c] = inner(rows[c].second,z.at(rows[c].first));
        }
        // The reduced curvature omits the squared distance of the old
        // rigid increment to the conditional minimizer at the old x.
        double curvature(const std::vector<double>& from) const {
            double extra = 0.;
            for (const auto& [id,b] : blocks) {
                auto d = b.rhs;
                for (const auto& [i,v] : b.nodes)
                    for (int j=0; j<6; ++j) d[j] += v[j]*from[i];
                for (int j=0; j<6; ++j) for (int i=j; i<6; ++i) d[j] -= b.L[i][j]*b.body->increment[i];
                extra += inner(d,d);
            }
            return extra;
        }
        void accept(double alpha) const {
            for (const auto& [id,b] : blocks) {
                auto& d = b.body->increment;
                for (int j=0; j<6; ++j) d[j] = alpha*b.candidate[j]+(1.-alpha)*d[j];
                b.body->projected = true;
            }
        }
    };

    void gather(const Region& R, const Piece& p, const std::vector<double>& x, double out[24]) const {
        for (int c = 0; c < 8; ++c) {
            const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
            out[3 * c] = x[3 * n];
            out[3 * c + 1] = x[3 * n + 1];
            out[3 * c + 2] = x[3 * n + 2];
        }
    }

    void scatter(const Piece& p, const double in[24], std::vector<double>& y) const {
        for (int c = 0; c < 8; ++c) {
            const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
            y[3 * n] += in[3 * c];
            y[3 * n + 1] += in[3 * c + 1];
            y[3 * n + 2] += in[3 * c + 2];
        }
    }

    // y = A x (fixed dofs of x are taken as given).
    // y = A x on the dofs of component ``comp`` (-1: every component); other entries of y are left alone.
    void apply(const Region& R, const System& S, const std::vector<HoldSpring>& holds, const std::vector<double>& x,
               std::vector<double>& y, int comp = -1) const {
        if (comp < 0) {
            for (std::size_t c = 0; c < R.compNodes.size(); ++c) apply(R, S, holds, x, y, static_cast<int>(c));
            return;
        }
        const auto& nodes = R.compNodes[static_cast<std::size_t>(comp)];
        for (auto n : nodes) y[3 * static_cast<std::size_t>(n)] = y[3 * static_cast<std::size_t>(n) + 1] = y[3 * static_cast<std::size_t>(n) + 2] = 0.;
        double xl[24], yl[24];
        // Nonlinear residuals assemble the internal force separately.
        if (S.tangent.empty()) for (auto pi : R.compPieces[static_cast<std::size_t>(comp)]) {
            const auto p = static_cast<std::size_t>(pi);
            const auto& piece = R.pieces[p];
            gather(R, piece, x, xl);
            hex8::apply(R.ref, R.rot[p], S.pmu[p], S.pkappa[p], xl, yl);
            if (!S.spin.empty()) S.spin[p].add(xl, yl);
            scatter(piece, yl, y);
        }
        for (auto ni : nodes) {
            const auto n = static_cast<std::size_t>(ni);
            const double d = S.diag[n], k = S.supportScale;
            const auto& s = R.slide[n];
            const double a = x[3 * n], b = x[3 * n + 1], c = x[3 * n + 2];
            y[3 * n] += d * a + k * (s[0] * a + s[1] * b + s[2] * c);
            y[3 * n + 1] += d * b + k * (s[3] * a + s[4] * b + s[5] * c);
            y[3 * n + 2] += d * c + k * (s[6] * a + s[7] * b + s[8] * c);
            if (!R.coupleLabel.empty() && n < R.couple.size()) {
                const auto& q = R.couple[n];
                y[3 * n] += q[0] * a + q[1] * b + q[2] * c;
                y[3 * n + 1] += q[3] * a + q[4] * b + q[5] * c;
                y[3 * n + 2] += q[6] * a + q[7] * b + q[8] * c;
            }
        }
        for (std::size_t h = 0; h < holds.size(); ++h) {
            const auto& e = S.holdEmb[h];
            if (e.piece < 0) continue;
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            if (R.component[static_cast<std::size_t>(piece.nodes[0])] != comp) continue;
            double ux = 0., uy = 0., uz = 0.;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                ux += e.w[c] * x[3 * n]; uy += e.w[c] * x[3 * n + 1]; uz += e.w[c] * x[3 * n + 2];
            }
            const double k = holds[h].stiffness;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                y[3 * n] += k * e.w[c] * ux; y[3 * n + 1] += k * e.w[c] * uy; y[3 * n + 2] += k * e.w[c] * uz;
            }
        }
        for (std::size_t r = 0; r < R.contacts.size(); ++r) {
            if (!S.contactActive[r]) continue;
            const auto& e = S.contactEmb[r];
            if (e.piece < 0) continue;
            const auto& row = R.contacts[r];
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            if (row.opposite >= 0) {
                const auto z = witness(R,row.otherRest,row.opposite);
                const auto f = row.stiffness * physics::dot(row.normal,field_at(R,e,x)-field_at(R,z,x));
                for (const auto* side : {&e,&z}) {
                    const auto& nodes = R.pieces[side->piece].nodes;
                    if (R.component[nodes[0]] != comp) continue;
                    for (int j=0; j<8; ++j) {
                        const int i = 3*nodes[j];
                        const auto v = ((side == &e ? f : -f)*side->w[j])*row.normal;
                        y[i] += v.x; y[i+1] += v.y; y[i+2] += v.z;
                    }
                }
                continue;
            }
            if (R.component[static_cast<std::size_t>(piece.nodes[0])] != comp) continue;
            double un = 0.;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                un += e.w[c] * (row.normal.x * x[3 * n] + row.normal.y * x[3 * n + 1] + row.normal.z * x[3 * n + 2]);
            }
            const double k = row.stiffness * un;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                y[3 * n] += k * e.w[c] * row.normal.x; y[3 * n + 1] += k * e.w[c] * row.normal.y; y[3 * n + 2] += k * e.w[c] * row.normal.z;
            }
        }
    }

    // The 3x3 block Jacobi preconditioner (inverted blocks; fixed dofs decoupled).
    std::vector<M3> blocks(const Region& R, const System& S, const std::vector<HoldSpring>& holds) const {
        const std::size_t N = R.nodeLattice.size();
        std::vector<M3> b(N, M3{});
        for (std::size_t p = 0; p < R.pieces.size(); ++p) {
            const auto& piece = R.pieces[p];
            const auto& r = R.rot[p];
            for (int c = 0; c < 8; ++c) {
                M3 local{};
                for (int i = 0; i < 3; ++i)
                    for (int j = 0; j < 3; ++j)
                        local[static_cast<std::size_t>(3 * i + j)] =
                            S.pmu[p] * R.ref.kdev[static_cast<std::size_t>(24 * (3 * c + i) + 3 * c + j)] +
                            S.pkappa[p] * R.ref.volume * R.ref.div[static_cast<std::size_t>(3 * c + i)] * R.ref.div[static_cast<std::size_t>(3 * c + j)];
                const M3 g = hex8::mul3(hex8::mul3(r, local), hex8::transpose3(r));
                auto& t = b[static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)])];
                for (int k = 0; k < 9; ++k) t[static_cast<std::size_t>(k)] += g[static_cast<std::size_t>(k)];
            }
        }
        for (std::size_t n = 0; n < N; ++n) {
            for (int k = 0; k < 9; ++k) b[n][static_cast<std::size_t>(k)] += S.supportScale * R.slide[n][static_cast<std::size_t>(k)];
            if (!R.coupleLabel.empty() && n < R.couple.size())
                for (int k = 0; k < 9; ++k) b[n][static_cast<std::size_t>(k)] += R.couple[n][static_cast<std::size_t>(k)];
            for (int i = 0; i < 3; ++i) b[n][static_cast<std::size_t>(4 * i)] += S.diag[n];
        }
        for (std::size_t h = 0; h < holds.size(); ++h) {
            const auto& e = S.holdEmb[h];
            if (e.piece < 0) continue;
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            for (int c = 0; c < 8; ++c)
                for (int i = 0; i < 3; ++i)
                    b[static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)])][static_cast<std::size_t>(4 * i)] += holds[h].stiffness * e.w[c] * e.w[c];
        }
        for (std::size_t r = 0; r < R.contacts.size(); ++r) {
            if (!S.contactActive[r] || S.contactEmb[r].piece < 0) continue;
            const auto& e = S.contactEmb[r];
            const auto& row = R.contacts[r];
            const double nv[3] = {row.normal.x, row.normal.y, row.normal.z};
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            for (int c = 0; c < 8; ++c)
                for (int i = 0; i < 3; ++i)
                    for (int j = 0; j < 3; ++j)
                        b[static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)])][static_cast<std::size_t>(3 * i + j)] +=
                            row.stiffness * e.w[c] * e.w[c] * nv[i] * nv[j];
        }
        for (std::size_t n = 0; n < N; ++n) {
            auto& m = b[n];
            for (int i = 0; i < 3; ++i)
                if (S.fixed[3 * n + static_cast<std::size_t>(i)])
                    for (int j = 0; j < 3; ++j) {
                        m[static_cast<std::size_t>(3 * i + j)] = i == j ? 1. : 0.;
                        m[static_cast<std::size_t>(3 * j + i)] = i == j ? 1. : 0.;
                    }
            const double d = hex8::det3(m);
            if (std::fabs(d) > 0. && std::isfinite(d)) {
                m = hex8::inverse3(m);
            } else {
                M3 inv{};
                for (int i = 0; i < 3; ++i) {
                    const double v = m[static_cast<std::size_t>(4 * i)];
                    inv[static_cast<std::size_t>(4 * i)] = v != 0. ? 1. / v : 1.;
                }
                m = inv;
            }
        }
        return b;
    }

    static double dot(const std::vector<double>& a, const std::vector<double>& b) {
        double s = 0.;
        for (std::size_t i = 0; i < a.size(); ++i) s += a[i] * b[i];
        return s;
    }

    void solver_topology(Region& R, Pool& workers) const {
        const auto P = R.pieces.size(), N = R.nodeLattice.size();
        if (!R.solverTopo) {
            std::vector<std::array<std::int32_t, 8>> pn(P);
            std::vector<std::array<std::int64_t, 3>> pe(P), np(N);
            for (std::size_t q = 0; q < P; ++q) {
                pn[q] = R.pieces[q].nodes;
                pe[q] = eijk(R, R.pieces[q].gid);
            }
            for (std::size_t n = 0; n < N; ++n) {
                const auto id = R.nodeLattice[n];
                np[n] = {id / (R.NL[1] * R.NL[2]), (id / R.NL[2]) % R.NL[1], id % R.NL[2]};
            }
            R.solver->topology(R.ref, std::move(pn), std::move(pe), std::move(np), R.component,
                               static_cast<std::int32_t>(R.compNodes.size()), workers, fullRebuild);
            R.solverTopo = true;
        }
    }

    // A detached, unloaded, massless piece is held by the unsupported-body rule. An obstacle
    // can carry it at zero force: project the rigid translation onto the contact half-spaces
    // in row order. A squeeze with no feasible translation falls through to the elastic system.
    // The clearance allowance is solely for roundoff in the 8 corner products.
    static bool carry(const Region& R, const System& S, const std::vector<std::size_t>& rows, Vec3& shift) {
        struct Plane { Vec3 n; double gap, pad; };
        std::vector<Plane> planes;
        for (auto c : rows) {
            const auto& e = S.contactEmb[c];
            const auto& row = R.contacts[c];
            const auto& piece = R.pieces[e.piece];
            double gap = row.gap, scale = std::fabs(gap);
            for (int k = 0; k < 8; ++k) {
                const auto i = 3 * piece.nodes[k];
                const Vec3 u{R.u[i], R.u[i + 1], R.u[i + 2]};
                gap += e.w[k] * physics::dot(u, row.normal);
                scale += e.w[k] * norm(u);
            }
            // Honour an explicitly cold row's first activation (including a one-round budget).
            if (!S.contactActive[c] && gap < 0.) return false;
            planes.push_back({row.normal, gap, 64 * std::numeric_limits<double>::epsilon() * (1. + scale)});
        }
        for (int sweep = 0; sweep < 32; ++sweep) {
            bool clear = true;
            for (const auto& plane : planes) {
                const double gap = plane.gap + physics::dot(shift, plane.n);
                if (gap >= 0.) continue;
                clear = false;
                shift = shift + (plane.pad - gap) * plane.n;
            }
            if (clear) return true;
        }
        return false;
    }

    // A unit Newton step across a contact kink can overshoot far enough to oscillate
    // between two pressure sets. Minimise the actual piecewise quadratic along that
    // step. The current matrix contains k*g for active rows: replace that term with
    // k*min(g,0) in the directional derivative. Only trial iterates are damped. The
    // chosen set must still be solved, and every row checked, before accepting it.
    bool damp(Region& R, const System& S, const std::vector<double>& b,
              const std::vector<double>& from, std::vector<double>& x, const std::vector<double>& oldShift,
              const std::vector<double>& newShift, double extra, double& alpha) const {
        struct Crossing { double start, slope, k; bool active; };
        std::vector<Crossing> crossings;
        for (std::size_t c = 0; c < R.contacts.size(); ++c) {
            const auto& e = S.contactEmb[c];
            if (e.piece < 0) continue;
            const auto& row = R.contacts[c];
            const auto& piece = R.pieces[e.piece];
            const auto gap = [&](const auto& u) {
                double normal = 0.;
                for (int k = 0; k < 8; ++k) {
                    const auto i = 3 * piece.nodes[k];
                    normal += e.w[k] * (row.normal.x * u[i] + row.normal.y * u[i + 1] + row.normal.z * u[i + 2]);
                }
                return normal + row.gap - opposite(R,row,u);
            };
            const double g0 = gap(from)-(oldShift.empty() ? 0. : oldShift[c]);
            const double g1 = gap(x)-(newShift.empty() ? 0. : newShift[c]);
            const bool active = S.contactActive[c] != 0;
            if ((g0 < 0.) != active || (g1 < 0.) != active)
                crossings.push_back({g0, g1 - g0, row.stiffness, active});
        }
        if (crossings.empty()) return false;
        std::vector<double> d(x.size()), ad, ax;
        for (std::size_t i = 0; i < d.size(); ++i) d[i] = x[i] - from[i];
        R.solver->apply(d, ad, *pool);
        R.solver->apply(x, ax, *pool);
        for (std::size_t i = 0; i < ax.size(); ++i) ax[i] -= b[i];
        const double curvature = dot(d, ad) + extra, end = dot(d, ax);
        const auto derivative = [&](double alpha) {
            double value = end + (alpha - 1.) * curvature;
            for (const auto& row : crossings) {
                const double gap = row.start + alpha * row.slope;
                if ((gap < 0.) != row.active) value += (row.active ? -row.k : row.k) * gap * row.slope;
            }
            return value;
        };
        if (!(derivative(1.) > 0. && derivative(0.) < 0.)) return false;
        double lo = 0., hi = 1.;
        for (int pass = 0; pass < 48; ++pass) {
            const double mid = (lo + hi) * .5;
            if (derivative(mid) > 0.) hi = mid;
            else lo = mid;
        }
        alpha = hi;
        for (std::size_t i = 0; i < x.size(); ++i) x[i] = from[i] + hi * d[i];
        return true;
    }

    // S18. Both regional hierarchies retain their own edge, material and
    // preconditioner. The fine operator subtracts the two transpose cross
    // terms of the same point spring. A single PCG recurrence for both
    // blocks enforces reciprocity also on the first tick of a moving hold.
    struct Block {
        Region& r;
        std::vector<double> x, b, residual, direction, product, z;
        std::vector<std::uint8_t> fixed;
        std::vector<Embedding> contacts;
        bool finish=false;
        int iterations=0;
        double relative=0.;
        explicit Block(Region& r):r(r) {}
    };

    void cross_terms(const Block& a, const Block& b, const std::vector<double>& x, std::vector<double>& y) const {
        for (const auto& p : a.r.seam)
            transpose_add(a.r,p.self,-1.*traction(p,sample_field(b.r,p.partner,x)),y);
    }

    bool paired_cg(Block& A, Block& B, const SoftParameters& params, bool cold) {
        using Field=std::vector<double>;
        const auto product=[&](Field Block::*v) {
            A.r.solver->apply(A.*v,A.product,*pool);
            B.r.solver->apply(B.*v,B.product,*pool);
            cross_terms(A,B,B.*v,A.product);
            cross_terms(B,A,A.*v,B.product);
        };
        const auto inner=[&](Field Block::*a, Field Block::*b) {
            return dot(A.*a,A.*b)+dot(B.*a,B.*b);
        };
        for (auto* p : {&A,&B}) {
            p->direction=p->x;
            for (std::size_t i=0;i<p->x.size();++i) if (!p->fixed[i]) {
                p->direction[i]=0.;
                if (cold) p->x[i]=0.;
            }
        }
        // As for the one-body solve the scale excludes prescribed DOFs.
        product(&Block::direction);
        double scale=0.;
        for (auto* p : {&A,&B}) {
            p->residual.resize(p->x.size());
            for (std::size_t i=0;i<p->x.size();++i) if (!p->fixed[i]) {
                const double f=p->b[i]-p->product[i];
                scale+=f*f;
            }
        }
        product(&Block::x);
        for (auto* p : {&A,&B}) for (std::size_t i=0;i<p->x.size();++i)
            p->residual[i]=p->fixed[i]?0.:p->b[i]-p->product[i];
        if (scale==0.) scale=inner(&Block::residual,&Block::residual);
        if (scale==0.) scale=1.;
        double previous=0.;
        for (int k=0;;++k) {
            const double rr=inner(&Block::residual,&Block::residual);
            A.relative=B.relative=std::sqrt(rr/scale);
            if (!std::isfinite(A.relative)) return false;
            if (A.relative<=params.tolerance) return true;
            if (k>=params.maxIterations) return false;
            for (auto* p : {&A,&B}) {
                ++p->iterations;
                p->r.solver->precondition(p->residual,p->z,*pool,cold && k==0);
            }
            const double rz=inner(&Block::residual,&Block::z);
            if (!(rz>0.)) return false;
            const double beta=k?rz/previous:0.;
            previous=rz;
            for (auto* p : {&A,&B}) for (std::size_t i=0;i<p->x.size();++i)
                p->direction[i]=p->fixed[i]?0.:p->z[i]+beta*p->direction[i];
            product(&Block::direction);
            const double pap=inner(&Block::direction,&Block::product);
            if (!(pap>0.)) return false;
            const double alpha=rz/pap;
            for (auto* p : {&A,&B}) for (std::size_t i=0;i<p->x.size();++i) if (!p->fixed[i]) {
                p->x[i]+=alpha*p->direction[i];
                p->residual[i]-=alpha*p->product[i];
            }
        }
    }

    // Minimise the joint energy along a Newton direction that crosses
    // unilateral kinks. The exact derivative uses k min(g,0), including
    // contacts currently absent from the assembled operator.
    bool update_pair(Block& A, Block& B, const std::array<std::vector<double>,2>& start) {
        struct Crossing { double g, dg, k; bool active; };
        std::vector<Crossing> rows;
        bool changed=false;
        int side=0;
        for (auto* p : {&A,&B}) {
            const auto& from=start[side++];
            p->direction=p->x;
            for (std::size_t i=0;i<p->x.size();++i) p->direction[i]-=from[i];
            for (std::size_t c=0;c<p->contacts.size();++c) {
                const auto& e=p->contacts[c];
                if (e.piece<0) continue;
                const auto& row=p->r.contacts[c];
                const double g0=row.gap+physics::dot(row.normal,sample_field(p->r,e,from));
                const double g1=row.gap+physics::dot(row.normal,sample_field(p->r,e,p->x));
                changed |= (g1<0.)!=row.active;
                if ((g0<0.)!=row.active || (g1<0.)!=row.active)
                    rows.push_back({g0,g1-g0,row.stiffness,row.active});
            }
        }
        if (!changed) return false;
        double curvature=0.;
        for (auto* p : {&A,&B}) {
            const auto& other=p==&A?B:A;
            p->r.solver->apply(p->direction,p->product,*pool);
            cross_terms(*p,other,other.direction,p->product);
            curvature+=dot(p->direction,p->product);
        }
        auto derivative=[&](double t){
            double slope=(t-1.)*curvature;
            for (auto row : rows) {
                const double gap=row.g+t*row.dg;
                if ((gap<0.)!=row.active) slope+=(row.active?-row.k:row.k)*gap*row.dg;
            }
            return slope;
        };
        double lo=0., hi=1.;
        if (derivative(1.)>0. && derivative(0.)<0.) for (int i=0;i<48;++i) {
            const double t=(lo+hi)*.5;
            if (derivative(t)>0.) hi=t; else lo=t;
        }
        side=0;
        for (auto* p : {&A,&B}) {
            const auto& from=start[side++];
            if (hi<1.) for (std::size_t i=0;i<p->x.size();++i) p->x[i]=from[i]+hi*p->direction[i];
            for (std::size_t c=0;c<p->contacts.size();++c) {
                const auto& e=p->contacts[c];
                auto& row=p->r.contacts[c];
                row.active=e.piece>=0 && row.gap+physics::dot(row.normal,sample_field(p->r,e,p->x))<0.;
            }
        }
        return true;
    }

    // One tick (``statics`` false) or one iterate of the settle (``statics`` true: a proximal step of ``settleH``
    // seconds about the last iterate, no viscous terms, the equilibrium moduli, components without support held, velocities
    // zero, no Prony update or exposure).
    void step(Region& R, double dt, const SoftParameters& params, Vec3 gravity, bool statics = false, double settleH = 0.,
              std::vector<double>* trial = nullptr, const std::vector<PointLoad>* reactions = nullptr, bool guarded = false,
              const MaterialGrid* sweep = nullptr, Block* block = nullptr) {

        auto& rep = R.report;
        rep = RegionReport();
        rep.region = R.in->name;
        const bool ogden = R.in->ogden();
        rep.materialLaw = R.in->materialLaw;
        rep.fringeAdded = R.added;
        rep.fringeRemoved = R.removed;
        rep.budgetDropped = R.dropped;
        rep.fringeMs = R.fringeMs;
        rep.prepareMs = R.prepareMs;
        rep.waitMs = R.waitMs;
        rep.installTick = R.pending.due;
        rep.installed = R.installed;
        rep.lateInstall = R.late;
        rep.preparedGraph = R.preparedGraph;
        if (!trial || (R.paired && (!block || block->finish))) {
            R.prepareMs = R.waitMs = 0.;
            R.installed = R.late = R.preparedGraph = false;
            R.added = R.removed = R.dropped = 0;
            R.fringeMs = 0.;
        }
        const double tStep = now_ms();
        const std::size_t N = R.nodeLattice.size(), P = R.pieces.size(), B = R.ratios.size();
        rep.pieces = static_cast<std::int64_t>(P);
        rep.nodes = static_cast<std::int64_t>(N);
        rep.elements = R.elements;
        rep.splitElements = rep.pieces - rep.elements;
        if (!P) {
            rep.holds.clear();
            for (auto& row : R.contacts) row.active = false;
            rep.contactForces.assign(R.contacts.size(), 0.);
            return;
        }
        // Exactly at rest with nothing applied: the step would return the same zeros (R = I, b = 0, x = 0, z = 0);
        // skip it.
        if (!(R.paired && trial) && (!reactions || reactions->empty()) && R.loads.empty() && R.holds.empty() && R.dirichlet.empty() && R.contacts.empty() &&
            ((gravity.x == 0. && gravity.y == 0. && gravity.z == 0.) ||
             std::all_of(R.nodeWeightKg.begin(), R.nodeWeightKg.end(), [](double m) { return m == 0.; })) &&
            std::all_of(R.u.begin(), R.u.end(), [](double v) { return v == 0.; }) &&
            std::all_of(R.v.begin(), R.v.end(), [](double v) { return v == 0.; }) &&
            std::all_of(R.pieces.begin(), R.pieces.end(), [](const Piece& p) {
                return std::all_of(p.z.begin(), p.z.end(), [](double v) { return v == 0.; });
            })) {
            rep.solved = true;
            if (trial) *trial = R.u;
            return;
        }
        rep.solved = true;
        std::vector<double> gamma(B);
        double gsum = 0.;
        for (std::size_t b = 0; b < B && !statics; ++b) {
            gamma[b] = R.taus[b] / (R.taus[b] + dt);
            gsum += gamma[b] * R.ratios[b];
        }
        System S;
        S.pmu.resize(P);
        S.pkappa.resize(P);
        R.rot.resize(P);
        std::vector<double> rhs(3 * N, 0.);
        // Rotations and element forces in parallel (each piece writes its own outputs), scattered in piece order.
        std::vector<double> force(24 * P);
        const auto linearize = [&](const std::vector<double>& at) {
            pool->run((P + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
                double local[24];
                std::vector<double> mu_b(B);
                for (std::size_t p = t * PIECE_CHUNK; p < std::min(P, (t + 1) * PIECE_CHUNK); ++p) {
                    const auto& piece = R.pieces[p];
                    gather(R, piece, at, local);
                    R.rot[p] = hex8::rotation(R.ref, local);
                    S.pmu[p] = piece.mu + gsum * piece.mu;
                    S.pkappa[p] = piece.kappa;
                    for (std::size_t b = 0; b < B; ++b) mu_b[b] = R.ratios[b] * piece.mu;
                    // b_e = -(internal force at u = 0): R K (X - R^T X) + sum_b gamma_b mu_b R Kdev z_b.
                    const double zero[24] = {};
                    double* f = &force[24 * p];
                    hex8::internal_force(R.ref, R.rot[p], S.pmu[p], S.pkappa[p], zero, static_cast<int>(B), gamma.data(),
                                         mu_b.data(), piece.z.data(), f);
                    for (int k = 0; k < 24; ++k) f[k] = -f[k];
                    if (!S.spin.empty()) {
                        S.spin[p].build(R.ref, R.rot[p], local, S.pmu[p], S.pkappa[p]);
                        S.spin[p].add(local, f);   // G (x - at), so the fixed point has exactly the original force
                    }
                }
            });
        };
        if (!ogden) linearize(R.u);
        for (std::size_t p = 0; p < P; ++p) scatter(R.pieces[p], &force[24 * p], rhs);
        const double h2 = dt * dt;
        S.supportScale = 1. + gsum;
        // S4: the supports carry no memory, so a dynamic step holds them at the instantaneous factor for ever; the
        // settle uses the same factor (the tick's), so that its field is the quiescent state of the dynamic law.
        if (statics && !unrelaxedSettle)
            for (std::size_t b = 0; b < B; ++b) S.supportScale += R.taus[b] / (R.taus[b] + dt) * R.ratios[b];
        S.diag.assign(N, 0.);
        for (std::size_t n = 0; n < N; ++n) {
            // The settle keeps a proximal inertia term about the last iterate (no velocity) on a pseudo-time that
            // starts at one tick and grows fourfold per pass up to 1 s: it vanishes at the fixed point, keeps the
            // operator the one the solver is built for, and bounds how far a piece held only by contact rows moves in
            // the first passes (g dt^2) before its rows engage.
            const double m = R.nodeMassKg[n] * 1e-3 / (statics ? settleH * settleH : h2);   // N/mm
            S.diag[n] = m + S.supportScale * R.robin[n];
            if (m > 0.)
                for (int i = 0; i < 3; ++i) rhs[3 * n + static_cast<std::size_t>(i)] += m * (R.u[3 * n + static_cast<std::size_t>(i)] + (statics ? 0. : dt * R.v[3 * n + static_cast<std::size_t>(i)]));
            // The body force: the node's effective (buoyant) mass in the world's one gravity vector (kg m/s^2 = N).
            if (R.nodeWeightKg[n] != 0.) {
                rhs[3 * n] += R.nodeWeightKg[n] * gravity.x;
                rhs[3 * n + 1] += R.nodeWeightKg[n] * gravity.y;
                rhs[3 * n + 2] += R.nodeWeightKg[n] * gravity.z;
            }
        }
        // S16: the coupling acts as K (u - u_partner); the partner's field enters the right-hand side.
        if (R.paired) {
            if (!block || block->finish) for (const auto& p : R.seam)
                transpose_add(R,p.self,traction(p,R.target.at(&p-R.seam.data())),rhs);
        } else if (R.couplePartner >= 0 && !R.coupleLabel.empty()) {
            coupling_targets(R, regions[static_cast<std::size_t>(R.couplePartner)], nullptr);
            for (std::size_t i = 0; i < rhs.size() && i < R.coupleRhs.size(); ++i) rhs[i] += R.coupleRhs[i];
        } else R.coupleRhs.clear();
        // Loads, holds and contacts.
        std::vector<PointLoad> loads;
        for (const auto& [id, load] : R.loads) loads.push_back(load);
        if (reactions) loads.insert(loads.end(), reactions->begin(), reactions->end());
        std::vector<HoldSpring> holds;
        for (const auto& [id, hold] : R.holds) holds.push_back(hold);
        for (const auto& load : loads) {
            const auto e = embed(R, load.rest);
            S.loadEmb.push_back(e);
            if (e.piece < 0) continue;
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                rhs[3 * n] += e.w[c] * load.force.x; rhs[3 * n + 1] += e.w[c] * load.force.y; rhs[3 * n + 2] += e.w[c] * load.force.z;
            }
        }
        std::vector<std::uint8_t> anchored(static_cast<std::size_t>(R.componentStatic.size()), 0);
        for (std::size_t c = 0; c < anchored.size(); ++c) anchored[c] = R.componentStatic[c];
        for (const auto& p : R.seam) anchored[R.component[R.pieces[p.self.piece].nodes[0]]] = 1;
        for (const auto& hold : holds) {
            const auto e = embed(R, hold.rest);
            S.holdEmb.push_back(e);
            if (e.piece < 0) continue;
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            anchored[static_cast<std::size_t>(R.component[static_cast<std::size_t>(piece.nodes[0])])] = 1;
            const Vec3 pull = hold.target - hold.rest;
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                rhs[3 * n] += hold.stiffness * e.w[c] * pull.x;
                rhs[3 * n + 1] += hold.stiffness * e.w[c] * pull.y;
                rhs[3 * n + 2] += hold.stiffness * e.w[c] * pull.z;
            }
        }
        S.contactActive.assign(R.contacts.size(), 0);
        for (std::size_t r = 0; r < R.contacts.size(); ++r) {
            S.contactEmb.push_back(witness(R, R.contacts[r].rest, R.contacts[r].source));
            S.contactActive[r] = R.contacts[r].active && S.contactEmb.back().piece >= 0;
        }
        // Fixed dofs: Dirichlet rows, then components without any support (held where they are).
        S.fixed.assign(3 * N, 0);
        std::vector<double> x(3 * N);
        for (std::size_t i = 0; i < 3 * N; ++i) x[i] = R.u[i] + dt * R.v[i];   // warm start: the last increment
        std::vector<std::vector<std::size_t>> dirichletDofs;
        for (const auto& [id, row] : R.dirichlet) {
            dirichletDofs.emplace_back();
            for (std::size_t n = 0; n < N; ++n) {
                const Vec3 d = R.nodeRest[n] - row.box.centre;
                bool in = true;
                for (int a = 0; a < 3 && in; ++a) {
                    const double along = physics::dot(d, row.box.axes[static_cast<std::size_t>(a)]);
                    const double h = a == 0 ? row.box.half.x : a == 1 ? row.box.half.y : row.box.half.z;
                    in = std::fabs(along) <= h;
                }
                if (!in) continue;
                // A split creates virtual copies of the eight corners. A grip cannot
                // constrain the far copy across the crack. At a split require one
                // incident piece that still contains its sample at this corner.
                if (params.lawRevision >= 3 && rep.splitElements) {
                    bool retained = false;
                    for (const auto& [slot, c] : R.incident[R.nodeSlot[n]]) {
                        const auto& p = R.pieces[R.pieceIndex[slot]];
                        const auto range = by_gid(R.pieces, p.gid);
                        const auto at = [&, corner = c](int a) { return hex8::CORNER[corner][a] * (R.m - 1); };
                        if (range.second - range.first == 1 || bit(p.bits, local(R, at(0), at(1), at(2)))) {
                            retained = true;
                            break;
                        }
                    }
                    if (!retained) continue;
                }
                anchored[static_cast<std::size_t>(R.component[n])] = 1;
                const double value[3] = {row.displacement.x, row.displacement.y, row.displacement.z};
                for (int i = 0; i < 3; ++i)
                    if ((row.components >> i) & 1u) {
                        S.fixed[3 * n + static_cast<std::size_t>(i)] = 1;
                        x[3 * n + static_cast<std::size_t>(i)] = value[i];
                        dirichletDofs.back().push_back(3 * n + static_cast<std::size_t>(i));
                    }
            }
        }
        const auto supported = anchored;
        std::vector<std::vector<std::size_t>> freeRows(anchored.size());
        std::vector<std::uint8_t> loaded(anchored.size()), carried(anchored.size());
        for (const auto& e : S.loadEmb)
            if (e.piece >= 0) loaded[R.component[R.pieces[e.piece].nodes[0]]] = 1;
        for (std::size_t r = 0; r < R.contacts.size(); ++r) {
            const auto p = S.contactEmb[r].piece;
            if (p < 0) continue;
            const auto c = R.component[R.pieces[p].nodes[0]];
            anchored[c] = 1;
            if (!supported[c] && !loaded[c]) freeRows[c].push_back(r);
        }
        for (std::size_t c = 0; c < freeRows.size(); ++c) {
            if (freeRows[c].empty()) continue;
            const auto& nodes = R.compNodes[c];
            Vec3 shift;
            if (std::any_of(nodes.begin(), nodes.end(), [&](auto n) { return R.nodeMassKg[n] > 0.; }) ||
                !carry(R, S, freeRows[c], shift)) continue;
            carried[c] = 1;
            for (auto r : freeRows[c]) S.contactActive[r] = 0;
            for (auto n : nodes) {
                ++rep.heldNodes;
                const auto i = 3 * n;
                x[i] = R.u[i] + shift.x;
                x[i + 1] = R.u[i + 1] + shift.y;
                x[i + 2] = R.u[i + 2] + shift.z;
                S.fixed[i] = S.fixed[i + 1] = S.fixed[i + 2] = 1;
            }
        }
        // Rigid modes of a resolved free component are regularised by M/dt².
        // Split the gravity kick symmetrically in flight. Contact and held
        // components instead take the full implicit load, including at rest.
        std::vector<Vec3> halfKick;
        if (!statics && !R.mobile.empty()) {
            halfKick.resize(N);
            for (const auto& part : R.pieces) if (R.free_piece(part)) {
                const int c = R.component[part.nodes[0]];
                if (anchored[c]) continue;
                anchored[c] = 1;
                for (auto n : R.compNodes[c]) {
                    const auto f = .5*R.nodeWeightKg[n]*gravity;
                    rhs[3*n] -= f.x; rhs[3*n+1] -= f.y; rhs[3*n+2] -= f.z;
                    halfKick[n] = (1000.*dt/R.nodeMassKg[n])*f;
                }
            }
        }
        // A component with no support at all is held where it is. With mass it also keeps its velocity: a piece just
        // cut free waits, at the position and velocity it was cut at, for the detachment check at the end of the tick
        // to hand it to the rigid family (attach.hpp); a piece the start already had free stays as anatomy.
        std::vector<std::uint8_t> keepVelocity(N, 0);
        for (std::size_t n = 0; n < N; ++n) {
            if (anchored[static_cast<std::size_t>(R.component[n])]) continue;
            keepVelocity[n] = !statics && R.nodeMassKg[n] > 0.;
            ++rep.heldNodes;
            for (int i = 0; i < 3; ++i) {
                S.fixed[3 * n + static_cast<std::size_t>(i)] = 1;
                x[3 * n + static_cast<std::size_t>(i)] = R.u[3 * n + static_cast<std::size_t>(i)];
            }
        }
        for (auto f : S.fixed) rep.fixedDofs += f;
        // The solver's topology (pieces, element and node lattice coordinates, components) when it changed.
        const double tTopo = now_ms();
        solver_topology(R, *pool);
        rep.topologyMs = now_ms() - tTopo;
        std::vector<M3> nodeMatrix(N);
        for (std::size_t n = 0; n < N; ++n)
            for (int k = 0; k < 9; ++k) nodeMatrix[n][static_cast<std::size_t>(k)] = S.supportScale * R.slide[n][static_cast<std::size_t>(k)];
        if (!R.coupleLabel.empty())
            for (std::size_t n = 0; n < N && n < R.couple.size(); ++n)
                for (int k = 0; k < 9; ++k) nodeMatrix[n][static_cast<std::size_t>(k)] += R.couple[n][static_cast<std::size_t>(k)];
        // Every Newton iterate sees the same beginning-of-tick state, loads and memory.
        // A chord of 1e-3 bounds the false axial strain from a frozen rotation by 5e-7.
        constexpr double rotationTolerance = 1e-3;
        bool frictionApplied = false;
        const bool impact = std::any_of(R.contacts.begin(),R.contacts.end(),[](const auto& c){return bool(c.impact);});
        std::vector<double> bodyShift;
        const int maxCorrections = ogden ? std::max(12, params.contactRounds) : 12;
        std::vector<hex8::StressField> memory, stress;
        std::vector<double> residual, delta;
        double scale = 0.;
        // -dPi/du on free DOFs. Project the contact set directly from the
        // candidate configuration, including when a paired face is newly added.
        const auto evaluate = [&](bool assemble = true) {
            const auto start = now_ms();
            std::vector<std::uint8_t> bad(P);
            pool->run((P + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
                for (auto p = t*PIECE_CHUNK; p < std::min(P, (t+1)*PIECE_CHUNK); ++p) {
                    double u[24];
                    gather(R, R.pieces[p], x, u);
                    bad[p] = !hex8::ogden(R.ref, u, S.pmu[p], R.pieces[p].alpha, S.pkappa[p],
                                          memory[p], stress[p], &force[24*p], assemble ? &S.tangent[p] : nullptr);
                }
            });
            rep.setupMs += now_ms() - start;
            if (std::find(bad.begin(), bad.end(), 1) != bad.end()) {
                ++rep.invalidTrials;
                return std::numeric_limits<double>::infinity();
            }
            std::fill(S.contactActive.begin(), S.contactActive.end(), 0);
            residual.resize(x.size());
            apply(R, S, holds, x, residual);
            for (std::size_t p = 0; p < P; ++p) scatter(R.pieces[p], &force[24*p], residual);
            for (std::size_t c = 0; c < R.contacts.size(); ++c) {
                const auto& e = S.contactEmb[c];
                if (e.piece < 0) continue;
                const auto& piece = R.pieces[e.piece];
                const auto& row = R.contacts[c];
                double gap = row.gap;
                for (int k = 0; k < 8; ++k) {
                    const auto i = 3 * piece.nodes[k];
                    gap += e.w[k] * (row.normal.x*x[i] + row.normal.y*x[i+1] + row.normal.z*x[i+2]);
                }
                if (gap >= 0.) continue;
                S.contactActive[c] = 1;
                for (int k = 0; k < 8; ++k) {
                    const auto i = 3 * piece.nodes[k];
                    const double f = e.w[k]*row.stiffness*gap;
                    residual[i] += f*row.normal.x;
                    residual[i+1] += f*row.normal.y;
                    residual[i+2] += f*row.normal.z;
                }
            }
            double norm2 = 0., reactions2 = 0.;
            for (std::size_t i = 0; i < x.size(); ++i) {
                const double r = rhs[i] - residual[i];
                residual[i] = S.fixed[i] ? 0. : r;
                if (S.fixed[i]) reactions2 += r*r;
                else norm2 += r*r;
            }
            if (rep.newtonResiduals.empty()) {
                // Scale by the initial imbalance or the actual forces being
                // balanced (including prescribed reactions on a loaded hold).
                double normF = std::inner_product(force.begin(), force.end(), force.begin(), 0.);
                scale = std::sqrt(std::max({norm2, reactions2, normF}));
            }
            return std::sqrt(norm2);
        };
        bool valid = true, safeguard = false;
        const auto accept = [&](double norm) {
            rep.newtonResiduals.push_back(norm);
            rep.residual = scale > 0. ? norm / scale : norm;
            rep.converged = std::isfinite(norm) && rep.residual <= params.tolerance;
        };
        if (ogden) {
            S.tangent.resize(P);
            memory.resize(P);
            stress.resize(P);
            for (std::size_t p = 0; p < P; ++p) {
                const auto& piece = R.pieces[p];
                S.pmu[p] = piece.mu * (1. + gsum);
                S.pkappa[p] = piece.kappa;
                for (std::size_t b = 0; b < B; ++b)
                    for (int k = 0; k < 72; ++k)
                        memory[p][k/9][k%9] += piece.mu * R.ratios[b] * gamma[b] * piece.z[72*b+k];
            }
            // Retain the velocity predictor for smooth prescribed motion.
            // At contact use the last accepted field, since a row may have
            // switched sides or a cut changed its embedding.
            const bool predict = !statics && R.contacts.empty() && !R.dirichlet.empty();
            const auto last = [&] {
                for (std::size_t i = 0; i < x.size(); ++i) if (!S.fixed[i]) x[i] = R.u[i];
            };
            if (!predict) last();
            double norm = evaluate();
            if (predict && !std::isfinite(norm)) {
                last();
                norm = evaluate();
            }
            valid = std::isfinite(norm);
            accept(norm);
        }

        for (;;) {
            if (block && block->finish) {
                x=block->x;
                rep.converged=true;
                break;
            }
            if (ogden && (!valid || rep.converged || rep.rotationIterations >= maxCorrections)) break;
            // The Ogden residual already includes the unilateral forces. Its active
            // set is refreshed at each accepted iterate, never in a nested solve.
            // The original linear path retains its pressure predictors.
            std::vector<std::uint8_t> working, last;
            bool useDual = !impact && params.solverRevision == 3 && !fullRounds && !trial && !statics && !R.contacts.empty();
            for (int round = 0; round < std::max(1, params.contactRounds); ++round) {
                ContactRound* trace = nullptr;
                if (traceContacts) {
                    trace = &R.trace.rounds.emplace_back();
                    trace->trial = trial != nullptr;
                    trace->statics = statics;
                    trace->correction = rep.rotationIterations;
                    trace->index = round;
                }
                softsolve::Compliance dual;
                std::vector<double> b = ogden ? residual : rhs;
                if (frictionApplied) for (std::size_t c=0; c<R.contacts.size(); ++c) {
                    const auto& e = S.contactEmb[c];
                    const auto drag = R.contacts[c].drag;
                    if (e.piece < 0 || !any_nonzero(drag)) continue;
                    const auto& row = R.contacts[c];
                    if (row.opposite >= 0) {
                        const auto z = witness(R,row.otherRest,row.opposite);
                        for (int j=0; j<8; ++j) {
                            const auto i = 3*R.pieces[z.piece].nodes[j];
                            b[i] -= z.w[j]*drag.x; b[i+1] -= z.w[j]*drag.y; b[i+2] -= z.w[j]*drag.z;
                        }
                    }
                    for (int j=0; j<8; ++j) {
                        const auto n = 3*R.pieces[e.piece].nodes[j];
                        b[n] += e.w[j]*drag.x; b[n+1] += e.w[j]*drag.y; b[n+2] += e.w[j]*drag.z;
                    }
                }
                std::vector<softsolve::Rank> ranks;
                for (std::size_t h = 0; h < holds.size(); ++h) {
                    if (S.holdEmb[h].piece < 0) continue;
                    softsolve::Rank rk;
                    rk.piece = S.holdEmb[h].piece;
                    for (int c = 0; c < 8; ++c) rk.w[c] = S.holdEmb[h].w[c];
                    rk.k = holds[h].stiffness;
                    ranks.push_back(rk);
                }
                if (!R.seam.empty()) seam_ranks(R,ranks);
                softsolve::Values values;
                const auto assemblePressure = [&] {
                    for (std::size_t c = 0; c < R.contacts.size(); ++c) {
                        if (!S.contactActive[c]) continue;
                        const auto& e = S.contactEmb[c];
                        const auto& row = R.contacts[c];
                        const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
                        if (!ogden) for (int k = 0; k < 8; ++k) {
                            const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(k)]);
                            const double s = -row.stiffness * row.gap * e.w[k];
                            b[3 * n] += s * row.normal.x; b[3 * n + 1] += s * row.normal.y; b[3 * n + 2] += s * row.normal.z;
                        }
                        softsolve::Rank rk;
                        rk.piece = e.piece;
                        for (int k = 0; k < 8; ++k) rk.w[k] = e.w[k];
                        rk.k = row.stiffness;
                        rk.row = static_cast<std::int32_t>(c);
                        rk.directional = true;
                        rk.n[0] = row.normal.x; rk.n[1] = row.normal.y; rk.n[2] = row.normal.z;
                        ranks.push_back(rk);
                        if (row.opposite >= 0) {
                            const auto z = witness(R,row.otherRest,row.opposite);
                            auto other = rk;
                            other.piece = z.piece;
                            for (int j=0; j<8; ++j) {
                                other.w[j] = z.w[j];
                                const auto i = 3*R.pieces[z.piece].nodes[j];
                                for (int d=0; d<3; ++d) b[i+d] += z.w[j]*rk.k*row.gap*rk.n[d];
                            }
                            ranks.push_back(other);
                            values.pairs.push_back({rk,other});
                        }
                    }
                };
                const bool project = !impact && !useDual && params.contactRevision == 4 && !ogden && !round && !R.contacts.empty();
                if (!project && !useDual) assemblePressure();
                const double tSetup = now_ms();
                if (ogden) {
                    if (!safeguard) values.tangent = &S.tangent;
                    else {
                        // The Hessian of a compressed trial can be indefinite.
                        // Use the undeformed tangent as a positive metric for
                        // one descent direction. The residual and line search
                        // always use the true stress and the same tolerance.
                        std::fill(R.rot.begin(), R.rot.end(), M3{1.,0.,0.,0.,1.,0.,0.,0.,1.});
                    }
                }
                values.spin = S.spin.empty() ? nullptr : &S.spin;
                values.rot = &R.rot;
                values.mu = &S.pmu;
                values.kappa = &S.pkappa;
                values.nodeScalar = &S.diag;
                values.nodeMatrix = &nodeMatrix;
                values.ranks = &ranks;
                values.fixed = &S.fixed;
                values.reference = fullRebuild;
                if (auditResidual) values.stats=&rep.factor;
                values.serialCoarseProducts = serialCoarseProducts;
                values.scalarKernels = scalarKernels;
                values.separatePasses = separatePasses;
                values.powerBounds = powerBounds;
                values.singleGramSchmidt = singleGramSchmidt;
                values.singleCycle = params.solverRevision == 2 && !ogden && !doubleCycle2;
                if (params.solverRevision == 3 && !fullRounds && !statics && !trial) {
                    values.schedule = &R.schedule;
                    values.stats = &rep.factor;
                    values.advance = !round && !rep.rotationIterations;
                }
                values.previous = &R.u;
                BodyProjection projection;
                if (impact && !ogden && !statics) projection.assemble(R,S,b,values);
                if (!ogden) for (std::size_t c = 0; c < anchored.size(); ++c) {
                    const auto& nodes = R.compNodes[c];
                    if (!supported[c] && !carried[c] && anchored[c] && nodes.size() <= 64 &&
                        std::all_of(nodes.begin(), nodes.end(), [&](auto n) { return R.nodeMassKg[n] == 0.; }))
                        values.floating.push_back(&nodes);
                }
                // S15 measured the crossover on the thin sheet. Fix the
                // threshold in the revision so that replay never reads a clock.
                if (params.solverRevision == 4 && !impact && !trial && !statics && !R.contacts.empty() &&
                    N <= 400 && values.floating.empty()) {
                    values.synchronous = true;
                    values.advance = !round;
                    values.stats = &rep.factor;
                }
                if (useDual) {
                    // Freeze only bilateral terms. Pressure is eliminated in
                    // constraint space, then reassembled for the current solve.
                    if (!round) {
                        R.solver->setup(values,*pool);
                        values.advance=false;
                        useDual=R.solver->factored() && values.floating.empty();
                        if (useDual) {
                            std::vector<const std::vector<double>*> history;
                            if (!rep.rotationIterations)
                                for (const auto& h : R.history) history.push_back(&h);
                            const auto free=R.solver->solve(rhs,x,history,params.tolerance,params.maxIterations,*pool,{},true);
                            rep.historyUsed=free.history;
                            rep.factor.freeIterations+=free.totalIterations;
                            rep.totalIterations+=free.totalIterations;
                            useDual=free.converged;
                        }
                    }
                    if (useDual) {
                        std::vector<softsolve::PressurePoint> points(R.contacts.size());
                        for (std::size_t c=0; c<points.size(); ++c) {
                            const auto& e=S.contactEmb[c];
                            if (e.piece<0) continue;
                            auto& q=points[c];
                            q.piece=e.piece;
                            std::copy_n(e.w,8,q.w);
                            q.k=R.contacts[c].stiffness;
                            q.gap=R.contacts[c].gap;
                            q.normal=R.contacts[c].normal;
                        }
                        useDual=R.solver->project_contact(dual,rep.factor,points,x,S.contactActive,working,last,params.tolerance);
                        if (useDual) values.dual=&dual;
                    }
                    assemblePressure();
                    R.solver->setup(values,*pool,true);
                } else if (project) {
                    // Only anchored patches: a free fragment must keep its rigid modes.
                    std::vector<softsolve::PressurePoint> points(R.contacts.size());
                    for (std::size_t c = 0; c < points.size(); ++c) {
                        const auto& e = S.contactEmb[c];
                        if (e.piece < 0 || !supported[R.component[R.pieces[e.piece].nodes[0]]]) continue;
                        const auto& row = R.contacts[c];
                        auto& q = points[c];
                        q.piece = e.piece;
                        std::copy_n(e.w, 8, q.w);
                        q.k = row.stiffness;
                        q.gap = row.gap;
                        q.normal = row.normal;
                    }
                    softsolve::PatchInput input{points, rhs, x, S.contactActive, rep.pressureNodes, assemblePressure};
                    R.solver->setup(values, *pool, false, &input);
                } else R.solver->setup(values, *pool, round > 0 && !values.schedule && !fullRounds && !fullRebuild);
                rep.setupMs += now_ms() - tSetup;
                if (block) {
                    // Keep the assembled blocks and hierarchy. PCG only needs
                    // the assembled matrices, the free mask and the transfers.
                    block->b=std::move(b);
                    if (block->x.empty()) block->x=std::move(x);
                    block->fixed=std::move(S.fixed);
                    block->contacts=std::move(S.contactEmb);
                    return;
                }
                // The warm start's subspace: the last solutions (first round only; later rounds start from the last).
                std::vector<const std::vector<double>*> history;
                if (!useDual && !ogden && !round && !rep.rotationIterations)
                    for (const auto& h : R.history) history.push_back(&h);
                // Contact active set: activate penetrating rows, release rows that pull.
                const auto update = [&](bool commit) {
                    if (!commit && impact) projection.recover(x,bodyShift);
                    bool changed = false;
                    if (commit) rep.factor.violation=0.;
                    for (std::size_t c = 0; c < R.contacts.size(); ++c) {
                        const auto& e = S.contactEmb[c];
                        if (e.piece < 0) continue;
                        const auto& row = R.contacts[c];
                        const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
                        double un = 0.;
                        for (int k = 0; k < 8; ++k) {
                            const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(k)]);
                            un += e.w[k] * (row.normal.x * x[3 * n] + row.normal.y * x[3 * n + 1] + row.normal.z * x[3 * n + 2]);
                        }
                        // A floating fragment can satisfy a row at exactly zero force by translation.
                        // Keep its current side of the kink within the roundoff of the eight 3D products,
                        // or releasing it restores the old translation and toggles the row forever.
                        const double gap = un + row.gap - opposite(R,row,x) - (bodyShift.empty() ? 0. : bodyShift[c]);
                        if (!supported[R.component[piece.nodes[0]]] &&
                            std::fabs(gap) <= 32 * std::numeric_limits<double>::epsilon() * (std::fabs(un) + std::fabs(row.gap)))
                            continue;
                        if (commit && (row.impact || row.source >= 0)) R.contacts[c].pressure = row.stiffness*std::max(0.,-gap);
                        const bool want = gap < 0.;
                        if (commit) rep.factor.violation=std::max(rep.factor.violation,
                            S.contactActive[c] ? gap : -gap);
                        if (want != static_cast<bool>(S.contactActive[c])) {
                            if (!commit) return true;
                            if (trace) {
                                trace->changedRows.emplace_back(c,gap);
                                if (want) ++trace->added;
                                else ++trace->removed;
                                if (row.impact) {
                                    ++trace->bodyFlips;
                                    const double scale = std::abs(un)+std::abs(row.gap)+
                                        (bodyShift.empty() ? 0. : std::abs(bodyShift[c]));
                                    if (std::abs(gap) <= 32*std::numeric_limits<double>::epsilon()*scale)
                                        ++trace->roundoffFlips;
                                }
                            }
                            S.contactActive[c] = want;
                            changed = true;
                        }
                    }
                    return changed;
                };
                std::function<bool()> restart;
                constexpr int predictors = 6;
                // S8, solver revision 2: every round up to DECIDING_ROUNDS tests its contact set as its residual falls
                // through each decade (MILESTONES) and ends as soon as an iterate disproves it; the next round starts
                // from that iterate. A round whose set survives runs on to the tolerance, and the step ends, as in
                // revision 1, only on a solve converged to the tolerance whose set update(true) leaves unchanged.
                const bool deciding = params.solverRevision == 2 && !ogden && !exactRounds2;
                if (!useDual && !ogden && !fullRounds && !R.contacts.empty() && round + 2 < params.contactRounds &&
                    round < (deciding ? DECIDING_ROUNDS : predictors))
                    restart = [&] { return update(false); };
                // Globalise the fully solved Newton steps after the predictor budget is spent.
                const auto from = !useDual && round >= predictors ? x : std::vector<double>{};
                const auto oldShift = !from.empty() ? bodyShift : std::vector<double>{};
                // Inexact Newton: solve for an increment, forcing term falls
                // with the residual. The final nonlinear gate stays at tolerance.
                // A patch gathers several stiff samples at one centroid. Retain an
                // extra digit in the linear residual for these more concentrated loads.
                double tol = params.contactRevision == 4 && !R.contacts.empty()
                                 ? std::min(params.tolerance, 1e-9) : params.tolerance;
                if (sweep) tol = std::min(tol,1e-10);  // resolve small gravity forces even far from the origin
                if (ogden) {
                    delta.assign(x.size(), 0.);
                    tol = std::max(params.tolerance, std::min(rep.residual, .1));
                }
                auto result = R.solver->solve(b, ogden ? delta : x, history, tol, params.maxIterations, *pool, restart,
                    params.lawRevision >= 4 && !R.dirichlet.empty() && R.contacts.empty(), deciding ? &MILESTONES : nullptr,
                    round < predictors, trace ? &trace->residuals : nullptr, trace ? &trace->cgSteps : nullptr);
                // A failed linear solve with an unchanged contact set would
                // end the step here. Never retry an intentional pressure
                // predictor (update would change the set), or change a
                // successful step. Keep the same operator and tolerance.
                if (!result.converged && params.failureRevision >= 3 && params.solverRevision == 1 &&
                    !ogden && !statics && (!trial || !R.seam.empty()) && !guarded && !sweep && !impact && !reactions && !update(false)) {
                    const auto failed = result;
                    ++R.tickColdRestarts;
                    result = R.solver->solve(b, x, {}, tol, params.maxIterations, *pool, {}, true, nullptr, false,
                        trace ? &trace->residuals : nullptr, trace ? &trace->cgSteps : nullptr, true);
                    result.iterations += failed.iterations;
                    result.totalIterations += failed.totalIterations;
                    result.projectMs += failed.projectMs;
                    result.cgMs += failed.cgMs;
                }
                if (trace) {
                    trace->initial = result.initialResidual;
                    trace->residual = result.residual;
                    trace->converged = result.converged;
                    trace->iterations = result.iterations;
                    trace->ms = result.cgMs;
                }
                rep.iterations = result.iterations;
                rep.roundIterations.push_back(result.iterations);
                rep.totalIterations += result.totalIterations;
                rep.residual = result.residual;
                rep.converged = result.converged;
                rep.levels = result.levels;
                if (!round && !rep.rotationIterations) {
                    if (!useDual) rep.historyUsed = result.history;
                    rep.initialResidual = result.initialResidual;
                }
                rep.projectMs += result.projectMs;
                rep.cgMs += result.cgMs;
                ++rep.rounds;
                if (ogden) break;
                double alpha = 1.;
                if (impact) projection.recover(x,bodyShift);
                const bool damped = !from.empty() && result.converged && update(false) &&
                    damp(R,S,b,from,x,oldShift,bodyShift,projection.curvature(from),alpha);
                if (impact) {
                    projection.accept(alpha);
                    if (damped) for (std::size_t i=0; i<bodyShift.size(); ++i)
                        bodyShift[i] = alpha*bodyShift[i] + (1.-alpha)*oldShift[i];
                }
                const bool changedSet = update(true);
                if (trace) {
                    trace->alpha = alpha;
                    trace->violation = rep.factor.violation;
                    for (std::size_t c=0; c<R.contacts.size(); ++c) {
                        const auto& row = R.contacts[c];
                        if (S.contactActive[c]) {
                            ++trace->active;
                            trace->activeRows.push_back(c);
                        }
                        if (!row.impact) continue;
                        trace->projected |= row.impact->projected;
                        if (S.contactActive[c]) ++trace->bodyActive;
                        if (any_nonzero(row.drag)) {
                            ++trace->sliding;
                            if (!S.contactActive[c]) {
                                ++trace->stale;
                                trace->staleN += norm(row.drag);
                            }
                        }
                    }
                }
                // Estimate the Coulomb disk on the normal solution. Reassemble
                // once with an opposing tangential force at each loaded point,
                // capped by the impulse that would arrest that point's slip.
                if (sweep && R.friction > 0.) {
                    // Split the impulse that arrests tangential centre motion
                    // over the support patch in proportion to the normal forces.
                    // Recompute the Coulomb cap after every pressure-set change.
                    std::vector<double> sums(R.compNodes.size());
                    for (const auto& r : R.contacts) if (r.source>=0)
                        sums[R.component[R.pieces[r.source].nodes[0]]] += r.pressure;
                    std::vector<Vec3> arrest(sums.size());
                    for (std::size_t c=0; c<sums.size(); ++c) if (sums[c]>0.) {
                        for (auto n : R.compNodes[c]) {
                            const Vec3 v{R.v[3*n],R.v[3*n+1],R.v[3*n+2]};
                            arrest[c] = arrest[c] - (1e-3*R.nodeMassKg[n]/dt)*v - R.nodeWeightKg[n]*gravity;
                        }
                    }
                    bool repeat = false;
                    for (auto& r : R.contacts) if (r.source>=0) {
                        const auto c = R.component[R.pieces[r.source].nodes[0]];
                        const Vec3 t = arrest[c]-physics::dot(arrest[c],r.normal)*r.normal;
                        Vec3 next;
                        if (r.pressure>0. && norm(t)>0.)
                            next = r.pressure*std::min(R.friction/norm(t),1./sums[c])*t;
                        if (norm(next-r.drag)>params.tolerance*r.stiffness ||
                            (!any_nonzero(next) && any_nonzero(r.drag))) {
                            r.drag = next;
                            repeat = true;
                        }
                    }
                    if (repeat) {
                        frictionApplied = true;
                        rep.converged = false;
                        continue;
                    }
                }
                if (guarded && impact) {
                    // A changed normal set invalidates its old Coulomb disk.
                    // Re-evaluate the tangential loads to the solve tolerance
                    // and never keep a load on a released row.
                    std::map<std::uint32_t,double> sums;
                    for (auto& r : R.contacts) if (r.impact && r.pressure > 0.) sums[r.impact->id] += r.pressure;
                    bool repeat = false;
                    for (auto& r : R.contacts) if (r.impact) {
                        const auto next = r.pressure <= 0. ? Vec3{} : changedSet || damped ? r.drag
                            : (r.pressure*std::min(r.impact->friction,r.stickN/sums.at(r.impact->id)))*r.tangent;
                        if (norm(next-r.drag) > params.tolerance || (!any_nonzero(next) && any_nonzero(r.drag))) {
                            repeat = true;
                            r.drag = next;
                        }
                    }
                    if (repeat) {
                        frictionApplied = true;
                        rep.converged = false;
                        continue;
                    }
                } else if (impact && !frictionApplied && !changedSet && round+1 < params.contactRounds) {
                    frictionApplied = true;
                    std::map<std::uint32_t,double> sums;
                    for (const auto& r : R.contacts) if (r.impact) sums[r.impact->id] += r.pressure;
                    bool sliding = false;
                    for (auto& r : R.contacts) if (r.impact && r.pressure > 0. && r.stickN > 0.) {
                        const double force = r.pressure*std::min(r.impact->friction,r.stickN/sums.at(r.impact->id));
                        if (force > 0.) { r.drag = force*r.tangent; sliding = true; }
                    }
                    if (sliding) continue;
                }
                if (!changedSet && !damped) break;
                // A converged linear solve for a stale active set is not a converged contact step.
                rep.converged = false;
            }
            if (ogden) {
                ++rep.rotationIterations;
                const auto from = x;
                const double slope = std::inner_product(delta.begin(), delta.end(), residual.begin(), 0.);
                rep.converged = false;
                rep.residual = scale > 0. ? rep.newtonResiduals.back() / scale : rep.newtonResiduals.back();
                if (!(slope > 0.) || !std::isfinite(slope)) {
                    if (safeguard) break;
                    safeguard = true;
                    continue;
                }
                // A contact kink may raise the residual norm while the potential
                // still decreases. Accept a descending step before the first
                // directional zero, or a reduction of the actual residual.
                bool improved = false;
                for (double step = 1.; step >= 1./4096.; step *= .5) {
                    for (std::size_t i = 0; i < x.size(); ++i) x[i] = from[i] + step*delta[i];
                    // Near quadratic convergence the final force evaluation
                    // needs no Hessian. Always assemble before the next solve.
                    const bool assemble = step == 1. && rep.residual > std::sqrt(params.tolerance);
                    const double norm = evaluate(assemble);
                    if (std::isfinite(norm) && (norm < rep.newtonResiduals.back() ||
                        std::inner_product(delta.begin(), delta.end(), residual.begin(), 0.) >= 0.)) {
                        accept(norm);
                        if (!rep.converged && !assemble) evaluate();
                        improved = true;
                        break;
                    }
                    ++rep.backtracks;
                }
                if (!improved) {
                    x = from;
                    evaluate(false);
                    if (safeguard) break;
                }
                safeguard = !improved;
                continue;
            }
            if (params.lawRevision == 1 || statics || !rep.converged) break;
            if (params.lawRevision >= 3) R.solvedRot.resize(P);
            std::vector<double> increments((P + PIECE_CHUNK - 1) / PIECE_CHUNK);
            pool->run(increments.size(), [&](std::size_t t) {
                double u[24], largest = 0.;
                for (auto p = t * PIECE_CHUNK; p < std::min(P, (t + 1) * PIECE_CHUNK); ++p) {
                    gather(R, R.pieces[p], x, u);
                    const auto next = hex8::rotation(R.ref, u);
                    if (params.lawRevision >= 3) R.solvedRot[p] = next;
                    double d = 0.;
                    for (int k = 0; k < 9; ++k) {
                        const double a = next[k] - R.rot[p][k];
                        d += a * a;
                    }
                    largest = std::max(largest, d);
                }
                increments[t] = largest;
            });
            rep.rotationIncrement = std::sqrt(.5 * *std::max_element(increments.begin(), increments.end()));
            if (rep.rotationIncrement <= rotationTolerance) break;
            if (rep.rotationIterations == maxCorrections) {
                rep.converged = false;
                break;
            }
            ++rep.rotationIterations;
            S.spin.resize(P);
            for (std::size_t p = 0; p < P; ++p) {
                for (int k = 0; k < 24; ++k) force[24*p+k] = -force[24*p+k];
                scatter(R.pieces[p], &force[24*p], rhs);
            }
            linearize(x);
            for (std::size_t p = 0; p < P; ++p) scatter(R.pieces[p], &force[24*p], rhs);
        }
        if (ogden) {
            if (!valid) x = R.u;
            if (params.lawRevision >= 3) R.solvedRot.resize(P);
            for (std::size_t p = 0; p < P; ++p) {
                double u[24];
                gather(R, R.pieces[p], x, u);
                R.rot[p] = hex8::rotation(R.ref, u);
                if (params.lawRevision >= 3) R.solvedRot[p] = R.rot[p];
            }
        }
        // Reactions (the matrix-free operator: exact, and only needed for the Dirichlet rows).
        if (!R.dirichlet.empty()) {
            std::vector<double> y(3 * N);
            apply(R, S, holds, x, y);
            for (const auto& p : R.seam)
                transpose_add(R,p.self,traction(p,sample_field(R,p.self,x)),y);
            if (ogden && valid)
                for (std::size_t p = 0; p < P; ++p) scatter(R.pieces[p], &force[24*p], y);
            std::vector<double> b = rhs;
            for (std::size_t c = 0; c < R.contacts.size(); ++c) {
                if (!S.contactActive[c]) continue;
                const auto& e = S.contactEmb[c];
                const auto& row = R.contacts[c];
                const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
                for (int k = 0; k < 8; ++k) {
                    const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(k)]);
                    const double s = -row.stiffness * row.gap * e.w[k];
                    b[3 * n] += s * row.normal.x; b[3 * n + 1] += s * row.normal.y; b[3 * n + 2] += s * row.normal.z;
                }
                if (row.source >= 0 && any_nonzero(row.drag)) for (int j=0; j<8; ++j) {
                    const auto i = 3*piece.nodes[j];
                    b[i] += e.w[j]*row.drag.x; b[i+1] += e.w[j]*row.drag.y; b[i+2] += e.w[j]*row.drag.z;
                }
                if (row.opposite >= 0) {
                    const auto z = witness(R,row.otherRest,row.opposite);
                    for (int j=0; j<8; ++j) {
                        const auto i = 3*R.pieces[z.piece].nodes[j];
                        const auto v = z.w[j]*((row.stiffness*row.gap)*row.normal-row.drag);
                        b[i] += v.x; b[i+1] += v.y; b[i+2] += v.z;
                    }
                }
            }
            std::size_t index = 0;
            for (const auto& [id, row] : R.dirichlet) {
                Reaction reaction{id, {}};
                for (auto dof : dirichletDofs[index]) {
                    const double f = y[dof] - b[dof];
                    if (dof % 3 == 0) reaction.force.x += f;
                    else if (dof % 3 == 1) reaction.force.y += f;
                    else reaction.force.z += f;
                }
                rep.dirichlet.push_back(reaction);
                ++index;
            }
        }
        for (std::size_t h = 0; h < holds.size(); ++h) {
            Reaction reaction{holds[h].id, {}};
            const auto& e = S.holdEmb[h];
            if (e.piece >= 0) {
                Vec3 d;
                const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
                for (int c = 0; c < 8; ++c) {
                    const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(c)]);
                    d.x += e.w[c] * x[3 * n]; d.y += e.w[c] * x[3 * n + 1]; d.z += e.w[c] * x[3 * n + 2];
                }
                reaction.force = (holds[h].target - (holds[h].rest + d)) * holds[h].stiffness;
            }
            rep.holds.push_back(reaction);
        }
        for (std::size_t l = 0; l < loads.size(); ++l)
            rep.loads.push_back({loads[l].id, S.loadEmb[l].piece >= 0 ? loads[l].force : Vec3{}});
        rep.contactForces.assign(R.contacts.size(), 0.);
        for (std::size_t c = 0; c < R.contacts.size(); ++c) {
            R.contacts[c].active = S.contactActive[c] != 0;
            if (!S.contactActive[c]) continue;
            ++rep.activeContacts;
            const auto& e = S.contactEmb[c];
            const auto& row = R.contacts[c];
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            double un = 0.;
            for (int k = 0; k < 8; ++k) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(k)]);
                un += e.w[k] * (row.normal.x * x[3 * n] + row.normal.y * x[3 * n + 1] + row.normal.z * x[3 * n + 2]);
            }
            rep.contactForces[c] = row.stiffness * std::max(0., -(un + row.gap) + opposite(R,row,x) + (bodyShift.empty() ? 0. : bodyShift[c]));
        }
        if (trial) {
            if (!R.seam.empty() && impact && rep.converged) {
                for (const auto& piece : R.pieces) {
                    double u[24];
                    gather(R,piece,x,u);
                    for (const auto& grad : R.ref.gauss) {
                        hex8::M3 f{1.,0.,0.,0.,1.,0.,0.,0.,1.};
                        for (int c=0;c<8;++c) for (int i=0;i<3;++i) for (int j=0;j<3;++j)
                            f[3*i+j]+=u[3*c+i]*grad[3*c+j];
                        if (!(hex8::det3(f)>0.)) rep.converged=false;
                    }
                }
            }
            *trial = std::move(x); rep.stepMs = now_ms() - tStep; return;
        }
        // An impact is provisional until the solve converges without
        // reversing a material element. No velocity or Prony update yet.
        if (guarded || sweep) {
            if (!rep.converged) return;
            if (sweep && !free_rows(R,*sweep,dt,gravity,&x)) { rep.converged = false; return; }
            for (const auto& piece : R.pieces) {
                double u[24];
                gather(R,piece,x,u);
                for (const auto& grad : R.ref.gauss) {
                    hex8::M3 f{1.,0.,0.,0.,1.,0.,0.,0.,1.};
                    for (int c=0; c<8; ++c) for (int i=0; i<3; ++i) for (int j=0; j<3; ++j)
                        f[3*i+j] += u[3*c+i]*grad[3*c+j];
                    if (!(hex8::det3(f)>0.)) { if (sweep) ++rep.invalidTrials; rep.converged = false; return; }
                }
            }
        }
        if (!rep.converged) {
            ++R.unconverged;
            if (params.failureRevision >= 2) {
                rep.stepMs = now_ms() - tStep;
                return;
            }
        }
        // Commit: velocity, memories (with the final linearization), displacement.
        for (std::size_t i = 0; i < 3 * N; ++i) {
            if (!keepVelocity[i / 3]) R.v[i] = statics ? 0. : (x[i] - R.u[i]) / dt;
        }
        for (std::size_t n=0; n<halfKick.size(); ++n) {
            R.v[3*n] += halfKick[n].x; R.v[3*n+1] += halfKick[n].y; R.v[3*n+2] += halfKick[n].z;
        }
        if (B && !statics)
            pool->run((P + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
                double local[24];
                for (std::size_t pi = t * PIECE_CHUNK; pi < std::min(P, (t + 1) * PIECE_CHUNK); ++pi) {
                    auto& piece = R.pieces[pi];
                    gather(R, piece, x, local);
                    if (ogden) {
                        if (valid) for (std::size_t b = 0; b < B; ++b)
                            hex8::relax(piece.z.data() + b*72, stress[pi], gamma[b]);
                        continue;
                    }
                    hex8::prony_update(R.ref, R.rot[pi], local, static_cast<int>(B), gamma.data(), piece.z.data());
                }
            });
        R.history.insert(R.history.begin(), x);
        if (R.history.size() > HISTORY) R.history.resize(HISTORY);
        R.u = std::move(x);
        double peak = 0.;
        for (std::size_t n = 0; n < N; ++n)
            peak = std::max(peak, std::sqrt(R.u[3 * n] * R.u[3 * n] + R.u[3 * n + 1] * R.u[3 * n + 1] + R.u[3 * n + 2] * R.u[3 * n + 2]));
        rep.maxDisplacementMm = peak;
        if (!statics) exposure(R, dt, params.lawRevision >= 3);
        else embeddings(R);
        rep.stepMs = now_ms() - tStep;
    }

    // Static equilibrium under the body force: fixed-point passes of the static step with the rotations lagged, until
    // the largest change of a nodal displacement is at most 1e-6 of the largest displacement (or 1e-9 mm), at most
    // SETTLE_PASSES. Velocities end at zero; the region is then at rest until something acts on it.
    // S8, solver revision 2: the rounds that may end early, and the relative residuals at which they test their set.
    static constexpr int DECIDING_ROUNDS = 16;
    static inline const std::vector<double> MILESTONES{1e-3};
    static constexpr int SETTLE_PASSES = 32;
    static constexpr double SETTLE_FLOOR_MM = 1e-9;   // below the solve's noise on a stiff layer's micrometre sag
    // REST (S4): tool rows that do not act leave a resting region at rest. A row acts when its warm-start flag is set
    // or when the resting field already violates it (n . u(X) + gap < 0); rows outside the active pieces are ignored,
    // as the step ignores them. A pure function of the state (u and the rows), so a restore reproduces it.
    bool rows_quiet(const Region& R) const {
        if (wakeRows) return R.contacts.empty();   // reference: any row wakes the region (before S4)
        for (const auto& row : R.contacts) {
            if (row.active) return false;
            const auto e = embed(R, row.rest);
            if (e.piece < 0) continue;
            if (row.gap + physics::dot(row.normal, displacement(R, e)) < 0.) return false;
        }
        return true;
    }

    // S5: the forces of the rows a region rests under, from the resting field (the step's formula at its solution).
    void rest_forces(Region& R) const {
        auto& rep = R.report;
        rep.activeContacts = 0;
        for (std::size_t c = 0; c < R.contacts.size(); ++c) {
            const auto& row = R.contacts[c];
            if (!row.active) continue;
            const auto e = embed(R, row.rest);
            if (e.piece < 0) continue;
            ++rep.activeContacts;
            const auto& piece = R.pieces[static_cast<std::size_t>(e.piece)];
            double un = 0.;
            for (int k = 0; k < 8; ++k) {
                const auto n = static_cast<std::size_t>(piece.nodes[static_cast<std::size_t>(k)]);
                un += e.w[k] * (row.normal.x * R.u[3 * n] + row.normal.y * R.u[3 * n + 1] + row.normal.z * R.u[3 * n + 2]);
            }
            rep.contactForces[c] = row.stiffness * std::max(0., -(un + row.gap));
        }
    }

    // ENTRY (attach.hpp). Flood unsupported components before the dynamic step.
    // A resolved free component retains its piece keys. Only a transfer to a
    // voxel body changes the grid and requires an immediate resync.
    bool adopt_free(World& world, Region& R, int index) const {
        auto* attach = world.find<Attach>();
        auto previous = std::move(R.pins);
        R.pins.clear();
        R.mobile.clear();
        if (!attach || R.pieces.empty()) return false;
        bool any = false;
        const auto& sh = scene->shape();
        // Prescribed displacements and hold springs support a component as well (a clamped or held piece is no fragment).
        std::vector<std::uint8_t> held(R.compPieces.size(), 0);
        for (const auto& [id, row] : R.dirichlet)
            for (std::size_t n = 0; n < R.nodeLattice.size(); ++n) {
                const Vec3 d = R.nodeRest[n] - row.box.centre;
                bool in = true;
                for (int a = 0; a < 3 && in; ++a) {
                    const double along = physics::dot(d, row.box.axes[static_cast<std::size_t>(a)]);
                    const double h = a == 0 ? row.box.half.x : a == 1 ? row.box.half.y : row.box.half.z;
                    in = std::fabs(along) <= h;
                }
                if (in) held[static_cast<std::size_t>(R.component[n])] = 1;
            }
        if (!world.find<Soft>()->free_soft()) for (const auto& [id, hold] : R.holds) {
            const auto e = embed(R, hold.rest);
            if (e.piece >= 0)
                held[static_cast<std::size_t>(R.component[static_cast<std::size_t>(R.pieces[static_cast<std::size_t>(e.piece)].nodes[0])])] = 1;
        }
        for (std::size_t c = 0; c < R.compPieces.size(); ++c) {
            const auto& members = R.compPieces[c];
            bool supported = held[c] != 0;
            double mass = 0.;
            for (auto p : members) {
                const auto& P = R.pieces[static_cast<std::size_t>(p)];
                supported = supported || P.farFaces || P.tiedFaces;
                mass += P.massKg;
            }
            if (supported || !(mass > 0.)) continue;
            std::map<std::int64_t, std::uint64_t> bits;
            for (auto p : members) {
                const auto& P = R.pieces[static_cast<std::size_t>(p)];
                const auto e = eijk(R, P.gid);
                for (int x = 0; x < R.m; ++x)
                    for (int y = 0; y < R.m; ++y)
                        for (int z = 0; z < R.m; ++z) {
                            if (!bit(P.bits, local(R, x, y, z))) continue;
                            const std::int64_t i = e[0] * R.s + x / 4, j = e[1] * R.s + y / 4, k = e[2] * R.s + z / 4;
                            if (i >= sh[0] || j >= sh[1] || k >= sh[2]) continue;
                            bits[cell_of(i, j, k)] |= std::uint64_t(1) << (((x % 4) << 4) | ((y % 4) << 2) | (z % 4));
                        }
            }
            bool mobile = false;
            any = attach->adopt(world, index, bits, mobile) || any;
            if (mobile) for (auto p : members) {
                const auto& part = R.pieces[p];
                R.mobile.emplace(part.gid,part.anchor);
                R.pins.insert(part.gid);
            }
        }
        if (R.pins != previous) {
            R.pending = {};
            R.atRest = false;
        }
        return any;
    }

    // A region rests on what is below it unless its fluid carries it whole (S5: a partly drained brain bears on its dura).
    static bool bears(const Region& R) { return !R.submerged || R.immersed < 1.; }

    static constexpr double REST_MM = 1e-5;
    static constexpr double FLICKER_MM = 1e-4;   // S4: the largest travel of a two-state active-set flicker taken as rest   // a quiet step moving no node farther than this returns the region to rest
    // Only multi-step transactions need copies. The ordinary step tests
    // convergence before committing x, v, memories, history and exposure.
    struct Checkpoint {
        std::vector<double> u, v;
        std::vector<std::vector<double>> history, memory;
        std::map<std::int64_t, Region::Face> pairs;
        ExposureLedger ledger;
        Checkpoint(const Region& R, bool dynamic) : u(R.u), v(R.v), history(R.history), pairs(R.pairs) {
            if (dynamic) {
                ledger = R.exposure;
                if (!R.ratios.empty()) for (const auto& piece : R.pieces) memory.push_back(piece.z);
            }
        }
        void undo(Region& R, bool dynamic) {
            R.u.swap(u);
            R.v.swap(v);
            R.history.swap(history);
            R.pairs.swap(pairs);
            if (dynamic) {
                R.exposure = std::move(ledger);
                for (std::size_t p=0; p<memory.size(); ++p) R.pieces[p].z.swap(memory[p]);
            }
        }
    };

    // Maxwell update at fixed strain. A static settle uses gamma=0 (long hold).
    void relax_fixed(Region& R, const std::vector<double>& gamma) {
        pool->run((R.pieces.size() + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
            double local[24];
            for (std::size_t p = t * PIECE_CHUNK; p < std::min(R.pieces.size(), (t + 1) * PIECE_CHUNK); ++p) {
                auto& piece = R.pieces[p];
                gather(R, piece, R.u, local);
                if (R.in->ogden()) {
                    hex8::StressField stress;
                    double f[24];
                    if (hex8::ogden(R.ref, local, piece.mu, piece.alpha, piece.kappa, {}, stress, f, nullptr))
                        for (std::size_t b = 0; b < R.ratios.size(); ++b)
                            hex8::relax(piece.z.data() + b*72, stress, gamma[b]);
                    continue;
                }
                hex8::prony_update(R.ref, hex8::rotation(R.ref, local), local, static_cast<int>(R.ratios.size()),
                                   gamma.data(), piece.z.data());
            }
        });
    }

    static void reject_trial(Region& R) {
        R.trialPairs.clear();
        R.overstretched.clear();
        R.atRest = R.restHeld = R.restAdopt = false;
        R.anatomyActive = 0;
        R.anatomyForceN = R.anatomyPenetrationMm = 0.;
        for (auto& row : R.contacts) {
            row.active = false;
            row.pressure = 0.;
            row.drag = {};
            if (row.impact) row.impact->increment = {};
        }
        auto& rep = R.report;
        rep.converged = false;
        rep.contactForces.assign(R.contacts.size(), 0.);
        rep.activeContacts = rep.anatomyActive = 0;
        rep.anatomyForceN = rep.anatomyPenetrationMm = rep.layerForceN = 0.;
        rep.holds.clear();
        rep.loads.clear();
        rep.dirichlet.clear();
        rep.maxDisplacementMm = 0.;
        for (std::size_t i=0; i<R.u.size(); i+=3)
            rep.maxDisplacementMm = std::max(rep.maxDisplacementMm,norm(Vec3{R.u[i],R.u[i+1],R.u[i+2]}));
    }

    // A fully inelastic numerical stop for dt. The constraint does no work
    // at the fixed field. Advance passive time even if the last half failed.
    void fallback(Region& R, double dt, bool heldReaction = false) {
        reject_trial(R);
        // Failure revision 4: the rows keep the reaction of the held (entering) field, a deterministic function of the
        // archived state, instead of none. Body impact rows keep revision 3's cleared increment.
        if (heldReaction) {
            auto& rep = R.report;
            rep.contactForces.assign(R.contacts.size(), 0.);
            for (std::size_t c = 0; c < R.contacts.size(); ++c) {
                auto& row = R.contacts[c];
                if (row.impact) continue;
                const auto e = witness(R, row.rest, row.source);
                if (e.piece < 0) continue;
                const double clearance = row.gap + physics::dot(row.normal, displacement(R, e)) - opposite(R, row, R.u);
                row.active = clearance < 0.;
                if (row.active) {
                    rep.contactForces[c] = -row.stiffness * clearance;
                    ++rep.activeContacts;
                }
            }
        }
        ++R.fallbackTicks;
        R.report.fallback = true;
        std::fill(R.v.begin(),R.v.end(),0.);
        R.rot.resize(R.pieces.size());
        for (std::size_t p=0; p<R.pieces.size(); ++p) {
            double u[24];
            gather(R,R.pieces[p],R.u,u);
            R.rot[p] = hex8::rotation(R.ref,u);
        }
        if (!R.ratios.empty()) {
            std::vector<double> gamma;
            for (double tau : R.taus) gamma.push_back(tau/(tau+dt));
            relax_fixed(R,gamma);
        }
        exposure(R,dt,false);
    }

    void settle(Region& R, const SoftParameters& params, Vec3 gravity, double dt, const MaterialGrid* grid = nullptr) {
        const double start = now_ms();
        R.settleDue = false;
        R.settlePasses = 0;
        R.settleMaxMm = 0.;
        R.settleStalledMm = 0.;
        double lastChange = std::numeric_limits<double>::infinity();
        if (R.pieces.empty() || (gravity.x == 0. && gravity.y == 0. && gravity.z == 0.)) return;
        // A region without weight has nothing to settle (its rest is the scan's geometry).
        if (!R.topoValid || R.nodeWeightKg.size() != R.nodeLattice.size()) return;
        if (std::all_of(R.nodeWeightKg.begin(), R.nodeWeightKg.end(), [](double w) { return w == 0.; })) return;
        // S4: the settle is the state long held under the body force and the supports (prescribed displacements
        // included); loads, holds and tool rows act from now on, through the dynamics. They wait aside.
        std::map<std::int64_t, PointLoad> loads;
        std::map<std::int64_t, HoldSpring> holds;
        std::vector<ContactRow> rows;
        if (!unrelaxedSettle) {
            loads.swap(R.loads);
            holds.swap(R.holds);
            rows.swap(R.contacts);
        }
        std::unique_ptr<Checkpoint> beforeSettle;
        if (params.failureRevision >= 2) beforeSettle = std::make_unique<Checkpoint>(R,false);
        bool equilibrium = false;
        for (int pass = 0; pass < SETTLE_PASSES; ++pass) {
            const auto before = R.u;
            const auto external = R.contacts.size();
            if (grid && bears(R)) anatomy_rows(R, *grid, dt);   // a region in air settles onto what is below it
            step(R, dt, params, gravity, true, std::min(1., dt * std::pow(4., pass)));
            finish_anatomy(R, external);
            ++R.settlePasses;
            if (beforeSettle && !R.report.converged) break;
            double change = 0., peak = 0.;
            for (std::size_t i = 0; i < R.u.size(); ++i) {
                change = std::max(change, std::fabs(R.u[i] - before[i]));
                peak = std::max(peak, std::fabs(R.u[i]));
            }
            if (change <= std::max(1e-6 * peak, SETTLE_FLOOR_MM)) {
                equilibrium = true;
                break;
            }
            // No progress on the last pass (a contact row at zero clearance flickering between two linearisations):
            // stop and report it; the flicker is the size of ``change``.
            if (pass > 1 && change >= .99 * lastChange) {
                R.settleStalledMm = change;
                break;
            }
            lastChange = change;
        }
        // Failure revision 4: every pass converged and the last moved the field by at most FLICKER_MM without progress
        // (a row at zero clearance alternating between linearisations): rest, as revision 1 had it.
        const bool flicker = params.failureRevision == 4 && R.report.converged && R.settleStalledMm > 0. &&
                             R.settleStalledMm <= FLICKER_MM;
        R.tickStallAccepted = R.tickStallAccepted || flicker;
        if (beforeSettle && !equilibrium && !flicker) {
            // Failed static initialization never establishes rest. Discard
            // every pass and solve a single proximal gravity problem from
            // the entering geometry. Its inertia term uses one tick, as in
            // the first pass. This bounds unsupported sag before contact
            // engages. No physical time, history relaxation or dose here.
            beforeSettle->undo(R,false);
            ++R.rejectedSettles;
            R.tickSettleRejected = R.awakeAfterRejection = true;
            reject_trial(R);
            const auto external = R.contacts.size();
            if (grid && bears(R)) anatomy_rows(R,*grid,dt);
            step(R,dt,params,gravity,true,dt,nullptr,nullptr,true);
            finish_anatomy(R,external);
            if (!R.report.converged) reject_trial(R);
            R.settleMaxMm = R.report.maxDisplacementMm;
            if (!unrelaxedSettle) {
                R.loads.swap(loads);
                R.holds.swap(holds);
                R.contacts.swap(rows);
            }
            R.settleMs = now_ms()-start;
            return;
        }
        R.settleMaxMm = R.report.maxDisplacementMm;
        if (!unrelaxedSettle) {
            R.loads.swap(loads);
            R.holds.swap(holds);
            R.contacts.swap(rows);
        }
        // S4: the settled field is the state the tissue has long held under its weight, so its Maxwell branches are
        // fully relaxed (branch stress mu_b Kdev (d - z_b) zero: z_b = d at the settled displacement, with the
        // rotations the next step lags). The first dynamic step from the settle is then its equilibrium; before, the
        // memories stayed at zero and that step rebounded (0.043 mm on the PTNT_9458 brain, then a 20 s relaxation).
        // RESECTIONLAB_REFERENCE_PATHS=soft-unrelaxed-settle keeps the memories as they were.
        if (!unrelaxedSettle && !R.ratios.empty()) relax_fixed(R,std::vector<double>(R.ratios.size(),0.));
        // The passes' solutions are near-duplicates; the rank-revealing warm start (soft_solver.cpp) drops the
        // directions that are only roundoff. The single Gram-Schmidt reference keeps the settled solution alone.
        if (singleGramSchmidt && !R.history.empty()) R.history.resize(1);
        R.atRest = R.mobile.empty() && (!R.in->ogden() || R.report.converged);
        R.restHeld = false;
        R.settleMs = now_ms() - start;
    }

    // ANATOMY ROWS (phase 3): a region with weight in air rests on what is below it. The retained corner sub-samples
    // of its static cells that have static material of another label within one cell become unilateral rows against
    // that material, taken at its rest position (sub-samples of the grid): at the sample's deformed position p, the
    // nearest such sample q (within the cells around p, out to this tick's predicted travel) gives the normal
    // (p - q) / |p - q| and the clearance |p - q| - s between the represented surfaces (each sub-sample a cube of side
    // s, the spacing); a sample found inside that
    // material takes the normal (X - q) / |X - q| toward its rest position X, so it is pushed back out the way it came; rows within ANATOMY_MARGIN_MM of contact are added to this tick's
    // solve with the contact family's penalty (25 E_inst s). Not covered: a region against itself (a flap folded onto
    // its own layer) and against another region's deformed tissue (taken at rest).
    static constexpr double ANATOMY_MARGIN_MM = .5;
    Vec3 velocity(const Region& R, const Embedding& e) const {
        Vec3 v;
        if (e.piece < 0) return v;
        const auto& p = R.pieces[static_cast<std::size_t>(e.piece)];
        for (int c = 0; c < 8; ++c) {
            const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
            v.x += e.w[c] * R.v[3 * n];
            v.y += e.w[c] * R.v[3 * n + 1];
            v.z += e.w[c] * R.v[3 * n + 2];
        }
        return v;
    }

    // A trilinear element is inside the convex hull of its eight deformed
    // corners. Search those bounds before sampling the retained material.
    // Avoid building a copy of every sub-sample of a deep brain volume.
    struct MovingTargets {
        struct Box {
            Vec3 lo{1e300,1e300,1e300}, hi{-1e300,-1e300,-1e300};
            void include(Vec3 x) {
                lo={std::min(lo.x,x.x),std::min(lo.y,x.y),std::min(lo.z,x.z)};
                hi={std::max(hi.x,x.x),std::max(hi.y,x.y),std::max(hi.z,x.z)};
            }
            double distance2(Vec3 p) const {
                const auto x=std::max({lo.x-p.x,0.,p.x-hi.x});
                const auto y=std::max({lo.y-p.y,0.,p.y-hi.y});
                const auto z=std::max({lo.z-p.z,0.,p.z-hi.z});
                return x*x+y*y+z*z;
            }
        };
        struct Sample { std::int64_t cell; int sub; Vec3 position; };
        struct Leaf {
            bool built=false;
            std::vector<Sample> samples;
        };
        const Region* partner=nullptr;
        std::vector<Box> boxes;
        std::vector<Leaf> leaves;
        std::size_t offset=1;
    };

    MovingTargets moving_targets(const Region& R) const {
        MovingTargets index;
        if (!R.paired) return index;
        const auto& P=regions[R.couplePartner];
        index.partner=&P;
        while (index.offset<P.pieces.size()) index.offset*=2;
        index.boxes.resize(2*index.offset);
        index.leaves.resize(P.pieces.size());
        for (std::size_t i=0;i<P.pieces.size();++i) {
            auto& box=index.boxes[index.offset+i];
            for (auto n : P.pieces[i].nodes)
                box.include(P.nodeRest[n]+Vec3{P.u[3*n],P.u[3*n+1],P.u[3*n+2]});
        }
        for (auto i=index.offset-1;i>0;--i) for (auto j : {2*i,2*i+1}) {
            if (index.boxes[j].lo.x>index.boxes[j].hi.x) continue;
            index.boxes[i].include(index.boxes[j].lo);
            index.boxes[i].include(index.boxes[j].hi);
        }
        return index;
    }

    const std::vector<MovingTargets::Sample>& moving_samples(MovingTargets& index, std::size_t pi,
                                                              const MaterialGrid& grid) const {
        auto& leaf=index.leaves[pi];
        if (leaf.built) return leaf.samples;
        leaf.built=true;
        const auto& P=*index.partner;
        const auto& piece=P.pieces[pi];
        const auto e=eijk(P,piece.gid);
        leaf.samples.reserve(piece.count);
        for (int i=0;i<P.m;++i) for (int j=0;j<P.m;++j) for (int k=0;k<P.m;++k) {
            if (!bit(piece.bits,local(P,i,j,k))) continue;
            const auto cell=cell_of(e[0]*P.s+i/4,e[1]*P.s+j/4,e[2]*P.s+k/4);
            const int sub=(i%4)*16+(j%4)*4+k%4;
            const double t[3]={(i+.5)/P.m,(j+.5)/P.m,(k+.5)/P.m};
            Embedding emb;
            emb.piece=static_cast<int>(pi);
            hex8::corner_weights(t,emb.w);
            const auto x=grid.sample_centre(cell,sub)+displacement(P,emb);
            leaf.samples.push_back({cell,sub,x});
        }
        return leaf.samples;
    }

    // The row of sample ``a`` (at its current deformed position) for an assumed travel: false when none.
    bool anatomy_row(const Region& R, const MaterialGrid& grid, const AnatomySample& a, double travel, double k,
                     ContactRow& row, std::int64_t source, Region::Face& face, MovingTargets& moving, bool skipPartner = false) const {
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        const auto sp = scene->spacing();
        const double s = std::min({sp.x, sp.y, sp.z}) / GRID_N;
        const double cellMin = std::min({sp.x, sp.y, sp.z});
        // S16: a sample of a cell on an intact coupled interface is held to the partner by the coupling, not by rows.
        const auto other = [&](std::int64_t cell) {
            const auto label = labels[static_cast<std::size_t>(cell)];
            if (skipPartner && R.coupleLabel[label]) return false;
            if (moving.partner && R.coupleLabel[label]) {
                const auto c=grid.index(cell);
                const auto& P=*moving.partner;
                const auto range=by_gid(P.pieces,gid_of(P,c[0]/P.s,c[1]/P.s,c[2]/P.s));
                if (range.first!=range.second) return false;
            }
            return label && R.slot[label] < 0 && R.sliding[label] != 2 && !grid.owner(cell) && grid.mask(cell) != 0;
        };
        const Vec3 u = displacement(R, a.emb);
        const Vec3 p = a.X + u;
        const Vec3 vox = scene->to_voxel(p);
        const std::array<std::int64_t, 3> at{static_cast<std::int64_t>(std::floor(vox.x + .5)),
                                             static_cast<std::int64_t>(std::floor(vox.y + .5)),
                                             static_cast<std::int64_t>(std::floor(vox.z + .5))};
        // The reach: the margin plus the travel, in whole cells around p. The nearest retained sample of other
        // material within it, as the scan of the whole cube in (di, dj, dk, sample) order finds it (the first
        // strictly nearer wins), visited ring by ring and stopped once no farther ring can hold a nearer sample or a
        // row: a sample in Chebyshev ring r is at least (r - 7/8) voxels from p along one axis.
        const auto reach = static_cast<std::int64_t>(std::ceil((ANATOMY_MARGIN_MM + travel) / cellMin));
        double best = std::numeric_limits<double>::infinity();
        std::array<std::int64_t, 4> bestKey{};
        const auto it = R.sheet ? R.pairs.find(source) : R.pairs.end();
        bool incumbent = false;
        Vec3 q;
        const auto visit = [&](std::int64_t i, std::int64_t j, std::int64_t kk) {
            const auto n = cell_of(i, j, kk);
            if (!other(n)) return;
            const auto mask = grid.mask(n);
            for (int t = 0; t < GRID_SAMPLES; ++t)
                if ((mask >> t) & 1u) {
                    const Vec3 y2 = grid.sample_centre(n, t);
                    const double d = norm(p - y2);
                    const std::array<std::int64_t, 4> key{i - at[0], j - at[1], kk - at[2], t};
                    const bool previous = it != R.pairs.end() && it->second.target == GRID_SAMPLES*n + t;
                    if (d < best || (d == best && (previous != incumbent ? previous : key < bestKey))) {
                        best = d; q = y2; bestKey = key; incumbent = previous;
                    }
                }
        };
        if (reach > 2 && !anatomyRings) {
            // A fast-moving or newly unsupported fragment can ask for
            // hundreds of rings, even outside the grid. Search the same
            // cube clipped to the image. The distance to any centre in a
            // voxel box is at least the distance to that box (including
            // the outermost sub-samples) times the smallest singular value.
            // Visit the nearer half first. Keep equal distances for the
            // historical cell order and the sheet's incumbent on a tie.
            using BoxEnd = std::array<std::int64_t,3>;
            BoxEnd lo, hi;
            const double x[3] = {vox.x,vox.y,vox.z};
            for (int i=0; i<3; ++i) {
                lo[i] = std::max<std::int64_t>(0,at[i]-reach);
                hi[i] = std::min<std::int64_t>(sh[i]-1,at[i]+reach);
                if (lo[i] > hi[i]) return false;
            }
            const auto search = [&](auto&& self, BoxEnd a, BoxEnd b) -> void {
                int axis = 0;
                double d2 = 0.;
                for (int i=0; i<3; ++i) {
                    const auto delta = std::max({0.,a[i]-.375-x[i],x[i]-b[i]-.375});
                    d2 += delta*delta;
                    if (b[i]-a[i] > b[axis]-a[axis]) axis = i;
                }
                const double lower = std::sqrt(d2)*sigmaMin*(1.-1e-12);
                if (lower > best || lower-s >= ANATOMY_MARGIN_MM+travel) return;
                if (b[axis]-a[axis] < 4) {
                    for (auto i=a[0]; i<=b[0]; ++i)
                        for (auto j=a[1]; j<=b[1]; ++j)
                            for (auto k=a[2]; k<=b[2]; ++k) visit(i,j,k);
                    return;
                }
                const auto mid = (a[axis]+b[axis])/2;
                auto left=b, right=a;
                left[axis]=mid;
                right[axis]=mid+1;
                const bool first = x[axis] <= mid+.5;
                self(self,first ? a : right, first ? left : b);
                self(self,first ? right : a, first ? b : left);
            };
            search(search,lo,hi);
        } else {
            for (std::int64_t ring = 0; ring <= reach; ++ring) {
                if (ring > 0) {
                    const double bound = (static_cast<double>(ring) - .875) * sigmaMin * (1. - 1e-12);
                    if (best < bound || bound - s >= ANATOMY_MARGIN_MM + travel) break;
                }
                for (std::int64_t di = -ring; di <= ring; ++di)
                    for (std::int64_t dj = -ring; dj <= ring; ++dj)
                        for (std::int64_t dk = -ring; dk <= ring; ++dk) {
                            if (std::max({std::llabs(di), std::llabs(dj), std::llabs(dk)}) != ring) continue;
                            const std::int64_t i = at[0] + di, j = at[1] + dj, kk = at[2] + dk;
                            if (i < 0 || j < 0 || kk < 0 || i >= sh[0] || j >= sh[1] || kk >= sh[2]) continue;
                            visit(i,j,kk);
                        }
            }
        }
        bool moved=false;
        if (moving.partner) {
            const auto query=[&](auto&& self, std::size_t i) -> void {
                const double radius=std::min(best,ANATOMY_MARGIN_MM+travel+s)+1e-10;
                if (moving.boxes[i].distance2(p)>radius*radius) return;
                if (i<moving.offset) {
                    self(self,2*i);
                    self(self,2*i+1);
                    return;
                }
                for (const auto& y : moving_samples(moving,i-moving.offset,grid)) {
                    const double d=norm(p-y.position);
                    if (d>best || R.represented.count({source/GRID_SAMPLES,y.cell})) continue;
                    const auto c=grid.index(y.cell);
                    const std::array<std::int64_t,4> key{c[0]-at[0],c[1]-at[1],c[2]-at[2],y.sub};
                    if (d<best || (d==best && key<bestKey)) {
                        best=d; q=y.position; bestKey=key; moved=true;
                    }
                }
            };
            query(query,1);
        }
        if (!(best - s < ANATOMY_MARGIN_MM + travel)) return false;
        if (R.sheet) {
            // The material samples are grid-aligned boxes. Use their separating
            // face rather than the tangent of a sphere at each corner. Sliding
            // over one plane now leaves both its normal and its offset fixed.
            const auto target = GRID_SAMPLES * cell_of(at[0]+bestKey[0],at[1]+bestKey[1],at[2]+bestKey[2])+bestKey[3];
            const bool same = !moved && incumbent;
            // If the centre has entered retained material use the face back
            // toward its origin, as in the original recovery rule.
            bool inside = true;
            for (int axis = 0; axis < 3; ++axis)
                inside &= std::fabs(physics::dot(R.normal[axis],p-q)) <= .5*R.height[axis]/R.m;
            double bestFace = -std::numeric_limits<double>::infinity();
            for (int axis = 0; axis < 3; ++axis) {
                const auto n = R.normal[axis];
                const double pitch = R.height[axis]/R.m;
                // The two rest centres differ by an integer number of face
                // spacings, even on an oblique scan. Preserve exact zero gaps.
                const auto offset = moved ? physics::dot(n,a.X-q)/pitch : std::round(physics::dot(n,a.X-q)/pitch);
                const double shift = physics::dot(n,u);
                const double distance = pitch*offset + (inside ? 0. : shift);
                const bool negative = distance < 0. || (distance == 0. && offset < 0.);
                const double gap = ((negative ? -offset : offset)-1.)*pitch;
                const double separation = std::fabs(distance)-pitch;
                const unsigned side = 2*axis + negative;
                if (separation > bestFace || (same && separation == bestFace && side == it->second.side)) {
                    bestFace = separation;
                    face = {target,side,false};
                    row.normal = negative ? -1.*n : n;
                    row.gap = gap;
                }
            }
            row.rest = a.X;
            // The static proxy on the other side is deformable if its label
            // belongs to a soft region. Eliminate the two surface indentations
            // under a common normal force: 1/k_pair = 1/k_self + 1/k_other.
            // No elastic declaration (e.g. bone) means a rigid counterface.
            row.stiffness = k;
            const auto label = labels[std::size_t(target/GRID_SAMPLES)];
            for (const auto& otherRegion : regions) if (otherRegion.slot[label] >= 0) {
                const double otherK = anatomy_stiffness(otherRegion);
                row.stiffness = k*otherK/(k+otherK);
                break;
            }
            row.active = same && it->second.side == face.side ? it->second.active : row.gap + physics::dot(row.normal,u) < 0.;
            return true;
        }
        if (!(best > 0.)) return false;
        // Inside the other material (the sub-sample at p is retained there): push it back out the way it came,
        // toward its rest position; outside, away from the nearest sample.
        bool inside = false;
        if (at[0] >= 0 && at[1] >= 0 && at[2] >= 0 && at[0] < sh[0] && at[1] < sh[1] && at[2] < sh[2]) {
            const auto there = cell_of(at[0], at[1], at[2]);
            if (other(there)) {
                const double f[3] = {vox.x + .5 - double(at[0]), vox.y + .5 - double(at[1]), vox.z + .5 - double(at[2])};
                int idx[3];
                for (int a2 = 0; a2 < 3; ++a2) idx[a2] = std::clamp(static_cast<int>(std::floor(f[a2] * GRID_N)), 0, GRID_N - 1);
                inside = (grid.mask(there) >> ((idx[0] * GRID_N + idx[1]) * GRID_N + idx[2])) & 1u;
            }
        }
        Vec3 n = (1. / best) * (p - q);
        if (inside) {
            const double back = norm(a.X - q);
            if (!(back > 0.)) return false;
            n = (1. / back) * (a.X - q);
        }
        // Each sub-sample stands for a cube of side s: the represented surfaces are s apart.
        const double clearance = physics::dot(n, p - q) - s;
        row = ContactRow();
        row.rest = a.X;
        row.normal = n;
        row.gap = clearance - physics::dot(row.normal, u);
        row.stiffness = k;
        row.active = clearance < 0.;
        return true;
    }

    double anatomy_stiffness(const Region& R) const {
        const auto sp = scene->spacing();
        const double s = std::min({sp.x, sp.y, sp.z}) / GRID_N;
        double youngMax = 0.;
        for (double E : R.in->youngPa) youngMax = std::max(youngMax, E);
        double ratioSum = 0.;
        for (double r : R.ratios) ratioSum += r;
        return 25. * youngMax * (1. + ratioSum) * 1e-6 * s;   // N/mm
    }

    // One joint step or alternating trial fields. Previous-step displacements,
    // velocities and Maxwell history stay fixed until both solves pass. The
    // residual is the sum of norms of the point force mismatches, in N. This
    // bounds net force error without relying on cancellation between patches.
    bool joint(Region& B, Region& D, const MaterialGrid& grid, double dt, Vec3 g, const SoftParameters& params,
               bool brainChanged, bool duraChanged, double settleH=0.) {
        const auto begin=now_ms();
        const bool statics=settleH>0.;
        OpenFaces pending;
        const auto externalB=B.contacts, externalD=D.contacts;
        int retries=0;
        for (;;) {
            interface_points(D,B,grid);
            if (B.seam.empty() && pending.empty()) {
                for (auto* R : {&B,&D}) if (!R->coupleSeen.empty()) {
                    R->coupleSeen.clear();
                    R->atRest=R->restHeld=R->restAdopt=false;
                }
                return false;
            }
            struct Side {
                Region& r;
                bool changed;
                std::vector<double> x;
                std::size_t external;
                bool solved=false, wake=false;
                double travel=0., ms=0.;
                int rounds=0, iterations=0;
                Side(Region& r, bool changed):r(r),changed(changed),x(r.u),external(r.contacts.size()) {}
            };
            Side brain(B,brainChanged), dura(D,duraChanged);
            const auto solve=[&](Side& a, const Side& b) {
                auto& R=a.r;
                R.target.clear();
                for (const auto& p : R.seam) R.target.push_back(sample_field(b.r,p.partner,b.x));
                a.wake=R.target.size()!=R.coupleSeen.size();
                if (!a.wake) for (std::size_t i=0; i<R.target.size(); ++i) {
                    const auto d=R.target[i]-R.coupleSeen[i];
                    a.travel=std::max({a.travel,std::fabs(d.x),std::fabs(d.y),std::fabs(d.z)});
                }
                a.wake |= a.travel>REST_MM;
                if (!statics && !a.solved && R.atRest && !a.changed && !b.changed && !a.wake && a.travel==0. &&
                    R.loads.empty() && R.holds.empty() && R.dirichlet.empty() &&
                    (R.restHeld ? !R.rowsReplaced : rows_quiet(R))) return true;
                if (!a.solved && bears(R) && any_nonzero(g) &&
                    std::any_of(R.nodeWeightKg.begin(),R.nodeWeightKg.end(),[](double x){return x!=0.;}))
                    anatomy_rows(R,grid,dt);
                step(R,dt,params,g,statics,settleH,&a.x);
                a.solved=true;
                a.ms+=R.report.stepMs;
                a.rounds+=R.report.rounds;
                a.iterations+=R.report.totalIterations;
                return R.report.converged;
            };
            // Use the same nonlinear iteration budget as a pressure solve. An
            // exhausted budget rejects the pair, even when each local CG converged.
            bool ok=false;
            double residual=0.;
            int sweeps=0;
            const auto constrained=[](const Region& r) {
                return std::any_of(r.contacts.begin(),r.contacts.end(),[](const auto& row){return bool(row.impact);});
            };
            // The projected six-DOF body and a truly resting block retain the
            // alternating solve. Both paths check the same force and CG gates.
            const bool simultaneous=!B.seam.empty() && !constrained(B) && !constrained(D) &&
                (!B.atRest || brainChanged || duraChanged) && (!D.atRest || brainChanged || duraChanged);
            double cgMs=0.;
            if (simultaneous) {
                Block left(B), right(D);
                for (Side* a : {&brain,&dura}) {
                    auto& R=a->r;
                    a->solved=true;
                    if (bears(R) && any_nonzero(g) &&
                        std::any_of(R.nodeWeightKg.begin(),R.nodeWeightKg.end(),[](double x){return x!=0.;}))
                        anatomy_rows(R,grid,dt);
                }
                for (int round=0;round<params.contactRounds;++round) {
                    ++sweeps;
                    for (auto* block : {&left,&right}) {
                        const auto start=now_ms();
                        step(block->r,dt,params,g,statics,settleH,&block->x,nullptr,false,nullptr,block);
                        (block==&left?brain:dura).ms+=now_ms()-start;
                    }
                    const std::array<std::vector<double>,2> from{left.x,right.x};
                    const auto tCg=now_ms();
                    bool converged=paired_cg(left,right,params,false);
                    if (!converged && params.failureRevision>=3) {
                        ++B.tickColdRestarts;
                        ++D.tickColdRestarts;
                        converged=paired_cg(left,right,params,true);
                    }
                    cgMs+=now_ms()-tCg;
                    if (!converged) break;
                    if (!update_pair(left,right,from)) {ok=true; break;}
                }
                for (auto* block : {&left,&right}) {
                    auto& a=block==&left?brain:dura;
                    auto& b=block==&left?right:left;
                    auto& R=block->r;
                    R.target.clear();
                    for (const auto& p : R.seam) R.target.push_back(sample_field(b.r,p.partner,b.x));
                    if (ok) {
                        block->finish=true;
                        step(R,dt,params,g,statics,settleH,&a.x,nullptr,false,nullptr,block);
                    }
                    R.report.residual=block->relative;
                    a.iterations=block->iterations;
                    a.rounds=sweeps;
                    if (ok) a.ms+=R.report.stepMs;
                }
            } else
            for (int round=0; round<params.contactRounds; ++round) {
                ++sweeps;
                if (!solve(brain,dura) || !solve(dura,brain)) break;
                residual=0.;
                for (std::size_t i=0; i<B.seam.size(); ++i) {
                    const auto& p=B.seam[i];
                    residual+=norm(traction(p,sample_field(D,p.partner,dura.x)-B.target[i]));
                }
                if (residual<=1e-10) { ok=true; break; }
            }
            // A face releases at the first tensile crossing. Discard the
            // trial and rebuild unilateral rows on the entering geometry.
            // A failed re-solve rolls back every release made this tick.
            bool opened=false;
            if (ok) for (const auto& p : D.seam) {
                const auto gap=sample_field(D,p.self,dura.x)-sample_field(B,p.partner,brain.x);
                if (physics::dot(p.n,gap)>OPENING_MM && released.emplace(p.dura,p.brain).second) {
                    pending.emplace(p.dura,p.brain);
                    opened=true;
                }
            }
            if (opened && ++retries<params.contactRounds) {
                for (Side* a : {&brain,&dura}) {
                    a->r.contacts=a==&brain ? externalB : externalD;
                    a->r.trialPairs.clear();
                    a->r.atRest=false;
                }
                brainChanged=duraChanged=true;
                continue;
            }
            if (opened) ok=false;
            if (!ok) for (const auto& f : pending) released.erase(f);
            // No update is visible to another family until the whole pair accepts.
            for (Side* a : {&brain,&dura}) {
                auto& R=a->r;
                auto& rep=R.report;
                if (!a->solved) {
                    rep=RegionReport();
                    rep.region=R.in->name; rep.materialLaw=R.in->materialLaw;
                    rep.solved=true;
                    rep.nodes=R.nodeLattice.size(); rep.elements=R.elements; rep.pieces=R.pieces.size();
                    rep.contactForces.assign(a->external,0.);
                    if (R.restHeld) rest_forces(R);
                    rep.maxDisplacementMm=peak_displacement(R.u);
                }
                if (!ok) rep.converged=false;
                if (simultaneous && R.target.size()==R.coupleSeen.size()) {
                    for (std::size_t i=0;i<R.target.size();++i) {
                        const auto d=R.target[i]-R.coupleSeen[i];
                        a->travel=std::max({a->travel,std::fabs(d.x),std::fabs(d.y),std::fabs(d.z)});
                    }
                    a->wake=a->travel>REST_MM;
                } else if (simultaneous) a->wake=true;
                if (ok && a->solved) commit_pair_field(R,a->x,dt,statics);
                if (a->solved) finish_anatomy(R,a->external);
                if (!ok && statics) reject_trial(R);
                else if (!ok) {
                    ++R.unconverged;
                    fallback(R,dt,params.failureRevision>=4);
                } else if (a->solved) {
                    R.coupleSeen=R.target;
                    R.atRest=!a->changed && R.loads.empty() && R.holds.empty() && R.dirichlet.empty() &&
                        std::all_of(R.v.begin(),R.v.end(),[dt](double v){return std::fabs(v)*dt<=REST_MM;});
                    R.restHeld=R.restAdopt=R.atRest &&
                        std::any_of(R.contacts.begin(),R.contacts.end(),[](const ContactRow& c){return c.active;});
                    if (R.atRest) std::fill(R.v.begin(),R.v.end(),0.);
                }
                rep.stepMs=a->ms; rep.rounds=a->rounds; rep.totalIterations=a->iterations;
                rep.layerIterations=sweeps; rep.couplingResidualN=residual;
                rep.couplingFaces=R.represented.size();
                if (simultaneous) {
                    rep.jointRounds=sweeps;
                    rep.cgMs=cgMs;  // one shared solve, also included in couplingMs
                    a->wake |= brainChanged || duraChanged;
                }
                rep.couplingNodes=R.seam.size(); rep.couplingTravelMm=a->travel; rep.couplingWake=a->wake;
                R.rowsReplaced=false;
            }
            double force=0.;
            for (const auto& p : B.seam)
                force+=norm(traction(p,displacement(B,p.self)-displacement(D,p.partner)));
            B.report.couplingForceN=D.report.couplingForceN=force;
            B.report.couplingMs=D.report.couplingMs=now_ms()-begin;
            B.seam.clear(); D.seam.clear();
            return true;
        }
    }

    static double peak_displacement(const std::vector<double>& u) {
        double peak=0.;
        for (std::size_t i=0; i<u.size(); i+=3)
            peak=std::max(peak,norm(Vec3{u[i],u[i+1],u[i+2]}));
        return peak;
    }

    void commit_pair_field(Region& R, std::vector<double>& x, double dt, bool statics) {
        for (std::size_t i=0; i<x.size(); ++i) R.v[i]=statics ? 0. : (x[i]-R.u[i])/dt;
        std::vector<double> gamma;
        for (double tau : R.taus) gamma.push_back(tau/(tau+dt));
        if (!statics && !gamma.empty()) for (std::size_t i=0; i<R.pieces.size(); ++i) {
            double u[24];
            gather(R,R.pieces[i],x,u);
            hex8::prony_update(R.ref,R.rot[i],u,static_cast<int>(gamma.size()),gamma.data(),R.pieces[i].z.data());
        }
        R.history.insert(R.history.begin(),x);
        if (R.history.size()>HISTORY) R.history.resize(HISTORY);
        R.u.swap(x);
        R.report.maxDisplacementMm=peak_displacement(R.u);
        if (statics) embeddings(R); else exposure(R,dt,false);
    }

    // The two regions settle together. A static pass is a proximal solve,
    // with no elapsed time, dose, velocity or Maxwell update. Keep tools
    // aside until the first dynamic step, as for the regional settle.
    void settle_pair(Region& B, Region& D, const MaterialGrid& grid, Vec3 g, double dt,
                     const SoftParameters& params) {
        if (!B.settleDue && !D.settleDue) return;
        const auto weighted=[](const Region& R) {
            return std::any_of(R.nodeWeightKg.begin(),R.nodeWeightKg.end(),[](double w){return w!=0.;});
        };
        interface_points(D,B,grid);
        if (B.seam.empty() || !any_nonzero(g) || (!weighted(B) && !weighted(D))) {
            B.seam.clear(); D.seam.clear();
            for (auto* r : {&B,&D}) if (r->settleDue && !r->pieces.empty()) settle(*r,params,g,dt,&grid);
            return;
        }
        struct Initial {
            Region& r;
            Checkpoint fields;
            std::vector<Vec3> seen;
            std::map<std::int64_t, PointLoad> loads;
            std::map<std::int64_t, HoldSpring> holds;
            std::vector<ContactRow> rows;
            Initial(Region& r,bool keep):r(r),fields(r,false),seen(r.coupleSeen) {
                r.settleDue=false;
                r.settlePasses=0;
                r.settleStalledMm=0.;
                if (!keep) { loads.swap(r.loads); holds.swap(r.holds); rows.swap(r.contacts); }
            }
        };
        const auto start=now_ms();
        Initial left(B,unrelaxedSettle), right(D,unrelaxedSettle);
        const auto saved=released;
        double previous=std::numeric_limits<double>::infinity();
        bool ok=false;
        for (int i=0;i<SETTLE_PASSES;++i) {
            const auto b=B.u, d=D.u;
            ++B.settlePasses; ++D.settlePasses;
            if (!joint(B,D,grid,dt,g,params,true,true,std::min(1.,dt*std::pow(4.,i))) ||
                !B.report.converged || !D.report.converged) break;
            double change=0., peak=0.;
            for (const auto* r : {&B,&D}) {
                const auto& before=r==&B ? b : d;
                for (std::size_t j=0;j<before.size();++j) {
                    change=std::max(change,std::fabs(r->u[j]-before[j]));
                    peak=std::max(peak,std::fabs(r->u[j]));
                }
            }
            if (change<=std::max(1e-6*peak,SETTLE_FLOOR_MM)) {ok=true; break;}
            if (i>1 && change>=.99*previous) {
                B.settleStalledMm=D.settleStalledMm=change;
                // Only revision 4 accepts this bounded flicker. Both solves
                // converged on every pass, as required for a regional settle.
                if (params.failureRevision==4 && change<=FLICKER_MM) {
                    B.tickStallAccepted=D.tickStallAccepted=true;
                    ok=true;
                }
                break;
            }
            previous=change;
        }
        if (!ok) {
            released=saved;
            for (auto* a : {&left,&right}) {
                auto& r=a->r;
                a->fields.undo(r,false);
                r.coupleSeen.swap(a->seen);
                ++r.rejectedSettles;
                r.tickSettleRejected=r.awakeAfterRejection=true;
                reject_trial(r);
            }
            joint(B,D,grid,dt,g,params,true,true,dt);
        }
        for (auto* a : {&left,&right}) {
            auto& r=a->r;
            if (!unrelaxedSettle) {
                a->loads.swap(r.loads); a->holds.swap(r.holds); a->rows.swap(r.contacts);
                if (ok && !r.ratios.empty()) relax_fixed(r,std::vector<double>(r.ratios.size(),0.));
            }
            r.settleMaxMm=peak_displacement(r.u);
            r.settleMs=now_ms()-start;
            r.atRest=ok && r.mobile.empty();
            r.restHeld=r.restAdopt=false;
            r.report.settlePasses=r.settlePasses;
            r.report.settleMaxMm=r.settleMaxMm;
            r.report.settleMs=r.settleMs;
            r.report.settleStalledMm=r.settleStalledMm;
        }
    }

    // S16. Revision 2 couples the regions named brain and dura (each the other's partner). Toggling, or changing the
    // stiffness, re-derives every region's supports at its next sync and wakes it.
    static void coupling_labels(std::vector<Region>& all, unsigned revision, bool rederive) {
        int brain = -1, dura = -1;
        for (std::size_t i = 0; i < all.size(); ++i) {
            if (all[i].in->name == "brain") brain = static_cast<int>(i);
            if (all[i].in->name == "dura") dura = static_cast<int>(i);
        }
        for (std::size_t i = 0; i < all.size(); ++i) {
            auto& R = all[i];
            R.coupleLabel.clear();
            R.couplePartner = -1;
            R.paired = false;
            R.seam.clear();
            R.represented.clear();
            if (revision >= 2 && brain >= 0 && dura >= 0 && (int(i) == brain || int(i) == dura)) {
                R.paired = revision == 3;
                R.couplePartner = int(i) == brain ? dura : brain;
                R.coupleLabel.assign(R.sliding.size(), 0);
                for (auto l : all[static_cast<std::size_t>(R.couplePartner)].in->labels) R.coupleLabel[l] = 1;
            }
            if (rederive) {
                R.topoValid = false;
                R.pending.prepared = {};
                R.atRest = R.restHeld = R.restAdopt = false;
                R.coupleSeen.clear();
            }
        }
    }

    // Revision 4. Label 2 in this lookup denotes another deformable material, never a
    // rigid sliding plane. Geometry is copied into background topology preparations.
    static void layer_labels(std::vector<Region>& all, bool coupled) {
        for (auto& R : all) {
            std::fill(R.sliding.begin(), R.sliding.end(), 0);
            for (auto l : R.in->slidingLabels) R.sliding[l] = 1;
            if (coupled)
                for (const auto& B : all) if (&B != &R)
                    for (auto l : B.in->labels) R.sliding[l] = 2;
            R.topoValid = false;
            R.pending.prepared = {};
        }
    }

    struct Interface {
        Region *hard, *soft;
        Vec3 first, second, normal;
        double k, relaxation, force = 0., advance = 0.;
        std::size_t row = 0;
    };

    // Frictionless quadrature on initially adjacent faces. One cell-face midpoint on
    // intact cells, otherwise one point per retained opposing pair of sample faces.
    // Bias the two embeddings into the correct incident elements at round-off ties.
    std::vector<Interface> interfaces(const MaterialGrid& grid) {
        std::vector<Interface> out;
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        const auto sp = scene->spacing();
        const double s = std::min({sp.x, sp.y, sp.z}) / GRID_N;
        for (auto& A : regions) for (auto& B : regions) {
            if (&A == &B || A.pieces.empty() || B.pieces.empty()) continue;
            const double ka = anatomy_stiffness(A), kb = anatomy_stiffness(B);
            if (ka < kb || (ka == kb && &A > &B)) continue;
            std::int64_t last = -1;
            for (const auto& piece : A.pieces) {
                if (last == piece.gid) continue;
                last = piece.gid;
                const auto e = eijk(A, piece.gid);
                for (int i = 0; i < A.s; ++i) for (int j = 0; j < A.s; ++j) for (int k = 0; k < A.s; ++k) {
                    const std::int64_t c[]{e[0]*A.s+i, e[1]*A.s+j, e[2]*A.s+k};
                    if (c[0] >= sh[0] || c[1] >= sh[1] || c[2] >= sh[2]) continue;
                    const auto a = cell_of(c[0],c[1],c[2]);
                    if (A.slot[labels[a]] < 0 || !grid.mask(a) || grid.owner(a)) continue;
                    for (int axis = 0; axis < 3; ++axis) for (int sign : {-1,1}) {
                        std::int64_t d[]{c[0],c[1],c[2]};
                        d[axis] += sign;
                        if (d[axis] < 0 || d[axis] >= sh[axis]) continue;
                        const auto b = cell_of(d[0],d[1],d[2]);
                        if (B.slot[labels[b]] < 0 || !grid.mask(b) || grid.owner(b)) continue;
                        const Vec3 ab = scene->to_ras({double(d[0]),double(d[1]),double(d[2])}) -
                                        scene->to_ras({double(c[0]),double(c[1]),double(c[2])});
                        const Vec3 n = A.normal[axis] * (physics::dot(ab,A.normal[axis]) < 0. ? -1. : 1.);
                        const auto emit = [&](Vec3 x, double area) {
                            const Vec3 first = x - ab*1e-9, second = x + ab*1e-9;
                            if (embed(A,first).piece >= 0 && embed(B,second).piece >= 0)
                                out.push_back({&A,&B,first,second,n,kb*area/(s*s),ka/(ka+kb)});
                        };
                        const double area = A.area[axis]/(A.s*A.s);
                        if (~grid.mask(a) == 0 && ~grid.mask(b) == 0) {
                            emit(scene->to_ras({double(c[0]),double(c[1]),double(c[2])}) + ab*.5, area);
                            continue;
                        }
                        for (int u=0; u<4; ++u) for (int v=0; v<4; ++v) {
                            int p[3];
                            p[axis] = sign > 0 ? 3 : 0;
                            p[(axis+1)%3] = u;
                            p[(axis+2)%3] = v;
                            const int m = 16*p[0]+4*p[1]+p[2];
                            p[axis] = 3-p[axis];
                            const int l = 16*p[0]+4*p[1]+p[2];
                            if ((grid.mask(a) >> m & 1) && (grid.mask(b) >> l & 1))
                                emit((grid.sample_centre(a,m)+grid.sample_centre(b,l))*.5, area/16.);
                        }
                    }
                }
            }
        }
        return out;
    }

    // Dirichlet-Neumann split. The stiffer body's predicted motion drives one-sided
    // rows on the softer body, whose compressive tractions return as equal opposite
    // loads. Iterate the traction for comparable impedances. For a contrast >=1000:1
    // use a single predictor/corrector and report the actual normal splitting error.
    // Trials never integrate velocity, memory, injury or rest. Only the final reverse
    // sweep commits, so a reaction is applied exactly once in this tick.
    void couple(std::vector<Interface>& faces, const MaterialGrid& grid, double dt,
                const SoftParameters& params, Vec3 gravity) {
        std::vector<Region*> order;
        std::vector<std::unique_ptr<Checkpoint>> checkpoints(regions.size());
        std::vector<std::size_t> ext(regions.size()), base(regions.size());
        std::vector<int> trialRotations(regions.size()), trialCG(regions.size()), trialRounds(regions.size());
        std::vector<double> trialMs(regions.size());
        bool iterate = false;
        for (const auto& f : faces) iterate |= f.relaxation < 1000./1001.;
        for (auto& R : regions) {
            if (std::none_of(faces.begin(),faces.end(),[&](const Interface& f){return f.hard==&R || f.soft==&R;})) continue;
            order.push_back(&R);
            R.atRest = R.restHeld = R.restAdopt = R.rowsReplaced = false;
            const auto i = &R-regions.data();
            if (params.failureRevision >= 2) checkpoints[i] = std::make_unique<Checkpoint>(R,true);
            ext[i] = R.contacts.size();
            if (norm(gravity) && bears(R) && std::any_of(R.nodeWeightKg.begin(), R.nodeWeightKg.end(),
                    [](double m){ return m != 0.; })) anatomy_rows(R,grid,dt);
            base[i] = R.contacts.size();
        }
        std::stable_sort(order.begin(),order.end(),[&](Region* a,Region* b){
            return anatomy_stiffness(*a) > anatomy_stiffness(*b);
        });
        bool ok = true;
        int rounds = 0;
        const auto solve = [&](Region& R, bool trial) {
            std::vector<PointLoad> reactions;
            for (auto& f : faces) {
                if (f.hard == &R && f.force > 0.) reactions.push_back({0,f.first,f.normal*(-f.force)});
                if (f.soft == &R) {
                    f.row = R.contacts.size();
                    R.contacts.push_back({f.second,f.normal,-f.advance,f.k,f.force > 0.});
                }
            }
            std::vector<double> x;
            step(R,dt,params,gravity,false,0.,trial ? &x : nullptr,&reactions);
            ok &= R.report.converged;
            if (trial) R.u.swap(x);
            for (auto& f : faces) {
                if (trial && f.hard==&R) f.advance = physics::dot(f.normal,displacement(R,embed(R,f.first)));
                if (!trial && f.soft==&R) f.force = R.report.contactForces[f.row];
            }
            if (trial) {
                R.u.swap(x);
                trialRotations[&R-regions.data()] += R.report.rotationIterations;
                trialCG[&R-regions.data()] += R.report.totalIterations;
                trialRounds[&R-regions.data()] += R.report.rounds;
                trialMs[&R-regions.data()] += R.report.stepMs;
            }
            R.contacts.resize(base[&R-regions.data()]);
        };
        for (;;) {
            ++rounds;
            for (auto* R : order)
                if (iterate || std::any_of(faces.begin(),faces.end(),[&](const Interface& f){return f.hard==R;}))
                    solve(*R,true);
            if (!iterate) break;
            double residual = 0., scale = 0.;
            for (auto& f : faces) {
                const double force = f.soft->report.contactForces[f.row];
                residual = std::max(residual,std::fabs(force-f.force));
                scale = std::max(scale,force);
                f.force += f.relaxation*(force-f.force);
            }
            if (residual <= 1e-10 + 1e-3*scale) break;
            if (!ok || rounds == 12) { ok = false; break; }
        }
        for (auto it=order.rbegin(); it!=order.rend(); ++it) solve(**it,false);
        for (auto* R : order) {
            finish_anatomy(*R,ext[R-regions.data()]);
            R->report.loads.resize(R->loads.size());
            R->report.layerIterations = rounds;
            R->report.rotationIterations += trialRotations[R-regions.data()];
            R->report.trialIterations = trialCG[R-regions.data()];
            R->report.trialRounds = trialRounds[R-regions.data()];
            R->report.stepMs += trialMs[R-regions.data()];
            if (!ok && R->report.converged) { ++R->unconverged; R->report.converged = false; }
        }
        if (params.failureRevision >= 2 && !ok) {
            for (auto* R : order) {
                checkpoints[R-regions.data()]->undo(*R,true);
                fallback(*R,dt,params.failureRevision >= 4);
            }
            return;
        }
        for (const auto& f : faces) {
            const double hard = physics::dot(f.normal,displacement(*f.hard,embed(*f.hard,f.first)));
            const double soft = physics::dot(f.normal,displacement(*f.soft,embed(*f.soft,f.second)));
            for (auto* R : {f.hard,f.soft}) {
                auto& r = R->report;
                ++r.layerRows;
                r.layerForceN += f.force;
                r.layerResidualMm = std::max(r.layerResidualMm,std::fabs(hard-f.advance));
                r.layerPenetrationMm = std::max(r.layerPenetrationMm,hard-soft);
            }
        }
    }

    // Sweep exposed sub-cell face centres in voxel coordinates. A grid traversal
    // visits even a one-sample sheet crossed in less than a tick. The same sweep
    // checks the actual solution before any velocity, memory or dose is committed.
    bool free_rows(Region& R, const MaterialGrid& grid, double dt, Vec3 g,
                   const std::vector<double>* candidate = nullptr) const {
        const auto sh = scene->shape();
        const double skin = .1; // mm, maximum permitted overlap
        bool valid = true;
        const auto assembled = R.contacts.size();
        const auto k = anatomy_stiffness(R);
        const auto origin = scene->to_ras({});
        const Vec3 basis[3] = {scene->to_ras({1.,0.,0.})-origin,scene->to_ras({0.,1.,0.})-origin,
                               scene->to_ras({0.,0.,1.})-origin};
        const auto sample = [&](const std::array<int,3>& q) -> std::int64_t {
            for (int i=0; i<3; ++i) if (q[i]<0 || q[i]>=4*sh[i]) return -1;
            const auto cell = cell_of(q[0]/4,q[1]/4,q[2]/4);
            if (!scene->labels()[cell] || grid.owner(cell)) return -1;
            const auto sub = 16*(q[0]%4)+4*(q[1]%4)+q[2]%4;
            return (grid.mask(cell)>>sub)&1 ? cell : -1;
        };
        for (const auto& [gid,key] : R.mobile) {
            const auto range = by_gid(R.pieces,gid);
            auto p = range.first;
            while (p != range.second && p->anchor != key) ++p;
            if (p == range.second) continue;
            const int source = p-R.pieces.begin();
            const auto e = eijk(R,gid);
            const auto comp = R.component[p->nodes[0]];
            const auto a = (1000.*p->weightKg/p->massKg)*g;
            for (int s=0; s<R.m*R.m*R.m; ++s) {
                if (!bit(p->bits,s)) continue;
                const std::array<int,3> q{int(e[0]*R.m)+s/R.m/R.m,int(e[1]*R.m)+(s/R.m)%R.m,int(e[2]*R.m)+s%R.m};
                for (int axis=0; axis<3; ++axis) for (int sign : {-1,1}) {
                    auto near = q;
                    near[axis] += sign;
                    const auto adjacent = sample(near);
                    if (adjacent >= 0 && R.slot[grid.label(adjacent)] >= 0) continue;
                    const auto rest = scene->to_ras({(q[0]+.5)/4-.5,(q[1]+.5)/4-.5,(q[2]+.5)/4-.5}) +
                                      (sign*.125)*basis[axis];
                    const auto emb = witness(R,rest,source);
                    const auto u = field_at(R,emb,R.u);
                    const auto move = candidate ? field_at(R,emb,*candidate)-u : dt*(field_at(R,emb,R.v)+dt*a);
                    const auto out = (sign*(physics::dot(R.normal[axis],basis[axis]) < 0 ? -1. : 1.))*R.normal[axis];
                    // Back up by the skin so a compressed surface still finds its supporting plane.
                    const auto x = scene->to_voxel(rest+u-(skin+1e-7)*out);
                    const auto y = scene->to_voxel(rest+u+move);
                    const double start[3] = {4*x.x+2,4*x.y+2,4*x.z+2};
                    const double d[3] = {4*(y.x-x.x),4*(y.y-x.y),4*(y.z-x.z)};
                    std::array<int,3> at{};
                    double next[3], stride[3];
                    double enter = 0., leave = 1.;
                    for (int i=0; i<3; ++i) {
                        if (d[i]==0.) {
                            if (start[i]<0. || start[i]>=4*sh[i]) leave=-1.;
                            continue;
                        }
                        const double t0 = -start[i]/d[i], t1 = (4*sh[i]-start[i])/d[i];
                        enter = std::max(enter,std::min(t0,t1));
                        leave = std::min(leave,std::max(t0,t1));
                    }
                    if (enter>leave) continue;
                    for (int i=0; i<3; ++i) {
                        at[i] = int(std::floor(start[i]+enter*d[i]));
                        stride[i] = d[i]==0. ? 1e100 : 1./std::abs(d[i]);
                        next[i] = d[i]==0. ? 1e100 : (at[i]+(d[i]>0.)-start[i])/d[i];
                    }
                    for (;;) {
                        const int j = int(std::min_element(next,next+3)-next);
                        const double t = next[j];
                        if (t>leave+1e-9) break;
                        next[j] += stride[j];
                        at[j] += d[j]>0. ? 1 : -1;
                        const auto cell = sample(at);
                        if (cell<0) continue;
                        const Vec3 hit = scene->to_ras({x.x+t*d[0]/4,x.y+t*d[1]/4,x.z+t*d[2]/4});
                        const auto n = ((physics::dot(R.normal[j],basis[j])*d[j]>0.) ? -1. : 1.)*R.normal[j];
                        int other = -1;
                        if (R.slot[grid.label(cell)]>=0) {
                            const auto z = embed(R,grid.sample_centre(cell,(at[0]%4)*16+(at[1]%4)*4+at[2]%4));
                            other = z.piece;
                            if (other>=0 && R.component[R.pieces[other].nodes[0]]==comp) continue;
                        }
                        // One witness per exposed face. A side face does not
                        // contribute a duplicate row on a planar floor.
                        if (physics::dot(out,n)>-1e-6) break;
                        ContactRow row{rest,n,physics::dot(rest-hit,n),k,true};
                        row.source = source;
                        row.otherRest = hit;
                        row.opposite = other;
                        if (candidate) {
                            const auto gap = row.gap+physics::dot(n,u+move)-opposite(R,row,*candidate);
                            if (gap < -skin) {
                                valid = false;
                                // A hand or elastic recoil can drive the piece into a
                                // plane outside the ballistic prediction. Add its row
                                // and solve again, never double an existing penalty.
                                const auto same = [&](const ContactRow& r) {
                                    return r.source == source && r.opposite == other &&
                                        !any_nonzero(r.rest-rest) && !any_nonzero(r.normal-n) &&
                                        std::fabs(r.gap-row.gap)<1e-9;
                                };
                                if (std::none_of(R.contacts.begin(),R.contacts.begin()+assembled,same))
                                    R.contacts.push_back(row);
                            }
                        } else R.contacts.push_back(row);
                        break;
                    }
                }
            }
        }
        return valid;
    }

    static void sheet_reference(Region& R, unsigned revision) {
        const bool enable = revision == 2 && (R.in->name == "dura" || R.in->name == "scalp");
        if (enable == R.sheet) return;
        if (enable && (!R.ratios.empty() || R.in->ogden())) invalid("sheet 2 requires elastic dura and scalp");
        R.sheet = enable;
        R.ref = hex8::make_reference(R.ref.edges);
        if (enable) hex8::incompatible_modes(R.ref, R.in->poissonRatio);
        R.solverTopo = false;
        R.pending.prepared = {};
        R.pairs.clear();
        R.trialPairs.clear();
        R.atRest = R.restHeld = R.restAdopt = false;
    }

    void anatomy_rows(Region& R, const MaterialGrid& grid, double dt) {
        const double start = now_ms();
        R.anatomyRows = R.anatomyActive = 0;
        R.anatomyPenetrationMm = R.anatomyForceN = 0.;
        const auto& sh = scene->shape();
        const auto& labels = scene->labels();
        const auto sp = scene->spacing();
        const double s = std::min({sp.x, sp.y, sp.z}) / GRID_N;
        auto moving = moving_targets(R);
        const double k = anatomy_stiffness(R);
        const auto other = [&](std::int64_t cell) {
            const auto label = labels[static_cast<std::size_t>(cell)];
            return label && R.slot[label] < 0 && R.sliding[label] != 2 && !grid.owner(cell) && grid.mask(cell) != 0;
        };
        const auto around = [&](const std::array<std::int64_t, 3>& c, std::int64_t r, auto&& visit) {
            for (std::int64_t di = -r; di <= r; ++di)
                for (std::int64_t dj = -r; dj <= r; ++dj)
                    for (std::int64_t dk = -r; dk <= r; ++dk) {
                        const std::int64_t i = c[0] + di, j = c[1] + dj, kk = c[2] + dk;
                        if (i < 0 || j < 0 || kk < 0 || i >= sh[0] || j >= sh[1] || kk >= sh[2]) continue;
                        visit(cell_of(i, j, kk));
                    }
        };
        std::vector<ContactRow> rows;
        R.trialPairs.clear();
        for (const auto& piece : R.pieces) {
            if (R.free_piece(piece)) continue;
            const auto e = eijk(R, piece.gid);
            for (int ci = 0; ci < R.s; ++ci)
                for (int cj = 0; cj < R.s; ++cj)
                    for (int ck = 0; ck < R.s; ++ck) {
                        const std::array<std::int64_t, 3> c{e[0] * R.s + ci, e[1] * R.s + cj, e[2] * R.s + ck};
                        if (c[0] >= sh[0] || c[1] >= sh[1] || c[2] >= sh[2]) continue;
                        const auto cell = cell_of(c[0], c[1], c[2]);
                        bool near = false;
                        around(c, 1, [&](std::int64_t n) { near = near || other(n); });
                        bool coupledCell = false;
                        if (!R.paired && !R.coupleLabel.empty())
                            for (int axis = 0; axis < 3 && !coupledCell; ++axis)
                                for (int d : {-1, 1}) {
                                    auto q = c;
                                    q[axis] += d;
                                    if (q[axis] < 0 || q[axis] >= sh[axis]) continue;
                                    coupledCell = coupledCell || couple_eligible(R, grid, cell, cell_of(q[0], q[1], q[2]));
                                }
                        // A moved piece may have left its rest neighbourhood: test where it is now as well.
                        for (int corner = 0; corner < 8; ++corner) {
                            const int a = (corner & 4) ? 3 : 0, b = (corner & 2) ? 3 : 0, cc = (corner & 1) ? 3 : 0;
                            const int x = ci * 4 + a, y = cj * 4 + b, z = ck * 4 + cc;
                            if (!bit(piece.bits, local(R, x, y, z))) continue;
                            const int sub = (a * 4 + b) * 4 + cc;
                            AnatomySample sample;
                            sample.X = grid.sample_centre(cell, sub);
                            sample.emb = embed(R, sample.X);
                            if (sample.emb.piece < 0) continue;
                            const Vec3 u = displacement(R, sample.emb);
                            if (!near && !moving.partner && norm(u) < s) continue;
                            // The reach: the margin plus this tick's predicted travel (no tunnelling through thin
                            // material in one tick).
                            const double travel = norm(velocity(R, sample.emb)) * dt;
                            ContactRow row;
                            const auto source = GRID_SAMPLES*cell+sub;
                            Region::Face face{};
                            if (anatomy_row(R, grid, sample, travel, k, row, source, face, moving, coupledCell)) {
                                rows.push_back(row);
                                if (R.sheet) R.trialPairs.emplace_back(source,face);
                            }
                        }
                    }
        }
        R.anatomyRows = static_cast<std::int32_t>(rows.size());
        R.contacts.insert(R.contacts.end(), rows.begin(), rows.end());
        R.anatomyMs = now_ms() - start;
    }

    // Split a rejected trial in physical time. Each accepted interval has
    // its own inertia, unilateral set and memory update. Exhaustion is a failed solve.
    void advance_free(Region& R, const MaterialGrid& grid, double dt, Vec3 gravity,
                      const SoftParameters& params, int level = 0) {
        const auto external = R.contacts.size();
        if (bears(R)) anatomy_rows(R,grid,dt);
        else {
            R.anatomyRows = R.anatomyActive = 0;
            R.anatomyPenetrationMm = R.anatomyForceN = 0.;
        }
        free_rows(R,grid,dt,gravity);
        int extraRounds = 0, extraIterations = 0;
        for (;;) {
            const auto count = R.contacts.size();
            R.anatomyRows = int(count-external);
            step(R,dt,params,gravity,false,0.,nullptr,nullptr,false,&grid);
            if (R.contacts.size() == count) break;
            extraRounds += R.report.rounds;
            extraIterations += R.report.totalIterations;
        }
        R.report.rounds += extraRounds;
        R.report.totalIterations += extraIterations;
        if (R.report.converged) {
            finish_anatomy(R,external);
            return;
        }
        R.trialPairs.clear();
        R.contacts.resize(external);
        ++R.unconverged;
        if (level==6) {
            R.report.contactForces.assign(external,0.);
            return;
        }
        const auto attempts = R.report.rounds;
        const auto work = R.report.totalIterations;
        advance_free(R,grid,dt*.5,gravity,params,level+1);
        if (!R.report.converged) return;
        const auto first = R.report;
        advance_free(R,grid,dt*.5,gravity,params,level+1);
        R.report.anatomyForceN = .5*(R.report.anatomyForceN+first.anatomyForceN);
        R.report.anatomyPenetrationMm = std::max(R.report.anatomyPenetrationMm,first.anatomyPenetrationMm);
        R.report.rounds += attempts+first.rounds;
        R.report.totalIterations += work+first.totalIterations;
    }

    // After the solve: report the anatomy rows (count, active, deepest penetration at the solved displacement, total
    // force) and drop them (they are rebuilt from the state every tick).
    void finish_anatomy(Region& R, std::size_t external) {
        auto& rep = R.report;
        if (R.sheet && rep.converged) {
            R.pairs.clear();
            for (std::size_t i = 0; i < R.trialPairs.size(); ++i) {
                auto& [key,face] = R.trialPairs[i];
                face.active = R.contacts.at(external+i).active;
                R.pairs.emplace(key,face);
            }
        }
        R.trialPairs.clear();
        for (std::size_t c = external; c < R.contacts.size(); ++c) {
            const auto& row = R.contacts[c];
            const auto e = witness(R,row.rest,row.source);
            const double clearance = row.gap + physics::dot(row.normal, displacement(R, e)) - opposite(R,row,R.u);
            R.anatomyPenetrationMm = std::max(R.anatomyPenetrationMm, -clearance);
            if (c < rep.contactForces.size()) {
                R.anatomyForceN += rep.contactForces[c];
                R.anatomyActive += rep.contactForces[c] > 0.;
            }
        }
        R.contacts.resize(external);
        if (rep.contactForces.size() > external) rep.contactForces.resize(external);
        rep.anatomyRows = R.anatomyRows;
        rep.anatomyActive = R.anatomyActive;
        rep.anatomyPenetrationMm = R.anatomyPenetrationMm;
        rep.anatomyForceN = R.anatomyForceN;
        rep.anatomyMs = R.anatomyMs;
    }

    // Peaks and the strain-seconds dose per cell (the revision 4 ledger), from the final linearization.
    void exposure(Region& R, double dt, bool materialFailure) {
        embeddings(R);
        const std::size_t P = R.pieces.size();
        std::vector<double> measure(P, 0.);
        std::vector<std::array<double, 3>> peaks(P, {0., 0., 0.});
        pool->run((P + PIECE_CHUNK - 1) / PIECE_CHUNK, [&](std::size_t t) {
            double ul[24];
            for (std::size_t p = t * PIECE_CHUNK; p < std::min(P, (t + 1) * PIECE_CHUNK); ++p) {
                gather(R, R.pieces[p], R.u, ul);
                bool moved = false;
                for (double value : ul) moved |= value != 0.;
                if (!moved) continue;
                const auto e = hex8::strain(R.ref, materialFailure && R.report.converged ? R.solvedRot[p] : R.rot[p], ul);
                double lam[3];
                hex8::sym_eigen(e, lam);
                peaks[p] = {lam[2], std::max(-lam[0], 0.), (lam[2] - lam[0]) / 2.};
                measure[p] = std::max(peaks[p][1], peaks[p][2]);
            }
        });
        for (std::size_t p = 0; p < P; ++p) {
            const auto& pk = peaks[p];
            if (materialFailure && R.report.converged && R.in->tensileTearStrain > 0. && pk[0] > R.in->tensileTearStrain)
                R.overstretched.push_back(p);
            R.exposure.peakTensile = std::max(R.exposure.peakTensile, pk[0]);
            R.exposure.peakCompressive = std::max(R.exposure.peakCompressive, pk[1]);
            R.exposure.peakShear = std::max(R.exposure.peakShear, pk[2]);
        }
        const double threshold = R.in->contusionStrain;
        for (std::size_t i = 0; i < R.defCell.size(); ++i) {
            const auto slot = R.defEmb[i].piece;
            if (slot < 0) continue;
            const double value = measure[R.pieceIndex[slot]];
            if (!(value > threshold)) continue;
            auto& dose = R.exposure.doseStrainSeconds[R.defCell[i]];
            dose += dt * (value - threshold);
            if (dose >= R.in->contusionDoseStrainSeconds &&
                !std::binary_search(R.exposure.contused.begin(), R.exposure.contused.end(), R.defCell[i]))
                R.exposure.contused.insert(std::upper_bound(R.exposure.contused.begin(), R.exposure.contused.end(), R.defCell[i]),
                                           R.defCell[i]);
        }
    }
};

// ===================================================================================================== scene inputs

void check_soft_input(const SoftSceneInput& soft, const std::vector<std::uint16_t>& labels,
                      const std::vector<std::uint16_t>& declared) {
    (void)labels;
    if (soft.contactRevision != 1 && soft.contactRevision != 4) invalid("contact revision");
    if (soft.solverRevision < 1 || soft.solverRevision > 4) invalid("solver revision");
    if (soft.couplingRevision && (*soft.couplingRevision < 1 || *soft.couplingRevision > 3)) invalid("coupling revision");
    for (const auto k : {soft.couplingNormalNPerMm3, soft.couplingTangentialNPerMm3})
        if (k && (soft.couplingRevision.value_or(1) == 1 || !(*k > 0.) || !std::isfinite(*k))) invalid("coupling stiffness");
    if (soft.failureRevision > 5) invalid("failure revision");
    if (soft.solverRevision != 1 && std::any_of(soft.regions.begin(), soft.regions.end(), [](const auto& g) { return g.ogden(); }))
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
        for (double v : {g.robinCoefficient, g.slidingPenaltyRatio, g.tiedPenaltyRatio, g.contusionStrain, g.contusionDoseStrainSeconds, g.tensileTearStrain,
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
    const auto mark = w.begin("soft", nonlinear ? 3 : (layered ? 2 : 1));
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

Soft::Soft(std::shared_ptr<const Scene> scene) : scene_(std::move(scene)), impl_(std::make_unique<Impl>()) {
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
        impl_->immediate = names.find(",soft-immediate-region,") != std::string::npos;
        impl_->powerBounds = names.find(",soft-power-bounds,") != std::string::npos;
        impl_->fullRounds = names.find(",soft-contact-rounds,") != std::string::npos;
        impl_->anatomyRings = names.find(",soft-anatomy-rings,") != std::string::npos;
        impl_->fullRebuild = names.find(",soft-full-rebuild,") != std::string::npos;
        impl_->serialCoarseProducts = names.find(",soft-serial-coarse-products,") != std::string::npos;
        impl_->separatePasses = names.find(",soft-cycle-passes,") != std::string::npos;
        impl_->scalarKernels = names.find(",soft-scalar-kernels,") != std::string::npos;
        impl_->singleGramSchmidt = names.find(",soft-single-gram-schmidt,") != std::string::npos;
        impl_->publicationMap = names.find(",soft-publication-map,") != std::string::npos;
        impl_->wakeRows = names.find(",soft-wake-rows,") != std::string::npos;
        impl_->rowsAct = names.find(",soft-unheld-rest,") == std::string::npos && !impl_->wakeRows;
        impl_->unrelaxedSettle = names.find(",soft-unrelaxed-settle,") != std::string::npos;
        impl_->auditResidual = names.find(",soft-audit-residual,") != std::string::npos;
        impl_->searchSinglePiece = names.find(",soft-search-single-piece,") != std::string::npos;
        impl_->exactRounds2 = names.find(",soft-solver2-exact-rounds,") != std::string::npos;
        impl_->doubleCycle2 = names.find(",soft-solver2-double-cycle,") != std::string::npos;
    }
    if (const char* law = std::getenv("RESECTIONLAB_NATIVE_FREE_SOFT")) {
        if (std::string(law) == "2") {
            if (input->solverRevision != 1 || input->contactRevision != 1 ||
                std::any_of(input->regions.begin(),input->regions.end(),[](const auto& r){ return r.ogden(); }))
                invalid("free soft 2 requires the linear default solver and contact");
            freeSoft_ = true;
        } else if (std::string(law) != "1" && *law) invalid("free soft revision");
    }
    params_.solverRevision = input->solverRevision;
    params_.contactRevision = input->contactRevision;
    // A new world's failure policy: the scene's declaration, then RESECTIONLAB_NATIVE_FAILURE (1, 2 or 3). Revision 1
    // writes the model archive unwrapped, so its archives load as revision 1 like those of earlier worlds.
    if (input->failureRevision) params_.failureRevision = input->failureRevision;
    if (const char* policy = std::getenv("RESECTIONLAB_NATIVE_FAILURE"); policy && *policy) {
        const std::string value(policy);
        if (value != "1" && value != "2" && value != "3" && value != "4" && value != "5") invalid("failure revision");
        params_.failureRevision = static_cast<std::uint32_t>(value[0] - '0');
    }
    if (const char* delay = std::getenv("RESECTIONLAB_SOFT_PREPARE_DELAY_MS"))
        impl_->delayMs = std::clamp(std::atoi(delay), 0, 10000);
    const auto& affine = scene_->affine();
    for (const auto& g : input->regions) {
        Impl::Region R;
        nonlinear_ |= g.ogden();
        R.in = &g;
        R.s = g.cellsPerElement;
        R.m = 4 * R.s;
        R.words = std::max(1, R.m * R.m * R.m / 64);
        for (int a = 0; a < 3; ++a) {
            R.E[static_cast<std::size_t>(a)] = (scene_->shape()[static_cast<std::size_t>(a)] + R.s - 1) / R.s;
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
            for (const auto& entry : scene_->label_table())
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
                if (ok) R.pialByElement.emplace_back(Impl::gid_of(R, e[0], e[1], e[2]), static_cast<std::int32_t>(v));
            }
        }
        std::sort(R.pialByElement.begin(), R.pialByElement.end());
        impl_->regions.push_back(std::move(R));
    }
    if (const char* law = std::getenv("RESECTIONLAB_NATIVE_SHEET")) {
        if (std::string(law) == "2") {
            auto params = params_;
            params.sheetRevision = 2;
            set_parameters(params);
        } else if (*law && std::string(law) != "1") invalid("sheet revision");
    }
    auto revision = input->couplingRevision.value_or(1);
    if (const char* law = std::getenv("RESECTIONLAB_NATIVE_COUPLING"); law && *law) {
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
    if (p.solverRevision < 1 || p.solverRevision > 4 || (nonlinear_ && p.solverRevision != 1)) invalid("solver revision");
    if (!(p.tolerance > 0.) || !std::isfinite(p.tolerance)) invalid("tolerance");
    if (p.maxIterations < 1 || p.contactRounds < 1 || p.maxElements < 1) invalid("iteration limits");
    if (p.workers < 1 || p.workers > 64) invalid("workers (1 to 64)");
    if (p.failureRevision != 5 && p.failureRevision != 4 && p.failureRevision != 3 && p.failureRevision != 2 &&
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
    if (!(p.couplingNormalNPerMm3 > 0.) || !(p.couplingTangentialNPerMm3 > 0.) || !std::isfinite(p.couplingNormalNPerMm3) ||
        !std::isfinite(p.couplingTangentialNPerMm3))
        invalid("coupling stiffness");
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
    if (params_.maxElements != p.maxElements)
        for (auto& R : impl_->regions) R.pending = {};
    if (p.solverRevision != params_.solverRevision)
        for (auto& R : impl_->regions) R.schedule = {};
    params_ = p;
    impl_->maxElements = p.maxElements;
    impl_->pool->set_workers(p.workers);
    impl_->pool->set_permuted(p.permuteTasks);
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
            impl_->finish(R, grid);
            R.added = added;
            R.removed = dirty.size() - added;
        }
        R.fringeMs += now_ms() - start;
    }
}

bool Soft::follow(const MaterialGrid& grid, Vec3 centre, Vec3 half, const std::vector<Capsule>& tools, bool moving,
                  const std::vector<Capsule>& ahead, bool placed, bool swept) {
    impl_->maxElements = params_.maxElements;
    bool changed = false;
    for (auto& R : impl_->regions) {
        if (!moving && R.declared && !R.automatic) continue;
        const double start = now_ms();
        // Placement or exchange can jump arbitrarily far and has no previous moving cover.
        if (placed || swept) R.pending = {};
        const bool initial = !R.automatic || placed;
        if (!initial && R.elements <= params_.maxElements && impl_->sync_region(R, grid)) R.pendingTopologyChange = true;
        if (!R.pending.due) {
            const auto oldCentre = R.centre, oldHalf = R.half;
            R.declared = R.automatic = true;
            R.centre = centre;
            R.half = half;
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
                impl_->cover(R, grid, tools, ahead, old);
                R.include_pins();
                key.known = old == R.candidates;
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
                R.atRest = false;   // the far-field springs changed: a new equilibrium
            }
        }
        if (impl_->sync_region(R, grid)) R.pendingTopologyChange = true;
        R.fringeMs += now_ms() - start;
    }
    return changed;
}

void Soft::clear_active(int region) {
    auto& R = region_at(impl_->regions, region);
    R.pending = {};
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

void Soft::set_contacts(int region, const std::vector<ContactRow>& rows) {
    auto& R = region_at(impl_->regions, region);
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
        bool changed = impl_->sync_region(R, *grid) || R.pendingTopologyChange;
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
        if (R.pieces.empty()) {
            R.settleDue = true;
            R.pairs.clear();
        }
        else if (!R.paired && R.settleDue) {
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
        return std::make_pair(changed, settled);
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
    for (auto& R : impl_->regions) {
        const auto [changed, settled] = (paired || coupled) ? flags[&R-impl_->regions.data()] : prepare(R);
        const bool solved = (committedPair && R.paired) || std::any_of(faces.begin(), faces.end(), [&](const auto& f) {
            return f.hard == &R || f.soft == &R;
        });
        // S5: a region resting under acting rows stays at rest while exactly those rows come back (a still tool on a
        // resting field): the step from the rest state under the same constraints returns it, as under its weight.
        const bool unloaded = R.loads.empty() && R.holds.empty() && R.dirichlet.empty();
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
        const bool quiet = unloaded && !coupleWake && (R.atRest && R.restHeld ? !R.rowsReplaced : impl_->rows_quiet(R));
        R.rowsReplaced = false;
        if (solved) {
            // The coupled sweep already committed this region.
        } else if (R.atRest && (settled || !changed) && quiet) {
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
            R.atRest = false;
            R.restHeld = R.restAdopt = false;
            const auto external = R.contacts.size();
            const bool weighty = (g.x != 0. || g.y != 0. || g.z != 0.) &&
                                 std::any_of(R.nodeWeightKg.begin(), R.nodeWeightKg.end(), [](double w) { return w != 0.; });
            if (!R.mobile.empty()) {
                R.friction = world.find<Attach>()->parameters().friction;
                const double begin = now_ms();
                std::unique_ptr<Impl::Checkpoint> starting;
                if (params_.failureRevision >= 2) starting = std::make_unique<Impl::Checkpoint>(R,true);
                impl_->advance_free(R,*grid,dt,g,params_);
                if (starting && !R.report.converged) starting->undo(R,true);
                R.report.stepMs = now_ms()-begin;
            } else {
                if (weighty && impl_->bears(R)) impl_->anatomy_rows(R, *grid, dt);
                const auto prior = priorRows[&R-impl_->regions.data()];
                const bool guarded = rigid && rigid->guarded() && prior < external;
                std::vector<ContactRow> original;
                if (guarded) original.assign(R.contacts.begin(),R.contacts.begin()+prior);
                impl_->step(R,dt,params_,g,false,0.,nullptr,nullptr,guarded);
                if (guarded && !R.report.converged) {
                    rigid->reject_impact();
                    R.contacts = std::move(original);
                    if (weighty && impl_->bears(R)) impl_->anatomy_rows(R,*grid,dt);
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
                if (!impl_->wakeRows && travel <= Impl::FLICKER_MM && R.history.size() >= 3 && R.history[0].size() == R.history[2].size()) {
                    double back = 0.;
                    for (std::size_t i = 0; i < R.history[0].size(); ++i)
                        back = std::max(back, std::fabs(R.history[0][i] - R.history[2][i]));
                    cycle = back <= 1e-9;
                }
                if (travel <= Impl::REST_MM || cycle) {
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
        R.pendingTopologyChange = false;
    }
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

void Soft::release_ties(int region, const OrientedBox& box) {
    auto& R = region_at(impl_->regions, region);
    const auto& sh = scene_->shape();
    const auto& labels = scene_->labels();
    const auto inside = [&](Vec3 p) {
        const Vec3 d = p - box.centre;
        const double h[3] = {box.half.x, box.half.y, box.half.z};
        for (int a = 0; a < 3; ++a)
            if (std::fabs(physics::dot(d, box.axes[static_cast<std::size_t>(a)])) > h[a]) return false;
        return true;
    };
    const auto lo = scene_->to_voxel(box.centre);
    const double reach = norm(box.half) / std::min({scene_->spacing().x, scene_->spacing().y, scene_->spacing().z}) + 1.;
    bool changed = false;
    for (std::int64_t i = std::max<std::int64_t>(0, std::int64_t(std::floor(lo.x - reach))); i <= std::min<std::int64_t>(sh[0] - 1, std::int64_t(std::ceil(lo.x + reach))); ++i)
        for (std::int64_t j = std::max<std::int64_t>(0, std::int64_t(std::floor(lo.y - reach))); j <= std::min<std::int64_t>(sh[1] - 1, std::int64_t(std::ceil(lo.y + reach))); ++j)
            for (std::int64_t k = std::max<std::int64_t>(0, std::int64_t(std::floor(lo.z - reach))); k <= std::min<std::int64_t>(sh[2] - 1, std::int64_t(std::ceil(lo.z + reach))); ++k) {
                const auto cell = (i * sh[1] + j) * sh[2] + k;
                if (R.slot[labels[static_cast<std::size_t>(cell)]] < 0) continue;
                if (!inside(scene_->to_ras(Vec3{double(i), double(j), double(k)}))) continue;
                changed |= R.releasedTies.insert(cell).second;
            }
    if (!changed) return;
    R.atRest = false;
    R.fullCheck = true;
    R.topoValid = false;   // supports are derived
}

bool Soft::tie_released(int region, std::int64_t cell) const {
    return region_at(impl_->regions, region).releasedTies.count(cell) != 0;
}

void Soft::set_submerged(int region, bool submerged) {
    auto& R = region_at(impl_->regions, region);
    if (submerged && !(R.in->immersionDensityKgPerM3 > 0.)) invalid("region " + R.in->name + " declares no immersion fluid");
    if (R.submerged == submerged && (!submerged || R.immersed == 1.)) return;
    R.submerged = submerged;
    R.immersed = 1.;
    R.atRest = false;
    R.restHeld = false;
    for (auto& p : R.pieces) impl_->mass(R, p);
    R.topoValid = false;   // node weights are derived
}

bool Soft::submerged(int region) const { return region_at(impl_->regions, region).submerged; }

void Soft::set_submerged_fraction(int region, double fraction) {
    auto& R = region_at(impl_->regions, region);
    if (!std::isfinite(fraction)) invalid("immersed fraction");
    fraction = std::clamp(fraction, 0., 1.);
    if (fraction > 0. && !(R.in->immersionDensityKgPerM3 > 0.)) invalid("region " + R.in->name + " declares no immersion fluid");
    if (R.submerged == (fraction > 0.) && (!R.submerged || R.immersed == fraction)) return;
    R.immersed = fraction > 0. ? fraction : 1.;
    R.submerged = fraction > 0.;
    R.atRest = false;      // the dynamic step carries the changed body force (no settle jump)
    R.restHeld = false;
    for (auto& p : R.pieces) impl_->mass(R, p);
    R.topoValid = false;   // node weights are derived
}

double Soft::submerged_fraction(int region) const {
    const auto& R = region_at(impl_->regions, region);
    return R.submerged ? R.immersed : 0.;
}

void Soft::restored(World&) {
    for (auto& R : impl_->regions) {
        R.coverKey = {};
        R.emptyCache.clear();
        R.fullCheck = true;
        R.embValid = false;
        R.pubPialKeys.clear();
        R.pubPialRows.clear();
        R.pubDefKeys.clear();
        R.pubDefRows.clear();
        R.report = RegionReport();
        R.trace = {};
        R.added = R.removed = R.dropped = 0;
        R.prepareMs = R.waitMs = R.fringeMs = 0.;
        R.installed = R.late = R.preparedGraph = false;
        if (!freeSoft_) R.pendingTopologyChange = false;
    }
}

// The point of application must move with the mesh during the solve.
Vec3 Soft::contact_position(int region, std::size_t index) const {
    const auto& R = region_at(impl_->regions, region);
    const auto x = R.contacts.at(index).rest;
    return x + impl_->displacement(R, impl_->embed(R, x));
}

// The connected Hex8 piece and the corner with greatest shape weight.
std::pair<int, int> Soft::contact_support(int region, Vec3 rest) const {
    const auto& R = region_at(impl_->regions, region);
    const auto e = impl_->embed(R, rest);
    if (e.piece < 0) return {-1, -1};
    return {e.piece, R.pieces[e.piece].nodes[std::max_element(e.w, e.w + 8) - e.w]};
}

// Inspect the retained material after cutting and detachment. A deformed Hex8 point is a
// convex combination of its corners, so the enclosing ball is a conservative broad phase.
// This audit runs only on explicit request, outside the tick and the replay timings.
double Soft::tool_penetration(const World& world) const {
    const auto& grid = *world.find<MaterialGrid>();
    const auto& contact = *world.find<Contact>();
    std::vector<ToolSolid> tools;
    const auto add = [&](const ToolShape& shape, const Pose& pose, double aperture) {
        auto solids = tool_solids(shape, pose, aperture);
        tools.insert(tools.end(), solids.begin(), solids.end());
    };
    for (int slot : {LEFT, RIGHT}) {
        const auto& h = world.hands().hand[slot];
        if (contact.hand(slot).tracking) {
            const auto& shape = world.tool_shape(slot);
            add(shape, contact.hand(slot).actual, h.aperture(shape));
        }
    }
    if (const auto* grasp = world.find<Grasp>())
        for (const auto& p : grasp->placed()) if (!p.attached)
            add(scene_->instrument(p.instrument)->shape, p.pose, p.aperture);
    double deepest = 0.;
    if (tools.empty()) return deepest;
    std::vector<const ToolSolid*> near;
    for (const auto& R : impl_->regions) for (const auto& piece : R.pieces) {
        Vec3 corners[8], centre;
        for (int i = 0; i < 8; ++i) {
            const auto n = piece.nodes[i];
            corners[i] = R.nodeRest[n] + Vec3{R.u[3*n], R.u[3*n+1], R.u[3*n+2]};
            centre = centre + .125 * corners[i];
        }
        double radius = 0.;
        for (auto x : corners) radius = std::max(radius, norm(x - centre));
        near.clear();
        for (const auto& tool : tools)
            if (clearance(tool, centre, nullptr) < radius - deepest) near.push_back(&tool);
        if (near.empty()) continue;
        const auto e = impl_->eijk(R, piece.gid);
        for (int i = 0; i < R.m*R.m*R.m; ++i) {
            if (!Impl::bit(piece.bits, i)) continue;
            const int x = i/(R.m*R.m), y = i/R.m%R.m, z = i%R.m;
            const auto cell = impl_->sample_cell(R, e, x, y, z);
            const int sub = (x%4)*16 + (y%4)*4 + z%4;
            if (grid.owner(cell) || !(grid.mask(cell) >> sub & 1u)) continue;
            const double t[] = {(x+.5)/R.m, (y+.5)/R.m, (z+.5)/R.m};
            double w[8];
            hex8::corner_weights(t, w);
            Vec3 p;
            for (int a = 0; a < 8; ++a) p = p + w[a] * corners[a];
            for (const auto* tool : near) deepest = std::max(deepest, -clearance(*tool, p, nullptr));
        }
    }
    return deepest;
}

std::vector<Vec3> Soft::displacement_at(int region, const std::vector<Vec3>& rest) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<Vec3> out;
    out.reserve(rest.size());
    for (const auto& x : rest) out.push_back(impl_->displacement(R, impl_->embed(R, x)));
    return out;
}

std::vector<Vec3> Soft::velocity_at(int region, const std::vector<Vec3>& rest) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<Vec3> out;
    out.reserve(rest.size());
    for (const auto& x : rest) {
        const auto e = impl_->embed(R, x);
        Vec3 v;
        if (e.piece >= 0) {
            const auto& p = R.pieces[static_cast<std::size_t>(e.piece)];
            for (int c = 0; c < 8; ++c) {
                const auto n = static_cast<std::size_t>(p.nodes[static_cast<std::size_t>(c)]);
                v.x += e.w[c] * R.v[3 * n];
                v.y += e.w[c] * R.v[3 * n + 1];
                v.z += e.w[c] * R.v[3 * n + 2];
            }
        }
        out.push_back(v);
    }
    return out;
}

std::vector<Vec3> Soft::deformed(int region, const std::vector<Vec3>& rest) const {
    auto out = displacement_at(region, rest);
    for (std::size_t i = 0; i < out.size(); ++i) out[i] = rest[i] + out[i];
    return out;
}

void Soft::deform_into(int region, const Vec3* rest, Vec3* moved, std::size_t count) const {
    const auto& R = region_at(impl_->regions, region);
    for (std::size_t i = 0; i < count; ++i)
        moved[i] = rest[i] + impl_->displacement(R, impl_->embed(R, rest[i]));
}

std::vector<Vec3> Soft::rest_of(int region, const std::vector<Vec3>& world, std::vector<std::uint8_t>* ok, int iterations,
                                double tolerance) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<Vec3> out(world.size());
    if (ok) ok->assign(world.size(), 0);
    for (std::size_t i = 0; i < world.size(); ++i) {
        Vec3 x = world[i];
        bool good = false;
        for (int it = 0; it < iterations; ++it) {
            const auto e = impl_->embed(R, x);
            if (e.piece < 0) break;
            const Vec3 next = world[i] - impl_->displacement(R, e);
            const double step = norm(next - x);
            x = next;
            if (step <= tolerance) {
                good = true;
                break;
            }
        }
        out[i] = x;
        if (ok) (*ok)[i] = good;
    }
    return out;
}

bool Soft::contains_sample(int region, std::size_t piece, int x, int y, int z) const {
    const auto& R = region_at(impl_->regions, region);
    if (x < 0 || x >= R.m || y < 0 || y >= R.m || z < 0 || z >= R.m) return false;
    return Impl::bit(R.pieces.at(piece).bits, Impl::local(R, x, y, z));
}

std::vector<ElementStrain> Soft::strains(int region, const std::vector<std::int64_t>* only) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<ElementStrain> out;
    double ul[24];
    for (std::size_t p = 0; p < R.pieces.size(); ++p) {
        ElementStrain s;
        s.gid = R.pieces[p].gid;
        s.anchor = R.pieces[p].anchor;
        if (only && !std::binary_search(only->begin(), only->end(), s.gid)) {
            out.push_back(s);
            continue;
        }
        impl_->gather(R, R.pieces[p], R.u, ul);
        const auto rot = hex8::rotation(R.ref, ul);
        s.strain = hex8::strain(R.ref, rot, ul);
        double lam[3];
        hex8::sym_eigen(s.strain, lam);
        s.tensile = lam[2];
        s.compressive = std::max(-lam[0], 0.);
        s.shear = (lam[2] - lam[0]) / 2.;
        out.push_back(s);
    }
    return out;
}

std::vector<std::pair<std::int64_t, int>> Soft::tear_front(int region, const MaterialGrid& grid) const {
    const auto& R = region_at(impl_->regions, region);
    const auto& failed = R.overstretched;
    std::vector<std::pair<std::int64_t, int>> out;
    if (failed.empty() || !R.report.converged) return out;
    // In a uniformly strained strip every cross-section crosses the threshold simultaneously.
    // Nucleate at the largest principal strain in each connected zone (canonical tie break).
    // Only the one layer through that nucleus opens this tick. Adjacent parallel sections
    // must still be loaded after redistribution on the next tick. There is no count cap.
    std::vector<int> parent(R.pieces.size(), -1);
    std::vector<double> tensile(R.pieces.size());
    std::vector<Vec3> normal(R.pieces.size());
    for (auto p : failed) {
        parent[p] = static_cast<int>(p);
        double u[24], lam[3];
        impl_->gather(R, R.pieces[p], R.u, u);
        hex8::M3 axes;
        hex8::sym_eigen(hex8::strain(R.ref, R.solvedRot[p], u), lam, &axes);
        tensile[p] = lam[2];
        normal[p] = {axes[2], axes[5], axes[8]};
    }
    const auto root = [&](int p) {
        while (parent[p] != p) {
            parent[p] = parent[parent[p]];
            p = parent[p];
        }
        return p;
    };
    for (auto p : failed)
        for (const auto& link : R.pieces[p].links) {
            const int q = R.pieceIndex[link.second];
            if (parent[q] < 0) continue;
            int a = root(static_cast<int>(p)), b = root(q);
            if (tensile[a] < tensile[b] || (tensile[a] == tensile[b] && a > b)) std::swap(a, b);
            parent[b] = a;
        }
    const auto& sp = scene_->spacing();
    const double hs = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    for (auto p : failed) {
        const int peak = root(static_cast<int>(p));
        const auto seed = impl_->eijk(R, R.pieces[peak].gid);
        const auto& piece = R.pieces[p];
        const auto e = impl_->eijk(R, piece.gid);
        int axis = 0;
        for (int a = 1; a < 3; ++a)
            if (std::fabs(dot(normal[peak], R.normal[a])) > std::fabs(dot(normal[peak], R.normal[axis]))) axis = a;
        if (e[axis] != seed[axis]) continue;
        const auto centre = scene_->to_ras({e[0]*R.s + .5*(R.s-1), e[1]*R.s + .5*(R.s-1), e[2]*R.s + .5*(R.s-1)});
        for (int x = 0; x < R.m; ++x)
            for (int y = 0; y < R.m; ++y)
                for (int z = 0; z < R.m; ++z) {
                    if (!impl_->bit(piece.bits, impl_->local(R, x, y, z))) continue;
                    const auto cell = impl_->sample_cell(R, e, x, y, z);
                    const int sub = ((x % 4) * 4 + y % 4) * 4 + z % 4;
                    if (!(grid.mask(cell) >> sub & 1u) || grid.owner(cell)) continue;
                    const double distance = dot(grid.sample_centre(cell, sub) - centre, normal[p]);
                    if (std::fabs(distance) <= .5 * hs + 1e-9) out.emplace_back(cell, sub);
                }
    }
    return out;
}

void Soft::cells_near(int region, const std::vector<std::pair<Vec3, Vec3>>& segments, double reach,
                      std::vector<std::int64_t>& out) const {
    const auto& R = region_at(impl_->regions, region);
    if (!R.topoValid || R.u.size() != 3 * R.nodeRest.size()) return;
    const auto& sh = scene_->shape();
    const auto distance = [&](Vec3 p) {
        double best = std::numeric_limits<double>::infinity();
        for (const auto& [a, b] : segments) {
            const Vec3 d = b - a;
            const double dd = physics::dot(d, d);
            const double t = dd > 0. ? std::clamp(physics::dot(p - a, d) / dd, 0., 1.) : 0.;
            best = std::min(best, norm(p - a - d * t));
        }
        return best;
    };
    // The element's half diagonal (rest frame): its cells' centres lie within it of the element centre.
    const double half = .5 * norm(scene_->to_ras(Vec3{double(R.s), double(R.s), double(R.s)}) - scene_->to_ras(Vec3{}));
    std::size_t p = 0;
    while (p < R.pieces.size()) {
        const auto gid = R.pieces[p].gid;
        // Every deformed sample of the element moves by at most its largest nodal displacement (a convex combination).
        double moved = 0.;
        for (; p < R.pieces.size() && R.pieces[p].gid == gid; ++p)
            for (auto n : R.pieces[p].nodes) {
                const auto i = 3 * static_cast<std::size_t>(n);
                moved = std::max(moved, std::sqrt(R.u[i] * R.u[i] + R.u[i + 1] * R.u[i + 1] + R.u[i + 2] * R.u[i + 2]));
            }
        const auto e = Impl::eijk(R, gid);
        const Vec3 centre = scene_->to_ras({(e[0] + .5) * R.s - .5, (e[1] + .5) * R.s - .5, (e[2] + .5) * R.s - .5});
        if (distance(centre) > reach + moved + half) continue;
        for (std::int64_t i = e[0] * R.s; i < std::min(sh[0], (e[0] + 1) * R.s); ++i)
            for (std::int64_t j = e[1] * R.s; j < std::min(sh[1], (e[1] + 1) * R.s); ++j)
                for (std::int64_t k = e[2] * R.s; k < std::min(sh[2], (e[2] + 1) * R.s); ++k)
                    if (distance(scene_->to_ras(Vec3{double(i), double(j), double(k)})) <= reach + moved)
                        out.push_back((i * sh[1] + j) * sh[2] + k);
    }
}

void Soft::trace_contacts(bool enabled) {
    impl_->traceContacts = enabled;
    for (auto& r : impl_->regions) r.trace = {};
}

const ContactTrace& Soft::contact_trace(int region) const { return region_at(impl_->regions,region).trace; }

const RegionReport& Soft::report(int region) const { return region_at(impl_->regions, region).report; }
Pool& Soft::pool() const { return *impl_->pool; }
const std::vector<double>& Soft::field(int region) const { return region_at(impl_->regions, region).u; }
std::uint64_t Soft::fallback_ticks(int region) const { return region_at(impl_->regions,region).fallbackTicks; }
std::uint64_t Soft::rejected_settles(int region) const { return region_at(impl_->regions,region).rejectedSettles; }
const ExposureLedger& Soft::exposure(int region) const { return region_at(impl_->regions, region).exposure; }
std::uint64_t Soft::unconverged_ticks(int region) const { return region_at(impl_->regions, region).unconverged; }

void Soft::nodes(int region, std::vector<std::int64_t>* lattice, std::vector<Vec3>* rest, std::vector<Vec3>* u,
                 std::vector<Vec3>* v) const {
    const auto& R = region_at(impl_->regions, region);
    const std::size_t N = R.nodeLattice.size();
    if (lattice) *lattice = R.nodeLattice;
    if (rest) {
        rest->resize(N);
        for (std::size_t n = 0; n < N; ++n) (*rest)[n] = impl_->node_rest(R, R.nodeLattice[n]);
    }
    if (u) {
        u->resize(N);
        for (std::size_t n = 0; n < N; ++n) (*u)[n] = {R.u[3 * n], R.u[3 * n + 1], R.u[3 * n + 2]};
    }
    if (v) {
        v->resize(N);
        for (std::size_t n = 0; n < N; ++n) (*v)[n] = {R.v[3 * n], R.v[3 * n + 1], R.v[3 * n + 2]};
    }
}

std::vector<Soft::PieceView> Soft::pieces(int region) const {
    const auto& R = region_at(impl_->regions, region);
    std::vector<PieceView> out;
    for (const auto& p : R.pieces) {
        PieceView view;
        view.gid = p.gid;
        view.anchor = p.anchor;
        view.samples = static_cast<std::int32_t>(p.count);
        view.stiffness = p.stiffness;
        view.mu = p.mu;
        view.kappa = p.kappa;
        view.nodes = p.nodes;
        out.push_back(view);
    }
    return out;
}

void Soft::supports(int region, std::vector<double>* robin, std::vector<hex8::M3>* slide) const {
    const auto& R = region_at(impl_->regions, region);
    if (robin) *robin = R.robin;
    if (slide) *slide = R.slide;
}

// --------------------------------------------------------------------------------------------------- publication

namespace {

// Each region already visits its source keys in ascending order. Merge the
// contiguous runs stably so the last nonzero row of a shared vertex wins.
template<class Row>
class SoftPublicationRows {
public:
    SoftPublicationRows(bool use_map, std::size_t previous_size) : use_map_(use_map) {
        if (!use_map_) rows_.reserve(previous_size);
    }

    void add(std::int64_t key, const Row& row) {
        if (use_map_) map_[key] = row;
        else rows_.emplace_back(key, row);
    }

    void finish_region() {
        if (merged_ && merged_ < rows_.size() && rows_[merged_ - 1].first > rows_[merged_].first) {
            std::inplace_merge(rows_.begin(), rows_.begin() + merged_, rows_.end(),
                               [](const auto& a, const auto& b) { return a.first < b.first; });
        }
        merged_ = rows_.size();
    }

    template<class Visit>
    void visit(Visit visit) const {
        if (use_map_) {
            for (const auto& [key, row] : map_) visit(key, row);
        } else {
            for (std::size_t i = 0; i < rows_.size(); ++i) {
                const auto& [key, row] = rows_[i];
                if (i + 1 == rows_.size() || key != rows_[i + 1].first) visit(key, row);
            }
        }
    }

private:
    bool use_map_;
    std::size_t merged_ = 0;
    std::vector<std::pair<std::int64_t, Row>> rows_;
    std::map<std::int64_t, Row> map_;
};

}  // namespace

void Soft::publish(World&, Publication& out, std::uint64_t revision, bool full) {
    const auto* soft = scene_->soft();
    if (impl_->regions.empty()) return;
    const auto& inv = scene_->inverse();
    auto& previous = impl_->regions.front();
    SoftPublicationRows<std::array<std::uint32_t, 4>> pial(impl_->publicationMap, previous.pubPialKeys.size());
    SoftPublicationRows<std::array<double, 3>> deformation(impl_->publicationMap, previous.pubDefKeys.size());
    for (auto& R : impl_->regions) {
        impl_->embeddings(R);
        for (std::size_t i = 0; i < R.defCell.size(); ++i) {
            const Vec3 d = impl_->cached_displacement(R, R.defEmb[i]);
            if (d.x != 0. || d.y != 0. || d.z != 0.) deformation.add(R.defCell[i], {d.x, d.y, d.z});
        }
        for (std::size_t i = 0; i < R.pialIndex.size(); ++i) {
            const Vec3 d = impl_->cached_displacement(R, R.pialEmb[i]);
            const auto idx = static_cast<std::size_t>(R.pialIndex[i]);
            const float* rest = &soft->pial.ijk[3 * idx];
            const double moved[3] = {inv[0] * d.x + inv[1] * d.y + inv[2] * d.z, inv[4] * d.x + inv[5] * d.y + inv[6] * d.z,
                                     inv[8] * d.x + inv[9] * d.y + inv[10] * d.z};
            std::array<std::uint32_t, 4> row{soft->pial.vertices[idx], 0, 0, 0};
            bool changed = false;
            for (int a = 0; a < 3; ++a) {
                const float value = static_cast<float>(static_cast<double>(rest[a]) + moved[a]);
                changed |= value != rest[a];
                std::memcpy(&row[static_cast<std::size_t>(a + 1)], &value, 4);
            }
            if (changed) pial.add(soft->pial.vertices[idx], row);
        }
        pial.finish_region();
        deformation.finish_region();
    }
    const auto emit = [&](const char* name, RowType type, std::uint32_t width, const auto& current,
                          auto& keys_held, auto& rows_held) {
        std::vector<std::int64_t> keys, erased;
        std::decay_t<decltype(rows_held)> rows;
        if (full) {
            keys.reserve(keys_held.size());
            rows.reserve(rows_held.size());
            current.visit([&](std::int64_t key, const auto& row) {
                keys.push_back(key);
                rows.push_back(row);
            });
            out.replace(name, type, width, keys.data(), rows.data(), keys.size(), revision);
            keys_held = std::move(keys);
            rows_held = std::move(rows);
            return;
        }
        std::size_t h = 0;
        current.visit([&](std::int64_t key, const auto& row) {
            while (h < keys_held.size() && keys_held[h] < key) erased.push_back(keys_held[h++]);
            if (h == keys_held.size() || keys_held[h] != key || std::memcmp(&rows_held[h], &row, sizeof(row)) != 0) {
                keys.push_back(key);
                rows.push_back(row);
            }
            if (h < keys_held.size() && keys_held[h] == key) ++h;
        });
        while (h < keys_held.size()) erased.push_back(keys_held[h++]);
        if (!keys.empty()) out.upsert(name, type, width, keys.data(), rows.data(), keys.size(), revision);
        if (!erased.empty()) out.erase(name, type, width, erased.data(), erased.size(), revision);
        if (!impl_->publicationMap && keys.empty() && erased.empty()) return;
        keys_held.clear();
        rows_held.clear();
        current.visit([&](std::int64_t key, const auto& row) {
            keys_held.push_back(key);
            rows_held.push_back(row);
        });
    };
    emit(FIELD_PIAL, RowType::U32, 4, pial, previous.pubPialKeys, previous.pubPialRows);
    emit(FIELD_DEFORMATION, RowType::F64, 3, deformation, previous.pubDefKeys, previous.pubDefRows);
}

// ------------------------------------------------------------------------------------------------------ archive

void Soft::save(Writer& w) const {
    if (params_.failureRevision >= 2) {
        w.u32(params_.failureRevision);
        w.u32(model_version());
    }
    if (model_version() >= 10) w.u32(params_.lawRevision);
    if (model_version() >= 12) w.u32(params_.solverRevision);
    if (model_version() >= 13) w.u32(params_.contactRevision);
    if (model_version() >= 16) w.u32(freeSoft_ ? 2 : 1);
    if (model_version() >= 17) w.u32(params_.sheetRevision);
    if (model_version() >= 19) {
        w.u32(params_.couplingRevision);
        w.f64(params_.couplingNormalNPerMm3);
        w.f64(params_.couplingTangentialNPerMm3);
    }
    if (model_version() == 20) {
        w.u64(impl_->released.size());
        for (const auto& [d,b] : impl_->released) { w.i64(d); w.i64(b); }
    }
    w.f64(params_.tolerance);
    w.u32(static_cast<std::uint32_t>(params_.maxIterations));
    w.u32(static_cast<std::uint32_t>(params_.contactRounds));
    w.i64(params_.maxElements);
    w.u64(impl_->regions.size());
    for (const auto& R : impl_->regions) {
        w.str(R.in->name);
        if (nonlinear_) w.str(R.in->materialLaw);
        w.u64(R.density.size());
        for (double d : R.density) w.f64(d);
        w.boolean(R.submerged);
        w.f64(R.immersed);
        w.boolean(R.settleDue);
        w.boolean(R.atRest);
        w.boolean(R.restHeld);
        w.boolean(R.rowsReplaced);
        w.boolean(R.restAdopt);
        w.f64(R.settleMaxMm);
        w.u32(static_cast<std::uint32_t>(R.settlePasses));
        w.u64(R.releasedTies.size());
        for (auto cell : R.releasedTies) w.i64(cell);
        if (freeSoft_) {
            w.u64(R.mobile.size());
            for (const auto& [gid,key] : R.mobile) { w.i64(gid); w.u32(key); }
            w.u64(R.pins.size());
            for (auto gid : R.pins) w.i64(gid);
            w.boolean(R.pendingTopologyChange);
            w.u32(R.anatomyRows); w.u32(R.anatomyActive);
            w.f64(R.anatomyPenetrationMm); w.f64(R.anatomyForceN);
        }
        if (R.sheet) {
            w.u64(R.pairs.size());
            for (const auto& [sample,face] : R.pairs) {
                w.i64(sample); w.i64(face.target); w.u32(face.side); w.boolean(face.active);
            }
        }
        if (model_version() >= 19) {
            w.u64(R.coupleSeen.size());
            for (const auto& t : R.coupleSeen) w.vec3(t);
        }
        w.boolean(R.declared);
        w.boolean(R.automatic);
        w.vec3(R.centre);
        w.vec3(R.half);
        w.u64(R.pieces.size());
        for (const auto& p : R.pieces) {
            w.i64(p.gid);
            w.u32(static_cast<std::uint32_t>(p.anchor));
            for (auto word : p.bits) w.u64(word);
            for (double v : p.z) w.f64(v);
        }
        w.u64(R.nodeLattice.size());
        for (std::size_t n = 0; n < R.nodeLattice.size(); ++n) {
            w.i64(R.nodeLattice[n]);
            w.i64(R.nodeRep[n]);
            for (int i = 0; i < 3; ++i) w.f64(R.u[3 * n + static_cast<std::size_t>(i)]);
            for (int i = 0; i < 3; ++i) w.f64(R.v[3 * n + static_cast<std::size_t>(i)]);
        }
        if (model_version() == 14) R.schedule.save(w);
        w.u64(R.history.size());
        for (const auto& h : R.history)
            for (double value : h) w.f64(value);
        w.u64(R.loads.size());
        for (const auto& [id, l] : R.loads) {
            w.i64(id);
            w.vec3(l.rest);
            w.vec3(l.force);
        }
        w.u64(R.holds.size());
        for (const auto& [id, h] : R.holds) {
            w.i64(id);
            w.vec3(h.rest);
            w.vec3(h.target);
            w.f64(h.stiffness);
        }
        w.u64(R.dirichlet.size());
        for (const auto& [id, d] : R.dirichlet) {
            w.i64(id);
            w.vec3(d.box.centre);
            for (const auto& axis : d.box.axes) w.vec3(axis);
            w.vec3(d.box.half);
            w.u32(d.components);
            w.vec3(d.displacement);
        }
        w.u64(R.contacts.size());
        for (const auto& c : R.contacts) {
            w.vec3(c.rest);
            w.vec3(c.normal);
            w.f64(c.gap);
            w.f64(c.stiffness);
            w.boolean(c.active);
        }
        w.f64(R.exposure.peakTensile);
        w.f64(R.exposure.peakCompressive);
        w.f64(R.exposure.peakShear);
        w.u64(R.exposure.doseStrainSeconds.size());
        for (const auto& [cell, dose] : R.exposure.doseStrainSeconds) {
            w.i64(cell);
            w.f64(dose);
        }
        w.u64(R.exposure.contused.size());
        for (auto cell : R.exposure.contused) w.i64(cell);
        w.u64(R.unconverged);
        if (params_.failureRevision >= 2) {
            w.u64(R.fallbackTicks);
            w.u64(R.rejectedSettles);
        }
        w.u64(R.pending.due);
        if (R.pending.due) {
            w.vec3(R.pending.centre);
            w.vec3(R.pending.half);
            w.u64(R.pending.ids.size());
            for (auto gid : R.pending.ids) w.i64(gid);
        }
    }
}

void Soft::load(Reader& r, std::uint32_t version) {
    if (version < 1 || version > VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft version");
    SoftParameters params = params_;   // execution parameters (workers, task order) are not archived
    params.failureRevision = 1;
    if (version == 18) {
        params.failureRevision = r.u32();
        version = r.u32();
        if (params.failureRevision < 2 || params.failureRevision > 5 || version < 9 || (version > 17 && version != 19 && version != 20))
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft step revision");
    }
    if (version < 5) (void)r.vec3();   // the former separate gravity parameter: gravity is the world's (scene posture)
    params.lawRevision = version >= 10 ? r.u32() : 1;
    if ((version < 13 && (version == 11) != nonlinear_) ||
        (version >= 10 && (params.lawRevision < (nonlinear_ || version >= 12 ? 1u : 2u) || params.lawRevision > 4)))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft law revision");
    params.solverRevision = version >= 12 ? r.u32() : 1;
    if (version >= 16 ? (nonlinear_ || params.solverRevision != 1) : version >= 14 ? (nonlinear_ || params.solverRevision != (version == 14 ? 3u : 4u)) : version < 13 ? params.solverRevision != (version == 12 ? 2u : 1u)
                     : params.solverRevision != 1 && (nonlinear_ || params.solverRevision != 2))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft solver revision");
    params.contactRevision = version >= 13 ? r.u32() : 1;
    if (version >= 13 && params.contactRevision != 4 && !(version >= 14 && params.contactRevision == 1))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft contact revision");
    const auto freeRevision = version >= 16 ? r.u32() : 1;
    params.sheetRevision = version >= 17 ? r.u32() : 1;
    if (version == 17 ? params.sheetRevision != 2 : version >= 19 && params.sheetRevision != 1 && params.sheetRevision != 2)
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: sheet revision");
    params.couplingRevision = 1;
    if (version >= 19) {
        params.couplingRevision = r.u32();
        params.couplingNormalNPerMm3 = r.f64();
        params.couplingTangentialNPerMm3 = r.f64();
        if (params.couplingRevision != (version == 20 ? 3u : 2u) || nonlinear_ || freeRevision != 1 || params.lawRevision != 1 ||
            params.solverRevision != 1 || params.contactRevision != 1 || !(params.couplingNormalNPerMm3 > 0.) ||
            !(params.couplingTangentialNPerMm3 > 0.) || !std::isfinite(params.couplingNormalNPerMm3) ||
            !std::isfinite(params.couplingTangentialNPerMm3))
            throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft coupling revision");
    }
    if ((freeRevision != 1 && freeRevision != 2) || (version == 16 && freeRevision != 2) ||
        (freeRevision == 2 && (params.lawRevision != 1 || params.contactRevision != 1)))
        throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: free soft revision");
    Impl::OpenFaces released;
    if (version == 20) {
        const auto count = r.count(16);
        const auto& labels = impl_->scene->labels();
        const auto d = region_index("dura"), b = region_index("brain");
        for (std::size_t i=0; i<count; ++i) {
            const auto a = r.i64(), c = r.i64();
            const auto pair = std::make_pair(a,c);
            if (d<0 || b<0 || a<0 || c<0 || std::size_t(a)>=labels.size() || std::size_t(c)>=labels.size() ||
                impl_->regions[d].slot[labels[a]]<0 || impl_->regions[b].slot[labels[c]]<0 ||
                (!released.empty() && pair<=*released.rbegin()))
                throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: released coupling face");
            released.insert(pair);
        }
    }
    params.tolerance = r.f64();
    params.maxIterations = static_cast<std::int32_t>(r.u32());
    params.contactRounds = static_cast<std::int32_t>(r.u32());
    params.maxElements = r.i64();
    if (r.u64() != impl_->regions.size()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft regions");
    // Read everything into fresh regions first: the world restores all or nothing.
    std::vector<Impl::Region> regions = impl_->regions;
    for (auto& R : regions) {
        Impl::sheet_reference(R,params.sheetRevision);
        R.pairs.clear();
        R.trialPairs.clear();
        if (r.str() != R.in->name) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft region name");
        if (nonlinear_ && r.str() != R.in->materialLaw) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft material");
        const auto nd = r.count(8);
        if (nd != R.density.size()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft density");
        for (auto& d : R.density) d = r.f64();
        if (version >= 5) {
            R.submerged = r.boolean();
            if (R.submerged && !(R.in->immersionDensityKgPerM3 > 0.)) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft immersion");
            R.immersed = version >= 8 ? r.f64() : 1.;
            if (!(R.immersed > 0. && R.immersed <= 1.)) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft immersed fraction");
            R.settleDue = r.boolean();
            R.atRest = r.boolean();
            R.restHeld = version >= 7 && r.boolean();
            R.rowsReplaced = version >= 7 && r.boolean();
            R.restAdopt = version >= 9 && r.boolean();
            R.settleMaxMm = r.f64();
            R.settlePasses = static_cast<std::int32_t>(r.u32());
            R.releasedTies.clear();
            if (version >= 6)
                for (auto n = r.count(8); n; --n) R.releasedTies.insert(r.i64());
        } else {
            R.releasedTies.clear();
            R.submerged = R.in->immersionDensityKgPerM3 > 0.;
            R.immersed = 1.;
            R.atRest = false;
            R.restHeld = R.rowsReplaced = R.restAdopt = false;
            R.settleMaxMm = 0.;
            R.settlePasses = 0;
        }
        R.mobile.clear();
        R.pins.clear();
        if (freeRevision == 2) {
            const auto end = R.E[0]*R.E[1]*R.E[2];
            for (auto n = r.count(12); n; --n) {
                auto gid = r.i64();
                auto key = r.u32();
                if (gid < 0 || gid >= end || key >= unsigned(R.m*R.m*R.m) ||
                    !R.mobile.emplace(gid,key).second) invalid("free piece key");
            }
            for (auto n = r.count(8); n; --n) {
                auto gid = r.i64();
                if (gid < 0 || gid >= end || !R.pins.insert(gid).second) invalid("free element");
            }
            R.pendingTopologyChange = r.boolean();
            R.anatomyRows = r.u32(); R.anatomyActive = r.u32();
            R.anatomyPenetrationMm = r.f64(); R.anatomyForceN = r.f64();
        }
        if (R.sheet) {
            const auto end = std::int64_t(scene_->labels().size())*GRID_SAMPLES;
            for (auto n = r.count(21); n; --n) {
                const auto sample = r.i64();
                Impl::Region::Face face{r.i64(),r.u32(),r.boolean()};
                if (sample < 0 || sample >= end || face.target < 0 || face.target >= end ||
                    face.side >= 6 || !R.pairs.emplace(sample,face).second)
                    throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: sheet contact");
            }
        }
        R.coupleSeen.clear();
        if (version >= 19) {
            R.coupleSeen.resize(r.count(24));
            for (auto& t : R.coupleSeen) t = r.vec3();
        }
        R.declared = r.boolean();
        R.automatic = version >= 3 && r.boolean();
        R.centre = r.vec3();
        R.half = r.vec3();
        const auto np = r.count(12);
        std::vector<Piece> pieces(np);
        for (auto& p : pieces) {
            p.gid = r.i64();
            p.anchor = static_cast<std::int32_t>(r.u32());
            p.bits.resize(static_cast<std::size_t>(R.words));
            for (auto& word : p.bits) word = r.u64();
            p.z.resize(R.in->memorySize());
            for (auto& v : p.z) v = r.f64();
            impl_->measure(R, p);
        }
        for (std::size_t p = 1; p < pieces.size(); ++p)
            if (pieces[p - 1].gid > pieces[p].gid || (pieces[p - 1].gid == pieces[p].gid && pieces[p - 1].anchor >= pieces[p].anchor))
                throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft piece order");
        std::vector<std::int64_t> lattice, rep;
        impl_->number_nodes(R, pieces, &lattice, &rep, nullptr);
        // Publication may be requested immediately after restore, before the first sync.
        R.pieceIndex.resize(np);
        std::iota(R.pieceIndex.begin(), R.pieceIndex.end(), 0);
        const auto nn = r.count(64);
        if (nn != lattice.size()) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft nodes");
        R.u.assign(3 * nn, 0.);
        R.v.assign(3 * nn, 0.);
        for (std::size_t n = 0; n < nn; ++n) {
            if (r.i64() != lattice[n] || r.i64() != rep[n]) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft node keys");
            for (int i = 0; i < 3; ++i) R.u[3 * n + static_cast<std::size_t>(i)] = r.f64();
            for (int i = 0; i < 3; ++i) R.v[3 * n + static_cast<std::size_t>(i)] = r.f64();
        }
        R.schedule = {};
        if (version == 14) R.schedule.load(r, nn);
        R.history.clear();
        if (version >= 2) {
            const auto depth = r.count(8);
            if (depth > Impl::HISTORY) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: soft history");
            R.history.assign(depth, std::vector<double>(3 * nn, 0.));
            for (auto& h : R.history)
                for (auto& value : h) value = r.f64();
        }
        R.pieces = std::move(pieces);
        if (version < 5) R.settleDue = R.pieces.empty();
        R.nodeLattice = std::move(lattice);
        R.nodeRep = std::move(rep);
        R.loads.clear();
        for (auto n = r.count(56); n; --n) {
            PointLoad l;
            l.id = r.i64();
            l.rest = r.vec3();
            l.force = r.vec3();
            R.loads[l.id] = l;
        }
        R.holds.clear();
        for (auto n = r.count(64); n; --n) {
            HoldSpring h;
            h.id = r.i64();
            h.rest = r.vec3();
            h.target = r.vec3();
            h.stiffness = r.f64();
            R.holds[h.id] = h;
        }
        R.dirichlet.clear();
        for (auto n = r.count(140); n; --n) {
            DirichletRow d;
            d.id = r.i64();
            d.box.centre = r.vec3();
            for (auto& axis : d.box.axes) axis = r.vec3();
            d.box.half = r.vec3();
            d.components = r.u32();
            d.displacement = r.vec3();
            R.dirichlet[d.id] = d;
        }
        R.contacts.clear();
        for (auto n = r.count(65); n; --n) {
            ContactRow c;
            c.rest = r.vec3();
            c.normal = r.vec3();
            c.gap = r.f64();
            c.stiffness = r.f64();
            c.active = r.boolean();
            R.contacts.push_back(c);
        }
        R.exposure = ExposureLedger();
        R.exposure.peakTensile = r.f64();
        R.exposure.peakCompressive = r.f64();
        R.exposure.peakShear = r.f64();
        for (auto n = r.count(16); n; --n) {
            const auto cell = r.i64();
            R.exposure.doseStrainSeconds[cell] = r.f64();
        }
        for (auto n = r.count(8); n; --n) R.exposure.contused.push_back(r.i64());
        R.unconverged = r.u64();
        R.fallbackTicks = params.failureRevision >= 2 ? r.u64() : 0;
        R.rejectedSettles = params.failureRevision >= 2 ? r.u64() : 0;
        R.pending = {};
        if (version >= 4 && (R.pending.due = r.u64())) {
            R.pending.centre = r.vec3();
            R.pending.half = r.vec3();
            const auto count = r.count(8);
            if (!R.automatic || count > static_cast<std::uint64_t>(params.maxElements) + R.pins.size())
                invalid("pending region");
            for (std::size_t i = 0; i < count; ++i) {
                auto gid = r.i64();
                if (gid < 0 || gid >= R.E[0] * R.E[1] * R.E[2] || (i && gid <= R.pending.ids.back()))
                    invalid("pending element");
                R.pending.ids.push_back(gid);
            }
        }
        if (R.automatic) {
            // Auto regions admit only populated elements and the grid can only lose material.
            R.candidates.clear();
            for (const auto& p : R.pieces)
                if (R.candidates.empty() || R.candidates.back() != p.gid) R.candidates.push_back(p.gid);
        } else impl_->candidates_of(R);
        R.include_pins();
        R.topoValid = false;
        R.fullCheck = true;
        R.embValid = false;
        R.rot.clear();
        R.overstretched.clear();
        R.solvedRot.clear();
        R.solver = std::make_shared<softsolve::Solver>();
        R.solverTopo = false;
    }
    Impl::layer_labels(regions,params.lawRevision >= 4);
    Impl::coupling_labels(regions, params.couplingRevision, false);
    impl_->released = std::move(released);
    impl_->coupleKn = params.couplingRevision >= 2 ? params.couplingNormalNPerMm3 : 0.;
    impl_->coupleKt = params.couplingRevision >= 2 ? params.couplingTangentialNPerMm3 : 0.;
    impl_->regions = std::move(regions);
    freeSoft_ = freeRevision == 2;
    params_ = params;
    impl_->maxElements = params.maxElements;
}

}  // namespace resectionlab::physics
