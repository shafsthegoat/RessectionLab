#include "fluid.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <deque>
#include <limits>
#include <cstdio>
#include <cstdlib>
#include <stdexcept>

#include "contact.hpp"
#include "cutting.hpp"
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
        {"maxSubsteps", 16.},
        {"regionMarginMm", 8.},
        {"retainedFilmMm", .05},
        {"sealStrengthNPerMm", .0508375},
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
    double cellMm3 = 1.;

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
    quantum_mm3_ = geo_->cellMm3 / (64. * QUANTA_PER_SAMPLE);
    const auto sp = scene_->spacing();
    pad_ = static_cast<std::int64_t>(std::ceil(number("regionMarginMm") / std::min({sp.x, sp.y, sp.z})));
    build_segments();
}

double Fluid::number(const char* key) const {
    if (input_) {
        for (const auto& [k, v] : input_->numbers)
            if (k == key) return v;
    }
    return lookup(defaults(), key, std::numeric_limits<double>::quiet_NaN());
}

void Fluid::build_segments() {
    segments_.clear();
    segmentOf_.clear();
    const auto& labels = scene_->labels();
    if (input_) {
        for (const auto& s : input_->segments) {
            const auto index = static_cast<std::int32_t>(segments_.size());
            segments_.push_back({s.id, s.kind, s.calibreMm, s.lengthMm});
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
        while (!queue.empty()) {
            const auto at = queue.front();
            queue.pop_front();
            ++count;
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
}

void Fluid::load(Reader& r, std::uint32_t version) {
    if (version != VERSION) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: fluid version");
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
        heads_[cell] = r.f64();
    }
}

void Fluid::restored(World&) {
    regionValid_ = false;
    rest_ = false;
    published_ = false;
    dirty_.clear();
    publishedDamage_.clear();
    woundsDirty_ = true;
    intrusion_.clear();
    timing_ = Timing();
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
        const auto sp = scene_->spacing();
        const auto pad = static_cast<std::int64_t>(std::ceil(number("regionMarginMm") / std::min({sp.x, sp.y, sp.z})));
        std::array<std::int64_t, 6> grown = auto_;
        for (int a = 0; a < 3; ++a) {
            grown[2 * a] = std::max<std::int64_t>(0, grown[2 * a] - pad);
            grown[2 * a + 1] = std::min<std::int64_t>(scene_->shape()[a] - 1, grown[2 * a + 1] + pad);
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

std::int64_t Fluid::cap(const MaterialGrid& grid, std::int64_t cell) const {
    const auto mask = grid.owner(cell) ? 0 : grid.mask(cell);
    std::int64_t cap = static_cast<std::int64_t>(64 - popcount(mask)) * QUANTA_PER_SAMPLE;
    const auto it = intrusion_.find(cell);
    if (it != intrusion_.end()) cap = std::clamp<std::int64_t>(cap - it->second, 0, 64 * QUANTA_PER_SAMPLE);
    return cap;
}

double Fluid::head(const World& world, std::int64_t cell) const {
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    const auto ijk = grid->index(cell);
    const double e = -dot(geo.down, scene_->to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])}));
    const auto open = ~(grid->owner(cell) ? 0 : grid->mask(cell));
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
    dirty_.insert(cell);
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
// the four sides, down); what finds no room within 16 steps is spilled.
void Fluid::settle_excess(World& world, std::int64_t cell, std::vector<std::int64_t>* touched) {
    auto it = liquid_.find(cell);
    if (it == liquid_.end()) return;
    std::int64_t excess = sum(it->second) - capacity(world, cell);
    if (excess <= 0) return;
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    const int order[6][2] = {{geo.upAxis, geo.upSign}, {(geo.upAxis + 1) % 3, 1}, {(geo.upAxis + 1) % 3, -1},
                             {(geo.upAxis + 2) % 3, 1}, {(geo.upAxis + 2) % 3, -1}, {geo.upAxis, -geo.upSign}};
    std::deque<std::pair<std::int64_t, int>> queue{{cell, 0}};
    std::set<std::int64_t> seen{cell};
    while (!queue.empty() && excess > 0) {
        const auto [at, depth] = queue.front();
        queue.pop_front();
        if (depth >= 16) continue;
        const auto ijk = grid->index(at);
        for (const auto& [ax, sgn] : order) {
            auto q = ijk;
            q[ax] += sgn;
            if (q[ax] < 0 || q[ax] >= geo.shape[ax]) continue;
            const auto nb = grid->cell_of(q[0], q[1], q[2]);
            if (!seen.insert(nb).second || !in_region(q)) continue;
            const auto cap = capacity(world, nb);
            if (cap <= 0) continue;
            const auto have = liquid_.count(nb) ? sum(liquid_[nb]) : 0;
            const auto room = cap - have;
            if (room > 0) {
                const auto part = take(cell, std::min(room, excess));
                auto& dst = liquid_[nb];
                for (int s = 0; s < SPECIES; ++s) dst[s] += part[s];
                excess -= sum(part);
                dirty_.insert(nb);
                if (touched) touched->push_back(nb);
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
    dirty_.insert(cell);
    settle_excess(world, cell, nullptr);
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
        dirty_.insert(cells[i]);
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
                const auto open = ~(grid->owner(cell) ? 0 : grid->mask(cell));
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
    if (!world.find<MaterialGrid>()) return;
    for (auto& h : hands_) h.aspiratedMm3 = h.irrigatedMm3 = h.suctionFlowMm3PerS = h.submergedShare = h.vacuumPa = 0.;
    update_region(world);
    open_wounds(world);
    coagulation(world, dt);
    std::vector<std::int64_t> displaced;
    deformation(world, &displaced);
    for (auto cell : displaced) settle_excess(world, cell, nullptr);
    // Wound positions follow the tissue (the soft family's displacement of the rest point).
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
    const bool revisionMoved = world.find<MaterialGrid>()->revision() != restRevision_;
    const Geometry& geo = *geo_;
    bool active = !rest_ || revisionMoved || !displaced.empty();
    // Sources and sinks this tick (a driven hand with a flow or a vacuum, an open wound) keep the field awake.
    bool sourcing = std::any_of(wounds_.begin(), wounds_.end(), [](const Wound& w) { return !w.sealed; });
    for (int slot = LEFT; slot <= RIGHT; ++slot) sourcing |= drives_liquid(world, slot);
    if (!active && !sourcing) {
        timing_.skipped = true;
        timing_.ms = now_ms() - t0;
        annotate(world);
        return;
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
    for (int i = 0; i < substeps; ++i) {
        bool changed = false;
        const double s0 = now_ms();
        sources(world, h, &changed);
        timing_.sourcesMs += now_ms() - s0;
        // Suction is a sink inside the transport: the pressure field brings the flow to the mouth.
        std::vector<Sink> sinks;
        for (int slot = LEFT; slot <= RIGHT; ++slot) suction(world, slot, h, &sinks);
        std::vector<double> velocity;
        if (geo.g > 0. && !liquid_.empty()) changed |= step(world, h, &velocity, &sinks);
        else for (const auto& sink : sinks) draw(world, sink, &changed);
        for (double v : velocity) vmax = std::max(vmax, v);
        moved |= changed;
    }
    timing_.substeps = substeps;
    velocity_ = vmax;
    rest_ = !moved && !sourcing;
    restRevision_ = world.find<MaterialGrid>()->revision();
    annotate(world);
    timing_.ms = now_ms() - t0;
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

void Fluid::bleeding(World& world, double h, bool* changed) {
    if (wounds_.empty()) return;
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    const auto* contact = world.find<Contact>();
    const double rho_b = number("bloodDensityKgPerM3"), mu_b = number("bloodViscosityPaS");
    const double half = number("clotHalfTimeS");
    const auto sp = scene_->spacing();
    const double sub = std::min({sp.x, sp.y, sp.z}) / GRID_N;
    for (auto& w : wounds_) {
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
        w.contactPa = contact_pa;
        w.backPa = rho_b * geo.g * depth * 1e-3 + contact_pa;
        const double calibre = w.segment >= 0 ? segments_[w.segment].calibreMm : std::min({sp.x, sp.y, sp.z});
        const double length = w.segment >= 0 ? segments_[w.segment].lengthMm : calibre;
        double q = w.sealed ? 0. : pressure_flow(w.vesselPa - w.backPa, mu_b, rho_b, calibre, length, w.openingMm2,
                                                 number("entranceLossK"));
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
        deposit(world, cell, add);
        woundsDirty_ = true;
        *changed = true;
    }
    (void)grid;
}

// --- transport ----------------------------------------------------------------------------------------------------------
bool Fluid::step(World& world, double h, std::vector<double>* velocity, std::vector<Sink>* sinks) {
    const Geometry& geo = *geo_;
    const auto* grid = world.find<MaterialGrid>();
    const double qpm = 1. / quantum_mm3_;
    const double rho_s[3] = {number("bloodDensityKgPerM3"), number("irrigantDensityKgPerM3"), number("csfDensityKgPerM3")};
    const double mu_s[3] = {number("bloodViscosityPaS"), number("irrigantViscosityPaS"), number("csfViscosityPaS")};
    // Liquid outside the region runs off.
    for (auto it = liquid_.begin(); it != liquid_.end();) {
        if (in_region(grid->index(it->first))) { ++it; continue; }
        for (int s = 0; s < SPECIES; ++s) ledger_.spilled[s] += it->second[s];
        dirty_.insert(it->first);
        it = liquid_.erase(it);
    }
    if (liquid_.empty()) return false;
    // Nodes: liquid cells and their open in-region face neighbours.
    std::vector<std::int64_t> cells;
    cells.reserve(liquid_.size() * 2);
    for (const auto& [cell, q] : liquid_) {
        cells.push_back(cell);
        const auto ijk = grid->index(cell);
        for (int ax = 0; ax < 3; ++ax)
            for (int sgn : {-1, 1}) {
                auto q3 = ijk;
                q3[ax] += sgn;
                if (q3[ax] < 0 || q3[ax] >= geo.shape[ax] || !in_region(q3)) continue;
                const auto nb = cell + sgn * geo.stride[ax];
                if (!liquid_.count(nb) && cap(*grid, nb) > 0) cells.push_back(nb);
            }
    }
    for (const auto& sink : *sinks)
        if (sink.cell >= 0 && in_region(grid->index(sink.cell)) && cap(*grid, sink.cell) > 0) cells.push_back(sink.cell);
    std::sort(cells.begin(), cells.end());
    cells.erase(std::unique(cells.begin(), cells.end()), cells.end());
    const auto n = cells.size();
    std::unordered_map<std::int64_t, std::int32_t> index;
    index.reserve(n * 2);
    for (std::size_t i = 0; i < n; ++i) index[cells[i]] = static_cast<std::int32_t>(i);
    std::vector<std::int64_t> cap(n), vol(n);
    std::vector<std::uint64_t> open(n);
    std::vector<double> floor(n), ceil(n), phi0(n), store(n), rho(n), mu(n), fill(n);
    for (std::size_t i = 0; i < n; ++i) {
        const auto cell = cells[i];
        const auto ijk = grid->index(cell);
        const double e = -dot(geo.down, scene_->to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])}));
        open[i] = ~(grid->owner(cell) ? 0 : grid->mask(cell));
        if (open[i] == ~std::uint64_t(0)) {
            floor[i] = e - geo.halfCell;
            ceil[i] = e + geo.halfCell;
        } else {
            double lo = INF, hi = -INF;
            for (auto bits = open[i]; bits; bits &= bits - 1) {
                const int s = __builtin_ctzll(bits);
                lo = std::min(lo, geo.eoff[s]);
                hi = std::max(hi, geo.eoff[s]);
            }
            floor[i] = e + lo - geo.halfSub;
            ceil[i] = e + hi + geo.halfSub;
        }
        cap[i] = this->cap(*grid, cell);
        const auto it = liquid_.find(cell);
        vol[i] = it == liquid_.end() ? 0 : sum(it->second);
        fill[i] = cap[i] > 0 ? std::min(1., double(vol[i]) / double(cap[i])) : 0.;
        phi0[i] = floor[i] + fill[i] * (ceil[i] - floor[i]);
        store[i] = double(cap[i]) * quantum_mm3_ / std::max(1e-9, ceil[i] - floor[i]);
        rho[i] = rho_s[IRRIGANT];
        mu[i] = mu_s[IRRIGANT];
        if (vol[i] > 0) {
            rho[i] = mu[i] = 0.;
            for (int s = 0; s < SPECIES; ++s) {
                rho[i] += rho_s[s] * double(it->second[s]) / double(vol[i]);
                mu[i] += mu_s[s] * double(it->second[s]) / double(vol[i]);
            }
        }
    }
    // Saturated cells: full under liquid. Their head is the surface of the liquid column above them.
    auto up_of = [&](std::size_t i) -> std::int32_t {
        const auto ijk = grid->index(cells[i]);
        auto q3 = ijk;
        q3[geo.upAxis] += geo.upSign;
        if (q3[geo.upAxis] < 0 || q3[geo.upAxis] >= geo.shape[geo.upAxis]) return -1;
        const auto f = index.find(cells[i] + geo.upSign * geo.stride[geo.upAxis]);
        return f == index.end() ? -1 : f->second;
    };
    std::vector<std::uint8_t> saturated(n, 0);
    std::vector<std::int32_t> up(n);
    for (std::size_t i = 0; i < n; ++i) {
        up[i] = up_of(i);
        // Full within a thousandth (truncation leaves full cells a few quanta short): saturated, and it takes its room.
        saturated[i] = vol[i] > 0 && vol[i] >= cap[i] - std::max<std::int64_t>(64, cap[i] / 1000) && up[i] >= 0 &&
                       vol[static_cast<std::size_t>(up[i])] > 0;
    }
    for (std::size_t i = 0; i < n; ++i) {
        if (!saturated[i]) continue;
        auto j = static_cast<std::size_t>(up[i]);
        int guard = 0;
        while (saturated[j] && up[j] >= 0 && guard++ < 4096) j = static_cast<std::size_t>(up[j]);
        phi0[i] = std::max(phi0[i], phi0[j]);
        store[i] = 0.;
    }
    // Faces (each pair once, from its lower cell) and sinks.
    struct Face {
        std::int32_t i, j;     // j < 0: a sink at head ``sink`` (spilled)
        int axis = 0;
        double k = 0., area = 0., sink = 0.;
    };
    std::vector<Face> faces;
    faces.reserve(n * 3);
    for (std::size_t i = 0; i < n; ++i) {
        const auto cell = cells[i];
        const auto ijk = grid->index(cell);
        for (int ax = 0; ax < 3; ++ax)
            for (int sgn : {-1, 1}) {
                auto q3 = ijk;
                q3[ax] += sgn;
                const bool outside_grid = q3[ax] < 0 || q3[ax] >= geo.shape[ax];
                const auto nb = cell + sgn * geo.stride[ax];
                std::int32_t j = -1;
                std::uint64_t nb_open = ~std::uint64_t(0);
                if (!outside_grid) {
                    const auto f = index.find(nb);
                    if (f != index.end()) {
                        if (sgn < 0) continue;   // counted from the lower cell
                        j = f->second;
                        nb_open = open[static_cast<std::size_t>(j)];
                    } else {
                        if (vol[i] == 0 || in_region(q3)) continue;   // a dry fringe, or a closed in-region neighbour
                        nb_open = ~(grid->owner(nb) ? 0 : grid->mask(nb));
                        if (!nb_open) continue;
                    }
                } else if (vol[i] == 0) {
                    continue;
                }
                // Open cross-section: sub-sample pairs open on both sides of the face (low cell's layer 3 against the
                // high cell's layer 0).
                const std::uint64_t mine = open[i] & geo.layer[ax][sgn > 0 ? 3 : 0];
                const std::uint64_t theirs = nb_open & geo.layer[ax][sgn > 0 ? 0 : 3];
                const int shift = 3 * geo.subStride[ax];
                const std::uint64_t aligned = sgn > 0 ? theirs << shift : theirs >> shift;
                const int pairs = popcount(mine & aligned);
                if (!pairs) continue;
                Face face{static_cast<std::int32_t>(i), j, ax};
                face.area = double(pairs) / 16. * geo.faceArea[ax];
                face.k = face.area * face.area / geo.length[ax];   // geometry; mobility and wetting below
                if (j < 0) {
                    const Vec3 at = scene_->to_ras({double(q3[0]), double(q3[1]), double(q3[2])});
                    face.sink = -dot(geo.down, at) - geo.halfCell;   // the outside cell's floor: liquid falls off
                }
                faces.push_back(face);
            }
    }
    // Mobility and upwind wetted share (lagged heads): w = c^2 + (1 - c^2) f_up^2, c = |n . g^|.
    const double film = number("retainedFilmMm");
    std::vector<double> kf(faces.size(), 0.);
    for (std::size_t f = 0; f < faces.size(); ++f) {
        const auto& face = faces[f];
        const auto i = static_cast<std::size_t>(face.i);
        std::size_t up_cell = i;
        if (face.j >= 0) {
            const auto j = static_cast<std::size_t>(face.j);
            up_cell = phi0[i] >= phi0[j] ? i : j;
        } else if (phi0[i] <= face.sink) {
            continue;
        }
        if (vol[up_cell] == 0) continue;
        const double c = geo.across[face.axis];
        // A film thinner than the retained film is held on its floor by surface tension: it does not spread sideways.
        if (c * c < .5 && fill[up_cell] * (ceil[up_cell] - floor[up_cell]) < film) continue;
        const double fu = fill[up_cell];
        const double w = c * c + (1. - c * c) * fu * fu;
        kf[f] = face.k * w * rho[up_cell] * geo.g / (SQUARE_DUCT * mu[up_cell]) * 1e-3;
    }
    // Backward Euler: (S/h) phi + sum K (phi_i - phi_j) = (S/h) phi0 (+ K phi_sink).
    std::vector<double> diag(n), rhs(n);
    for (std::size_t i = 0; i < n; ++i) {
        diag[i] = store[i] / h;
        rhs[i] = store[i] / h * phi0[i];
        if (saturated[i]) rhs[i] -= double(cap[i] - vol[i]) * quantum_mm3_ / h;   // it fills its remaining room
    }
    for (std::size_t f = 0; f < faces.size(); ++f) {
        if (!(kf[f] > 0.)) continue;
        const auto& face = faces[f];
        diag[static_cast<std::size_t>(face.i)] += kf[f];
        if (face.j >= 0) diag[static_cast<std::size_t>(face.j)] += kf[f];
        else rhs[static_cast<std::size_t>(face.i)] += kf[f] * face.sink;
    }
    std::vector<std::int64_t> sinkq(n, 0);   // quanta the suction sinks ask of each node this substep
    for (const auto& sink : *sinks) {
        const auto found = index.find(sink.cell);
        if (found == index.end()) continue;
        sinkq[static_cast<std::size_t>(found->second)] += sink.demand;
        rhs[static_cast<std::size_t>(found->second)] -= double(sink.demand) * quantum_mm3_ / h;
    }
    std::vector<std::uint8_t> fixed(n, 0);   // no storage and no conducting face: the head stays (decoupled)
    for (std::size_t i = 0; i < n; ++i)
        if (!(diag[i] > 0.)) {
            fixed[i] = 1;
            diag[i] = 1.;
            rhs[i] = phi0[i];
        }
    auto apply = [&](const std::vector<double>& x, std::vector<double>& y) {
        for (std::size_t i = 0; i < n; ++i) y[i] = fixed[i] ? x[i] : (store[i] / h) * x[i];
        for (std::size_t f = 0; f < faces.size(); ++f) {
            if (!(kf[f] > 0.)) continue;
            const auto i = static_cast<std::size_t>(faces[f].i);
            if (faces[f].j >= 0) {
                const auto j = static_cast<std::size_t>(faces[f].j);
                const double flow = kf[f] * (x[i] - x[j]);
                y[i] += flow;
                y[j] -= flow;
            } else {
                y[i] += kf[f] * x[i];
            }
        }
    };
    const double s0 = now_ms();
    std::vector<double> x = phi0, r(n), z(n), p(n), ap(n);
    for (std::size_t i = 0; i < n; ++i) {   // warm start: the last solved head of a cell that stays under liquid
        const auto kept = heads_.find(cells[i]);
        if (kept != heads_.end() && saturated[i]) x[i] = kept->second;
    }
    const double tolerance = .1 / (h * qpm);   // residual (mm^3/s) whose flux over h is under 0.1 quanta
    int it = 0;
    // A free-surface cell the solve would fill past its capacity fills and becomes a conduit (no storage): re-solve
    // (at most three times), so the linear storage law never asks a full cell to store.
    for (int picard = 0; picard < 4; ++picard) {
        apply(x, ap);
        double rz = 0.;
        for (std::size_t i = 0; i < n; ++i) {
            r[i] = rhs[i] - ap[i];
            z[i] = r[i] / diag[i];
            p[i] = z[i];
            rz += r[i] * z[i];
        }
        for (int k = 0; k < 400; ++k, ++it) {
            double worst = 0.;
            for (double v : r) worst = std::max(worst, std::fabs(v));
            if (worst <= tolerance) break;
            apply(p, ap);
            double pap = 0.;
            for (std::size_t i = 0; i < n; ++i) pap += p[i] * ap[i];
            if (!(pap > 0.)) break;
            const double alpha = rz / pap;
            double rz1 = 0.;
            for (std::size_t i = 0; i < n; ++i) {
                x[i] += alpha * p[i];
                r[i] -= alpha * ap[i];
                z[i] = r[i] / diag[i];
                rz1 += r[i] * z[i];
            }
            const double beta = rz1 / rz;
            rz = rz1;
            for (std::size_t i = 0; i < n; ++i) p[i] = z[i] + beta * p[i];
        }
        if (picard == 3) break;
        std::vector<double> net(n, 0.);
        for (std::size_t f = 0; f < faces.size(); ++f) {
            if (!(kf[f] > 0.)) continue;
            const auto i = static_cast<std::size_t>(faces[f].i);
            if (faces[f].j < 0) { net[i] -= h * kf[f] * std::max(0., x[i] - faces[f].sink) * qpm; continue; }
            const auto j = static_cast<std::size_t>(faces[f].j);
            const double q = h * kf[f] * (x[i] - x[j]) * qpm;
            net[i] -= q;
            net[j] += q;
        }
        bool switched = false;
        for (std::size_t i = 0; i < n; ++i) {
            if (store[i] > 0. && double(vol[i]) + net[i] - double(sinkq[i]) > double(cap[i]) + .5) {
                // It takes exactly its remaining room over the substep, then passes the rest on.
                diag[i] -= store[i] / h;
                rhs[i] -= store[i] / h * phi0[i];
                rhs[i] -= double(cap[i] - vol[i]) * quantum_mm3_ / h;
                store[i] = 0.;
                if (!(diag[i] > 0.)) { fixed[i] = 1; diag[i] = 1.; rhs[i] = phi0[i]; }
                switched = true;
            }
        }
        if (!switched) break;
    }
    timing_.solveMs += now_ms() - s0;
    timing_.iterations += it;
    timing_.nodes = std::max<std::int64_t>(timing_.nodes, static_cast<std::int64_t>(n));
    // Integer fluxes (toward zero), then the limiter.
    const double l0 = now_ms();
    std::vector<std::int64_t> flux(faces.size(), 0);
    for (std::size_t f = 0; f < faces.size(); ++f) {
        if (!(kf[f] > 0.)) continue;
        const auto i = static_cast<std::size_t>(faces[f].i);
        const double other = faces[f].j >= 0 ? x[static_cast<std::size_t>(faces[f].j)] : faces[f].sink;
        double q = h * kf[f] * (x[i] - other) * qpm;
        if (faces[f].j < 0 && q < 0.) q = 0.;
        flux[f] = static_cast<std::int64_t>(std::trunc(std::clamp(q, -9e15, 9e15)));
    }
    std::vector<std::int64_t> out(n), in(n);
    auto tally = [&]() {
        std::fill(out.begin(), out.end(), 0);
        std::fill(in.begin(), in.end(), 0);
        for (std::size_t f = 0; f < faces.size(); ++f) {
            const auto q = flux[f];
            if (!q) continue;
            const auto i = static_cast<std::size_t>(faces[f].i);
            if (faces[f].j < 0) { out[i] += q; continue; }
            const auto j = static_cast<std::size_t>(faces[f].j);
            if (q > 0) { out[i] += q; in[j] += q; }
            else { out[j] -= q; in[i] -= q; }
        }
    };
    // Limiter: a cell left over capacity gives its excess back along its largest inflow; a cell left negative takes
    // its deficit back from its largest outflow. Each correction is one face's integer on both sides (exact); excess
    // travels upstream and deficit downstream along the acyclic flow, so the loop ends; a bound falls back to zeroing.
    std::vector<std::vector<std::size_t>> touching(n);
    for (std::size_t f = 0; f < faces.size(); ++f) {
        if (!flux[f]) continue;
        touching[static_cast<std::size_t>(faces[f].i)].push_back(f);
        if (faces[f].j >= 0) touching[static_cast<std::size_t>(faces[f].j)].push_back(f);
    }
    tally();
    auto received = [&](std::size_t i, std::size_t f) {   // what face f brings into i (negative: takes out)
        if (faces[f].j < 0) return -flux[f];
        return static_cast<std::size_t>(faces[f].i) == i ? -flux[f] : flux[f];
    };
    std::deque<std::size_t> work;
    for (std::size_t i = 0; i < n; ++i) {
        const auto after = vol[i] + in[i] - out[i] - sinkq[i];
        if (after < 0 || after > cap[i]) work.push_back(i);
    }
    std::vector<std::int64_t> net(n);
    for (std::size_t i = 0; i < n; ++i) net[i] = in[i] - out[i];
    std::int64_t corrections = 0;
    const std::int64_t bound = 64 * static_cast<std::int64_t>(n) + 1024;
    while (!work.empty() && corrections < bound) {
        const auto i = work.front();
        work.pop_front();
        auto after = vol[i] + net[i] - sinkq[i];
        while ((after > cap[i] || after < 0) && corrections < bound) {
            ++corrections;
            if (after < 0 && sinkq[i] > 0) {   // a sink takes only what reaches it
                const auto cut = std::min(sinkq[i], -after);
                sinkq[i] -= cut;
                after += cut;
                continue;
            }
            const bool over = after > cap[i];
            std::size_t best = faces.size();
            std::int64_t bestAmount = 0;
            for (const auto f : touching[i]) {
                const auto r = received(i, f);
                if ((over && r > bestAmount) || (!over && -r > bestAmount)) { best = f; bestAmount = over ? r : -r; }
            }
            if (best == faces.size()) break;
            const auto fix = std::min(bestAmount, over ? after - cap[i] : -after);
            // Shrink face ``best`` by ``fix`` toward zero.
            flux[best] += flux[best] > 0 ? -fix : fix;
            net[i] += over ? -fix : fix;
            if (faces[best].j >= 0) {
                const auto fi = static_cast<std::size_t>(faces[best].i), fj = static_cast<std::size_t>(faces[best].j);
                const auto o = fi == i ? fj : fi;
                net[o] += over ? fix : -fix;
                const auto oa = vol[o] + net[o] - sinkq[o];
                if (oa > cap[o] || oa < 0) work.push_back(o);
            }
            after = vol[i] + net[i] - sinkq[i];
        }
    }
    timing_.limiterPasses = corrections;
    if (!work.empty()) {   // the bound: zero every flux of a cell still in violation until none is
        for (bool again = true; again;) {
            again = false;
            tally();
            for (std::size_t i = 0; i < n; ++i) {
                sinkq[i] = std::max<std::int64_t>(0, std::min(sinkq[i], vol[i] + in[i] - out[i]));
                const auto after = vol[i] + in[i] - out[i] - sinkq[i];
                if (after >= 0 && after <= cap[i]) continue;
                for (const auto f : touching[i]) {
                    if (!flux[f]) continue;
                    flux[f] = 0;
                    again = true;
                }
            }
        }
    }
    tally();
    // Apply. Every nonzero flux runs from the higher solved head to the lower, so the flow graph is acyclic: visiting
    // cells by descending head, a cell's inflow is complete before it gives; its outflow is split over the species of
    // what it holds plus what it received (exact), then over its faces in face order.
    std::vector<std::vector<std::size_t>> gives(n);
    for (std::size_t f = 0; f < faces.size(); ++f) {
        if (!flux[f]) continue;
        const auto i = static_cast<std::size_t>(faces[f].i);
        const std::size_t from = flux[f] > 0 || faces[f].j < 0 ? i : static_cast<std::size_t>(faces[f].j);
        gives[from].push_back(f);
    }
    std::vector<std::size_t> order(n);
    for (std::size_t i = 0; i < n; ++i) order[i] = i;
    std::sort(order.begin(), order.end(), [&](std::size_t a, std::size_t b) {
        return x[a] != x[b] ? x[a] > x[b] : cells[a] < cells[b];
    });
    std::vector<Quanta> gain(n);
    bool moved = false;
    if (velocity) velocity->clear();
    double vmax = 0.;
    for (const auto i : order) {
        if (!out[i] && !sum(gain[i])) continue;
        Quanta avail{};
        const auto it = liquid_.find(cells[i]);
        if (it != liquid_.end()) avail = it->second;
        for (int s = 0; s < SPECIES; ++s) avail[s] += gain[i][s];
        if (out[i] > 0) {
            auto pool = split(std::min(out[i], sum(avail)), avail);
            for (int s = 0; s < SPECIES; ++s) avail[s] -= pool[s];
            auto left = sum(pool);
            for (const auto f : gives[i]) {
                const auto amount = std::min(left, flux[f] > 0 ? flux[f] : -flux[f]);
                const auto part = amount == left ? pool : split(amount, pool);
                for (int s = 0; s < SPECIES; ++s) pool[s] -= part[s];
                left -= amount;
                if (faces[f].j < 0) {
                    for (int s = 0; s < SPECIES; ++s) ledger_.spilled[s] += part[s];
                } else {
                    const auto fi = static_cast<std::size_t>(faces[f].i), fj = static_cast<std::size_t>(faces[f].j);
                    const std::size_t to = i == fi ? fj : fi;
                    for (int s = 0; s < SPECIES; ++s) gain[to][s] += part[s];
                }
                moved |= amount > 0;
                timing_.movedQuanta += amount;
                vmax = std::max(vmax, double(amount) * quantum_mm3_ / h / std::max(1e-9, faces[f].area));
            }
            // A remainder (none when the limiter holds) stays where it is.
            for (int s = 0; s < SPECIES; ++s) avail[s] += pool[s];
        }
        if (sum(avail)) liquid_[cells[i]] = avail;
        else if (it != liquid_.end()) liquid_.erase(it);
        dirty_.insert(cells[i]);
    }
    if (moved) {
        heads_.clear();
        for (std::size_t i = 0; i < n; ++i) heads_.emplace_hint(heads_.end(), cells[i], x[i]);
    }
    // The sinks take what reached them.
    for (auto& sink : *sinks) {
        auto& fh = hands_[static_cast<std::size_t>(sink.slot)];
        const auto found = index.find(sink.cell);
        std::int64_t got = 0;
        if (found != index.end()) {
            auto& available = sinkq[static_cast<std::size_t>(found->second)];
            const auto part = take(sink.cell, std::min(available, sink.demand));
            available -= sum(part);
            for (int s = 0; s < SPECIES; ++s) ledger_.aspirated[s] += part[s];
            got = sum(part);
        }
        if (got < sink.demand) fh.suctionCarry = 0.;   // clipped to what is present: no deficit is carried
        fh.aspiratedMm3 += double(got) * quantum_mm3_;
        moved |= got > 0;
    }
    if (velocity) velocity->push_back(vmax);
    timing_.limiterMs += now_ms() - l0;
    return moved;
}

// Soft tissue displaced across a face of a liquid cell takes (or gives) room: the face's open area times the
// displacement of the tissue cell's centre along the face normal into the liquid cell (the soft family's map).
void Fluid::deformation(World& world, std::vector<std::int64_t>* displaced) {
    std::map<std::int64_t, std::int64_t> next;
    const auto* soft = world.find<Soft>();
    const auto* grid = world.find<MaterialGrid>();
    if (soft && grid && !liquid_.empty()) {
        const Geometry& geo = *geo_;
        std::unordered_map<std::uint16_t, int> region_of;
        for (std::size_t r = 0; r < soft->region_count(); ++r)
            for (auto label : soft->region_input(static_cast<int>(r)).labels) region_of.emplace(label, static_cast<int>(r));
        // (liquid cell, tissue cell, axis, sign toward the liquid cell) per region
        struct Contact { std::int64_t liquid, tissue; int axis, sign; double area; };
        std::vector<std::vector<Contact>> by_region(soft->region_count());
        std::vector<std::vector<Vec3>> points(soft->region_count());
        for (const auto& [cell, q] : liquid_) {
            const auto ijk = grid->index(cell);
            const auto open = ~(grid->owner(cell) ? 0 : grid->mask(cell));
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
    if (next != intrusion_) {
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
    for (const auto& [cell, c] : thermal.cells) {
        const double t = Thermal::AMBIENT + c.joules / cap;
        if (!(t > Thermal::AMBIENT)) continue;
        const double rate = a * std::exp(-ea / (GAS_CONSTANT * (t + 273.15))) - base;
        if (!(rate > 0.)) continue;
        auto& omega = damage_[cell];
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
                        const auto open = ~(grid->owner(nb) ? 0 : grid->mask(nb));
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
        out.replace(FIELD_WOUNDS, RowType::F64, WOUND_WIDTH, keys.data(), rows.data(), keys.size(), revision);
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
        out.replace(FIELD_FLUID_LEDGER, RowType::F64, LEDGER_WIDTH, &key, row, 1, revision);
    }
    if (full || !published_) publishedDamage_.clear();
    {
        std::vector<std::int64_t> keys;
        std::vector<double> rows;
        for (const auto& [cell, omega] : damage_) {
            const auto it = publishedDamage_.find(cell);
            if (it != publishedDamage_.end() && it->second == omega) continue;
            keys.push_back(cell);
            rows.push_back(omega);
            publishedDamage_[cell] = omega;
        }
        if (full) out.replace(FIELD_COAGULATION, RowType::F64, 1, keys.data(), rows.data(), keys.size(), revision);
        else out.upsert(FIELD_COAGULATION, RowType::F64, 1, keys.data(), rows.data(), keys.size(), revision);
    }
    published_ = true;
}

}  // namespace resectionlab::physics
