#include "grid.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <unordered_set>

namespace resectionlab::physics {

namespace {

[[noreturn]] void invalid(const std::string& what) { throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: material grid " + what); }

int popcount(std::uint64_t v) { return __builtin_popcountll(v); }

// --- shapes: RAS bounds, a cell-level cull and the sample test ---
struct CapsuleShape {
    Capsule c;
    Vec3 d;
    double dd;
    explicit CapsuleShape(const Capsule& capsule) : c(capsule), d(capsule.b - capsule.a), dd(dot(d, d)) {
        if (!std::isfinite(dd) || !std::isfinite(c.radius) || c.radius < 0. || !std::isfinite(c.a.x) ||
            !std::isfinite(c.a.y) || !std::isfinite(c.a.z))
            throw std::invalid_argument("MATERIAL_SOLID_INVALID: capsule");
    }
    double distance_squared(Vec3 p) const {
        const Vec3 ap = p - c.a;
        double t = dd > 0. ? dot(ap, d) / dd : 0.;
        t = std::min(1., std::max(0., t));
        const Vec3 q = p - (c.a + t * d);
        return dot(q, q);
    }
    double distance(Vec3 p) const { return std::sqrt(distance_squared(p)) - c.radius; }
    bool contains(Vec3 p) const { return distance_squared(p) <= c.radius * c.radius; }
    bool may_meet(Vec3 centre, double reach) const {
        const double r = c.radius + reach;
        return distance_squared(centre) <= r * r;
    }
    void bounds(Vec3& lo, Vec3& hi) const {
        lo = {std::min(c.a.x, c.b.x) - c.radius, std::min(c.a.y, c.b.y) - c.radius, std::min(c.a.z, c.b.z) - c.radius};
        hi = {std::max(c.a.x, c.b.x) + c.radius, std::max(c.a.y, c.b.y) + c.radius, std::max(c.a.z, c.b.z) + c.radius};
    }
};

struct CylinderShape : CapsuleShape {
    using CapsuleShape::CapsuleShape;
    double distance(Vec3 p) const {
        if (!dd) return CapsuleShape::distance(p);
        const double t = dot(p-c.a,d)/dd;
        const double radial = norm(p-(c.a+t*d))-c.radius;
        const double axial = std::max(-t,t-1.)*std::sqrt(dd);
        return std::min(std::max(radial,axial),0.)+std::hypot(std::max(0.,radial),std::max(0.,axial));
    }
    bool contains(Vec3 p) const { return distance(p) <= 0.; }
};

struct BoxShape {
    OrientedBox b;
    explicit BoxShape(const OrientedBox& box) : b(box) {
        const double h[3] = {b.half.x, b.half.y, b.half.z};
        for (int i = 0; i < 3; ++i) {
            if (std::isnan(h[i]) || h[i] < 0.) throw std::invalid_argument("MATERIAL_SOLID_INVALID: box half extent");
            const Vec3& u = b.axes[i];
            if (!std::isfinite(u.x) || !std::isfinite(u.y) || !std::isfinite(u.z) || std::fabs(norm(u) - 1.) > 1e-9)
                throw std::invalid_argument("MATERIAL_SOLID_INVALID: box axes must be unit");
        }
        if (!std::isfinite(b.centre.x) || !std::isfinite(b.centre.y) || !std::isfinite(b.centre.z))
            throw std::invalid_argument("MATERIAL_SOLID_INVALID: box centre");
    }
    double half(int i) const { return i == 0 ? b.half.x : i == 1 ? b.half.y : b.half.z; }
    bool within(Vec3 p, double reach) const {
        const Vec3 r = p - b.centre;
        for (int i = 0; i < 3; ++i)
            if (!(std::fabs(dot(r, b.axes[i])) <= half(i) + reach)) return false;
        return true;
    }
    double distance(Vec3 p) const {
        double outside = 0., inside = -std::numeric_limits<double>::infinity();
        for (int i = 0; i < 3; ++i) {
            const double d = std::fabs(dot(p - b.centre, b.axes[i])) - half(i);
            if (d > 0.) outside += d * d;
            inside = std::max(inside, d);
        }
        return std::sqrt(outside) + std::min(0., inside);
    }
    bool contains(Vec3 p) const { return within(p, 0.); }
    bool may_meet(Vec3 centre, double reach) const { return within(centre, reach); }
    void bounds(Vec3& lo, Vec3& hi) const {
        double e[3] = {0., 0., 0.};
        for (int i = 0; i < 3; ++i) {
            const Vec3& u = b.axes[i];
            const double comp[3] = {std::fabs(u.x), std::fabs(u.y), std::fabs(u.z)};
            for (int k = 0; k < 3; ++k)
                if (comp[k] > 0.) e[k] += comp[k] * half(i);   // an infinite half extent gives an infinite bound
        }
        lo = {b.centre.x - e[0], b.centre.y - e[1], b.centre.z - e[2]};
        hi = {b.centre.x + e[0], b.centre.y + e[1], b.centre.z + e[2]};
    }
};

// The wall wire format puts the first signed sample in the low byte.
void pack_samples(std::uint32_t* w, const std::int8_t* v) {
    static_assert(GRID_SAMPLES == 64);
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
    std::memcpy(w, v, GRID_SAMPLES);
#else
    for (int i = 0; i < 16; ++i)
        w[i] = std::uint32_t(std::uint8_t(v[4 * i])) | std::uint32_t(std::uint8_t(v[4 * i + 1])) << 8 |
               std::uint32_t(std::uint8_t(v[4 * i + 2])) << 16 | std::uint32_t(std::uint8_t(v[4 * i + 3])) << 24;
#endif
}

void add_count(LabelCounts& counts, std::uint16_t label, std::uint64_t n) {
    auto at = std::lower_bound(counts.begin(), counts.end(), label,
                               [](const auto& entry, std::uint16_t value) { return entry.first < value; });
    if (at != counts.end() && at->first == label) at->second += n;
    else counts.insert(at, {label, n});
}

}  // namespace

MaterialGrid::MaterialGrid(std::shared_ptr<const Scene> scene) : scene_(std::move(scene)) {
    if (!scene_ || !scene_->material()) throw std::invalid_argument("PHYSICS_WORLD_INVALID: material grid without input");
    material_ = scene_->material();
    ni_ = scene_->shape()[0];
    nj_ = scene_->shape()[1];
    nk_ = scene_->shape()[2];
    cells_ = ni_ * nj_ * nk_;
    const auto& m = *material_;
    rest_.assign(m.piaCells.size(), 0);
    bool searchMasks = false;
    if (const char* paths = std::getenv("RESECTIONLAB_REFERENCE_PATHS")) {
        std::string names = "," + std::string(paths) + ",";
        names.erase(std::remove(names.begin(), names.end(), ' '), names.end());
        searchMasks = names.find(",grid-search-masks,") != std::string::npos;
        fullStrainViews_ = names.find(",cutting-full-strain-views,") != std::string::npos;
        scanSamples_ = names.find(",grid-scan-samples,") != std::string::npos ||
                       names.find(",contact-scan-samples,") != std::string::npos;
    }
    if (!searchMasks) maskPages_.resize((cells_ + 4095) / 4096);
    for (std::size_t i = 0; i < m.piaCells.size(); ++i) {
        for (int s = 0; s < GRID_SAMPLES; ++s)
            if (m.piaValues[i * GRID_SAMPLES + s] > 0) rest_[i] |= std::uint64_t(1) << s;
        if (searchMasks) continue;
        const auto cell = m.piaCells[i];
        auto& page = maskPages_[cell >> 12];
        if (!page.pia) page.first = piaWords_.size();
        const auto group = group_bit(cell);
        if (!(page.pia & group)) {
            page.pia |= group;
            piaWords_.push_back({0, i});
        }
        piaWords_.back().bits |= std::uint64_t(1) << (cell & 63);
    }

    for (const auto& entry : scene_->label_table())
        if (std::find(classes_.begin(), classes_.end(), entry.material) == classes_.end()) classes_.push_back(entry.material);
    std::sort(classes_.begin(), classes_.end());
    if (classes_.size() > 32) throw std::invalid_argument("PHYSICS_SCENE_INVALID: more than 32 material classes");
    std::size_t labels = 1;
    for (const auto& entry : scene_->label_table()) labels = std::max<std::size_t>(labels, entry.label + 1u);
    for (const auto& entry : m.startRemovedByLabel) labels = std::max<std::size_t>(labels, entry.first + 1u);
    class_of_label_.assign(labels, -1);
    for (const auto& entry : scene_->label_table())
        class_of_label_[entry.label] = static_cast<std::int16_t>(
            std::find(classes_.begin(), classes_.end(), entry.material) - classes_.begin());

    for (int s = 0; s < GRID_SAMPLES; ++s) {
        const int a = s / 16, b = (s / 4) % 4, c = s % 4;
        offsets_[s] = {(a + .5) / GRID_N - .5, (b + .5) / GRID_N - .5, (c + .5) / GRID_N - .5};
    }
    const auto& A = scene_->affine();
    for (int sx = -1; sx <= 1; sx += 2)
        for (int sy = -1; sy <= 1; sy += 2)
            for (int sz = -1; sz <= 1; sz += 2) {
                const double o = scene_->sections().empty() ? .5 - .5 / GRID_N : .5;
                const Vec3 v{A[0] * sx * o + A[1] * sy * o + A[2] * sz * o, A[4] * sx * o + A[5] * sy * o + A[6] * sz * o,
                             A[8] * sx * o + A[9] * sy * o + A[10] * sz * o};
                cell_reach_ = std::max(cell_reach_, norm(v));
            }

    // Band stencil, as surgical_material_boundary._band_of: offsets within ceil(band / spacing) cells per axis whose
    // box distance norm(max(|d| - 1, 0) * spacing) is at most the band.
    const Vec3& sp = scene_->spacing();
    const double spacing[3] = {sp.x, sp.y, sp.z};
    std::int64_t reach[3];
    for (int i = 0; i < 3; ++i) reach[i] = static_cast<std::int64_t>(std::ceil(m.bandMm / spacing[i]));
    for (std::int64_t di = -reach[0]; di <= reach[0]; ++di)
        for (std::int64_t dj = -reach[1]; dj <= reach[1]; ++dj)
            for (std::int64_t dk = -reach[2]; dk <= reach[2]; ++dk) {
                const double gx = static_cast<double>(std::max<std::int64_t>(std::llabs(di) - 1, 0)) * spacing[0];
                const double gy = static_cast<double>(std::max<std::int64_t>(std::llabs(dj) - 1, 0)) * spacing[1];
                const double gz = static_cast<double>(std::max<std::int64_t>(std::llabs(dk) - 1, 0)) * spacing[2];
                if (std::sqrt(gx * gx + gy * gy + gz * gz) <= m.bandMm) stencil_.push_back({di, dj, dk});
            }

    // Time zero: the start's partly taken cells, its emptied cells and its ledger.
    for (std::size_t i = 0; i < m.startCells.size(); ++i) edits_[m.startCells[i]] = m.startMasks[i];
    emptied_ = m.startEmptied;
    for (std::size_t i = 0; i < emptied_.size(); ++i) {
        emptied_at_[emptied_[i]] = static_cast<std::uint32_t>(i);
        if (rest_mask(emptied_[i])) edits_[emptied_[i]] = 0;
    }
    index_changes();
    removed_by_label_.assign(labels, 0);
    for (const auto& [label, count] : m.startRemovedByLabel) removed_by_label_[label] = count;
}

std::array<std::int64_t, 3> MaterialGrid::index(std::int64_t cell) const {
    return {cell / (nj_ * nk_), (cell / nk_) % nj_, cell % nk_};
}

void MaterialGrid::index_changes() {
    if (maskPages_.empty()) return;
    for (auto& page : maskPages_) page.edits = page.owners = 0;
    for (const auto& entry : edits_) maskPages_[entry.first >> 12].edits |= group_bit(entry.first);
    for (const auto& entry : owners_) maskPages_[entry.first >> 12].owners |= group_bit(entry.first);
}

std::size_t MaterialGrid::pia_index(std::int64_t cell) const {
    if (maskPages_.empty()) {
        const auto& pia = material_->piaCells;
        const auto at = std::lower_bound(pia.begin(), pia.end(), cell);
        return at != pia.end() && *at == cell ? static_cast<std::size_t>(at - pia.begin()) : rest_.size();
    }
    const auto& page = maskPages_[cell >> 12];
    const auto group = group_bit(cell);
    if (!(page.pia & group)) return rest_.size();
    const auto& word = piaWords_[page.first + popcount(page.pia & (group - 1))];
    const auto bit = std::uint64_t(1) << (cell & 63);
    return (word.bits & bit) ? word.first + popcount(word.bits & (bit - 1)) : rest_.size();
}

std::uint64_t MaterialGrid::rest_mask(std::int64_t cell) const {
    if (!label(cell)) return 0;
    if (const auto* sec = scene_->section(cell)) return sec->bits;
    const auto index = pia_index(cell);
    return index == rest_.size() ? GRID_FULL : rest_[index];
}

std::vector<std::uint64_t> MaterialGrid::start_masks(bool excludeExposure) const {
    const auto& labels = scene_->labels();
    std::vector<std::uint64_t> masks(labels.size());
    for (std::size_t c = 0; c < labels.size(); ++c) masks[c] = labels[c] ? GRID_FULL : 0;
    for (const auto& [cell, section] : scene_->sections()) masks[cell] = section.bits;
    // These sparse overrides are validated against the rest grid on input.
    for (std::size_t i = 0; i < rest_.size(); ++i) masks[material_->piaCells[i]] = rest_[i];
    for (std::size_t i = 0; i < material_->startCells.size(); ++i)
        masks[material_->startCells[i]] = material_->startMasks[i];
    for (auto c : material_->startEmptied) masks[c] = 0;
    if (excludeExposure)
        for (const auto& [c, id] : owners_) if (id && id < LOOSE_BODY) masks[c] = 0;
    return masks;
}

std::uint64_t MaterialGrid::mask(std::int64_t cell) const {
    if (!maskPages_.empty() && !(maskPages_[cell >> 12].edits & group_bit(cell))) return rest_mask(cell);
    const auto found = edits_.find(cell);
    return found != edits_.end() ? found->second : rest_mask(cell);
}

double MaterialGrid::solid_fraction(std::int64_t cell) const {
    if (const auto* sec = scene_->section(cell)) return sec->count(mask(cell)) / GRID_SAMPLES;
    return static_cast<double>(popcount(mask(cell))) / GRID_SAMPLES;
}

int MaterialGrid::material_class(std::int64_t cell) const {
    const auto l = label(cell);
    return l < class_of_label_.size() ? class_of_label_[l] : -1;
}

std::uint32_t MaterialGrid::classes_mask(const std::vector<std::string>& names) const {
    std::uint32_t bits = 0;
    for (const auto& name : names) {
        const auto at = std::find(classes_.begin(), classes_.end(), name);
        if (at == classes_.end()) throw std::invalid_argument("MATERIAL_CLASS_UNKNOWN: " + name);
        bits |= 1u << (at - classes_.begin());
    }
    return bits;
}

std::map<std::uint16_t, std::array<double,3>> MaterialGrid::section_volumes() const {
    const auto& a = scene_->affine();
    const double unit = std::abs(dot({a[0],a[4],a[8]}, cross({a[1],a[5],a[9]}, {a[2],a[6],a[10]}))) / GRID_SAMPLES;
    std::map<std::uint16_t, std::array<double,3>> out;
    std::vector<std::int64_t> cells;
    for (const auto& [cell, s] : scene_->sections()) cells.push_back(cell);
    std::sort(cells.begin(), cells.end());
    for (auto cell : cells) {
        const auto& s = *scene_->section(cell);
        auto& v = out[label(cell)];
        const auto kept = mask(cell);
        v[1] += unit*s.count(kept);
        v[2] += unit*s.count(s.bits & ~kept);
        v[0] = v[1]+v[2];
    }
    return out;
}

Vec3 MaterialGrid::sample_centre(std::int64_t cell, int sub) const {
    const auto ijk = index(cell);
    Vec3 o = offsets_[sub];
    if (const auto* sec = scene_->section(cell)) {
        const double shift = sec->clip(sub).shift;
        (sec->axis == 0 ? o.x : sec->axis == 1 ? o.y : o.z) += shift;
    }
    return scene_->to_ras({static_cast<double>(ijk[0]) + o.x, static_cast<double>(ijk[1]) + o.y,
                           static_cast<double>(ijk[2]) + o.z});
}

std::array<std::int64_t, 6> MaterialGrid::index_box(Vec3 lo, Vec3 hi) const {
    double vmin[3] = {std::numeric_limits<double>::infinity(), std::numeric_limits<double>::infinity(),
                      std::numeric_limits<double>::infinity()};
    double vmax[3] = {-vmin[0], -vmin[1], -vmin[2]};
    const std::int64_t n[3] = {ni_, nj_, nk_};
    bool unbounded = !(std::isfinite(lo.x) && std::isfinite(lo.y) && std::isfinite(lo.z) && std::isfinite(hi.x) &&
                       std::isfinite(hi.y) && std::isfinite(hi.z));
    if (!unbounded) {
        for (int corner = 0; corner < 8; ++corner) {
            const Vec3 p{corner & 4 ? hi.x : lo.x, corner & 2 ? hi.y : lo.y, corner & 1 ? hi.z : lo.z};
            const Vec3 v = scene_->to_voxel(p);
            const double c[3] = {v.x, v.y, v.z};
            for (int i = 0; i < 3; ++i) {
                vmin[i] = std::min(vmin[i], c[i]);
                vmax[i] = std::max(vmax[i], c[i]);
            }
        }
    }
    std::array<std::int64_t, 6> box{};
    for (int i = 0; i < 3; ++i) {
        // A cell's samples lie within 0.375 voxels of its centre; 0.5 keeps a margin.
        const double a = unbounded ? 0. : std::max(0., std::ceil(vmin[i] - .5));
        const double b = unbounded ? double(n[i] - 1) : std::min(double(n[i] - 1), std::floor(vmax[i] + .5));
        box[i] = static_cast<std::int64_t>(a);
        box[3 + i] = static_cast<std::int64_t>(b);
    }
    return box;
}

std::vector<std::int64_t> MaterialGrid::cells_with_material(std::array<std::int64_t, 3> lo,
                                                            std::array<std::int64_t, 3> hi) const {
    const std::int64_t n[3] = {ni_, nj_, nk_};
    for (int i = 0; i < 3; ++i) {
        lo[i] = std::max<std::int64_t>(lo[i], 0);
        hi[i] = std::min<std::int64_t>(hi[i], n[i] - 1);
    }
    std::vector<std::int64_t> out;
    for (std::int64_t i = lo[0]; i <= hi[0]; ++i)
        for (std::int64_t j = lo[1]; j <= hi[1]; ++j)
            for (std::int64_t k = lo[2]; k <= hi[2]; ++k) {
                const auto cell = cell_of(i, j, k);
                if (mask(cell)) out.push_back(cell);
            }
    return out;
}

template <class Shape>
std::vector<CellBits> MaterialGrid::inside(const Shape& shape, std::uint32_t classes) const {
    Vec3 lo, hi;
    shape.bounds(lo, hi);
    const auto box = index_box(lo, hi);
    std::vector<CellBits> out;
    for (std::int64_t i = box[0]; i <= box[3]; ++i)
        for (std::int64_t j = box[1]; j <= box[4]; ++j)
            for (std::int64_t k = box[2]; k <= box[5]; ++k) {
                const auto cell = cell_of(i, j, k);
                const auto m = mask(cell);
                if (!m) continue;
                const int cls = material_class(cell);
                if (cls < 0 || !((classes >> cls) & 1u)) continue;
                const Vec3 centre = scene_->to_ras({double(i), double(j), double(k)});
                if (!shape.may_meet(centre, cell_reach_ + 1e-9)) continue;
                std::uint64_t bits = 0;
                for (std::uint64_t rest = m; rest; rest &= rest - 1) {
                    const int s = __builtin_ctzll(rest);
                    if (shape.contains(sample_centre(cell, s)))
                        bits |= std::uint64_t(1) << s;
                }
                if (bits) out.push_back({cell, bits});
            }
    return out;
}

std::vector<CellBits> MaterialGrid::samples_inside(const Solid& solid, std::uint32_t classes) const {
    switch (solid.kind) {
        case SolidKind::Capsule: return inside(CapsuleShape(solid.capsule), classes);
        case SolidKind::Cylinder: return inside(CylinderShape(solid.capsule), classes);
        case SolidKind::Box: return inside(BoxShape(solid.box), classes);
    }
    throw std::invalid_argument("MATERIAL_SOLID_INVALID: kind");
}

std::optional<NearestSample> MaterialGrid::nearest(Vec3 point, double radius, std::uint32_t classes) const {
    if (!std::isfinite(radius) || radius < 0.) throw std::invalid_argument("MATERIAL_QUERY_INVALID: radius");
    const auto box = index_box(point - Vec3{radius, radius, radius}, point + Vec3{radius, radius, radius});
    std::optional<NearestSample> best;
    double best_d2 = radius * radius;
    for (std::int64_t i = box[0]; i <= box[3]; ++i)
        for (std::int64_t j = box[1]; j <= box[4]; ++j)
            for (std::int64_t k = box[2]; k <= box[5]; ++k) {
                const auto cell = cell_of(i, j, k);
                const auto m = mask(cell);
                if (!m) continue;
                const int cls = material_class(cell);
                if (cls < 0 || !((classes >> cls) & 1u)) continue;
                const Vec3 c = scene_->to_ras({double(i), double(j), double(k)}) - point;
                const double reach = std::sqrt(best_d2) + cell_reach_ + 1e-9;
                if (dot(c, c) > reach * reach) continue;
                for (std::uint64_t rest = m; rest; rest &= rest - 1) {
                    const int s = __builtin_ctzll(rest);
                    const Vec3 d = sample_centre(cell, s) - point;
                    const double d2 = dot(d, d);
                    if (d2 < best_d2 || (!best && d2 <= best_d2)) {
                        best_d2 = d2;
                        best = NearestSample{cell, s, 0.};
                    }
                }
            }
    if (best) best->distanceMm = std::sqrt(best_d2);
    return best;
}

// --- edits ---

void MaterialGrid::touch(std::int64_t cell) {
    journal_.emplace_back(revision_, cell);
    while (journal_.size() > journal_limit_) {
        floor_ = std::max(floor_, journal_.front().first);
        journal_.pop_front();
    }
}

void MaterialGrid::set_journal_limit(std::size_t entries) {
    journal_limit_ = std::max<std::size_t>(entries, 1);
    while (journal_.size() > journal_limit_) {
        floor_ = std::max(floor_, journal_.front().first);
        journal_.pop_front();
    }
}

LabelCounts MaterialGrid::apply(std::vector<CellBits> edits) {
    std::sort(edits.begin(), edits.end(), [](const CellBits& a, const CellBits& b) { return a.cell < b.cell; });
    LabelCounts counts;
    bool begun = false;
    for (std::size_t at = 0; at < edits.size();) {
        const auto cell = edits[at].cell;
        if (!valid(cell)) throw std::invalid_argument("MATERIAL_EDIT_INVALID: cell");
        std::uint64_t bits = 0;
        for (; at < edits.size() && edits[at].cell == cell; ++at) bits |= edits[at].bits;
        const auto current = mask(cell);
        const auto take = bits & current;
        if (!take) continue;
        if (!begun) {
            begin_edit();
            begun = true;
        }
        const auto next = current & ~take;
        edits_[cell] = next;
        if (!maskPages_.empty()) maskPages_[cell >> 12].edits |= group_bit(cell);
        // A subsequent mask-only edit of a cell already carrying a distance
        // must also clear its field. Analytic edits lower this to their distance.
        auto held = fronts_.find(cell);
        if (held != fronts_.end())
            for (auto bitsLeft = take; bitsLeft; bitsLeft &= bitsLeft - 1)
                held->second[__builtin_ctzll(bitsLeft)] = -1;
        const auto l = label(cell);
        removed_by_label_[l] += static_cast<std::uint64_t>(popcount(take));
        add_count(counts, l, static_cast<std::uint64_t>(popcount(take)));
        if (!next) {
            emptied_at_[cell] = static_cast<std::uint32_t>(emptied_.size());
            emptied_.push_back(cell);
        }
        touch(cell);
    }
    return counts;
}

LabelCounts MaterialGrid::clear(std::int64_t cell, std::uint64_t bits) { return apply({CellBits{cell, bits}}); }

LabelCounts MaterialGrid::clear_cells(const std::vector<CellBits>& edits) { return apply(edits); }

double MaterialGrid::uncut_quantum() const {
    const auto& sp = scene_->spacing();
    return 2. * std::max({sp.x, sp.y, sp.z}) / (GRID_N * 127.);
}

// Only sample around actual losses. The native opening probe reaches 1 mm outside
// plus 3 mm through undrawn tissue. Include the enclosing interpolation cell.
std::vector<MaterialGrid::Gap> MaterialGrid::gap_cells(const std::vector<CellBits>& edits) const {
    const auto& sp = scene_->spacing();
    const double reach = std::max(4., material_->bandMm);
    const auto rx = std::int64_t(std::ceil(reach / sp.x)), ry = std::int64_t(std::ceil(reach / sp.y)),
               rz = std::int64_t(std::ceil(reach / sp.z));
    std::map<std::uint16_t, std::unordered_set<std::int64_t>> by_label;
    for (const auto& edit : edits) {
        if (!valid(edit.cell)) throw std::invalid_argument("MATERIAL_EDIT_INVALID: cell");
        if (!(edit.bits & mask(edit.cell))) continue;
        const auto donor = label(edit.cell);
        auto& targets = by_label[donor];
        const auto p = index(edit.cell);
        for (auto i = std::max<std::int64_t>(0, p[0]-rx); i <= p[0]+rx && i < ni_; ++i)
            for (auto j = std::max<std::int64_t>(0, p[1]-ry); j <= p[1]+ry && j < nj_; ++j)
                for (auto k = std::max<std::int64_t>(0, p[2]-rz); k <= p[2]+rz && k < nk_; ++k) {
                    const auto cell = cell_of(i,j,k);
                    if (label(cell) != donor) targets.insert(cell);
                }
    }
    std::vector<Gap> gaps;
    for (const auto& [donor, targets] : by_label)
        for (auto cell : targets) gaps.emplace_back(cell, donor);
    std::sort(gaps.begin(), gaps.end());
    return gaps;
}

template <class Shape>
MaterialGrid::Front MaterialGrid::distances(const Shape& shape, std::uint32_t classes,
                                            const std::vector<CellBits>& edits) const {
    Vec3 lo, hi;
    shape.bounds(lo, hi);
    const double reach = uncut_quantum() * 127.;
    const Vec3 pad{reach, reach, reach};
    const auto box = index_box(lo - pad, hi + pad);
    Front rows;
    for (auto i = box[0]; i <= box[3]; ++i)
        for (auto j = box[1]; j <= box[4]; ++j)
            for (auto k = box[2]; k <= box[5]; ++k) {
                const auto cell = cell_of(i, j, k);
                const int cls = material_class(cell);
                if (cls < 0 || !((classes >> cls) & 1u)) continue;
                if (!shape.may_meet(scene_->to_ras({double(i), double(j), double(k)}), cell_reach_ + reach)) continue;
                FrontRow row{cell, {}};
                for (int s = 0; s < GRID_SAMPLES; ++s) row.mm[s] = shape.distance(sample_centre(cell, s));
                rows.push_back(row);
            }
    for (const auto& [cell, donor] : gap_cells(edits)) {
        const auto p = index(cell);
        if (!shape.may_meet(scene_->to_ras({double(p[0]), double(p[1]), double(p[2])}), cell_reach_ + reach)) continue;
        FrontRow row{cell, {}, donor};
        for (int s = 0; s < GRID_SAMPLES; ++s) row.mm[s] = shape.distance(sample_centre(cell, s));
        rows.push_back(row);
    }
    return rows;
}

LabelCounts MaterialGrid::clear_cells(const std::vector<CellBits>& edits, const Front& front) {
    for (const auto& row : front)
        if (!valid(row.cell)) throw std::invalid_argument("MATERIAL_EDIT_INVALID: front cell");
    auto counts = apply(edits);
    if (counts.empty() || archiveVersion_ < 2) return counts;
    const double q = uncut_quantum();
    for (const auto& row : front) {
        if (row.donor && archiveVersion_ < 3) continue;
        const auto cell = row.cell;
        // An extension belongs to the removed tissue alone. A neighbour's mask
        // must neither clamp its sign nor be changed by it.
        const auto rest = row.donor ? 0 : rest_mask(cell), kept = row.donor ? 0 : mask(cell);
        auto key = cell;
        Uncut next;
        next.fill(127);
        if (row.donor) {
            for (key = -1-cell; ; key -= cells_) {
                const auto it = gaps_.find(key);
                if (it == gaps_.end()) break;
                if (it->second.first == row.donor) { next = it->second.second; break; }
            }
        } else if (const auto it = fronts_.find(cell); it != fronts_.end()) next = it->second;
        bool changed = false;
        for (int s = 0; s < GRID_SAMPLES; ++s) {
            // Quantise once. A limited stroke can stop part-way through a
            // plane of tied samples. Never change the physical classification.
            int v = int(std::nearbyint(std::clamp(row.mm[s] / q, -127., 127.)));
            if (kept >> s & 1u) v = std::max(1, v);
            else if (rest >> s & 1u) v = std::min(-1, v);
            if (v < next[s]) { next[s] = static_cast<std::int8_t>(v); changed = true; }
        }
        if (changed) {
            if (row.donor) gaps_[key] = {row.donor, next};
            else fronts_[cell] = next;
            if (published_) front_dirty_.push_back(key);
        }
    }
    return counts;
}

LabelCounts MaterialGrid::clear_cells(const std::vector<CellBits>& edits, const Solid& solid, std::uint32_t classes) {
    if (edits.empty()) return {};
    switch (solid.kind) {
        case SolidKind::Capsule: return clear_cells(edits, distances(CapsuleShape(solid.capsule), classes, edits));
        case SolidKind::Cylinder: return clear_cells(edits, distances(CylinderShape(solid.capsule), classes, edits));
        case SolidKind::Box: return clear_cells(edits, distances(BoxShape(solid.box), classes, edits));
    }
    throw std::invalid_argument("MATERIAL_SOLID_INVALID: kind");
}

LabelCounts MaterialGrid::clear_solid(const Solid& solid, std::uint32_t classes) {
    return clear_cells(samples_inside(solid, classes), solid, classes);
}

void MaterialGrid::set_owner(std::int64_t cell, std::uint32_t body) {
    if (!valid(cell)) throw std::invalid_argument("MATERIAL_EDIT_INVALID: cell");
    if (owner(cell) == body) return;
    begin_edit();
    if (body) {
        owners_[cell] = body;
        if (!maskPages_.empty()) maskPages_[cell >> 12].owners |= group_bit(cell);
    } else owners_.erase(cell);  // other owners in this group may still need the bit
    touch(cell);
}

std::uint32_t MaterialGrid::owner(std::int64_t cell) const {
    if (!maskPages_.empty() && (!valid(cell) || !(maskPages_[cell >> 12].owners & group_bit(cell)))) return 0;
    const auto found = owners_.find(cell);
    return found == owners_.end() ? 0u : found->second;
}

std::uint64_t MaterialGrid::removed_sub_samples() const {
    std::uint64_t total = 0;
    for (auto v : removed_by_label_) total += v;
    return total;
}

std::vector<CellBits> MaterialGrid::edited() const {
    std::vector<CellBits> out;
    out.reserve(edits_.size());
    for (const auto& [cell, bits] : edits_) out.push_back({cell, bits});
    std::sort(out.begin(), out.end(), [](const CellBits& a, const CellBits& b) { return a.cell < b.cell; });
    return out;
}

JournalSince MaterialGrid::changes_since(std::uint64_t revision) const {
    JournalSince out;
    if (revision < floor_ || revision > revision_) {
        out.overflow = true;
        return out;
    }
    for (auto it = journal_.rbegin(); it != journal_.rend() && it->first > revision; ++it) out.cells.push_back(it->second);
    std::sort(out.cells.begin(), out.cells.end());
    out.cells.erase(std::unique(out.cells.begin(), out.cells.end()), out.cells.end());
    return out;
}

std::size_t MaterialGrid::part(const std::vector<CellFace>& faces) {
    if (archiveVersion_ < VERSION) throw std::invalid_argument("MATERIAL_EDIT_INVALID: a world of an earlier format has no parted faces");
    for (const auto& face : faces)
        if (!valid(face.cell) || face.axis < 0 || face.axis > 2 ||
            index(face.cell)[face.axis] + 1 >= scene_->shape()[static_cast<std::size_t>(face.axis)])
            throw std::invalid_argument("MATERIAL_EDIT_INVALID: face");
    std::size_t count = 0;
    for (const auto& face : faces) {
        if (parted(face.cell) >> face.axis & 1u) continue;
        auto& bits = parting_[face.cell];
        count += !(bits >> face.axis & 1u);
        bits = static_cast<std::uint8_t>(bits | 1u << face.axis);
    }
    return count;
}

std::size_t MaterialGrid::sever(const std::vector<CutLink>& links) {
    if (archiveVersion_ < VERSION) throw std::invalid_argument("MATERIAL_EDIT_INVALID: a world of an earlier format has no cut links");
    std::vector<std::pair<const CutLink*, std::int64_t>> fresh;
    for (const auto& l : links) {
        if (!valid(l.cell) || l.sub < 0 || l.sub >= GRID_SAMPLES || l.axis < 0 || l.axis > 2)
            throw std::invalid_argument("MATERIAL_EDIT_INVALID: link");
        if (!(mask(l.cell) >> l.sub & 1u) || severed(l.cell, l.sub, l.axis)) continue;
        const int stride = l.axis == 0 ? 16 : l.axis == 1 ? 4 : 1;
        auto other = l.cell;
        int sub = l.sub + stride;
        if (OUTER_LINKS[static_cast<std::size_t>(l.axis)] >> l.sub & 1u) {
            auto next = index(l.cell);
            if (++next[static_cast<std::size_t>(l.axis)] >= scene_->shape()[static_cast<std::size_t>(l.axis)]) continue;
            other = cell_of(next[0], next[1], next[2]);
            sub = l.sub - 3 * stride;
        }
        if (mask(other) >> sub & 1u) fresh.emplace_back(&l, other);
    }
    if (fresh.empty()) return 0;
    begin_edit();
    std::set<std::int64_t> cells;
    std::size_t count = 0;
    for (const auto& [l, other] : fresh) {
        auto& cut = cuts_[l->cell];
        if (!cut.where.emplace(GRID_SAMPLES * l->axis + l->sub, std::make_pair(l->at, l->normal)).second) continue;
        ++count;
        cut_order_.push_back(*l);
        cut.links[static_cast<std::size_t>(l->axis)] |= std::uint64_t(1) << l->sub;
        cells.insert({l->cell, other});
    }
    for (auto cell : cells) touch(cell);
    return count;
}

bool MaterialGrid::mend(const std::map<std::int64_t, std::uint64_t>& bits, const std::function<bool(std::int64_t)>& holds,
                        const std::function<double(std::int64_t, int, std::int64_t, int)>& apart) {
    double nearest = std::numeric_limits<double>::infinity();
    struct { std::int64_t cell = -1, other = -1; int axis = 0, sub = 0; } one;
    for (const auto& [cell, mine] : bits) for (int sub = 0; sub < GRID_SAMPLES; ++sub) {
        if (!(mine >> sub & 1u)) continue;
        for (int axis = 0; axis < 3; ++axis) for (int sign : {1, -1}) {
            std::int64_t other;
            int there;
            if (!next(cell, sub, axis, sign, &other, &there) || owner(other) || !(mask(other) >> there & 1u) || !holds(other)) continue;
            if (const auto it = bits.find(other); it != bits.end() && it->second >> there & 1u) continue;
            const auto low = sign > 0 ? cell : other;
            const int from = sign > 0 ? sub : there;
            if (!(cut(low)[static_cast<std::size_t>(axis)] >> from & 1u)) continue;
            const double gap = apart(cell, sub, other, there);
            const bool level = std::fabs(gap - nearest) <= 1e-6;
            if (one.cell >= 0 && !(level ? one.cell != one.other && cell == other : gap < nearest)) continue;
            one = {low, sign > 0 ? other : cell, axis, from};
            if (!level) nearest = gap;
        }
    }
    if (one.cell < 0) return false;
    begin_edit();
    auto& cut = cuts_.at(one.cell);
    cut.links[static_cast<std::size_t>(one.axis)] &= ~(std::uint64_t(1) << one.sub);
    cut.where.erase(GRID_SAMPLES * one.axis + one.sub);
    if (cut.where.empty()) cuts_.erase(one.cell);
    cut_order_.erase(std::find_if(cut_order_.begin(), cut_order_.end(), [&](const CutLink& l) {
        return l.cell == one.cell && l.axis == one.axis && l.sub == one.sub;
    }));
    mended_ = true;
    touch(one.cell);
    if (one.other != one.cell) touch(one.other);
    return true;
}

int MaterialGrid::cut_faces(std::int64_t cell, int sub, std::array<Face, 6>& out) const {
    int count = 0;
    if (cuts_.empty()) return 0;
    for (int axis = 0; axis < 3; ++axis) for (int side = 0; side < 2; ++side) {
        auto low = cell;
        int from = sub;
        if (!side && !next(cell, sub, axis, -1, &low, &from)) continue;
        const auto it = cuts_.find(low);
        if (it == cuts_.end() || !(it->second.links[static_cast<std::size_t>(axis)] >> from & 1u)) continue;
        const auto& [at, n] = it->second.where.at(GRID_SAMPLES * axis + from);
        out[static_cast<std::size_t>(count++)] = {2 * axis + side, unit(Vec3{double(n[0]), double(n[1]), double(n[2])}) * (side ? -1. : 1.),
                                                  crossing(low, from, axis, at)};
    }
    return count;
}

Vec3 MaterialGrid::crossing(std::int64_t cell, int sub, int axis, std::uint8_t at) const {
    const auto& af = scene_->affine();
    const Vec3 link = Vec3{af[axis], af[4 + axis], af[8 + axis]} * (1. / GRID_N);
    return sample_centre(cell, sub) + link * (at / 255.);
}

void MaterialGrid::lay(std::uint32_t body, std::vector<std::int64_t> cells) {
    if (cells.empty()) beds_.erase(body);
    else beds_[body] = std::move(cells);
}

void MaterialGrid::before_hands(World&, double) {
    if (parting_.empty()) return;
    std::vector<std::int64_t> cells;
    for (const auto& [cell, axes] : parting_) {
        parted_[cell] = static_cast<std::uint8_t>(parted_[cell] | axes);
        cells.push_back(cell);
        for (int axis = 0; axis < 3; ++axis)
            if (axes >> axis & 1u) {
                auto at = index(cell);
                ++at[axis];
                cells.push_back(cell_of(at[0], at[1], at[2]));
            }
    }
    parting_.clear();
    begin_edit();
    std::sort(cells.begin(), cells.end());
    cells.erase(std::unique(cells.begin(), cells.end()), cells.end());
    for (auto cell : cells) touch(cell);
}

// --- archive ---

void MaterialGrid::save(Writer& w) const {
    const auto edits = edited();
    w.u64(edits.size());
    for (const auto& e : edits) {
        w.i64(e.cell);
        w.u64(e.bits);
    }
    w.u64(emptied_.size());
    for (auto cell : emptied_) w.i64(cell);
    std::uint64_t labels = 0;
    for (auto v : removed_by_label_) labels += v != 0;
    w.u64(labels);
    for (std::size_t l = 0; l < removed_by_label_.size(); ++l)
        if (removed_by_label_[l]) {
            w.u32(static_cast<std::uint32_t>(l));
            w.u64(removed_by_label_[l]);
        }
    std::vector<std::pair<std::int64_t, std::uint32_t>> owners(owners_.begin(), owners_.end());
    std::sort(owners.begin(), owners.end());
    w.u64(owners.size());
    for (const auto& [cell, body] : owners) {
        w.i64(cell);
        w.u32(body);
    }
    if (archiveVersion_ < 2) return;
    w.u64(fronts_.size());
    for (const auto& [cell, bytes] : fronts_) {
        w.i64(cell);
        w.raw(bytes.data(), bytes.size());
    }
    if (archiveVersion_ < 3) return;
    w.u64(gaps_.size());
    for (const auto& [key, gap] : gaps_) {
        w.i64(key);
        w.u32(gap.first);
        w.raw(gap.second.data(), gap.second.size());
    }
    if (version() < PARTED_VERSION) return;
    for (const auto* faces : {&parted_, &parting_}) {
        w.u64(faces->size());
        for (const auto& [cell, axes] : *faces) {
            w.i64(cell);
            w.u8(axes);
        }
    }
    w.u64(beds_.size());
    for (const auto& [body, cells] : beds_) {
        w.u32(body);
        w.u64(cells.size());
        for (auto cell : cells) w.i64(cell);
    }
    if (version() < CUT_VERSION) return;
    w.u64(cuts_.size());
    for (const auto& [cell, cut] : cuts_) {
        w.i64(cell);
        for (auto v : cut.links) w.u64(v);
        for (const auto& [key, where] : cut.where) {   // in the order of the set bits
            w.u8(where.first);
            w.raw(where.second.data(), 3);
        }
    }
}

void MaterialGrid::load(Reader& r, std::uint32_t version) {
    if (version < 1 || version > CUT_VERSION) invalid("version");
    std::unordered_map<std::int64_t, std::uint64_t> edits;
    const auto n_edits = r.count(16);
    std::int64_t previous = -1;
    for (std::uint64_t i = 0; i < n_edits; ++i) {
        const auto cell = r.i64();
        const auto bits = r.u64();
        if (!valid(cell) || cell <= previous) invalid("edited cells");
        const auto rest = rest_mask(cell);
        if ((bits & ~rest) || bits == rest) invalid("edited mask");
        edits[cell] = bits;
        previous = cell;
    }
    std::vector<std::int64_t> emptied(r.count(8));
    std::unordered_map<std::int64_t, std::uint32_t> emptied_at;
    for (std::size_t i = 0; i < emptied.size(); ++i) {
        emptied[i] = r.i64();
        const auto cell = emptied[i];
        if (!valid(cell) || !emptied_at.emplace(cell, static_cast<std::uint32_t>(i)).second) invalid("emptied cells");
        const auto found = edits.find(cell);
        if ((found != edits.end() ? found->second : rest_mask(cell)) != 0) invalid("emptied cell with material");
    }
    for (const auto& [cell, bits] : edits)
        if (!bits && !emptied_at.count(cell)) invalid("empty cell missing from the emptied list");
    std::vector<std::uint64_t> by_label(removed_by_label_.size(), 0);
    const auto n_labels = r.count(12);
    std::int64_t last_label = -1;
    for (std::uint64_t i = 0; i < n_labels; ++i) {
        const auto l = r.u32();
        const auto v = r.u64();
        if (l >= by_label.size() || static_cast<std::int64_t>(l) <= last_label || !v) invalid("removed by label");
        by_label[l] = v;
        last_label = l;
    }
    std::unordered_map<std::int64_t, std::uint32_t> owners;
    const auto n_owners = r.count(12);
    previous = -1;
    for (std::uint64_t i = 0; i < n_owners; ++i) {
        const auto cell = r.i64();
        const auto body = r.u32();
        if (!valid(cell) || cell <= previous || !body) invalid("owners");
        owners[cell] = body;
        previous = cell;
    }
    std::map<std::int64_t, Uncut> fronts;
    const auto n_fronts = version >= 2 ? r.count(8 + GRID_SAMPLES) : 0;
    previous = -1;
    for (std::uint64_t i = 0; i < n_fronts; ++i) {
        const auto cell = r.i64();
        if (!valid(cell) || cell <= previous || !label(cell)) invalid("front cells");
        previous = cell;
        auto& bytes = fronts[cell];
        r.raw(bytes.data(), bytes.size());
        const auto rest = rest_mask(cell), kept = edits.count(cell) ? edits.at(cell) : rest;
        for (int s = 0; s < GRID_SAMPLES; ++s)
            if (bytes[s] < -127 || ((rest >> s & 1u) && ((bytes[s] > 0) != bool(kept >> s & 1u))))
                invalid("front value");
    }
    decltype(gaps_) gaps;
    const auto n_gaps = version >= 3 ? r.count(12 + GRID_SAMPLES) : 0;
    for (std::uint64_t i = 0; i < n_gaps; ++i) {
        const auto key = r.i64();
        const auto donor = r.u32();
        if (key >= 0 || key < INT32_MIN || (i && key <= previous) || !donor ||
            donor >= class_of_label_.size() || class_of_label_[donor] < 0 || label((-1-key) % cells_) == donor)
            invalid("gap key");
        previous = key;
        auto& gap = gaps[key];
        gap.first = static_cast<std::uint16_t>(donor);
        r.raw(gap.second.data(), gap.second.size());
        for (auto v : gap.second) if (v < -127) invalid("gap value");
    }
    std::map<std::int64_t, std::uint8_t> parted, parting;
    if (version >= PARTED_VERSION)
        for (auto* faces : {&parted, &parting})
            for (auto n = r.count(9); n; --n) {
                const auto cell = r.i64();
                const auto axes = r.u8();
                if (!valid(cell) || (!faces->empty() && cell <= faces->rbegin()->first) || !axes || axes > 7) invalid("parted faces");
                faces->emplace_hint(faces->end(), cell, axes);
            }
    std::map<std::uint32_t, std::vector<std::int64_t>> beds;
    if (version >= PARTED_VERSION)
        for (auto n = r.count(20); n; --n) {
            const auto body = r.u32();
            if (!body || (!beds.empty() && body <= beds.rbegin()->first)) invalid("bed");
            auto& cells = beds[body];
            for (auto m = r.count(8); m; --m) {
                const auto cell = r.i64();
                if (!valid(cell) || (!cells.empty() && cell <= cells.back())) invalid("bed");
                cells.push_back(cell);
            }
            if (cells.empty()) invalid("bed");
        }
    if (version == PARTED_VERSION && parted.empty() && parting.empty() && beds.empty()) invalid("parted faces");
    std::map<std::int64_t, CellCut> cuts;
    if (version == CUT_VERSION) {
        for (auto n = r.count(36); n; --n) {
            const auto cell = r.i64();
            CellCut cut;
            for (auto& v : cut.links) v = r.u64();
            if (!valid(cell) || (!cuts.empty() && cell <= cuts.rbegin()->first) ||
                !(cut.links[0] | cut.links[1] | cut.links[2])) invalid("cut links");
            for (int key = 0; key < 3 * GRID_SAMPLES; ++key)
                if (cut.links[static_cast<std::size_t>(key / GRID_SAMPLES)] >> key % GRID_SAMPLES & 1u) {
                    auto& where = cut.where[key];
                    where.first = r.u8();
                    r.raw(where.second.data(), 3);
                }
            cuts.emplace_hint(cuts.end(), cell, std::move(cut));
        }
        if (cuts.empty()) invalid("cut links");
    }
    cuts_ = std::move(cuts);
    cut_order_.clear();
    for (const auto& [cell, cut] : cuts_) for (const auto& [key, where] : cut.where)
        cut_order_.push_back({cell, key % GRID_SAMPLES, key / GRID_SAMPLES, where.first, where.second});
    archiveVersion_ = std::min(version, VERSION);
    parted_ = std::move(parted);
    parting_ = std::move(parting);
    beds_ = std::move(beds);
    gaps_ = std::move(gaps);
    fronts_ = std::move(fronts);
    edits_ = std::move(edits);
    emptied_ = std::move(emptied);
    emptied_at_ = std::move(emptied_at);
    removed_by_label_ = std::move(by_label);
    owners_ = std::move(owners);
    index_changes();
}

void MaterialGrid::reset_derived() {
    front_dirty_.clear();
    published_ = false;
    published_revision_ = 0;
    published_emptied_ = 0;
    site_.clear();
    in_band_.clear();
    band_.clear();
    loose_gaps_.clear();
}

void MaterialGrid::restored(World&) {
    // Every reader's revision is now stale: the next change set of any earlier revision overflows.
    ++revision_;
    floor_ = revision_;
    journal_.clear();
    reset_derived();
}

// --- wall and publication ---

void MaterialGrid::band_add_site(std::int64_t cell, std::vector<std::int64_t>* added) {
    site_[static_cast<std::size_t>(cell)] = 1;
    const auto ijk = index(cell);
    for (const auto& d : stencil_) {
        const std::int64_t i = ijk[0] + d[0], j = ijk[1] + d[1], k = ijk[2] + d[2];
        if (i < 0 || j < 0 || k < 0 || i >= ni_ || j >= nj_ || k >= nk_) continue;
        const auto near = cell_of(i, j, k);
        if (!label(near) || in_band_[static_cast<std::size_t>(near)]) continue;
        in_band_[static_cast<std::size_t>(near)] = 1;
        added->push_back(near);
    }
}

std::vector<std::int64_t> MaterialGrid::band() const {
    std::vector<std::int64_t> sites;
    sites.reserve(edits_.size() + emptied_.size());
    for (const auto& entry : edits_) sites.push_back(entry.first);
    sites.insert(sites.end(), emptied_.begin(), emptied_.end());
    for (const auto& [cell, body] : owners_)
        if (body >= LOOSE_BODY) sites.push_back(cell);
    std::sort(sites.begin(), sites.end());
    sites.erase(std::unique(sites.begin(), sites.end()), sites.end());
    std::vector<std::int64_t> out;
    out.reserve(sites.size() * stencil_.size() / 4 + 16);
    for (auto cell : sites) {
        const auto ijk = index(cell);
        for (const auto& d : stencil_) {
            const std::int64_t i = ijk[0] + d[0], j = ijk[1] + d[1], k = ijk[2] + d[2];
            if (i < 0 || j < 0 || k < 0 || i >= ni_ || j >= nj_ || k >= nk_) continue;
            const auto near = cell_of(i, j, k);
            if (label(near)) out.push_back(near);
        }
    }
    std::sort(out.begin(), out.end());
    out.erase(std::unique(out.begin(), out.end()), out.end());
    return out;
}

std::vector<std::int64_t> MaterialGrid::wall_keys() const {
    auto keys = band();
    for (const auto* gaps : {&loose_gaps_, &gaps_})
        for (const auto& entry : *gaps) keys.push_back(entry.first);
    std::rotate(keys.begin(), keys.end() - gaps_.size() - loose_gaps_.size(), keys.end());
    return keys;
}

void MaterialGrid::wall_rows(const std::int64_t* cells, std::size_t count, std::uint32_t* out) const {
    for (std::size_t row = 0; row < count; ++row) {
        const auto cell = cells[row];
        std::uint32_t* w = out + row * WALL_WIDTH;
        if (cell < 0) {
            const auto held = gaps_.find(cell);
            const auto& gap = held != gaps_.end() ? held->second : loose_gaps_.at(cell);
            w[0] = gap.first | WALL_FULL | WALL_NO_PIA;
            w[1] = w[2] = 0;
            std::fill(w + 3, w + 19, WALL_NULL_WORD);
            pack_samples(w + 19, gap.second.data());
            continue;
        }
        if (!valid(cell)) throw std::invalid_argument("MATERIAL_QUERY_INVALID: cell");
        const bool gone = loose(cell);
        const auto m = gone ? 0 : mask(cell);
        w[0] = label(cell);
        if (m == GRID_FULL) {
            w[0] |= WALL_FULL;
            w[1] = w[2] = 0;
        } else {
            w[1] = static_cast<std::uint32_t>(m);
            w[2] = static_cast<std::uint32_t>(m >> 32);
        }
        const auto at = pia_index(cell);
        if (at != rest_.size()) {
            const std::int8_t* v = material_->piaValues.data() + at * GRID_SAMPLES;
            pack_samples(w + 3, v);
        } else {
            w[0] |= WALL_NO_PIA;
            std::fill(w + 3, w + 19, WALL_NULL_WORD);
        }
        const auto front = fronts_.find(cell);
        if (front == fronts_.end()) {
            w[0] |= WALL_NO_UNCUT;
            std::fill(w + 19, w + 35, WALL_NULL_WORD);
        } else {
            auto uncut = front->second;
            if (gone)
                for (auto& v : uncut)
                    if (v > 0) v = -127;
            pack_samples(w + 19, uncut.data());
        }
    }
}

// The registered surface of a tissue lies off its cells. Over a free body it left with the body: around ``cells``, each
// sample outside the tissue whose nearest retained cell of it, within REACH mm, is a body's is opened, as a cut opens it
// (``gap_cells``). ``changed``: the keys of the rows that changed.
void MaterialGrid::open_over_bodies(const std::vector<std::int64_t>& cells, std::vector<std::int64_t>& changed) {
    if (cells.empty()) return;
    constexpr double REACH = 4.;
    constexpr int SLOTS = 32;   // from here on clear of the archived ones
    const auto& sp = scene_->spacing();
    const double wide = REACH + 2. * cell_reach_;
    const auto layers = std::int64_t(std::ceil(wide / std::min({sp.x, sp.y, sp.z}) + .5));
    struct Offset { std::int64_t i, j, k; double mm; std::int64_t step; };
    // From a point ``at`` of a cell (voxels from its centre) to the box of the cell ``o`` away, in mm.
    const auto away = [&](const Offset& o, const Vec3& at) {
        return norm(Vec3{std::max(0., std::abs(double(o.i) - at.x) - .5) * sp.x, std::max(0., std::abs(double(o.j) - at.y) - .5) * sp.y,
                         std::max(0., std::abs(double(o.k) - at.z) - .5) * sp.z});
    };
    std::vector<Offset> offsets;   // nearest first: the first 27 are the cell and those beside it
    for (auto i = -layers; i <= layers; ++i)
        for (auto j = -layers; j <= layers; ++j)
            for (auto k = -layers; k <= layers; ++k) {
                Offset o{i, j, k, 0., 0};
                o.mm = away(o, {});
                if (o.mm <= wide + 2. * cell_reach_) offsets.push_back(o);
            }
    std::stable_sort(offsets.begin(), offsets.end(), [](const Offset& a, const Offset& b) { return a.mm < b.mm; });
    // One tissue is one drawn surface: scalp or brain with its tumour, bone, dura. A vessel opens none.
    std::vector<int> drawn;
    for (const auto& name : classes_) drawn.push_back(name == "soft_tissue" || name == "tumor" ? 0 : name == "bone" ? 1 : name == "membrane" ? 2 : -1);
    const auto tissue = [&](std::int64_t cell) { const int c = material_class(cell); return c < 0 ? -1 : drawn[static_cast<std::size_t>(c)]; };
    for (int t = 0; t < 3; ++t) {
        // The kind of every cell of a box that no step below leaves. Outside the grid and in a cut there is nothing to open.
        std::array<std::int64_t, 3> lo{ni_, nj_, nk_}, hi{-1, -1, -1};
        std::vector<std::int64_t> around;
        for (auto cell : cells) {
            if (tissue(cell) != t) continue;
            around.push_back(cell);
            const auto p = index(cell);
            for (std::size_t a = 0; a < 3; ++a) lo[a] = std::min(lo[a], p[a] - 2 * layers), hi[a] = std::max(hi[a], p[a] + 2 * layers);
        }
        if (around.empty()) continue;
        enum : std::uint8_t { TISSUE = 1, BODY = 2, SEEN = 4 };
        const auto nk = hi[2] - lo[2] + 1, plane = nk * (hi[1] - lo[1] + 1);
        std::vector<std::uint8_t> kinds;
        kinds.reserve(static_cast<std::size_t>(plane * (hi[0] - lo[0] + 1)));
        for (auto i = lo[0]; i <= hi[0]; ++i)
            for (auto j = lo[1]; j <= hi[1]; ++j)
                for (auto k = lo[2]; k <= hi[2]; ++k) {
                    const bool in = i >= 0 && j >= 0 && k >= 0 && i < ni_ && j < nj_ && k < nk_;
                    const auto cell = in ? cell_of(i, j, k) : 0;
                    kinds.push_back(!in ? SEEN : tissue(cell) != t ? 0 : loose(cell) ? TISSUE | BODY : mask(cell) ? TISSUE : SEEN);
                }
        for (auto& o : offsets) o.step = o.i * plane + o.j * nk + o.k;
        for (auto& at : around) {
            const auto p = index(at);
            at = (p[0] - lo[0]) * plane + (p[1] - lo[1]) * nk + p[2] - lo[2];
        }
        std::vector<std::pair<Offset, bool>> near;
        // Outward from the bodies, layer by layer. True: a body is within reach of the place.
        const auto open = [&](std::int64_t at) {
            near.clear();
            double body = INFINITY, other = INFINITY;
            std::int64_t nearest = 0;
            for (const auto& o : offsets) {
                if (o.mm > std::min(wide, body + 2. * cell_reach_)) break;
                const auto kind = kinds[static_cast<std::size_t>(at + o.step)];
                if (!(kind & TISSUE)) continue;
                const bool free = kind & BODY;
                if (free && body == INFINITY) nearest = at + o.step;
                (free ? body : other) = std::min(free ? body : other, o.mm);
                near.push_back({o, free});
            }
            if (body == INFINITY) return false;
            if (other + 2. * cell_reach_ < body) return true;
            Uncut opened;
            const bool whole = other > body + 2. * cell_reach_ && body + cell_reach_ <= REACH;
            opened.fill(whole ? -127 : 127);
            if (!whole)
                for (std::size_t s = 0; s < GRID_SAMPLES; ++s) {
                    double best[2] = {INFINITY, INFINITY};
                    for (const auto& [o, free] : near) {
                        if (o.mm > std::min(best[0], best[1]) + cell_reach_) break;   // no nearer one follows
                        best[free] = std::min(best[free], away(o, offsets_[s]));
                    }
                    if (best[1] < best[0] && best[1] <= REACH) opened[s] = -127;
                }
            const auto cell = [&](std::int64_t q) { return cell_of(q / plane + lo[0], q % plane / nk + lo[1], q % nk + lo[2]); };
            const auto key = -1 - cell(at) - (SLOTS + t) * cells_;
            const auto held = loose_gaps_.find(key);
            if (held != loose_gaps_.end())
                for (std::size_t s = 0; s < opened.size(); ++s) opened[s] = std::min(opened[s], held->second.second[s]);
            if (held == loose_gaps_.end() ? std::count(opened.begin(), opened.end(), 127) == GRID_SAMPLES : opened == held->second.second) return true;
            loose_gaps_[key] = {label(cell(nearest)), opened};
            changed.push_back(key);
            return true;
        };
        for (std::int64_t layer = 0; layer < layers && !around.empty(); ++layer) {
            std::vector<std::int64_t> next;
            for (auto at : around)
                for (std::size_t n = 1; n < 27; ++n) {
                    const auto beside = at + offsets[n].step;
                    if (kinds[static_cast<std::size_t>(beside)]) continue;
                    kinds[static_cast<std::size_t>(beside)] = SEEN;
                    if (open(beside)) next.push_back(beside);
                }
            around = std::move(next);
        }
    }
}

// Every free body's cells (``changed`` null), or those of the changed cells that joined or left one.
void MaterialGrid::publish_body_cells(Publication& out, std::uint64_t revision, const std::vector<std::int64_t>* changed) {
    if (owners_.empty() && published_loose_.empty()) return;
    std::vector<std::int64_t> keys, gone;
    if (changed) {
        for (auto cell : *changed)
            if (loose(cell)) keys.push_back(cell);
            else if (published_loose_.count(cell)) gone.push_back(cell);
    } else
        for (const auto& [cell, body] : owners_)
            if (body >= LOOSE_BODY) keys.push_back(cell);
    std::sort(keys.begin(), keys.end());
    std::vector<std::uint32_t> rows;
    rows.reserve(3 * keys.size());
    for (auto cell : keys) {
        const auto m = mask(cell);
        rows.insert(rows.end(), {owner(cell), static_cast<std::uint32_t>(m), static_cast<std::uint32_t>(m >> 32)});
    }
    if (changed) {
        out.upsert(FIELD_BODY_CELLS, RowType::U32, 3, keys.data(), rows.data(), keys.size(), revision);
        out.erase(FIELD_BODY_CELLS, RowType::U32, 3, gone.data(), gone.size(), revision);
        for (auto cell : gone) published_loose_.erase(cell);
    } else if (!keys.empty() || !published_loose_.empty()) {
        out.replace(FIELD_BODY_CELLS, RowType::U32, 3, keys.data(), rows.data(), keys.size(), revision);
        published_loose_.clear();
    }
    published_loose_.insert(keys.begin(), keys.end());
}

void MaterialGrid::publish_cuts(Publication& out, std::uint64_t revision, std::size_t from) {
    if (!from && cut_order_.empty() && !published_cuts_) return;
    std::vector<std::int64_t> keys;
    std::vector<std::uint32_t> rows;
    for (std::size_t i = from; i < cut_order_.size(); ++i) {
        const auto& l = cut_order_[i];
        keys.push_back(static_cast<std::int64_t>(i));
        const auto byte = [&](std::size_t a) { return static_cast<std::uint32_t>(static_cast<std::uint8_t>(l.normal[a])); };
        rows.insert(rows.end(), {static_cast<std::uint32_t>(l.cell), static_cast<std::uint32_t>(l.sub | l.axis << 6 | l.at << 8),
                                 byte(0) | byte(1) << 8 | byte(2) << 16});
    }
    if (from) out.upsert(FIELD_CUT_LINKS, RowType::U32, 3, keys.data(), rows.data(), keys.size(), revision);
    else out.replace(FIELD_CUT_LINKS, RowType::U32, 3, keys.data(), rows.data(), keys.size(), revision);
    published_cuts_ = cut_order_.size();
    mended_ = false;
}

void MaterialGrid::publish_full(Publication& out, std::uint64_t revision) {
    site_.assign(static_cast<std::size_t>(cells_), 0);
    in_band_.assign(static_cast<std::size_t>(cells_), 0);
    band_.clear();
    std::vector<std::int64_t> bodies;
    for (const auto& entry : edits_) band_add_site(entry.first, &band_);
    for (auto cell : emptied_)
        if (!site_[static_cast<std::size_t>(cell)]) band_add_site(cell, &band_);
    for (const auto& [cell, body] : owners_)
        if (body >= LOOSE_BODY) {
            if (!site_[static_cast<std::size_t>(cell)]) band_add_site(cell, &band_);
            bodies.push_back(cell);
        }
    std::vector<std::int64_t> opened;
    open_over_bodies(bodies, opened);
    for (const auto* gaps : {&loose_gaps_, &gaps_})
        for (const auto& entry : *gaps) band_.push_back(entry.first);
    std::sort(band_.begin(), band_.end());
    std::vector<std::uint32_t> rows(band_.size() * WALL_WIDTH);
    wall_rows(band_.data(), band_.size(), rows.data());
    out.replace(FIELD_WALL, RowType::U32, WALL_WIDTH, band_.data(), rows.data(), band_.size(), revision);

    std::vector<std::int64_t> keys(emptied_.begin(), emptied_.end());
    std::sort(keys.begin(), keys.end());
    std::vector<std::int32_t> order(keys.size());
    for (std::size_t i = 0; i < keys.size(); ++i) order[i] = static_cast<std::int32_t>(emptied_at_.at(keys[i]));
    out.replace(FIELD_REMOVED, RowType::I32, 1, keys.data(), order.data(), keys.size(), revision);
    publish_body_cells(out, revision, nullptr);
    publish_cuts(out, revision, 0);

    front_dirty_.clear();
    published_ = true;
    published_revision_ = revision_;
    published_emptied_ = emptied_.size();
}

void MaterialGrid::publish(World&, Publication& out, std::uint64_t revision, bool full) {
    if (full || !published_) return publish_full(out, revision);
    if (revision_ == published_revision_) return;
    const auto since = changes_since(published_revision_);
    if (since.overflow) return publish_full(out, revision);
    if (mended_) publish_cuts(out, revision, 0);
    else if (cut_order_.size() > published_cuts_) publish_cuts(out, revision, published_cuts_);

    if (emptied_.size() > published_emptied_) {
        std::vector<std::int64_t> keys(emptied_.begin() + static_cast<std::ptrdiff_t>(published_emptied_), emptied_.end());
        std::sort(keys.begin(), keys.end());
        std::vector<std::int32_t> order(keys.size());
        for (std::size_t i = 0; i < keys.size(); ++i) order[i] = static_cast<std::int32_t>(emptied_at_.at(keys[i]));
        out.upsert(FIELD_REMOVED, RowType::I32, 1, keys.data(), order.data(), keys.size(), revision);
    }

    std::vector<std::int64_t> joined, added;
    for (auto cell : since.cells)
        if (!loose(cell) && published_loose_.count(cell) && mask(cell)) {
            // A body gave material back: what was open over it closes again.
            loose_gaps_.clear();
            return publish_full(out, revision);
        } else if (loose(cell) && !published_loose_.count(cell)) joined.push_back(cell);
    open_over_bodies(joined, added);
    publish_body_cells(out, revision, &since.cells);

    // Edits only clear material, so the set of edit sites and with it the band only grow between restores; a
    // restore republishes in full.
    for (auto cell : since.cells)
        if (!site_[static_cast<std::size_t>(cell)] && edit_site(cell)) band_add_site(cell, &added);
    for (auto cell : front_dirty_)
        if (cell < 0 || in_band_[static_cast<std::size_t>(cell)]) added.push_back(cell);
    front_dirty_.clear();
    std::sort(added.begin(), added.end());
    std::vector<std::int64_t> dirty;
    dirty.reserve(since.cells.size() + added.size());
    for (auto cell : since.cells)
        if (in_band_[static_cast<std::size_t>(cell)]) dirty.push_back(cell);
    const auto middle = static_cast<std::ptrdiff_t>(dirty.size());
    dirty.insert(dirty.end(), added.begin(), added.end());
    std::inplace_merge(dirty.begin(), dirty.begin() + middle, dirty.end());
    dirty.erase(std::unique(dirty.begin(), dirty.end()), dirty.end());
    if (!dirty.empty()) {
        std::vector<std::uint32_t> rows(dirty.size() * WALL_WIDTH);
        wall_rows(dirty.data(), dirty.size(), rows.data());
        out.upsert(FIELD_WALL, RowType::U32, WALL_WIDTH, dirty.data(), rows.data(), dirty.size(), revision);
    }
    published_revision_ = revision_;
    published_emptied_ = emptied_.size();
}

}  // namespace resectionlab::physics
