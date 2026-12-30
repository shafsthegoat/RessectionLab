// Fluid system assembly, falling liquid and the pressure solve.
// Part of fluid.cpp, not a standalone header: fluid.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

void Fluid::mark(std::int64_t cell) {
    dirty_.insert(cell);
    touched_.push_back(cell);
    ++liquidEpoch_;
    System& s = *sys_;
    if (!s.live) return;
    const auto& stride = geo_->stride;
    const auto at = s.slot({cell / stride[0], cell / stride[1] % geo_->shape[1], cell % geo_->shape[2]});
    if (at < 0) return;
    const auto held = liquid_.find(cell);
    // Room only asks whether a cell is over its capacity, so a deposit beyond the type's range may read as its largest value.
    s.slots[static_cast<std::size_t>(at)].total = held == liquid_.end() ? 0 : static_cast<std::int32_t>(
        std::min<std::int64_t>(sum(held->second), std::numeric_limits<std::int32_t>::max()));
    s.used.push_back(at);
}

std::int32_t Fluid::node(const MaterialGrid& grid, std::int64_t cell, Quanta* held, double head) {
    System& s = *sys_;
    const Geometry& geo = *geo_;
    const auto ijk = grid.index(cell);
    // Only the initial inventory passes a precomputed head. A wet cell
    // discovered during expansion still needs its own saved head.
    const bool initial = held != nullptr;
    if (!initial) {
        const auto known = s.find(cell, ijk);
        if (known >= 0) return known;
    }
    const auto i = static_cast<std::int32_t>(s.cell.size());
    bool look = !held;
    if (s.live) {
        const auto at = s.slot(ijk);
        auto& slot = s.slots[static_cast<std::size_t>(at)];
        s.slotOf.push_back(at);
        s.used.push_back(at);
        slot.node = i;
        look = look && slot.total;
    } else if (s.referenceLookups) {
        s.index.emplace(cell, i);
    } else {
        s.sparseSlots.set(static_cast<std::uint64_t>(cell), i);
    }
    if (look)
        if (const auto f = liquid_.find(cell); f != liquid_.end()) held = &f->second;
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
    const auto capacity = s.referenceLookups ? cap(grid, cell) : open_capacity(cell, open);
    s.cap.push_back(capacity);
    s.brim.push_back(capacity - std::max<std::int64_t>(64, capacity / 1000));
    s.open.push_back(open);
    s.floor.push_back(floor);
    s.ceil.push_back(ceil);
    if (initial) {
        s.warm.push_back(head);
    } else {
        const auto kept = std::lower_bound(heads_.begin(), heads_.end(), std::make_pair(cell, -INF));
        s.warm.push_back(kept != heads_.end() && kept->first == cell ? kept->second : std::numeric_limits<double>::quiet_NaN());
    }
    s.up.push_back(-1);
    s.down.push_back(-2);   // no open downward face: floor (-1 is an open exit)
    s.downFace.push_back(-1);
    s.expanded.push_back(0);
    s.held.push_back(held);
    s.q.push_back(held ? *held : Quanta{});
    s.tot.push_back(sum(s.q.back()));
    s.stale.push_back(1);
    s.listed.push_back(0);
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
                j = s.find(nb, q3);
                if (j >= 0) {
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
            if (s.find(nb, q3) < 0 && cap(grid, nb) > 0) node(grid, nb);
        }
}

void Fluid::begin_system(World& world) {
    const auto* grid = world.find<MaterialGrid>();
    System& s = *sys_;
    for (const auto at : s.used) s.slots[static_cast<std::size_t>(at)] = {};
    s.used.clear();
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
    if (s.flat) {
        auto box = region(world);
        std::int64_t n = 1;
        for (int a = 0; a < 3; ++a) {
            box[2 * a] = std::max<std::int64_t>(0, box[2 * a]);
            box[2 * a + 1] = std::min(geo_->shape[a] - 1, box[2 * a + 1]);
            n *= std::max<std::int64_t>(0, box[2 * a + 1] - box[2 * a] + 1);
        }
        s.live = n > 0 && n <= System::MAX_SLOTS;
        if (s.live && s.box != box) {
            s.box = box;
            s.slots.assign(static_cast<std::size_t>(n), {});
        }
        if (s.live)
            for (const auto& [cell, q] : liquid_) {
                const auto at = s.slot(grid->index(cell));
                s.slots[static_cast<std::size_t>(at)].total = static_cast<std::int32_t>(
                    std::min<std::int64_t>(sum(q), std::numeric_limits<std::int32_t>::max()));
                s.used.push_back(at);
            }
    }
    // Wet cells and saved heads are both sorted. Later expansion may arrive in any order.
    auto head = heads_.begin();
    for (auto& [cell, q] : liquid_) {
        if (s.referenceLookups) {
            node(*grid, cell);
            continue;
        }
        while (head != heads_.end() && head->first < cell) ++head;
        node(*grid, cell, &q, head != heads_.end() && head->first == cell
                              ? head->second : std::numeric_limits<double>::quiet_NaN());
    }
    const auto wet = static_cast<std::int32_t>(s.cell.size());
    for (std::int32_t i = 0; i < wet; ++i) expand(*grid, i);
}

// Liquid the sources, sinks and settling moved since the last substep, and the cells the last substep wetted.
void Fluid::sync_system(const MaterialGrid& grid, const std::vector<Sink>& sinks) {
    System& s = *sys_;
    for (auto cell : touched_) {
        const auto found = liquid_.find(cell);
        Quanta* const held = found == liquid_.end() ? nullptr : &found->second;
        const auto ijk = grid.index(cell);
        const auto at = s.find(cell, ijk);
        if (at >= 0) {
            const auto i = static_cast<std::size_t>(at);
            s.held[i] = held;
            s.q[i] = held ? *held : Quanta{};
            s.tot[i] = sum(s.q[i]);
            s.stale[i] = 1;
        } else if (held && in_region(ijk)) node(grid, cell);
    }
    touched_.clear();
    for (std::size_t i = 0; i < s.cell.size(); ++i)
        if (!s.expanded[i] && s.tot[i] > 0) expand(grid, static_cast<std::int32_t>(i));
    for (const auto& sink : sinks)
        if (sink.cell >= 0 && in_region(grid.index(sink.cell)) && cap(grid, sink.cell) > 0) node(grid, sink.cell);
}

// The heads of the tick's last moving substep, for the cells holding liquid: the next tick's warm start (state).
void Fluid::end_system() {
    System& s = *sys_;
    s.live = false;
    if (!s.moved) return;
    heads_.clear();
    for (std::size_t i = 0; i < s.cell.size(); ++i)
        if (s.tot[i] > 0 && std::isfinite(s.warm[i])) heads_.push_back({s.cell[i], s.warm[i]});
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
    const auto& rho_s = s.speciesRho;
    const auto& mu_s = s.speciesMu;
    auto head = [&](std::size_t i) {
        const double fill = s.cap[i] > 0 ? std::min(1., double(s.tot[i]) / double(s.cap[i])) : 0.;
        return s.floor[i] + fill * (s.ceil[i] - s.floor[i]);
    };
    auto wet = [&](int i) { return i >= 0 && s.tot[i] > 0; };
    auto full = [&](int i) { return wet(i) && s.tot[i] >= s.brim[i]; };
    // Room below: what brings the lower cell's surface up to the upper cell's floor (0: in contact); an exit has room.
    auto room_under = [&](std::size_t upper, std::int64_t lower) -> std::int64_t {
        if (lower < 0) return std::numeric_limits<std::int64_t>::max();
        const auto b = static_cast<std::size_t>(lower);
        if (s.cap[b] <= 0) return 0;
        const auto v = s.tot[b];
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
        const auto v = s.tot[upper];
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
    const int most = s.maxFallSweeps;
    for (int pass = 0; pass < sweeps; ++pass) {
        s.cand.clear();
        double courant = 0.;
        for (std::size_t u = 0; u < s.cell.size(); ++u) {
            const int lower = s.down[u], f = s.downFace[u];
            if (f < 0 || !s.tot[u] || s.pressurized[u]) continue;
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
            const auto v = s.tot[u];
            const auto room = room_under(u, lower);
            if (v <= 0 || room <= 0) continue;
            const double want = std::min(rate(f, u, lower) * hs * qpm, 9e15);
            const auto m = std::min({v, room, static_cast<std::int64_t>(want)});
            if (m <= 0) continue;
            const auto part = split(m, s.q[u]);
            for (int k = 0; k < SPECIES; ++k) s.q[u][k] -= part[k];
            s.tot[u] -= m;
            s.nodeChanged[u] = s.stale[u] = 1;
            if (lower < 0) {   // off the region downward: spilled
                for (int k = 0; k < SPECIES; ++k) ledger_.spilled[k] += part[k];
            } else {
                const auto b = static_cast<std::size_t>(lower);
                if (!s.tot[b]) s.newly.push_back(static_cast<std::int32_t>(b));
                for (int k = 0; k < SPECIES; ++k) s.q[b][k] += part[k];
                s.tot[b] += m;
                s.nodeChanged[b] = s.stale[b] = 1;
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
    const auto& rho_s = s.speciesRho;
    const auto& mu_s = s.speciesMu;
    const auto n = s.cell.size();
    const auto nf = s.fi.size();
    for (auto* v : {&s.vol, &s.sinkq, &s.out, &s.in, &s.net}) v->assign(n, 0);
    for (auto* v : {&s.phi0, &s.store, &s.diag, &s.rhs}) v->assign(n, 0.);
    for (auto* v : {&s.fill, &s.rho, &s.mu, &s.level, &s.storage}) v->resize(n);
    s.saturated.assign(n, 0);
    s.fixed.assign(n, 0);
    std::int64_t wet = 0;
    Quanta present{};
    for (std::size_t i = 0; i < n; ++i) {
        const auto& q = s.q[i];
        const auto v = s.tot[i];
        s.vol[i] = v;
        wet += v > 0;
        for (int k = 0; k < SPECIES; ++k) present[k] |= q[k];
        if (!s.stale[i] && s.live) {   // unchanged since the last substep
            s.phi0[i] = s.level[i];
            s.store[i] = s.storage[i];
            continue;
        }
        s.stale[i] = 0;
        s.fill[i] = s.cap[i] > 0 ? std::min(1., double(v) / double(s.cap[i])) : 0.;
        s.phi0[i] = s.level[i] = s.floor[i] + s.fill[i] * (s.ceil[i] - s.floor[i]);
        s.store[i] = s.storage[i] = double(s.cap[i]) * quantum_mm3_ / std::max(1e-9, s.ceil[i] - s.floor[i]);
        s.rho[i] = rho_s[IRRIGANT];
        s.mu[i] = mu_s[IRRIGANT];
        if (v > 0) {
            double rho = 0., mu = 0.;
            for (int k = 0; k < SPECIES; ++k) {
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
            s.vol[lower] >= s.brim[lower]) return false;
        return !s.pressurized[upper] && s.phi0[lower] < s.floor[upper];
    };
    // Only a supported column transmits pressure. A fed but unsupported stack can be completely full.
    for (std::size_t i = 0; i < n; ++i) {
        const auto u = s.up[i];
        // Full within a thousandth (truncation leaves full cells a few quanta short): saturated, and it takes its room.
        s.saturated[i] = s.pressurized[i] && s.vol[i] >= s.brim[i] && u >= 0 &&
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
    const double film = s.film;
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
                if (s.supported[lower] && s.vol[lower] >= s.brim[lower])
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
        const auto at = sink.cell < 0 ? -1 : s.find(sink.cell, grid->index(sink.cell));
        if (at < 0) continue;
        s.sinkq[static_cast<std::size_t>(at)] += sink.demand;
        s.rhs[static_cast<std::size_t>(at)] -= double(sink.demand) * quantum_mm3_ / h;
    }
    for (std::size_t i = 0; i < n; ++i)   // no storage and no conducting face: the head stays (decoupled)
        if (!(s.diag[i] > 0.)) {
            s.fixed[i] = 1;
            s.diag[i] = 1.;
            s.rhs[i] = s.phi0[i];
        }
    const bool packed = s.reuse && !s.scalarPressure && m >= 32;
    const bool ordered = packed && !s.separateProduct;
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
        if (ordered) s.ordered.resize(m);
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
            if (ordered) s.ordered[i] = row;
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
    // The triangular sweeps visit independent depth buckets. The CG dot
    // must visit nodes in their original order. Keep those rows contiguous
    // too so each product feeds the ordered sum without another vector pass.
    const auto apply_dot = [&](const std::vector<double>& p, std::vector<double>& ap) {
        double sum = 0.;
        if (ordered) {
            for (std::size_t i = 0; i < m; ++i) {
                const auto& row = s.ordered[i];
                double v = dg[i] * p[i];
                for (int j = 0; j < 6; ++j) v -= row.k[j] * p[row.col[j]];
                ap[i] = v;
                sum += p[i] * v;
            }
        } else {
            apply(p, ap);
            for (std::size_t i = 0; i < m; ++i) sum += p[i] * ap[i];
        }
        return sum;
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
    const bool shared = packed && !s.separateResidual;
    std::vector<double> xalt;
    if (solveRevision_ >= 1 && !shared) {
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
            const auto at = s.find(cell, grid->index(cell));
            if (at < 0) continue;
            const auto i = static_cast<std::size_t>(at);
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
        if (picard == 0 && solveRevision_ >= 1 && shared) {
            // The first search direction and preconditioned residual are
            // dead until the start is chosen. Only coupled rows matter.
            // Keep p[m] at +0 for apply and z[m] at -0 for both IC sweeps.
            for (std::size_t c = 0; c < m; ++c) {
                const auto i = static_cast<std::size_t>(s.act[c]);
                p[c] = std::isfinite(s.warm[i]) ? s.warm[i] : s.phi0[i];
            }
            if (worst > 0. && std::memcmp(p.data(), xc.data(), m * sizeof(double))) {
                apply(p, z);
                double worstAlt = 0.;
                for (std::size_t c = 0; c < m; ++c) {
                    z[c] = s.rhs[static_cast<std::size_t>(s.act[c])] - z[c];
                    worstAlt = std::max(worstAlt, std::fabs(z[c]));
                }
                if (worstAlt < worst) {
                    xc.swap(p);
                    std::copy_n(z.begin(), m, r.begin());
                    worst = worstAlt;
                }
            }
        } else if (picard == 0 && solveRevision_ >= 1) {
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
                const double pap = apply_dot(p, ap);
                if (!(pap > 0.)) break;
                const double alpha = rz / pap;
                // Only the maximum can be grouped independently. Keep
                // every floating-point sum, including both dots, in order.
                double lane[4] = {};
                std::size_t c = 0;
                if (shared) for (; c + 3 < m; c += 4) {
                    for (int j = 0; j < 4; ++j) {
                        xc[c + j] += alpha * p[c + j];
                        r[c + j] -= alpha * ap[c + j];
                        lane[j] = std::max(lane[j], std::fabs(r[c + j]));
                    }
                }
                worst = std::max(std::max(lane[0], lane[1]), std::max(lane[2], lane[3]));
                for (; c < m; ++c) {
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
                const double pap = apply_dot(pd, apd);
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
        s.tot[i] = sum(s.q[i]);
        s.stale[i] = 1;
        ++liquidEpoch_;
        if (!s.live) {
            if (s.tot[i]) liquid_[s.cell[i]] = s.q[i];
            else liquid_.erase(s.cell[i]);
            dirty_.insert(s.cell[i]);
            continue;
        }
        if (!s.tot[i]) {
            if (s.held[i]) liquid_.erase(s.cell[i]);
            s.held[i] = nullptr;
        } else {
            if (!s.held[i]) s.held[i] = &liquid_[s.cell[i]];
            *s.held[i] = s.q[i];
        }
        s.slots[static_cast<std::size_t>(s.slotOf[i])].total = static_cast<std::int32_t>(s.tot[i]);
        if (!s.listed[i]) dirty_.insert(s.cell[i]);
        s.listed[i] = 1;
    }
    if (moved) {
        s.moved = true;
        for (std::size_t i = 0; i < n; ++i) s.warm[i] = x[i];
    }
    // The sinks take what reached them.
    for (auto& sink : *sinks) {
        auto& fh = hands_[static_cast<std::size_t>(sink.slot)];
        const auto at = sink.cell < 0 ? -1 : s.find(sink.cell, grid->index(sink.cell));
        std::int64_t got = 0;
        if (at >= 0) {
            auto& available = sinkq[static_cast<std::size_t>(at)];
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
