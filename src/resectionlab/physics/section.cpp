#include "scene.hpp"
#include "hex8.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <string>

namespace resectionlab::physics {

// A least-squares plane in physical coordinates over a two-cell neighbourhood on the same label.
// Neither the number of layers here nor the covariance sets the physical thickness. A declared
// region ends at its label boundary. No extension through holes, adjacent roofs or pial cells.
void Scene::fit_sections() {
    for (const auto& entry : label_table_) {
        if (!entry.section) continue;
        const auto& input = *entry.section;
        if (input.revision != 1 || input.midSurface != "local-label-midplane-v1" ||
            input.evidence != "ASSUMED" || input.source.empty() ||
            !(input.thicknessMm > 0.) || !std::isfinite(input.thicknessMm) || !material_)
            throw std::invalid_argument("PHYSICS_SCENE_INVALID: section declaration");
        if (soft_) for (const auto& r : soft_->regions)
            if (std::binary_search(r.labels.begin(), r.labels.end(), entry.label) &&
                (r.cellsPerElement != 1 || r.ogden() || !r.prony.empty() || r.viscositySeconds != 0.))
                throw std::invalid_argument("PHYSICS_SCENE_INVALID: section requires single-cell elastic elements");
        const auto& a = affine_;
        const Vec3 axis[] = {{a[0],a[4],a[8]}, {a[1],a[5],a[9]}, {a[2],a[6],a[10]}};
        const auto nj = shape_[1], nk = shape_[2];
        for (std::int64_t cell=0; cell < static_cast<std::int64_t>(labels_.size()); ++cell) {
            if (labels_[cell] != entry.label) continue;
            if (std::binary_search(material_->piaCells.begin(), material_->piaCells.end(), cell) ||
                std::binary_search(material_->startCells.begin(), material_->startCells.end(), cell))
                throw std::invalid_argument("PHYSICS_SCENE_INVALID: overlapping section and prior material clip");
            const auto i = cell/(nj*nk), j = cell/nk%nj, k = cell%nk;
            hex8::M3 cov{};
            double sum[3] = {}, n = 0.;
            for (int x=-2; x<=2; ++x) for (int y=-2; y<=2; ++y) for (int z=-2; z<=2; ++z) {
                if (i+x<0 || j+y<0 || k+z<0 || i+x>=shape_[0] || j+y>=nj || k+z>=nk ||
                    labels_[((i+x)*nj+j+y)*nk+k+z] != entry.label) continue;
                const auto p = x*axis[0]+y*axis[1]+z*axis[2];
                const double q[3] = {p.x,p.y,p.z};
                ++n;
                for (int u=0; u<3; ++u) {
                    sum[u] += q[u];
                    for (int v=0; v<3; ++v) cov[3*u+v] += q[u]*q[v];
                }
            }
            for (int u=0; u<3; ++u) for (int v=0; v<3; ++v) cov[3*u+v] -= sum[u]*sum[v]/n;
            hex8::M3 vectors{};
            double values[3];
            hex8::sym_eigen(cov, values, &vectors);
            Section s;
            s.normal = {vectors[0],vectors[3],vectors[6]};
            for (int u=0; u<3; ++u) {
                s.slope[u] = dot(axis[u], s.normal);
                if (std::abs(s.slope[u]) > std::abs(s.slope[s.axis])) s.axis = u;
            }
            const double scale = s.slope[s.axis];
            for (double& v : s.slope) v /= scale;
            const double distance = dot(s.normal,Vec3{sum[0],sum[1],sum[2]})/n;
            s.point = to_ras({double(i),double(j),double(k)}) + distance*s.normal;
            s.offset = distance/scale;
            s.half = .5*input.thicknessMm/std::abs(scale);
            s.fill_bits();
            sections_.emplace(cell, s);
        }
        // The tissue it is continuous with: the labels of its soft region.
        std::vector<std::uint16_t> joined{entry.label};
        if (soft_) for (const auto& r : soft_->regions)
            if (std::find(r.labels.begin(), r.labels.end(), entry.label) != r.labels.end()) joined.assign(r.labels.begin(), r.labels.end());
        join_sections(entry.label, joined);
        for (auto& [cell, s] : sections_) s.shift = s.middle[0]*axis[0] + s.middle[1]*axis[1] + s.middle[2]*axis[2];
    }
}

// Each cell has its own plane, so beside a step of the label or beside a neighbour that is not a section (the roof of a
// sinus) two cells that share a face may keep no material that meets there. Such a piece fell off the sheet at the start.
// For each piece that is parted and yet joined in the label, move the one plane that needs to move least, along the
// axis it was fitted on, until material meets across a shared face. Its thickness and normal stay. A move that parts
// another piece is not taken.
void Scene::join_sections(std::uint16_t label, const std::vector<std::uint16_t>& labels) {
    auto& fit = section_fits_[label];
    const auto& m = affine_;
    const double voxel = std::abs(dot(Vec3{m[0],m[4],m[8]}, cross(Vec3{m[1],m[5],m[9]}, Vec3{m[2],m[6],m[10]})));
    std::vector<std::int64_t> cells;
    for (std::int64_t c=0; c < static_cast<std::int64_t>(labels_.size()); ++c)
        if (std::find(labels.begin(), labels.end(), labels_[c]) != labels.end()) cells.push_back(c);
    const std::int64_t stride[] = {shape_[1]*shape_[2], shape_[2], 1};
    const int step[] = {16,4,1};
    const auto index = [&](std::int64_t c) -> std::int64_t {
        const auto it = std::lower_bound(cells.begin(), cells.end(), c);
        return it != cells.end() && *it == c ? it-cells.begin() : -1;
    };
    struct Face { std::int32_t a, b; int axis; };
    std::vector<Face> faces;
    for (std::size_t i=0; i<cells.size(); ++i) {
        const std::int64_t at[] = {cells[i]/stride[0], cells[i]/stride[1]%shape_[1], cells[i]%shape_[2]};
        for (int a=0; a<3; ++a) if (at[a]+1 < shape_[a])
            if (const auto j = index(cells[i]+stride[a]); j >= 0) faces.push_back({std::int32_t(i),std::int32_t(j),a});
    }
    const auto bits = [&](std::int32_t i) { const auto* s = section(cells[i]); return s ? s->bits : ~std::uint64_t(0); };
    const auto meet = [&](std::uint64_t low, std::uint64_t high, int a) {
        for (int sub=0; sub<64; ++sub) if (sub/step[a]%4 == 3 && low>>sub&1 && high>>(sub-3*step[a])&1) return true;
        return false;
    };
    std::vector<std::int32_t> parent(cells.size());
    const auto root = [&](std::int32_t i) { while (parent[i] != i) i = parent[i] = parent[parent[i]]; return i; };
    const auto unite = [&](std::int32_t i, std::int32_t j) { i = root(i); j = root(j); if (i != j) parent[std::max(i,j)] = std::min(i,j); };
    const auto pieces = [&](bool material) {
        for (std::size_t i=0; i<parent.size(); ++i) parent[i] = std::int32_t(i);
        for (const auto& f : faces) if (!material || meet(bits(f.a),bits(f.b),f.axis)) unite(f.a,f.b);
        std::vector<std::int32_t> out(cells.size());
        for (std::size_t i=0; i<out.size(); ++i) out[i] = bits(std::int32_t(i)) ? root(std::int32_t(i)) : -1;
        return out;
    };
    const auto whole = pieces(false);
    auto part = pieces(true);
    // Pieces more than one for each piece of the label.
    const auto surplus = [&](const std::vector<std::int32_t>& p) {
        std::int64_t n = 0;
        std::vector<std::uint8_t> seen(cells.size());
        for (std::size_t i=0; i<p.size(); ++i) if (p[i] == std::int32_t(i)) { if (seen[whole[i]]) ++n; seen[whole[i]] = 1; }
        return n;
    };
    auto left = surplus(part);
    fit.parted = left;
    for (const auto c : cells) if (const auto* s = labels_[c] == label ? section(c) : nullptr; s && s->bits) {
        ++fit.planes;
        fit.volumeMm3 += s->count(s->bits)/64.*voxel;
    }
    std::map<std::int32_t, double> first;   // the fitted offset of each plane moved
    while (left) {
        struct Move { double by; std::int32_t cell; };
        std::vector<Move> moves;
        for (const auto& f : faces) {
            if (part[f.a] < 0 || part[f.b] < 0 || part[f.a] == part[f.b]) continue;
            for (int side : {0,1}) {
                const auto mine = side ? f.b : f.a, other = side ? f.a : f.b;
                const auto* s = section(cells[mine]);
                if (!s) continue;
                double best = std::numeric_limits<double>::infinity();
                for (int sub=0; sub<64; ++sub) {
                    if (sub/step[f.axis]%4 != (side ? 0 : 3)) continue;
                    const int across = side ? sub+3*step[f.axis] : sub-3*step[f.axis];
                    if (!(bits(other)>>across & 1)) continue;
                    const double q[] = {(sub/16-1.5)*.25, ((sub/4)%4-1.5)*.25, (sub%4-1.5)*.25};
                    const double d = s->offset - (s->slope[0]*q[0]+s->slope[1]*q[1]+s->slope[2]*q[2]);
                    const double by = d > s->half ? s->half-d : d < -s->half ? -s->half-d : 0.;   // its centre comes to lie in the sheet
                    if (std::abs(by) < std::abs(best)) best = by;
                }
                if (std::isfinite(best)) moves.push_back({best,mine});
            }
        }
        std::stable_sort(moves.begin(), moves.end(), [](const Move& a, const Move& b) {
            return std::abs(a.by) < std::abs(b.by) || (std::abs(a.by) == std::abs(b.by) && a.cell < b.cell); });
        bool moved = false;
        for (const auto& m : moves) {
            auto& s = sections_.at(cells[m.cell]);
            const auto before = s;
            const auto shift = m.by*Vec3{affine_[s.axis],affine_[4+s.axis],affine_[8+s.axis]};
            s.offset += m.by;
            s.point = s.point + shift;
            s.fill_bits();
            auto next = pieces(true);
            const auto n = surplus(next);
            if (n < left) {
                if (std::abs(s.offset-first.try_emplace(m.cell, before.offset).first->second) > 1.)
                    throw std::invalid_argument("PHYSICS_SCENE_INVALID: section fit moves a plane by more than one cell to join label " + std::to_string(label));
                fit.largestShiftMm = std::max(fit.largestShiftMm, norm(shift));
                fit.movedVolumeMm3 += (s.count(s.bits)-before.count(before.bits))/64.*voxel;
                left = n; part = std::move(next); moved = true;
                break;
            }
            s = before;
        }
        if (!moved) break;
    }
    fit.moved = static_cast<std::int64_t>(first.size());
    fit.left = left;
    // Sources: v3d's dura needs 14 of 55,658 planes (.025 %) and .78 mm.
    if (fit.moved > std::max<std::int64_t>(1, fit.planes/100))
        throw std::invalid_argument("PHYSICS_SCENE_INVALID: section fit moves " + std::to_string(fit.moved) + " of " +
                                    std::to_string(fit.planes) + " planes to join label " + std::to_string(label) + ", more than 1 %");
}

}  // namespace resectionlab::physics
