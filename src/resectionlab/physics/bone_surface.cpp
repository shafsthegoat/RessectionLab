#include "bone_surface.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <string>
#include <stdexcept>

namespace resectionlab::physics {

namespace {

double number(const NumericMap& map, const char* key, double fallback) {
    for (const auto& [k, v] : map)
        if (k == key) return v;
    return fallback;
}

// The standard normal quantile by Newton's method on the error function (p well inside 0 .. 1 here).
double quantile(double p) {
    double x = 0.;
    for (int k = 0; k < 40; ++k) {
        const double f = .5 * std::erfc(-x / std::sqrt(2.)) - p, d = std::exp(-.5 * x * x) / std::sqrt(2. * M_PI);
        const double step = std::clamp(f / std::max(d, 1e-9), -.5, .5);
        x -= step;
        if (std::fabs(step) < 1e-12) break;
    }
    return x;
}

bool any(Vec3 v) { return v.x != 0. || v.y != 0. || v.z != 0.; }

}  // namespace

bool BoneSurface::declared(const Scene& scene) {
    bool on = false;
    for (const auto& entry : scene.instruments()) {
        const double r = number(entry.numbers, "boneSurfaceRevision", 1.);
        if (r != 1. && r != 2.) throw std::invalid_argument("PHYSICS_CONTACT_INVALID: boneSurfaceRevision of " + entry.id);
        on = on || r == 2.;
    }
    return on;
}

BoneSurface::BoneSurface(std::shared_ptr<const Scene> scene, const MaterialGrid& grid) : BoneSurface(std::move(scene), grid, nullptr) {}

BoneSurface::BoneSurface(std::shared_ptr<const Scene> scene, const MaterialGrid& grid, const BoneSurface* bare)
    : scene_(std::move(scene)), hard_(65536, 0) {
    if (const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS")) {
        std::string names = "," + std::string(paths) + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        clearPlacements_ = names.find(",bone-clear-placements,") != std::string::npos;
        allCoverPlacements_ = names.find(",bone-cover-placements,") != std::string::npos;
        everyCut_ = names.find(",bone-every-cut,") != std::string::npos;
    }
    bool covered = false;
    for (const auto& entry : scene_->label_table()) {
        const bool cover = number(entry.properties, "boneCover", 0.) > 0.;
        covered = covered || cover;
        hard_[entry.label] = entry.material == "bone" || (bare && cover);
    }
    if (bare) inner_ = bare->inner_;
    else find_inner();
    if (covered && !bare) cover_.reset(new BoneSurface(scene_, grid, this));
    const auto& sp = scene_->spacing();
    const double h = std::min({sp.x, sp.y, sp.z});
    half_ = .5 * h / GRID_N;
    reach_ = static_cast<std::int64_t>(std::ceil(3. * SIGMA_MM / h));
    double total = 0.;
    for (auto i = -reach_; i <= reach_; ++i)
        for (auto j = -reach_; j <= reach_; ++j)
            for (auto k = -reach_; k <= reach_; ++k) {
                const double d2 = i * i * sp.x * sp.x + j * j * sp.y * sp.y + k * k * sp.z * sp.z;
                if (d2 > 9. * SIGMA_MM * SIGMA_MM) continue;
                kernel_.push_back({{i, j, k}, std::exp(-.5 * d2 / (SIGMA_MM * SIGMA_MM))});
                total += kernel_.back().second;
            }
    for (auto& [_, w] : kernel_) w /= total;
    revision_ = grid.revision();
}

void BoneSurface::find_inner() {
    std::vector<std::uint8_t> outside(65536, 0);
    bool any = false;
    for (const auto& entry : scene_->label_table()) any |= outside[entry.label] = number(entry.properties, "outsideBone", 0.) > 0.;
    if (!any) return;
    const auto& labels = scene_->labels();
    const auto& n = scene_->shape();
    constexpr std::uint8_t OPEN = 0, IN = 1, OUT = 2;
    std::vector<std::uint8_t> side(labels.size(), OPEN);
    std::vector<std::int64_t> front, next;
    for (std::size_t c = 0; c < labels.size(); ++c)
        if (labels[c] && !hard_[labels[c]]) {
            side[c] = outside[labels[c]] ? OUT : IN;
            front.push_back(static_cast<std::int64_t>(c));
        }
    const std::int64_t stride[3] = {n[1] * n[2], n[2], 1};
    for (; !front.empty(); front.swap(next)) {   // breadth first through the empty cells, from both at once
        next.clear();
        for (const auto c : front) {
            const std::int64_t q[3] = {c / stride[0], c / n[2] % n[1], c % n[2]};
            for (int a = 0; a < 3; ++a) for (int sign : {-1, 1}) {
                if (q[a] + sign < 0 || q[a] + sign >= n[a]) continue;
                const auto o = static_cast<std::size_t>(c + sign * stride[a]);
                if (labels[o] || side[o] != OPEN) continue;
                side[o] = side[static_cast<std::size_t>(c)];
                next.push_back(static_cast<std::int64_t>(o));
            }
        }
    }
    for (std::size_t c = 0; c < side.size(); ++c) side[c] = side[c] != OUT && !hard_[labels[c]];
    inner_ = std::make_shared<const std::vector<std::uint8_t>>(std::move(side));
}

bool BoneSurface::tells(const MaterialGrid& grid, std::int64_t cell, std::unordered_set<std::int64_t>& cut) const {
    if (everyCut_) return true;
    if (grid.mask(cell) != grid.rest_mask(cell) || grid.owner(cell)) return cut.insert(cell).second;
    cut.erase(cell);
    return true;
}

void BoneSurface::refresh(const MaterialGrid& grid) const {
    if (grid.revision() == revision_) return;
    const auto since = grid.changes_since(revision_);
    revision_ = grid.revision();
    if (since.overflow) { nodes_.clear(); cut_.clear(); return; }
    for (const auto cell : since.cells) {
        if (!hard_[grid.label(cell)] || !tells(grid, cell, cut_)) continue;
        const auto q = grid.index(cell);
        const auto& n = scene_->shape();
        for (const auto& [d, _] : kernel_) {
            const std::array<std::int64_t, 3> at{q[0] + d[0], q[1] + d[1], q[2] + d[2]};
            if (at[0] >= 0 && at[1] >= 0 && at[2] >= 0 && at[0] < n[0] && at[1] < n[1] && at[2] < n[2])
                nodes_.erase(grid.cell_of(at[0], at[1], at[2]));
        }
    }
}

BoneSurface::Node BoneSurface::node(const MaterialGrid& grid, std::array<std::int64_t, 3> at, bool* edited) const {
    const auto& n = scene_->shape();
    for (int a = 0; a < 3; ++a) if (at[a] < 0 || at[a] >= n[a]) return {};
    const auto cell = grid.cell_of(at[0], at[1], at[2]);
    // The ordinary surface cache only tracks the first edit of a cell. Resolving
    // a load beside a cut needs its *current* occupancy, even on subsequent cuts.
    if (!edited) {
        if (const auto it = nodes_.find(cell); it != nodes_.end()) return it->second;
    }
    Node out;
    double filled = 0.;
    bool cut = false;
    for (const auto& [d, w] : kernel_) {
        const std::array<std::int64_t, 3> q{std::clamp<std::int64_t>(at[0] + d[0], 0, n[0] - 1),
                                            std::clamp<std::int64_t>(at[1] + d[1], 0, n[1] - 1),
                                            std::clamp<std::int64_t>(at[2] + d[2], 0, n[2] - 1)};
        const auto c = grid.cell_of(q[0], q[1], q[2]);
        const auto label = grid.label(c);
        if (!solid(c, label)) continue;
        if (hard_[label] && (grid.mask(c) != grid.rest_mask(c) || grid.owner(c))) {
            if (!edited) { cut = true; break; }
            *edited = true;
            if (!grid.owner(c)) filled += w * grid.solid_fraction(c);
        } else filled += w;
    }
    if (!cut && filled > 0. && filled < 1.) {
        out.mm = -SIGMA_MM * quantile(std::clamp(filled, 1e-6, 1. - 1e-6));
        out.known = std::fabs(out.mm) < LIMIT_MM + 1.5;
    }
    if (!edited) nodes_.emplace(cell, out);
    return out;
}

std::optional<double> BoneSurface::height(const MaterialGrid& grid, Vec3 at, Vec3* normal) const {
    const std::lock_guard<std::mutex> hold(lock_);
    refresh(grid);
    return interpolate(grid, at, normal, nullptr);
}

std::optional<double> BoneSurface::interpolate(const MaterialGrid& grid, Vec3 at, Vec3* normal, bool* edited) const {
    const Vec3 v = scene_->to_voxel(at);
    const std::array<std::int64_t, 3> o{static_cast<std::int64_t>(std::floor(v.x)), static_cast<std::int64_t>(std::floor(v.y)),
                                        static_cast<std::int64_t>(std::floor(v.z))};
    const double f[3] = {v.x - o[0], v.y - o[1], v.z - o[2]};
    double h = 0.;
    Vec3 g;
    for (int i = 0; i < 2; ++i)
        for (int j = 0; j < 2; ++j)
            for (int k = 0; k < 2; ++k) {
                const auto p = node(grid, {o[0] + i, o[1] + j, o[2] + k}, edited);
                if (!p.known) return {};
                const double a = i ? f[0] : 1. - f[0], b = j ? f[1] : 1. - f[1], c = k ? f[2] : 1. - f[2];
                h += a * b * c * p.mm;
                g = g + Vec3{(i ? 1. : -1.) * b * c * p.mm, (j ? 1. : -1.) * a * c * p.mm, (k ? 1. : -1.) * a * b * p.mm};
            }
    if (std::fabs(h) > LIMIT_MM) return {};
    if (normal) {
        // The gradient per voxel index taken to the world by the inverse transpose of the affine.
        const auto& m = scene_->inverse();
        const Vec3 w{m[0] * g.x + m[4] * g.y + m[8] * g.z, m[1] * g.x + m[5] * g.y + m[9] * g.z, m[2] * g.x + m[6] * g.y + m[10] * g.z};
        if (!(norm(w) > 1e-9)) return {};
        *normal = unit(w);
    }
    return h;
}

std::optional<Vec3> BoneSurface::cut_normal(const MaterialGrid& grid, Vec3 at) const {
    bool edited = false;
    Vec3 n;
    if (!interpolate(grid, at, &n, &edited) || !edited) return std::nullopt;
    return n;
}

bool BoneSurface::exposed(const MaterialGrid& grid, std::int64_t cell, int sub) const {
    const auto q = grid.index(cell);
    const int stride[3] = {GRID_N * GRID_N, GRID_N, 1};
    for (int a = 0; a < 3; ++a) {
        const int s = sub / stride[a] % GRID_N;
        for (int sign : {-1, 1}) {
            if (s != (sign < 0 ? 0 : GRID_N - 1)) continue;
            auto o = q;
            o[a] += sign;
            if (o[a] < 0 || o[a] >= scene_->shape()[a]) continue;
            const auto beside = grid.cell_of(o[0], o[1], o[2]);
            if (!solid(beside, grid.label(beside))) return true;
        }
    }
    return false;
}

double BoneSurface::behind(const MaterialGrid& grid, Vec3 at, Vec3 normal) const {
    constexpr double STEP = .1;
    double last = 0., depth = 0.;
    while (depth < POST_MM - 1e-9) {
        const auto h = height(grid, at - (depth + STEP) * normal);
        if (!h || *h > last - .5 * STEP) break;
        last = *h;
        depth += STEP;
    }
    return std::max(depth, STEP);
}

Vec3 BoneSurface::shift(const MaterialGrid& grid, std::int64_t cell, int sub, Vec3* face, double* post) const {
    const std::lock_guard<std::mutex> hold(placedLock_);
    if (grid.revision() != placedRevision_) {
        const auto since = grid.changes_since(placedRevision_);
        placedRevision_ = grid.revision();
        bool clear = since.overflow, cutCover = false;
        if (clear) placedCut_.clear();
        std::array<std::int64_t, 3> lo{INT64_MAX, INT64_MAX, INT64_MAX}, hi{-1, -1, -1};   // the cells of cover cut since
        for (const auto c : since.cells) {
            const auto label = grid.label(c);
            if (!placed(label) || !tells(grid, c, placedCut_)) continue;
            if (clearPlacements_ || hard(label) || (grid.mask(c) == grid.rest_mask(c) && !grid.owner(c))) {
                clear = true;
                break;
            }
            cutCover = true;
            const auto q = grid.index(c);
            for (int a = 0; a < 3; ++a) lo[a] = std::min(lo[a], q[a]), hi[a] = std::max(hi[a], q[a]);
        }
        if (clear) placed_.clear();
        else if (cutCover) {
            // A new cut in the cover can only turn known cover nodes into
            // unknown ones. No previously missing height can become valid:
            // a point either loses a corner or keeps its exact interpolation.
            // Hard samples depend on bone alone. A restore overflows the journal.
            // A placement asks the nodes about its own cell and, for its post, those as far as it may move and be deep.
            const auto& sp = scene_->spacing();
            const std::int64_t far = cover_->reach_ + 1 + static_cast<std::int64_t>(std::ceil((LIMIT_MM + POST_MM) / std::min({sp.x, sp.y, sp.z})));
            for (auto it = placed_.begin(); it != placed_.end();) {
                const auto q = grid.index(it->first);
                const bool near = allCoverPlacements_ || (q[0] >= lo[0] - far && q[0] <= hi[0] + far && q[1] >= lo[1] - far && q[1] <= hi[1] + far &&
                                                          q[2] >= lo[2] - far && q[2] <= hi[2] + far);
                if (it->second->usedCover && near) it = placed_.erase(it);
                else ++it;
            }
        }
    }
    auto& kept = placed_[cell];
    if (!kept) {
        kept = std::make_unique<Placed>();
        for (int s = 0; s < GRID_SAMPLES; ++s) {
            kept->move[s] = place(grid, cell, s, &kept->face[s], kept->usedCover);
            if (any(kept->face[s])) {
                const auto& surface = hard_[grid.label(cell)] ? *this : *cover_;
                kept->post[s] = surface.behind(grid, grid.sample_centre(cell, s) + kept->move[s] + half_ * kept->face[s], kept->face[s]);
            }
        }
    }
    if (face) *face = kept->face[sub];
    if (post) *post = kept->post[sub];
    return kept->move[sub];
}

Vec3 BoneSurface::place(const MaterialGrid& grid, std::int64_t cell, int sub, Vec3* face, bool& usedCover) const {
    const auto label = grid.label(cell);
    const Vec3 at = grid.sample_centre(cell, sub);
    const double half = half_;
    Vec3 n;
    const auto h = height(grid, at, &n);
    if (hard_[label]) {
        if (!h || !(*h > -half || exposed(grid, cell, sub))) return {};
        // The height is a distance only near the surface: one step from a cube's place can miss it by an eighth of a
        // millimetre, a stair for an edge that slides on the bone. A few more steps bring the face onto it.
        Vec3 move = n * (-half - *h);
        for (int k = 0; k < 4; ++k) {
            const auto left = height(grid, at + move + half * n, &n);
            if (!left || std::fabs(*left) < .002) break;
            move = move - n * *left;
        }
        if (face) *face = n;
        return move;
    }
    if (inner_ && (*inner_)[static_cast<std::size_t>(cell)]) return {};   // what lies within the vault stays there
    const Vec3 up = h && *h < half ? n * (half - *h) : Vec3{};
    if (!cover_) return up;
    // The cover's own samples end at its surface, everything else begins there; neither goes into the bone.
    Vec3 m;
    const auto c = cover_->height(grid, at, &m);
    if (!c) return up;
    usedCover = true;
    if (!cover_->hard_[label]) return *c < half ? m * (half - *c) : up;
    if (any(up) || !(*c > -half || cover_->exposed(grid, cell, sub))) return up;
    const Vec3 move = m * (-half - *c);
    if (face) *face = m;
    return h && *h + dot(move, n) < half ? n * (half - *h) : move;
}

}  // namespace resectionlab::physics
