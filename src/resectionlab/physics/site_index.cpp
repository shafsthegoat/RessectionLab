#include "site_index.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace resectionlab::physics {
namespace {
// The scalar ray test admits barycentric weights down to -1e-8. Broaden both the
// box and the projected triangle, including edge hits on neighbouring columns.
constexpr double pad = 1.e-5;
// Unusually large or dense inputs fall back to the scalar query instead of expanding
// an unbounded number of face references or a large batch of temporary triangles.
constexpr std::size_t maxColumns = 4'000'000, maxEntries = 2'000'000, maxPairs = 100'000;
}  // namespace

SiteIndex::SiteIndex(const float* ijk, std::size_t vertices, const std::uint32_t* faces, std::size_t count,
                     const std::int64_t* flap, std::size_t cells, int nx, int ny) : nx_(nx), ny_(ny) {
    if (nx <= 0 || ny <= 0) throw std::invalid_argument("Invalid site grid");
    if (std::size_t(nx) * ny > maxColumns) throw std::overflow_error("Site grid too large");
    keys_.assign(std::size_t(nx) * ny, -1);
    for (std::size_t i = 0; i < cells; ++i) {
        const auto x = flap[2*i], y = flap[2*i+1];
        if (x < 0 || x >= nx || y < 0 || y >= ny) throw std::invalid_argument("Invalid flap column");
        auto& key = keys_[x*ny+y];
        if (key < 0) {
            key = static_cast<int>(columns_.size());
            columns_.emplace_back();
        }
    }
    auto point = [&](std::size_t i) {
        if (i >= vertices) throw std::invalid_argument("Invalid pial vertex");
        Vec3 v{ijk[3*i], ijk[3*i+1], ijk[3*i+2]};
        if (!(std::abs(v.x) < 1e6 && std::abs(v.y) < 1e6 && std::abs(v.z) < 1e6))
            throw std::overflow_error("Pial coordinates outside index range");
        return v;
    };
    std::size_t entries = 0;
    for (std::size_t j = 0; j < count; ++j) {
        const auto a = point(faces[3*j]), b = point(faces[3*j+1]), c = point(faces[3*j+2]);
        const auto ab = b-a, ac = c-a;
        const double x0 = std::min({a.x,b.x,c.x}) - pad, x1 = std::max({a.x,b.x,c.x}) + pad;
        const double y0 = std::min({a.y,b.y,c.y}) - pad, y1 = std::max({a.y,b.y,c.y}) + pad;
        if (x1-x0 > 64 || y1-y0 > 64) throw std::overflow_error("Oversized pial face");
        const auto index = faces_.size();
        // Include both sides of every half-cell tie. Round the anchor before adding
        // the offset, as in registered_sites, even when the offset is odd.
        for (int x = std::max(0, int(std::ceil(x0-.5))); x <= std::min(nx-1, int(std::floor(x1+.5))); ++x) {
            for (int y = std::max(0, int(std::ceil(y0-.5))); y <= std::min(ny-1, int(std::floor(y1+.5))); ++y) {
                const int key = keys_[x*ny+y];
                if (key < 0) continue;
                if (++entries > maxEntries) throw std::overflow_error("Too many pial face references");
                if (index == faces_.size())
                    faces_.push_back({a, ab, ac, ab.x*ac.y - ab.y*ac.x, static_cast<std::int64_t>(j)});
                columns_[key].push_back({(a.z+b.z+c.z)/3., x0, x1, y0, y1, index});
            }
        }
    }
    for (auto& column : columns_)
        std::sort(column.begin(), column.end(), [](const Bound& a, const Bound& b) { return a.z < b.z; });
}

std::vector<SiteIndex::Pair> SiteIndex::pairs(const double* origins, std::size_t anchors,
                                             const std::int64_t* offsets, std::size_t steps,
                                             double halfWidth, bool firstOnly) const {
    if (!(halfWidth > 0 && std::isfinite(halfWidth))) throw std::invalid_argument("Invalid site depth");
    for (std::size_t i = 0; i < 2*steps; ++i)
        if (offsets[i] < -3 || offsets[i] > 3) throw std::invalid_argument("Invalid site offset");
    std::vector<Pair> result;
    for (std::size_t i = 0; i < anchors; ++i) {
        const double x = origins[3*i], y = origins[3*i+1], z = origins[3*i+2];
        if (!(x >= -4 && x <= nx_+4 && y >= -4 && y <= ny_+4)) continue;
        const int cx = int(std::nearbyint(x)), cy = int(std::nearbyint(y));
        for (std::size_t j = 0; j < steps; ++j) {
            const auto dx = offsets[2*j], dy = offsets[2*j+1];
            const auto a = cx+dx, b = cy+dy;
            if (a < 0 || a >= nx_ || b < 0 || b >= ny_) continue;
            const int key = keys_[a*ny_+b];
            if (key < 0) continue;
            const auto& column = columns_[key];
            const double u = x+dx, v = y+dy;
            auto it = std::lower_bound(column.begin(), column.end(), z-halfWidth,
                                       [](const Bound& l, double r) { return l.z < r; });
            const auto before = result.size();
            for (; it != column.end() && it->z <= z+halfWidth; ++it) {
                if (u < it->x0 || u > it->x1 || v < it->y0 || v > it->y1) continue;
                const auto& f = faces_[it->face];
                // Keep nearly parallel faces for the full RAS test. Never discard an
                // unsupported face here: it may occlude a supported one below it.
                if (std::abs(f.det) > pad) {
                    const double r = ((u-f.a.x)*f.ac.y - (v-f.a.y)*f.ac.x) / f.det;
                    const double s = ((v-f.a.y)*f.ab.x - (u-f.a.x)*f.ab.y) / f.det;
                    if (r < -pad || s < -pad || r+s > 1.+pad) continue;
                }
                if (result.size() == maxPairs) throw std::overflow_error("Site batch too dense");
                result.push_back({static_cast<std::int64_t>(i*steps+j), f.id});
            }
            // Offer every face of the first nonempty ray. If it fails the exact test the
            // caller requests the full list for this anchor, including the later offsets.
            if (firstOnly && result.size() != before) break;
        }
    }
    return result;
}

}  // namespace resectionlab::physics
