// Wet region, cell capacity, and adding, moving or withdrawing liquid.
// Part of fluid.cpp, not a standalone header: fluid.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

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

std::uint64_t Fluid::tissue(const MaterialGrid& grid, std::int64_t cell) const {
    if (grid.owner(cell)) return 0;
    const auto* section = scene_->section(cell);
    if (!section) return grid.mask(cell);
    if (section->bits) return section->shut(grid.mask(cell));
    // The sheet passes beside this cell of its label, which holds none of it. It opens with a neighbour that is cut through.
    const auto ijk = grid.index(cell);
    for (int a = 0; a < 3; ++a) for (int side : {-1, 1}) {
        if (ijk[a] + side < 0 || ijk[a] + side >= geo_->shape[a]) continue;
        const auto next = cell + side * geo_->stride[a];
        const auto* beside = scene_->section(next);
        if (beside && beside->bits && (grid.owner(next) || ~beside->shut(grid.mask(next)))) return 0;
    }
    return GRID_FULL;
}

std::uint64_t Fluid::open_mask(const MaterialGrid& grid, std::int64_t cell) const {
    const auto open = ~tissue(grid, cell);
    if (sys_->undrawn) draw_objects(grid);
    if (!open || sys_->occupied.empty()) return open;
    const auto it = sys_->occupied.find(cell);
    return it == sys_->occupied.end() ? open : open & ~it->second;
}

std::int64_t Fluid::cap(const MaterialGrid& grid, std::int64_t cell) const {
    return open_capacity(cell, open_mask(grid, cell));
}

std::int64_t Fluid::open_capacity(std::int64_t cell, std::uint64_t open) const {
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
                queue.push_back({cell, 0, -1, 0, volume / 2});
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
                        if (limit > 0) queue.push_back({nb, limit, sys_->live ? sys_->slot(q) : -1, at.depth + 1, local});
                    }
                }
                if (pos == queue.size()) break;
                const auto& target = queue[pos];
                std::int64_t have = 0;
                if (target.slot >= 0) have = sys_->slots[static_cast<std::size_t>(target.slot)].total;
                else if (const auto held = liquid_.find(target.cell); held != liquid_.end()) have = sum(held->second);
                const auto room = target.capacity - have;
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
