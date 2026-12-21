#include "fluid.hpp"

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
        out[s] = static_cast<std::int64_t>((static_cast<__int128>(amount) * from[s]) / total);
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
    bool scalarPressure = false;
    // Working rows of the pressure operator, never archived. At most six
    // open faces meet a voxel. Most rows fit three terms on each side of
    // the diagonal. Move the split for a node with more than three on one
    // side, keeping the exact original face order on both sides.
    struct PressureRow {
        double k[6];
        std::int32_t col[6], node, split;
    };
    std::vector<PressureRow> pressure;
    std::vector<Row> rows;
    std::unordered_map<std::int64_t, std::int32_t> index;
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
        sys_->scalarPressure = names.find(",fluid-scalar-pressure,") != std::string::npos;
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

void Fluid::save(Writer& w) const {
    for (auto v : declared_) w.i64(v);
    w.u64(liquid_.size());
    for (const auto& [cell, q] : liquid_) {
        w.i64(cell);
        for (auto x : q) w.i64(x);
    }
    for (const Quanta* q : {&ledger_.declared, &ledger_.irrigated, &ledger_.bled, &ledger_.aspirated, &ledger_.spilled})
        for (auto x : *q) w.i64(x);
    for (const auto& h : hands_)
        for (double x : {h.irrigationCarry, h.suctionCarry, h.aspiratedMm3, h.irrigatedMm3, h.suctionFlowMm3PerS,
                         h.submergedShare, h.vacuumPa, h.electricalJ, h.electrodePowerW}) w.f64(x);
    for (const auto& h : hands_) w.u32(static_cast<std::uint32_t>(h.electrodeCells));
    w.u64(wounds_.size());
    for (const auto& wound : wounds_) wound.save(w);
    w.u64(damage_.size());
    for (const auto& [cell, omega] : damage_) {
        w.i64(cell);
        w.f64(omega);
    }
    w.u64(coagulated_.size());
    for (auto cell : coagulated_) w.i64(cell);
    w.u64(pressureOverride_.size());
    for (const auto& [segment, pa] : pressureOverride_) {
        w.i64(segment);
        w.f64(pa);
    }
    w.f64(electricalJ_);
    w.f64(velocity_);
    w.u64(heads_.size());
    for (const auto& [cell, x] : heads_) {
        w.i64(cell);
        w.f64(x);
    }
    w.u64(coupled_.size());
    for (auto c : coupled_) w.u8(c);
    if (version() >= 3) {
        w.u64(intrusion_.size());
        for (const auto& [cell, q] : intrusion_) {
            w.i64(cell);
            w.i64(q);
        }
    }
    if (version() >= 4) {   // F7: the steady record and the solve revision
        w.u32(static_cast<std::uint32_t>(solveRevision_));
        w.u64(switchedCells_.size());
        for (auto c : switchedCells_) w.i64(c);
        w.u32(static_cast<std::uint32_t>(steadyRevision_));
        w.boolean(steadyHold_);
        w.u32(steadyTicks_);
        w.u64(signature_.size());
        for (const auto& g : signature_) {
            w.i64(g.outlet);
            w.i64(g.cells);
            w.f64(g.flow);
            w.boolean(g.sealed);
        }
        if (version() >= 5) {   // the entry window and the time held
            w.u32(heldTicks_);
            w.i64(windowBled_);
            w.u64(windowBase_.size());
            for (const auto& [cell, q] : windowBase_) {
                w.i64(cell);
                for (auto x : q) w.i64(x);
            }
        }
    }
}

void Fluid::load(Reader& r, std::uint32_t version) {
    supplyValid_ = false;
    forestValid_ = false;
    if (version < 1 || version > VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid version");
    for (auto& v : declared_) v = r.i64();
    liquid_.clear();
    for (auto n = r.count(32); n; --n) {
        const auto cell = r.i64();
        Quanta q{};
        for (auto& x : q) x = r.i64();
        liquid_[cell] = q;
    }
    for (Quanta* q : {&ledger_.declared, &ledger_.irrigated, &ledger_.bled, &ledger_.aspirated, &ledger_.spilled})
        for (auto& x : *q) x = r.i64();
    for (auto& h : hands_)
        for (double* x : {&h.irrigationCarry, &h.suctionCarry, &h.aspiratedMm3, &h.irrigatedMm3, &h.suctionFlowMm3PerS,
                          &h.submergedShare, &h.vacuumPa, &h.electricalJ, &h.electrodePowerW}) *x = r.f64();
    for (auto& h : hands_) h.electrodeCells = static_cast<std::int32_t>(r.u32());
    wounds_.clear();
    for (auto n = r.count(8); n; --n) {
        Wound wound;
        wound.load(r);
        wounds_.push_back(std::move(wound));
    }
    damage_.clear();
    for (auto n = r.count(16); n; --n) {
        const auto cell = r.i64();
        damage_[cell] = r.f64();
    }
    coagulated_.clear();
    for (auto n = r.count(8); n; --n) coagulated_.insert(r.i64());
    pressureOverride_.clear();
    for (auto n = r.count(16); n; --n) {
        const auto segment = static_cast<std::int32_t>(r.i64());
        pressureOverride_[segment] = r.f64();
    }
    electricalJ_ = r.f64();
    velocity_ = r.f64();
    heads_.clear();
    for (auto n = r.count(16); n; --n) {
        const auto cell = r.i64();
        heads_.push_back({cell, r.f64()});
    }
    std::sort(heads_.begin(), heads_.end());
    coupled_.clear();
    if (version >= 2)
        for (auto n = r.count(1); n; --n) {
            const auto c = r.u8();
            if (c > 1) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid coupling");
            coupled_.push_back(c);
        }
    // S8: the capacity soft tissue takes from each liquid cell, as the last tick left it. It is state: the next tick
    // compares the tissue's new intrusion with it, and a change wakes the pool and settles any excess. Before version
    // 3 a restore cleared it, so the tick after a restore settled cells the uninterrupted run left alone.
    intrusion_.clear();
    if (version >= 3) {
        for (auto n = r.count(16); n; --n) {
            const auto cell = r.i64();
            intrusion_[cell] = r.i64();
        }
        if (intrusion_.empty() && version == 3) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid intrusion");
    }
    // The declaration an archive carries is the world's; an archive older than version 4 declares neither revision, whatever the
    // process or the environment would give a world created new. The carried switches belong to the history of the archived run.
    steadyHold_ = false;
    steadyTicks_ = 0;
    heldTicks_ = 0;
    windowBled_ = 0;
    signature_.clear();
    windowBase_.clear();
    switchedCells_.clear();
    solveRevision_ = steadyRevision_ = 0;
    if (version >= 4) {
        const auto solve = r.u32();
        if (solve > 1) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid solve revision");
        solveRevision_ = noWarm_ ? 0 : static_cast<int>(solve);
        switchedCells_.clear();
        for (auto n = r.count(8); n; --n) switchedCells_.push_back(r.i64());
        const auto revision = r.u32();
        if (revision > 1) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid steady revision");
        steadyRevision_ = noHold_ ? 0 : static_cast<int>(revision);
        steadyHold_ = r.boolean() && steadyRevision_ >= 1;
        steadyTicks_ = r.u32();
        for (auto n = r.count(25); n; --n) {
            WoundSignature g;
            g.outlet = r.i64();
            g.cells = r.i64();
            g.flow = r.f64();
            g.sealed = r.boolean();
            signature_.push_back(g);
        }
        if (version >= 5) {
            heldTicks_ = r.u32();
            windowBled_ = r.i64();
            for (auto n = r.count(32); n; --n) {
                const auto cell = r.i64();
                Quanta q{};
                for (auto& x : q) x = r.i64();
                windowBase_.push_back({cell, q});
            }
        }
    }
}

void Fluid::restored(World& world) {
    coupledEpoch_ = coupledRevision_ = ~std::uint64_t(0);
    regionValid_ = false;
    // F7: a restored hold stays a hold: the uninterrupted run carries the pool on, so a restore must not wake and solve it.
    rest_ = steadyHold_;
    // A world that declares the steady revision counts its entry window across a restore: the grid is the one the archive carried, so
    // the restored first tick is not "a changed grid" (revision 0 keeps its old rule, bit for bit).
    if ((steadyHold_ || steadyRevision_ >= 1) && world.find<MaterialGrid>()) restRevision_ = world.find<MaterialGrid>()->revision();
    published_ = false;
    dirty_.clear();
    publishedDamage_.clear();
    woundsDirty_ = true;
    deformValid_ = false;
    touched_.clear();
    sys_->clear();
    sys_->occupied.clear();
    sys_->objects.clear();
    if (displacement_ && world.clock().ticks && world.find<MaterialGrid>()) {
        std::vector<std::int64_t> ignored;
        solids(world, &ignored);
        sys_->previous.clear();
    }
    timing_ = Timing();
    supplyValid_ = false;
    forestValid_ = false;
}

// --- region -------------------------------------------------------------------------------------------------------------
void Fluid::declare(const std::array<std::int64_t, 6>& box) {
    declared_ = box;
    rest_ = false;
}

void Fluid::update_region(World& world) {
    const auto* grid = world.find<MaterialGrid>();
    if (!grid) return;
    auto grow = [&](std::int64_t cell) {
        const auto ijk = grid->index(cell);
        if (auto_[0] > auto_[1]) auto_ = {ijk[0], ijk[0], ijk[1], ijk[1], ijk[2], ijk[2]};
        for (int a = 0; a < 3; ++a) {
            auto_[2 * a] = std::min(auto_[2 * a], ijk[a]);
            auto_[2 * a + 1] = std::max(auto_[2 * a + 1], ijk[a]);
        }
    };
    if (regionValid_ && grid->revision() == seenRevision_) return;
    const auto since = grid->changes_since(seenRevision_);
    // The box of every edit (edits only clear material, so the edited set only grows: the box is a function of the grid).
    if (!regionValid_ || since.overflow) {
        auto_ = {0, -1, 0, -1, 0, -1};
        for (const auto& e : grid->edited()) grow(e.cell);
    } else {
        // ``auto_`` holds the unpadded box; padding is applied in ``in_region``.
        for (auto cell : since.cells) grow(cell);
    }
    seenRevision_ = grid->revision();
    regionValid_ = true;
}

bool Fluid::in_region(const std::array<std::int64_t, 3>& ijk) const {
    const auto inside = [&](const std::array<std::int64_t, 6>& b, std::int64_t pad) {
        if (b[0] > b[1]) return false;
        for (int a = 0; a < 3; ++a)
            if (ijk[a] < b[2 * a] - pad || ijk[a] > b[2 * a + 1] + pad) return false;
        return true;
    };
    return inside(declared_, 0) || inside(auto_, pad_);
}

std::array<std::int64_t, 6> Fluid::region(const World& world) {
    update_region(const_cast<World&>(world));
    auto out = declared_;
    if (auto_[0] <= auto_[1]) {
        std::array<std::int64_t, 6> grown = auto_;
        for (int a = 0; a < 3; ++a) {
            grown[2 * a] = std::max<std::int64_t>(0, grown[2 * a] - pad_);
            grown[2 * a + 1] = std::min<std::int64_t>(scene_->shape()[a] - 1, grown[2 * a + 1] + pad_);
        }
        if (out[0] > out[1]) return grown;
        for (int a = 0; a < 3; ++a) {
            out[2 * a] = std::min(out[2 * a], grown[2 * a]);
            out[2 * a + 1] = std::max(out[2 * a + 1], grown[2 * a + 1]);
        }
    }
    return out;
}

// --- cells --------------------------------------------------------------------------------------------------------------
std::int64_t Fluid::capacity(const World& world, std::int64_t cell) const {
    const auto* grid = world.find<MaterialGrid>();
    if (!grid || !grid->valid(cell)) return 0;
    return cap(*grid, cell);
}

std::uint64_t Fluid::open_mask(const MaterialGrid& grid, std::int64_t cell) const {
    const auto open = ~(grid.owner(cell) ? 0 : grid.mask(cell));
    if (!open || sys_->occupied.empty()) return open;
    const auto it = sys_->occupied.find(cell);
    return it == sys_->occupied.end() ? open : open & ~it->second;
}

std::int64_t Fluid::cap(const MaterialGrid& grid, std::int64_t cell) const {
    const auto open = open_mask(grid, cell);
    std::int64_t cap = popcount(open) * QUANTA_PER_SAMPLE;
    const auto it = intrusion_.find(cell);
    if (it != intrusion_.end()) {
        // Even receding tissue cannot free space inside a posed solid.
        const auto occupied = sys_->occupied.find(cell);
        const auto blocked = occupied == sys_->occupied.end() ? 0 : popcount(occupied->second);
        cap = std::clamp<std::int64_t>(cap - it->second, 0, (GRID_SAMPLES - blocked) * QUANTA_PER_SAMPLE);
    }
    return cap;
}

double Fluid::head(const World& world, std::int64_t cell) const {
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    const auto ijk = grid->index(cell);
    const double e = -dot(geo.down, scene_->to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])}));
    const auto open = open_mask(*grid, cell);
    double lo = INF, hi = -INF;
    for (auto bits = open; bits; bits &= bits - 1) {
        const int s = __builtin_ctzll(bits);
        lo = std::min(lo, geo.eoff[s]);
        hi = std::max(hi, geo.eoff[s]);
    }
    if (!open) return e;
    const double floor = e + lo - geo.halfSub, ceil = e + hi + geo.halfSub;
    const auto cap = capacity(world, cell);
    const auto it = liquid_.find(cell);
    const double f = it == liquid_.end() || !cap ? 0. : std::min(1., double(sum(it->second)) / double(cap));
    return floor + f * (ceil - floor);
}

Quanta Fluid::held() const {
    Quanta out{};
    for (const auto& [cell, q] : liquid_)
        for (int s = 0; s < SPECIES; ++s) out[s] += q[s];
    return out;
}

Quanta Fluid::take(std::int64_t cell, std::int64_t amount) {
    auto it = liquid_.find(cell);
    if (it == liquid_.end() || amount <= 0) return {};
    const auto part = split(std::min(amount, sum(it->second)), it->second);
    for (int s = 0; s < SPECIES; ++s) it->second[s] -= part[s];
    if (!sum(it->second)) liquid_.erase(it);
    mark(cell);
    return part;
}

// The open in-region cell nearest ``point`` (its own cell first, else the 26 neighbours by distance), or -1.
std::int64_t Fluid::open_cell_near(World& world, Vec3 point) const {
    const auto* grid = world.find<MaterialGrid>();
    const auto v = scene_->to_voxel(point);
    const std::array<std::int64_t, 3> c{std::llround(v.x), std::llround(v.y), std::llround(v.z)};
    const auto shape = scene_->shape();
    std::int64_t best = -1;
    double bestD = INF;
    for (int di = -1; di <= 1; ++di)
        for (int dj = -1; dj <= 1; ++dj)
            for (int dk = -1; dk <= 1; ++dk) {
                const std::array<std::int64_t, 3> q{c[0] + di, c[1] + dj, c[2] + dk};
                if (q[0] < 0 || q[1] < 0 || q[2] < 0 || q[0] >= shape[0] || q[1] >= shape[1] || q[2] >= shape[2]) continue;
                const auto cell = grid->cell_of(q[0], q[1], q[2]);
                if (!in_region(q) || capacity(world, cell) <= 0) continue;
                const double d = norm(scene_->to_ras({double(q[0]), double(q[1]), double(q[2])}) - point) +
                                 ((di || dj || dk) ? 0. : -1e9);
                if (d < bestD || (d == bestD && cell < best)) {
                    bestD = d;
                    best = cell;
                }
            }
    return best;
}

// Liquid above a cell's capacity rises into, then spreads through, the nearest cells with room (breadth first: up,
// the four sides, down). Solid displacement searches the connected region before spilling.
// Other sources retain the original 16-step bound.
void Fluid::settle_excess(World& world, std::int64_t cell) {
    auto it = liquid_.find(cell);
    if (it == liquid_.end()) return;
    std::int64_t excess = sum(it->second) - capacity(world, cell);
    if (excess <= 0) return;
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    const auto& previous = sys_->previous;
    const bool pushing = previous.count(cell);
    // During a push the old openings let liquid escape a thick swept volume.
    // The ensuing transport and all sources see only the final faces.
    auto passage = [&](std::int64_t c) -> System::Passage& {
        auto [it, added] = sys_->passages.try_emplace(c);
        auto& entry = it->second;
        if (added) {
            entry.open = open_mask(*grid, c);
            const auto old = previous.find(c);
            if (old != previous.end()) entry.open |= old->second;
            if (entry.open) {
                const auto held = liquid_.find(c);
                entry.room = capacity(world, c) - (held == liquid_.end() ? 0 : sum(held->second));
            }
        }
        return entry;
    };
    const int order[6][2] = {{geo.upAxis, geo.upSign}, {(geo.upAxis + 1) % 3, 1}, {(geo.upAxis + 1) % 3, -1},
                             {(geo.upAxis + 2) % 3, 1}, {(geo.upAxis + 2) % 3, -1}, {geo.upAxis, -geo.upSign}};
    if (sys_->routing && !pushing) {
        for (auto& route : sys_->routes) {
            auto& queue = route.queue;
            if (!queue.empty() && queue.front().cell != cell) continue;
            constexpr int depth = 16, side = 2 * depth + 1, volume = side * side * side;
            constexpr int stride[3] = {side * side, side, 1};
            if (queue.empty()) {
                route.seen.assign(volume, false);
                route.seen[volume / 2] = true;
                queue.push_back({cell, 0, 0, volume / 2});
                route.expanded = 0;
            }
            // Every visit starts at the first neighbour. Room and species may
            // change between substeps or even between two deposits in a substep.
            for (std::size_t pos = 1; excess > 0; ++pos) {
                while (pos == queue.size() && route.expanded < queue.size()) {
                    const auto at = queue[route.expanded];   // push_back may reallocate
                    if (at.depth >= depth) break;            // all remaining layers are final
                    ++route.expanded;
                    const auto ijk = grid->index(at.cell);
                    const auto here = displacement_ ? open_mask(*grid, at.cell) : 0;
                    for (const auto& [ax, sgn] : order) {
                        // Every offset at this depth fits the local (2*depth+1)^3 cube.
                        const auto local = at.local + sgn * stride[ax];
                        if (route.seen[local]) continue;
                        auto q = ijk;
                        q[ax] += sgn;
                        if (q[ax] < 0 || q[ax] >= geo.shape[ax] || !in_region(q)) continue;
                        const auto nb = at.cell + sgn * geo.stride[ax];
                        if (displacement_) {
                            const auto there = open_mask(*grid, nb);
                            const auto low = sgn > 0 ? here : there, high = sgn > 0 ? there : here;
                            if (!geo.open_pairs(low, high, ax)) continue;
                        }
                        route.seen[local] = true;   // a blocked face must allow another approach
                        const auto limit = cap(*grid, nb);
                        if (limit > 0) queue.push_back({nb, limit, at.depth + 1, local});
                    }
                }
                if (pos == queue.size()) break;
                const auto& target = queue[pos];
                const auto held = liquid_.find(target.cell);
                const auto room = target.capacity - (held == liquid_.end() ? 0 : sum(held->second));
                if (room <= 0) continue;
                const auto part = take(cell, std::min(room, excess));
                auto& dst = liquid_[target.cell];
                for (int s = 0; s < SPECIES; ++s) dst[s] += part[s];
                excess -= sum(part);
                mark(target.cell);
            }
            if (excess > 0) {
                const auto part = take(cell, excess);
                for (int s = 0; s < SPECIES; ++s) ledger_.spilled[s] += part[s];
            }
            return;
        }
    }
    std::deque<std::pair<std::int64_t, int>> queue{{cell, 0}};
    std::set<std::int64_t> seen;
    if (pushing) passage(cell).visitedFrom = cell;
    else seen.insert(cell);
    while (!queue.empty() && excess > 0) {
        const auto [at, depth] = queue.front();
        queue.pop_front();
        if (!pushing && depth >= 16) continue;
        const auto here = pushing ? passage(at).open : displacement_ ? open_mask(*grid, at) : 0;
        const auto ijk = grid->index(at);
        for (const auto& [ax, sgn] : order) {
            auto q = ijk;
            q[ax] += sgn;
            if (q[ax] < 0 || q[ax] >= geo.shape[ax]) continue;
            const auto nb = grid->cell_of(q[0], q[1], q[2]);
            if (!in_region(q)) continue;
            auto* path = pushing ? &passage(nb) : nullptr;
            if (path ? path->visitedFrom == cell : seen.count(nb)) continue;
            if (displacement_) {
                const auto there = path ? path->open : open_mask(*grid, nb);
                const auto low = sgn > 0 ? here : there, high = sgn > 0 ? there : here;
                if (!geo.open_pairs(low, high, ax)) continue;
            }
            std::int64_t room;
            if (path) {
                path->visitedFrom = cell;
                room = path->room;
            } else {
                seen.insert(nb);
                const auto cap = capacity(world, nb);
                if (cap <= 0) continue;
                const auto held = liquid_.find(nb);
                room = cap - (held == liquid_.end() ? 0 : sum(held->second));
            }
            if (room > 0) {
                const auto part = take(cell, std::min(room, excess));
                auto& dst = liquid_[nb];
                for (int s = 0; s < SPECIES; ++s) dst[s] += part[s];
                excess -= sum(part);
                if (path) path->room -= sum(part);
                mark(nb);
                if (!excess) break;
            }
            queue.push_back({nb, depth + 1});
        }
    }
    if (excess > 0) {
        const auto part = take(cell, excess);
        for (int s = 0; s < SPECIES; ++s) ledger_.spilled[s] += part[s];
    }
}

void Fluid::deposit(World& world, std::int64_t cell, const Quanta& q) {
    if (!sum(q)) return;
    if (cell < 0) {   // no open cell: the liquid runs off at once
        for (int s = 0; s < SPECIES; ++s) ledger_.spilled[s] += q[s];
        return;
    }
    auto& dst = liquid_[cell];
    for (int s = 0; s < SPECIES; ++s) dst[s] += q[s];
    mark(cell);
    settle_excess(world, cell);
}

std::int64_t Fluid::add(World& world, const std::vector<std::int64_t>& cells, const std::vector<std::int64_t>& quanta,
                        int species) {
    if (species < 0 || species >= SPECIES || cells.size() != quanta.size())
        throw std::invalid_argument("PHYSICS_FLUID_INVALID: add");
    const auto* grid = world.find<MaterialGrid>();
    std::int64_t total = 0;
    for (std::size_t i = 0; i < cells.size(); ++i) {
        if (!grid || !grid->valid(cells[i]) || quanta[i] < 0) throw std::invalid_argument("PHYSICS_FLUID_INVALID: cell");
        const auto cap = capacity(world, cells[i]);
        const auto have = liquid_.count(cells[i]) ? sum(liquid_[cells[i]]) : 0;
        const auto put = std::min(quanta[i], std::max<std::int64_t>(0, cap - have));
        if (put <= 0) continue;
        liquid_[cells[i]][species] += put;
        ledger_.declared[species] += put;
        mark(cells[i]);
        total += put;
    }
    rest_ = false;
    return total;
}

std::int64_t Fluid::fill_below(World& world, const std::array<std::int64_t, 6>& box, double level, int species) {
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    std::vector<std::int64_t> cells, quanta;
    for (auto i = std::max<std::int64_t>(0, box[0]); i <= std::min(box[1], geo.shape[0] - 1); ++i)
        for (auto j = std::max<std::int64_t>(0, box[2]); j <= std::min(box[3], geo.shape[1] - 1); ++j)
            for (auto k = std::max<std::int64_t>(0, box[4]); k <= std::min(box[5], geo.shape[2] - 1); ++k) {
                const auto cell = grid->cell_of(i, j, k);
                const auto open = open_mask(*grid, cell);
                if (!open) continue;
                const double e = -dot(geo.down, scene_->to_ras({double(i), double(j), double(k)}));
                std::int64_t n = 0;
                for (auto bits = open; bits; bits &= bits - 1)
                    if (e + geo.eoff[__builtin_ctzll(bits)] < level) ++n;
                if (n) {
                    cells.push_back(cell);
                    quanta.push_back(n * QUANTA_PER_SAMPLE);
                }
            }
    return add(world, cells, quanta, species);
}

double Fluid::withdraw(World& world, Vec3 point, double radius, double mm3, bool spill) {
    const auto* grid = world.find<MaterialGrid>();
    std::vector<std::pair<double, std::int64_t>> near;
    for (const auto& [cell, q] : liquid_) {
        const auto ijk = grid->index(cell);
        const double d = norm(scene_->to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])}) - point);
        if (d <= radius) near.push_back({d, cell});
    }
    std::sort(near.begin(), near.end());
    auto want = static_cast<std::int64_t>(std::floor(mm3 / quantum_mm3_ + 1e-9));
    std::int64_t got = 0;
    for (const auto& [d, cell] : near) {
        if (want <= 0) break;
        const auto part = take(cell, want);
        for (int s = 0; s < SPECIES; ++s) (spill ? ledger_.spilled : ledger_.aspirated)[s] += part[s];
        want -= sum(part);
        got += sum(part);
    }
    rest_ = false;
    return double(got) * quantum_mm3_;
}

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
        const double calibre = w.segment >= 0 ? segments_[w.segment].calibreMm : std::min({sp.x, sp.y, sp.z});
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
    if (const auto* soft = world.find<Soft>()) {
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

// A driven hand whose tool has an irrigation part with a flow, or a suction mouth with a vacuum.
bool Fluid::drives_liquid(World& world, int slot) const {
    const auto& hand = world.hands().hand[slot];
    if (!hand.inserted) return false;
    bool driven = hand.active;
    for (const auto& o : world.pending().outcomes)
        if (o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused") driven = true;
    if (!driven) return false;
    const auto& shape = world.tool_shape(slot);
    const auto* entry = scene_->instrument(hand.instrument);
    bool irrigates = false, sucks = false;
    for (const auto& part : shape.parts) {
        irrigates |= tool_flag(part.form) == ToolFlag::Irrigation;
        sucks |= tool_flag(part.form) == ToolFlag::Suction;
    }
    if (irrigates && (lookup(hand.parameters, "irrigationMlPerMin", 0.) > 0. || lookup(hand.parameters, "irrigation", 0.) > 0.))
        return true;
    const double aspiration = lookup(hand.parameters, "aspiration", entry ? lookup(entry->numbers, "defaultAspiration", 0.) : 0.);
    return sucks && (shape.suctionMouth || shape.flatTube) && aspiration > 0.;
}

void Fluid::sources(World& world, double h, bool* changed) {
    for (int slot = LEFT; slot <= RIGHT; ++slot) irrigation(world, slot, h, changed);
    bleeding(world, h, changed);
}

namespace {
bool driven(World& world, int slot) {
    const auto& hand = world.hands().hand[slot];
    if (!hand.inserted) return false;
    if (hand.active) return true;
    for (const auto& o : world.pending().outcomes)
        if (o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused") return true;
    return false;
}

// Distal point of part ``i`` (the end with the larger local z: +Z points toward tissue).
Vec3 distal(const ToolShape& shape, const std::vector<Capsule>& posed_parts, std::size_t i, double aperture) {
    const auto& part = shape.parts[i];
    const Vec3 a = part.a0 + part.a1 * aperture, b = part.b0 + part.b1 * aperture;
    return b.z >= a.z ? posed_parts[i].b : posed_parts[i].a;
}
}  // namespace

void Fluid::irrigation(World& world, int slot, double h, bool* changed) {
    auto& fh = hands_[static_cast<std::size_t>(slot)];
    const auto& hand = world.hands().hand[slot];
    const auto& shape = world.tool_shape(slot);
    std::size_t nozzle = shape.parts.size();
    for (std::size_t i = 0; i < shape.parts.size(); ++i)
        if (tool_flag(shape.parts[i].form) == ToolFlag::Irrigation) { nozzle = i; break; }
    if (nozzle == shape.parts.size() || !driven(world, slot)) {
        fh.irrigationCarry = 0.;
        return;
    }
    const auto* entry = scene_->instrument(hand.instrument);
    double ml_per_min = lookup(hand.parameters, "irrigationMlPerMin", -1.);
    if (ml_per_min < 0.) {
        const double share = std::clamp(lookup(hand.parameters, "irrigation", 0.), 0., 1.);
        ml_per_min = share * (entry ? lookup(entry->numbers, "irrigationMaxMlPerMin", number("irrigationMaxMlPerMin"))
                                    : number("irrigationMaxMlPerMin"));
    }
    if (!(ml_per_min > 0.)) {
        fh.irrigationCarry = 0.;
        return;
    }
    const double want = ml_per_min * 1000. / 60. * h / quantum_mm3_ + fh.irrigationCarry;
    const auto n = static_cast<std::int64_t>(std::floor(want));
    fh.irrigationCarry = want - double(n);
    if (n <= 0) return;
    const auto parts = posed(shape, world.tool_pose(slot), hand.aperture(shape));
    const Vec3 tip = distal(shape, parts, nozzle, hand.aperture(shape));
    Quanta q{};
    q[IRRIGANT] = n;
    ledger_.irrigated[IRRIGANT] += n;
    deposit(world, open_cell_near(world, tip), q);
    fh.irrigatedMm3 += double(n) * quantum_mm3_;
    *changed = true;
}

void Fluid::suction(World& world, int slot, double h, std::vector<Sink>* sinks) {
    auto& fh = hands_[static_cast<std::size_t>(slot)];
    const auto& hand = world.hands().hand[slot];
    const auto& shape = world.tool_shape(slot);
    const Tube* mouth = shape.suctionMouth ? &*shape.suctionMouth : shape.flatTube ? &*shape.flatTube : nullptr;
    const bool flagged = std::any_of(shape.parts.begin(), shape.parts.end(),
                                     [](const ToolPart& p) { return tool_flag(p.form) == ToolFlag::Suction; });
    const auto* entry = scene_->instrument(hand.instrument);
    if (!mouth || !flagged || !entry || !driven(world, slot)) {
        fh.suctionCarry = 0.;
        return;
    }
    const double aspiration = std::clamp(lookup(hand.parameters, "aspiration", lookup(entry->numbers, "defaultAspiration", 0.)), 0., 1.);
    const double vacuum = 1000. * lookup(entry->numbers, "maxVacuumKPa", 40.) * aspiration;
    if (!(vacuum > 0.)) {
        fh.suctionCarry = 0.;
        return;
    }
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    const Tube t = posed(*mouth, world.tool_pose(slot));
    const Vec3 centre = t.end;
    const double bore = 2. * t.innerRadius;
    const double length = lookup(entry->numbers, "suctionTubeLengthMm", t.length());
    const auto sp = scene_->spacing();
    const double sub = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    const double reach = std::max(t.innerRadius, .5 * sub);
    // The local surface: the mouth's cell, else the cell below it.
    const auto v = scene_->to_voxel(centre);
    std::array<std::int64_t, 3> c{std::llround(v.x), std::llround(v.y), std::llround(v.z)};
    double surface = -INF;
    Quanta mix{};
    for (int below = 0; below < 2; ++below) {
        auto q = c;
        q[geo.upAxis] -= below * geo.upSign;
        bool ok = true;
        for (int a = 0; a < 3; ++a) ok &= q[a] >= 0 && q[a] < geo.shape[a];
        if (!ok) continue;
        const auto cell = grid->cell_of(q[0], q[1], q[2]);
        const auto it = liquid_.find(cell);
        if (it == liquid_.end()) continue;
        if (!sum(mix)) mix = it->second;
        surface = std::max(surface, surface_over(world, cell));
    }
    double share = 0.;
    if (std::isfinite(surface)) {
        const double z = std::clamp((surface + dot(geo.down, centre)) / reach, -1., 1.);   // surface - e(centre)
        share = (2. + 3. * z - z * z * z) / 4.;
    }
    std::int64_t total = sum(mix);
    double rho = number("bloodDensityKgPerM3"), mu = number("bloodViscosityPaS");
    if (total > 0) {
        const double r[3] = {number("bloodDensityKgPerM3"), number("irrigantDensityKgPerM3"), number("csfDensityKgPerM3")};
        const double m[3] = {number("bloodViscosityPaS"), number("irrigantViscosityPaS"), number("csfViscosityPaS")};
        rho = mu = 0.;
        for (int s = 0; s < SPECIES; ++s) {
            rho += r[s] * double(mix[s]) / double(total);
            mu += m[s] * double(mix[s]) / double(total);
        }
    }
    const double q = pressure_flow(vacuum, mu, rho, bore, length, M_PI * bore * bore / 4., number("entranceLossK"));
    fh.vacuumPa = vacuum;
    fh.submergedShare = share;
    fh.suctionFlowMm3PerS = q * share;
    if (!(share > 0.)) {
        fh.suctionCarry = 0.;
        return;
    }
    const double want = q * share * h / quantum_mm3_ + fh.suctionCarry;
    const auto demand = static_cast<std::int64_t>(std::floor(want));
    fh.suctionCarry = want - double(demand);
    if (demand <= 0) return;
    Sink sink;
    sink.cell = grid->cell_of(c[0], c[1], c[2]);
    if (!liquid_.count(sink.cell) || capacity(world, sink.cell) <= 0) sink.cell = open_cell_near(world, centre);
    sink.demand = demand;
    sink.slot = slot;
    sink.at = centre;
    sinks->push_back(sink);
}

// A sink without transport (no gravity): it takes from the cells nearest its point.
void Fluid::draw(World& world, const Sink& sink, bool* changed) {
    auto& fh = hands_[static_cast<std::size_t>(sink.slot)];
    const auto* grid = world.find<MaterialGrid>();
    std::vector<std::pair<double, std::int64_t>> near;
    for (const auto& [cell, q] : liquid_) {
        const auto ijk = grid->index(cell);
        const double d = norm(scene_->to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])}) - sink.at);
        if (d <= 1.75) near.push_back({d, cell});
    }
    std::sort(near.begin(), near.end());
    auto demand = sink.demand;
    std::int64_t got = 0;
    for (const auto& [d, cell] : near) {
        if (demand <= 0) break;
        const auto part = take(cell, demand);
        for (int s = 0; s < SPECIES; ++s) ledger_.aspirated[s] += part[s];
        demand -= sum(part);
        got += sum(part);
    }
    if (demand > 0) fh.suctionCarry = 0.;   // clipped to what is present: no deficit is carried
    fh.aspiratedMm3 += double(got) * quantum_mm3_;
    if (got) *changed = true;
}

// --- bleeding supply (bleedingSupplyRevision 1, F6) ------------------------------------------------------------------
// The vessel graph of a segment is its cells joined through their 26 neighbours (edge length: the centre distance in mm).
// A cell on a face of the scene grid is where the vessel leaves the scene: its supply lies beyond the graph. The cells of
// every wound of the segment are taken out of the graph (a cut cell passes no supply). For each wound, each side of it
// (a component of the remaining graph touching the wound) is a stump: fed when it reaches a cell on the face of the scene,
// with the shortest centreline path from the wound cell centre to that cell; unfed otherwise (no collateral: ASSUMED). A
// wound cell on the face of the scene is fed directly (path 0). A segment with no cell on the face of the scene is a
// fragment whose connection to its feeder the graph does not show (connectivity UNKNOWN): the wound is one stump fed
// through the declared tree beyond the graph alone (path 0).
void Fluid::supply(World& world) {
    (void)world;
    supplyValid_ = true;
    supply_.assign(wounds_.size(), Supply{});
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& a = scene_->affine();
    const Vec3 col[3] = {{a[0], a[4], a[8]}, {a[1], a[5], a[9]}, {a[2], a[6], a[10]}};
    struct Step { int di, dj, dk; std::int64_t offset; double length; };
    std::vector<Step> steps;
    for (int di = -1; di <= 1; ++di)
        for (int dj = -1; dj <= 1; ++dj)
            for (int dk = -1; dk <= 1; ++dk)
                if (di || dj || dk)
                    steps.push_back({di, dj, dk, di * stride[0] + dj * stride[1] + dk * stride[2],
                                     norm(col[0] * double(di) + col[1] * double(dj) + col[2] * double(dk))});
    auto ijk_of = [&](std::int64_t c) { return std::array<std::int64_t, 3>{c / stride[0], (c / stride[1]) % shape[1], c % shape[2]}; };
    auto on_face = [&](std::int64_t c) {
        const auto q = ijk_of(c);
        for (int ax = 0; ax < 3; ++ax)
            if (q[ax] == 0 || q[ax] == shape[ax] - 1) return true;
        return false;
    };
    std::map<std::int32_t, std::vector<std::size_t>> bySegment;
    for (std::size_t i = 0; i < wounds_.size(); ++i) {
        if (wounds_[i].segment < 0 || wounds_[i].segment >= std::int32_t(segmentCells_.size())) {
            supply_[i].fragment = true;
            supply_[i].paths = {0.};
            continue;
        }
        bySegment[wounds_[i].segment].push_back(i);
    }
    for (const auto& [segment, list] : bySegment) {
        const auto& cells = segmentCells_[static_cast<std::size_t>(segment)];
        const auto n = cells.size();
        auto find = [&](std::int64_t c) -> std::int64_t {
            const auto it = std::lower_bound(cells.begin(), cells.end(), c);
            return it != cells.end() && *it == c ? std::int64_t(it - cells.begin()) : -1;
        };
        std::vector<std::uint8_t> blocked(n, 0), inlet(n, 0);
        bool fed = false;
        for (std::size_t v = 0; v < n; ++v) fed |= (inlet[v] = on_face(cells[v]));
        if (!fed) {
            for (auto i : list) {
                supply_[i].fragment = true;
                supply_[i].paths = {0.};
            }
            continue;
        }
        for (auto i : list)
            for (auto c : wounds_[i].cells) {
                const auto v = find(c);
                if (v >= 0) blocked[static_cast<std::size_t>(v)] = 1;
            }
        auto neighbours = [&](std::size_t v, auto&& visit) {
            const auto q = ijk_of(cells[v]);
            for (const auto& st : steps) {
                const std::int64_t r[3] = {q[0] + st.di, q[1] + st.dj, q[2] + st.dk};
                if (r[0] < 0 || r[1] < 0 || r[2] < 0 || r[0] >= shape[0] || r[1] >= shape[1] || r[2] >= shape[2]) continue;
                const auto u = find(cells[v] + st.offset);
                if (u >= 0) visit(static_cast<std::size_t>(u), st.length);
            }
        };
        // Shortest centreline distance to a fed cell over the unblocked graph (Dijkstra from every fed cell).
        std::vector<double> dist(n, INF);
        using Item = std::pair<double, std::size_t>;
        std::priority_queue<Item, std::vector<Item>, std::greater<Item>> heap;
        for (std::size_t v = 0; v < n; ++v)
            if (inlet[v] && !blocked[v]) {
                dist[v] = 0.;
                heap.push({0., v});
            }
        while (!heap.empty()) {
            const auto [d, v] = heap.top();
            heap.pop();
            if (d > dist[v]) continue;
            neighbours(v, [&](std::size_t u, double len) {
                if (blocked[u] || !(d + len < dist[u])) return;
                dist[u] = d + len;
                heap.push({dist[u], u});
            });
        }
        // Components of the unblocked graph (the sides of the wounds).
        std::vector<std::int32_t> comp(n, -1);
        std::int32_t comps = 0;
        for (std::size_t v0 = 0; v0 < n; ++v0) {
            if (blocked[v0] || comp[v0] >= 0) continue;
            std::vector<std::size_t> stack{v0};
            comp[v0] = comps;
            while (!stack.empty()) {
                const auto v = stack.back();
                stack.pop_back();
                neighbours(v, [&](std::size_t u, double) {
                    if (blocked[u] || comp[u] >= 0) return;
                    comp[u] = comps;
                    stack.push_back(u);
                });
            }
            ++comps;
        }
        for (auto i : list) {
            std::map<std::int32_t, double> sides;   // component -> shortest path from the wound (mm)
            bool direct = false;
            for (auto c : wounds_[i].cells) {
                const auto v = find(c);
                if (v < 0) continue;
                direct |= inlet[static_cast<std::size_t>(v)] != 0;
                neighbours(static_cast<std::size_t>(v), [&](std::size_t u, double len) {
                    if (blocked[u]) return;
                    const auto it = sides.find(comp[u]);
                    const double path = dist[u] + len;
                    if (it == sides.end()) sides.emplace(comp[u], path);
                    else it->second = std::min(it->second, path);
                });
            }
            auto& out = supply_[i];
            if (direct) out.paths.push_back(0.);
            for (const auto& [side, path] : sides) {
                if (std::isfinite(path)) out.paths.push_back(path);
                else ++out.unfed;
            }
        }
    }
}

// The flow a wound's supply delivers at driving pressure ``dp_pa``: each fed stump is the Poiseuille resistance of its
// centreline path in series with the declared tree beyond the graph, R_beyond = P_ref / Q_ref (d_ref / d)^n (the measured
// cut flow Q_ref of an artery of calibre d_ref at P_ref, scaled to calibre d), and the wound orifice (E2's kinetic term,
// R_k = K rho / (2 A^2)). A transection (the opening reaches the lumen) bleeds from every fed stump through its own lumen;
// a nick is one orifice of its opening fed by the stumps in parallel.
double Fluid::supplied_flow(const Wound& w, std::size_t index, double dp_pa) const {
    if (!(dp_pa > 0.) || index >= supply_.size() || supply_[index].paths.empty()) return 0.;
    const auto sp = scene_->spacing();
    const double calibre = w.segment >= 0 ? segments_[w.segment].calibreMm : std::min({sp.x, sp.y, sp.z});
    const double mu = number("bloodViscosityPaS"), rho = number("bloodDensityKgPerM3"), k = number("entranceLossK");
    const double d = calibre * 1e-3;
    const double qref = number("supplyReferenceFlowMlPerMin") * 1e-6 / 60.;
    const double beyond = number("supplyReferencePressureMmHg") * MMHG_PA / qref *
                          std::pow(number("supplyReferenceCalibreMm") / calibre, number("supplyCalibreExponent"));
    const double lumen = M_PI * calibre * calibre / 4.;
    auto series = [&](double rv, double area_mm2) {
        const double a = area_mm2 * 1e-6, rk = k * rho / (2. * a * a);
        return 2. * dp_pa / (rv + std::sqrt(rv * rv + 4. * rk * dp_pa)) * 1e9;
    };
    auto stump = [&](double path_mm) { return 128. * mu * path_mm * 1e-3 / (M_PI * d * d * d * d) + beyond; };
    if (w.openingMm2 >= lumen) {
        double q = 0.;
        for (double path : supply_[index].paths) q += series(stump(path), lumen);
        return q;
    }
    double conductance = 0.;
    for (double path : supply_[index].paths) conductance += 1. / stump(path);
    return series(1. / conductance, w.openingMm2);
}

// --- bleeding supply as one network per vessel (bleedingSupplyRevision 2, F6e) -------------------------------------------
// The wounds of a segment share its feeders. The inlets are the connected groups of the segment's cells on a face of the
// scene (26 neighbours); each is fed through ONE unseen tree (R_beyond of revision 1). The group nearest the segment's
// first wound along the centreline is the proximal feeder (full conductance); every other group feeds retrogradely or
// through collaterals at ``supplyRetrogradeFraction`` of that conductance (ASSUMED, 0..1; 0: a distal stump bleeds only
// what its own side holds). A fragment with no face cell has one unseen feeder of its own (UNKNOWN connectivity). Each
// wound's sides reach the inlets along the shortest centreline path through the segment's cells, less the cells of the
// segment's transected or sealed wounds (a nick leaves its vessel open to the others) and its own cells. A transection
// has one lumen orifice per fed side; a nick one orifice of its opening fed by its sides. Rebuilt when a wound's cells
// or its transection state change, not per tick. F6f: the paths are counted in integer nanometres per step and each cell's
// label is (path, group), ties to the lower group, so the labels are unique; network_repair keeps them between updates and
// repairs them from the removed cells, network_rebuild (reference path ``fluid-supply-rebuild``) recomputes them.
namespace {
constexpr std::int64_t UNREACHED = std::numeric_limits<std::int64_t>::max() / 4;
constexpr std::int32_t OFF = -2;
constexpr double UNITS_PER_MM = 1e9;
using LabelItem = std::tuple<std::int64_t, std::int32_t, std::int64_t>;   // (path, group, cell index)
using LabelHeap = std::priority_queue<LabelItem, std::vector<LabelItem>, std::greater<LabelItem>>;
}   // namespace

void Fluid::network(World& world) {
    const auto sp = scene_->spacing();
    const double h = std::min({sp.x, sp.y, sp.z});
    std::vector<std::uint8_t> transected(wounds_.size(), 0);
    for (std::size_t i = 0; i < wounds_.size(); ++i) {
        const auto& w = wounds_[i];
        const double d = w.segment >= 0 ? segments_[w.segment].calibreMm : h;
        transected[i] = w.sealed || w.openingMm2 >= M_PI * d * d / 4.;
    }
    // Rebuilt when a wound's cells change (supplyValid_), or its transection or seal state does (a sealed wound leaves the
    // network; a transection already blocked its cells, so sealing it does not change that flag alone).
    std::vector<std::uint8_t> state(wounds_.size());
    for (std::size_t i = 0; i < wounds_.size(); ++i) state[i] = std::uint8_t(transected[i] | (wounds_[i].sealed ? 2 : 0));
    if (supplyValid_ && state == transected_) return;
    (void)world;
    supplyValid_ = true;
    transected_ = state;
    if (supplyPathRevision_ == 0) network_float(transected);
    else if (supplyRebuild_) network_rebuild(transected);
    else network_repair(transected);
}

const std::vector<Fluid::Step>& Fluid::steps() {
    if (!steps_.empty()) return steps_;
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& a = scene_->affine();
    const Vec3 col[3] = {{a[0], a[4], a[8]}, {a[1], a[5], a[9]}, {a[2], a[6], a[10]}};
    for (int di = -1; di <= 1; ++di)
        for (int dj = -1; dj <= 1; ++dj)
            for (int dk = -1; dk <= 1; ++dk)
                if (di || dj || dk)
                    steps_.push_back({di, dj, dk, di * stride[0] + dj * stride[1] + dk * stride[2],
                                      std::llround(norm(col[0] * double(di) + col[1] * double(dj) + col[2] * double(dk)) *
                                                   UNITS_PER_MM)});
    return steps_;
}

// A wound's fed sides from the labels of its segment (its own cells and the blocked ones off): each side is the component
// touching the wound fed at its nearest inlet; a wound with a cell on a face has a side at path 0 there.
template <class Neighbours>
void Fluid::add_net_wound(Net& net, std::size_t i, bool transection, const std::vector<std::size_t>& own,
                          const std::vector<std::int32_t>& group, const std::vector<Label>& L, Neighbours&& neighbours) const {
    std::map<std::int32_t, std::int64_t> sides;   // by the group feeding it: the shortest path, nm
    bool direct = false;
    std::int32_t directGroup = -1;
    for (auto v : own) {
        if (group[v] >= 0) { direct = true; directGroup = group[v]; }
        neighbours(v, [&](std::size_t u, std::int64_t units) {
            if (L[u].s < 0) return;
            const std::int64_t path = L[u].d + units;
            auto it = sides.find(L[u].s);
            if (it == sides.end()) sides.emplace(L[u].s, path);
            else it->second = std::min(it->second, path);
        });
    }
    NetWound nw{i, {}, transection};
    if (direct) nw.sides.push_back({directGroup, 0.});
    for (const auto& [g, path] : sides)
        if (!direct || g != directGroup) nw.sides.push_back({g, double(path) / UNITS_PER_MM});
    net.wounds.push_back(std::move(nw));
}

// The proximal feeder: the group of the shortest side of the segment's first wound with a fed side.
void Fluid::finish_net(Net& net, std::int32_t groups) const {
    std::int32_t proximal = 0;
    for (const auto& nw : net.wounds)
        if (!nw.sides.empty()) {
            proximal = std::min_element(nw.sides.begin(), nw.sides.end(),
                                        [](const Side& x, const Side& y) { return x.pathMm < y.pathMm; })->group;
            break;
        }
    net.treeFraction.assign(static_cast<std::size_t>(groups), number("supplyRetrogradeFraction"));
    net.treeFraction[static_cast<std::size_t>(proximal)] = 1.;
}

// A fragment (or cells outside any segment): one unseen feeder, every wound on it at path 0.
void Fluid::fragment_net(Net& net, const std::vector<std::size_t>& list, const std::vector<std::uint8_t>& transected) const {
    net.treeFraction = {1.};
    for (auto i : list) {
        if (wounds_[i].sealed) continue;
        net.wounds.push_back({i, {{0, 0.}}, transected[i] != 0});
    }
}

// The full rebuild (reference path ``fluid-supply-rebuild``): every wound's labels from a search over its segment.
void Fluid::network_rebuild(const std::vector<std::uint8_t>& transected) {
    nets_.clear();
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& st = steps();
    auto ijk_of = [&](std::int64_t c) { return std::array<std::int64_t, 3>{c / stride[0], (c / stride[1]) % shape[1], c % shape[2]}; };
    auto on_face = [&](std::int64_t c) {
        const auto q = ijk_of(c);
        for (int ax = 0; ax < 3; ++ax)
            if (q[ax] == 0 || q[ax] == shape[ax] - 1) return true;
        return false;
    };
    std::map<std::int32_t, std::vector<std::size_t>> bySegment;
    for (std::size_t i = 0; i < wounds_.size(); ++i) bySegment[wounds_[i].segment].push_back(i);
    for (const auto& [segment, list] : bySegment) {
        Net net;
        net.segment = segment;
        const bool known = segment >= 0 && segment < std::int32_t(segmentCells_.size());
        static const std::vector<std::int64_t> none;
        const auto& cells = known ? segmentCells_[static_cast<std::size_t>(segment)] : none;
        const auto n = cells.size();
        auto find = [&](std::int64_t c) -> std::int64_t {
            const auto it = std::lower_bound(cells.begin(), cells.end(), c);
            return it != cells.end() && *it == c ? std::int64_t(it - cells.begin()) : -1;
        };
        auto neighbours = [&](std::size_t v, auto&& visit) {
            const auto q = ijk_of(cells[v]);
            for (const auto& s : st) {
                const std::int64_t r[3] = {q[0] + s.di, q[1] + s.dj, q[2] + s.dk};
                if (r[0] < 0 || r[1] < 0 || r[2] < 0 || r[0] >= shape[0] || r[1] >= shape[1] || r[2] >= shape[2]) continue;
                const auto u = find(cells[v] + s.offset);
                if (u >= 0) visit(static_cast<std::size_t>(u), s.units);
            }
        };
        // inlet groups: connected components of the face cells
        std::vector<std::int32_t> group(n, -1);
        std::int32_t groups = 0;
        for (std::size_t v0 = 0; v0 < n; ++v0) {
            if (group[v0] >= 0 || !on_face(cells[v0])) continue;
            std::vector<std::size_t> stack{v0};
            group[v0] = groups;
            while (!stack.empty()) {
                const auto v = stack.back();
                stack.pop_back();
                neighbours(v, [&](std::size_t u, std::int64_t) {
                    if (group[u] >= 0 || !on_face(cells[u])) return;
                    group[u] = groups;
                    stack.push_back(u);
                });
            }
            ++groups;
        }
        if (groups == 0) {
            fragment_net(net, list, transected);
            nets_.push_back(std::move(net));
            continue;
        }
        std::vector<std::uint8_t> blocked(n, 0);
        for (auto i : list)
            if (transected[i])
                for (auto c : wounds_[i].cells) {
                    const auto v = find(c);
                    if (v >= 0) blocked[static_cast<std::size_t>(v)] = 1;
                }
        for (auto i : list) {
            if (wounds_[i].sealed) continue;
            std::vector<Label> L(n, Label{UNREACHED, -1});
            std::vector<std::size_t> own;
            for (std::size_t v = 0; v < n; ++v)
                if (blocked[v]) L[v].s = OFF;
            for (auto c : wounds_[i].cells) {
                const auto v = find(c);
                if (v >= 0) { L[static_cast<std::size_t>(v)].s = OFF; own.push_back(static_cast<std::size_t>(v)); }
            }
            // search from every unblocked face cell, carrying its inlet group; (path, group) ordered
            LabelHeap heap;
            for (std::size_t v = 0; v < n; ++v)
                if (group[v] >= 0 && L[v].s != OFF) { L[v] = {0, group[v]}; heap.push({0, group[v], std::int64_t(v)}); }
            while (!heap.empty()) {
                const auto [dv, sv, vi] = heap.top();
                heap.pop();
                const auto v = static_cast<std::size_t>(vi);
                if (dv != L[v].d || sv != L[v].s) continue;
                ++timing_.supplyVisits;
                neighbours(v, [&](std::size_t u, std::int64_t units) {
                    if (L[u].s == OFF || !(std::make_pair(dv + units, sv) < std::make_pair(L[u].d, L[u].s))) return;
                    L[u] = {dv + units, sv};
                    heap.push({L[u].d, sv, std::int64_t(u)});
                });
            }
            add_net_wound(net, i, transected[i] != 0, own, group, L, neighbours);
        }
        finish_net(net, groups);
        nets_.push_back(std::move(net));
    }
}

// A segment's immutable graph: its cells' 26-neighbourhood (with each step's length in nm) and inlet groups.
Fluid::SegmentGraph& Fluid::segment_graph(std::int32_t segment) {
    auto found = graphs_.find(segment);
    if (found != graphs_.end()) return found->second;
    SegmentGraph& g = graphs_[segment];
    const auto& cells = segmentCells_[static_cast<std::size_t>(segment)];
    const auto n = cells.size();
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& st = steps();
    g.start.assign(n + 1, 0);
    std::vector<std::uint8_t> face(n, 0);
    for (std::size_t v = 0; v < n; ++v) {
        const std::int64_t q[3] = {cells[v] / stride[0], (cells[v] / stride[1]) % shape[1], cells[v] % shape[2]};
        for (int ax = 0; ax < 3; ++ax)
            if (q[ax] == 0 || q[ax] == shape[ax] - 1) face[v] = 1;
        for (const auto& s : st) {
            const std::int64_t r[3] = {q[0] + s.di, q[1] + s.dj, q[2] + s.dk};
            if (r[0] < 0 || r[1] < 0 || r[2] < 0 || r[0] >= shape[0] || r[1] >= shape[1] || r[2] >= shape[2]) continue;
            const auto it = std::lower_bound(cells.begin(), cells.end(), cells[v] + s.offset);
            if (it == cells.end() || *it != cells[v] + s.offset) continue;
            g.adj.push_back(static_cast<std::int32_t>(it - cells.begin()));
            g.units.push_back(s.units);
        }
        g.start[v + 1] = static_cast<std::int32_t>(g.adj.size());
    }
    g.group.assign(n, -1);
    for (std::size_t v0 = 0; v0 < n; ++v0) {
        if (g.group[v0] >= 0 || !face[v0]) continue;
        std::vector<std::int32_t> stack{std::int32_t(v0)};
        g.group[v0] = g.groups;
        while (!stack.empty()) {
            const auto v = stack.back();
            stack.pop_back();
            for (auto e = g.start[v]; e < g.start[v + 1]; ++e) {
                const auto u = g.adj[e];
                if (g.group[u] >= 0 || !face[u]) continue;
                g.group[u] = g.groups;
                stack.push_back(u);
            }
        }
        ++g.groups;
    }
    g.mark.assign(n, 0);
    return g;
}

// The labels of the cells not off in L, searched from every face cell not off.
std::int64_t Fluid::label_field(const SegmentGraph& g, std::vector<Label>& L) {
    std::int64_t visits = 0;
    LabelHeap heap;
    for (std::size_t v = 0; v < L.size(); ++v) {
        if (L[v].s == OFF) continue;
        L[v] = {UNREACHED, -1};
        if (g.group[v] >= 0) { L[v] = {0, g.group[v]}; heap.push({0, g.group[v], std::int64_t(v)}); }
    }
    while (!heap.empty()) {
        const auto [dv, sv, v] = heap.top();
        heap.pop();
        if (dv != L[v].d || sv != L[v].s) continue;
        ++visits;
        for (auto e = g.start[v]; e < g.start[v + 1]; ++e) {
            const auto u = g.adj[e];
            if (L[u].s == OFF || !(std::make_pair(dv + g.units[e], sv) < std::make_pair(L[u].d, L[u].s))) continue;
            L[u] = {dv + g.units[e], sv};
            heap.push({L[u].d, sv, u});
        }
    }
    return visits;
}

// Removes cells from the graph of L and repairs the labels: a cell is affected when no neighbour outside the affected set
// still gives it its label (decided in increasing label order, so every possible supporter is decided first); only the
// affected cells are searched again, from their unaffected neighbours. Labels can only grow, so every other label stays.
std::int64_t Fluid::repair(SegmentGraph& g, std::vector<Label>& L, const std::vector<std::int32_t>& removed) {
    constexpr std::uint8_t DECIDED = 1, AFFECTED = 2;
    std::int64_t visits = 0;
    LabelHeap candidates;
    auto supported_by = [&](std::int32_t from, std::int64_t d, std::int32_t s) {
        for (auto e = g.start[from]; e < g.start[from + 1]; ++e) {
            const auto w = g.adj[e];
            if (L[w].s >= 0 && !(g.mark[w] & AFFECTED) && L[w].d == d + g.units[e] && L[w].s == s)
                candidates.push({L[w].d, L[w].s, w});
        }
    };
    for (auto r : removed) {
        if (L[r].s == OFF) continue;
        const Label old = L[r];
        L[r] = {UNREACHED, OFF};
        ++visits;
        if (old.s >= 0) supported_by(r, old.d, old.s);
    }
    std::vector<std::int32_t> touched, affected;
    while (!candidates.empty()) {
        const auto [dv, sv, vi] = candidates.top();
        candidates.pop();
        const auto v = static_cast<std::int32_t>(vi);
        if ((g.mark[v] & DECIDED) || L[v].s == OFF) continue;
        g.mark[v] |= DECIDED;
        touched.push_back(v);
        ++visits;
        bool supported = false;
        for (auto e = g.start[v]; e < g.start[v + 1] && !supported; ++e) {
            const auto u = g.adj[e];
            supported = L[u].s >= 0 && !(g.mark[u] & AFFECTED) && L[u].d + g.units[e] == dv && L[u].s == sv;
        }
        if (supported) continue;
        g.mark[v] |= AFFECTED;
        affected.push_back(v);
        supported_by(v, dv, sv);
    }
    LabelHeap heap;
    for (auto v : affected) {
        Label best{UNREACHED, -1};
        for (auto e = g.start[v]; e < g.start[v + 1]; ++e) {
            const auto u = g.adj[e];
            if (L[u].s < 0 || (g.mark[u] & AFFECTED)) continue;
            if (std::make_pair(L[u].d + g.units[e], L[u].s) < std::make_pair(best.d, best.s)) best = {L[u].d + g.units[e], L[u].s};
        }
        L[v] = best;
        if (best.s >= 0) heap.push({best.d, best.s, v});
    }
    while (!heap.empty()) {
        const auto [dv, sv, vi] = heap.top();
        heap.pop();
        const auto v = static_cast<std::int32_t>(vi);
        if (dv != L[v].d || sv != L[v].s) continue;
        ++visits;
        for (auto e = g.start[v]; e < g.start[v + 1]; ++e) {
            const auto u = g.adj[e];
            if (!(g.mark[u] & AFFECTED) || L[u].s == OFF ||
                !(std::make_pair(dv + g.units[e], sv) < std::make_pair(L[u].d, L[u].s)))
                continue;
            L[u] = {dv + g.units[e], sv};
            heap.push({L[u].d, sv, u});
        }
    }
    for (auto v : touched) g.mark[v] = 0;
    return visits;
}

// The kept labels (default). Per segment: the base labels over its cells less the blocked wounds' cells (a transected or
// sealed wound reads its sides there, its own cells being blocked) and, per open nick, the base less its own cells. Cells
// only ever leave these graphs while wounds grow, transect or seal; each change repairs from the cells it removes. A cell
// returning to the graph (a seal bursting on a nick) and every load or restore rebuild the segment's labels from scratch.
void Fluid::network_repair(const std::vector<std::uint8_t>& transected) {
    if (!forestValid_) { forests_.clear(); forestValid_ = true; }
    nets_.clear();
    std::map<std::int32_t, std::vector<std::size_t>> bySegment;
    for (std::size_t i = 0; i < wounds_.size(); ++i) bySegment[wounds_[i].segment].push_back(i);
    for (const auto& [segment, list] : bySegment) {
        Net net;
        net.segment = segment;
        const bool known = segment >= 0 && segment < std::int32_t(segmentCells_.size());
        if (!known || segment_graph(segment).groups == 0) {
            fragment_net(net, list, transected);
            nets_.push_back(std::move(net));
            continue;
        }
        auto& g = segment_graph(segment);
        const auto& cells = segmentCells_[static_cast<std::size_t>(segment)];
        auto index = [&](std::int64_t c) -> std::int32_t {
            const auto it = std::lower_bound(cells.begin(), cells.end(), c);
            return it != cells.end() && *it == c ? std::int32_t(it - cells.begin()) : -1;
        };
        auto indices = [&](const std::vector<std::int64_t>& cs, std::vector<std::int32_t>* out) {
            for (auto c : cs) {
                const auto v = index(c);
                if (v >= 0) out->push_back(v);
            }
        };
        auto& F = forests_[segment];
        bool rebuild = F.base.empty() || F.state.size() > list.size();
        for (auto i : list) {
            const auto was = F.state.find(i);
            if (was == F.state.end()) continue;
            const auto& had = F.cells[i];
            if (((was->second & 1) && !transected[i]) || had.size() > wounds_[i].cells.size()) rebuild = true;
        }
        if (rebuild) {
            F = Forest();
            F.base.assign(cells.size(), Label{UNREACHED, -1});
            for (auto i : list)
                if (transected[i]) {
                    std::vector<std::int32_t> own;
                    indices(wounds_[i].cells, &own);
                    for (auto v : own) F.base[static_cast<std::size_t>(v)].s = OFF;
                }
            timing_.supplyVisits += label_field(g, F.base);
            for (auto i : list) {
                F.cells[i] = wounds_[i].cells;
                F.state[i] = std::uint8_t(transected[i] | (wounds_[i].sealed ? 2 : 0));
                if (transected[i]) continue;
                std::vector<std::int32_t> own;
                indices(wounds_[i].cells, &own);
                F.nick[i] = F.base;
                timing_.supplyVisits += repair(g, F.nick[i], own);
            }
        } else {
            // cells leaving the base: those a blocked wound gained, or all of a newly blocked wound's
            std::vector<std::int32_t> leaving;
            std::map<std::size_t, std::vector<std::int32_t>> gained;
            for (auto i : list) {
                const auto was = F.state.find(i);
                const bool seen = was != F.state.end();
                std::vector<std::int64_t> added;
                const auto& had = F.cells[i];
                std::set_difference(wounds_[i].cells.begin(), wounds_[i].cells.end(), had.begin(), had.end(),
                                    std::back_inserter(added));
                if (transected[i]) {
                    indices(seen && (was->second & 1) ? added : wounds_[i].cells, &leaving);
                    F.nick.erase(i);
                } else {
                    indices(added, &gained[i]);
                }
            }
            if (!leaving.empty()) timing_.supplyVisits += repair(g, F.base, leaving);
            for (auto i : list) {
                if (transected[i]) continue;
                auto it = F.nick.find(i);
                if (it == F.nick.end()) {   // a new nick: the base less its own cells
                    std::vector<std::int32_t> own;
                    indices(wounds_[i].cells, &own);
                    F.nick[i] = F.base;
                    timing_.supplyVisits += repair(g, F.nick[i], own);
                    continue;
                }
                std::vector<std::int32_t> removed = leaving;
                removed.insert(removed.end(), gained[i].begin(), gained[i].end());
                if (!removed.empty()) timing_.supplyVisits += repair(g, it->second, removed);
            }
            for (auto i : list) {
                F.cells[i] = wounds_[i].cells;
                F.state[i] = std::uint8_t(transected[i] | (wounds_[i].sealed ? 2 : 0));
            }
        }
        auto neighbours = [&](std::size_t v, auto&& visit) {
            for (auto e = g.start[v]; e < g.start[v + 1]; ++e) visit(static_cast<std::size_t>(g.adj[e]), g.units[e]);
        };
        for (auto i : list) {
            if (wounds_[i].sealed) continue;
            std::vector<std::int32_t> own32;
            indices(wounds_[i].cells, &own32);
            const std::vector<std::size_t> own(own32.begin(), own32.end());
            add_net_wound(net, i, transected[i] != 0, own, g.group, transected[i] ? F.base : F.nick[i], neighbours);
        }
        finish_net(net, g.groups);
        nets_.push_back(std::move(net));
    }
}

// bleedingSupplyRevision 2 with supplyPathRevision 0 (the scene default; F6e as committed at 871823fb, kept for its
// recordings): every wound's paths rebuilt per change in floating point, ties to the cell settled first.
void Fluid::network_float(const std::vector<std::uint8_t>& transected) {
    nets_.clear();
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& a = scene_->affine();
    const Vec3 col[3] = {{a[0], a[4], a[8]}, {a[1], a[5], a[9]}, {a[2], a[6], a[10]}};
    struct Step { int di, dj, dk; std::int64_t offset; double length; };
    std::vector<Step> steps;
    for (int di = -1; di <= 1; ++di)
        for (int dj = -1; dj <= 1; ++dj)
            for (int dk = -1; dk <= 1; ++dk)
                if (di || dj || dk)
                    steps.push_back({di, dj, dk, di * stride[0] + dj * stride[1] + dk * stride[2],
                                     norm(col[0] * double(di) + col[1] * double(dj) + col[2] * double(dk))});
    auto ijk_of = [&](std::int64_t c) { return std::array<std::int64_t, 3>{c / stride[0], (c / stride[1]) % shape[1], c % shape[2]}; };
    auto on_face = [&](std::int64_t c) {
        const auto q = ijk_of(c);
        for (int ax = 0; ax < 3; ++ax)
            if (q[ax] == 0 || q[ax] == shape[ax] - 1) return true;
        return false;
    };
    std::map<std::int32_t, std::vector<std::size_t>> bySegment;
    for (std::size_t i = 0; i < wounds_.size(); ++i) bySegment[wounds_[i].segment].push_back(i);
    for (const auto& [segment, list] : bySegment) {
        Net net;
        net.segment = segment;
        const bool known = segment >= 0 && segment < std::int32_t(segmentCells_.size());
        static const std::vector<std::int64_t> none;
        const auto& cells = known ? segmentCells_[static_cast<std::size_t>(segment)] : none;
        const auto n = cells.size();
        auto find = [&](std::int64_t c) -> std::int64_t {
            const auto it = std::lower_bound(cells.begin(), cells.end(), c);
            return it != cells.end() && *it == c ? std::int64_t(it - cells.begin()) : -1;
        };
        auto neighbours = [&](std::size_t v, auto&& visit) {
            const auto q = ijk_of(cells[v]);
            for (const auto& st : steps) {
                const std::int64_t r[3] = {q[0] + st.di, q[1] + st.dj, q[2] + st.dk};
                if (r[0] < 0 || r[1] < 0 || r[2] < 0 || r[0] >= shape[0] || r[1] >= shape[1] || r[2] >= shape[2]) continue;
                const auto u = find(cells[v] + st.offset);
                if (u >= 0) visit(static_cast<std::size_t>(u), st.length);
            }
        };
        // inlet groups: connected components of the face cells
        std::vector<std::int32_t> group(n, -1);
        std::int32_t groups = 0;
        for (std::size_t v0 = 0; v0 < n; ++v0) {
            if (group[v0] >= 0 || !on_face(cells[v0])) continue;
            std::vector<std::size_t> stack{v0};
            group[v0] = groups;
            while (!stack.empty()) {
                const auto v = stack.back();
                stack.pop_back();
                neighbours(v, [&](std::size_t u, double) {
                    if (group[u] >= 0 || !on_face(cells[u])) return;
                    group[u] = groups;
                    stack.push_back(u);
                });
            }
            ++groups;
        }
        if (groups == 0) {   // a fragment (or cells outside any segment): one unseen feeder, every wound on it at path 0
            net.treeFraction = {1.};
            for (auto i : list) {
                if (wounds_[i].sealed) continue;
                net.wounds.push_back({i, {{0, 0.}}, transected[i] != 0});
            }
            nets_.push_back(std::move(net));
            continue;
        }
        std::vector<std::uint8_t> blocked(n, 0);
        for (auto i : list)
            if (transected[i])
                for (auto c : wounds_[i].cells) {
                    const auto v = find(c);
                    if (v >= 0) blocked[static_cast<std::size_t>(v)] = 1;
                }
        for (auto i : list) {
            if (wounds_[i].sealed) continue;
            std::vector<std::uint8_t> off = blocked;
            std::vector<std::size_t> own;
            for (auto c : wounds_[i].cells) {
                const auto v = find(c);
                if (v >= 0) { off[static_cast<std::size_t>(v)] = 1; own.push_back(static_cast<std::size_t>(v)); }
            }
            // Dijkstra from every unblocked face cell, carrying its inlet group
            std::vector<double> dist(n, INF);
            std::vector<std::int32_t> source(n, -1);
            using Item = std::pair<double, std::size_t>;
            std::priority_queue<Item, std::vector<Item>, std::greater<Item>> heap;
            for (std::size_t v = 0; v < n; ++v)
                if (group[v] >= 0 && !off[v]) { dist[v] = 0.; source[v] = group[v]; heap.push({0., v}); }
            while (!heap.empty()) {
                const auto [dv, v] = heap.top();
                heap.pop();
                if (dv > dist[v]) continue;
                ++timing_.supplyVisits;
                neighbours(v, [&](std::size_t u, double len) {
                    if (off[u] || !(dv + len < dist[u])) return;
                    dist[u] = dv + len;
                    source[u] = source[v];
                    heap.push({dist[u], u});
                });
            }
            // sides: components of the unblocked graph touching the wound; each fed one at its nearest inlet
            std::map<std::int32_t, Side> sides;   // by the group feeding it
            bool direct = false;
            std::int32_t directGroup = -1;
            for (auto v : own) {
                if (group[v] >= 0) { direct = true; directGroup = group[v]; }
                neighbours(v, [&](std::size_t u, double len) {
                    if (off[u] || !(dist[u] < INF)) return;
                    const double path = dist[u] + len;
                    const auto g = source[u];
                    auto it = sides.find(g);
                    if (it == sides.end()) sides.emplace(g, Side{g, path});
                    else it->second.pathMm = std::min(it->second.pathMm, path);
                });
            }
            NetWound nw{i, {}, transected[i] != 0};
            if (direct) nw.sides.push_back({directGroup, 0.});
            for (const auto& [g, side] : sides)
                if (!direct || g != directGroup) nw.sides.push_back(side);
            net.wounds.push_back(std::move(nw));
        }
        // the proximal feeder: the group of the shortest side of the segment's first wound with a fed side
        std::int32_t proximal = 0;
        for (const auto& nw : net.wounds)
            if (!nw.sides.empty()) {
                proximal = std::min_element(nw.sides.begin(), nw.sides.end(),
                                            [](const Side& x, const Side& y) { return x.pathMm < y.pathMm; })->group;
                break;
            }
        net.treeFraction.assign(static_cast<std::size_t>(groups), number("supplyRetrogradeFraction"));
        net.treeFraction[static_cast<std::size_t>(proximal)] = 1.;
        nets_.push_back(std::move(net));
    }
}

// One network solve per segment: source pressure P (the class pressure at the site) through each feeder's tree resistance
// R_beyond / f to its inlet node, inlet nodes to orifice nodes along the sides' Poiseuille paths, each orifice to its
// wound's back-pressure by the orifice law dP = R_k q^2. Kirchhoff's current law with the orifices linearised at their last
// drop (damped fixed point, to 1e-12 relative); the solution is the wound's flow at the declared calibre, and, when the
// calibre is the grid floor (UNKNOWN below it), also at ``floorCalibreLowFraction`` and ``floorCalibreHighFraction`` of it.
void Fluid::network_flows(const std::vector<double>& back) {
    const auto sp = scene_->spacing();
    const double h = std::min({sp.x, sp.y, sp.z});
    const double mu = number("bloodViscosityPaS"), rho = number("bloodDensityKgPerM3"), k = number("entranceLossK");
    const double qref = number("supplyReferenceFlowMlPerMin") * 1e-6 / 60.;
    for (auto& w : wounds_) { w.flowMm3PerS = w.flowLowMm3PerS = w.flowHighMm3PerS = 0.; w.calibreUnknown = false; }
    for (const auto& net : nets_) {
        if (net.wounds.empty()) continue;
        const double declared = net.segment >= 0 ? segments_[net.segment].calibreMm : h;
        const bool floored = declared <= h * (1. + 1e-9);
        const double P = wounds_[net.wounds.front().wound].vesselPa;
        auto solve = [&](double d_mm, std::vector<double>* flows) {
            const double d = d_mm * 1e-3, lumen = M_PI * d_mm * d_mm / 4.;
            const double beyond = number("supplyReferencePressureMmHg") * MMHG_PA / qref *
                                  std::pow(number("supplyReferenceCalibreMm") / d_mm, number("supplyCalibreExponent"));
            const auto G = net.treeFraction.size();
            // orifices: (wound slot, area mm2); edges: (group, orifice, R)
            struct Orifice { std::size_t slot; double area; };
            std::vector<Orifice> orifices;
            struct Edge { std::size_t group, orifice; double r; };
            std::vector<Edge> edges;
            for (std::size_t s = 0; s < net.wounds.size(); ++s) {
                const auto& nw = net.wounds[s];
                if (nw.sides.empty()) continue;
                const double opening = std::min(wounds_[nw.wound].openingMm2, lumen);
                if (nw.transection) {
                    for (const auto& side : nw.sides) {
                        orifices.push_back({s, lumen});
                        edges.push_back({std::size_t(side.group), orifices.size() - 1,
                                         std::max(1e3, 128. * mu * side.pathMm * 1e-3 / (M_PI * d * d * d * d))});
                    }
                } else if (opening > 0.) {
                    orifices.push_back({s, opening});
                    for (const auto& side : nw.sides)
                        edges.push_back({std::size_t(side.group), orifices.size() - 1,
                                         std::max(1e3, 128. * mu * side.pathMm * 1e-3 / (M_PI * d * d * d * d))});
                }
            }
            const auto O = orifices.size();
            flows->assign(net.wounds.size(), 0.);
            if (!O) return;
            const auto N = G + O;
            std::vector<double> g(O, 0.), pb(O);
            for (std::size_t o = 0; o < O; ++o) {
                pb[o] = back[net.wounds[orifices[o].slot].wound];
                const double a = orifices[o].area * 1e-6, rk = k * rho / (2. * a * a);
                g[o] = P > pb[o] ? 1. / std::sqrt(rk * (P - pb[o])) : 0.;
            }
            std::vector<double> p(N, 0.);
            for (int iteration = 0; iteration < 200; ++iteration) {
                std::vector<double> A(N * N, 0.), b(N, 0.);
                for (std::size_t gi = 0; gi < G; ++gi) {
                    const double f = net.treeFraction[gi];
                    if (f > 0.) { A[gi * N + gi] += f / beyond; b[gi] += f / beyond * P; }
                    else A[gi * N + gi] += 1e-30;   // a feeder with no supply: its node floats with what it is joined to
                }
                for (const auto& e : edges) {
                    const auto i = e.group, j = G + e.orifice;
                    const double c = 1. / e.r;
                    A[i * N + i] += c; A[j * N + j] += c; A[i * N + j] -= c; A[j * N + i] -= c;
                }
                for (std::size_t o = 0; o < O; ++o) {
                    const auto j = G + o;
                    A[j * N + j] += g[o] + 1e-30;
                    b[j] += g[o] * pb[o];
                }
                // Gaussian elimination with partial pivoting (N is a few nodes)
                std::vector<double> M = A, x = b;
                for (std::size_t c = 0; c < N; ++c) {
                    std::size_t piv = c;
                    for (std::size_t r = c + 1; r < N; ++r)
                        if (std::fabs(M[r * N + c]) > std::fabs(M[piv * N + c])) piv = r;
                    if (piv != c) { for (std::size_t q = 0; q < N; ++q) std::swap(M[c * N + q], M[piv * N + q]); std::swap(x[c], x[piv]); }
                    if (!(std::fabs(M[c * N + c]) > 0.)) continue;
                    for (std::size_t r = c + 1; r < N; ++r) {
                        const double m = M[r * N + c] / M[c * N + c];
                        if (m == 0.) continue;
                        for (std::size_t q = c; q < N; ++q) M[r * N + q] -= m * M[c * N + q];
                        x[r] -= m * x[c];
                    }
                }
                for (std::size_t c = N; c-- > 0;) {
                    double sum = x[c];
                    for (std::size_t q = c + 1; q < N; ++q) sum -= M[c * N + q] * p[q];
                    p[c] = std::fabs(M[c * N + c]) > 0. ? sum / M[c * N + c] : 0.;
                }
                double change = 0.;
                for (std::size_t o = 0; o < O; ++o) {
                    const double drop = p[G + o] - pb[o];
                    const double a = orifices[o].area * 1e-6, rk = k * rho / (2. * a * a);
                    const double target = drop > 0. ? 1. / std::sqrt(rk * drop) : 0.;
                    const double next = g[o] > 0. && target > 0. ? std::sqrt(g[o] * target) : target;
                    change = std::max(change, std::fabs(next - g[o]) / std::max(next, 1e-300));
                    g[o] = next;
                }
                if (change < 1e-12) break;
            }
            for (std::size_t o = 0; o < O; ++o) {
                const double drop = p[G + o] - pb[o];
                const double a = orifices[o].area * 1e-6, rk = k * rho / (2. * a * a);
                if (drop > 0.) (*flows)[orifices[o].slot] += std::sqrt(drop / rk) * 1e9;
            }
        };
        std::vector<double> flows, low, high;
        solve(declared, &flows);
        if (floored) {
            solve(declared * number("floorCalibreLowFraction"), &low);
            solve(declared * number("floorCalibreHighFraction"), &high);
        }
        for (std::size_t s = 0; s < net.wounds.size(); ++s) {
            auto& w = wounds_[net.wounds[s].wound];
            w.flowMm3PerS = flows[s];
            w.calibreUnknown = floored;
            w.flowLowMm3PerS = floored ? low[s] : flows[s];
            w.flowHighMm3PerS = floored ? high[s] : flows[s];
        }
    }
}

void Fluid::bleeding(World& world, double h, bool* changed) {
    if (wounds_.empty()) return;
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

void Fluid::mark(std::int64_t cell) {
    dirty_.insert(cell);
    touched_.push_back(cell);
    ++liquidEpoch_;
}

std::int32_t Fluid::node(const MaterialGrid& grid, std::int64_t cell) {
    System& s = *sys_;
    const auto found = s.index.find(cell);
    if (found != s.index.end()) return found->second;
    const Geometry& geo = *geo_;
    const auto i = static_cast<std::int32_t>(s.cell.size());
    s.index.emplace(cell, i);
    const auto ijk = grid.index(cell);
    const double e = -dot(geo.down, scene_->to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])}));
    const std::uint64_t open = open_mask(grid, cell);
    double floor = e, ceil = e;
    if (open == ~std::uint64_t(0)) {
        floor = e - geo.halfCell;
        ceil = e + geo.halfCell;
    } else if (open) {
        double lo = INF, hi = -INF;
        for (auto bits = open; bits; bits &= bits - 1) {
            const int sub = __builtin_ctzll(bits);
            lo = std::min(lo, geo.eoff[sub]);
            hi = std::max(hi, geo.eoff[sub]);
        }
        floor = e + lo - geo.halfSub;
        ceil = e + hi + geo.halfSub;
    }
    s.cell.push_back(cell);
    s.cap.push_back(cap(grid, cell));
    s.open.push_back(open);
    s.floor.push_back(floor);
    s.ceil.push_back(ceil);
    const auto kept = std::lower_bound(heads_.begin(), heads_.end(), std::make_pair(cell, -INF));
    s.warm.push_back(kept != heads_.end() && kept->first == cell ? kept->second : std::numeric_limits<double>::quiet_NaN());
    s.up.push_back(-1);
    s.down.push_back(-2);   // no open downward face: floor (-1 is an open exit)
    s.downFace.push_back(-1);
    s.expanded.push_back(0);
    const auto held = liquid_.find(cell);
    s.q.push_back(held == liquid_.end() ? Quanta{} : held->second);
    if (s.reuse) s.rows.emplace_back();
    // Faces to the nodes already present, and sinks to open cells outside the region.
    for (int ax = 0; ax < 3; ++ax)
        for (int sgn : {-1, 1}) {
            auto q3 = ijk;
            q3[ax] += sgn;
            const bool outside_grid = q3[ax] < 0 || q3[ax] >= geo.shape[ax];
            std::int32_t j = -1;
            std::uint64_t nb_open = ~std::uint64_t(0);
            if (!outside_grid) {
                const auto nb = cell + sgn * geo.stride[ax];
                const auto f = s.index.find(nb);
                if (f != s.index.end()) {
                    j = f->second;
                    nb_open = s.open[static_cast<std::size_t>(j)];
                } else {
                    if (in_region(q3)) continue;   // joins when that cell does
                    nb_open = open_mask(grid, nb);
                    if (!nb_open) continue;
                }
            }
            // Open cross-section: sub-sample pairs open on both sides (the low cell's layer 3 against the high's 0).
            const std::uint64_t lowOpen = sgn > 0 ? open : nb_open, highOpen = sgn > 0 ? nb_open : open;
            const int pairs = geo.open_pairs(lowOpen, highOpen, ax);
            if (!pairs) continue;
            if (s.reuse) {
                const auto face = static_cast<std::int32_t>(s.fi.size());
                s.rows[i].faces[s.rows[i].count++] = face;
                if (j >= 0) s.rows[j].faces[s.rows[j].count++] = face;
            }
            if (ax == geo.upAxis) {
                const auto upper = sgn == geo.upSign ? j : i;
                const auto lower = sgn == geo.upSign ? i : j;
                if (upper >= 0) {
                    s.down[upper] = lower;
                    s.downFace[upper] = static_cast<std::int32_t>(s.fi.size());
                    if (lower >= 0) s.up[lower] = upper;
                }
            }
            const double area = double(pairs) / 16. * geo.faceArea[ax];
            if (j >= 0) {
                s.fi.push_back(sgn > 0 ? i : j);
                s.fj.push_back(sgn > 0 ? j : i);
                s.fsink.push_back(0.);
            } else {
                s.fi.push_back(i);
                s.fj.push_back(-1);
                const Vec3 at = scene_->to_ras({double(q3[0]), double(q3[1]), double(q3[2])});
                s.fsink.push_back(-dot(geo.down, at) - geo.halfCell);   // the outside cell's floor: liquid falls off
            }
            s.fax.push_back(static_cast<std::uint8_t>(ax));
            s.farea.push_back(area);
            s.fgeo.push_back(area * area / geo.length[ax]);
        }
    return i;
}

// The open in-region face neighbours of a wet node join the system (the cells its front can reach this substep).
void Fluid::expand(const MaterialGrid& grid, std::int32_t i) {
    System& s = *sys_;
    if (s.expanded[static_cast<std::size_t>(i)]) return;
    s.expanded[static_cast<std::size_t>(i)] = 1;
    const Geometry& geo = *geo_;
    const auto c = s.cell[static_cast<std::size_t>(i)];
    const auto ijk = grid.index(c);
    for (int ax = 0; ax < 3; ++ax)
        for (int sgn : {-1, 1}) {
            auto q3 = ijk;
            q3[ax] += sgn;
            if (q3[ax] < 0 || q3[ax] >= geo.shape[ax] || !in_region(q3)) continue;
            const auto nb = c + sgn * geo.stride[ax];
            if (!s.index.count(nb) && cap(grid, nb) > 0) node(grid, nb);
        }
}

void Fluid::begin_system(World& world) {
    const auto* grid = world.find<MaterialGrid>();
    System& s = *sys_;
    s.clear();
    touched_.clear();
    // Liquid outside the region runs off.
    for (auto it = liquid_.begin(); it != liquid_.end();) {
        if (in_region(grid->index(it->first))) { ++it; continue; }
        for (int k = 0; k < SPECIES; ++k) ledger_.spilled[k] += it->second[k];
        dirty_.insert(it->first);
        ++liquidEpoch_;
        it = liquid_.erase(it);
    }
    for (const auto& [cell, q] : liquid_) node(*grid, cell);
    const auto wet = static_cast<std::int32_t>(s.cell.size());
    for (std::int32_t i = 0; i < wet; ++i) expand(*grid, i);
}

// Liquid the sources, sinks and settling moved since the last substep, and the cells the last substep wetted.
void Fluid::sync_system(const MaterialGrid& grid, const std::vector<Sink>& sinks) {
    System& s = *sys_;
    for (auto cell : touched_) {
        const auto held = liquid_.find(cell);
        const auto f = s.index.find(cell);
        if (f != s.index.end()) s.q[static_cast<std::size_t>(f->second)] = held == liquid_.end() ? Quanta{} : held->second;
        else if (held != liquid_.end() && in_region(grid.index(cell))) node(grid, cell);
    }
    touched_.clear();
    for (std::size_t i = 0; i < s.cell.size(); ++i)
        if (!s.expanded[i] && sum(s.q[i]) > 0) expand(grid, static_cast<std::int32_t>(i));
    for (const auto& sink : sinks)
        if (sink.cell >= 0 && in_region(grid.index(sink.cell)) && cap(grid, sink.cell) > 0) node(grid, sink.cell);
}

// The heads of the tick's last moving substep, for the cells holding liquid: the next tick's warm start (state).
void Fluid::end_system() {
    System& s = *sys_;
    if (!s.moved) return;
    heads_.clear();
    for (std::size_t i = 0; i < s.cell.size(); ++i)
        if (sum(s.q[i]) > 0 && std::isfinite(s.warm[i])) heads_.push_back({s.cell[i], s.warm[i]});
    std::sort(heads_.begin(), heads_.end());
}

// FALL ROUTING (the kinematic part of the transport). Liquid with a free surface over an air gap (the surface of the cell
// below lies under its floor) falls through the face between them along the axis nearest gravity, at the solve's own
// flux Q = K_f (Phi_upper - Phi_lower) (K_f the same upwind conductance; a downward exit from the region spills at the
// outside cell's floor). Explicit upwind sweeps visit those faces from the lowest upper cell up; each moves
// min(V_upper, the room that brings the lower surface up to the upper floor, trunc(Q h_s / q)) integer quanta (exact,
// species split in proportion), so a quantum moves at most one cell per sweep and no cell goes negative or over its
// capacity: conservative and monotone at any sweep length. n = ceil(max Q h / V_upper) sweeps per substep (the volume
// Courant number of the fastest face at the start of the substep), at most ``maxFallSweeps``.
bool Fluid::fall(const MaterialGrid& grid, double h) {
    System& s = *sys_;
    const Geometry& geo = *geo_;
    const int ua = geo.upAxis;
    const double c = geo.across[ua];
    if (!(c > 0.) || !(geo.g > 0.)) return false;
    const double f0 = now_ms();
    const double qpm = 1. / quantum_mm3_;
    const double rho_s[3] = {number("bloodDensityKgPerM3"), number("irrigantDensityKgPerM3"), number("csfDensityKgPerM3")};
    const double mu_s[3] = {number("bloodViscosityPaS"), number("irrigantViscosityPaS"), number("csfViscosityPaS")};
    auto head = [&](std::size_t i) {
        const double fill = s.cap[i] > 0 ? std::min(1., double(sum(s.q[i])) / double(s.cap[i])) : 0.;
        return s.floor[i] + fill * (s.ceil[i] - s.floor[i]);
    };
    auto wet = [&](int i) { return i >= 0 && sum(s.q[i]) > 0; };
    auto full = [&](int i) {
        return wet(i) && sum(s.q[i]) >= s.cap[i] - std::max<std::int64_t>(64, s.cap[i] / 1000);
    };
    // Room below: what brings the lower cell's surface up to the upper cell's floor (0: in contact); an exit has room.
    auto room_under = [&](std::size_t upper, std::int64_t lower) -> std::int64_t {
        if (lower < 0) return std::numeric_limits<std::int64_t>::max();
        const auto b = static_cast<std::size_t>(lower);
        if (s.cap[b] <= 0) return 0;
        const auto v = sum(s.q[b]);
        const double span = s.ceil[b] - s.floor[b];
        const double level = span > 0. ? (s.floor[upper] - s.floor[b]) / span : 1.;
        if (level >= 1.) return s.cap[b] - v;
        if (level <= 0.) return 0;
        return std::max<std::int64_t>(0, static_cast<std::int64_t>(level * double(s.cap[b])) - v);
    };
    // Classify from the instantaneous state. Support climbs a continuous column from a floor. A saturated pool
    // spanning a drain also bears on its adjacent floor cells; its jet stays coupled to the pressure solve.
    auto classify = [&]() {
        const auto n = s.cell.size();
        s.supported.assign(n, 0);
        s.pressurized.assign(n, 0);
        for (std::size_t i = 0; i < n; ++i)
            if (wet(i) && (s.down[i] == -2 || s.farea[s.downFace[i]] < geo.faceArea[ua]))
                s.supported[i] = 1;   // solid bearing area, including the lip of a constriction
        for (std::size_t f = 0; f < s.fi.size(); ++f) {
            if (s.fax[f] == ua || s.fj[f] < 0) continue;
            const int i = s.fi[f], j = s.fj[f];
            if (s.down[i] == -2 && full(i) && wet(j)) s.supported[j] = 1;
            if (s.down[j] == -2 && full(j) && wet(i)) s.supported[i] = 1;
        }
        for (std::size_t i = 0; i < n; ++i) {
            if (!s.supported[i]) continue;
            for (int j = s.up[i]; wet(j) && !s.supported[j] &&
                 (full(s.down[j]) || room_under(j, s.down[j]) == 0); j = s.up[j])
                s.supported[j] = 1;
        }
        for (std::size_t i = 0; i < n; ++i) {
            if (!s.supported[i] || !full(i) || !wet(s.up[i])) continue;
            for (int j = static_cast<int>(i); wet(j) && !s.pressurized[j]; j = s.down[j])
                s.pressurized[j] = 1;
        }
    };
    classify();
    auto rate = [&](std::size_t f, std::size_t upper, std::int64_t lower) {   // Q (mm^3/s), the solve's own law
        const auto& q = s.q[upper];
        const auto v = sum(q);
        double rho = 0., mu = 0.;
        for (int k = 0; k < SPECIES; ++k) {
            rho += rho_s[k] * double(q[k]) / double(v);
            mu += mu_s[k] * double(q[k]) / double(v);
        }
        const double fu = s.cap[upper] > 0 ? std::min(1., double(v) / double(s.cap[upper])) : 0.;
        const double w = c * c + (1. - c * c) * fu * fu;
        const double below = lower < 0 ? s.fsink[f] : head(static_cast<std::size_t>(lower));
        return s.fgeo[f] * w * rho * geo.g / (SQUARE_DUCT * mu) * 1e-3 * std::max(0., head(upper) - below);
    };
    bool moved = false;
    int sweeps = 1;
    const int most = std::max(1, static_cast<int>(number("maxFallSweeps")));
    for (int pass = 0; pass < sweeps; ++pass) {
        s.cand.clear();
        double courant = 0.;
        for (std::size_t u = 0; u < s.cell.size(); ++u) {
            const int lower = s.down[u], f = s.downFace[u];
            if (f < 0 || !sum(s.q[u]) || s.pressurized[u]) continue;
            if (lower >= 0 && s.supported[lower] && full(lower)) continue;
            if (room_under(u, lower) <= 0 && (s.supported[u] || lower < 0 || s.supported[lower])) continue;
            s.cand.push_back(static_cast<std::int32_t>(u));
            // Volume Courant number of the face over the whole substep: its flux over the upper cell's capacity.
            if (pass == 0 && s.cap[u] > 0) courant = std::max(courant, rate(f, u, lower) * h * qpm / double(s.cap[u]));
        }
        if (s.cand.empty()) break;
        if (pass == 0) sweeps = std::clamp(static_cast<int>(std::ceil(courant)), 1, most);
        const double hs = h / sweeps;
        std::sort(s.cand.begin(), s.cand.end(), [&](std::int32_t a, std::int32_t b) {
            return geo.upSign > 0 ? s.cell[a] < s.cell[b] : s.cell[a] > s.cell[b];
        });
        s.newly.clear();
        for (const auto u : s.cand) {
            const int f = s.downFace[u], lower = s.down[u];
            const auto v = sum(s.q[u]);
            const auto room = room_under(u, lower);
            if (v <= 0 || room <= 0) continue;
            const double want = std::min(rate(f, u, lower) * hs * qpm, 9e15);
            const auto m = std::min({v, room, static_cast<std::int64_t>(want)});
            if (m <= 0) continue;
            const auto part = split(m, s.q[u]);
            for (int k = 0; k < SPECIES; ++k) s.q[u][k] -= part[k];
            s.nodeChanged[u] = 1;
            if (lower < 0) {   // off the region downward: spilled
                for (int k = 0; k < SPECIES; ++k) ledger_.spilled[k] += part[k];
            } else {
                const auto b = static_cast<std::size_t>(lower);
                if (!sum(s.q[b])) s.newly.push_back(static_cast<std::int32_t>(b));
                for (int k = 0; k < SPECIES; ++k) s.q[b][k] += part[k];
                s.nodeChanged[b] = 1;
            }
            timing_.fallQuanta += m;
            moved = true;
        }
        ++timing_.fallSweeps;
        for (const auto i : s.newly) {
            expand(grid, i);
            s.nodeChanged.resize(s.cell.size(), 0);
            s.pressurized.resize(s.cell.size(), 0);
            s.supported.resize(s.cell.size(), 0);
        }
    }
    if (moved) classify();
    timing_.fallMs += now_ms() - f0;
    return moved;
}

bool Fluid::step(World& world, double h, double* velocity, std::vector<Sink>* sinks) {
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    System& s = *sys_;
    const double a0 = now_ms();
    sync_system(*grid, *sinks);
    s.nodeChanged.assign(s.cell.size(), 0);
    bool moved = fall(*grid, h);
    const double qpm = 1. / quantum_mm3_;
    const double rho_s[3] = {number("bloodDensityKgPerM3"), number("irrigantDensityKgPerM3"), number("csfDensityKgPerM3")};
    const double mu_s[3] = {number("bloodViscosityPaS"), number("irrigantViscosityPaS"), number("csfViscosityPaS")};
    const auto n = s.cell.size();
    const auto nf = s.fi.size();
    for (auto* v : {&s.vol, &s.sinkq, &s.out, &s.in, &s.net}) v->assign(n, 0);
    for (auto* v : {&s.fill, &s.phi0, &s.store, &s.rho, &s.mu, &s.diag, &s.rhs}) v->assign(n, 0.);
    s.saturated.assign(n, 0);
    s.fixed.assign(n, 0);
    std::int64_t wet = 0;
    Quanta present{};
    for (std::size_t i = 0; i < n; ++i) {
        const auto& q = s.q[i];
        const auto v = sum(q);
        s.vol[i] = v;
        wet += v > 0;
        s.fill[i] = s.cap[i] > 0 ? std::min(1., double(v) / double(s.cap[i])) : 0.;
        s.phi0[i] = s.floor[i] + s.fill[i] * (s.ceil[i] - s.floor[i]);
        s.store[i] = double(s.cap[i]) * quantum_mm3_ / std::max(1e-9, s.ceil[i] - s.floor[i]);
        s.rho[i] = rho_s[IRRIGANT];
        s.mu[i] = mu_s[IRRIGANT];
        if (v > 0) {
            double rho = 0., mu = 0.;
            for (int k = 0; k < SPECIES; ++k) {
                present[k] |= q[k];
                rho += rho_s[k] * double(q[k]) / double(v);
                mu += mu_s[k] * double(q[k]) / double(v);
            }
            s.rho[i] = rho;
            s.mu[i] = mu;
        }
    }
    timing_.wet = std::max(timing_.wet, wet);
    // A fall face: a free surface over an air gap (fall routing moves it).
    auto fallFace = [&](std::size_t f) {
        if (s.fax[f] != geo.upAxis || !(geo.across[geo.upAxis] > 0.)) return false;
        if (s.fj[f] < 0) {   // a downward exit from the region
            const auto i = static_cast<std::size_t>(s.fi[f]);
            return s.fsink[f] < s.floor[i] && !s.pressurized[i];
        }
        const auto lo = static_cast<std::size_t>(s.fi[f]), hi = static_cast<std::size_t>(s.fj[f]);
        const auto upper = geo.upSign > 0 ? hi : lo, lower = geo.upSign > 0 ? lo : hi;
        // A nearly full supported cell can transmit pressure up into the next dry cell. Integer
        // truncation a quantum below the ceiling must not break a communicating vessel.
        if (s.supported[lower] &&
            s.vol[lower] >= s.cap[lower] - std::max<std::int64_t>(64, s.cap[lower] / 1000)) return false;
        return !s.pressurized[upper] && s.phi0[lower] < s.floor[upper];
    };
    // Only a supported column transmits pressure. A fed but unsupported stack can be completely full.
    for (std::size_t i = 0; i < n; ++i) {
        const auto u = s.up[i];
        // Full within a thousandth (truncation leaves full cells a few quanta short): saturated, and it takes its room.
        s.saturated[i] = s.pressurized[i] && s.vol[i] >= s.cap[i] - std::max<std::int64_t>(64, s.cap[i] / 1000) && u >= 0 &&
                         s.vol[static_cast<std::size_t>(u)] > 0;
    }
    for (std::size_t i = 0; i < n; ++i) {
        if (!s.saturated[i]) continue;
        auto j = static_cast<std::size_t>(s.up[i]);
        int guard = 0;
        while (s.saturated[j] && s.up[j] >= 0 && guard++ < 4096) j = static_cast<std::size_t>(s.up[j]);
        s.phi0[i] = std::max(s.phi0[i], s.phi0[j]);
        s.store[i] = 0.;
    }
    // Mobility and upwind wetted share (lagged heads): w = c^2 + (1 - c^2) f_up^2, c = |n . g^|.
    const double film = number("retainedFilmMm");
    s.kf.assign(nf, 0.);
    for (std::size_t f = 0; f < nf; ++f) {
        const auto i = static_cast<std::size_t>(s.fi[f]);
        std::size_t up_cell = i;
        if (fallFace(f)) continue;   // a free surface over an air gap falls (fall routing): not a face of the solve
        if (s.fj[f] >= 0) {
            const auto j = static_cast<std::size_t>(s.fj[f]);
            up_cell = s.phi0[i] >= s.phi0[j] ? i : j;
            if (s.fax[f] == geo.upAxis && (!s.vol[up_cell] || !s.supported[up_cell])) {
                const auto lower = geo.upSign > 0 ? i : j;
                if (s.supported[lower] && s.vol[lower] >= s.cap[lower] - std::max<std::int64_t>(64, s.cap[lower] / 1000))
                    up_cell = lower;
            }
        } else if (s.phi0[i] <= s.fsink[f]) {
            continue;
        }
        if (s.vol[up_cell] == 0) continue;
        if (!s.supported[up_cell] && !s.pressurized[up_cell]) continue;
        const double c = geo.across[s.fax[f]];
        // A film thinner than the retained film is held on its floor by surface tension: it does not spread sideways.
        // Its contact line advances onto a dry cell only when the film is at least twice the retained film (an equal
        // split leaves both sides a retained film); a thinner front is pinned. State-defined: more liquid moves it.
        if (c * c < .5) {
            const double depth = s.fill[up_cell] * (s.ceil[up_cell] - s.floor[up_cell]);
            if (depth < film) continue;
            const std::size_t down = s.fj[f] < 0 ? up_cell : (up_cell == i ? static_cast<std::size_t>(s.fj[f]) : i);
            if (s.fj[f] >= 0 && !s.vol[down] && depth < 2. * film) continue;
        }
        const double fu = s.fill[up_cell];
        const double w = c * c + (1. - c * c) * fu * fu;
        s.kf[f] = s.fgeo[f] * w * s.rho[up_cell] * geo.g / (SQUARE_DUCT * s.mu[up_cell]) * 1e-3;
    }
    // Backward Euler: (S/h) phi + sum K (phi_i - phi_j) = (S/h) phi0 (+ K phi_sink).
    for (std::size_t i = 0; i < n; ++i) {
        s.diag[i] = s.store[i] / h;
        s.rhs[i] = s.store[i] / h * s.phi0[i];
        if (s.saturated[i]) s.rhs[i] -= double(s.cap[i] - s.vol[i]) * quantum_mm3_ / h;   // it fills its remaining room
    }
    // Sink faces add to the diagonal; pair faces couple nodes. Only coupled nodes enter the iteration: a node without a
    // conducting pair face is solved exactly by one division.
    s.cidx.assign(n, -1);
    for (std::size_t f = 0; f < nf; ++f) {
        if (!(s.kf[f] > 0.)) continue;
        const auto i = static_cast<std::size_t>(s.fi[f]);
        s.diag[i] += s.kf[f];
        if (s.fj[f] < 0) {
            s.rhs[i] += s.kf[f] * s.fsink[f];
            continue;
        }
        s.diag[static_cast<std::size_t>(s.fj[f])] += s.kf[f];
        s.cidx[i] = s.cidx[static_cast<std::size_t>(s.fj[f])] = 0;
    }
    s.act.clear();
    for (std::size_t i = 0; i < n; ++i)
        if (s.cidx[i] == 0) {
            s.cidx[i] = static_cast<std::int32_t>(s.act.size());
            s.act.push_back(static_cast<std::int32_t>(i));
        }
    const auto m = s.act.size();
    timing_.coupled = std::max<std::int64_t>(timing_.coupled, static_cast<std::int64_t>(m));
    // Split each row into its strict lower and upper triangles once, outside the CG loop.
    s.adjStart.assign(m + 1, 0);
    s.adjSplit.assign(m, 0);
    if (s.reuse) {
        // Compact just the conducting entries. Re-evaluate every numerical
        // weight: even a one-quantum change can affect a later CG reduction.
        s.adjNode.clear();
        s.adjK.clear();
        for (std::size_t c = 0; c < m; ++c) {
            const int i = s.act[c];
            const auto& row = s.rows[i];
            s.adjSplit[c] = s.adjStart[c];
            for (int e = 0; e < row.count; ++e) {
                const int f = row.faces[e];
                if (!(s.kf[f] > 0.) || s.fj[f] < 0) continue;
                const int j = s.fi[f] == i ? s.fj[f] : s.fi[f];
                s.adjSplit[c] += j < i;
                s.adjNode.push_back(s.cidx[j]);
                s.adjK.push_back(s.kf[f]);
            }
            s.adjStart[c + 1] = static_cast<std::int32_t>(s.adjNode.size());
        }
    } else {
        for (std::size_t f = 0; f < nf; ++f) {
            if (!(s.kf[f] > 0.) || s.fj[f] < 0) continue;
            const auto i = s.cidx[s.fi[f]], j = s.cidx[s.fj[f]];
            ++s.adjStart[i + 1];
            ++s.adjStart[j + 1];
            ++s.adjSplit[std::max(i, j)];
        }
        for (std::size_t c = 0; c < m; ++c) s.adjStart[c + 1] += s.adjStart[c];
        s.adjNode.resize(static_cast<std::size_t>(s.adjStart[m]));
        s.adjK.resize(static_cast<std::size_t>(s.adjStart[m]));
        {
            std::vector<std::int32_t>& fillAt = s.adjFace;
            fillAt.resize(m);
            for (std::size_t i = 0; i < m; ++i) {
                fillAt[i] = s.adjStart[i] + s.adjSplit[i];
                s.adjSplit[i] = s.adjStart[i];
            }
            for (std::size_t f = 0; f < nf; ++f) {
                if (!(s.kf[f] > 0.) || s.fj[f] < 0) continue;
                const auto ci = static_cast<std::size_t>(s.cidx[static_cast<std::size_t>(s.fi[f])]);
                const auto cj = static_cast<std::size_t>(s.cidx[static_cast<std::size_t>(s.fj[f])]);
                const auto lo = std::min(ci, cj), hi = std::max(ci, cj);
                s.adjNode[fillAt[lo]] = static_cast<std::int32_t>(hi);
                s.adjK[fillAt[lo]++] = s.kf[f];
                s.adjNode[s.adjSplit[hi]] = static_cast<std::int32_t>(lo);
                s.adjK[s.adjSplit[hi]++] = s.kf[f];
            }
        }
    }
    for (const auto& sink : *sinks) {   // quanta the suction sinks ask of each node this substep
        const auto found = s.index.find(sink.cell);
        if (found == s.index.end()) continue;
        s.sinkq[static_cast<std::size_t>(found->second)] += sink.demand;
        s.rhs[static_cast<std::size_t>(found->second)] -= double(sink.demand) * quantum_mm3_ / h;
    }
    for (std::size_t i = 0; i < n; ++i)   // no storage and no conducting face: the head stays (decoupled)
        if (!(s.diag[i] > 0.)) {
            s.fixed[i] = 1;
            s.diag[i] = 1.;
            s.rhs[i] = s.phi0[i];
        }
    const bool packed = s.reuse && !s.scalarPressure && m >= 32;
    if (packed) {
        // A lower neighbour must be solved earlier and an upper neighbour
        // later. Bucket by longest lower path once per substep. Consecutive
        // nodes in each bucket are independent, hiding FP divide latency
        // in both IC sweeps. The node numbers and CG reductions never move.
        // The rebuild-only face scratch is unused on this path.
        auto& depth = s.adjFace;
        auto& cursor = s.touchStart;
        depth.resize(m);
        cursor.assign(m + 1, 0);
        for (std::size_t i = 0; i < m; ++i) {
            int level = 0;
            for (auto e = s.adjStart[i]; e < s.adjSplit[i]; ++e)
                level = std::max(level, 1 + depth[s.adjNode[e]]);
            depth[i] = level;
            ++cursor[level + 1];
        }
        for (std::size_t i = 0; i < m; ++i) cursor[i + 1] += cursor[i];
        s.pressure.resize(m);
        for (std::size_t i = 0; i < m; ++i) {
            auto& row = s.pressure[cursor[depth[i]]++];
            row.node = static_cast<std::int32_t>(i);
            const int lower = s.adjSplit[i] - s.adjStart[i];
            const int upper = s.adjStart[i + 1] - s.adjSplit[i];
            row.split = std::clamp(3, lower, 6 - upper);
            for (int j = 0; j < 6; ++j) {
                row.col[j] = static_cast<std::int32_t>(m);
                row.k[j] = 0.;
            }
            for (auto e = s.adjStart[i]; e < s.adjStart[i + 1]; ++e) {
                const int j = e < s.adjSplit[i] ? e - s.adjStart[i] : row.split + (e - s.adjSplit[i]);
                row.col[j] = s.adjNode[e];
                row.k[j] = s.adjK[e];
            }
        }
    }
    timing_.assemblyMs += now_ms() - a0;
    // Preconditioner: incomplete Cholesky with no fill. The face graph of a voxel grid is bipartite (no two neighbours
    // of a cell are neighbours), so IC(0) is exactly M = (D + L) D^-1 (D + L^T) with d_i = a_ii - sum_{k<i} a_ik^2 / d_k.
    auto& dg = s.diagc;
    auto factor = [&]() {
        s.dc.assign(m, 0.);
        for (std::size_t i = 0; i < m; ++i) {
            double di = dg[i];
            for (auto e = s.adjStart[i]; e < s.adjSplit[i]; ++e) {
                const auto k = static_cast<std::size_t>(s.adjNode[static_cast<std::size_t>(e)]);
                di -= s.adjK[e] * s.adjK[e] / s.dc[k];
            }
            s.dc[i] = di > 1e-12 * dg[i] ? di : dg[i];
        }
    };
    auto precondition = [&](const std::vector<double>& r, std::vector<double>& z) {
        if (packed) {
            for (const auto& row : s.pressure) {
                const int i = row.node;
                double y = r[i];
                if (row.split == 3) {
                    for (int j = 0; j < 3; ++j) y += row.k[j] * z[row.col[j]];
                } else {
                    for (int j = 0; j < row.split; ++j) y += row.k[j] * z[row.col[j]];
                }
                z[i] = y / s.dc[i];
            }
            for (std::size_t a = m; a-- > 0;) {
                const auto& row = s.pressure[a];
                const int i = row.node;
                double y = 0.;
                if (row.split == 3) {
                    for (int j = 3; j < 6; ++j) y += row.k[j] * z[row.col[j]];
                } else {
                    for (int j = row.split; j < 6; ++j) y += row.k[j] * z[row.col[j]];
                }
                z[i] += y / s.dc[i];
            }
            return;
        }
        for (std::size_t i = 0; i < m; ++i) {
            double y = r[i];
            for (auto e = s.adjStart[i]; e < s.adjSplit[i]; ++e) y += s.adjK[e] * z[s.adjNode[e]];
            z[i] = y / s.dc[i];
        }
        for (std::size_t i = m; i-- > 0;) {
            double y = 0.;
            for (auto e = s.adjSplit[i]; e < s.adjStart[i + 1]; ++e) y += s.adjK[e] * z[s.adjNode[e]];
            z[i] += y / s.dc[i];
        }
    };
    auto apply = [&](const std::vector<double>& x, std::vector<double>& y) {
        if (packed) {
            for (const auto& row : s.pressure) {
                const int i = row.node;
                double v = dg[i] * x[i];
                for (int j = 0; j < 6; ++j) v -= row.k[j] * x[row.col[j]];
                y[i] = v;
            }
            return;
        }
        for (std::size_t i = 0; i < m; ++i) {
            double v = dg[i] * x[i];
            for (auto e = s.adjStart[i]; e < s.adjStart[i + 1]; ++e)
                v -= s.adjK[static_cast<std::size_t>(e)] * x[static_cast<std::size_t>(s.adjNode[static_cast<std::size_t>(e)])];
            y[i] = v;
        }
    };
    const double s0 = now_ms();
    auto& x = s.x;
    auto& xc = s.xc;
    auto& r = s.rc;
    auto& z = s.zc;
    auto& p = s.pc;
    auto& ap = s.apc;
    x = s.phi0;
    for (auto* v : {&r, &ap, &dg}) v->assign(m, 0.);
    for (auto* v : {&xc, &z, &p}) v->assign(m + (packed ? 1 : 0), 0.);
    // Padded terms read only this sentinel. With IEEE round-to-nearest,
    // adding -0 in the triangular solves and subtracting +0 in A*x both
    // preserve every finite value, including either sign of zero.
    if (packed) z[m] = -0.;
    for (std::size_t i = 0; i < n; ++i)   // warm start: the last solved head of a cell that stays under liquid
        if (s.saturated[i] && std::isfinite(s.warm[i])) x[i] = s.warm[i];
    // F7, ``fluidSolveRevision`` 1: the previous substep's heads of EVERY node that has one are the second candidate start;
    // the first pass takes whichever leaves the smaller residual (the same system, solved to the same tolerance).
    std::vector<double> xalt;
    if (solveRevision_ >= 1) {
        xalt = x;
        for (std::size_t i = 0; i < n; ++i)
            if (std::isfinite(s.warm[i])) xalt[i] = s.warm[i];
    }
    const double tolerance = .1 / (h * qpm);   // residual (mm^3/s) whose flux over h is under 0.1 quanta
    int it = 0;
    double traceInitial = -1.;
    int tracePicards = 0;
    std::array<int, 4> passIterations{}, passSwitched{};
    std::array<double, 4> passResidual{};
    // F7 (``fluidSolveRevision`` 1): the cells the last substep had to switch (below) are switched from the start, which
    // spares the passes that find them again; a carried switch the solution does not need (its head under the cell's
    // ceiling) discards the attempt and the canonical sequence from the unswitched system runs instead.
    std::vector<std::size_t> switchedNodes, preNodes;
    std::vector<double> diag0, rhs0, store0, x0;
    std::vector<std::uint8_t> fixed0;
    const auto make_conduit = [&](std::size_t i) {
        // It takes exactly its remaining room over the substep, then passes the rest on.
        s.diag[i] -= s.store[i] / h;
        s.rhs[i] -= s.store[i] / h * s.phi0[i];
        s.rhs[i] -= double(s.cap[i] - s.vol[i]) * quantum_mm3_ / h;
        s.store[i] = 0.;
        if (!(s.diag[i] > 0.)) { s.fixed[i] = 1; s.diag[i] = 1.; s.rhs[i] = s.phi0[i]; }
    };
    if (solveRevision_ >= 1 && !switchedCells_.empty()) {
        diag0 = s.diag; rhs0 = s.rhs; store0 = s.store; fixed0 = s.fixed; x0 = x;
        for (auto cell : switchedCells_) {
            const auto found = s.index.find(cell);
            if (found == s.index.end()) continue;
            const auto i = static_cast<std::size_t>(found->second);
            if (!(s.store[i] > 0.)) continue;
            make_conduit(i);
            preNodes.push_back(i);
            switchedNodes.push_back(i);
        }
    }
    // A free-surface cell the solve would fill past its capacity fills and becomes a conduit (no storage): re-solve
    // (at most three times), so the linear storage law never asks a full cell to store.
    const auto passes = [&]() -> bool {
    for (int picard = 0; picard < 4; ++picard) {
        for (std::size_t i = 0; i < n; ++i)
            if (s.cidx[i] < 0) x[i] = s.rhs[i] / s.diag[i];
        for (std::size_t c = 0; c < m; ++c) {
            const auto i = static_cast<std::size_t>(s.act[c]);
            dg[c] = s.diag[i];
            xc[c] = x[i];
        }
        const double factorStart = now_ms();
        factor();
        const double cgStart = now_ms();
        timing_.factorMs += cgStart - factorStart;
        apply(xc, ap);
        double worst = 0.;
        for (std::size_t c = 0; c < m; ++c) {
            r[c] = s.rhs[static_cast<std::size_t>(s.act[c])] - ap[c];
            worst = std::max(worst, std::fabs(r[c]));
        }
        if (picard == 0 && solveRevision_ >= 1) {
            std::vector<double> xa(m + (packed ? 1 : 0), 0.), apa(m, 0.);
            for (std::size_t c = 0; c < m; ++c) xa[c] = xalt[static_cast<std::size_t>(s.act[c])];
            apply(xa, apa);
            double worstAlt = 0.;
            for (std::size_t c = 0; c < m; ++c) worstAlt = std::max(worstAlt, std::fabs(s.rhs[static_cast<std::size_t>(s.act[c])] - apa[c]));
            if (worstAlt < worst) {
                for (std::size_t c = 0; c < m; ++c) {
                    xc[c] = xa[c];
                    ap[c] = apa[c];
                    r[c] = s.rhs[static_cast<std::size_t>(s.act[c])] - ap[c];
                }
                worst = worstAlt;
            }
        }
        if (picard == 0) traceInitial = worst;
        tracePicards = picard + 1;
        passResidual[static_cast<std::size_t>(picard)] = worst;
        const int itBefore = it;
        if (worst > tolerance) {
            precondition(r, z);
            double rz = 0.;
            for (std::size_t c = 0; c < m; ++c) {
                p[c] = z[c];
                rz += r[c] * z[c];
            }
            for (int k = 0; k < 400; ++k) {
                ++it;
                apply(p, ap);
                double pap = 0.;
                for (std::size_t c = 0; c < m; ++c) pap += p[c] * ap[c];
                if (!(pap > 0.)) break;
                const double alpha = rz / pap;
                worst = 0.;
                for (std::size_t c = 0; c < m; ++c) {
                    xc[c] += alpha * p[c];
                    r[c] -= alpha * ap[c];
                    worst = std::max(worst, std::fabs(r[c]));
                }
                if (worst <= tolerance) break;
                precondition(r, z);
                double rz1 = 0.;
                for (std::size_t c = 0; c < m; ++c) rz1 += r[c] * z[c];
                const double beta = rz1 / rz;
                rz = rz1;
                for (std::size_t c = 0; c < m; ++c) p[c] = z[c] + beta * p[c];
            }
        }
        timing_.cgMs += now_ms() - cgStart;
        passIterations[static_cast<std::size_t>(picard)] = it - itBefore;
        for (std::size_t c = 0; c < m; ++c) x[static_cast<std::size_t>(s.act[c])] = xc[c];
        if (picard == 3) break;
        auto& net = s.p;   // net inflow over the substep (quanta), reusing the scratch
        net.assign(n, 0.);
        for (std::size_t f = 0; f < nf; ++f) {
            if (!(s.kf[f] > 0.)) continue;
            const auto i = static_cast<std::size_t>(s.fi[f]);
            if (s.fj[f] < 0) { net[i] -= h * s.kf[f] * std::max(0., x[i] - s.fsink[f]) * qpm; continue; }
            const auto j = static_cast<std::size_t>(s.fj[f]);
            const double q = h * s.kf[f] * (x[i] - x[j]) * qpm;
            net[i] -= q;
            net[j] += q;
        }
        if (!preNodes.empty()) {   // a carried switch is needed only if the cell's head reaches its ceiling
            for (auto i : preNodes)
                if (x[i] < s.ceil[i] - 1e-4) return false;
            preNodes.clear();
        }
        bool switched = false;
        for (std::size_t i = 0; i < n; ++i) {
            if (s.store[i] > 0. && double(s.vol[i]) + net[i] - double(s.sinkq[i]) > double(s.cap[i]) + .5) {
                make_conduit(i);
                if (solveRevision_ >= 1) switchedNodes.push_back(i);
                switched = true;
                ++passSwitched[static_cast<std::size_t>(picard)];
            }
        }
        if (!switched) break;
    }
    return true;
    };
    if (!passes()) {   // the carried switches did not hold: start again from the unswitched system and the same heads
        s.diag = diag0; s.rhs = rhs0; s.store = store0; s.fixed = fixed0; x = x0;
        preNodes.clear();
        switchedNodes.clear();
        passIterations = {};
        passSwitched = {};
        passes();
    }
    if (solveRevision_ >= 1) {
        switchedCells_.clear();
        for (auto i : switchedNodes) switchedCells_.push_back(s.cell[i]);
        std::sort(switchedCells_.begin(), switchedCells_.end());
        switchedCells_.erase(std::unique(switchedCells_.begin(), switchedCells_.end()), switchedCells_.end());
    }
    if (traceOn_) {
        StepTrace t;
        t.substep = static_cast<std::int32_t>(trace_.size());
        t.nodes = static_cast<std::int32_t>(n);
        t.coupled = static_cast<std::int32_t>(m);
        t.saturated = static_cast<std::int32_t>(std::count(s.saturated.begin(), s.saturated.end(), 1));
        t.picards = tracePicards;
        for (int k = 0; k < 4; ++k) { t.passIterations[k] = passIterations[k]; t.passSwitched[k] = passSwitched[k]; t.passResidual[k] = passResidual[k]; }
        t.iterations = it;
        t.faces = static_cast<std::int32_t>(nf);
        t.toleranceMmS = tolerance;
        t.initialResidual = traceInitial;
        for (std::size_t f = 0; f < nf; ++f) t.activeFaces += s.kf[f] > 0.;
        for (std::size_t i = 0; i < n; ++i)
            if (std::isfinite(s.warm[i])) {
                const double d = std::fabs(x[i] - s.warm[i]);
                t.solutionMovedMax = std::max(t.solutionMovedMax, d);
                t.nodesSolutionMoved += d > 1e-6;
            }
        // The same final system solved from the previous substep's heads for EVERY node (not only the saturated ones).
        std::vector<double> xd(m + 1, 0.), rd(m, 0.), zd(m + 1, 0.), pd(m + 1, 0.), apd(m, 0.);
        zd[m] = -0.;
        for (std::size_t c = 0; c < m; ++c) {
            const auto i = static_cast<std::size_t>(s.act[c]);
            xd[c] = std::isfinite(s.warm[i]) ? s.warm[i] : s.phi0[i];
        }
        apply(xd, apd);
        double w2 = 0.;
        for (std::size_t c = 0; c < m; ++c) {
            rd[c] = s.rhs[static_cast<std::size_t>(s.act[c])] - apd[c];
            w2 = std::max(w2, std::fabs(rd[c]));
        }
        t.initialResidualAllWarm = w2;
        {   // the nodes of largest residual (all-warm start), and what changed in the system since the last traced substep
            std::vector<std::pair<double, std::size_t>> order2;
            for (std::size_t c = 0; c < m; ++c) order2.push_back({std::fabs(rd[c]), c});
            std::sort(order2.begin(), order2.end(), std::greater<>());
            for (std::size_t k = 0; k < std::min<std::size_t>(5, order2.size()); ++k) {
                const auto c = order2[k].second;
                const auto i = static_cast<std::size_t>(s.act[c]);
                StepTrace::Worst wst;
                wst.cell = s.cell[i]; wst.saturated = s.saturated[i]; wst.vol = s.vol[i]; wst.cap = s.cap[i];
                wst.phi0 = s.phi0[i]; wst.warm = s.warm[i]; wst.x = x[i]; wst.residual = rd[c]; wst.diag = s.diag[i]; wst.rhs = s.rhs[i];
                t.worst.push_back(wst);
            }
            std::map<std::pair<std::int64_t, std::int64_t>, std::pair<double, std::int32_t>> now;
            for (std::size_t f = 0; f < nf; ++f) {
                if (!(s.kf[f] > 0.)) continue;
                const auto a = s.cell[static_cast<std::size_t>(s.fi[f])];
                const auto b = s.fj[f] >= 0 ? s.cell[static_cast<std::size_t>(s.fj[f])] : -1 - s.cell[static_cast<std::size_t>(s.fi[f])];
                const std::int32_t upwind = s.fj[f] < 0 ? 0 : (s.phi0[static_cast<std::size_t>(s.fi[f])] >= s.phi0[static_cast<std::size_t>(s.fj[f])] ? 0 : 1);
                now[{a, b}] = {s.kf[f], upwind};
                const auto old = traceKf_.find({a, b});
                if (old == traceKf_.end()) { ++t.facesNew; continue; }
                const double rel = std::fabs(old->second.first - s.kf[f]) / std::max(1e-300, s.kf[f]);
                t.kfRelMax = std::max(t.kfRelMax, rel);
                t.facesChanged += rel > 1e-9;
                t.facesFlipped += old->second.second != upwind;
            }
            traceKf_ = std::move(now);
            std::map<std::int64_t, std::pair<std::int64_t, std::uint8_t>> nowNode;
            for (std::size_t i = 0; i < n; ++i) {
                nowNode[s.cell[i]] = {s.vol[i], s.saturated[i]};
                const auto old = traceNode_.find(s.cell[i]);
                if (old == traceNode_.end()) continue;
                t.saturationFlips += old->second.second != s.saturated[i];
                t.volumeChanged += old->second.first != s.vol[i];
            }
            traceNode_ = std::move(nowNode);
        }
        int it2 = 0;
        if (w2 > tolerance) {
            precondition(rd, zd);
            double rz = 0.;
            for (std::size_t c = 0; c < m; ++c) { pd[c] = zd[c]; rz += rd[c] * zd[c]; }
            for (int k = 0; k < 400; ++k) {
                ++it2;
                apply(pd, apd);
                double pap = 0.;
                for (std::size_t c = 0; c < m; ++c) pap += pd[c] * apd[c];
                if (!(pap > 0.)) break;
                const double alpha = rz / pap;
                w2 = 0.;
                for (std::size_t c = 0; c < m; ++c) {
                    xd[c] += alpha * pd[c];
                    rd[c] -= alpha * apd[c];
                    w2 = std::max(w2, std::fabs(rd[c]));
                }
                if (w2 <= tolerance) break;
                precondition(rd, zd);
                double rz1 = 0.;
                for (std::size_t c = 0; c < m; ++c) rz1 += rd[c] * zd[c];
                const double beta = rz1 / rz;
                rz = rz1;
                for (std::size_t c = 0; c < m; ++c) pd[c] = zd[c] + beta * pd[c];
            }
        }
        t.iterationsAllWarm = it2;
        t.sourceQuanta = ledger_.bled[BLOOD] + ledger_.irrigated[IRRIGANT] + ledger_.declared[BLOOD];   // cumulative; differenced by the reader
        t.spilledQuanta = ledger_.spilled[0] + ledger_.spilled[1] + ledger_.spilled[2];
        trace_.push_back(t);
    }
    timing_.solveMs += now_ms() - s0;
    timing_.iterations += it;
    timing_.nodes = std::max<std::int64_t>(timing_.nodes, static_cast<std::int64_t>(n));
    // Integer fluxes (toward zero), then the limiter.
    const double l0 = now_ms();
    auto& flux = s.flux;
    flux.assign(nf, 0);
    for (std::size_t f = 0; f < nf; ++f) {
        if (!(s.kf[f] > 0.)) continue;
        const auto i = static_cast<std::size_t>(s.fi[f]);
        const double other = s.fj[f] >= 0 ? x[static_cast<std::size_t>(s.fj[f])] : s.fsink[f];
        double q = h * s.kf[f] * (x[i] - other) * qpm;
        if (s.fj[f] < 0 && q < 0.) q = 0.;
        flux[f] = static_cast<std::int64_t>(std::trunc(std::clamp(q, -9e15, 9e15)));
    }
    auto& out = s.out;
    auto& in = s.in;
    auto tally = [&]() {
        std::fill(out.begin(), out.end(), 0);
        std::fill(in.begin(), in.end(), 0);
        for (std::size_t f = 0; f < nf; ++f) {
            const auto q = flux[f];
            if (!q) continue;
            const auto i = static_cast<std::size_t>(s.fi[f]);
            if (s.fj[f] < 0) { out[i] += q; continue; }
            const auto j = static_cast<std::size_t>(s.fj[f]);
            if (q > 0) { out[i] += q; in[j] += q; }
            else { out[j] -= q; in[i] -= q; }
        }
    };
    // Limiter: a cell left over capacity gives its excess back along its largest inflow; a cell left negative takes
    // its deficit back from its largest outflow. Each correction is one face's integer on both sides (exact); excess
    // travels upstream and deficit downstream along the acyclic flow, so the loop ends; a bound falls back to zeroing.
    if (!s.reuse) {
        s.touchStart.assign(n + 1, 0);
        for (std::size_t f = 0; f < nf; ++f) {
            if (!flux[f]) continue;
            ++s.touchStart[static_cast<std::size_t>(s.fi[f]) + 1];
            if (s.fj[f] >= 0) ++s.touchStart[static_cast<std::size_t>(s.fj[f]) + 1];
        }
        for (std::size_t i = 0; i < n; ++i) s.touchStart[i + 1] += s.touchStart[i];
        s.touchFace.resize(static_cast<std::size_t>(s.touchStart[n]));
        {
            std::vector<std::int32_t>& at = s.adjFace;
            at.assign(s.touchStart.begin(), s.touchStart.end() - 1);
            for (std::size_t f = 0; f < nf; ++f) {
                if (!flux[f]) continue;
                s.touchFace[static_cast<std::size_t>(at[static_cast<std::size_t>(s.fi[f])]++)] = static_cast<std::int32_t>(f);
                if (s.fj[f] >= 0) s.touchFace[static_cast<std::size_t>(at[static_cast<std::size_t>(s.fj[f])]++)] = static_cast<std::int32_t>(f);
            }
        }
    }
    // Include zero fluxes on the cached path: they cannot win a correction
    // or transfer quanta. Ties still see exactly the original face order.
    auto incident = [&](std::size_t i) {
        if (s.reuse) return s.rows[i];
        System::Row row{};
        for (auto e = s.touchStart[i]; e < s.touchStart[i + 1]; ++e)
            row.faces[row.count++] = s.touchFace[e];
        return row;
    };
    tally();
    auto received = [&](std::size_t i, std::size_t f) {   // what face f brings into i (negative: takes out)
        if (s.fj[f] < 0) return -flux[f];
        return static_cast<std::size_t>(s.fi[f]) == i ? -flux[f] : flux[f];
    };
    auto& vol = s.vol;
    auto& sinkq = s.sinkq;
    auto& net = s.net;
    std::deque<std::size_t> work;
    for (std::size_t i = 0; i < n; ++i) {
        net[i] = in[i] - out[i];
        const auto after = vol[i] + net[i] - sinkq[i];
        if (after < 0 || after > s.cap[i]) work.push_back(i);
    }
    std::int64_t corrections = 0;
    const std::int64_t bound = 64 * static_cast<std::int64_t>(n) + 1024;
    while (!work.empty() && corrections < bound) {
        const auto i = work.front();
        work.pop_front();
        auto after = vol[i] + net[i] - sinkq[i];
        while ((after > s.cap[i] || after < 0) && corrections < bound) {
            ++corrections;
            if (after < 0 && sinkq[i] > 0) {   // a sink takes only what reaches it
                const auto cut = std::min(sinkq[i], -after);
                sinkq[i] -= cut;
                after += cut;
                continue;
            }
            const bool over = after > s.cap[i];
            std::size_t best = nf;
            std::int64_t bestAmount = 0;
            const auto row = incident(i);
            for (int e = 0; e < row.count; ++e) {
                const auto f = static_cast<std::size_t>(row.faces[e]);
                const auto rv = received(i, f);
                if ((over && rv > bestAmount) || (!over && -rv > bestAmount)) { best = f; bestAmount = over ? rv : -rv; }
            }
            if (best == nf) break;
            const auto fix = std::min(bestAmount, over ? after - s.cap[i] : -after);
            // Shrink face ``best`` by ``fix`` toward zero.
            flux[best] += flux[best] > 0 ? -fix : fix;
            net[i] += over ? -fix : fix;
            if (s.fj[best] >= 0) {
                const auto fi = static_cast<std::size_t>(s.fi[best]), fj = static_cast<std::size_t>(s.fj[best]);
                const auto o = fi == i ? fj : fi;
                net[o] += over ? fix : -fix;
                const auto oa = vol[o] + net[o] - sinkq[o];
                if (oa > s.cap[o] || oa < 0) work.push_back(o);
            }
            after = vol[i] + net[i] - sinkq[i];
        }
    }
    timing_.limiterPasses += corrections;
    if (!work.empty()) {   // the bound: zero every flux of a cell still in violation until none is
        for (bool again = true; again;) {
            again = false;
            tally();
            for (std::size_t i = 0; i < n; ++i) {
                sinkq[i] = std::max<std::int64_t>(0, std::min(sinkq[i], vol[i] + in[i] - out[i]));
                const auto after = vol[i] + in[i] - out[i] - sinkq[i];
                if (after >= 0 && after <= s.cap[i]) continue;
                const auto row = incident(i);
                for (int e = 0; e < row.count; ++e) {
                    const auto f = static_cast<std::size_t>(row.faces[e]);
                    if (!flux[f]) continue;
                    flux[f] = 0;
                    again = true;
                }
            }
        }
    }
    double vmax = 0.;
    // A single species needs no mixing order. Scatter the limited face
    // integers directly; the limiter guarantees each final volume fits.
    if (s.reuse && std::count(present.begin(), present.end(), 0) == SPECIES - 1) {
        const int k = static_cast<int>(std::find_if(present.begin(), present.end(), [](auto v) { return v != 0; }) - present.begin());
        for (std::size_t f = 0; f < nf; ++f) {
            if (!flux[f]) continue;
            s.q[s.fi[f]][k] -= flux[f];
            if (s.fj[f] >= 0) s.q[s.fj[f]][k] += flux[f];
            else ledger_.spilled[k] += flux[f];
            const auto amount = std::abs(flux[f]);
            timing_.movedQuanta += amount;
            vmax = std::max(vmax, double(amount) * quantum_mm3_ / h / std::max(1e-9, s.farea[f]));
            moved = true;
        }
        for (std::size_t i = 0; i < n; ++i) s.nodeChanged[i] |= s.q[i][k] != vol[i];
    } else {
        tally();
        // Apply. Every nonzero flux runs from the higher solved head to the lower, so the flow graph is acyclic: visiting
        // cells by descending head, a cell's inflow is complete before it gives; its outflow is split over the species of
        // what it holds plus what it received (exact), then over its faces in face order.
        auto& order = s.order;
        order.clear();
        for (std::size_t i = 0; i < n; ++i)
            if (out[i] || in[i]) order.push_back(static_cast<std::int32_t>(i));
        std::sort(order.begin(), order.end(), [&](std::int32_t a, std::int32_t b) {
            const auto ua = static_cast<std::size_t>(a), ub = static_cast<std::size_t>(b);
            return x[ua] != x[ub] ? x[ua] > x[ub] : s.cell[ua] < s.cell[ub];
        });
        s.gain.assign(n, Quanta{});
        for (const auto oi : order) {
            const auto i = static_cast<std::size_t>(oi);
            if (!out[i] && !sum(s.gain[i])) continue;
            Quanta avail = s.q[i];
            for (int k = 0; k < SPECIES; ++k) avail[k] += s.gain[i][k];
            if (out[i] > 0) {
                auto pool = split(std::min(out[i], sum(avail)), avail);
                for (int k = 0; k < SPECIES; ++k) avail[k] -= pool[k];
                auto left = sum(pool);
                const auto row = incident(i);
                for (int e = 0; e < row.count; ++e) {
                    const auto f = static_cast<std::size_t>(row.faces[e]);
                    if (!flux[f]) continue;
                    const bool gives = (flux[f] > 0 || s.fj[f] < 0) ? static_cast<std::size_t>(s.fi[f]) == i
                                                                     : static_cast<std::size_t>(s.fj[f]) == i;
                    if (!gives) continue;
                    const auto amount = std::min(left, flux[f] > 0 ? flux[f] : -flux[f]);
                    const auto part = amount == left ? pool : split(amount, pool);
                    for (int k = 0; k < SPECIES; ++k) pool[k] -= part[k];
                    left -= amount;
                    if (s.fj[f] < 0) {
                        for (int k = 0; k < SPECIES; ++k) ledger_.spilled[k] += part[k];
                    } else {
                        const auto fi = static_cast<std::size_t>(s.fi[f]), fj = static_cast<std::size_t>(s.fj[f]);
                        const std::size_t to = i == fi ? fj : fi;
                        for (int k = 0; k < SPECIES; ++k) s.gain[to][k] += part[k];
                    }
                    moved |= amount > 0;
                    timing_.movedQuanta += amount;
                    vmax = std::max(vmax, double(amount) * quantum_mm3_ / h / std::max(1e-9, s.farea[f]));
                }
                // A remainder (none when the limiter holds) stays where it is.
                for (int k = 0; k < SPECIES; ++k) avail[k] += pool[k];
            }
            if (avail != s.q[i]) {
                s.q[i] = avail;
                s.nodeChanged[i] = 1;
            }
        }
    }
    // Write the moved liquid back to the state.
    for (std::size_t i = 0; i < n; ++i) {
        if (!s.nodeChanged[i]) continue;
        if (sum(s.q[i])) liquid_[s.cell[i]] = s.q[i];
        else liquid_.erase(s.cell[i]);
        dirty_.insert(s.cell[i]);
        ++liquidEpoch_;
    }
    if (moved) {
        s.moved = true;
        for (std::size_t i = 0; i < n; ++i) s.warm[i] = x[i];
    }
    // The sinks take what reached them.
    for (auto& sink : *sinks) {
        auto& fh = hands_[static_cast<std::size_t>(sink.slot)];
        const auto found = s.index.find(sink.cell);
        std::int64_t got = 0;
        if (found != s.index.end()) {
            auto& available = sinkq[static_cast<std::size_t>(found->second)];
            const auto part = take(sink.cell, std::min(available, sink.demand));
            available -= sum(part);
            for (int k = 0; k < SPECIES; ++k) ledger_.aspirated[k] += part[k];
            got = sum(part);
        }
        if (got < sink.demand) fh.suctionCarry = 0.;   // clipped to what is present: no deficit is carried
        fh.aspiratedMm3 += double(got) * quantum_mm3_;
        moved |= got > 0;
    }
    if (velocity) *velocity = vmax;
    if (traceOn_ && !trace_.empty()) {
        auto& t = trace_.back();
        t.nodesChanged = static_cast<std::int32_t>(std::count(s.nodeChanged.begin(), s.nodeChanged.end(), 1));
        t.movedQuanta = timing_.movedQuanta;   // cumulative over the tick; differenced by the reader
        t.spilledQuanta = ledger_.spilled[0] + ledger_.spilled[1] + ledger_.spilled[2];
    }
    timing_.limiterMs += now_ms() - l0;
    return moved;
}

// Merge only the cells entered or left. A second object covering the same sample
// keeps it closed. The previous masks let a newly covered cell expel its contents.
void Fluid::solids(World& world, std::vector<std::int64_t>* displaced) {
    if (!displacement_) return;
    auto& s = *sys_;
    const auto& grid = *world.find<MaterialGrid>();
    auto clip = region(world);
    // Include the outside cell of each potential spill face.
    for (int a = 0; a < 3; ++a) {
        auto& lo = clip[2 * a];
        auto& hi = clip[2 * a + 1];
        if (lo > hi || lo >= geo_->shape[a] || hi < 0) {
            clip = {0, -1, 0, -1, 0, -1};
            break;
        }
        lo = lo <= 0 ? 0 : lo - 1;
        hi = hi >= geo_->shape[a] - 1 ? geo_->shape[a] - 1 : hi + 1;
    }
    const bool resized = s.clip != clip;
    s.clip = clip;
    for (auto& [key, obj] : s.objects) obj.present = false;
    std::vector<std::int64_t> changed;
    auto diff = [&](const Masks& from, const Masks& to) {
        for (const auto& [cell, bits] : from) {
            const auto it = to.find(cell);
            if (it == to.end() || it->second != bits) changed.push_back(cell);
        }
    };
    // Rigid::remove returns detached cells to the grid unless they were excised.
    // Their old voids can hold liquid, far from the body's last pose.
    auto returned = [&](const Occupant& obj) {
        for (const auto& source : obj.sources) {
            const auto c = source.cell;
            if (grid.owner(c) || !grid.mask(c)) continue;
            const auto old = s.occupied.find(c);
            s.previous.emplace(c, old == s.occupied.end() ? GRID_FULL : ~old->second);
            if (liquid_.count(c)) displaced->push_back(c);
        }
    };
    enum { HandTool, Parked, Body };
    auto update = [&](int kind, std::uint64_t id, const Pose& pose, double aperture,
                      const ToolShape* shape, const RigidBody* body) {
        auto [it, added] = s.objects.try_emplace(std::make_pair(kind, id));
        auto& obj = it->second;
        obj.present = true;
        const auto p = pose.position;
        const auto q = pose.quaternion;
        const std::array<double, 8> key{p.x, p.y, p.z, q.x, q.y, q.z, q.w, aperture};
        if (!added && !resized && obj.shape == shape && obj.pose == key && (!body || obj.matches(*body))) return;
        obj.shape = shape;
        obj.pose = key;
        Masks next;
        Raster raster{*scene_, grid, clip, geo_->reach, next};
        if (body) {
            if (added || !obj.matches(*body)) {
                returned(obj);
                obj.sources = body->cells;
                obj.parts = body->parts;
            }
            obj.plane = body->plane;
            raster.rigid(*body);
        } else raster.tool(*shape, pose, aperture);
        diff(obj.masks, next);
        diff(next, obj.masks);
        obj.masks.swap(next);
    };
    for (int slot : {LEFT, RIGHT}) {
        const auto& h = world.hands().hand[slot];
        if (!h.inserted) continue;
        const auto& shape = world.tool_shape(slot);
        update(HandTool, slot, world.tool_pose(slot), h.aperture(shape), &shape, nullptr);
    }
    if (const auto* grasp = world.find<Grasp>())
        for (const auto& p : grasp->placed())
            if (!p.attached) update(Parked, p.id, p.pose, p.aperture, &scene_->instrument(p.instrument)->shape, nullptr);
    if (const auto* rigid = world.find<Rigid>())
        for (const auto& [id, body] : rigid->bodies()) {
            if (!body.instrument.empty())
                update(Body, id, body.tip(), body.aperture, &scene_->instrument(body.instrument)->shape, nullptr);
            else update(Body, id, body.pose, 0., nullptr, &body);
        }
    for (auto it = s.objects.begin(); it != s.objects.end();) {
        if (it->second.present) { ++it; continue; }
        returned(it->second);
        diff(it->second.masks, {});
        it = s.objects.erase(it);
    }
    std::sort(changed.begin(), changed.end());
    changed.erase(std::unique(changed.begin(), changed.end()), changed.end());
    for (auto cell : changed) {
        std::uint64_t bits = 0;
        for (const auto& [key, obj] : s.objects) {
            const auto it = obj.masks.find(cell);
            if (it != obj.masks.end()) bits |= it->second;
        }
        const auto old = s.occupied.find(cell);
        const auto before = old == s.occupied.end() ? 0 : old->second;
        if (bits == before) continue;
        if (bits) s.occupied[cell] = bits;
        else s.occupied.erase(cell);
        const auto vacant = ~(grid.owner(cell) ? 0 : grid.mask(cell));
        if (!((bits ^ before) & vacant) || liquid_.empty()) continue;
        const auto inserted = s.previous.emplace(cell, vacant & ~before).second;
        const bool wet = liquid_.count(cell);
        if (wet && inserted) displaced->push_back(cell);
        // Opening a dry neighbour (including an exit) can wake a resting pool.
        bool near = wet;
        const auto ijk = grid.index(cell);
        for (int a = 0; a < 3 && !near; ++a)
            near = (ijk[a] && liquid_.count(cell - geo_->stride[a])) ||
                   (ijk[a] + 1 < geo_->shape[a] && liquid_.count(cell + geo_->stride[a]));
        if (near) {
            rest_ = false;
            deformValid_ = false;
            coupledEpoch_ = ~std::uint64_t(0);
        }
    }
}

// Soft tissue displaced across a face of a liquid cell takes (or gives) room: the face's open area times the
// displacement of the tissue cell's centre along the face normal into the liquid cell (the soft family's map).
void Fluid::deformation(World& world, std::vector<std::int64_t>* displaced) {
    std::map<std::int64_t, std::int64_t> next;
    const auto* soft = world.find<Soft>();
    const auto* grid = world.find<MaterialGrid>();
    if (soft && grid && !liquid_.empty()) {
        const Geometry& geo = *geo_;
        auto& by_region = sys_->contactBy;
        auto& points = sys_->contactAt;
        const bool rebuild = !deformValid_ || grid->revision() != deformRevision_ || liquidEpoch_ != deformEpoch_ ||
                             by_region.size() != soft->region_count();
        // The canonical nodal field and its interpolation topology determine displacement_at exactly.
        // Compare bytes, not a motion tolerance: a single changed node can cross a rounding boundary.
        if (rest_ && !rebuild && sys_->restingField.size() == points.size()) {
            bool same = true;
            for (std::size_t r = 0; r < points.size() && same; ++r) {
                if (points[r].empty()) continue;
                const int region = static_cast<int>(r);
                const auto& u = soft->field(region);
                const auto& last = sys_->restingField[r];
                same = !soft->report(region).topologyChanged && u.size() == last.size() &&
                       (u.empty() || std::memcmp(u.data(), last.data(), u.size() * sizeof(double)) == 0);
            }
            if (same) return;
            // Even if displacement rounds to the same intrusion, the old field is no
            // longer a valid key after a topology change. Refresh it on this tick.
            for (std::size_t r = 0; r < points.size(); ++r)
                if (!points[r].empty()) sys_->restingField[r] = soft->field(static_cast<int>(r));
        }
        if (rebuild) {
            std::unordered_map<std::uint16_t, int> region_of;
            for (std::size_t r = 0; r < soft->region_count(); ++r)
                for (auto label : soft->region_input(static_cast<int>(r)).labels) region_of.emplace(label, static_cast<int>(r));
            // (liquid cell, tissue cell, axis, sign toward the liquid cell) per region
            by_region.assign(soft->region_count(), {});
            points.assign(soft->region_count(), {});
            for (const auto& [cell, q] : liquid_) {
                const auto ijk = grid->index(cell);
                const auto open = open_mask(*grid, cell);
                for (int ax = 0; ax < 3; ++ax)
                    for (int sgn : {-1, 1}) {
                        auto q3 = ijk;
                        q3[ax] += sgn;
                        if (q3[ax] < 0 || q3[ax] >= geo.shape[ax]) continue;
                        const auto nb = cell + sgn * geo.stride[ax];
                        const auto mask = grid->mask(nb);
                        if (!mask || grid->owner(nb)) continue;
                        const auto found = region_of.find(grid->label(nb));
                        if (found == region_of.end()) continue;
                        const std::uint64_t mine = open & geo.layer[ax][sgn > 0 ? 3 : 0];
                        const std::uint64_t theirs = mask & geo.layer[ax][sgn > 0 ? 0 : 3];
                        const int shift = 3 * geo.subStride[ax];
                        const int pairs = popcount(mine & (sgn > 0 ? theirs << shift : theirs >> shift));
                        if (!pairs) continue;
                        by_region[found->second].push_back({cell, nb, ax, -sgn, double(pairs) / 16. * geo.faceArea[ax]});
                        points[found->second].push_back(scene_->to_ras({double(q3[0]), double(q3[1]), double(q3[2])}));
                    }
            }
        }
        const auto& a = scene_->affine();
        for (std::size_t r = 0; r < by_region.size(); ++r) {
            if (points[r].empty()) continue;
            const auto u = soft->displacement_at(static_cast<int>(r), points[r]);
            for (std::size_t k = 0; k < u.size(); ++k) {
                const auto& c = by_region[r][k];
                // Unit normal from the tissue cell toward the liquid cell (voxel axis ``axis``, sign ``sign``).
                Vec3 n{a[c.axis], a[4 + c.axis], a[8 + c.axis]};
                n = unit(n) * double(c.sign);
                const double into = dot(u[k], n);
                if (into == 0.) continue;
                next[c.liquid] += static_cast<std::int64_t>(std::llround(into * c.area / quantum_mm3_));
            }
        }
    }
    for (auto it = next.begin(); it != next.end();) it = it->second ? std::next(it) : next.erase(it);
    deformValid_ = grid != nullptr;
    deformRevision_ = grid ? grid->revision() : 0;
    deformEpoch_ = liquidEpoch_;
    // F7: a carried pool keeps its intrusion while the tissue wall has moved less than STEADY_CELL_FRACTION of a cell's volume at
    // every wet face (a wall cannot be told from the quantisation wobble below that); beyond it the pool wakes.
    bool unmoved = false;
    if (steadyHold_ && steadyRevision_ >= 1) {
        unmoved = true;
        auto a = next.begin();
        auto b = intrusion_.begin();
        while (unmoved && (a != next.end() || b != intrusion_.end())) {
            std::int64_t d;
            if (b == intrusion_.end() || (a != next.end() && a->first < b->first)) d = (a++)->second;
            else if (a == next.end() || b->first < a->first) d = (b++)->second;
            else d = (a++)->second - (b++)->second;
            unmoved = std::llabs(d) <= steadyCellQuanta_;
        }
    }
    if (!unmoved && next != intrusion_) {
        rest_ = false;
        intrusion_ = std::move(next);
        for (const auto& [cell, q] : liquid_)
            if (sum(q) > capacity(world, cell)) displaced->push_back(cell);
    }
}

// Electrical heat (after the hands moved, before the cutting family conducts the temperature field): a driven hand's
// electrode tips within the gap with retained tissue between them deposit the power into that tissue, by retained
// sub-samples, only into cells below the desiccation temperature.
void Fluid::electrodes(World& world, double dt) {
    for (auto& fh : hands_) fh.electricalJ = fh.electrodePowerW = 0., fh.electrodeCells = 0;
    auto* cutting = world.find<Cutting>();
    const auto* grid = world.find<MaterialGrid>();
    if (!cutting || !grid) return;
    auto& thermal = cutting->thermal();
    const double cap = Thermal::capacity(*scene_);
    const auto sp = scene_->spacing();
    const double sub = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& hand = world.hands().hand[slot];
        if (!hand.inserted) continue;
        bool driven = hand.active;
        for (const auto& o : world.pending().outcomes)
            if (o.slot == slot_name(slot) && o.operation == "apply" && o.status != "refused") driven = true;
        if (!driven) continue;
        const auto& shape = world.tool_shape(slot);
        const double aperture = hand.aperture(shape);
        const auto parts = posed(shape, world.tool_pose(slot), aperture);
        std::vector<Vec3> tips;
        double radius = 0.;
        for (std::size_t i = 0; i < shape.parts.size(); ++i)
            if (tool_flag(shape.parts[i].form) == ToolFlag::Electrode) {
                tips.push_back(distal(shape, parts, i, aperture));
                radius = std::max(radius, parts[i].radius);
            }
        if (tips.empty()) continue;
        Solid solid;
        solid.kind = SolidKind::Capsule;
        if (tips.size() >= 2) {
            if (norm(tips[0] - tips[1]) > number("electrodeMaxGapMm")) continue;
            solid.capsule = {tips[0], tips[1], radius};
        } else {
            solid.capsule = {tips[0], tips[0], radius + sub};
        }
        const auto* entry = scene_->instrument(hand.instrument);
        const double power = lookup(hand.parameters, "electrodePowerW",
                                    entry ? lookup(entry->numbers, "electrodePowerW", number("electrodePowerW"))
                                          : number("electrodePowerW"));
        if (!(power > 0.)) continue;
        const double desiccation = number("desiccationC");
        std::vector<std::pair<std::int64_t, int>> weights;
        int total = 0;
        for (const auto& cb : grid->samples_inside(solid)) {
            if (grid->owner(cb.cell)) continue;
            const auto found = thermal.cells.find(cb.cell);
            const double t = Thermal::AMBIENT + (found == thermal.cells.end() ? 0. : found->second.joules / cap);
            if (t >= desiccation) continue;
            weights.push_back({cb.cell, popcount(cb.bits)});
            total += popcount(cb.bits);
        }
        if (!total) continue;
        double delivered = 0.;
        for (const auto& [cell, w] : weights) {
            const double joules = power * dt * double(w) / double(total);
            thermal.pulse(cell, joules);
            delivered += joules;
        }
        electricalJ_ += delivered;
        auto& fh = hands_[static_cast<std::size_t>(slot)];
        fh.electricalJ = delivered;
        fh.electrodePowerW = delivered / dt;
        fh.electrodeCells = static_cast<std::int32_t>(weights.size());
    }
}

// The thermal damage integral of every heated cell above the ambient rate, coagulation at Omega >= 1, and the seals.
void Fluid::coagulation(World& world, double dt) {
    auto* cutting = world.find<Cutting>();
    if (!cutting) return;
    const auto& thermal = cutting->thermal();
    const double cap = Thermal::capacity(*scene_);
    const double a = number("arrheniusFrequencyPerS"), ea = number("arrheniusActivationJPerMol");
    const double base = a * std::exp(-ea / (GAS_CONSTANT * (Thermal::AMBIENT + 273.15)));
    // Both maps ascend by cell. Walk them together, including newly heated
    // cells, without changing the order of injury booking or dose updates.
    auto at = damage_.begin();
    for (const auto& [cell, c] : thermal.cells) {
        const double t = Thermal::AMBIENT + c.joules / cap;
        if (!(t > Thermal::AMBIENT)) continue;
        const double rate = a * std::exp(-ea / (GAS_CONSTANT * (t + 273.15))) - base;
        if (!(rate > 0.)) continue;
        if (!damageLookup_) {
            while (at != damage_.end() && at->first < cell) ++at;
            if (at == damage_.end() || at->first != cell) at = damage_.emplace_hint(at, cell, 0.);
        }
        auto& omega = damageLookup_ ? damage_[cell] : at->second;
        omega += rate * dt;
        if (omega >= 1. && coagulated_.insert(cell).second) cutting->book_injury(cell, CAUSE_COAGULATION);
    }
    if (wounds_.empty()) return;
    const auto* grid = world.find<MaterialGrid>();
    const Geometry& geo = *geo_;
    const auto sp = scene_->spacing();
    const double strength = number("sealStrengthNPerMm");
    for (auto& w : wounds_) {
        // The seal is the wall around the opening: a wound cell's dose is its own, or its segment's neighbouring
        // cells' (a transected cell holds no tissue of its own); the wound seals as far as its least dosed cell.
        double least = INF;
        for (auto cell : w.cells) {
            double best = 0.;
            const auto own = damage_.find(cell);
            if (own != damage_.end()) best = own->second;
            const auto ijk = grid->index(cell);
            for (int ax = 0; ax < 3; ++ax)
                for (int sgn : {-1, 1}) {
                    auto q3 = ijk;
                    q3[ax] += sgn;
                    if (q3[ax] < 0 || q3[ax] >= geo.shape[ax]) continue;
                    const auto nb = cell + sgn * geo.stride[ax];
                    const auto seg = segmentOf_.find(nb);
                    if (seg == segmentOf_.end() || seg->second != w.segment) continue;
                    const auto d = damage_.find(nb);
                    if (d != damage_.end()) best = std::max(best, d->second);
                }
            least = std::min(least, best);
        }
        const double phi = std::isfinite(least) ? 1. - std::exp(-least) : 0.;
        const double calibre = w.segment >= 0 ? segments_[w.segment].calibreMm : std::min({sp.x, sp.y, sp.z});
        const double burst = strength * phi / (calibre / 2.) * 1e6;   // Laplace: P = S / r (N/mm^2 -> Pa)
        const double pressure = vessel_pressure(world, w.segment, w.position);
        if (phi != w.sealShare || burst != w.burstPa) woundsDirty_ = true;
        w.sealShare = phi;
        w.burstPa = burst;
        if (w.sealed && pressure >= burst) {
            w.sealed = false;
            ++w.bursts;
            w.burstShare = phi;
            woundsDirty_ = true;
        } else if (!w.sealed && phi > 0. && phi > w.burstShare && pressure < burst) {
            w.sealed = true;
            w.flowMm3PerS = 0.;
            woundsDirty_ = true;
        }
    }
}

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
                const auto mask = grid->owner(cell) ? 0 : grid->mask(cell);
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
    auto rows_for = [&](const std::vector<std::int64_t>& keys, std::vector<double>* vol, std::vector<double>* sp) {
        for (auto cell : keys) {
            const auto& q = liquid_.at(cell);
            vol->push_back(double(sum(q)) * quantum_mm3_);
            for (int s = 0; s < SPECIES; ++s) sp->push_back(double(q[s]) * quantum_mm3_);
        }
    };
    if (full || !published_) {
        std::vector<std::int64_t> keys;
        for (const auto& [cell, q] : liquid_) keys.push_back(cell);
        std::vector<double> vol, sp;
        rows_for(keys, &vol, &sp);
        out.replace(FIELD_FLUID, RowType::F64, 1, keys.data(), vol.data(), keys.size(), revision);
        out.replace(FIELD_FLUID_SPECIES, RowType::F64, 3, keys.data(), sp.data(), keys.size(), revision);
        dirty_.clear();
    } else if (!dirty_.empty()) {
        std::vector<std::int64_t> keys, gone;
        for (auto cell : dirty_) (liquid_.count(cell) ? keys : gone).push_back(cell);
        std::vector<double> vol, sp;
        rows_for(keys, &vol, &sp);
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
