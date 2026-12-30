#include "thermal.hpp"
#include "fluid.hpp"

#include <algorithm>
#include <cmath>
#include <limits>

namespace resectionlab::physics {
namespace {

template<class Visit>
void neighbours(const Scene& scene, const MaterialGrid& grid, std::int64_t cell, Visit visit) {
    const auto ijk = grid.index(cell);
    const auto& shape = scene.shape();
    const std::int64_t stride[] = {shape[1]*shape[2], shape[2], 1};
    for (int i = 0; i < 3; ++i) {
        if (ijk[i] > 0) visit(cell - stride[i], i);
        if (ijk[i]+1 < shape[i]) visit(cell + stride[i], i);
    }
}

}  // namespace

double Thermal::capacity(const Scene& scene) {
    const auto h = scene.spacing();
    return CAPACITY * h.x * h.y * h.z;
}

void Thermal::pulse(std::int64_t cell, double joules) {
    work += joules;
    cells[cell].joules += joules;
}

void Thermal::deposit(const Scene& scene, const MaterialGrid& grid, std::int64_t cell, double workJ, double fraction) {
    work += workJ;
    chips += (1. - fraction) * workJ;
    std::int64_t wall[7];
    int count = 0;
    auto collect = [&](std::int64_t c, int) {
        if (grid.mask(c) && !grid.owner(c)) wall[count++] = c;
    };
    collect(cell, 0);
    neighbours(scene, grid, cell, collect);
    if (!count) outflow += fraction * workJ;
    for (int i = 0; i < count; ++i) {
        const auto before = cells.size();
        auto& row = cells[wall[i]];
        row.joules += fraction * workJ / count;
        // A new wall inside the halo leaves the current diffusion box valid.
        // Keep the slot current so a moving edge need not refit every warm row.
        if (cells.size() == before || box.covered != before || box.rows.empty() || refitDeposits) continue;
        const auto p = grid.index(wall[i]);
        const auto& lo = box.lo;
        const auto& hi = box.hi;
        if (p[0] <= lo[0] || p[0] >= hi[0] || p[1] <= lo[1] || p[1] >= hi[1] || p[2] <= lo[2] || p[2] >= hi[2]) continue;
        const auto index = ((p[0]-lo[0])*(hi[1]-lo[1]+1) + p[1]-lo[1])*(hi[2]-lo[2]+1) + p[2]-lo[2];
        box.insert(index, &row);
        box.covered = cells.size();
    }
}

double Thermal::liquid_rate(const Scene& scene, const MaterialGrid& grid, std::int64_t cell) const {
    if (wet.empty()) return 0.;
    const auto label = grid.label(cell);
    const double rate = label < wetRate.size() ? wetRate[label] : 0.;
    if (!(rate > 0.)) return 0.;
    bool touched = wet.count(cell) > 0;
    if (!touched) neighbours(scene, grid, cell, [&](std::int64_t other, int) { touched = touched || wet.count(other) > 0; });
    return touched ? rate : 0.;
}

void Thermal::advance(World& world, const Scene& scene, double dt) {
    if (cells.empty()) return;
    const auto& grid = *world.find<MaterialGrid>();
    wet.clear();
    if (!wetRate.empty())
        if (const auto* fluid = world.find<Fluid>())
            for (const auto& [cell, quanta] : fluid->liquid()) {
                std::int64_t total = 0;
                for (auto q : quanta) total += q;
                if (total > 0) wet.insert(cell);
            }
    const auto h = scene.spacing();
    const double inv[] = {1./(h.x*h.x), 1./(h.y*h.y), 1./(h.z*h.z)};
    // Explicit conservative six-face exchange. Subdivide to keep the central weight >= 0.1.
    const int steps = std::max(1, int(std::ceil(2.*ALPHA*dt*(inv[0]+inv[1]+inv[2])/.9)));
    const double step = dt / steps, cap = capacity(scene);
    if (!mapHeat && !scanFaces && gridRevision != grid.revision()) {
        const auto changed = grid.changes_since(gridRevision);
        if (changed.overflow || changed.cells.size() > cells.size() / 7) {
            for (auto& entry : cells) entry.second.stencil = 0;
        } else {
            // Both removal and ownership changes affect the centre and its six
            // neighbours. No world writes the material grid during a substep.
            auto invalidate = [&](std::int64_t cell, int) {
                const auto at = cells.find(cell);
                if (at != cells.end()) at->second.stencil = 0;
            };
            for (auto cell : changed.cells) {
                invalidate(cell, 0);
                neighbours(scene, grid, cell, invalidate);
            }
        }
        gridRevision = grid.revision();
    }
    std::vector<std::pair<Vec3, double>> irrigation;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const auto& hand = world.hands().hand[slot];
        if (hand.inserted) for (const auto& [key, x] : hand.parameters)
            if (key == "irrigation" && x > 0.) irrigation.emplace_back(world.tool_pose(slot).position, std::min(1., x));
    }
    for (int j = 0; j < steps; ++j) {
        if (!mapHeat) {
            if (streamHeat || !packed_step(scene, grid, inv, step, cap, irrigation))
                indexed_step(world, scene, grid, inv, step, cap, irrigation);
            continue;
        }
        std::map<std::int64_t, double> next;
        for (auto& [cell, c] : cells) {
            if (!c.joules) continue;
            if (!grid.mask(cell) || grid.owner(cell)) {
                // A removed or detached cell carries its previous heat out of the fixed domain.
                chips += c.joules;
                c.joules = 0.;
                continue;
            }
            const double start = c.joules;
            double remainder = start;
            neighbours(scene, grid, cell, [&](std::int64_t other, int axis) {
                if (!grid.mask(other) || grid.owner(other)) return;  // insulated cut surface
                const double transfer = ALPHA * step * inv[axis] * start;
                remainder -= transfer;
                next[other] += transfer;
            });
            next[cell] += remainder;
        }
        for (const auto& [cell, energy] : next) {
            if (energy < 1e-5 * cap) {
                outflow += energy;   // discarded tail of the tracked region
                auto it = cells.find(cell);
                if (it != cells.end()) it->second.joules = 0.;
                continue;
            }
            double rate = COOL + liquid_rate(scene, grid, cell);
            if (!irrigation.empty()) {
                const auto ijk = grid.index(cell);
                const Vec3 p = scene.to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])});
                for (const auto& [tip, flow] : irrigation)
                    if (norm(p - tip) <= 5.) rate += WET * flow;
            }
            auto& c = cells[cell];
            c.joules = energy * std::exp(-step * rate);
            cooled += energy - c.joules;
            const double temp = AMBIENT + c.joules / cap;
            c.degreeSeconds += step * (temp - AMBIENT);
            if (temp >= 47.) c.seconds47 += step;
            peak = std::max(peak, temp);
            peakDose = std::max(peakDose, c.degreeSeconds);
            peakSeconds47 = std::max(peakSeconds47, c.seconds47);
        }
    }
}

// One substep of advance(): the same contributions as the map path and the same sums. A contribution goes from a
// source cell (visited in ascending order) to the cell at one of seven offsets (the six faces, then the source itself),
// so each offset's contributions arrive already sorted by target. A key's map sum adds them in source order, which is
// the offsets in decreasing order (+z_stride, +y_stride, +1, 0, -1, -y_stride, -z_stride as source = key - offset); a
// seven-way merge adds them in exactly that order, starting from 0. as the map's default does. The keys then come out
// ascending, as the map path walks them, so every running total (outflow, cooled) and maximum is the same double.
void Thermal::indexed_step(World& world, const Scene& scene, const MaterialGrid& grid, const double inv[3], double step,
                           double cap, const std::vector<std::pair<Vec3, double>>& irrigation) {
    (void)world;
    const auto& shape = scene.shape();
    const std::int64_t stride[] = {shape[1] * shape[2], shape[2], 1};
    // Stream index by offset, in the order a key's sum takes them: +s0, +s1, +1, self, -1, -s1, -s0.
    const auto stream_of = [&](int axis, bool plus) { return plus ? axis : 6 - axis; };
    for (auto& s : streams) s.clear();
    for (auto& [cell, c] : cells) {
        if (!c.joules) continue;
        if (scanFaces || !c.stencil) {
            if (!grid.mask(cell) || grid.owner(cell)) {
                chips += c.joules;
                c.joules = 0.;
                continue;
            }
            const auto ijk = grid.index(cell);
            c.stencil = 64;
            for (int a = 0; a < 3; ++a) {
                const auto lo = cell - stride[a], hi = cell + stride[a];
                if (ijk[a] > 0 && grid.mask(lo) && !grid.owner(lo)) c.stencil |= 1u << (2*a);
                if (ijk[a] + 1 < shape[a] && grid.mask(hi) && !grid.owner(hi)) c.stencil |= 2u << (2*a);
            }
        }
        const double start = c.joules;
        double remainder = start;
        for (int a = 0; a < 3; ++a) {
            const auto face = [&](std::int64_t other, bool plus) {
                const double transfer = ALPHA * step * inv[a] * start;
                remainder -= transfer;
                streams[stream_of(a, plus)].emplace_back(other, transfer);
            };
            if (c.stencil & (1u << (2*a))) face(cell - stride[a], false);
            if (c.stencil & (2u << (2*a))) face(cell + stride[a], true);
        }
        streams[3].emplace_back(cell, remainder);
    }
    std::size_t head[7] = {};
    auto at = cells.begin();
    for (;;) {
        std::int64_t cell = std::numeric_limits<std::int64_t>::max();
        for (int s = 0; s < 7; ++s)
            if (head[s] < streams[s].size()) cell = std::min(cell, streams[s][head[s]].first);
        if (cell == std::numeric_limits<std::int64_t>::max()) break;
        double energy = 0.;
        for (int s = 0; s < 7; ++s)
            if (head[s] < streams[s].size() && streams[s][head[s]].first == cell) energy += streams[s][head[s]++].second;
        while (at != cells.end() && at->first < cell) ++at;
        const bool present = at != cells.end() && at->first == cell;
        if (energy < 1e-5 * cap) {
            outflow += energy;
            if (present) at->second.joules = 0.;
            continue;
        }
        double rate = COOL + liquid_rate(scene, grid, cell);
        if (!irrigation.empty()) {
            const auto ijk = grid.index(cell);
            const Vec3 p = scene.to_ras({double(ijk[0]), double(ijk[1]), double(ijk[2])});
            for (const auto& [tip, flow] : irrigation)
                if (norm(p - tip) <= 5.) rate += WET * flow;
        }
        if (!present) at = cells.emplace_hint(at, cell, HeatCell{});
        auto& c = at->second;
        c.joules = energy * std::exp(-step * rate);
        cooled += energy - c.joules;
        const double temp = AMBIENT + c.joules / cap;
        c.degreeSeconds += step * (temp - AMBIENT);
        if (temp >= 47.) c.seconds47 += step;
        peak = std::max(peak, temp);
        peakDose = std::max(peakDose, c.degreeSeconds);
        peakSeconds47 = std::max(peakSeconds47, c.seconds47);
    }
}

void Thermal::publish(const Scene& scene, Publication& out, std::uint64_t revision) const {
    std::vector<std::int64_t> keys;
    std::vector<double> rows;
    keys.reserve(cells.size());
    rows.reserve(3 * cells.size());
    const double cap = capacity(scene);
    for (const auto& [cell, c] : cells) if (c.joules > 0.) {
        keys.push_back(cell);
        rows.insert(rows.end(), {AMBIENT + c.joules / cap, c.degreeSeconds, c.seconds47});
    }
    out.replace(FIELD_THERMAL, RowType::F64, 3, keys.data(), rows.data(), keys.size(), revision);
}

void Thermal::publish_changes(const Scene& scene, Publication& out, std::uint64_t revision, bool full) {
    const double cap = capacity(scene);
    if (full) {
        std::vector<std::int64_t> keys;
        std::vector<double> rows;
        published.clear();
        for (const auto& [cell, c] : cells)
            if (c.joules > 0.) {
                const double row[3] = {AMBIENT + c.joules / cap, c.degreeSeconds, c.seconds47};
                keys.push_back(cell);
                rows.insert(rows.end(), row, row + 3);
                published.push_back({cell, {row[0], row[1], row[2]}});
            }
        out.replace(FIELD_THERMAL, RowType::F64, 3, keys.data(), rows.data(), keys.size(), revision);
        return;
    }
    if (cells.empty() && published.empty()) return;
    std::vector<std::int64_t> keys, gone;
    std::vector<double> rows;
    scratch.clear();
    auto at = published.begin();
    for (const auto& [cell, c] : cells) {
        if (!(c.joules > 0.)) continue;
        while (at != published.end() && at->cell < cell) gone.push_back((at++)->cell);
        const double row[3] = {AMBIENT + c.joules / cap, c.degreeSeconds, c.seconds47};
        const bool known = at != published.end() && at->cell == cell;
        const bool moved = !known || std::fabs(row[0] - at->row[0]) >= TEMPERATURE_QUANTUM_K ||
                           std::fabs(row[1] - at->row[1]) >= DOSE_QUANTUM * std::max(std::fabs(at->row[1]), DOSE_FLOOR) ||
                           std::fabs(row[2] - at->row[2]) >= SECONDS47_QUANTUM;
        if (moved) {
            keys.push_back(cell);
            rows.insert(rows.end(), row, row + 3);
            scratch.push_back({cell, {row[0], row[1], row[2]}});
        } else {
            scratch.push_back(*at);
        }
        if (known) ++at;
    }
    while (at != published.end()) gone.push_back((at++)->cell);
    published.swap(scratch);
    out.upsert(FIELD_THERMAL, RowType::F64, 3, keys.data(), rows.data(), keys.size(), revision);
    out.erase(FIELD_THERMAL, RowType::F64, 3, gone.data(), gone.size(), revision);
}

void Thermal::save(Writer& w) const {
    for (double x : {work, chips, outflow, cooled, peak, peakDose, peakSeconds47}) w.f64(x);
    w.u64(cells.size());
    for (const auto& [cell, c] : cells) {
        w.i64(cell);
        w.f64(c.joules);
        w.f64(c.degreeSeconds);
        w.f64(c.seconds47);
    }
}

void Thermal::load(Reader& r) {
    for (auto* x : {&work, &chips, &outflow, &cooled, &peak, &peakDose, &peakSeconds47}) *x = r.f64();
    cells.clear();
    published.clear();
    box = {};
    for (auto n = r.count(32); n; --n) {
        const auto cell = r.i64();
        cells[cell] = {r.f64(), r.f64(), r.f64()};
    }
}

}  // namespace resectionlab::physics
