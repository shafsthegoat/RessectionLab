// Wound supply and the vessel network: graph, repair, floating parts and flows.
// Part of fluid.cpp, not a standalone header: fluid.cpp includes it once, at namespace scope, so the family still compiles as one
// unit with the same code and inlining.

// --- bleeding supply (bleedingSupplyRevision 1, F6) ------------------------------------------------------------------
// The vessel graph of a segment is its cells joined through their 26 neighbours (edge length: the centre distance in mm).
// A cell on a face of the scene grid is where the vessel leaves the scene: its supply lies beyond the graph. The cells of
// every wound of the segment are taken out of the graph (a cut cell passes no supply). For each wound, each side of it
// (a component of the remaining graph touching the wound) is a stump: fed when it reaches a cell on the face of the scene,
// with the shortest centreline path from the wound cell centre to that cell; unfed otherwise (no collateral: ASSUMED). A
// wound cell on the face of the scene is fed directly (path 0). A segment with no cell on the face of the scene is a
// fragment whose connection to its feeder the graph does not show (connectivity UNKNOWN): the wound is one stump fed
// through the declared tree beyond the graph alone (path 0).
void Fluid::supply(World& world) {
    (void)world;
    supplyValid_ = true;
    supply_.assign(wounds_.size(), Supply{});
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& a = scene_->affine();
    const Vec3 col[3] = {{a[0], a[4], a[8]}, {a[1], a[5], a[9]}, {a[2], a[6], a[10]}};
    struct Step { int di, dj, dk; std::int64_t offset; double length; };
    std::vector<Step> steps;
    for (int di = -1; di <= 1; ++di)
        for (int dj = -1; dj <= 1; ++dj)
            for (int dk = -1; dk <= 1; ++dk)
                if (di || dj || dk)
                    steps.push_back({di, dj, dk, di * stride[0] + dj * stride[1] + dk * stride[2],
                                     norm(col[0] * double(di) + col[1] * double(dj) + col[2] * double(dk))});
    auto ijk_of = [&](std::int64_t c) { return std::array<std::int64_t, 3>{c / stride[0], (c / stride[1]) % shape[1], c % shape[2]}; };
    auto on_face = [&](std::int64_t c) {
        const auto q = ijk_of(c);
        for (int ax = 0; ax < 3; ++ax)
            if (q[ax] == 0 || q[ax] == shape[ax] - 1) return true;
        return false;
    };
    std::map<std::int32_t, std::vector<std::size_t>> bySegment;
    for (std::size_t i = 0; i < wounds_.size(); ++i) {
        if (wounds_[i].segment < 0 || wounds_[i].segment >= std::int32_t(segmentCells_.size())) {
            supply_[i].fragment = true;
            supply_[i].paths = {0.};
            continue;
        }
        bySegment[wounds_[i].segment].push_back(i);
    }
    for (const auto& [segment, list] : bySegment) {
        const auto& cells = segmentCells_[static_cast<std::size_t>(segment)];
        const auto n = cells.size();
        auto find = [&](std::int64_t c) -> std::int64_t {
            const auto it = std::lower_bound(cells.begin(), cells.end(), c);
            return it != cells.end() && *it == c ? std::int64_t(it - cells.begin()) : -1;
        };
        std::vector<std::uint8_t> blocked(n, 0), inlet(n, 0);
        bool fed = false;
        for (std::size_t v = 0; v < n; ++v) fed |= (inlet[v] = on_face(cells[v]));
        if (!fed) {
            for (auto i : list) {
                supply_[i].fragment = true;
                supply_[i].paths = {0.};
            }
            continue;
        }
        for (auto i : list)
            for (auto c : wounds_[i].cells) {
                const auto v = find(c);
                if (v >= 0) blocked[static_cast<std::size_t>(v)] = 1;
            }
        auto neighbours = [&](std::size_t v, auto&& visit) {
            const auto q = ijk_of(cells[v]);
            for (const auto& st : steps) {
                const std::int64_t r[3] = {q[0] + st.di, q[1] + st.dj, q[2] + st.dk};
                if (r[0] < 0 || r[1] < 0 || r[2] < 0 || r[0] >= shape[0] || r[1] >= shape[1] || r[2] >= shape[2]) continue;
                const auto u = find(cells[v] + st.offset);
                if (u >= 0) visit(static_cast<std::size_t>(u), st.length);
            }
        };
        // Shortest centreline distance to a fed cell over the unblocked graph (Dijkstra from every fed cell).
        std::vector<double> dist(n, INF);
        using Item = std::pair<double, std::size_t>;
        std::priority_queue<Item, std::vector<Item>, std::greater<Item>> heap;
        for (std::size_t v = 0; v < n; ++v)
            if (inlet[v] && !blocked[v]) {
                dist[v] = 0.;
                heap.push({0., v});
            }
        while (!heap.empty()) {
            const auto [d, v] = heap.top();
            heap.pop();
            if (d > dist[v]) continue;
            neighbours(v, [&](std::size_t u, double len) {
                if (blocked[u] || !(d + len < dist[u])) return;
                dist[u] = d + len;
                heap.push({dist[u], u});
            });
        }
        // Components of the unblocked graph (the sides of the wounds).
        std::vector<std::int32_t> comp(n, -1);
        std::int32_t comps = 0;
        for (std::size_t v0 = 0; v0 < n; ++v0) {
            if (blocked[v0] || comp[v0] >= 0) continue;
            std::vector<std::size_t> stack{v0};
            comp[v0] = comps;
            while (!stack.empty()) {
                const auto v = stack.back();
                stack.pop_back();
                neighbours(v, [&](std::size_t u, double) {
                    if (blocked[u] || comp[u] >= 0) return;
                    comp[u] = comps;
                    stack.push_back(u);
                });
            }
            ++comps;
        }
        for (auto i : list) {
            std::map<std::int32_t, double> sides;   // component -> shortest path from the wound (mm)
            bool direct = false;
            for (auto c : wounds_[i].cells) {
                const auto v = find(c);
                if (v < 0) continue;
                direct |= inlet[static_cast<std::size_t>(v)] != 0;
                neighbours(static_cast<std::size_t>(v), [&](std::size_t u, double len) {
                    if (blocked[u]) return;
                    const auto it = sides.find(comp[u]);
                    const double path = dist[u] + len;
                    if (it == sides.end()) sides.emplace(comp[u], path);
                    else it->second = std::min(it->second, path);
                });
            }
            auto& out = supply_[i];
            if (direct) out.paths.push_back(0.);
            for (const auto& [side, path] : sides) {
                if (std::isfinite(path)) out.paths.push_back(path);
                else ++out.unfed;
            }
        }
    }
}

// The flow a wound's supply delivers at driving pressure ``dp_pa``: each fed stump is the Poiseuille resistance of its
// centreline path in series with the declared tree beyond the graph, R_beyond = P_ref / Q_ref (d_ref / d)^n (the measured
// cut flow Q_ref of an artery of calibre d_ref at P_ref, scaled to calibre d), and the wound orifice (E2's kinetic term,
// R_k = K rho / (2 A^2)). A transection (the opening reaches the lumen) bleeds from every fed stump through its own lumen;
// a nick is one orifice of its opening fed by the stumps in parallel.
double Fluid::supplied_flow(const Wound& w, std::size_t index, double dp_pa) const {
    if (!(dp_pa > 0.) || index >= supply_.size() || supply_[index].paths.empty()) return 0.;
    const auto sp = scene_->spacing();
    const double calibre = w.segment >= 0 ? segments_[w.segment].calibreMm : std::min({sp.x, sp.y, sp.z});
    const double mu = number("bloodViscosityPaS"), rho = number("bloodDensityKgPerM3"), k = number("entranceLossK");
    const double d = calibre * 1e-3;
    const double qref = number("supplyReferenceFlowMlPerMin") * 1e-6 / 60.;
    const double beyond = number("supplyReferencePressureMmHg") * MMHG_PA / qref *
                          std::pow(number("supplyReferenceCalibreMm") / calibre, number("supplyCalibreExponent"));
    const double lumen = M_PI * calibre * calibre / 4.;
    auto series = [&](double rv, double area_mm2) {
        const double a = area_mm2 * 1e-6, rk = k * rho / (2. * a * a);
        return 2. * dp_pa / (rv + std::sqrt(rv * rv + 4. * rk * dp_pa)) * 1e9;
    };
    auto stump = [&](double path_mm) { return 128. * mu * path_mm * 1e-3 / (M_PI * d * d * d * d) + beyond; };
    if (w.openingMm2 >= lumen) {
        double q = 0.;
        for (double path : supply_[index].paths) q += series(stump(path), lumen);
        return q;
    }
    double conductance = 0.;
    for (double path : supply_[index].paths) conductance += 1. / stump(path);
    return series(1. / conductance, w.openingMm2);
}

// --- bleeding supply as one network per vessel (bleedingSupplyRevision 2, F6e) -------------------------------------------
// The wounds of a segment share its feeders. The inlets are the connected groups of the segment's cells on a face of the
// scene (26 neighbours); each is fed through ONE unseen tree (R_beyond of revision 1). The group nearest the segment's
// first wound along the centreline is the proximal feeder (full conductance); every other group feeds retrogradely or
// through collaterals at ``supplyRetrogradeFraction`` of that conductance (ASSUMED, 0..1; 0: a distal stump bleeds only
// what its own side holds). A fragment with no face cell has one unseen feeder of its own (UNKNOWN connectivity). Each
// wound's sides reach the inlets along the shortest centreline path through the segment's cells, less the cells of the
// segment's transected or sealed wounds (a nick leaves its vessel open to the others) and its own cells. A transection
// has one lumen orifice per fed side; a nick one orifice of its opening fed by its sides. Rebuilt when a wound's cells
// or its transection state change, not per tick. F6f: the paths are counted in integer nanometres per step and each cell's
// label is (path, group), ties to the lower group, so the labels are unique; network_repair keeps them between updates and
// repairs them from the removed cells, network_rebuild (reference path ``fluid-supply-rebuild``) recomputes them.
namespace {
constexpr std::int64_t UNREACHED = std::numeric_limits<std::int64_t>::max() / 4;
constexpr std::int32_t OFF = -2;
constexpr double UNITS_PER_MM = 1e9;
using LabelItem = std::tuple<std::int64_t, std::int32_t, std::int64_t>;   // (path, group, cell index)
using LabelHeap = std::priority_queue<LabelItem, std::vector<LabelItem>, std::greater<LabelItem>>;
}   // namespace

void Fluid::network(World& world) {
    const auto sp = scene_->spacing();
    const double h = std::min({sp.x, sp.y, sp.z});
    std::vector<std::uint8_t> transected(wounds_.size(), 0);
    for (std::size_t i = 0; i < wounds_.size(); ++i) {
        const auto& w = wounds_[i];
        const double d = w.segment >= 0 ? segments_[w.segment].calibreMm : h;
        transected[i] = w.sealed || w.openingMm2 >= M_PI * d * d / 4.;
    }
    // Rebuilt when a wound's cells change (supplyValid_), or its transection or seal state does (a sealed wound leaves the
    // network; a transection already blocked its cells, so sealing it does not change that flag alone).
    std::vector<std::uint8_t> state(wounds_.size());
    for (std::size_t i = 0; i < wounds_.size(); ++i) state[i] = std::uint8_t(transected[i] | (wounds_[i].sealed ? 2 : 0));
    if (supplyValid_ && state == transected_) return;
    (void)world;
    supplyValid_ = true;
    transected_ = state;
    if (supplyPathRevision_ == 0) network_float(transected);
    else if (supplyRebuild_) network_rebuild(transected);
    else network_repair(transected);
}

const std::vector<Fluid::Step>& Fluid::steps() {
    if (!steps_.empty()) return steps_;
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& a = scene_->affine();
    const Vec3 col[3] = {{a[0], a[4], a[8]}, {a[1], a[5], a[9]}, {a[2], a[6], a[10]}};
    for (int di = -1; di <= 1; ++di)
        for (int dj = -1; dj <= 1; ++dj)
            for (int dk = -1; dk <= 1; ++dk)
                if (di || dj || dk)
                    steps_.push_back({di, dj, dk, di * stride[0] + dj * stride[1] + dk * stride[2],
                                      std::llround(norm(col[0] * double(di) + col[1] * double(dj) + col[2] * double(dk)) *
                                                   UNITS_PER_MM)});
    return steps_;
}

// A wound's fed sides from the labels of its segment (its own cells and the blocked ones off): each side is the component
// touching the wound fed at its nearest inlet; a wound with a cell on a face has a side at path 0 there.
template <class Neighbours>
void Fluid::add_net_wound(Net& net, std::size_t i, bool transection, const std::vector<std::size_t>& own,
                          const std::vector<std::int32_t>& group, const std::vector<Label>& L, Neighbours&& neighbours) const {
    std::map<std::int32_t, std::int64_t> sides;   // by the group feeding it: the shortest path, nm
    bool direct = false;
    std::int32_t directGroup = -1;
    for (auto v : own) {
        if (group[v] >= 0) { direct = true; directGroup = group[v]; }
        neighbours(v, [&](std::size_t u, std::int64_t units) {
            if (L[u].s < 0) return;
            const std::int64_t path = L[u].d + units;
            auto it = sides.find(L[u].s);
            if (it == sides.end()) sides.emplace(L[u].s, path);
            else it->second = std::min(it->second, path);
        });
    }
    NetWound nw{i, {}, transection};
    if (direct) nw.sides.push_back({directGroup, 0.});
    for (const auto& [g, path] : sides)
        if (!direct || g != directGroup) nw.sides.push_back({g, double(path) / UNITS_PER_MM});
    net.wounds.push_back(std::move(nw));
}

// The proximal feeder: the group of the shortest side of the segment's first wound with a fed side.
void Fluid::finish_net(Net& net, std::int32_t groups) const {
    std::int32_t proximal = 0;
    for (const auto& nw : net.wounds)
        if (!nw.sides.empty()) {
            proximal = std::min_element(nw.sides.begin(), nw.sides.end(),
                                        [](const Side& x, const Side& y) { return x.pathMm < y.pathMm; })->group;
            break;
        }
    net.treeFraction.assign(static_cast<std::size_t>(groups), number("supplyRetrogradeFraction"));
    net.treeFraction[static_cast<std::size_t>(proximal)] = 1.;
}

// A fragment (or cells outside any segment): one unseen feeder, every wound on it at path 0.
void Fluid::fragment_net(Net& net, const std::vector<std::size_t>& list, const std::vector<std::uint8_t>& transected) const {
    net.treeFraction = {1.};
    for (auto i : list) {
        if (wounds_[i].sealed) continue;
        net.wounds.push_back({i, {{0, 0.}}, transected[i] != 0});
    }
}

// The full rebuild (reference path ``fluid-supply-rebuild``): every wound's labels from a search over its segment.
void Fluid::network_rebuild(const std::vector<std::uint8_t>& transected) {
    nets_.clear();
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& st = steps();
    auto ijk_of = [&](std::int64_t c) { return std::array<std::int64_t, 3>{c / stride[0], (c / stride[1]) % shape[1], c % shape[2]}; };
    auto on_face = [&](std::int64_t c) {
        const auto q = ijk_of(c);
        for (int ax = 0; ax < 3; ++ax)
            if (q[ax] == 0 || q[ax] == shape[ax] - 1) return true;
        return false;
    };
    std::map<std::int32_t, std::vector<std::size_t>> bySegment;
    for (std::size_t i = 0; i < wounds_.size(); ++i) bySegment[wounds_[i].segment].push_back(i);
    for (const auto& [segment, list] : bySegment) {
        Net net;
        net.segment = segment;
        const bool known = segment >= 0 && segment < std::int32_t(segmentCells_.size());
        static const std::vector<std::int64_t> none;
        const auto& cells = known ? segmentCells_[static_cast<std::size_t>(segment)] : none;
        const auto n = cells.size();
        auto find = [&](std::int64_t c) -> std::int64_t {
            const auto it = std::lower_bound(cells.begin(), cells.end(), c);
            return it != cells.end() && *it == c ? std::int64_t(it - cells.begin()) : -1;
        };
        auto neighbours = [&](std::size_t v, auto&& visit) {
            const auto q = ijk_of(cells[v]);
            for (const auto& s : st) {
                const std::int64_t r[3] = {q[0] + s.di, q[1] + s.dj, q[2] + s.dk};
                if (r[0] < 0 || r[1] < 0 || r[2] < 0 || r[0] >= shape[0] || r[1] >= shape[1] || r[2] >= shape[2]) continue;
                const auto u = find(cells[v] + s.offset);
                if (u >= 0) visit(static_cast<std::size_t>(u), s.units);
            }
        };
        // inlet groups: connected components of the face cells
        std::vector<std::int32_t> group(n, -1);
        std::int32_t groups = 0;
        for (std::size_t v0 = 0; v0 < n; ++v0) {
            if (group[v0] >= 0 || !on_face(cells[v0])) continue;
            std::vector<std::size_t> stack{v0};
            group[v0] = groups;
            while (!stack.empty()) {
                const auto v = stack.back();
                stack.pop_back();
                neighbours(v, [&](std::size_t u, std::int64_t) {
                    if (group[u] >= 0 || !on_face(cells[u])) return;
                    group[u] = groups;
                    stack.push_back(u);
                });
            }
            ++groups;
        }
        if (groups == 0) {
            fragment_net(net, list, transected);
            nets_.push_back(std::move(net));
            continue;
        }
        std::vector<std::uint8_t> blocked(n, 0);
        for (auto i : list)
            if (transected[i])
                for (auto c : wounds_[i].cells) {
                    const auto v = find(c);
                    if (v >= 0) blocked[static_cast<std::size_t>(v)] = 1;
                }
        for (auto i : list) {
            if (wounds_[i].sealed) continue;
            std::vector<Label> L(n, Label{UNREACHED, -1});
            std::vector<std::size_t> own;
            for (std::size_t v = 0; v < n; ++v)
                if (blocked[v]) L[v].s = OFF;
            for (auto c : wounds_[i].cells) {
                const auto v = find(c);
                if (v >= 0) { L[static_cast<std::size_t>(v)].s = OFF; own.push_back(static_cast<std::size_t>(v)); }
            }
            // search from every unblocked face cell, carrying its inlet group; (path, group) ordered
            LabelHeap heap;
            for (std::size_t v = 0; v < n; ++v)
                if (group[v] >= 0 && L[v].s != OFF) { L[v] = {0, group[v]}; heap.push({0, group[v], std::int64_t(v)}); }
            while (!heap.empty()) {
                const auto [dv, sv, vi] = heap.top();
                heap.pop();
                const auto v = static_cast<std::size_t>(vi);
                if (dv != L[v].d || sv != L[v].s) continue;
                ++timing_.supplyVisits;
                neighbours(v, [&](std::size_t u, std::int64_t units) {
                    if (L[u].s == OFF || !(std::make_pair(dv + units, sv) < std::make_pair(L[u].d, L[u].s))) return;
                    L[u] = {dv + units, sv};
                    heap.push({L[u].d, sv, std::int64_t(u)});
                });
            }
            add_net_wound(net, i, transected[i] != 0, own, group, L, neighbours);
        }
        finish_net(net, groups);
        nets_.push_back(std::move(net));
    }
}

// A segment's immutable graph: its cells' 26-neighbourhood (with each step's length in nm) and inlet groups.
Fluid::SegmentGraph& Fluid::segment_graph(std::int32_t segment) {
    auto found = graphs_.find(segment);
    if (found != graphs_.end()) return found->second;
    SegmentGraph& g = graphs_[segment];
    const auto& cells = segmentCells_[static_cast<std::size_t>(segment)];
    const auto n = cells.size();
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& st = steps();
    g.start.assign(n + 1, 0);
    std::vector<std::uint8_t> face(n, 0);
    for (std::size_t v = 0; v < n; ++v) {
        const std::int64_t q[3] = {cells[v] / stride[0], (cells[v] / stride[1]) % shape[1], cells[v] % shape[2]};
        for (int ax = 0; ax < 3; ++ax)
            if (q[ax] == 0 || q[ax] == shape[ax] - 1) face[v] = 1;
        for (const auto& s : st) {
            const std::int64_t r[3] = {q[0] + s.di, q[1] + s.dj, q[2] + s.dk};
            if (r[0] < 0 || r[1] < 0 || r[2] < 0 || r[0] >= shape[0] || r[1] >= shape[1] || r[2] >= shape[2]) continue;
            const auto it = std::lower_bound(cells.begin(), cells.end(), cells[v] + s.offset);
            if (it == cells.end() || *it != cells[v] + s.offset) continue;
            g.adj.push_back(static_cast<std::int32_t>(it - cells.begin()));
            g.units.push_back(s.units);
        }
        g.start[v + 1] = static_cast<std::int32_t>(g.adj.size());
    }
    g.group.assign(n, -1);
    for (std::size_t v0 = 0; v0 < n; ++v0) {
        if (g.group[v0] >= 0 || !face[v0]) continue;
        std::vector<std::int32_t> stack{std::int32_t(v0)};
        g.group[v0] = g.groups;
        while (!stack.empty()) {
            const auto v = stack.back();
            stack.pop_back();
            for (auto e = g.start[v]; e < g.start[v + 1]; ++e) {
                const auto u = g.adj[e];
                if (g.group[u] >= 0 || !face[u]) continue;
                g.group[u] = g.groups;
                stack.push_back(u);
            }
        }
        ++g.groups;
    }
    g.mark.assign(n, 0);
    return g;
}

// The labels of the cells not off in L, searched from every face cell not off.
std::int64_t Fluid::label_field(const SegmentGraph& g, std::vector<Label>& L) {
    std::int64_t visits = 0;
    LabelHeap heap;
    for (std::size_t v = 0; v < L.size(); ++v) {
        if (L[v].s == OFF) continue;
        L[v] = {UNREACHED, -1};
        if (g.group[v] >= 0) { L[v] = {0, g.group[v]}; heap.push({0, g.group[v], std::int64_t(v)}); }
    }
    while (!heap.empty()) {
        const auto [dv, sv, v] = heap.top();
        heap.pop();
        if (dv != L[v].d || sv != L[v].s) continue;
        ++visits;
        for (auto e = g.start[v]; e < g.start[v + 1]; ++e) {
            const auto u = g.adj[e];
            if (L[u].s == OFF || !(std::make_pair(dv + g.units[e], sv) < std::make_pair(L[u].d, L[u].s))) continue;
            L[u] = {dv + g.units[e], sv};
            heap.push({L[u].d, sv, u});
        }
    }
    return visits;
}

// Removes cells from the graph of L and repairs the labels: a cell is affected when no neighbour outside the affected set
// still gives it its label (decided in increasing label order, so every possible supporter is decided first); only the
// affected cells are searched again, from their unaffected neighbours. Labels can only grow, so every other label stays.
std::int64_t Fluid::repair(SegmentGraph& g, std::vector<Label>& L, const std::vector<std::int32_t>& removed) {
    constexpr std::uint8_t DECIDED = 1, AFFECTED = 2;
    std::int64_t visits = 0;
    LabelHeap candidates;
    auto supported_by = [&](std::int32_t from, std::int64_t d, std::int32_t s) {
        for (auto e = g.start[from]; e < g.start[from + 1]; ++e) {
            const auto w = g.adj[e];
            if (L[w].s >= 0 && !(g.mark[w] & AFFECTED) && L[w].d == d + g.units[e] && L[w].s == s)
                candidates.push({L[w].d, L[w].s, w});
        }
    };
    for (auto r : removed) {
        if (L[r].s == OFF) continue;
        const Label old = L[r];
        L[r] = {UNREACHED, OFF};
        ++visits;
        if (old.s >= 0) supported_by(r, old.d, old.s);
    }
    std::vector<std::int32_t> touched, affected;
    while (!candidates.empty()) {
        const auto [dv, sv, vi] = candidates.top();
        candidates.pop();
        const auto v = static_cast<std::int32_t>(vi);
        if ((g.mark[v] & DECIDED) || L[v].s == OFF) continue;
        g.mark[v] |= DECIDED;
        touched.push_back(v);
        ++visits;
        bool supported = false;
        for (auto e = g.start[v]; e < g.start[v + 1] && !supported; ++e) {
            const auto u = g.adj[e];
            supported = L[u].s >= 0 && !(g.mark[u] & AFFECTED) && L[u].d + g.units[e] == dv && L[u].s == sv;
        }
        if (supported) continue;
        g.mark[v] |= AFFECTED;
        affected.push_back(v);
        supported_by(v, dv, sv);
    }
    LabelHeap heap;
    for (auto v : affected) {
        Label best{UNREACHED, -1};
        for (auto e = g.start[v]; e < g.start[v + 1]; ++e) {
            const auto u = g.adj[e];
            if (L[u].s < 0 || (g.mark[u] & AFFECTED)) continue;
            if (std::make_pair(L[u].d + g.units[e], L[u].s) < std::make_pair(best.d, best.s)) best = {L[u].d + g.units[e], L[u].s};
        }
        L[v] = best;
        if (best.s >= 0) heap.push({best.d, best.s, v});
    }
    while (!heap.empty()) {
        const auto [dv, sv, vi] = heap.top();
        heap.pop();
        const auto v = static_cast<std::int32_t>(vi);
        if (dv != L[v].d || sv != L[v].s) continue;
        ++visits;
        for (auto e = g.start[v]; e < g.start[v + 1]; ++e) {
            const auto u = g.adj[e];
            if (!(g.mark[u] & AFFECTED) || L[u].s == OFF ||
                !(std::make_pair(dv + g.units[e], sv) < std::make_pair(L[u].d, L[u].s)))
                continue;
            L[u] = {dv + g.units[e], sv};
            heap.push({L[u].d, sv, u});
        }
    }
    for (auto v : touched) g.mark[v] = 0;
    return visits;
}

// The kept labels (default). Per segment: the base labels over its cells less the blocked wounds' cells (a transected or
// sealed wound reads its sides there, its own cells being blocked) and, per open nick, the base less its own cells. Cells
// only ever leave these graphs while wounds grow, transect or seal; each change repairs from the cells it removes. A cell
// returning to the graph (a seal bursting on a nick) and every load or restore rebuild the segment's labels from scratch.
void Fluid::network_repair(const std::vector<std::uint8_t>& transected) {
    if (!forestValid_) { forests_.clear(); forestValid_ = true; }
    nets_.clear();
    std::map<std::int32_t, std::vector<std::size_t>> bySegment;
    for (std::size_t i = 0; i < wounds_.size(); ++i) bySegment[wounds_[i].segment].push_back(i);
    for (const auto& [segment, list] : bySegment) {
        Net net;
        net.segment = segment;
        const bool known = segment >= 0 && segment < std::int32_t(segmentCells_.size());
        if (!known || segment_graph(segment).groups == 0) {
            fragment_net(net, list, transected);
            nets_.push_back(std::move(net));
            continue;
        }
        auto& g = segment_graph(segment);
        const auto& cells = segmentCells_[static_cast<std::size_t>(segment)];
        auto index = [&](std::int64_t c) -> std::int32_t {
            const auto it = std::lower_bound(cells.begin(), cells.end(), c);
            return it != cells.end() && *it == c ? std::int32_t(it - cells.begin()) : -1;
        };
        auto indices = [&](const std::vector<std::int64_t>& cs, std::vector<std::int32_t>* out) {
            for (auto c : cs) {
                const auto v = index(c);
                if (v >= 0) out->push_back(v);
            }
        };
        auto& F = forests_[segment];
        bool rebuild = F.base.empty() || F.state.size() > list.size();
        for (auto i : list) {
            const auto was = F.state.find(i);
            if (was == F.state.end()) continue;
            const auto& had = F.cells[i];
            if (((was->second & 1) && !transected[i]) || had.size() > wounds_[i].cells.size()) rebuild = true;
        }
        if (rebuild) {
            F = Forest();
            F.base.assign(cells.size(), Label{UNREACHED, -1});
            for (auto i : list)
                if (transected[i]) {
                    std::vector<std::int32_t> own;
                    indices(wounds_[i].cells, &own);
                    for (auto v : own) F.base[static_cast<std::size_t>(v)].s = OFF;
                }
            timing_.supplyVisits += label_field(g, F.base);
            for (auto i : list) {
                F.cells[i] = wounds_[i].cells;
                F.state[i] = std::uint8_t(transected[i] | (wounds_[i].sealed ? 2 : 0));
                if (transected[i]) continue;
                std::vector<std::int32_t> own;
                indices(wounds_[i].cells, &own);
                F.nick[i] = F.base;
                timing_.supplyVisits += repair(g, F.nick[i], own);
            }
        } else {
            // cells leaving the base: those a blocked wound gained, or all of a newly blocked wound's
            std::vector<std::int32_t> leaving;
            std::map<std::size_t, std::vector<std::int32_t>> gained;
            for (auto i : list) {
                const auto was = F.state.find(i);
                const bool seen = was != F.state.end();
                std::vector<std::int64_t> added;
                const auto& had = F.cells[i];
                std::set_difference(wounds_[i].cells.begin(), wounds_[i].cells.end(), had.begin(), had.end(),
                                    std::back_inserter(added));
                if (transected[i]) {
                    indices(seen && (was->second & 1) ? added : wounds_[i].cells, &leaving);
                    F.nick.erase(i);
                } else {
                    indices(added, &gained[i]);
                }
            }
            if (!leaving.empty()) timing_.supplyVisits += repair(g, F.base, leaving);
            for (auto i : list) {
                if (transected[i]) continue;
                auto it = F.nick.find(i);
                if (it == F.nick.end()) {   // a new nick: the base less its own cells
                    std::vector<std::int32_t> own;
                    indices(wounds_[i].cells, &own);
                    F.nick[i] = F.base;
                    timing_.supplyVisits += repair(g, F.nick[i], own);
                    continue;
                }
                std::vector<std::int32_t> removed = leaving;
                removed.insert(removed.end(), gained[i].begin(), gained[i].end());
                if (!removed.empty()) timing_.supplyVisits += repair(g, it->second, removed);
            }
            for (auto i : list) {
                F.cells[i] = wounds_[i].cells;
                F.state[i] = std::uint8_t(transected[i] | (wounds_[i].sealed ? 2 : 0));
            }
        }
        auto neighbours = [&](std::size_t v, auto&& visit) {
            for (auto e = g.start[v]; e < g.start[v + 1]; ++e) visit(static_cast<std::size_t>(g.adj[e]), g.units[e]);
        };
        for (auto i : list) {
            if (wounds_[i].sealed) continue;
            std::vector<std::int32_t> own32;
            indices(wounds_[i].cells, &own32);
            const std::vector<std::size_t> own(own32.begin(), own32.end());
            add_net_wound(net, i, transected[i] != 0, own, g.group, transected[i] ? F.base : F.nick[i], neighbours);
        }
        finish_net(net, g.groups);
        nets_.push_back(std::move(net));
    }
}

// bleedingSupplyRevision 2 with supplyPathRevision 0 (the scene default; F6e as committed at 871823fb, kept for its
// recordings): every wound's paths rebuilt per change in floating point, ties to the cell settled first.
void Fluid::network_float(const std::vector<std::uint8_t>& transected) {
    nets_.clear();
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& a = scene_->affine();
    const Vec3 col[3] = {{a[0], a[4], a[8]}, {a[1], a[5], a[9]}, {a[2], a[6], a[10]}};
    struct Step { int di, dj, dk; std::int64_t offset; double length; };
    std::vector<Step> steps;
    for (int di = -1; di <= 1; ++di)
        for (int dj = -1; dj <= 1; ++dj)
            for (int dk = -1; dk <= 1; ++dk)
                if (di || dj || dk)
                    steps.push_back({di, dj, dk, di * stride[0] + dj * stride[1] + dk * stride[2],
                                     norm(col[0] * double(di) + col[1] * double(dj) + col[2] * double(dk))});
    auto ijk_of = [&](std::int64_t c) { return std::array<std::int64_t, 3>{c / stride[0], (c / stride[1]) % shape[1], c % shape[2]}; };
    auto on_face = [&](std::int64_t c) {
        const auto q = ijk_of(c);
        for (int ax = 0; ax < 3; ++ax)
            if (q[ax] == 0 || q[ax] == shape[ax] - 1) return true;
        return false;
    };
    std::map<std::int32_t, std::vector<std::size_t>> bySegment;
    for (std::size_t i = 0; i < wounds_.size(); ++i) bySegment[wounds_[i].segment].push_back(i);
    for (const auto& [segment, list] : bySegment) {
        Net net;
        net.segment = segment;
        const bool known = segment >= 0 && segment < std::int32_t(segmentCells_.size());
        static const std::vector<std::int64_t> none;
        const auto& cells = known ? segmentCells_[static_cast<std::size_t>(segment)] : none;
        const auto n = cells.size();
        auto find = [&](std::int64_t c) -> std::int64_t {
            const auto it = std::lower_bound(cells.begin(), cells.end(), c);
            return it != cells.end() && *it == c ? std::int64_t(it - cells.begin()) : -1;
        };
        auto neighbours = [&](std::size_t v, auto&& visit) {
            const auto q = ijk_of(cells[v]);
            for (const auto& st : steps) {
                const std::int64_t r[3] = {q[0] + st.di, q[1] + st.dj, q[2] + st.dk};
                if (r[0] < 0 || r[1] < 0 || r[2] < 0 || r[0] >= shape[0] || r[1] >= shape[1] || r[2] >= shape[2]) continue;
                const auto u = find(cells[v] + st.offset);
                if (u >= 0) visit(static_cast<std::size_t>(u), st.length);
            }
        };
        // inlet groups: connected components of the face cells
        std::vector<std::int32_t> group(n, -1);
        std::int32_t groups = 0;
        for (std::size_t v0 = 0; v0 < n; ++v0) {
            if (group[v0] >= 0 || !on_face(cells[v0])) continue;
            std::vector<std::size_t> stack{v0};
            group[v0] = groups;
            while (!stack.empty()) {
                const auto v = stack.back();
                stack.pop_back();
                neighbours(v, [&](std::size_t u, double) {
                    if (group[u] >= 0 || !on_face(cells[u])) return;
                    group[u] = groups;
                    stack.push_back(u);
                });
            }
            ++groups;
        }
        if (groups == 0) {   // a fragment (or cells outside any segment): one unseen feeder, every wound on it at path 0
            net.treeFraction = {1.};
            for (auto i : list) {
                if (wounds_[i].sealed) continue;
                net.wounds.push_back({i, {{0, 0.}}, transected[i] != 0});
            }
            nets_.push_back(std::move(net));
            continue;
        }
        std::vector<std::uint8_t> blocked(n, 0);
        for (auto i : list)
            if (transected[i])
                for (auto c : wounds_[i].cells) {
                    const auto v = find(c);
                    if (v >= 0) blocked[static_cast<std::size_t>(v)] = 1;
                }
        for (auto i : list) {
            if (wounds_[i].sealed) continue;
            std::vector<std::uint8_t> off = blocked;
            std::vector<std::size_t> own;
            for (auto c : wounds_[i].cells) {
                const auto v = find(c);
                if (v >= 0) { off[static_cast<std::size_t>(v)] = 1; own.push_back(static_cast<std::size_t>(v)); }
            }
            // Dijkstra from every unblocked face cell, carrying its inlet group
            std::vector<double> dist(n, INF);
            std::vector<std::int32_t> source(n, -1);
            using Item = std::pair<double, std::size_t>;
            std::priority_queue<Item, std::vector<Item>, std::greater<Item>> heap;
            for (std::size_t v = 0; v < n; ++v)
                if (group[v] >= 0 && !off[v]) { dist[v] = 0.; source[v] = group[v]; heap.push({0., v}); }
            while (!heap.empty()) {
                const auto [dv, v] = heap.top();
                heap.pop();
                if (dv > dist[v]) continue;
                ++timing_.supplyVisits;
                neighbours(v, [&](std::size_t u, double len) {
                    if (off[u] || !(dv + len < dist[u])) return;
                    dist[u] = dv + len;
                    source[u] = source[v];
                    heap.push({dist[u], u});
                });
            }
            // sides: components of the unblocked graph touching the wound; each fed one at its nearest inlet
            std::map<std::int32_t, Side> sides;   // by the group feeding it
            bool direct = false;
            std::int32_t directGroup = -1;
            for (auto v : own) {
                if (group[v] >= 0) { direct = true; directGroup = group[v]; }
                neighbours(v, [&](std::size_t u, double len) {
                    if (off[u] || !(dist[u] < INF)) return;
                    const double path = dist[u] + len;
                    const auto g = source[u];
                    auto it = sides.find(g);
                    if (it == sides.end()) sides.emplace(g, Side{g, path});
                    else it->second.pathMm = std::min(it->second.pathMm, path);
                });
            }
            NetWound nw{i, {}, transected[i] != 0};
            if (direct) nw.sides.push_back({directGroup, 0.});
            for (const auto& [g, side] : sides)
                if (!direct || g != directGroup) nw.sides.push_back(side);
            net.wounds.push_back(std::move(nw));
        }
        // the proximal feeder: the group of the shortest side of the segment's first wound with a fed side
        std::int32_t proximal = 0;
        for (const auto& nw : net.wounds)
            if (!nw.sides.empty()) {
                proximal = std::min_element(nw.sides.begin(), nw.sides.end(),
                                            [](const Side& x, const Side& y) { return x.pathMm < y.pathMm; })->group;
                break;
            }
        net.treeFraction.assign(static_cast<std::size_t>(groups), number("supplyRetrogradeFraction"));
        net.treeFraction[static_cast<std::size_t>(proximal)] = 1.;
        nets_.push_back(std::move(net));
    }
}

// One network solve per segment: source pressure P (the class pressure at the site) through each feeder's tree resistance
// R_beyond / f to its inlet node, inlet nodes to orifice nodes along the sides' Poiseuille paths, each orifice to its
// wound's back-pressure by the orifice law dP = R_k q^2. Kirchhoff's current law with the orifices linearised at their last
// drop (damped fixed point, to 1e-12 relative); the solution is the wound's flow at the declared calibre, and, when the
// calibre is the grid floor (UNKNOWN below it), also at ``floorCalibreLowFraction`` and ``floorCalibreHighFraction`` of it.
void Fluid::network_flows(const std::vector<double>& back) {
    const auto sp = scene_->spacing();
    const double h = std::min({sp.x, sp.y, sp.z});
    const double mu = number("bloodViscosityPaS"), rho = number("bloodDensityKgPerM3"), k = number("entranceLossK");
    const double qref = number("supplyReferenceFlowMlPerMin") * 1e-6 / 60.;
    for (auto& w : wounds_) { w.flowMm3PerS = w.flowLowMm3PerS = w.flowHighMm3PerS = 0.; w.calibreUnknown = false; }
    for (const auto& net : nets_) {
        if (net.wounds.empty()) continue;
        const double declared = net.segment >= 0 ? segments_[net.segment].calibreMm : h;
        const bool floored = declared <= h * (1. + 1e-9);
        const double P = wounds_[net.wounds.front().wound].vesselPa;
        auto solve = [&](double d_mm, std::vector<double>* flows) {
            const double d = d_mm * 1e-3, lumen = M_PI * d_mm * d_mm / 4.;
            const double beyond = number("supplyReferencePressureMmHg") * MMHG_PA / qref *
                                  std::pow(number("supplyReferenceCalibreMm") / d_mm, number("supplyCalibreExponent"));
            const auto G = net.treeFraction.size();
            // orifices: (wound slot, area mm2); edges: (group, orifice, R)
            struct Orifice { std::size_t slot; double area; };
            std::vector<Orifice> orifices;
            struct Edge { std::size_t group, orifice; double r; };
            std::vector<Edge> edges;
            for (std::size_t s = 0; s < net.wounds.size(); ++s) {
                const auto& nw = net.wounds[s];
                if (nw.sides.empty()) continue;
                const double opening = std::min(wounds_[nw.wound].openingMm2, lumen);
                if (nw.transection) {
                    for (const auto& side : nw.sides) {
                        orifices.push_back({s, lumen});
                        edges.push_back({std::size_t(side.group), orifices.size() - 1,
                                         std::max(1e3, 128. * mu * side.pathMm * 1e-3 / (M_PI * d * d * d * d))});
                    }
                } else if (opening > 0.) {
                    orifices.push_back({s, opening});
                    for (const auto& side : nw.sides)
                        edges.push_back({std::size_t(side.group), orifices.size() - 1,
                                         std::max(1e3, 128. * mu * side.pathMm * 1e-3 / (M_PI * d * d * d * d))});
                }
            }
            const auto O = orifices.size();
            flows->assign(net.wounds.size(), 0.);
            if (!O) return;
            const auto N = G + O;
            std::vector<double> g(O, 0.), pb(O);
            for (std::size_t o = 0; o < O; ++o) {
                pb[o] = back[net.wounds[orifices[o].slot].wound];
                const double a = orifices[o].area * 1e-6, rk = k * rho / (2. * a * a);
                g[o] = P > pb[o] ? 1. / std::sqrt(rk * (P - pb[o])) : 0.;
            }
            std::vector<double> p(N, 0.);
            for (int iteration = 0; iteration < 200; ++iteration) {
                std::vector<double> A(N * N, 0.), b(N, 0.);
                for (std::size_t gi = 0; gi < G; ++gi) {
                    const double f = net.treeFraction[gi];
                    if (f > 0.) { A[gi * N + gi] += f / beyond; b[gi] += f / beyond * P; }
                    else A[gi * N + gi] += 1e-30;   // a feeder with no supply: its node floats with what it is joined to
                }
                for (const auto& e : edges) {
                    const auto i = e.group, j = G + e.orifice;
                    const double c = 1. / e.r;
                    A[i * N + i] += c; A[j * N + j] += c; A[i * N + j] -= c; A[j * N + i] -= c;
                }
                for (std::size_t o = 0; o < O; ++o) {
                    const auto j = G + o;
                    A[j * N + j] += g[o] + 1e-30;
                    b[j] += g[o] * pb[o];
                }
                // Gaussian elimination with partial pivoting (N is a few nodes)
                std::vector<double> M = A, x = b;
                for (std::size_t c = 0; c < N; ++c) {
                    std::size_t piv = c;
                    for (std::size_t r = c + 1; r < N; ++r)
                        if (std::fabs(M[r * N + c]) > std::fabs(M[piv * N + c])) piv = r;
                    if (piv != c) { for (std::size_t q = 0; q < N; ++q) std::swap(M[c * N + q], M[piv * N + q]); std::swap(x[c], x[piv]); }
                    if (!(std::fabs(M[c * N + c]) > 0.)) continue;
                    for (std::size_t r = c + 1; r < N; ++r) {
                        const double m = M[r * N + c] / M[c * N + c];
                        if (m == 0.) continue;
                        for (std::size_t q = c; q < N; ++q) M[r * N + q] -= m * M[c * N + q];
                        x[r] -= m * x[c];
                    }
                }
                for (std::size_t c = N; c-- > 0;) {
                    double sum = x[c];
                    for (std::size_t q = c + 1; q < N; ++q) sum -= M[c * N + q] * p[q];
                    p[c] = std::fabs(M[c * N + c]) > 0. ? sum / M[c * N + c] : 0.;
                }
                double change = 0.;
                for (std::size_t o = 0; o < O; ++o) {
                    const double drop = p[G + o] - pb[o];
                    const double a = orifices[o].area * 1e-6, rk = k * rho / (2. * a * a);
                    const double target = drop > 0. ? 1. / std::sqrt(rk * drop) : 0.;
                    const double next = g[o] > 0. && target > 0. ? std::sqrt(g[o] * target) : target;
                    change = std::max(change, std::fabs(next - g[o]) / std::max(next, 1e-300));
                    g[o] = next;
                }
                if (change < 1e-12) break;
            }
            for (std::size_t o = 0; o < O; ++o) {
                const double drop = p[G + o] - pb[o];
                const double a = orifices[o].area * 1e-6, rk = k * rho / (2. * a * a);
                if (drop > 0.) (*flows)[orifices[o].slot] += std::sqrt(drop / rk) * 1e9;
            }
        };
        std::vector<double> flows, low, high;
        solve(declared, &flows);
        if (floored) {
            solve(declared * number("floorCalibreLowFraction"), &low);
            solve(declared * number("floorCalibreHighFraction"), &high);
        }
        for (std::size_t s = 0; s < net.wounds.size(); ++s) {
            auto& w = wounds_[net.wounds[s].wound];
            w.flowMm3PerS = flows[s];
            w.calibreUnknown = floored;
            w.flowLowMm3PerS = floored ? low[s] : flows[s];
            w.flowHighMm3PerS = floored ? high[s] : flows[s];
        }
    }
}
