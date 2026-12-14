#include "attach.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <limits>
#include <optional>
#include <set>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>

#include "archive.hpp"
#include "grasp.hpp"
#include "rigid.hpp"
#include "soft.hpp"

namespace resectionlab::physics {

namespace {

double now_ms() {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

// The face neighbour of sub-sample ``sub`` of cell ijk along ``axis`` (0 i, 1 j, 2 k) in direction ``dir`` (+1/-1):
// the neighbour's cell offset (0 or dir) and sub-sample.
struct Step {
    int cellOffset;
    int sub;
};
inline Step step(int sub, int axis, int dir) {
    const int stride = axis == 0 ? 16 : axis == 1 ? 4 : 1;
    const int a = (sub / stride) % 4;
    const int b = a + dir;
    if (b >= 0 && b < 4) return {0, sub + dir * stride};
    return {dir, sub - a * stride + (dir > 0 ? 0 : 3) * stride};
}

}  // namespace

Attach::Attach(std::shared_ptr<const Scene> scene) : scene_(std::move(scene)) {
    region_of_label_.assign(65536, -1);
    density_of_label_.assign(65536, 0.);
    if (const auto* soft = scene_->soft())
        for (std::size_t r = 0; r < soft->regions.size(); ++r)
            for (auto l : soft->regions[r].labels) region_of_label_[l] = static_cast<std::int16_t>(r);
    for (const auto& entry : scene_->label_table())
        for (const auto& [key, value] : entry.properties)
            if (key == "densityKgPerM3" && std::isfinite(value) && value > 0.) density_of_label_[entry.label] = value;
    if (const auto* m = scene_->material()) {
        startEmptied_.insert(m->startEmptied.begin(), m->startEmptied.end());
        for (std::size_t i = 0; i < m->startCells.size(); ++i) startMasks_[m->startCells[i]] = m->startMasks[i];
    }
}

void Attach::set_parameters(const AttachParameters& p) {
    if (p.farSamples < 1 || !(p.farMm > 0.) || p.debrisSamples < 0 || !(p.friction >= 0.) || !std::isfinite(p.friction))
        throw std::invalid_argument("PHYSICS_ATTACH_INVALID: parameters");
    params_ = p;
}

std::int32_t Attach::group(std::int64_t cell, const MaterialGrid& grid) const {
    const auto label = grid.label(cell);
    if (!label) return std::numeric_limits<std::int32_t>::min();
    if (region_of_label_[label] >= 0) return region_of_label_[label];
    return -1 - grid.material_class(cell);
}

void Attach::after_families(World& world, double) { check(world); }

void Attach::restored(World& world) {
    report_ = AttachReport();
    published_.clear();
    if (const auto* grid = world.find<MaterialGrid>()) {
        checked_ = grid->revision();
        checkedValid_ = true;
    }
}

void Attach::check(World& world) {
    auto* grid = world.find<MaterialGrid>();
    if (!grid) return;
    const double start = now_ms();
    report_ = AttachReport();
    const auto& shape = scene_->shape();
    // --- the cells edited since the last check, and the deferred (held) components ---
    std::vector<std::int64_t> changed;
    if (!checkedValid_ || checked_ != grid->revision()) {
        const auto since = grid->changes_since(checkedValid_ ? checked_ : 0);
        if (since.overflow) {
            for (const auto& e : grid->edited()) changed.push_back(e.cell);
            for (auto cell : grid->emptied()) changed.push_back(cell);
        } else changed = since.cells;
    }
    changed.insert(changed.end(), deferred_.begin(), deferred_.end());
    deferred_.clear();
    std::sort(changed.begin(), changed.end());
    changed.erase(std::unique(changed.begin(), changed.end()), changed.end());
    checked_ = grid->revision();
    checkedValid_ = true;
    if (changed.empty()) return;

    bool atStart = false;   // flood the start's material (time zero, static cells) instead of the current material
    const auto static_mask = [&](std::int64_t cell) -> std::uint64_t {
        if (grid->owner(cell)) return 0;
        if (!atStart) return grid->mask(cell);
        if (startEmptied_.count(cell)) return 0;
        const auto it = startMasks_.find(cell);
        return it != startMasks_.end() ? it->second : grid->rest_mask(cell);
    };
    const auto neighbour = [&](std::int64_t cell, int axis, int dir) -> std::int64_t {
        auto ijk = grid->index(cell);
        ijk[static_cast<std::size_t>(axis)] += dir;
        if (ijk[static_cast<std::size_t>(axis)] < 0 || ijk[static_cast<std::size_t>(axis)] >= shape[static_cast<std::size_t>(axis)]) return -1;
        return grid->cell_of(ijk[0], ijk[1], ijk[2]);
    };
    // --- seeds: retained static samples of the changed cells and their face neighbours ---
    std::set<std::int64_t> seedCells;
    for (auto cell : changed) {
        if (!grid->valid(cell)) continue;
        seedCells.insert(cell);
        for (int axis = 0; axis < 3; ++axis)
            for (int dir : {-1, 1}) {
                const auto n = neighbour(cell, axis, dir);
                if (n >= 0) seedCells.insert(n);
            }
    }
    // The local box: the changed cells dilated by two cells.
    std::unordered_set<std::int64_t> local;
    for (auto cell : changed) {
        if (!grid->valid(cell)) continue;
        const auto c = grid->index(cell);
        for (std::int64_t di = -2; di <= 2; ++di)
            for (std::int64_t dj = -2; dj <= 2; ++dj)
                for (std::int64_t dk = -2; dk <= 2; ++dk) {
                    const std::int64_t i = c[0] + di, j = c[1] + dj, k = c[2] + dk;
                    if (i < 0 || j < 0 || k < 0 || i >= shape[0] || j >= shape[1] || k >= shape[2]) continue;
                    local.insert(grid->cell_of(i, j, k));
                }
    }
    // Held samples (any grasp point) keep their component.
    std::set<std::pair<std::int64_t, int>> held;
    if (const auto* grasp = world.find<Grasp>())
        for (int slot = LEFT; slot <= RIGHT; ++slot)
            for (const auto& p : grasp->hand(slot).points) held.insert({p.cell, p.sub});

    struct Component {
        std::int32_t group = 0;
        std::map<std::int64_t, std::uint64_t> bits;   // ascending cells
        std::int64_t samples = 0;
        bool far = false, tied = false, holds = false;
    };
    const auto* softFamily = world.find<Soft>();
    // Flood the bonded component of (cell, sub). ``inside``: restrict to the local box (no far-field test).
    const auto flood = [&](std::int64_t cell0, int sub0, bool restrict, std::unordered_map<std::int64_t, std::uint64_t>& seen) {
        Component C;
        C.group = group(cell0, *grid);
        const auto* softIn = scene_->soft();
        const SoftRegionInput* region = C.group >= 0 && softIn ? &softIn->regions[static_cast<std::size_t>(C.group)] : nullptr;
        const Vec3 origin = scene_->to_ras(Vec3{double(grid->index(cell0)[0]), double(grid->index(cell0)[1]), double(grid->index(cell0)[2])});
        std::vector<std::pair<std::int64_t, int>> stack{{cell0, sub0}};
        seen[cell0] |= std::uint64_t(1) << sub0;
        std::unordered_map<std::int64_t, std::int32_t> groupOf;
        const auto same = [&](std::int64_t cell) {
            auto it = groupOf.find(cell);
            if (it == groupOf.end()) it = groupOf.emplace(cell, group(cell, *grid)).first;
            return it->second == C.group;
        };
        while (!stack.empty()) {
            const auto [cell, sub] = stack.back();
            stack.pop_back();
            auto& mine = C.bits[cell];
            if (!mine && !restrict) {
                const auto ijk = grid->index(cell);
                if (norm(scene_->to_ras(Vec3{double(ijk[0]), double(ijk[1]), double(ijk[2])}) - origin) > params_.farMm) C.far = true;
                // Material on the scene's boundary continues beyond it.
                for (int a = 0; a < 3; ++a)
                    if (ijk[static_cast<std::size_t>(a)] == 0 || ijk[static_cast<std::size_t>(a)] == shape[static_cast<std::size_t>(a)] - 1) C.far = true;
            }
            mine |= std::uint64_t(1) << sub;
            ++C.samples;
            if (!restrict && C.samples > params_.farSamples) C.far = true;
            if (C.far) break;
            if (held.count({cell, sub})) C.holds = true;
            for (int axis = 0; axis < 3; ++axis)
                for (int dir : {-1, 1}) {
                    const auto s = step(sub, axis, dir);
                    const std::int64_t other = s.cellOffset ? neighbour(cell, axis, s.cellOffset) : cell;
                    if (other < 0) continue;
                    if (other != cell) {
                        if (restrict && !local.count(other)) continue;
                        const auto mask = static_mask(other);
                        if (!((mask >> s.sub) & 1u)) continue;
                        if (!same(other)) {
                            // A face against a tied label's retained static cell attaches a layer.
                            if (region && std::binary_search(region->tiedLabels.begin(), region->tiedLabels.end(), grid->label(other)) &&
                                !(softFamily && softFamily->tie_released(C.group, cell)))
                                C.tied = true;
                            continue;
                        }
                    } else if (!((static_mask(cell) >> s.sub) & 1u)) continue;
                    auto& seenBits = seen[other];
                    if ((seenBits >> s.sub) & 1u) continue;
                    seenBits |= std::uint64_t(1) << s.sub;
                    stack.push_back({other, s.sub});
                }
        }
        return C;
    };

    // --- local components of the seeds ---
    std::unordered_map<std::int64_t, std::uint64_t> seenLocal;
    std::vector<std::pair<std::int64_t, int>> starts;   // one seed per local component holding seeds, in seed order
    for (auto cell : seedCells) {
        const auto mask = static_mask(cell);
        if (!mask || group(cell, *grid) == std::numeric_limits<std::int32_t>::min()) continue;
        for (int sub = 0; sub < GRID_SAMPLES; ++sub) {
            if (!((mask >> sub) & 1u)) continue;
            ++report_.seeds;
            if ((seenLocal[cell] >> sub) & 1u) continue;
            flood(cell, sub, true, seenLocal);
            starts.push_back({cell, sub});
        }
    }
    report_.localComponents = static_cast<std::int64_t>(starts.size());
    // One local component per bond group cannot have been separated by the edit.
    std::map<std::int32_t, int> perGroup;
    for (const auto& [cell, sub] : starts) ++perGroup[group(cell, *grid)];
    auto* rigid = world.find<Rigid>();
    auto* soft = world.find<Soft>();
    std::unordered_map<std::int64_t, std::uint64_t> seenGlobal;
    for (const auto& [cell, sub] : starts) {
        if (perGroup[group(cell, *grid)] < 2) continue;
        if ((seenGlobal[cell] >> sub) & 1u) continue;
        auto C = flood(cell, sub, false, seenGlobal);
        ++report_.floods;
        report_.floodedSamples += C.samples;
        if (C.far || C.tied) continue;
        {
            // Detached by the edits only if it was attached in the start's material: an island the start already had (a
            // segmentation fleck inside another tissue, a piece the prepared start had separated) stays anatomy.
            std::unordered_map<std::int64_t, std::uint64_t> seenStart;
            atStart = true;
            const auto before = flood(cell, sub, false, seenStart);
            atStart = false;
            if (!before.far && !before.tied) {
                ++report_.preexisting;
                continue;
            }
        }
        if (C.holds) {
            ++report_.held;
            deferred_.push_back(C.bits.begin()->first);
            continue;
        }
        // --- a free component ---
        Detachment d;
        d.tick = world.clock().ticks;
        d.group = C.group;
        d.soft = C.group >= 0;
        d.samples = C.samples;
        std::vector<CellBits> debris;
        std::vector<std::int64_t> cells;
        if (C.samples <= params_.debrisSamples) {
            for (const auto& [c, b] : C.bits) debris.push_back({c, b});
        } else {
            for (const auto& [c, b] : C.bits) {
                if ((grid->mask(c) & ~b) == 0) cells.push_back(c);
                else debris.push_back({c, b});
            }
        }
        bool weighted = !cells.empty() && rigid;
        for (auto c : cells) weighted = weighted && density_of_label_[grid->label(c)] > 0.;
        if (!cells.empty() && !weighted) {
            ++report_.unweighted;
            continue;
        }
        for (const auto& e : debris) d.debris += __builtin_popcountll(e.bits);
        if (!debris.empty()) grid->clear_cells(debris);
        report_.debrisSamples += d.debris;
        if (cells.empty()) continue;
        std::map<std::uint16_t, double> densities;
        Vec3 first{};
        double total = 0.;
        for (auto c : cells) {
            densities[grid->label(c)] = density_of_label_[grid->label(c)];
            const auto mask = grid->mask(c);
            for (int s = 0; s < GRID_SAMPLES; ++s)
                if ((mask >> s) & 1u) {
                    const double m = density_of_label_[grid->label(c)];
                    first = first + m * grid->sample_centre(c, s);
                    total += m;
                }
        }
        const Vec3 centroid = (1. / total) * first;
        std::optional<Vec3> position;
        if (d.soft && soft) {
            const auto u = soft->displacement_at(C.group, {centroid});
            const auto v = soft->velocity_at(C.group, {centroid});
            position = centroid + u[0];
            d.velocity = v[0];
        }
        while (rigid->bodies().count(nextId_) || nextId_ >= TOOL_OBSTACLE) nextId_ = nextId_ >= TOOL_OBSTACLE ? 1u << 20 : nextId_ + 1;
        d.body = nextId_++;
        // Rigid's mass integrates the voxel parts; the centre of mass equals the density-weighted sample centroid.
        rigid->make_body_from_cells(d.body, cells, densities, position, d.velocity, 0., params_.friction);
        d.cells = static_cast<std::int64_t>(cells.size());
        d.massKg = rigid->body(d.body).mass;
        ledger_.push_back(d);
        ++report_.freed;
    }
    checked_ = grid->revision();   // our own clears and claims separate nothing else
    report_.ms = now_ms() - start;
}

void Attach::publish(World& world, Publication& out, std::uint64_t revision, bool full) {
    std::map<std::int64_t, std::uint32_t> now;
    if (const auto* rigid = world.find<Rigid>())
        for (const auto& d : ledger_)
            if (rigid->bodies().count(d.body))
                for (const auto& c : rigid->body(d.body).cells) now[c.cell] = d.body;
    if (now.empty() && published_.empty()) return;
    if (!full && now == published_) return;
    std::vector<std::int64_t> keys, gone;
    std::vector<std::uint32_t> rows;
    for (const auto& [cell, id] : now) {
        const auto it = published_.find(cell);
        if (full || it == published_.end() || it->second != id) {
            keys.push_back(cell);
            rows.push_back(id);
        }
    }
    for (const auto& [cell, id] : published_)
        if (!now.count(cell)) gone.push_back(cell);
    if (full) out.replace(FIELD_DETACHED, RowType::U32, 1, keys.data(), rows.data(), keys.size(), revision);
    else {
        if (!keys.empty()) out.upsert(FIELD_DETACHED, RowType::U32, 1, keys.data(), rows.data(), keys.size(), revision);
        if (!gone.empty()) out.erase(FIELD_DETACHED, RowType::U32, 1, gone.data(), gone.size(), revision);
    }
    published_ = std::move(now);
}

void Attach::save(Writer& w) const {
    w.u32(nextId_);
    w.u64(deferred_.size());
    for (auto c : deferred_) w.i64(c);
    w.u64(ledger_.size());
    for (const auto& d : ledger_) {
        w.u32(d.body);
        w.u64(d.tick);
        w.i64(d.group);
        w.boolean(d.soft);
        w.i64(d.samples);
        w.i64(d.cells);
        w.i64(d.debris);
        w.f64(d.massKg);
        w.vec3(d.velocity);
    }
}

void Attach::load(Reader& r, std::uint32_t version) {
    if (version != 1) throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: attach version");
    nextId_ = r.u32();
    deferred_.resize(r.count(8));
    for (auto& c : deferred_) c = r.i64();
    ledger_.resize(r.count(60));
    for (auto& d : ledger_) {
        d.body = r.u32();
        d.tick = r.u64();
        d.group = static_cast<std::int32_t>(r.i64());
        d.soft = r.boolean();
        d.samples = r.i64();
        d.cells = r.i64();
        d.debris = r.i64();
        d.massKg = r.f64();
        d.velocity = r.vec3();
    }
}

}  // namespace resectionlab::physics
