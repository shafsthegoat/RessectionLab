#include "vessels.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstring>
#include <limits>
#include <queue>
#include <set>
#include <stdexcept>
#include <unordered_map>

#include "cutting.hpp"
#include "fluid.hpp"
#include "grasp.hpp"
#include "soft.hpp"

namespace resectionlab::physics {
namespace {

constexpr double INF = std::numeric_limits<double>::infinity();
constexpr double VESSEL_STEP_MM = 2.;        // numerical: a node's length along its vessel
constexpr double SHUT_STIFFNESS = 2.;        // N/mm, numerical: a flattened wall between a tool and its bed
constexpr double SLACK = 1e-4;               // N/mm, numerical: holds a node that nothing else holds
constexpr double TOOL_STEP_MM = .3;          // numerical: a tool's travel per solve, so it cannot jump a vessel
constexpr double HOLD_ON_N = 2e-3, HOLD_OFF_N = 1e-3, HOLD_MOVE_MM = .01;   // numerical: when the tissue is told of a load
constexpr int DILATE = 10;                   // nodes solved on each side of what moves
constexpr std::int64_t HOLD_ID = std::int64_t(1) << 41;

// Declared defaults; provenance in physics_world.VESSEL_PARAMETERS.
const NumericMap& defaults() {
    static const NumericMap table = {
        {"arteryModulusMPa", 25.7}, {"arteryWallRatio", .1}, {"sinusCalibreMm", 3.5}, {"sinusOutletDropMmHg", 2.},
        {"tearStretchArtery", 1.25}, {"tearStretchEntry", 1.25}, {"tearStretchVein", 1.51}, {"veinModulusMPa", 6.43},
        {"veinWallMm", .05}, {"venousCalibreExponent", 3.5}, {"venousReferenceCalibreMm", 6.2},
        {"venousReferenceFlowMlPerMin", 232.}, {"venousStumpRiseMmHg", 9.5}, {"vesselBedNPerMm3", .0126},
        {"wallPoissonRatio", .45},
    };
    return table;
}
bool lookup(const NumericMap& m, const char* key, double* out) {
    for (const auto& [k, v] : m)
        if (k == key) { *out = v; return true; }
    return false;
}

using M3 = std::array<double, 9>;
void add_outer(M3& m, Vec3 n, double s) {
    const double v[3] = {n.x, n.y, n.z};
    for (int i = 0; i < 3; ++i) for (int j = 0; j < 3; ++j) m[3 * i + j] += s * v[i] * v[j];
}
void add_eye(M3& m, double s) { m[0] += s; m[4] += s; m[8] += s; }
Vec3 mul(const M3& m, Vec3 v) {
    return {m[0] * v.x + m[1] * v.y + m[2] * v.z, m[3] * v.x + m[4] * v.y + m[5] * v.z, m[6] * v.x + m[7] * v.y + m[8] * v.z};
}
M3 inverse(const M3& a) {
    M3 c{a[4] * a[8] - a[5] * a[7], a[2] * a[7] - a[1] * a[8], a[1] * a[5] - a[2] * a[4],
         a[5] * a[6] - a[3] * a[8], a[0] * a[8] - a[2] * a[6], a[2] * a[3] - a[0] * a[5],
         a[3] * a[7] - a[4] * a[6], a[1] * a[6] - a[0] * a[7], a[0] * a[4] - a[1] * a[3]};
    const double det = a[0] * c[0] + a[1] * c[3] + a[2] * c[6];
    for (auto& x : c) x /= det;
    return c;
}
double passes(double flat) {   // the flow share of a tube flattened by ``flat`` of its radius
    const double h = std::clamp(1. - flat, 0., 1.);
    return std::clamp(h * h * h * h + 16. / 3. * (1. - h) * h * h * h, 1e-9, 1.);
}
double poiseuille(double mu, double lengthMm, double calibreMm) {
    const double d = calibreMm * 1e-3;
    return 128. * mu * lengthMm * 1e-3 / (M_PI * d * d * d * d);
}

}  // namespace

bool Vessels::declared(const Scene& scene) {
    double revision = 0.;
    if (!scene.fluid() || !lookup(scene.fluid()->numbers, "vesselRevision", &revision) || revision == 0.) return false;
    if (revision != 1.) throw std::invalid_argument("PHYSICS_SCENE_INVALID: vessel revision");
    return true;
}

double Vessels::number(const char* key) const {
    double v = std::numeric_limits<double>::quiet_NaN();
    if (scene_->fluid() && lookup(scene_->fluid()->numbers, key, &v)) return v;
    lookup(defaults(), key, &v);
    return v;
}

Vessels::Vessels(std::shared_ptr<const Scene> scene) : scene_(std::move(scene)) {
    for (const auto& [key, value] : defaults())
        if (!(number(key.c_str()) > 0.)) throw std::invalid_argument("PHYSICS_SCENE_INVALID: " + key);
    build();
    build_ends();
    u_.assign(nodes_.size(), {});
    torn_.assign(edges_.size(), 0);
    flat_.assign(2 * edges_.size(), 0.);
    reset();
}
Vessels::~Vessels() = default;

double Vessels::class_pressure_pa(std::int32_t kind) const {
    const auto of = [&](const char* key, double fallback) { double v = fallback; lookup(scene_->fluid()->numbers, key, &v); return v; };
    const Vec3 g = scene_->gravity(), site{of("heartToSiteXMm", 0.), of("heartToSiteYMm", 0.), of("heartToSiteZMm", 0.)};
    const double size = norm(g), height = size > 0. ? -dot(g * (1. / size), site) * 1e-3 : 0.;
    return (kind == 2 ? of("venousPressureMmHg", 10.) : of("arterialPressureMmHg", 90.)) * MMHG_PA -
           of("bloodDensityKgPerM3", 1060.) * size * height;
}

double Vessels::through_flow(double calibreMm) const {
    return number("venousReferenceFlowMlPerMin") * 1e-6 / 60. *
           std::pow(calibreMm / number("venousReferenceCalibreMm"), number("venousCalibreExponent"));
}

// --- the graph ----------------------------------------------------------------------------------------------------------
void Vessels::build() {
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto& a = scene_->affine();
    const Vec3 col[3] = {{a[0], a[4], a[8]}, {a[1], a[5], a[9]}, {a[2], a[6], a[10]}};
    const auto sp = scene_->spacing();
    const double floor = std::min({sp.x, sp.y, sp.z}), cellMm3 = std::fabs(dot(col[0], cross(col[1], col[2])));
    struct Step { int d[3]; std::int64_t offset; double length; };
    std::vector<Step> steps;
    for (int i = -1; i <= 1; ++i) for (int j = -1; j <= 1; ++j) for (int k = -1; k <= 1; ++k)
        if (i || j || k) steps.push_back({{i, j, k}, i * stride[0] + j * stride[1] + k * stride[2],
                                          norm(col[0] * double(i) + col[1] * double(j) + col[2] * double(k))});
    const auto index = [&](std::int64_t c) { return std::array<std::int64_t, 3>{c / stride[0], (c / stride[1]) % shape[1], c % shape[2]}; };
    const auto centre = [&](std::int64_t c) { const auto q = index(c); return scene_->to_ras({double(q[0]), double(q[1]), double(q[2])}); };
    const auto around = [&](std::int64_t c, auto&& visit) {
        const auto q = index(c);
        for (const auto& s : steps) {
            bool in = true;
            for (int ax = 0; ax < 3; ++ax) in = in && q[ax] + s.d[ax] >= 0 && q[ax] + s.d[ax] < shape[ax];
            if (in) visit(c + s.offset, s);
        }
    };
    const auto& input = *scene_->fluid();
    std::unordered_map<std::int64_t, std::int32_t> segmentOf;
    for (std::size_t s = 0; s < input.segments.size(); ++s) for (auto c : input.segments[s].cells) segmentOf.emplace(c, std::int32_t(s));
    std::unordered_map<std::int64_t, std::int32_t> nodeOf;
    for (std::size_t s = 0; s < input.segments.size(); ++s) {
        const auto& seg = input.segments[s];
        std::vector<std::int64_t> cells;
        for (auto c : seg.cells) if (segmentOf.at(c) == std::int32_t(s)) cells.push_back(c);
        std::sort(cells.begin(), cells.end());
        cells.erase(std::unique(cells.begin(), cells.end()), cells.end());
        const auto n = cells.size();
        const auto find = [&](std::int64_t c) { const auto it = std::lower_bound(cells.begin(), cells.end(), c);
                                                return it != cells.end() && *it == c ? std::int64_t(it - cells.begin()) : std::int64_t(-1); };
        std::vector<double> dist(n, INF);
        std::vector<std::uint8_t> seen(n, 0);
        const auto search = [&](std::size_t from, std::vector<std::size_t>* reached) {
            using Item = std::pair<double, std::size_t>;
            std::priority_queue<Item, std::vector<Item>, std::greater<Item>> heap;
            dist[from] = 0.;
            heap.push({0., from});
            std::size_t last = from;
            while (!heap.empty()) {
                const auto [d, v] = heap.top();
                heap.pop();
                if (d > dist[v]) continue;
                last = v;
                if (reached) reached->push_back(v);
                around(cells[v], [&](std::int64_t c, const Step& st) {
                    const auto u = find(c);
                    if (u >= 0 && d + st.length < dist[u]) { dist[u] = d + st.length; heap.push({dist[u], std::size_t(u)}); }
                });
            }
            return last;   // the farthest cell
        };
        for (std::size_t v0 = 0; v0 < n; ++v0) {
            if (seen[v0]) continue;
            // From one end of the vessel, so its steps run along it.
            std::vector<std::size_t> part;
            const auto end = search(v0, &part);
            for (auto v : part) { seen[v] = 1; dist[v] = INF; }
            search(end, nullptr);
            std::map<std::int64_t, std::vector<std::size_t>> bins;
            std::sort(part.begin(), part.end());
            for (auto v : part) bins[std::int64_t(dist[v] / VESSEL_STEP_MM)].push_back(v);
            for (const auto& [bin, members] : bins) {
                std::set<std::size_t> left(members.begin(), members.end());
                while (!left.empty()) {
                    std::vector<std::size_t> stack{*left.begin()};
                    left.erase(left.begin());
                    VesselNode node;
                    node.segment = std::int32_t(s);
                    node.kind = seg.kind;
                    while (!stack.empty()) {
                        const auto v = stack.back();
                        stack.pop_back();
                        node.cells.push_back(cells[v]);
                        around(cells[v], [&](std::int64_t c, const Step&) {
                            const auto u = find(c);
                            if (u >= 0 && left.erase(std::size_t(u))) stack.push_back(std::size_t(u));
                        });
                    }
                    std::sort(node.cells.begin(), node.cells.end());
                    for (auto c : node.cells) { node.rest = node.rest + centre(c); nodeOf[c] = std::int32_t(nodes_.size()); }
                    node.rest = node.rest * (1. / double(node.cells.size()));
                    nodes_.push_back(std::move(node));
                }
            }
        }
    }
    // Neighbours: steps of one vessel that touch, then different vessels that touch (a vein and a sinus first).
    std::map<std::pair<std::int32_t, std::int32_t>, std::pair<int, Vec3>> touching;   // (i < j): pairs of cells and their mean place
    for (std::size_t i = 0; i < nodes_.size(); ++i)
        for (auto c : nodes_[i].cells)
            around(c, [&](std::int64_t d, const Step&) {
                const auto it = nodeOf.find(d);
                if (it == nodeOf.end() || it->second <= std::int32_t(i)) return;
                auto& t = touching[{std::int32_t(i), it->second}];
                ++t.first;
                t.second = t.second + .5 * (centre(c) + centre(d));
            });
    std::vector<std::vector<std::int32_t>> near(nodes_.size());
    for (const auto& [pair, t] : touching)
        if (nodes_[pair.first].segment == nodes_[pair.second].segment) { near[pair.first].push_back(pair.second); near[pair.second].push_back(pair.first); }
    // Calibre: the segment's own when it resolves more than a cell, else the label's cross-section there (the middle of the
    // step's and its neighbours', since end steps are cut short).
    std::vector<double> section(nodes_.size());
    for (std::size_t i = 0; i < nodes_.size(); ++i)
        section[i] = std::max(floor, std::sqrt(4. * double(nodes_[i].cells.size()) * cellMm3 / (VESSEL_STEP_MM * M_PI)));
    for (std::size_t i = 0; i < nodes_.size(); ++i) {
        auto& node = nodes_[i];
        const double given = input.segments[std::size_t(node.segment)].calibreMm;
        const bool resolved = given > floor * (1. + 1e-9);
        std::vector<double> row{section[i]};
        for (auto j : near[i]) row.push_back(section[std::size_t(j)]);
        std::sort(row.begin(), row.end());
        node.calibreMm = resolved ? given : row[row.size() / 2];
        node.floored = node.calibreMm <= floor * (1. + 1e-9);
        node.sinus = !resolved && node.kind == 2 && node.calibreMm >= number("sinusCalibreMm");
        node.wallMm = node.kind == 2 ? std::min(number("veinWallMm"), .25 * node.calibreMm) : number("arteryWallRatio") * node.calibreMm;
    }
    const auto join = [&](std::int32_t i, std::int32_t j, Vec3 where, bool entry) {
        VesselEdge e;
        if (nodes_[i].sinus && !nodes_[j].sinus) std::swap(i, j);
        e.a = i;
        e.b = j;
        e.entry = entry;
        if (nodes_[j].sinus && !nodes_[i].sinus) { e.atB = where - nodes_[j].rest; e.entry = true; }
        e.restMm = std::max(.5 * floor, norm(nodes_[j].rest + e.atB - nodes_[i].rest));
        const auto& n = nodes_[nodes_[i].calibreMm <= nodes_[j].calibreMm ? i : j];
        const bool vein = n.kind == 2;
        const double area = M_PI * n.calibreMm * n.wallMm;
        e.stiffness = (vein ? number("veinModulusMPa") : number("arteryModulusMPa")) * area / e.restMm;
        e.limit = e.entry ? number("tearStretchEntry") : number(vein ? "tearStretchVein" : "tearStretchArtery");
        nodes_[i].edges.push_back(std::int32_t(edges_.size()));
        nodes_[j].edges.push_back(std::int32_t(edges_.size()));
        edges_.push_back(e);
    };
    std::map<std::pair<std::int32_t, std::int32_t>, std::pair<std::int32_t, std::int32_t>> best;   // per pair of segments
    for (const auto& [pair, t] : touching) {
        const auto &p = nodes_[pair.first], &q = nodes_[pair.second];
        if (p.segment == q.segment) { join(pair.first, pair.second, t.second * (1. / t.first), false); continue; }
        if (p.kind != q.kind) continue;
        const auto key = std::minmax(p.segment, q.segment);
        const auto it = best.find(key);
        const auto rank = [&](const std::pair<std::int32_t, std::int32_t>& x) { return std::make_pair(nodes_[x.first].sinus || nodes_[x.second].sinus, touching[x].first); };
        if (it == best.end()) best.emplace(key, pair);
        else if (rank(it->second) < rank(pair)) it->second = pair;
    }
    std::set<std::int32_t> joined;
    for (const bool sinus : {true, false})
        for (const auto& [key, pair] : best) {
            if ((nodes_[pair.first].sinus || nodes_[pair.second].sinus) != sinus) continue;
            // Two veins that enter a sinus side by side touch there without draining into each other.
            if (!sinus && joined.count(key.first) && joined.count(key.second)) continue;
            joined.insert(key.first);
            joined.insert(key.second);
            const auto& t = touching[pair];
            join(pair.first, pair.second, t.second * (1. / t.first), sinus);
        }
    // Cells between their node and the neighbour they lie toward.
    for (std::size_t i = 0; i < nodes_.size(); ++i)
        for (auto c : nodes_[i].cells) {
            Place at{std::int32_t(i), -1, 0.};
            for (auto e : nodes_[i].edges) {
                const auto& edge = edges_[std::size_t(e)];
                const Vec3 to = (edge.a == std::int32_t(i) ? nodes_[std::size_t(edge.b)].rest + edge.atB : nodes_[std::size_t(edge.a)].rest) - nodes_[i].rest;
                const double t = std::min(.5, dot(centre(c) - nodes_[i].rest, to) / std::max(1e-12, dot(to, to)));
                if (t > at.t) { at.t = t; at.edge = e; }
            }
            cells_.emplace(c, at);
        }
    // The bed: retained tissue on the faces of a node's cells. A cortical vein lies free under dura and bone.
    const auto* soft = scene_->soft();
    const auto& labels = scene_->labels();
    const auto regions = soft ? soft->regions.size() : 0;
    std::map<std::uint16_t, std::string> material;
    for (const auto& row : scene_->label_table()) material[row.label] = row.material;
    for (auto& node : nodes_) {
        if (node.sinus) continue;
        std::map<std::int64_t, double> faces;
        for (auto c : node.cells) {
            const auto q = index(c);
            for (int ax = 0; ax < 3; ++ax) for (int sgn : {-1, 1}) {
                if (q[ax] + sgn < 0 || q[ax] + sgn >= shape[ax]) continue;
                const auto d = c + sgn * stride[ax];
                const auto label = labels[std::size_t(d)];
                if (!label || segmentOf.count(d) || material[label] == "vessel") continue;
                if (node.kind == 2 && (material[label] == "bone" || material[label] == "membrane")) continue;
                faces[d] += norm(cross(col[(ax + 1) % 3], col[(ax + 2) % 3]));
            }
        }
        double area = 0.;
        std::vector<std::int64_t> chosen;
        for (const auto& [c, f] : faces) { area += f; chosen.push_back(c); }
        const std::size_t take = std::min<std::size_t>(4, chosen.size());   // numerical: the bed is read at up to four places
        for (std::size_t k = 0; k < take; ++k) {
            VesselAnchor anchor;
            anchor.cell = chosen[(2 * k + 1) * chosen.size() / (2 * take)];
            anchor.rest = centre(anchor.cell);
            anchor.stiffness = number("vesselBedNPerMm3") * area / double(take);
            for (std::size_t r = 0; r < regions && anchor.region < 0; ++r) {
                const auto& in = soft->regions[r];
                if (!std::binary_search(in.labels.begin(), in.labels.end(), labels[std::size_t(anchor.cell)])) continue;
                const auto q = index(anchor.cell);
                const auto m = std::int64_t(in.cellsPerElement);
                anchor.region = std::int32_t(r);
                anchor.gid = (q[0] / m * ((shape[1] + m - 1) / m) + q[1] / m) * ((shape[2] + m - 1) / m) + q[2] / m;
            }
            node.anchors.push_back(anchor);
        }
    }
}

// Where blood enters and leaves each connected vessel (see the header).
void Vessels::build_ends() {
    const auto shape = scene_->shape();
    component_.assign(nodes_.size(), -1);
    for (std::size_t v0 = 0; v0 < nodes_.size(); ++v0) {
        if (component_[v0] >= 0) continue;
        std::vector<std::int32_t> stack{std::int32_t(v0)}, members;
        component_[v0] = std::int32_t(members_.size());
        while (!stack.empty()) {
            const auto v = stack.back();
            stack.pop_back();
            members.push_back(v);
            for (auto e : nodes_[std::size_t(v)].edges) {
                const auto u = edges_[std::size_t(e)].a == v ? edges_[std::size_t(e)].b : edges_[std::size_t(e)].a;
                if (component_[std::size_t(u)] < 0) { component_[std::size_t(u)] = std::int32_t(members_.size()); stack.push_back(u); }
            }
        }
        std::sort(members.begin(), members.end());
        members_.push_back(std::move(members));
    }
    const auto on_face = [&](const VesselNode& node) {
        for (auto c : node.cells) {
            const std::int64_t q[3] = {c / (shape[1] * shape[2]), (c / shape[2]) % shape[1], c % shape[2]};
            for (int ax = 0; ax < 3; ++ax) if (q[ax] == 0 || q[ax] == shape[ax] - 1) return true;
        }
        return false;
    };
    const auto of = [&](const char* key, double fallback) { double v = fallback; lookup(scene_->fluid()->numbers, key, &v); return v; };
    for (const auto& members : members_) {
        std::vector<End> ends;
        const auto node = [&](std::int32_t v) -> const VesselNode& { return nodes_[std::size_t(v)]; };
        const double p = class_pressure_pa(node(members[0]).kind);
        if (node(members[0]).kind == 2) {
            std::int32_t outlet = -1;
            std::vector<std::int32_t> tips;
            for (auto v : members) {
                if (node(v).edges.size() <= 1) tips.push_back(v);
                // The superior sagittal sinus runs backward: its outlet is its rearmost step.
                if (node(v).sinus && (outlet < 0 || node(v).rest.y < node(outlet).rest.y)) outlet = v;
            }
            if (outlet < 0) for (auto v : tips.empty() ? members : tips) if (outlet < 0 || node(v).calibreMm > node(outlet).calibreMm) outlet = v;
            std::vector<std::pair<std::int32_t, double>> feeds;
            double fed = 0.;
            for (auto v : tips) if (v != outlet) { feeds.push_back({v, through_flow(node(v).calibreMm)}); fed += feeds.back().second; }
            if (feeds.empty()) {   // one step, or a ring: fed where it is farthest from its outlet
                auto far = outlet;
                for (auto v : members) if (norm(node(v).rest - node(outlet).rest) > norm(node(far).rest - node(outlet).rest)) far = v;
                feeds.push_back({far, fed = through_flow(node(far).calibreMm)});
            }
            // Tributaries the labels do not show bring the rest of what the outlet's calibre carries.
            const double carried = std::max(fed, through_flow(node(outlet).calibreMm));
            std::vector<std::int32_t> wide;
            for (auto v : members) if (node(v).sinus) wide.push_back(v);
            if (carried > fed && !wide.empty()) for (auto v : wide) feeds.push_back({v, (carried - fed) / double(wide.size())});
            else if (carried > fed) for (auto& f : feeds) f.second *= carried / fed;
            const double rise = number("venousStumpRiseMmHg") * MMHG_PA, drop = number("sinusOutletDropMmHg") * MMHG_PA;
            for (const auto& [v, q] : feeds) ends.push_back({v, p + rise, q / rise});
            ends.push_back({outlet, p - drop, carried / drop});
        } else {
            const auto tree = [&](double d) {
                return of("supplyReferenceFlowMlPerMin", 35.) * 1e-6 / 60. / (of("supplyReferencePressureMmHg", 90.) * MMHG_PA) *
                       std::pow(d / of("supplyReferenceCalibreMm", 1.8), of("supplyCalibreExponent", 3.));
            };
            std::vector<std::int32_t> inlets;
            for (auto v : members) if (on_face(node(v))) inlets.push_back(v);
            if (inlets.empty()) inlets.push_back(members[0]);   // one unseen feeder (connectivity UNKNOWN)
            const auto main = *std::max_element(inlets.begin(), inlets.end(), [&](auto x, auto y) { return node(x).calibreMm < node(y).calibreMm; });
            for (auto v : inlets) ends.push_back({v, p, tree(node(v).calibreMm) * (v == main ? 1. : of("supplyRetrogradeFraction", .5))});
        }
        std::stable_sort(ends.begin(), ends.end(), [](const End& x, const End& y) { return x.node < y.node; });
        ends_.push_back(std::move(ends));
    }
}

// --- state --------------------------------------------------------------------------------------------------------------
void Vessels::save(Writer& w) const {
    std::uint64_t moved = 0;
    for (const auto& u : u_) moved += any_nonzero(u);
    w.u64(u_.size());
    w.u64(moved);
    for (std::size_t i = 0; i < u_.size(); ++i) if (any_nonzero(u_[i])) { w.u64(i); w.vec3(u_[i]); }
    std::uint64_t set = 0;
    for (std::size_t e = 0; e < edges_.size(); ++e) set += torn_[e] || flat_[2 * e] != 0. || flat_[2 * e + 1] != 0.;
    w.u64(edges_.size());
    w.u64(set);
    for (std::size_t e = 0; e < edges_.size(); ++e)
        if (torn_[e] || flat_[2 * e] != 0. || flat_[2 * e + 1] != 0.) { w.u64(e); w.u8(torn_[e]); w.f64(flat_[2 * e]); w.f64(flat_[2 * e + 1]); }
    w.u64(stumps_.size());
    for (const auto& s : stumps_) {
        for (auto x : {s.wound, s.node, s.hole, s.bursts}) w.u32(std::uint32_t(x));
        w.vec3(s.position);
        for (double x : {s.areaMm2, s.carry, s.flowMm3PerS, s.pressurePa, s.closedPa, s.backPa, s.contactPa, s.sealShare, s.burstPa, s.burstShare, s.flowLow, s.flowHigh}) w.f64(x);
        w.boolean(s.sealed);
    }
    w.u64(holds_.size());
    for (const auto& [id, target] : holds_) { w.i64(id); w.vec3(target); }
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        w.boolean(tracked_[slot]);
        w.vec3(pose_[slot].position);
        w.quat(pose_[slot].quaternion);
        w.vec3(force_[slot]);
    }
}

void Vessels::load(Reader& r, std::uint32_t version) {
    const auto bad = [] { throw std::invalid_argument("PHYSICS_ARCHIVE_INVALID: vessels"); };
    if (version != VERSION || r.u64() != nodes_.size()) bad();
    u_.assign(nodes_.size(), {});
    for (auto n = r.count(32); n; --n) { const auto i = r.u64(); if (i >= u_.size()) bad(); u_[i] = r.vec3(); }
    if (r.u64() != edges_.size()) bad();
    torn_.assign(edges_.size(), 0);
    flat_.assign(2 * edges_.size(), 0.);
    for (auto n = r.count(25); n; --n) {
        const auto e = r.u64();
        if (e >= edges_.size()) bad();
        torn_[e] = r.u8();
        flat_[2 * e] = r.f64();
        flat_[2 * e + 1] = r.f64();
    }
    stumps_.clear();
    for (auto n = r.count(137); n; --n) {
        VesselStump s;
        for (auto* x : {&s.wound, &s.node, &s.hole, &s.bursts}) *x = std::int32_t(r.u32());
        if (s.node < 0 || std::size_t(s.node) >= nodes_.size()) bad();
        s.position = r.vec3();
        for (auto* x : {&s.areaMm2, &s.carry, &s.flowMm3PerS, &s.pressurePa, &s.closedPa, &s.backPa, &s.contactPa, &s.sealShare, &s.burstPa, &s.burstShare, &s.flowLow, &s.flowHigh}) *x = r.f64();
        s.sealed = r.boolean();
        stumps_.push_back(s);
    }
    holds_.clear();
    for (auto n = r.count(32); n; --n) { const auto id = r.i64(); holds_[id] = r.vec3(); }
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        tracked_[slot] = r.boolean();
        pose_[slot].position = r.vec3();
        pose_[slot].quaternion = r.quat();
        force_[slot] = r.vec3();
    }
}

void Vessels::reset() {
    bed_.assign(nodes_.size(), {});
    bedK_.assign(nodes_.size(), 0.);
    moving_.assign(nodes_.size(), 0);
    for (std::size_t i = 0; i < nodes_.size(); ++i) {
        for (const auto& a : nodes_[i].anchors) bedK_[i] += a.stiffness;
        moving_[i] = any_nonzero(u_[i]);
    }
    activeGids_.clear();
    live_.clear();
    gridRevision_ = ~std::uint64_t(0);
    gone_.assign(nodes_.size(), 0);
    parted_.assign(edges_.size(), 0);
    nets_.clear();
    netFlat_.clear();
    stumpCells_ = 0;
}

// --- the wall -----------------------------------------------------------------------------------------------------------
bool Vessels::yields(std::int64_t cell) const {
    const auto it = cells_.find(cell);
    return it != cells_.end() && !nodes_[std::size_t(it->second.node)].sinus;
}

Vec3 Vessels::shift(std::int64_t cell) const {
    const auto it = cells_.find(cell);
    if (it == cells_.end()) return {};
    const auto& at = it->second;
    const Vec3 own = u_[std::size_t(at.node)];
    if (at.edge < 0 || torn_[std::size_t(at.edge)] || parted_[std::size_t(at.edge)]) return own;
    const auto& e = edges_[std::size_t(at.edge)];
    const auto other = e.a == at.node ? e.b : e.a;
    return gone_[std::size_t(other)] || gone_[std::size_t(at.node)] ? own : own * (1. - at.t) + u_[std::size_t(other)] * at.t;
}

void Vessels::cells_near(Vec3 a, Vec3 b, double reach, std::vector<std::int64_t>& out) const {
    const Vec3 ab = b - a;
    const double size = dot(ab, ab);
    const auto apart = [&](Vec3 p) { return norm(p - a - ab * (size > 0. ? std::clamp(dot(p - a, ab) / size, 0., 1.) : 0.)); };
    for (std::size_t i = 0; i < nodes_.size(); ++i) {
        const auto& node = nodes_[i];
        if (node.sinus || apart(at(std::int32_t(i))) > reach + node.calibreMm + 2. * VESSEL_STEP_MM) continue;
        for (auto c : node.cells) {
            const auto shape = scene_->shape();
            if (apart(scene_->to_ras({double(c / (shape[1] * shape[2])), double((c / shape[2]) % shape[1]), double(c % shape[2])}) + shift(c)) <= reach) out.push_back(c);
        }
    }
}

double Vessels::stretch(std::size_t edge) const {
    const auto& e = edges_[edge];
    return norm(at(e.b) + e.atB - at(e.a)) / e.restMm;
}
double Vessels::lumen(std::size_t edge) const { return std::min(passes(flat_[2 * edge]), passes(flat_[2 * edge + 1])); }

double Vessels::calibre(const Wound& w) const {
    std::map<std::int32_t, int> votes;
    for (auto c : w.cells) if (const auto it = cells_.find(c); it != cells_.end()) ++votes[it->second.node];
    if (votes.empty()) return std::min({scene_->spacing().x, scene_->spacing().y, scene_->spacing().z});
    return nodes_[std::size_t(std::max_element(votes.begin(), votes.end(), [](const auto& x, const auto& y) { return x.second < y.second; })->first)].calibreMm;
}

// Which nodes and edges the grid's edits have parted: the retained sub-samples of a cut node (and the cells touching it) joined
// through their faces. A node none of whose pieces joins two neighbours is cut through; an edge with no face of contact is parted.
void Vessels::cut_through(World& world) {
    const auto* grid = world.find<MaterialGrid>();
    const auto* cutting = world.find<Cutting>();
    if (grid->revision() == gridRevision_) return;
    gridRevision_ = grid->revision();
    std::set<std::int32_t> cut;
    for (auto c : cutting->vessel_cut()) if (const auto it = cells_.find(c); it != cells_.end()) cut.insert(it->second.node);
    const auto held = [&](std::int64_t c) { return grid->owner(c) ? std::uint64_t(0) : grid->mask(c); };
    // Tissue taken from the bed no longer holds a vessel.
    for (std::size_t i = 0; i < nodes_.size(); ++i)
        if (!nodes_[i].sinus) {
            bedK_[i] = 0.;
            for (const auto& a : nodes_[i].anchors) if (held(a.cell)) bedK_[i] += a.stiffness;
        }
    auto gone = gone_;
    auto parted = parted_;
    for (auto v : cut) {
        const auto& node = nodes_[std::size_t(v)];
        const auto key = [&](const std::array<std::int64_t, 3>& q, int s) {
            return ((q[0] * 4 + s / 16) * scene_->shape()[1] * 4 + (q[1] * 4 + s / 4 % 4)) * scene_->shape()[2] * 4 + q[2] * 4 + s % 4;
        };
        const std::int64_t row = scene_->shape()[2] * 4, plane = scene_->shape()[1] * 4 * row, step[6] = {plane, -plane, row, -row, 1, -1};
        std::unordered_map<std::int64_t, std::int32_t> piece;   // retained sub-sample -> piece, -1 unvisited
        std::vector<std::int64_t> keys;
        for (auto c : node.cells) {
            const auto bits = held(c);
            const auto q = grid->index(c);
            for (int s = 0; s < GRID_SAMPLES; ++s) if (bits >> s & 1u) { keys.push_back(key(q, s)); piece.emplace(keys.back(), -1); }
        }
        std::int32_t pieces = 0;
        for (auto k0 : keys) {
            if (piece[k0] >= 0) continue;
            std::vector<std::int64_t> stack{k0};
            piece[k0] = pieces;
            while (!stack.empty()) {
                const auto k = stack.back();
                stack.pop_back();
                for (auto d : step) if (const auto it = piece.find(k + d); it != piece.end() && it->second < 0) { it->second = pieces; stack.push_back(k + d); }
            }
            ++pieces;
        }
        // Which pieces each neighbour touches (across a face, an edge or a corner of the sub-sample lattice, as the labels join).
        std::vector<std::set<std::int32_t>> touched;
        for (auto e : node.edges) {
            const auto& edge = edges_[std::size_t(e)];
            const auto& other = nodes_[std::size_t(edge.a == v ? edge.b : edge.a)];
            std::set<std::int32_t> met;
            for (auto c : other.cells) {
                const auto bits = held(c);
                const auto q = grid->index(c);
                for (int s = 0; s < GRID_SAMPLES; ++s) {
                    if (!(bits >> s & 1u)) continue;
                    const auto k = key(q, s);
                    for (int i = -1; i <= 1; ++i) for (int j = -1; j <= 1; ++j) for (int l = -1; l <= 1; ++l)
                        if (const auto it = piece.find(k + i * plane + j * row + l); it != piece.end()) met.insert(it->second);
                }
            }
            if (met.empty()) parted[std::size_t(e)] = 1;
            else touched.push_back(std::move(met));
        }
        bool through = pieces == 0;
        if (touched.size() >= 2) {
            through = true;
            for (std::size_t x = 0; x < touched.size() && through; ++x) for (std::size_t y = x + 1; y < touched.size() && through; ++y)
                for (auto k : touched[x]) if (touched[y].count(k)) { through = false; break; }
        }
        gone[std::size_t(v)] = through;
    }
    if (gone != gone_ || parted != parted_) { gone_ = std::move(gone); parted_ = std::move(parted); nets_.clear(); }
}

std::vector<ToolSolid> Vessels::solids_of(const World& world, int slot, const Pose& pose) const {
    const auto& shape = world.tool_shape(slot);
    return tool_solids(shape, pose, world.hands().hand[slot].aperture(shape));
}

void Vessels::after_families(World& world, double) {
    const auto start = std::chrono::steady_clock::now();
    timing_ = {};
    stumpCells_ = 0;
    if (!world.find<MaterialGrid>() || !world.find<Cutting>() || nodes_.empty()) return;
    cut_through(world);
    auto* soft = world.find<Soft>();
    // The bed's displacement: only anchors in elements that are solved now.
    for (const auto& [i, k] : live_) bed_[std::size_t(i)] = {};
    if (soft) {
        std::vector<std::vector<std::int64_t>> gids;
        for (std::size_t r = 0; r < soft->region_count(); ++r) gids.push_back(soft->active(int(r)));
        if (gids != activeGids_) {
            activeGids_ = std::move(gids);
            live_.clear();
            for (std::size_t i = 0; i < nodes_.size(); ++i) for (std::size_t k = 0; k < nodes_[i].anchors.size(); ++k) {
                const auto& a = nodes_[i].anchors[k];
                if (a.region >= 0 && std::size_t(a.region) < activeGids_.size() &&
                    std::binary_search(activeGids_[std::size_t(a.region)].begin(), activeGids_[std::size_t(a.region)].end(), a.gid))
                    live_.push_back({std::int32_t(i), std::int32_t(k)});
            }
        }
        const auto* grid = world.find<MaterialGrid>();
        for (std::size_t r = 0; r < soft->region_count(); ++r) {
            std::vector<Vec3> rest;
            std::vector<std::size_t> which;
            for (std::size_t n = 0; n < live_.size(); ++n) {
                const auto& a = nodes_[std::size_t(live_[n].first)].anchors[std::size_t(live_[n].second)];
                if (a.region == std::int32_t(r) && grid->mask(a.cell) && !grid->owner(a.cell)) { rest.push_back(a.rest); which.push_back(n); }
            }
            if (rest.empty()) continue;
            const auto moved = soft->displacement_at(int(r), rest);
            for (std::size_t n = 0; n < which.size(); ++n) {
                const auto i = std::size_t(live_[which[n]].first);
                bed_[i] = bed_[i] + moved[n] * (nodes_[i].anchors[std::size_t(live_[which[n]].second)].stiffness / std::max(1e-12, bedK_[i]));
            }
        }
    }
    // The tools now and where they were.
    struct Tool { int slot; Pose from, to; };
    std::vector<Tool> tools;
    double travel = 0.;
    for (int slot = LEFT; slot <= RIGHT; ++slot) {
        const bool inserted = world.hands().hand[slot].inserted;
        if (inserted) {
            const Pose now = world.tool_pose(slot);
            const Tool t{slot, tracked_[slot] ? pose_[slot] : now, now};
            const auto before = solids_of(world, slot, t.from), after = solids_of(world, slot, t.to);
            for (std::size_t i = 0; i < after.size(); ++i) travel = std::max({travel, norm(after[i].a - before[i].a), norm(after[i].b - before[i].b)});
            tools.push_back(t);
            pose_[slot] = now;
        }
        tracked_[slot] = inserted;
    }
    std::vector<ToolSolid> placed;
    if (const auto* grasp = world.find<Grasp>())
        for (const auto& p : grasp->placed()) if (!p.attached)
            for (const auto& s : tool_solids(scene_->instrument(p.instrument)->shape, p.pose, p.aperture)) placed.push_back(s);
    // What moves, is touched or lies in moving tissue, and the vessel some way on each side of it.
    std::vector<ToolSolid> swept = placed;
    for (const auto& t : tools) for (const auto& pose : {t.from, t.to}) for (const auto& s : solids_of(world, t.slot, pose)) swept.push_back(s);
    Vec3 lo{INF, INF, INF}, hi{-INF, -INF, -INF};
    for (const auto& s : swept) for (const Vec3 p : {s.a, s.b}) {
        lo = {std::min(lo.x, p.x - s.radius), std::min(lo.y, p.y - s.radius), std::min(lo.z, p.z - s.radius)};
        hi = {std::max(hi.x, p.x + s.radius), std::max(hi.y, p.y + s.radius), std::max(hi.z, p.z + s.radius)};
    }
    std::vector<std::int32_t> active, front;
    std::vector<std::uint8_t> in(nodes_.size(), 0);
    for (std::size_t i = 0; i < nodes_.size(); ++i) {
        const auto& n = nodes_[i];
        if (n.sinus) continue;
        bool wanted = moving_[i] || any_nonzero(bed_[i]);
        const double pad = .5 * n.calibreMm + VESSEL_STEP_MM + travel;
        const Vec3 p = at(std::int32_t(i));
        if (!wanted && p.x > lo.x - pad && p.y > lo.y - pad && p.z > lo.z - pad && p.x < hi.x + pad && p.y < hi.y + pad && p.z < hi.z + pad)
            for (const auto& s : swept) if (clearance(s, p, nullptr) < pad) { wanted = true; break; }
        if (wanted) { in[i] = 1; front.push_back(std::int32_t(i)); }
    }
    active = front;
    for (int k = 0; k < DILATE && !front.empty(); ++k) {
        std::vector<std::int32_t> next;
        for (auto v : front) for (auto e : nodes_[std::size_t(v)].edges) {
            const auto u = edges_[std::size_t(e)].a == v ? edges_[std::size_t(e)].b : edges_[std::size_t(e)].a;
            if (!in[std::size_t(u)] && !nodes_[std::size_t(u)].sinus) { in[std::size_t(u)] = 1; next.push_back(u); active.push_back(u); }
        }
        front = std::move(next);
    }
    std::sort(active.begin(), active.end());
    timing_.active = std::int32_t(active.size());
    force_ = {};
    std::fill(flat_.begin(), flat_.end(), 0.);
    if (!active.empty()) {
        const int steps = std::clamp(int(std::ceil(travel / TOOL_STEP_MM)), 1, 8);
        for (int k = 1; k <= steps; ++k) {
            std::vector<ToolSolid> solids = placed;
            std::vector<int> slots(placed.size(), -1);
            for (const auto& t : tools) {
                const double f = double(k) / steps;
                Pose pose = t.to;
                if (k < steps) {
                    pose.position = t.from.position * (1. - f) + t.to.position * f;
                    const Quat a = t.from.quaternion, b = dot(a, t.to.quaternion) < 0. ? -t.to.quaternion : t.to.quaternion;
                    pose.quaternion = unit(Quat{a.x * (1. - f) + b.x * f, a.y * (1. - f) + b.y * f, a.z * (1. - f) + b.z * f, a.w * (1. - f) + b.w * f});
                }
                for (const auto& s : solids_of(world, t.slot, pose)) { solids.push_back(s); slots.push_back(t.slot); }
            }
            settle(world, active, solids, slots);
        }
        timing_.substeps = steps;
        if (auto* contact = world.find<Contact>())
            for (int slot = LEFT; slot <= RIGHT; ++slot) if (any_nonzero(force_[slot])) contact->add_reaction(slot, force_[slot]);
        tear(world);
        hold_tissue(world, active);
        std::fill(moving_.begin(), moving_.end(), 0);
        for (auto v : active) {
            if (norm(u_[std::size_t(v)]) < 1e-6) u_[std::size_t(v)] = {};
            moving_[std::size_t(v)] = any_nonzero(u_[std::size_t(v)]);
        }
    }
    timing_.ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
}

// The equilibrium of the active nodes under tension, bed and tools: Newton on a convex energy (tension only and one-sided
// contact with fixed directions), conjugate gradients with node blocks, a step kept only while the energy falls.
void Vessels::settle(World&, const std::vector<std::int32_t>& active, const std::vector<ToolSolid>& solids, const std::vector<int>& slots) {
    const auto n = active.size();
    std::vector<std::int32_t> slotOf(nodes_.size(), -1);
    for (std::size_t i = 0; i < n; ++i) slotOf[std::size_t(active[i])] = std::int32_t(i);
    struct Link { std::int32_t i, j; const VesselEdge* e; Vec3 at; };         // j < 0: held at ``at``
    std::vector<Link> links;
    struct Touch { std::int32_t i, j; double t; std::size_t half; double length; const VesselNode* node; Vec3 fixed; };
    std::vector<Touch> touches;   // a place on the vessel's axis, (1 - t) x_i + t x_j
    std::set<std::int32_t> used;
    for (auto v : active) for (auto id : nodes_[std::size_t(v)].edges) {
        if (!used.insert(id).second) continue;
        const auto& e = edges_[std::size_t(id)];
        const bool apart = torn_[std::size_t(id)] || parted_[std::size_t(id)] || gone_[std::size_t(e.a)] || gone_[std::size_t(e.b)];
        if (apart) continue;
        const auto i = slotOf[std::size_t(e.a)], j = slotOf[std::size_t(e.b)];
        if (i >= 0) links.push_back({i, j, &e, j >= 0 ? e.atB : at(e.b) + e.atB});
        else links.push_back({j, -1, &e, at(e.a) - e.atB});
        for (int half = 0; half < 2; ++half) {
            const auto& node = nodes_[std::size_t(half ? e.b : e.a)];
            if (node.sinus) continue;
            const double t = half ? .75 : .25;
            touches.push_back({i, j, t, 2 * std::size_t(id) + std::size_t(half), .5 * e.restMm, &node,
                               (i < 0 ? at(e.a) * (1. - t) : Vec3{}) + (j < 0 ? (at(e.b) + e.atB) * t : e.atB * t)});
        }
    }
    for (std::size_t i = 0; i < n; ++i) {   // a stump or a lone step is met at its own centre
        const auto& node = nodes_[std::size_t(active[i])];
        bool joined = false;
        for (auto id : node.edges) {
            const auto& e = edges_[std::size_t(id)];
            joined |= !(torn_[std::size_t(id)] || parted_[std::size_t(id)] || gone_[std::size_t(e.a)] || gone_[std::size_t(e.b)]);
        }
        if (!joined && !gone_[std::size_t(active[i])]) touches.push_back({std::int32_t(i), -1, 0., ~std::size_t(0), VESSEL_STEP_MM, &node, {}});
    }
    std::vector<Vec3> x(n), r(n), dx(n), z(n), p(n), q(n);
    for (std::size_t i = 0; i < n; ++i) x[i] = at(active[i]);
    const auto place = [&](const Touch& t, const std::vector<Vec3>& X) {
        return t.fixed + (t.i >= 0 ? X[std::size_t(t.i)] * (1. - t.t) : Vec3{}) + (t.j >= 0 ? X[std::size_t(t.j)] * t.t : Vec3{});
    };
    struct Law { double soft, room; };   // N/mm of flattening, mm until it is shut
    std::vector<Law> laws;
    for (const auto& t : touches) {
        const double radius = .5 * t.node->calibreMm, nu = number("wallPoissonRatio");
        const double e = (t.node->kind == 2 ? number("veinModulusMPa") : number("arteryModulusMPa"));
        const double ring = e * std::pow(t.node->wallMm / radius, 3) / (4. * (1. - nu * nu));
        const double pressure = std::max(0., class_pressure_pa(t.node->kind)) * 1e-6;
        laws.push_back({M_PI * (pressure + ring) * t.length, std::max(0., radius - t.node->wallMm)});
    }
    const auto push = [](const Law& l, double pen, double* energy, double* slope) {
        const double k = std::max(SHUT_STIFFNESS, l.soft);
        if (pen <= l.room) { *energy = .5 * l.soft * pen * pen; *slope = l.soft; return l.soft * pen; }
        const double over = pen - l.room, at = l.soft * l.room;
        *energy = .5 * l.soft * l.room * l.room + at * over + .5 * k * over * over;
        *slope = k;
        return at + k * over;
    };
    const auto energy = [&](const std::vector<Vec3>& X) {
        double sum = 0.;
        for (std::size_t i = 0; i < n; ++i) {
            const auto v = std::size_t(active[i]);
            const Vec3 d = X[i] - nodes_[v].rest - bed_[v], s = X[i] - nodes_[v].rest;
            sum += .5 * bedK_[v] * dot(d, d) + .5 * SLACK * dot(s, s);
        }
        for (const auto& l : links) {
            const double over = norm((l.j >= 0 ? X[std::size_t(l.j)] + l.at : l.at) - X[std::size_t(l.i)]) - l.e->restMm;
            if (over > 0.) sum += .5 * l.e->stiffness * over * over;
        }
        for (std::size_t k = 0; k < touches.size(); ++k) {
            const Vec3 at = place(touches[k], X);
            for (const auto& s : solids) {
                const double pen = .5 * touches[k].node->calibreMm - clearance(s, at, nullptr);
                double part = 0., slope;
                if (pen > 0.) push(laws[k], pen, &part, &slope);
                sum += part;
            }
        }
        return sum;
    };
    std::vector<M3> diag(n), inv(n), across(links.size());
    struct Meet { std::int32_t i, j; double t; Vec3 n; double k; };
    std::vector<Meet> meets;
    double now = energy(x);
    for (int round = 0; round < 25; ++round) {
        ++timing_.newton;
        meets.clear();
        for (std::size_t i = 0; i < n; ++i) {
            const auto v = std::size_t(active[i]);
            r[i] = (nodes_[v].rest + bed_[v] - x[i]) * bedK_[v] + (nodes_[v].rest - x[i]) * SLACK;
            diag[i] = {};
            add_eye(diag[i], bedK_[v] + SLACK);
        }
        for (std::size_t k = 0; k < links.size(); ++k) {
            const auto& l = links[k];
            const Vec3 d = (l.j >= 0 ? x[std::size_t(l.j)] + l.at : l.at) - x[std::size_t(l.i)];
            const double length = norm(d), over = length - l.e->restMm;
            across[k] = {};
            if (!(over > 0.)) continue;
            const Vec3 dir = d * (1. / length);
            const double tension = l.e->stiffness * over;
            r[std::size_t(l.i)] = r[std::size_t(l.i)] + dir * tension;
            add_eye(across[k], tension / length);
            add_outer(across[k], dir, l.e->stiffness - tension / length);
            for (int c = 0; c < 9; ++c) diag[std::size_t(l.i)][c] += across[k][c];
            if (l.j < 0) continue;
            r[std::size_t(l.j)] = r[std::size_t(l.j)] - dir * tension;
            for (int c = 0; c < 9; ++c) diag[std::size_t(l.j)][c] += across[k][c];
        }
        for (std::size_t k = 0; k < touches.size(); ++k) {
            const auto& t = touches[k];
            const Vec3 at = place(t, x);
            for (const auto& s : solids) {
                Vec3 normal;
                const double pen = .5 * t.node->calibreMm - clearance(s, at, &normal);
                if (!(pen > 0.)) continue;
                double part, slope;
                const double f = push(laws[k], pen, &part, &slope);
                if (t.i >= 0) { r[std::size_t(t.i)] = r[std::size_t(t.i)] + normal * (f * (1. - t.t)); add_outer(diag[std::size_t(t.i)], normal, slope * (1. - t.t) * (1. - t.t)); }
                if (t.j >= 0) { r[std::size_t(t.j)] = r[std::size_t(t.j)] + normal * (f * t.t); add_outer(diag[std::size_t(t.j)], normal, slope * t.t * t.t); }
                meets.push_back({t.i, t.j, t.t, normal, slope});
            }
        }
        double worst = 0.;
        for (const auto& v : r) worst = std::max(worst, norm(v));
        if (worst < 1e-7) break;
        for (std::size_t i = 0; i < n; ++i) inv[i] = inverse(diag[i]);
        const auto apply = [&](const std::vector<Vec3>& v, std::vector<Vec3>& out) {
            for (std::size_t i = 0; i < n; ++i) out[i] = mul(diag[i], v[i]);
            for (std::size_t k = 0; k < links.size(); ++k) if (links[k].j >= 0) {
                const auto i = std::size_t(links[k].i), j = std::size_t(links[k].j);
                out[i] = out[i] - mul(across[k], v[j]);
                out[j] = out[j] - mul(across[k], v[i]);
            }
            for (const auto& m : meets) if (m.i >= 0 && m.j >= 0) {
                const double k = m.k * m.t * (1. - m.t);
                const double vi = dot(m.n, v[std::size_t(m.i)]), vj = dot(m.n, v[std::size_t(m.j)]);
                out[std::size_t(m.i)] = out[std::size_t(m.i)] + m.n * (k * vj);
                out[std::size_t(m.j)] = out[std::size_t(m.j)] + m.n * (k * vi);
            }
        };
        std::vector<Vec3> left = r;
        std::fill(dx.begin(), dx.end(), Vec3{});
        double rz = 0.;
        for (std::size_t i = 0; i < n; ++i) { p[i] = z[i] = mul(inv[i], left[i]); rz += dot(left[i], z[i]); }
        const double stop = 1e-12 * rz;
        for (std::size_t k = 0; k < 6 * n + 20 && rz > stop; ++k) {
            ++timing_.cg;
            apply(p, q);
            double pq = 0.;
            for (std::size_t i = 0; i < n; ++i) pq += dot(p[i], q[i]);
            if (!(pq > 0.)) break;
            const double alpha = rz / pq;
            double next = 0.;
            for (std::size_t i = 0; i < n; ++i) {
                dx[i] = dx[i] + p[i] * alpha;
                left[i] = left[i] - q[i] * alpha;
                z[i] = mul(inv[i], left[i]);
                next += dot(left[i], z[i]);
            }
            const double beta = next / rz;
            rz = next;
            for (std::size_t i = 0; i < n; ++i) p[i] = z[i] + p[i] * beta;
        }
        double largest = 0.;
        for (const auto& v : dx) largest = std::max(largest, norm(v));
        double scale = largest > .5 ? .5 / largest : 1.;
        bool fell = false;
        for (int back = 0; back < 12; ++back, scale *= .5) {
            for (std::size_t i = 0; i < n; ++i) z[i] = x[i] + dx[i] * scale;
            const double trial = energy(z);
            if (trial < now) { now = trial; std::swap(x, z); fell = true; break; }
        }
        if (!fell || largest * scale < 1e-7) break;
    }
    for (std::size_t i = 0; i < n; ++i) u_[std::size_t(active[i])] = x[i] - nodes_[std::size_t(active[i])].rest;
    force_ = {};
    for (std::size_t k = 0; k < touches.size(); ++k) {
        const auto& t = touches[k];
        const Vec3 at = place(t, x);
        double deepest = 0.;
        for (std::size_t s = 0; s < solids.size(); ++s) {
            Vec3 normal;
            const double pen = .5 * t.node->calibreMm - clearance(solids[s], at, &normal);
            if (!(pen > 0.)) continue;
            deepest = std::max(deepest, pen);
            double part, slope;
            const double f = push(laws[k], pen, &part, &slope);
            if (slots[s] >= 0) force_[std::size_t(slots[s])] = force_[std::size_t(slots[s])] - normal * f;
        }
        if (t.half != ~std::size_t(0)) flat_[t.half] = std::min(1., deepest / std::max(1e-9, laws[k].room));
    }
}

// The most stretched edge past its limit parts: a slit one sub-sample wide through the wall, where the vein meets the sinus or
// half way between two steps.
void Vessels::tear(World& world) {
    std::size_t worst = edges_.size();
    double past = 1.;
    for (std::size_t e = 0; e < edges_.size(); ++e) {
        if (torn_[e] || parted_[e] || gone_[std::size_t(edges_[e].a)] || gone_[std::size_t(edges_[e].b)]) continue;
        if (!any_nonzero(u_[std::size_t(edges_[e].a)]) && !any_nonzero(u_[std::size_t(edges_[e].b)])) continue;
        const double ratio = stretch(e) / edges_[e].limit;
        if (ratio > past) { past = ratio; worst = e; }
    }
    if (worst == edges_.size()) return;
    const auto& e = edges_[worst];
    const auto& grid = *world.find<MaterialGrid>();
    const Vec3 a = nodes_[std::size_t(e.a)].rest, b = nodes_[std::size_t(e.b)].rest + e.atB, along = unit(b - a);
    const Vec3 where = e.entry ? b : .5 * (a + b);
    const auto sp = scene_->spacing();
    const double half = .75 * std::max({sp.x, sp.y, sp.z}) / GRID_N;
    std::vector<std::pair<std::int64_t, int>> slit;
    double nearest = INF;
    const auto offer = [&](std::int32_t v) {
        for (auto c : nodes_[std::size_t(v)].cells) {
            if (grid.owner(c)) continue;
            for (int s = 0; s < GRID_SAMPLES; ++s) if (grid.mask(c) >> s & 1u) {
                const double d = std::fabs(dot(grid.sample_centre(c, s) - where, along));
                nearest = std::min(nearest, d);
                if (d <= half) slit.push_back({c, s});
            }
        }
    };
    offer(e.a);
    if (!nodes_[std::size_t(e.b)].sinus) offer(e.b);
    if (slit.empty()) {   // the labels end short of the plane: the layer nearest to it
        const double reach = nearest + half;
        for (auto c : nodes_[std::size_t(e.a)].cells) if (!grid.owner(c)) for (int s = 0; s < GRID_SAMPLES; ++s)
            if (grid.mask(c) >> s & 1u && std::fabs(dot(grid.sample_centre(c, s) - where, along)) <= reach) slit.push_back({c, s});
    }
    std::sort(slit.begin(), slit.end());
    std::vector<CellBits> edits;
    for (const auto& [c, s] : slit) {
        if (edits.empty() || edits.back().cell != c) edits.push_back({c, 0});
        edits.back().bits |= std::uint64_t(1) << s;
    }
    torn_[worst] = 1;
    nets_.clear();
    if (!edits.empty()) world.find<Cutting>()->cut(world, edits, CAUSE_TEAR);
    cut_through(world);
}

// What a loaded vessel does to its bed: a spring from each soft anchor to where the vessel holds it.
void Vessels::hold_tissue(World& world, const std::vector<std::int32_t>& active) {
    auto* soft = world.find<Soft>();
    if (!soft) return;
    const auto* grid = world.find<MaterialGrid>();
    std::set<std::int32_t> solved(active.begin(), active.end());
    std::map<std::int64_t, Vec3> wanted;
    for (auto v : active) {
        const auto i = std::size_t(v);
        const auto& node = nodes_[i];
        const double load = bedK_[i] * norm(u_[i] - bed_[i]);
        const bool was = holds_.lower_bound(HOLD_ID + 8 * v) != holds_.lower_bound(HOLD_ID + 8 * (v + 1));
        if (!(load > (was ? HOLD_OFF_N : HOLD_ON_N))) continue;
        for (std::size_t k = 0; k < node.anchors.size(); ++k) {
            const auto& a = node.anchors[k];
            if (a.region < 0 || std::size_t(a.region) >= activeGids_.size() || !grid->mask(a.cell) || grid->owner(a.cell) ||
                !std::binary_search(activeGids_[std::size_t(a.region)].begin(), activeGids_[std::size_t(a.region)].end(), a.gid)) continue;
            wanted[HOLD_ID + 8 * v + std::int64_t(k)] = a.rest + u_[i];
        }
    }
    const auto anchor = [&](std::int64_t id) -> const VesselAnchor& {
        return nodes_[std::size_t((id - HOLD_ID) / 8)].anchors[std::size_t((id - HOLD_ID) % 8)];
    };
    for (auto it = holds_.begin(); it != holds_.end();) {
        if (wanted.count(it->first)) { ++it; continue; }
        soft->remove(anchor(it->first).region, it->first);
        it = holds_.erase(it);
    }
    for (const auto& [id, target] : wanted) {
        const auto it = holds_.find(id);
        if (it != holds_.end() && norm(it->second - target) < HOLD_MOVE_MM) continue;
        const auto& a = anchor(id);
        HoldSpring hold;
        hold.id = id;
        hold.rest = a.rest;
        hold.target = target;
        hold.stiffness = a.stiffness;
        soft->set_hold(a.region, hold);
        holds_[id] = target;
    }
}

// --- the blood ----------------------------------------------------------------------------------------------------------
Vessels::Net Vessels::reduce(std::int32_t component, std::vector<std::int32_t> keep, double scale) const {
    std::sort(keep.begin(), keep.end());
    keep.erase(std::unique(keep.begin(), keep.end()), keep.end());
    const auto& members = members_[std::size_t(component)];
    const auto local = [&](std::int32_t v) { return std::size_t(std::lower_bound(members.begin(), members.end(), v) - members.begin()); };
    double mu = .0035, exponent = 3.;
    lookup(scene_->fluid()->numbers, "bloodViscosityPaS", &mu);
    lookup(scene_->fluid()->numbers, "supplyCalibreExponent", &exponent);
    if (nodes_[std::size_t(members[0])].kind == 2) exponent = number("venousCalibreExponent");
    const auto n = members.size();
    std::vector<std::map<std::size_t, double>> row(n);
    std::vector<double> ground(n, 0.), inflow(n, 0.);
    const auto bore = [&](const VesselNode& node) { return node.calibreMm * (node.floored ? scale : 1.); };
    for (auto v : members) for (auto id : nodes_[std::size_t(v)].edges) {
        const auto& e = edges_[std::size_t(id)];
        if (e.a != v || torn_[std::size_t(id)] || parted_[std::size_t(id)] || gone_[std::size_t(e.a)] || gone_[std::size_t(e.b)]) continue;
        const double resistance = poiseuille(mu, .5 * e.restMm, bore(nodes_[std::size_t(e.a)])) / passes(flat_[2 * std::size_t(id)]) +
                                  poiseuille(mu, .5 * e.restMm, bore(nodes_[std::size_t(e.b)])) / passes(flat_[2 * std::size_t(id) + 1]);
        const auto i = local(e.a), j = local(e.b);
        row[i][j] += 1. / resistance;
        row[j][i] += 1. / resistance;
    }
    for (const auto& end : ends_[std::size_t(component)]) {
        const double g = end.conductance * (nodes_[std::size_t(end.node)].floored ? std::pow(scale, exponent) : 1.);
        ground[local(end.node)] += g;
        inflow[local(end.node)] += g * end.pa;
    }
    std::vector<std::uint8_t> kept(n, 0);
    for (auto v : keep) kept[local(v)] = 1;
    using Item = std::pair<std::size_t, std::size_t>;   // fewest neighbours first
    std::priority_queue<Item, std::vector<Item>, std::greater<Item>> order;
    for (std::size_t i = 0; i < n; ++i) if (!kept[i]) order.push({row[i].size(), i});
    std::vector<std::uint8_t> done(n, 0);
    while (!order.empty()) {
        const auto [degree, k] = order.top();
        order.pop();
        if (done[k]) continue;
        if (degree != row[k].size()) { order.push({row[k].size(), k}); continue; }
        done[k] = 1;
        double total = ground[k];
        for (const auto& [j, g] : row[k]) total += g;
        const std::vector<std::pair<std::size_t, double>> around(row[k].begin(), row[k].end());
        for (const auto& [i, gi] : around) {
            row[i].erase(k);
            ground[i] += gi * ground[k] / total;
            inflow[i] += gi * inflow[k] / total;
        }
        for (std::size_t x = 0; x < around.size(); ++x) for (std::size_t y = x + 1; y < around.size(); ++y) {
            const double g = around[x].second * around[y].second / total;
            row[around[x].first][around[y].first] += g;
            row[around[y].first][around[x].first] += g;
        }
        for (const auto& [i, gi] : around) if (!kept[i]) order.push({row[i].size(), i});
        row[k].clear();
    }
    Net net;
    net.nodes = keep;
    const auto N = keep.size();
    net.g.assign(N * N, 0.);
    net.b.assign(N, 0.);
    for (std::size_t x = 0; x < N; ++x) {
        const auto i = local(keep[x]);
        net.g[x * N + x] += ground[i] + 1e-30;
        net.b[x] = inflow[i];
        for (const auto& [j, g] : row[i]) {
            const auto y = std::size_t(std::lower_bound(keep.begin(), keep.end(), members[j]) - keep.begin());
            net.g[x * N + x] += g;
            net.g[x * N + y] -= g;
        }
    }
    return net;
}

namespace {
// The pressures of a reduced network with an extra conductance to a given pressure at each node.
std::vector<double> pressures(const std::vector<double>& g, const std::vector<double>& b, const std::vector<double>& out, const std::vector<double>& drain) {
    const auto N = b.size();
    std::vector<double> A = g, x = b;
    for (std::size_t i = 0; i < N; ++i) { A[i * N + i] += out[i]; x[i] += drain[i]; }
    for (std::size_t c = 0; c < N; ++c)
        for (std::size_t r = c + 1; r < N; ++r) {   // an M-matrix: no pivoting
            const double m = A[r * N + c] / A[c * N + c];
            if (m == 0.) continue;
            for (std::size_t q = c; q < N; ++q) A[r * N + q] -= m * A[c * N + q];
            x[r] -= m * x[c];
        }
    for (std::size_t c = N; c-- > 0;) {
        for (std::size_t q = c + 1; q < N; ++q) x[c] -= A[c * N + q] * x[q];
        x[c] /= A[c * N + c];
    }
    return x;
}
}  // namespace

std::vector<VesselStump>& Vessels::stumps(World& world, const std::vector<Wound>& wounds) {
    std::size_t cells = 0;
    for (const auto& w : wounds) cells += w.cells.size() + 1;
    if (cells == stumpCells_) return stumps_;   // once a tick, and when a wound has grown
    stumpCells_ = cells;
    const auto* grid = world.find<MaterialGrid>();
    std::map<std::int32_t, std::pair<std::int32_t, std::int64_t>> cutBy;      // node -> the wound with most cleared samples in it
    std::map<std::pair<std::int32_t, std::int32_t>, std::int64_t> cleared;     // (wound, node)
    for (std::size_t w = 0; w < wounds.size(); ++w)
        for (auto c : wounds[w].cells) if (const auto it = cells_.find(c); it != cells_.end())
            cleared[{std::int32_t(w), it->second.node}] += __builtin_popcountll(grid->rest_mask(c) & ~grid->mask(c));
    for (const auto& [key, count] : cleared) {
        auto& best = cutBy[key.second];
        if (count > best.second) best = {key.first, count};
    }
    std::vector<VesselStump> next;
    const auto lumen = [&](std::int32_t v) { const double d = nodes_[std::size_t(v)].calibreMm; return M_PI * d * d / 4.; };
    const auto add = [&](std::int32_t wound, std::int32_t node, int hole, double area, Vec3 position) {
        VesselStump s;
        for (const auto& old : stumps_) if (old.wound == wound && old.node == node && old.hole == hole) s = old;
        s.wound = wound;
        s.node = node;
        s.hole = hole;
        s.areaMm2 = area;
        s.position = position;
        next.push_back(s);
    };
    std::set<std::int32_t> opened;   // wounds whose vessel is cut through somewhere
    for (const auto& [v, by] : cutBy) {
        const auto& node = nodes_[std::size_t(v)];
        if (gone_[std::size_t(v)]) {
            opened.insert(by.first);
            for (auto id : node.edges) {
                const auto& e = edges_[std::size_t(id)];
                const auto other = e.a == v ? e.b : e.a;
                if (gone_[std::size_t(other)] || torn_[std::size_t(id)]) continue;
                // The cut face: half way to the lost step.
                const Vec3 face = e.b == other ? at(other) + e.atB + .5 * (node.rest - nodes_[std::size_t(other)].rest - e.atB) * double(!e.entry)
                                               : at(other) + .5 * (node.rest + e.atB - nodes_[std::size_t(other)].rest);
                add(by.first, other, 0, lumen(node.calibreMm < nodes_[std::size_t(other)].calibreMm ? v : other), face);
            }
        }
        for (auto id : node.edges) {
            const auto& e = edges_[std::size_t(id)];
            if (!(torn_[std::size_t(id)] || (parted_[std::size_t(id)] && !gone_[std::size_t(e.a)] && !gone_[std::size_t(e.b)]))) continue;
            if (std::any_of(next.begin(), next.end(), [&](const auto& s) { return s.wound == by.first && s.hole == 0 && (s.node == e.a || s.node == e.b); })) continue;
            opened.insert(by.first);
            const double area = std::min(lumen(e.a), lumen(e.b));
            const Vec3 a = nodes_[std::size_t(e.a)].rest, b = nodes_[std::size_t(e.b)].rest + e.atB;
            if (!gone_[std::size_t(e.a)]) add(by.first, e.a, 0, area, at(e.a) + (e.entry ? 1. : .5) * (b - a));
            if (!gone_[std::size_t(e.b)]) add(by.first, e.b, 0, area, at(e.b) + e.atB - (e.entry ? 0. : .5) * (b - a));
        }
    }
    for (const auto& [v, by] : cutBy) {   // one hole per nicked wound, where most was taken
        if (opened.count(by.first) || !(by.second > 0)) continue;
        const auto it = std::max_element(cleared.begin(), cleared.end(), [&](const auto& x, const auto& y) {
            return std::make_pair(x.first.first == by.first, x.second) < std::make_pair(y.first.first == by.first, y.second); });
        if (it->first.second != v) continue;
        const auto& w = wounds[std::size_t(by.first)];
        add(by.first, v, 1, std::min(w.openingMm2, lumen(v)), w.rest + u_[std::size_t(v)]);
    }
    std::sort(next.begin(), next.end(), [](const auto& x, const auto& y) { return std::tie(x.wound, x.node, x.hole) < std::tie(y.wound, y.node, y.hole); });
    const bool same = next.size() == stumps_.size() && std::equal(next.begin(), next.end(), stumps_.begin(), [](const auto& x, const auto& y) {
        return x.node == y.node; });
    stumps_ = std::move(next);
    if (!same || flat_ != netFlat_) nets_.clear();
    if (nets_.empty() && !stumps_.empty()) {
        netFlat_ = flat_;
        double low = .5, high = 2.;
        lookup(scene_->fluid()->numbers, "floorCalibreLowFraction", &low);
        lookup(scene_->fluid()->numbers, "floorCalibreHighFraction", &high);
        std::map<std::int32_t, std::vector<std::int32_t>> ports;
        std::map<std::int32_t, bool> floored;
        for (const auto& s : stumps_) {
            const auto c = component_[std::size_t(s.node)];
            ports[c].push_back(s.node);
            floored[c] = floored[c] || nodes_[std::size_t(s.node)].floored;
        }
        for (const auto& [c, keep] : ports) for (int k = 0; k < (floored[c] ? 3 : 1); ++k) {
            nets_[{c, k}] = reduce(c, keep, k == 0 ? 1. : k == 1 ? low : high);
            ++timing_.reduced;
        }
        // What each stump's lumen rises to with every opening shut: a seal must bear it.
        for (auto& s : stumps_) {
            const auto& net = nets_.at({component_[std::size_t(s.node)], 0});
            const std::vector<double> zero(net.b.size(), 0.);
            s.closedPa = pressures(net.g, net.b, zero, zero)[std::size_t(std::lower_bound(net.nodes.begin(), net.nodes.end(), s.node) - net.nodes.begin())];
        }
    }
    return stumps_;
}

// Kirchhoff's law at the kept nodes with every opening's orifice dP = K rho Q^2 / (2 A^2), as fluid.hpp section 3.
void Vessels::solve() {
    double rho = 1060., loss = 1.;
    lookup(scene_->fluid()->numbers, "bloodDensityKgPerM3", &rho);
    lookup(scene_->fluid()->numbers, "entranceLossK", &loss);
    for (auto& s : stumps_) s.flowMm3PerS = s.flowLow = s.flowHigh = 0.;
    for (const auto& [key, net] : nets_) {
        const auto N = net.nodes.size();
        std::vector<std::size_t> mine, at;
        for (std::size_t k = 0; k < stumps_.size(); ++k) if (component_[std::size_t(stumps_[k].node)] == key.first) {
            mine.push_back(k);
            at.push_back(std::size_t(std::lower_bound(net.nodes.begin(), net.nodes.end(), stumps_[k].node) - net.nodes.begin()));
        }
        double low = .5, high = 2.;
        lookup(scene_->fluid()->numbers, "floorCalibreLowFraction", &low);
        lookup(scene_->fluid()->numbers, "floorCalibreHighFraction", &high);
        const double scale = key.second == 0 ? 1. : key.second == 1 ? low : high;
        const auto orifice = [&](const VesselStump& s) {
            const double a = s.areaMm2 * 1e-6 * (nodes_[std::size_t(s.node)].floored && !s.hole ? scale * scale : 1.);
            return loss * rho / (2. * a * a);
        };
        std::vector<double> g(mine.size(), 0.), out(N), drain(N), p;
        for (std::size_t k = 0; k < mine.size(); ++k) {
            const auto& s = stumps_[mine[k]];
            const double drop = s.closedPa - s.backPa;
            g[k] = !s.sealed && s.areaMm2 > 0. ? 1. / std::sqrt(orifice(s) * std::max(1e-3, drop)) : 0.;
        }
        const auto solved = [&] {
            std::fill(out.begin(), out.end(), 0.);
            std::fill(drain.begin(), drain.end(), 0.);
            for (std::size_t k = 0; k < mine.size(); ++k) { out[at[k]] += g[k]; drain[at[k]] += g[k] * stumps_[mine[k]].backPa; }
            return pressures(net.g, net.b, out, drain);
        };
        for (int round = 0; round < 200; ++round) {
            p = solved();
            double change = 0.;
            for (std::size_t k = 0; k < mine.size(); ++k) {
                const auto& s = stumps_[mine[k]];
                if (s.sealed || !(s.areaMm2 > 0.)) continue;
                const double drop = p[at[k]] - s.backPa, target = drop > 0. ? 1. / std::sqrt(orifice(s) * drop) : 0.;
                const double next = g[k] > 0. && target > 0. ? std::sqrt(g[k] * target) : target;
                change = std::max(change, std::fabs(next - g[k]) / std::max({next, g[k], 1e-300}));
                g[k] = next;
            }
            if (change < 1e-12) break;
        }
        p = solved();
        for (std::size_t k = 0; k < mine.size(); ++k) {
            auto& s = stumps_[mine[k]];
            const double drop = p[at[k]] - s.backPa, q = drop > 0. && !s.sealed && s.areaMm2 > 0. ? std::sqrt(drop / orifice(s)) * 1e9 : 0.;
            if (key.second == 0) { s.flowMm3PerS = s.flowLow = s.flowHigh = q; s.pressurePa = p[at[k]]; }
            else (key.second == 1 ? s.flowLow : s.flowHigh) = q;
        }
    }
}

double Vessels::flow_through(std::size_t edge) const {
    const auto& e = edges_[edge];
    if (torn_[edge] || parted_[edge] || gone_[std::size_t(e.a)] || gone_[std::size_t(e.b)]) return 0.;
    double mu = .0035;
    lookup(scene_->fluid()->numbers, "bloodViscosityPaS", &mu);
    const auto net = reduce(component_[std::size_t(e.a)], {e.a, e.b}, 1.);
    const std::vector<double> zero(2, 0.);
    const auto p = pressures(net.g, net.b, zero, zero);
    const auto a = net.nodes[0] == e.a ? 0 : 1;
    const double resistance = poiseuille(mu, .5 * e.restMm, nodes_[std::size_t(e.a)].calibreMm) / passes(flat_[2 * edge]) +
                              poiseuille(mu, .5 * e.restMm, nodes_[std::size_t(e.b)].calibreMm) / passes(flat_[2 * edge + 1]);
    return (p[std::size_t(a)] - p[std::size_t(1 - a)]) / resistance * 1e9;
}

double Vessels::end_dose(World& world, const VesselStump& s, const Wound& w, const std::map<std::int64_t, double>& damage) const {
    const auto* grid = world.find<MaterialGrid>();
    const auto shape = scene_->shape();
    const std::int64_t stride[3] = {shape[1] * shape[2], shape[2], 1};
    const auto dose = [&](std::int64_t c) { const auto it = damage.find(c); return it == damage.end() ? 0. : it->second; };
    const auto segment = nodes_[std::size_t(s.node)].segment;
    double least = INF;
    if (s.hole) {   // the wall around the hole: a cell's own dose, or its vessel's next to it
        for (auto c : w.cells) {
            double best = dose(c);
            const auto q = grid->index(c);
            for (int ax = 0; ax < 3; ++ax) for (int sgn : {-1, 1}) {
                if (q[ax] + sgn < 0 || q[ax] + sgn >= shape[ax]) continue;
                const auto it = cells_.find(c + sgn * stride[ax]);
                if (it != cells_.end() && nodes_[std::size_t(it->second.node)].segment == segment) best = std::max(best, dose(it->first));
            }
            least = std::min(least, best);
        }
        return std::isfinite(least) ? least : 0.;
    }
    // The end of the stump: retained cells of this side that touch (or are) cut ones.
    const Vec3 inward = nodes_[std::size_t(s.node)].rest + u_[std::size_t(s.node)] - s.position;
    for (auto c : w.cells) {
        const auto q = grid->index(c);
        for (int i = -1; i <= 1; ++i) for (int j = -1; j <= 1; ++j) for (int k = -1; k <= 1; ++k) {
            const std::int64_t r[3] = {q[0] + i, q[1] + j, q[2] + k};
            if (r[0] < 0 || r[1] < 0 || r[2] < 0 || r[0] >= shape[0] || r[1] >= shape[1] || r[2] >= shape[2]) continue;
            const auto d = c + i * stride[0] + j * stride[1] + k * stride[2];
            const auto it = cells_.find(d);
            if (it == cells_.end() || nodes_[std::size_t(it->second.node)].segment != segment || !grid->mask(d) || grid->owner(d)) continue;
            const Vec3 place = scene_->to_ras({double(r[0]), double(r[1]), double(r[2])}) + u_[std::size_t(s.node)];
            if (dot(place - s.position, inward) < 0. && it->second.node != s.node) continue;
            least = std::min(least, dose(d));
        }
    }
    return std::isfinite(least) ? least : 0.;
}

// --- publication --------------------------------------------------------------------------------------------------------
void Vessels::publish(World&, Publication& out, std::uint64_t revision, bool full) {
    std::vector<std::int64_t> keys;
    std::vector<double> rows;
    for (std::size_t i = 0; i < nodes_.size(); ++i) {
        const bool near = any_nonzero(u_[i]) || std::any_of(nodes_[i].edges.begin(), nodes_[i].edges.end(), [&](auto e) {
            return any_nonzero(u_[std::size_t(edges_[std::size_t(e)].a)]) || any_nonzero(u_[std::size_t(edges_[std::size_t(e)].b)]); });
        if (near) for (auto c : nodes_[i].cells) keys.push_back(c);
    }
    if (keys.empty() && published_.empty() && !full) return;
    std::sort(keys.begin(), keys.end());
    for (auto c : keys) { const Vec3 d = shift(c); rows.insert(rows.end(), {d.x, d.y, d.z}); }
    if (!full && keys == published_ && rows == publishedRows_) return;
    out.replace(FIELD_VESSELS, RowType::F64, 3, keys.data(), rows.data(), keys.size(), revision);
    published_ = std::move(keys);
    publishedRows_ = std::move(rows);
}

}  // namespace resectionlab::physics
