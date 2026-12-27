#include "thermal.hpp"

#include <algorithm>
#include <cmath>

namespace resectionlab::physics {

// For a compact warm field, scatter into a local box instead of merging seven streams.
// Sources, each source's subtractions, and the final inventory walk all keep the
// original order. No halo point is a source until the next substep.
bool Thermal::packed_step(const Scene& scene, const MaterialGrid& grid, const double inv[3], double step,
                          double cap, const std::vector<std::pair<Vec3, double>>& irrigation) {
    constexpr std::size_t limit = 512 * 1024;
    if (cells.size() < 128 || cells.size() > limit) return false;
    const auto& shape = scene.shape();
    // Only additions grow the ordered map. A new pulse or a diffusion front at
    // the edge needs a fresh fit, including a one-cell halo on every side.
    const bool refit = box.covered != cells.size();
    if (refit) {
        auto lo = grid.index(cells.begin()->first), hi = lo;
        for (const auto& [cell, c] : cells) {
            const auto ijk = grid.index(cell);
            for (int a = 0; a < 3; ++a) {
                lo[a] = std::min(lo[a], ijk[a]);
                hi[a] = std::max(hi[a], ijk[a]);
            }
        }
        std::size_t volume = 1;
        bool fits = true;
        for (int a = 0; a < 3; ++a) {
            fits = fits && lo[a] > box.lo[a] && hi[a] < box.hi[a];
            lo[a] -= 2;
            hi[a] += 2;
            auto extent = static_cast<std::size_t>(hi[a] - lo[a] + 1);
            if (extent > limit / volume) return false;
            volume *= extent;
        }
        if (volume > 16 * cells.size()) return false;
        if (!fits) {
            box.lo = lo;
            box.hi = hi;
            box.energy.resize(volume);
            box.conduct.assign(volume, 0);
            box.revision = grid.revision();
        }
        box.covered = cells.size();
    }
    const auto& lo = box.lo;
    const auto& hi = box.hi;
    const std::int64_t dz = hi[2]-lo[2]+1, dy = hi[1]-lo[1]+1;
    const std::int64_t stride[] = {dy*dz, dz, 1};
    const auto address = [&](const auto& q) {
        return ((q[0]-lo[0])*dy + q[1]-lo[1])*dz + q[2]-lo[2];
    };
    // Cache occupancy, not connectivity. An edit invalidates just its own slot.
    if (box.revision != grid.revision()) {
        auto changed = grid.changes_since(box.revision);
        if (changed.overflow || changed.cells.size() > cells.size()) {
            std::fill(box.conduct.begin(), box.conduct.end(), 0);
        } else for (auto cell : changed.cells) {
            const auto p = grid.index(cell);
            if (p[0]>=lo[0] && p[0]<=hi[0] && p[1]>=lo[1] && p[1]<=hi[1] && p[2]>=lo[2] && p[2]<=hi[2])
                box.conduct[address(p)] = 0;
        }
        box.revision = grid.revision();
    }
    auto conducts = [&](std::int64_t i, std::int64_t cell) {
        auto& value = box.conduct[i];
        if (!value) value = grid.mask(cell) && !grid.owner(cell) ? 2 : 1;
        return value == 2;
    };
    const std::int64_t global[] = {shape[1]*shape[2], shape[2], 1};
    auto& out = box.energy;
    std::fill(out.begin(), out.end(), 0.);
    const auto scatter = [&](std::int64_t cell, HeatCell& c, const auto& q, std::int64_t i) {
        if (!conducts(i, cell)) {
            chips += c.joules;
            c.joules = 0.;
            return;
        }
        double remainder = c.joules;
        for (int a = 0; a < 3; ++a) {
            const double transfer = ALPHA * step * inv[a] * c.joules;
            if (q[a] > 0 && conducts(i-stride[a], cell-global[a])) {
                remainder -= transfer;
                out[i-stride[a]] += transfer;
            }
            if (q[a]+1 < shape[a] && conducts(i+stride[a], cell+global[a])) {
                remainder -= transfer;
                out[i+stride[a]] += transfer;
            }
        }
        out[i] += remainder;
        // Even subnormal input whose central term rounded away must be
        // cleared if its entire incoming sum is zero (skipped below).
        if (!remainder) c.joules = 0.;
    };
    // The compact box has the map's lexicographic order. Address the stable map nodes
    // directly in both passes. Only a new deposit outside the inventory or a box refit
    // needs another walk of the tree. Diffusion inserts populate their own slots below.
    if (mapRows) {
        for (auto& [cell, c] : cells) if (c.joules) {
            const auto q = grid.index(cell);
            scatter(cell, c, q, address(q));
        }
    } else {
        if (refit) {
            box.rows.assign(out.size(), nullptr);
            for (auto& [cell, c] : cells) box.rows[address(grid.index(cell))] = &c;
        }
        std::size_t i = 0;
        for (auto x = lo[0]; x <= hi[0]; ++x)
            for (auto y = lo[1]; y <= hi[1]; ++y) {
                const auto base = grid.cell_of(x,y,0);
                for (auto z = lo[2]; z <= hi[2]; ++z, ++i)
                    if (auto* c = box.rows[i]; c && c->joules)
                        scatter(base + z, *c, std::array<std::int64_t,3>{x,y,z}, i);
            }
    }
    auto at = cells.begin();
    const bool dry = !refitDeposits && wet.empty() && irrigation.empty();
    const double decay = dry ? std::exp(-step * COOL) : 0.;
    std::size_t i = 0;
    for (auto x = lo[0]; x <= hi[0]; ++x)
        for (auto y = lo[1]; y <= hi[1]; ++y) {
            const auto base = grid.cell_of(x,y,0);
            for (auto z = lo[2]; z <= hi[2]; ++z, ++i) {
                const double energy = out[i];
                if (!energy) continue;
                const auto cell = base + z;
                HeatCell* row;
                if (mapRows) {
                    while (at != cells.end() && at->first < cell) ++at;
                    row = at != cells.end() && at->first == cell ? &at->second : nullptr;
                } else row = box.rows[i];
                if (energy < 1e-5 * cap) {
                    outflow += energy;
                    if (row) row->joules = 0.;
                    continue;
                }
                double rate = dry ? COOL : COOL + liquid_rate(scene, grid, cell);
                if (!irrigation.empty()) {
                    const Vec3 p = scene.to_ras({double(x), double(y), double(z)});
                    for (const auto& [tip, flow] : irrigation)
                        if (norm(p - tip) <= 5.) rate += WET * flow;
                }
                if (!row) {
                    at = cells.emplace_hint(at, cell, HeatCell{});
                    row = &at->second;
                    if (!mapRows) box.rows[i] = row;
                    if (x == lo[0] || x == hi[0] || y == lo[1] || y == hi[1] || z == lo[2] || z == hi[2])
                        box.covered = 0;
                }
                auto& c = *row;
                c.joules = energy * (dry ? decay : std::exp(-step * rate));
                cooled += energy - c.joules;
                const double temp = AMBIENT + c.joules / cap;
                c.degreeSeconds += step * (temp - AMBIENT);
                if (temp >= 47.) c.seconds47 += step;
                peak = std::max(peak, temp);
                peakDose = std::max(peakDose, c.degreeSeconds);
                peakSeconds47 = std::max(peakSeconds47, c.seconds47);
            }
        }
    if (box.covered) box.covered = cells.size();
    return true;
}

}  // namespace resectionlab::physics
