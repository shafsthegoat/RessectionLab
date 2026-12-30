#include "fluid.hpp"

#if defined(_MSC_VER) && defined(_M_X64) && !defined(__clang__)
#include <intrin.h>
#include <immintrin.h>
#endif
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstring>
#include <deque>
#include <iterator>
#include <queue>
#include <tuple>
#include <limits>
#include <cstdio>
#include <cstdlib>
#include <stdexcept>

#include "contact.hpp"
#include "cutting.hpp"
#include "grasp.hpp"
#include "rigid.hpp"
#include "soft.hpp"
#include "tools.hpp"
#include "wall_table.hpp"
#include "vessels.hpp"

namespace resectionlab::physics {
namespace {

constexpr double INF = std::numeric_limits<double>::infinity();
constexpr double GAS_CONSTANT = 8.314462618;   // J/(mol K), exact SI
constexpr double SQUARE_DUCT = 28.45;          // Q = A^2 dP / (28.45 mu L) for a square duct (Shah and London)

double now_ms() {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

double lookup(const NumericMap& m, const char* key, double fallback) {
    for (const auto& [k, v] : m)
        if (k == key) return v;
    return fallback;
}

// Declared defaults of the fluid laws (overridden by the scene's numbers; provenance in physics_world.FLUID_PARAMETERS).
const NumericMap& defaults() {
    static const NumericMap table = {
        {"arrheniusActivationJPerMol", 2.577e5},
        {"arrheniusFrequencyPerS", 7.39e39},
        {"arterialPressureMmHg", 90.},
        {"bleedingSupplyRevision", 0.},
        {"fluidSolveRevision", 0.},
        {"fluidSteadyRevision", 0.},
        {"supplyPathRevision", 0.},
        {"bloodDensityKgPerM3", 1060.},
        {"bloodViscosityPaS", .0035},
        {"clotHalfTimeS", 0.},
        {"csfDensityKgPerM3", 1000.59},
        {"csfViscosityPaS", .00069},
        {"desiccationC", 100.},
        {"electrodeMaxGapMm", 3.},
        {"electrodePowerW", 5.},
        {"entranceLossK", 1.},
        {"frontCfl", 1.},
        {"heartToSiteXMm", 0.},
        {"heartToSiteYMm", 0.},
        {"heartToSiteZMm", 0.},
        {"irrigantDensityKgPerM3", 1005.},
        {"irrigantViscosityPaS", .00069},
        {"irrigationMaxMlPerMin", 10.},
        {"maxFallSweeps", 32.},
        {"maxSubsteps", 16.},
        {"regionMarginMm", 8.},
        {"retainedFilmMm", .05},
        {"sealStrengthNPerMm", .0530847},   // Q3: E4a, three groups (physics_world.SEAL_STRENGTH_N_PER_MM)
        {"solidDisplacementRevision", 0.},
        {"floorCalibreHighFraction", 2.},
        {"floorCalibreLowFraction", .5},
        {"supplyCalibreExponent", 3.},
        {"supplyReferenceCalibreMm", 1.8},
        {"supplyReferenceFlowMlPerMin", 35.},
        {"supplyReferencePressureMmHg", 90.},
        {"supplyRetrogradeFraction", .5},
        {"venousPressureMmHg", 10.},
        {"woundJoinMm", 2.},
    };
    return table;
}

int popcount(std::uint64_t v) { return __builtin_popcountll(v); }

// ``amount`` quanta of a mixture, split over its species in proportion (exact: the parts sum to ``amount``, none
// exceeds its species). ``amount`` <= the mixture's total.
Quanta split(std::int64_t amount, const Quanta& from) {
    Quanta out{};
    std::int64_t total = 0;
    for (auto q : from) total += q;
    if (amount <= 0 || total <= 0) return out;
    if (amount >= total) return from;
    for (int s = 0; s < SPECIES; ++s)
        if (from[s] == total) { out[s] = amount; return out; }
    std::int64_t given = 0;
    for (int s = 0; s < SPECIES; ++s) {
#if defined(_MSC_VER) && defined(_M_X64) && !defined(__clang__)
        // The product needs 128 bits, but the quotient is bounded by amount.
        std::int64_t high, remainder;
        const auto low = _mul128(amount, from[s], &high);
        out[s] = _div128(high, low, total, &remainder);
#else
        out[s] = static_cast<std::int64_t>((static_cast<__int128>(amount) * from[s]) / total);
#endif
        given += out[s];
    }
    for (int s = 0; s < SPECIES && given < amount; ++s)
        if (from[s] > out[s]) { ++out[s]; ++given; }
    return out;
}

std::int64_t sum(const Quanta& q) { return q[0] + q[1] + q[2]; }

double segment_distance(Vec3 p, Vec3 a, Vec3 b) {
    const Vec3 ab = b - a;
    const double len2 = dot(ab, ab);
    const double t = len2 > 0. ? std::clamp(dot(p - a, ab) / len2, 0., 1.) : 0.;
    return norm(p - (a + ab * t));
}

// Hagen-Poiseuille plus the entrance kinetic term (manifest E2/E3): dP = R_v Q + R_k Q^2, Q in mm^3/s.
double pressure_flow(double dp_pa, double mu, double rho, double bore_mm, double length_mm, double opening_mm2,
                     double k_loss) {
    if (!(dp_pa > 0.) || !(bore_mm > 0.) || !(opening_mm2 > 0.)) return 0.;
    const double d = bore_mm * 1e-3, L = length_mm * 1e-3, a = opening_mm2 * 1e-6;
    const double rv = 128. * mu * L / (M_PI * d * d * d * d);
    const double rk = k_loss * rho / (2. * a * a);   // = K 8 rho / (pi^2 d^4) when the opening is the full lumen
    const double q = 2. * dp_pa / (rv + std::sqrt(rv * rv + 4. * rk * dp_pa));
    return q * 1e9;
}

}  // namespace

// --- geometry of the open space under the world's gravity (derived from the scene; never state) -------------------
struct Fluid::Geometry {
    std::array<std::int64_t, 3> shape{}, stride{};
    Vec3 down;                 // unit gravity (zero without a posture)
    double g = 0.;             // m/s^2
    std::array<double, 64> eoff{};   // elevation of each sub-sample centre relative to the cell centre
    double halfSub = 0., halfCell = 0.;
    std::array<double, 3> faceArea{}, length{}, across{};   // per voxel axis
    int upAxis = 2, upSign = 1;
    std::array<std::array<std::uint64_t, 4>, 3> layer{};   // sub-sample layer masks per axis
    std::array<int, 3> subStride{16, 4, 1};
    double cellMm3 = 1., reach = 0.;

    int open_pairs(std::uint64_t low, std::uint64_t high, int axis) const {
        return popcount(low & layer[axis][3] & ((high & layer[axis][0]) << (3 * subStride[axis])));
    }

    explicit Geometry(const Scene& scene) {
        shape = scene.shape();
        stride = {shape[1] * shape[2], shape[2], 1};
        const auto& a = scene.affine();
        const Vec3 col[3] = {{a[0], a[4], a[8]}, {a[1], a[5], a[9]}, {a[2], a[6], a[10]}};
        const Vec3 gv = scene.gravity();
        g = norm(gv);
        down = g > 0. ? gv * (1. / g) : Vec3{};
        const auto sp = scene.spacing();
        const double h[3] = {sp.x, sp.y, sp.z};
        cellMm3 = std::fabs(dot(col[0], cross(col[1], col[2])));
        double extent = 0.;
        for (int k = 0; k < 3; ++k) extent += std::fabs(dot(down, col[k]));
        halfCell = .5 * extent;
        halfSub = .5 * extent / GRID_N;
        for (int s = 0; s < 64; ++s) {
            const int i = s / 16, j = (s / 4) % 4, k = s % 4;
            const Vec3 off = col[0] * ((i + .5) / 4. - .5) + col[1] * ((j + .5) / 4. - .5) + col[2] * ((k + .5) / 4. - .5);
            eoff[s] = -dot(down, off);
            reach = std::max(reach, norm(off));
            layer[0][i] |= std::uint64_t(1) << s;
            layer[1][j] |= std::uint64_t(1) << s;
            layer[2][k] |= std::uint64_t(1) << s;
        }
        double best = -1.;
        for (int k = 0; k < 3; ++k) {
            faceArea[k] = h[(k + 1) % 3] * h[(k + 2) % 3];
            length[k] = h[k];
            const double c = g > 0. ? -dot(down, col[k]) / h[k] : 0.;
            across[k] = std::fabs(c);
            if (std::fabs(c) > best) {
                best = std::fabs(c);
                upAxis = k;
                upSign = c >= 0. ? 1 : -1;
            }
        }
    }
};

namespace {

using Masks = std::unordered_map<std::int64_t, std::uint64_t>;
using Bounds = std::array<std::int64_t, 6>;

// Each object owns a sparse raster, independent of the editable anatomy. Only a change
// in its geometry or the tracked bounds needs another raster. A body id can be reused.
struct Occupant {
    bool present = false;
    const ToolShape* shape = nullptr;
    std::array<double, 8> pose{};
    std::vector<Solid> parts;
    std::vector<CellBits> sources;   // the vacated cells of a detached body
    std::optional<Vec3> plane;
    Masks masks;

    bool matches(const RigidBody& body) const {
        if (bool(plane) != bool(body.plane) || (plane && any_nonzero(*plane - *body.plane))) return false;
        // Byte identity suffices for reuse. A different representation only costs a new raster.
        return sources.size() == body.cells.size() &&
               (sources.empty() || !std::memcmp(sources.data(), body.cells.data(), sources.size() * sizeof(CellBits))) &&
               parts.size() == body.parts.size() &&
               (parts.empty() || !std::memcmp(parts.data(), body.parts.data(), parts.size() * sizeof(Solid)));
    }
};

// Centre-in-solid, boundary included as in MaterialGrid. The inverse rows bound a
// RAS sphere even for oblique grids. Cull entire cells before testing their samples.
struct Raster {
    const Scene& scene;
    const MaterialGrid& grid;
    Bounds clip;
    double reach;
    Masks& masks;

    template<class Contains>
    void paint(Bounds box, Contains contains) const {
        for (auto i = box[0]; i <= box[1]; ++i)
            for (auto j = box[2]; j <= box[3]; ++j)
                for (auto k = box[4]; k <= box[5]; ++k) {
                    const auto centre = scene.to_ras({double(i), double(j), double(k)});
                    if (!contains(centre, reach)) continue;
                    const auto cell = grid.cell_of(i, j, k);
                    std::uint64_t bits = 0;
                    for (int sub = 0; sub < GRID_SAMPLES; ++sub)
                        if (contains(grid.sample_centre(cell, sub), 0.)) bits |= std::uint64_t(1) << sub;
                    if (bits) masks[cell] |= bits;
                }
    }

    Bounds bounds(Vec3 a, Vec3 b, double radius) const {
        const auto& inv = scene.inverse();
        auto box = clip;
        if (clip[0] > clip[1]) return box;
        for (int d = 0; d < 3; ++d) {
            const Vec3 row{inv[4*d], inv[4*d+1], inv[4*d+2]};
            const double u = dot(row, a) + inv[4*d+3], v = dot(row, b) + inv[4*d+3];
            const double pad = radius * norm(row) + .5;
            box[2*d] = std::clamp(std::ceil(std::min(u, v) - pad), double(clip[2*d]), double(clip[2*d+1] + 1));
            box[2*d+1] = std::clamp(std::floor(std::max(u, v) + pad), double(clip[2*d] - 1), double(clip[2*d+1]));
        }
        return box;
    }

    void round_part(const ToolSolid& part) const {
        const auto axis = part.b - part.a;
        const double dd = dot(axis, axis);
        paint(bounds(part.a, part.b, part.radius), [&](Vec3 p, double pad) {
            const double t = dd ? dot(p - part.a, axis) / dd : 0.;
            if (part.tube && !pad && (t < 0. || t > 1.)) return false;
            const auto v = p - (part.a + std::clamp(t, 0., 1.) * axis);
            const double r2 = dot(v, v), outer = part.radius + pad;
            return r2 <= outer * outer && (pad || r2 >= part.inner * part.inner);
        });
    }

    void tool(const ToolShape& shape, const Pose& pose, double aperture) const {
        // Contact closes the lumen to tissue. Liquid can enter an explicitly open bore.
        for (const auto& part : tool_solids(shape, pose, aperture))
            if (!part.tube) round_part(part);
        for (const auto& local : {shape.flatTube, shape.suctionMouth}) {
            if (!local) continue;
            const auto t = posed(*local, pose);
            round_part({true, t.start, t.end, t.outerRadius, t.openBore ? t.innerRadius : 0.});
        }
    }

    void rigid(const RigidBody& body) const {
        const auto pos = body.pose.position;
        const auto q = body.pose.quaternion;
        if (body.plane)
            paint(clip, [&](Vec3 p, double pad) { return dot(p - pos, *body.plane) <= pad; });
        for (const auto& part : body.parts) {
            if (part.kind == SolidKind::Capsule) {
                const auto& c = part.capsule;
                round_part({false, pos + rotate(q, c.a), pos + rotate(q, c.b), c.radius});
            } else {
                // Voxel bodies are already packed into exact boxes, including partial masks.
                const auto& b = part.box;
                const auto centre = pos + rotate(q, b.centre);
                const auto x = rotate(q, b.axes[0]), y = rotate(q, b.axes[1]), z = rotate(q, b.axes[2]);
                paint(bounds(centre, centre, norm(b.half)), [&](Vec3 p, double pad) {
                    const auto v = p - centre;
                    return std::abs(dot(v, x)) <= b.half.x + pad && std::abs(dot(v, y)) <= b.half.y + pad &&
                           std::abs(dot(v, z)) <= b.half.z + pad;
                });
            }
        }
    }
};

}  // namespace

struct Fluid::System {
    // Symbolic rows live as long as the tick's graph. Faces join in increasing
    // face order, always between the new node and an older node (or an exit).
    // Thus pair entries are already in IC lower-then-upper order.
    struct Row {
        std::array<std::int32_t, 6> faces;
        int count = 0;
    };
    bool reuse = true;
    bool scalarPressure = false, separateResidual = false, separateProduct = false;
    // Working rows of the pressure operator, never archived. At most six
    // open faces meet a voxel. Most rows fit three terms on each side of
    // the diagonal. Move the split for a node with more than three on one
    // side, keeping the exact original face order on both sides.
    struct PressureRow {
        double k[6];
        std::int32_t col[6], node, split;
    };
    std::vector<PressureRow> pressure, ordered;
    std::vector<Row> rows;
    // The index is only queried by key. The append order in cell, not the
    // order of hash slots, determines every face, pressure row and reduction.
    bool referenceLookups = false;
    wall::Table<std::uint64_t> slots;
    std::unordered_map<std::int64_t, std::int32_t> index;
    std::int32_t find_node(std::int64_t cell) const {
        if (!referenceLookups) return slots.get(static_cast<std::uint64_t>(cell));
        auto it = index.find(cell);
        return it == index.end() ? -1 : it->second;
    }
    std::vector<std::int64_t> cell, cap;
    std::vector<std::uint64_t> open;
    std::vector<double> floor, ceil, warm;
    std::vector<std::int32_t> up, down, downFace;
    std::vector<std::uint8_t> expanded;
    std::vector<Quanta> q;
    // faces: a pair (fj >= 0, fi the lower cell) or a sink to an open cell outside the region (fj < 0)
    std::vector<std::int32_t> fi, fj;
    std::vector<std::uint8_t> fax;
    std::vector<double> farea, fgeo, fsink;
    // per-substep scratch
    std::vector<std::int64_t> vol, sinkq, out, in, net, flux;
    std::vector<double> fill, phi0, store, rho, mu, kf, diag, rhs, x, r, z, p, ap, d;
    std::vector<std::uint8_t> saturated, fixed, pressurized, supported;
    std::vector<std::int32_t> adjSplit;
    std::vector<std::int32_t> adjStart, adjNode, adjFace, touchStart, touchFace, order, changed;
    std::vector<double> adjK, xc, rc, zc, pc, apc, dc, diagc;
    std::vector<std::int32_t> cand, newly, act, cidx;
    std::vector<std::uint8_t> nodeChanged;
    std::vector<Quanta> gain;
    bool moved = false;   // a substep of this tick moved liquid (``warm`` holds its heads)
    // The deformation pass's faces between liquid cells and soft tissue, per soft region (kept while the grid and the
    // liquid are unchanged; only the displacements are queried again).
    struct Contact { std::int64_t liquid, tissue; int axis, sign; double area; };
    // During flow, volumes change even when almost every wet face stays
    // put. Keep the six paired-sample counts in sorted liquid-cell order.
    // Geometry only: no displacement, head, capacity or force is cached.
    struct WetFaces {
        std::int64_t cell;
        std::uint64_t open;
        std::uint8_t pairs[6]{};
    };
    std::vector<WetFaces> wetFaces, nextFaces;
    bool rescanFaces = false;
    std::vector<std::vector<Contact>> contactBy;
    std::vector<std::vector<Vec3>> contactAt;
    std::vector<std::vector<double>> restingField;   // exact nodal inputs of the last resting deformation
    Bounds clip{};
    std::map<std::pair<int, std::uint64_t>, Occupant> objects;
    Masks occupied, previous;
    // One tick's displacement searches share the reachable faces and unfilled room.
    struct Passage {
        std::uint64_t open = 0;
        std::int64_t room = 0, visitedFrom = -1;
    };
    std::unordered_map<std::int64_t, Passage> passages;

    // A deposit can revisit the same source in every substep. Its breadth-first
    // traversal depends only on this tick's final geometry, never on liquid levels.
    // Keep the queue itself as an ordered prefix, growing it only when needed.
    struct SourceRoute {
        struct Entry { std::int64_t cell, capacity; int depth, local; };
        std::vector<Entry> queue;
        std::vector<bool> seen;
        std::size_t expanded = 0;
    };
    // At most four simultaneous roots, each with <= 6017 cells at depth 16.
    // Extra roots take the original path. Dry worlds allocate no route storage.
    std::array<SourceRoute, 4> routes;
    bool cacheSources = true, routing = false;

    void clear() {
        rows.clear();
        index.clear();
        slots.clear();
        for (auto* v : {&cell, &cap}) v->clear();
        open.clear();
        for (auto* v : {&floor, &ceil, &warm}) v->clear();
        up.clear();
        down.clear();
        downFace.clear();
        expanded.clear();
        q.clear();
        fi.clear();
        fj.clear();
        fax.clear();
        for (auto* v : {&farea, &fgeo, &fsink}) v->clear();
        moved = false;
    }
};

// --- wound archive ------------------------------------------------------------------------------------------------------
void Wound::save(Writer& w) const {
    w.u32(static_cast<std::uint32_t>(id));
    w.u32(static_cast<std::uint32_t>(segment + 1));
    w.u64(cells.size());
    for (auto c : cells) w.i64(c);
    w.vec3(rest);
    w.f64(openingMm2);
    w.i64(outflowQuanta);
    w.f64(carry);
    w.f64(openedSeconds);
    w.boolean(sealed);
    w.f64(sealShare);
    w.f64(burstShare);
    w.u32(static_cast<std::uint32_t>(bursts));
    w.vec3(position);
    for (double x : {flowMm3PerS, vesselPa, backPa, contactPa, burstPa}) w.f64(x);
}

void Wound::load(Reader& r) {
    id = static_cast<std::int32_t>(r.u32());
    segment = static_cast<std::int32_t>(r.u32()) - 1;
    cells.clear();
    for (auto n = r.count(8); n; --n) cells.push_back(r.i64());
    rest = r.vec3();
    openingMm2 = r.f64();
    outflowQuanta = r.i64();
    carry = r.f64();
    openedSeconds = r.f64();
    sealed = r.boolean();
    sealShare = r.f64();
    burstShare = r.f64();
    bursts = static_cast<std::int32_t>(r.u32());
    position = r.vec3();
    for (auto* x : {&flowMm3PerS, &vesselPa, &backPa, &contactPa, &burstPa}) *x = r.f64();
}

// --- family -------------------------------------------------------------------------------------------------------------
Fluid::Fluid(std::shared_ptr<const Scene> scene) : scene_(std::move(scene)), input_(scene_->fluid()) {
    geo_ = std::make_shared<const Geometry>(*scene_);
    sys_ = std::make_unique<System>();
    if (const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS")) {
        std::string names = "," + std::string(paths) + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        sys_->reuse = names.find(",fluid-rebuild,") == std::string::npos;
        sys_->referenceLookups = !sys_->reuse || names.find(",fluid-node-lookups,") != std::string::npos;
        sys_->rescanFaces = !sys_->reuse || names.find(",fluid-rescan-faces,") != std::string::npos;
        sys_->scalarPressure = names.find(",fluid-scalar-pressure,") != std::string::npos;
        sys_->separateProduct = names.find(",fluid-separate-product,") != std::string::npos;
        sys_->separateResidual = names.find(",fluid-separate-residual,") != std::string::npos;
        sys_->cacheSources = names.find(",fluid-source-bfs,") == std::string::npos;
        damageLookup_ = names.find(",fluid-damage-lookup,") != std::string::npos;
        supplyRebuild_ = names.find(",fluid-supply-rebuild,") != std::string::npos;
        woundsAwake_ = names.find(",fluid-wounds-awake,") != std::string::npos;
        noHold_ = names.find(",fluid-no-hold,") != std::string::npos;
        noWarm_ = names.find(",fluid-cold-start,") != std::string::npos;
    }
    quantum_mm3_ = geo_->cellMm3 / (64. * QUANTA_PER_SAMPLE);
    steadyCellQuanta_ = static_cast<std::int64_t>(std::floor(STEADY_CELL_FRACTION * geo_->cellMm3 / quantum_mm3_));
    const auto sp = scene_->spacing();
    pad_ = static_cast<std::int64_t>(std::ceil(number("regionMarginMm") / std::min({sp.x, sp.y, sp.z})));
    const auto revision = number("solidDisplacementRevision");
    if (revision != 0. && revision != 1.) throw std::invalid_argument("PHYSICS_SCENE_INVALID: solid displacement");
    displacement_ = revision == 1.;
    const auto supplyRevision = number("bleedingSupplyRevision");
    if (supplyRevision != 0. && supplyRevision != 1. && supplyRevision != 2.)
        throw std::invalid_argument("PHYSICS_SCENE_INVALID: bleeding supply");
    supplyRevision_ = static_cast<int>(supplyRevision);
    const auto pathRevision = number("supplyPathRevision");
    if (pathRevision != 0. && pathRevision != 1.) throw std::invalid_argument("PHYSICS_SCENE_INVALID: supply path revision");
    supplyPathRevision_ = static_cast<int>(pathRevision);
    const auto steady = number("fluidSteadyRevision");
    if (steady != 0. && steady != 1.) throw std::invalid_argument("PHYSICS_SCENE_INVALID: fluid steady revision");
    steadyRevision_ = noHold_ ? 0 : static_cast<int>(steady);
    const auto solve = number("fluidSolveRevision");
    if (solve != 0. && solve != 1.) throw std::invalid_argument("PHYSICS_SCENE_INVALID: fluid solve revision");
    solveRevision_ = noWarm_ ? 0 : static_cast<int>(solve);
    // Measurement hook: RESECTIONLAB_FLUID_REVISIONS="solve=1,steady=1" declares the F7 revisions for every world CREATED NEW in
    // the process (the qualification and test suites run unchanged under them). A world restored from an archive or a recording
    // takes the declaration the archive carries (none before fluid version 4: both 0), never the environment's; the reference
    // paths win over both.
    if (const char* declare = std::getenv("RESECTIONLAB_FLUID_REVISIONS")) {
        const std::string text(declare);
        const auto read = [&](const char* key, int fallback) {
            const auto at = text.find(std::string(key) + "=");
            return at == std::string::npos ? fallback : std::atoi(text.c_str() + at + std::strlen(key) + 1);
        };
        solveRevision_ = noWarm_ ? 0 : std::clamp(read("solve", solveRevision_), 0, 1);
        steadyRevision_ = noHold_ ? 0 : std::clamp(read("steady", steadyRevision_), 0, 1);
    }
    if (supplyRevision_ == 2 && !(number("supplyRetrogradeFraction") >= 0. && number("supplyRetrogradeFraction") <= 1. &&
                                  number("floorCalibreLowFraction") > 0. && number("floorCalibreLowFraction") <= 1. &&
                                  number("floorCalibreHighFraction") >= 1.))
        throw std::invalid_argument("PHYSICS_SCENE_INVALID: bleeding supply revision 2");
    if (supplyRevision_ >= 1)
        for (const char* key : {"supplyCalibreExponent", "supplyReferenceCalibreMm", "supplyReferenceFlowMlPerMin",
                                "supplyReferencePressureMmHg"})
            if (!std::isfinite(number(key)) || !(number(key) > 0.))
                throw std::invalid_argument(std::string("PHYSICS_SCENE_INVALID: ") + key);
    build_segments();
}

double Fluid::number(const char* key) const {
    if (input_) {
        for (const auto& [k, v] : input_->numbers)
            if (k == key) return v;
    }
    return lookup(defaults(), key, std::numeric_limits<double>::quiet_NaN());
}

void Fluid::set_solve_revision(int revision) {
    if (revision != 0 && revision != 1) throw std::invalid_argument("PHYSICS_FLUID_INVALID: solve revision");
    solveRevision_ = noWarm_ ? 0 : revision;
    steadyHold_ = false;   // a carried pool was solved under the old start; the next tick solves it again
    steadyTicks_ = 0;
    switchedCells_.clear();
    rest_ = false;
}

void Fluid::set_steady_revision(int revision) {
    if (revision != 0 && revision != 1) throw std::invalid_argument("PHYSICS_FLUID_INVALID: steady revision");
    steadyRevision_ = noHold_ ? 0 : revision;
    steadyHold_ = false;
    steadyTicks_ = 0;
    signature_.clear();
    rest_ = false;
}

void Fluid::build_segments() {
    segments_.clear();
    segmentOf_.clear();
    segmentCells_.clear();
    const auto& labels = scene_->labels();
    if (input_) {
        for (const auto& s : input_->segments) {
            const auto index = static_cast<std::int32_t>(segments_.size());
            segments_.push_back({s.id, s.kind, s.calibreMm, s.lengthMm});
            auto cells = s.cells;   // sorted here: the supply graph looks cells up by bisection
            std::sort(cells.begin(), cells.end());
            cells.erase(std::unique(cells.begin(), cells.end()), cells.end());
            segmentCells_.push_back(std::move(cells));
            for (auto c : s.cells) segmentOf_.emplace(c, index);
        }
    }
    // Vessel-label cells no segment covers: one segment per 6-connected component, calibre one cell (the grid floor),
    // length from its volume over the lumen area.
    if (!input_ || input_->vesselLabels.empty()) return;
    std::unordered_map<std::uint16_t, std::int32_t> kind;
    for (const auto& [label, k] : input_->vesselLabels) kind[label] = k;
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto sp = scene_->spacing();
    const double floor = std::min({sp.x, sp.y, sp.z});
    const Geometry& geo = *geo_;
    const auto n = static_cast<std::int64_t>(labels.size());
    for (std::int64_t c = 0; c < n; ++c) {
        const auto label = labels[static_cast<std::size_t>(c)];
        if (!label || !kind.count(label) || segmentOf_.count(c)) continue;
        const auto index = static_cast<std::int32_t>(segments_.size());
        std::deque<std::int64_t> queue{c};
        segmentOf_.emplace(c, index);
        std::int64_t count = 0;
        std::vector<std::int64_t> members;
        while (!queue.empty()) {
            const auto at = queue.front();
            queue.pop_front();
            ++count;
            members.push_back(at);
            const std::int64_t ijk[3] = {at / stride[0], (at / stride[1]) % shape[1], at % shape[2]};
            for (int ax = 0; ax < 3; ++ax)
                for (int sgn : {-1, 1}) {
                    const auto q = ijk[ax] + sgn;
                    if (q < 0 || q >= shape[ax]) continue;
                    const auto nb = at + sgn * stride[ax];
                    if (labels[static_cast<std::size_t>(nb)] != label || segmentOf_.count(nb)) continue;
                    segmentOf_.emplace(nb, index);
                    queue.push_back(nb);
                }
        }
        const double area = M_PI * floor * floor / 4.;
        segments_.push_back({"label-" + std::to_string(label) + "-cell-" + std::to_string(c), kind[label], floor,
                             std::max(floor, count * geo.cellMm3 / area)});
        std::sort(members.begin(), members.end());
        segmentCells_.push_back(std::move(members));
    }
}

#include "fluid_archive.hpp"

#include "fluid_volume.hpp"

void Fluid::set_vessel_pressure_override(std::int32_t segment, double pa) {
    if (std::isnan(pa)) pressureOverride_.erase(segment);
    else pressureOverride_[segment] = pa;
    rest_ = false;
}

void Fluid::add_damage(const std::vector<std::int64_t>& cells, double omega) {
    for (auto c : cells) damage_[c] += omega;
    rest_ = false;
}

// The surface of the liquid standing over a cell: up its column while the column is full (its own surface when not).
double Fluid::surface_over(World& world, std::int64_t cell) const {
    const auto* grid = world.find<MaterialGrid>();
    const Geometry& geo = *geo_;
    for (int guard = 0; guard < 4096; ++guard) {
        const auto here = liquid_.find(cell);
        if (here == liquid_.end() || double(sum(here->second)) < .999 * double(cap(*grid, cell))) break;
        auto u = grid->index(cell);
        u[geo.upAxis] += geo.upSign;
        if (u[geo.upAxis] < 0 || u[geo.upAxis] >= geo.shape[geo.upAxis]) break;
        const auto above = grid->cell_of(u[0], u[1], u[2]);
        if (!liquid_.count(above)) break;
        cell = above;
    }
    return head(world, cell);
}

// --- vessels ------------------------------------------------------------------------------------------------------------
double Fluid::vessel_pressure(const World&, std::int32_t segment, Vec3) const {
    const auto over = pressureOverride_.find(segment);
    if (over != pressureOverride_.end()) return over->second;
    const std::int32_t kind = segment >= 0 && segment < std::int32_t(segments_.size()) ? segments_[segment].kind : 0;
    // UNKNOWN takes the arterial pressure (declared).
    const double mmhg = kind == 2 ? number("venousPressureMmHg") : number("arterialPressureMmHg");
    const Geometry& geo = *geo_;
    const Vec3 heart_to_site{number("heartToSiteXMm"), number("heartToSiteYMm"), number("heartToSiteZMm")};
    const double height_m = -dot(geo.down, heart_to_site) * 1e-3;   // the site above the heart along gravity
    return mmhg * MMHG_PA - number("bloodDensityKgPerM3") * geo.g * height_m;
}

double Fluid::calibre_of(const World& world, const Wound& w) const {
    if (const auto* vessels = world.find<Vessels>()) return vessels->calibre(w);
    const auto sp = scene_->spacing();
    return w.segment >= 0 ? segments_[w.segment].calibreMm : std::min({sp.x, sp.y, sp.z});
}

void Fluid::open_wounds(World& world) {
    const auto* cutting = world.find<Cutting>();
    const auto* grid = world.find<MaterialGrid>();
    if (!cutting || !grid) return;
    std::set<std::int64_t> known;
    for (const auto& w : wounds_) known.insert(w.cells.begin(), w.cells.end());
    const double join = number("woundJoinMm");
    for (auto cell : cutting->vessel_cut()) {
        if (known.count(cell)) continue;
        const auto found = segmentOf_.find(cell);
        const std::int32_t segment = found == segmentOf_.end() ? -1 : found->second;
        const auto ijk = grid->index(cell);
        const Vec3 p = scene_->to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])});
        Wound* into = nullptr;
        for (auto& w : wounds_)
            if (w.segment == segment && !w.sealed && norm(w.rest - p) <= join) { into = &w; break; }
        if (!into) {
            Wound w;
            w.id = static_cast<std::int32_t>(wounds_.size() + 1);
            w.segment = segment;
            w.position = p;
            wounds_.push_back(w);
            into = &wounds_.back();
        }
        into->cells.insert(std::lower_bound(into->cells.begin(), into->cells.end(), cell), cell);
        Vec3 centre{};
        for (auto c : into->cells) {
            const auto q = grid->index(c);
            centre = centre + scene_->to_ras({double(q[0]), double(q[1]), double(q[2])});
        }
        into->rest = centre * (1. / double(into->cells.size()));
        known.insert(cell);
        woundsDirty_ = true;
        supplyValid_ = false;
    }
    // Opening: cleared sub-samples of the wound's cells times the sub-sample face, at most the lumen.
    const auto sp = scene_->spacing();
    const double s2 = std::pow(std::min({sp.x, sp.y, sp.z}) / GRID_N, 2.);
    for (auto& w : wounds_) {
        std::int64_t cleared = 0;
        for (auto c : w.cells) cleared += popcount(grid->rest_mask(c) & ~grid->mask(c));
        const double calibre = calibre_of(world, w);
        w.openingMm2 = std::min(M_PI * calibre * calibre / 4., double(std::max<std::int64_t>(1, cleared)) * s2);
    }
}

// --- the tick -----------------------------------------------------------------------------------------------------------
void Fluid::after_hands(World& world, double dt) { electrodes(world, dt); }

void Fluid::after_families(World& world, double dt) {
    const double t0 = now_ms();
    timing_ = Timing();
    trace_.clear();
    if (!world.find<MaterialGrid>()) return;
    for (auto& h : hands_) h.aspiratedMm3 = h.irrigatedMm3 = h.suctionFlowMm3PerS = h.submergedShare = h.vacuumPa = 0.;
    update_region(world);
    const double w0 = now_ms();
    open_wounds(world);
    timing_.openWoundsMs = now_ms() - w0;
    const double c0x = now_ms();
    coagulation(world, dt);
    timing_.coagulationMs = now_ms() - c0x;
    std::vector<std::int64_t> displaced;
    const double d0 = now_ms();
    solids(world, &displaced);
    const auto solidCount = displaced.size();
    deformation(world, &displaced);
    timing_.deformMs = now_ms() - d0;
    // Settle solid intrusion first, while all searches share the swept geometry.
    sys_->routing = false;
    for (std::size_t i = 0; i < solidCount; ++i) settle_excess(world, displaced[i]);
    sys_->passages.clear();
    for (std::size_t i = solidCount; i < displaced.size(); ++i)
        if (!sys_->previous.count(displaced[i])) settle_excess(world, displaced[i]);
    sys_->previous.clear();
    timing_.displacementMs = now_ms() - d0;
    // Wound positions follow the tissue (the soft family's displacement of the rest point).
    const double p0 = now_ms();
    if (const auto* vessels = world.find<Vessels>()) {
        for (auto& w : wounds_) {
            const Vec3 p = w.rest + (w.cells.empty() ? Vec3{} : vessels->shift(w.cells[w.cells.size() / 2]));
            if (norm(p - w.position) > 0.) woundsDirty_ = true;
            w.position = p;
        }
    } else if (const auto* soft = world.find<Soft>()) {
        for (auto& w : wounds_) {
            Vec3 u{};
            for (std::size_t r = 0; r < soft->region_count() && !any_nonzero(u); ++r)
                u = soft->displacement_at(static_cast<int>(r), {w.rest})[0];
            const Vec3 p = w.rest + u;
            if (norm(p - w.position) > 0.) woundsDirty_ = true;
            w.position = p;
        }
    } else {
        for (auto& w : wounds_) w.position = w.rest;
    }
    for (auto& w : wounds_)
        if (!w.sealed) w.openedSeconds += dt;
    timing_.positionsMs = now_ms() - p0;
    const bool revisionMoved = world.find<MaterialGrid>()->revision() != restRevision_;
    const Geometry& geo = *geo_;
    bool active = !rest_ || revisionMoved || !displaced.empty();
    // Sources and sinks this tick (a driven hand with a flow or a vacuum, a wound that flows) keep the field awake.
    bool handsDrive = false;
    for (int slot = LEFT; slot <= RIGHT; ++slot) handsDrive |= drives_liquid(world, slot);
    const bool woundsOpen = std::any_of(wounds_.begin(), wounds_.end(), [](const Wound& w) { return !w.sealed; });
    // F7 item 3. A wound that flows nothing is not a source: only a flowing wound keeps a field that would otherwise rest
    // awake (reference path ``fluid-wounds-awake`` keeps the old rule, any unsealed wound). A zero step of the bleeding
    // pass writes the reports (pressures, flow) exactly as the substep of an awake tick would, and books nothing, so a
    // wound that sleeps reports the same bytes it reported when the field ran.
    bool flowing = woundsOpen;
    if (woundsOpen && !woundsAwake_ && !handsDrive && !active) {
        bool ignored = false;
        bleeding(world, 0., &ignored);
        flowing = std::any_of(wounds_.begin(), wounds_.end(), [](const Wound& w) { return !w.sealed && w.flowMm3PerS > 0.; });
    }
    bool sourcing = handsDrive || flowing;
    if (steadyHold_) {
        if (!active && !handsDrive && flowing && heldTicks_ < HOLD_TICKS_MAX && signature_matches(wound_signature(world))) {
            hold_tick(world, dt, t0);
            return;
        }
        steadyWake_ = (rest_ ? 0 : 1) | (revisionMoved ? 2 : 0) | (displaced.empty() ? 0 : 4) | (handsDrive ? 8 : 0) | (flowing ? 0 : 16) |
                      (signature_matches(wound_signature(world)) ? 0 : 32) | (heldTicks_ < HOLD_TICKS_MAX ? 0 : 64);
        steadyHold_ = false;
        steadyTicks_ = 0;
        heldTicks_ = 0;
        windowBase_.clear();
    }
    if (!active && !sourcing) {
        touched_.clear();
        timing_.skipped = true;
        timing_.ms = now_ms() - t0;
        annotate(world);
        return;
    }
    // The entry window starts from the liquid as the first quiet tick finds it. A tool or body entering or leaving the pool
    // (``solidCount``) is an event; the tissue wall's own intrusion is judged by what it does to the cells.
    const bool steadyCandidate = steadyRevision_ >= 1 && woundsOpen && !handsDrive && solidCount == 0 && !revisionMoved;
    if (steadyCandidate && windowBase_.empty()) {
        start_window();
        steadyTicks_ = 0;
    }
    int substeps = forcedSubsteps_;
    if (substeps <= 0) {
        const double v = velocity_;
        const auto sp = scene_->spacing();
        const double cell = std::min({sp.x, sp.y, sp.z});
        const double cfl = number("frontCfl");
        substeps = v > 0. ? static_cast<int>(std::ceil(dt * v / (cfl * cell))) : 1;
        substeps = std::clamp(substeps, 1, static_cast<int>(number("maxSubsteps"))) * refinement_;
    }
    const double h = dt / substeps;
    bool moved = false;
    double vmax = 0.;
    const bool transport = geo.g > 0.;
    const double graphStart = now_ms();
    if (transport) begin_system(world);
    timing_.graphMs = now_ms() - graphStart;
    // Displacement (including the unbounded swept-solid search) is complete.
    sys_->routing = sys_->cacheSources && substeps > 1;
    if (sys_->routing)
        for (auto& route : sys_->routes) route.queue.clear();
    for (int i = 0; i < substeps; ++i) {
        bool changed = false;
        const double s0 = now_ms();
        sources(world, h, &changed);
        timing_.sourcesMs += now_ms() - s0;
        // Suction is a sink inside the transport: the pressure field brings the flow to the mouth.
        std::vector<Sink> sinks;
        for (int slot = LEFT; slot <= RIGHT; ++slot) suction(world, slot, h, &sinks);
        double velocity = 0.;
        if (transport && !liquid_.empty()) changed |= step(world, h, &velocity, &sinks);
        else for (const auto& sink : sinks) draw(world, sink, &changed);
        vmax = std::max(vmax, velocity);
        moved |= changed;
    }
    sys_->routing = false;
    if (transport) end_system();
    timing_.substeps = substeps;
    velocity_ = vmax;
    // The last evaluation of each wound says whether it still flows (the old rule: any unsealed wound does).
    const bool flowingEnd = woundsOpen && (woundsAwake_ || std::any_of(wounds_.begin(), wounds_.end(), [](const Wound& w) {
                                               return !w.sealed && w.flowMm3PerS > 0.;
                                           }));
    sourcing = handsDrive || flowingEnd;
    rest_ = !moved && !sourcing;
    restRevision_ = world.find<MaterialGrid>()->revision();
    if (steadyRevision_ >= 1) {
        bool quiet = steadyCandidate && flowingEnd;
        steadyWhy_ = (steadyCandidate ? 0 : 1) | (flowingEnd ? 0 : 2);
        auto now = wound_signature(world);
        const bool sameSignature = signature_matches(now);
        if (!sameSignature) steadyWhy_ |= 32;
        quiet = quiet && sameSignature;
        signature_ = std::move(now);
        if (!quiet) {
            steadyTicks_ = 0;
            windowBase_.clear();
        } else if (++steadyTicks_ >= STEADY_TICKS) {
            if (window_steady()) {
                steadyHold_ = true;
                heldTicks_ = 0;
                windowBase_.clear();
                rest_ = true;
            } else {   // the next window starts where this one ended
                steadyWhy_ |= 64;
                steadyTicks_ = 0;
                start_window();
            }
        }
    }
    remember_resting_field(world);
    const double c0 = now_ms();
    couple_immersion(world);
    timing_.coupleMs = now_ms() - c0;
    annotate(world);
    timing_.ms = now_ms() - t0;
}

// The liquid and the blood booked at the start of an entry window.
void Fluid::start_window() {
    windowBase_.clear();
    windowBase_.reserve(liquid_.size());
    for (const auto& [cell, q] : liquid_) windowBase_.push_back({cell, q});
    windowBled_ = sum(ledger_.bled);
}

// The entry window's test: against the liquid at the START of the window, every cell moved by at most WINDOW_CELL_QUANTA in every
// species, and every connected pool (cells of the union of both states joined across faces) gained or lost at most the larger of
// WINDOW_POOL_FLOOR_QUANTA and WINDOW_POOL_FRACTION of what bled in during the window, all species together. A trickle into a wide
// cavity, a pool draining while another fills and blood washing irrigant out of a pool all fail it.
bool Fluid::window_steady() const {
    if (windowBase_.empty() && !liquid_.empty()) return false;
    // the union of the cells of both states, ascending, with the change of each
    std::vector<std::int64_t> cells;
    std::vector<std::int64_t> change;
    cells.reserve(windowBase_.size() + liquid_.size());
    auto a = windowBase_.begin();
    auto b = liquid_.begin();
    while (a != windowBase_.end() || b != liquid_.end()) {
        const bool takeA = b == liquid_.end() || (a != windowBase_.end() && a->first <= b->first);
        const bool takeB = a == windowBase_.end() || (b != liquid_.end() && b->first <= a->first);
        Quanta before{}, after{};
        std::int64_t cell;
        if (takeA && takeB) { cell = a->first; before = a->second; after = b->second; ++a; ++b; }
        else if (takeA) { cell = a->first; before = a->second; ++a; }
        else { cell = b->first; after = b->second; ++b; }
        for (int k = 0; k < SPECIES; ++k)
            if (std::llabs(after[k] - before[k]) > WINDOW_CELL_QUANTA) return false;
        cells.push_back(cell);
        change.push_back(sum(after) - sum(before));
    }
    // connected pools by union-find over face neighbours present in the union
    const Geometry& geo = *geo_;
    std::vector<std::int32_t> parent(cells.size());
    for (std::size_t i = 0; i < parent.size(); ++i) parent[i] = static_cast<std::int32_t>(i);
    const auto find = [&](std::int32_t i) {
        while (parent[static_cast<std::size_t>(i)] != i) {
            parent[static_cast<std::size_t>(i)] = parent[static_cast<std::size_t>(parent[static_cast<std::size_t>(i)])];
            i = parent[static_cast<std::size_t>(i)];
        }
        return i;
    };
    for (std::size_t i = 0; i < cells.size(); ++i)
        for (int ax = 0; ax < 3; ++ax) {
            const auto coordinate = (cells[i] / geo.stride[ax]) % geo.shape[ax];
            if (coordinate + 1 >= geo.shape[ax]) continue;
            const auto neighbour = std::lower_bound(cells.begin(), cells.end(), cells[i] + geo.stride[ax]);
            if (neighbour == cells.end() || *neighbour != cells[i] + geo.stride[ax]) continue;
            parent[static_cast<std::size_t>(find(static_cast<std::int32_t>(i)))] =
                find(static_cast<std::int32_t>(neighbour - cells.begin()));
        }
    std::map<std::int32_t, std::int64_t> pool;
    for (std::size_t i = 0; i < cells.size(); ++i) pool[find(static_cast<std::int32_t>(i))] += change[i];
    const double allowed = std::max<double>(double(WINDOW_POOL_FLOOR_QUANTA),
                                            WINDOW_POOL_FRACTION * double(sum(ledger_.bled) - windowBled_));
    for (const auto& [root, total] : pool)
        if (double(std::llabs(total)) > allowed) return false;
    return true;
}

// What the steady hold watches of each wound: whether it is sealed, how many cells it has, where its blood enters and its flow.
std::vector<Fluid::WoundSignature> Fluid::wound_signature(World& world) const {
    std::vector<WoundSignature> out;
    out.reserve(wounds_.size());
    for (const auto& w : wounds_) {
        WoundSignature g;
        g.sealed = w.sealed;
        g.cells = static_cast<std::int64_t>(w.cells.size());
        g.flow = w.flowMm3PerS;
        g.outlet = w.sealed ? -1 : open_cell_near(world, w.position);
        out.push_back(g);
    }
    return out;
}

bool Fluid::signature_matches(const std::vector<WoundSignature>& now) const {
    if (now.size() != signature_.size()) return false;
    for (std::size_t i = 0; i < now.size(); ++i) {
        const auto& a = now[i];
        const auto& b = signature_[i];
        if (a.sealed != b.sealed || a.cells != b.cells || a.outlet != b.outlet) return false;
        if (std::fabs(a.flow - b.flow) > STEADY_FLOW_TOLERANCE * std::fabs(b.flow)) return false;
    }
    return true;
}

// The soft family's field the resting deformation pass compares against (the same bytes decide the next tick's skip).
void Fluid::remember_resting_field(World& world) {
    if (!rest_ || deformEpoch_ != liquidEpoch_) return;
    if (const auto* soft = world.find<Soft>()) {
        sys_->restingField.resize(sys_->contactAt.size());
        for (std::size_t r = 0; r < sys_->contactAt.size(); ++r)
            if (!sys_->contactAt[r].empty()) sys_->restingField[r] = soft->field(static_cast<int>(r));
    }
}

// A tick of the steady hold: the wounds bleed (flow, carry and the ledger as in an awake tick), the pool is carried and what
// entered it is booked as spilled in the same substep (``bleeding`` does it while ``holding_``); no transport runs.
void Fluid::hold_tick(World& world, double dt, double t0) {
    int substeps = forcedSubsteps_;
    if (substeps <= 0) {
        const auto sp = scene_->spacing();
        const double cell = std::min({sp.x, sp.y, sp.z});
        substeps = velocity_ > 0. ? static_cast<int>(std::ceil(dt * velocity_ / (number("frontCfl") * cell))) : 1;
        substeps = std::clamp(substeps, 1, static_cast<int>(number("maxSubsteps"))) * refinement_;
    }
    const double h = dt / substeps;
    holding_ = true;
    bool changed = false;
    for (int i = 0; i < substeps; ++i) bleeding(world, h, &changed);
    holding_ = false;
    touched_.clear();
    timing_.substeps = substeps;
    timing_.skipped = true;
    timing_.steady = true;
    ++heldTicks_;
    restRevision_ = world.find<MaterialGrid>()->revision();
    remember_resting_field(world);
    couple_immersion(world);
    annotate(world);
    timing_.ms = now_ms() - t0;
}

void Fluid::couple_immersion(World& world) {
    auto* soft = world.find<Soft>();
    const auto* grid = world.find<MaterialGrid>();
    if (!soft || !grid) return;
    if (liquidEpoch_ == coupledEpoch_ && grid->revision() == coupledRevision_) return;
    coupledEpoch_ = liquidEpoch_;
    coupledRevision_ = grid->revision();
    if (coupled_.size() != soft->region_count()) coupled_.resize(soft->region_count(), 0);
    const bool csf = ledger_.declared[CSF] > 0;
    for (std::size_t r = 0; r < soft->region_count(); ++r) {
        if (!(soft->region_input(static_cast<int>(r)).immersionDensityKgPerM3 > 0.)) continue;
        if (!csf && !coupled_[r]) continue;   // never couples: no scan
        const double f = submerged_fraction(world, static_cast<int>(r));
        // Only CSF the start declared (a labelled CSF space) is the region's own fluid: irrigant in a cavity of a start
        // without one does not take the declared buoyancy away.
        if (f > 0. && csf) coupled_[r] = 1;
        if (!coupled_[r]) continue;
        const double now = soft->submerged_fraction(static_cast<int>(r));
        if ((f == 0.) != (now == 0.) || std::fabs(f - now) >= 1e-3) soft->set_submerged_fraction(static_cast<int>(r), f);
    }
}

#include "fluid_instruments.hpp"

#include "fluid_vessels.hpp"

// The liquid standing over ``at`` (whose nearest open cell is ``cell``), a tool pressing within one sub-sample of it and a clip.
double Fluid::back_pressure(World& world, Vec3 at, std::int64_t cell, double* contact_pa) const {
    const Geometry& geo = *geo_;
    const auto* contact = world.find<Contact>();
    const auto sp = scene_->spacing();
    const double sub = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    double depth = 0.;
    if (cell >= 0 && liquid_.count(cell)) depth = std::max(0., surface_over(world, cell) + dot(geo.down, at));
    double pressed = 0.;
    if (contact) {
        for (int slot = LEFT; slot <= RIGHT; ++slot) {
            if (!world.hands().hand[slot].inserted) continue;
            const double f = norm(contact->hand(slot).force);
            if (!(f > 0.)) continue;
            for (const auto& cap : world.posed_tool(slot))
                if (segment_distance(at, cap.a, cap.b) <= cap.radius + sub) {
                    pressed = std::max(pressed, f / (M_PI * cap.radius * cap.radius) * 1e6);
                    break;
                }
        }
    }
    if (const auto* grips = world.find<Grasp>()) pressed += grips->clamp_pressure_pa(at);
    *contact_pa = pressed;
    return number("bloodDensityKgPerM3") * geo.g * depth * 1e-3 + pressed;
}

void Fluid::bleed_stumps(World& world, Vessels& vessels, double h, bool* changed) {
    auto& stumps = vessels.stumps(world, wounds_);
    std::vector<std::int64_t> outlet;
    for (auto& s : stumps) {
        outlet.push_back(open_cell_near(world, s.position));
        s.backPa = back_pressure(world, s.position, outlet.back(), &s.contactPa);
    }
    vessels.solve();
    const double half = number("clotHalfTimeS");
    for (auto& w : wounds_) {
        w.flowMm3PerS = w.flowLowMm3PerS = w.flowHighMm3PerS = w.backPa = w.contactPa = 0.;
        w.vesselPa = vessel_pressure(world, w.segment, w.position);
        w.calibreUnknown = false;
    }
    for (std::size_t k = 0; k < stumps.size(); ++k) {
        auto& s = stumps[k];
        auto& w = wounds_[std::size_t(s.wound)];
        if (half > 0.) for (auto* q : {&s.flowMm3PerS, &s.flowLow, &s.flowHigh}) *q *= std::exp2(-w.openedSeconds / half);
        w.flowMm3PerS += s.flowMm3PerS;
        w.flowLowMm3PerS += s.flowLow;
        w.flowHighMm3PerS += s.flowHigh;
        w.calibreUnknown |= vessels.nodes()[std::size_t(s.node)].floored;
        w.vesselPa = k == 0 || stumps[k - 1].wound != s.wound ? s.pressurePa : std::max(w.vesselPa, s.pressurePa);
        w.backPa = std::max(w.backPa, s.backPa);
        w.contactPa = std::max(w.contactPa, s.contactPa);
        if (!(s.flowMm3PerS > 0.)) { s.carry = 0.; continue; }
        const double want = s.flowMm3PerS * h / quantum_mm3_ + s.carry;
        const auto n = static_cast<std::int64_t>(std::floor(want));
        s.carry = want - double(n);
        if (n <= 0) continue;
        Quanta add{};
        add[BLOOD] = n;
        ledger_.bled[BLOOD] += n;
        w.outflowQuanta += n;
        if (holding_) ledger_.spilled[BLOOD] += n;
        else deposit(world, outlet[k], add);
        *changed = true;
    }
    woundsDirty_ = true;
}

void Fluid::bleeding(World& world, double h, bool* changed) {
    if (wounds_.empty()) return;
    if (auto* vessels = world.find<Vessels>()) { bleed_stumps(world, *vessels, h, changed); return; }
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    const auto* contact = world.find<Contact>();
    const double rho_b = number("bloodDensityKgPerM3"), mu_b = number("bloodViscosityPaS");
    const double half = number("clotHalfTimeS");
    const auto sp = scene_->spacing();
    const double sub = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    std::vector<std::int64_t> outlet(wounds_.size(), -1);
    std::vector<double> back;
    const bool networked = supplyRevision_ == 2;
    for (int pass = networked ? 0 : 1; pass < 2; ++pass)
    for (auto& w : wounds_) {
        const auto index = static_cast<std::size_t>(&w - wounds_.data());
        if (networked && pass == 1) {
            // Revision 2: the flows were solved together (network_flows) from every wound's back-pressure of this substep.
            const double q0 = w.flowMm3PerS;
            double q = q0;
            if (half > 0.) q *= std::exp2(-w.openedSeconds / half);
            w.flowMm3PerS = q;
            if (!(q > 0.)) { w.carry = 0.; continue; }
            const double want = q * h / quantum_mm3_ + w.carry;
            const auto n = static_cast<std::int64_t>(std::floor(want));
            w.carry = want - double(n);
            if (n <= 0) continue;
            Quanta add{};
            add[BLOOD] = n;
            ledger_.bled[BLOOD] += n;
            w.outflowQuanta += n;
            if (holding_) ledger_.spilled[BLOOD] += n;   // F7: the carried pool passes it on
            else deposit(world, outlet[index], add);
            woundsDirty_ = true;
            *changed = true;
            continue;
        }
        w.vesselPa = vessel_pressure(world, w.segment, w.position);
        const auto cell = open_cell_near(world, w.position);
        double depth = 0.;
        if (cell >= 0 && liquid_.count(cell)) depth = std::max(0., surface_over(world, cell) + dot(geo.down, w.position));
        double contact_pa = 0.;
        if (contact) {
            for (int slot = LEFT; slot <= RIGHT; ++slot) {
                if (!world.hands().hand[slot].inserted) continue;
                const double f = norm(contact->hand(slot).force);
                if (!(f > 0.)) continue;
                for (const auto& cap : world.posed_tool(slot))
                    if (segment_distance(w.position, cap.a, cap.b) <= cap.radius + sub) {
                        contact_pa = std::max(contact_pa, f / (M_PI * cap.radius * cap.radius) * 1e6);
                        break;
                    }
            }
        }
        if (const auto* grips = world.find<Grasp>()) contact_pa += grips->clamp_pressure_pa(w.position);
        w.contactPa = contact_pa;
        w.backPa = rho_b * geo.g * depth * 1e-3 + contact_pa;
        if (networked) {   // pass 0: the pressures and outlets of every wound, then one solve
            outlet[index] = cell;
            back.push_back(w.backPa);
            if (index + 1 == wounds_.size()) {
                network(world);
                network_flows(back);
            }
            continue;
        }
        const double calibre = w.segment >= 0 ? segments_[w.segment].calibreMm : std::min({sp.x, sp.y, sp.z});
        const double length = w.segment >= 0 ? segments_[w.segment].lengthMm : calibre;
        double q = 0.;
        if (!w.sealed && supplyRevision_ == 1) {
            if (!supplyValid_) supply(world);
            q = supplied_flow(w, static_cast<std::size_t>(&w - wounds_.data()), w.vesselPa - w.backPa);
        } else if (!w.sealed) {
            q = pressure_flow(w.vesselPa - w.backPa, mu_b, rho_b, calibre, length, w.openingMm2, number("entranceLossK"));
        }
        if (half > 0.) q *= std::exp2(-w.openedSeconds / half);   // assumed-research clotting, off by default
        w.flowMm3PerS = q;
        if (!(q > 0.)) {
            w.carry = 0.;
            continue;
        }
        const double want = q * h / quantum_mm3_ + w.carry;
        const auto n = static_cast<std::int64_t>(std::floor(want));
        w.carry = want - double(n);
        if (n <= 0) continue;
        Quanta add{};
        add[BLOOD] = n;
        ledger_.bled[BLOOD] += n;
        w.outflowQuanta += n;
        if (holding_) ledger_.spilled[BLOOD] += n;
        else deposit(world, cell, add);
        woundsDirty_ = true;
        *changed = true;
    }
    (void)grid;
}

// --- transport ----------------------------------------------------------------------------------------------------------
// The tick's system: the wet cells and the open in-region cells a front can reach from them (their face neighbours),
// grown as liquid reaches new cells during the tick. Built from the state at the start of every active tick (node order:
// the wet cells ascending, then growth in a fixed order), so a restored world builds the same system.
Fluid::~Fluid() = default;

#include "fluid_solver.hpp"

#include "fluid_solids.hpp"

#include "fluid_heat.hpp"

void Fluid::annotate(World& world) {
    auto& outcomes = world.pending().outcomes;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& h = hands_[static_cast<std::size_t>(slot)];
        for (auto it = outcomes.rbegin(); it != outcomes.rend(); ++it) {
            if (it->slot != slot_name(slot)) continue;
            if (it->status == "refused") break;
            it->aspiratedMm3 = h.aspiratedMm3;
            it->irrigatedMm3 = h.irrigatedMm3;
            it->liquidChanged = h.aspiratedMm3 > 0. || h.irrigatedMm3 > 0.;
            const auto& hand = world.hands().hand[slot];
            const auto* entry = scene_->instrument(hand.instrument);
            if (it->operation == "apply" && hand.inserted && entry && it->effectReason.empty()) {
                if (entry->effect == "suction" && entry->shape.suctionMouth && !it->liquidChanged)
                    it->effectReason = h.submergedShare > 0. ? "NO_LIQUID_ASPIRATED" : "NO_LIQUID_AT_MOUTH";
                if (entry->effect == "coagulate") {
                    it->electricalJ = h.electricalJ;
                    if (!h.electricalJ) it->effectReason = "NO_ELECTRODE_HEAT_DELIVERED";
                }
            }
            break;
        }
    }
}

// The share of a soft region's surface open to the tracked region that liquid covers: over the faces between the
// region's retained cells and open in-region cells, weighted by their open sub-sample pairs, the liquid fill of the
// open side (stage 5; the soft family's buoyancy would follow it through a fractional immersion setter).
double Fluid::submerged_fraction(World& world, int soft_region) const {
    const auto* soft = world.find<Soft>();
    const auto* grid = world.find<MaterialGrid>();
    if (!soft || !grid || soft_region < 0 || soft_region >= static_cast<int>(soft->region_count())) return 0.;
    const auto& labels = soft->region_input(soft_region).labels;
    std::array<std::int64_t, 6> box = declared_;
    if (auto_[0] <= auto_[1]) {
        std::array<std::int64_t, 6> grown = auto_;
        for (int a = 0; a < 3; ++a) { grown[2 * a] -= pad_; grown[2 * a + 1] += pad_; }
        if (box[0] > box[1]) box = grown;
        else for (int a = 0; a < 3; ++a) {
            box[2 * a] = std::min(box[2 * a], grown[2 * a]);
            box[2 * a + 1] = std::max(box[2 * a + 1], grown[2 * a + 1]);
        }
    }
    if (box[0] > box[1]) return 0.;
    const Geometry& geo = *geo_;
    for (int a = 0; a < 3; ++a) {
        box[2 * a] = std::max<std::int64_t>(0, box[2 * a]);
        box[2 * a + 1] = std::min<std::int64_t>(geo.shape[a] - 1, box[2 * a + 1]);
    }
    double faces = 0., covered = 0.;
    for (auto i = box[0]; i <= box[1]; ++i)
        for (auto j = box[2]; j <= box[3]; ++j)
            for (auto k = box[4]; k <= box[5]; ++k) {
                const auto cell = grid->cell_of(i, j, k);
                const auto mask = tissue(*grid, cell);
                if (!mask || !std::binary_search(labels.begin(), labels.end(), grid->label(cell))) continue;
                const std::array<std::int64_t, 3> ijk{i, j, k};
                for (int ax = 0; ax < 3; ++ax)
                    for (int sgn : {-1, 1}) {
                        auto q3 = ijk;
                        q3[ax] += sgn;
                        if (q3[ax] < box[2 * ax] || q3[ax] > box[2 * ax + 1]) continue;
                        const auto nb = cell + sgn * geo.stride[ax];
                        const auto open = open_mask(*grid, nb);
                        const std::uint64_t mine = mask & geo.layer[ax][sgn > 0 ? 3 : 0];
                        const std::uint64_t theirs = open & geo.layer[ax][sgn > 0 ? 0 : 3];
                        const int shift = 3 * geo.subStride[ax];
                        const int pairs = popcount(mine & (sgn > 0 ? theirs << shift : theirs >> shift));
                        if (!pairs) continue;
                        const auto capacity = cap(*grid, nb);
                        const auto it = liquid_.find(nb);
                        const double fill = it == liquid_.end() || !capacity ? 0.
                                            : std::min(1., double(sum(it->second)) / double(capacity));
                        faces += pairs;
                        covered += pairs * fill;
                    }
            }
    return faces > 0. ? covered / faces : 0.;
}

// --- publication --------------------------------------------------------------------------------------------------------
void Fluid::publish(World&, Publication& out, std::uint64_t revision, bool full) {
    const double start = now_ms();
    std::vector<std::int64_t> keys;
    std::vector<double> vol, sp;
    if (!sys_->referenceLookups) {
        const auto count = full || !published_ ? liquid_.size() : std::min(dirty_.size(), liquid_.size());
        keys.reserve(count);
        vol.reserve(count);
        sp.reserve(SPECIES * count);
    }
    const auto emit = [&](std::int64_t cell, const Quanta& current) {
        const auto& q = sys_->referenceLookups ? liquid_.at(cell) : current;
        keys.push_back(cell);
        vol.push_back(double(sum(q)) * quantum_mm3_);
        for (int s = 0; s < SPECIES; ++s) sp.push_back(double(q[s]) * quantum_mm3_);
    };
    if (full || !published_) {
        for (const auto& [cell, q] : liquid_) emit(cell, q);
        out.replace(FIELD_FLUID, RowType::F64, 1, keys.data(), vol.data(), keys.size(), revision);
        out.replace(FIELD_FLUID_SPECIES, RowType::F64, 3, keys.data(), sp.data(), keys.size(), revision);
        dirty_.clear();
    } else if (!dirty_.empty()) {
        std::vector<std::int64_t> gone;
        for (auto cell : dirty_) {
            const auto held = liquid_.find(cell);
            if (held == liquid_.end()) gone.push_back(cell);
            else emit(cell, held->second);
        }
        out.upsert(FIELD_FLUID, RowType::F64, 1, keys.data(), vol.data(), keys.size(), revision);
        out.upsert(FIELD_FLUID_SPECIES, RowType::F64, 3, keys.data(), sp.data(), keys.size(), revision);
        out.erase(FIELD_FLUID, RowType::F64, 1, gone.data(), gone.size(), revision);
        out.erase(FIELD_FLUID_SPECIES, RowType::F64, 3, gone.data(), gone.size(), revision);
        dirty_.clear();
    }
    if (full || !published_ || woundsDirty_) {
        std::vector<std::int64_t> keys;
        std::vector<double> rows;
        for (const auto& w : wounds_) {
            keys.push_back(w.id);
            const double kind = w.segment >= 0 ? double(segments_[w.segment].kind) : 0.;
            rows.insert(rows.end(), {w.position.x, w.position.y, w.position.z, w.flowMm3PerS, w.openingMm2,
                                     w.vesselPa / MMHG_PA, w.backPa / MMHG_PA, w.contactPa / MMHG_PA,
                                     w.sealed ? 1. : 0., w.sealShare, w.burstPa / MMHG_PA, kind});
        }
        // F7 item 5: the field is written when its content changed (a dirty flag also rises when a wound moved by nothing).
        const bool same = !full && published_ && keys == publishedWoundKeys_ && rows.size() == publishedWoundRows_.size() &&
                          std::memcmp(rows.data(), publishedWoundRows_.data(), rows.size() * sizeof(double)) == 0;
        if (!same) {
            out.replace(FIELD_WOUNDS, RowType::F64, WOUND_WIDTH, keys.data(), rows.data(), keys.size(), revision);
            publishedWoundKeys_ = std::move(keys);
            publishedWoundRows_ = std::move(rows);
        }
        woundsDirty_ = false;
    }
    {
        const auto add = ledger_.added();
        const auto hold = held();
        std::int64_t residual = 0;
        for (int s = 0; s < SPECIES; ++s) residual += hold[s] - (add[s] - ledger_.aspirated[s] - ledger_.spilled[s]);
        const double q = quantum_mm3_;
        const std::int64_t key = 0;
        const double row[LEDGER_WIDTH] = {double(sum(ledger_.declared)) * q, double(sum(ledger_.irrigated)) * q,
                                          double(sum(ledger_.bled)) * q, double(sum(ledger_.aspirated)) * q,
                                          double(sum(ledger_.spilled)) * q, double(sum(hold)) * q,
                                          double(hold[BLOOD]) * q, double(hold[IRRIGANT]) * q, double(hold[CSF]) * q,
                                          double(residual) * q, electricalJ_, double(coagulated_.size())};
        // Published when it changes (a resting field publishes nothing).
        if (full || !published_ || !std::equal(row, row + LEDGER_WIDTH, publishedLedger_.begin())) {
            out.replace(FIELD_FLUID_LEDGER, RowType::F64, LEDGER_WIDTH, &key, row, 1, revision);
            std::copy(row, row + LEDGER_WIDTH, publishedLedger_.begin());
        }
    }
    if (full || !published_) publishedDamage_.clear();
    {
        std::vector<std::int64_t> keys;
        std::vector<double> rows;
        auto it = publishedDamage_.begin();
        for (const auto& [cell, omega] : damage_) {
            if (damageLookup_) it = publishedDamage_.find(cell);
            else while (it != publishedDamage_.end() && it->first < cell) ++it;
            const bool present = it != publishedDamage_.end() && it->first == cell;
            // F7 item 5: a row is written again when its dose moved by a thousandth (the coagulation threshold, 1, always) since it
            // was last written; the dose of a warm cell creeps by far less than that every tick.
            if (present && (it->second == omega ||
                            (std::fabs(omega - it->second) < COAGULATION_QUANTUM * std::max(it->second, 1e-3) &&
                             !(omega >= 1. && it->second < 1.))))
                continue;
            keys.push_back(cell);
            rows.push_back(omega);
            if (damageLookup_) publishedDamage_[cell] = omega;
            else if (present) it->second = omega;
            else it = publishedDamage_.emplace_hint(it, cell, omega);
        }
        if (full) out.replace(FIELD_COAGULATION, RowType::F64, 1, keys.data(), rows.data(), keys.size(), revision);
        else out.upsert(FIELD_COAGULATION, RowType::F64, 1, keys.data(), rows.data(), keys.size(), revision);
    }
    published_ = true;
    timing_.publishMs += now_ms() - start;
}

}  // namespace resectionlab::physics
